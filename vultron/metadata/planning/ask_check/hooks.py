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
"""Claude Code hook adapters: the ``Stop`` hook and the ``AskUserQuestion`` hook.

Both read the hook's JSON payload, pick out the question the maintainer is
asked, run the check, and return the JSON Claude Code reads back (or ``None``
for "let it through, say nothing"). They are wired in ``.claude/settings.json``.

- ``Stop`` checks a reply only when it ends with a question
  (:func:`ends_with_question`); a reply that asks nothing costs no model call.
  The reply is already on screen when ``Stop`` fires, so the check cannot
  hide it: a blocked reply goes back to the agent as the ``reason``, and the
  agent posts a rewrite before the turn ends and the maintainer answers. After
  :data:`MAX_STOP_BLOCKS` blocks in a row for one session the next rewrite
  goes through unchecked, with a warning, so a question the agent cannot fix
  neither loops nor pays for a check whose verdict would be ignored.
- ``PreToolUse`` on ``AskUserQuestion`` checks the rendered question and its
  options before the maintainer sees them; a blocked call is denied with the
  findings as the reason.

A check that cannot run lets the text through with a ``systemMessage`` warning
(#6836).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from vultron.metadata.planning.ask_check.models import CheckReport, ItemKind

#: Check one text of one kind; the CLI binds the model call and repo root.
Checker = Callable[[str, ItemKind], CheckReport]

#: Hook output: the JSON object Claude Code reads from the hook's stdout.
HookOutput = dict[str, object]

#: Consecutive ``Stop`` blocks per session before a reply goes through anyway.
MAX_STOP_BLOCKS = 2

_FENCE = re.compile(r"^\s*(```|~~~)")
_QUESTION_LINE = re.compile(r"^\s*[*_]*Question:", re.MULTILINE)
#: An inline code span: a run of backticks, the code, the same run again.
#: A span may wrap onto the next line of its paragraph, as CommonMark allows.
_INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`)[\s\S]+?(?<!`)\1(?!`)")
#: A bare URL, its scheme in either case. A balanced ``(...)`` is part of
#: it, as in a Wikipedia path. It ends on a character that cannot close a
#: sentence, so the ``?`` that ends "did you read https://example.org/a?"
#: stays in the prose.
_URL_CHAR = r"[^\s<>()\[\]`]"
_URL_PARENS = r"\([^\s<>()\[\]`]*\)"
_URL = re.compile(
    rf"https?://(?:{_URL_PARENS}|{_URL_CHAR})*"
    rf"(?:{_URL_PARENS}|[^\s<>()\[\]`.,;:!?'\"])",
    re.IGNORECASE,
)


class _HookPayload(BaseModel):
    """Claude Code's payloads; fields this module does not read are ignored."""

    model_config = ConfigDict(extra="ignore")


#: A session id becomes a file name, so it may hold no path separator or dot.
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]+$"


class StopPayload(_HookPayload):
    session_id: str = Field(pattern=SESSION_ID_PATTERN)
    transcript_path: str | None = None
    stop_hook_active: bool = False
    last_assistant_message: str | None = None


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


class _ContentBlock(_HookPayload):
    type: str
    text: str | None = None


class _Message(_HookPayload):
    content: str | list[_ContentBlock] = ""

    def texts(self) -> list[str]:
        if isinstance(self.content, str):
            return [self.content]
        return [b.text for b in self.content if b.type == "text" and b.text]


class _TranscriptEntry(_HookPayload):
    type: str = ""
    message: _Message | None = None


def _prose_lines(text: str) -> list[str]:
    """``text``'s lines outside fenced code blocks."""
    lines: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        match = _FENCE.match(line)
        if match:
            marker = match.group(1)
            if fence is None:
                fence = marker
            elif marker == fence:
                fence = None
            continue
        if fence is None:
            lines.append(line)
    return lines


def _without_code_and_urls(paragraph: str) -> str:
    """``paragraph`` with its inline code spans and URLs removed."""
    return _URL.sub("", _INLINE_CODE.sub("", paragraph))


def ends_with_question(text: str) -> bool:
    """Whether a reply asks the maintainer something.

    True when the reply's last paragraph outside code blocks contains a
    question mark, or any line opens a ``Question:`` block (the form a
    sub-agent hands a decision back in). A question mark inside inline code
    (`` `a ? b : c` ``) or a URL's query string asks nothing, so it is not
    counted. Only a URL with its ``http://`` or ``https://`` scheme is
    recognized; a bare ``www.example.org/?q=1`` still counts as a question.
    A backtick with no closing run opens no code span, so a ``?`` after it
    still counts.
    """
    prose = _prose_lines(text)
    if _QUESTION_LINE.search("\n".join(prose)):
        return True
    paragraphs = "\n".join(prose).strip().split("\n\n")
    return (
        "?" in _without_code_and_urls(paragraphs[-1]) if paragraphs else False
    )


def last_reply_from_transcript(transcript: Path) -> str:
    """The text of the agent's final reply: its messages since the last user turn."""
    lines = transcript.read_text(encoding="utf-8").splitlines()
    entries = [
        _TranscriptEntry.model_validate_json(line)
        for line in lines
        if line.strip()
    ]
    texts: list[str] = []
    for entry in reversed(entries):
        if entry.type == "user":
            break
        if entry.type == "assistant" and entry.message is not None:
            texts[:0] = entry.message.texts()
    return "\n\n".join(texts)


def last_reply(payload: StopPayload) -> str:
    """The reply a ``Stop`` payload ends with, from the payload or its transcript."""
    if payload.last_assistant_message is not None:
        return payload.last_assistant_message
    if payload.transcript_path:
        return last_reply_from_transcript(Path(payload.transcript_path))
    return ""


def _with_warnings(
    output: HookOutput, report: CheckReport
) -> HookOutput | None:
    if report.warnings:
        output["systemMessage"] = "\n".join(report.warnings)
    return output or None


def stop_hook(
    payload: StopPayload, check: Checker, state_dir: Path
) -> HookOutput | None:
    """Check a reply that ends with a question; block it on any finding.

    The block count is read before the check runs: a rewrite that would be
    let through whatever the readers say costs no check. A reply that asks
    nothing ends the run of blocks, so its count is cleared too.
    """
    reply = last_reply(payload)
    counter = state_dir / f"{payload.session_id}.stop-blocks"
    if not ends_with_question(reply):
        counter.unlink(missing_ok=True)
        return None
    blocks = 0
    if payload.stop_hook_active and counter.exists():
        blocks = int(counter.read_text(encoding="utf-8").strip() or 0)
    if blocks >= MAX_STOP_BLOCKS:
        counter.unlink(missing_ok=True)
        output: HookOutput = {
            "systemMessage": (
                f"ask-check: this question was sent back {blocks} times;"
                " the rewrite goes through unchecked."
            )
        }
        return output
    report = check(reply, ItemKind.QUESTION)
    if not report.blocked:
        counter.unlink(missing_ok=True)
        return _with_warnings({}, report)
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    counter.write_text(str(blocks + 1), encoding="utf-8")
    return _with_warnings(
        {"decision": "block", "reason": report.render_findings()}, report
    )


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
