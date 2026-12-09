#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""Claude Code hook adapter: the ``AskUserQuestion`` hook.

It reads the ``PreToolUse`` payload, renders the question and its options as
the maintainer would see them, runs the check, and returns the JSON Claude Code
reads back (or ``None`` for "let it through, say nothing"). It is wired in
``.claude/settings.json``. The check runs before the dialog opens, so a blocked
call is denied with the findings as the reason and the maintainer never sees
the rejected version.

There is deliberately no ``Stop`` hook: a reply is already on screen when
``Stop`` fires, so sending it back makes the question change while the
maintainer is answering it. Plain-text questions rely on the written rules in
``.agents/skills/shared/asking-the-user.md`` instead.

A check that cannot run lets the text through with a ``systemMessage`` warning
(#6836).
"""

from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field

from vultron.metadata.planning.ask_check.models import CheckReport, ItemKind

#: Check one text of one kind; the CLI binds the model call and repo root.
Checker = Callable[[str, ItemKind], CheckReport]

#: Hook output: the JSON object Claude Code reads from the hook's stdout.
HookOutput = dict[str, object]


class _HookPayload(BaseModel):
    """Claude Code's payloads; fields this module does not read are ignored."""

    model_config = ConfigDict(extra="ignore")


class AskOption(_HookPayload):
    label: str
    description: str = ""


class AskQuestion(_HookPayload):
    question: str
    header: str = ""
    options: list[AskOption] = Field(default_factory=list)


class AskUserQuestionInput(_HookPayload):
    questions: list[AskQuestion] = Field(default_factory=list)


class PreToolUsePayload(_HookPayload):
    tool_name: str
    tool_input: dict[str, object] = Field(default_factory=dict)


def _with_warnings(
    output: HookOutput, report: CheckReport
) -> HookOutput | None:
    if report.warnings:
        output["systemMessage"] = "\n".join(report.warnings)
    return output or None


def render_ask_user_question(tool_input: AskUserQuestionInput) -> str:
    """The ``AskUserQuestion`` call as the maintainer sees it: questions and options."""
    parts: list[str] = []
    for question in tool_input.questions:
        lines = [f"[{question.header}]"] if question.header else []
        lines.append(question.question)
        for number, option in enumerate(question.options, 1):
            line = f"{number}. {option.label}"
            lines.append(
                f"{line}: {option.description}" if option.description else line
            )
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def ask_user_question_hook(
    payload: PreToolUsePayload, check: Checker
) -> HookOutput | None:
    """Deny an ``AskUserQuestion`` call whose question fails a check."""
    if payload.tool_name != "AskUserQuestion":
        return None
    text = render_ask_user_question(
        AskUserQuestionInput.model_validate(payload.tool_input)
    )
    if not text.strip():
        return None
    report = check(text, ItemKind.QUESTION)
    if not report.blocked:
        return _with_warnings({}, report)
    return _with_warnings(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": report.render_findings(),
            }
        },
        report,
    )
