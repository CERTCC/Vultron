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
"""What the two readers are told, and the answer shape each must return.

The rules the cold reader applies are those of
``.agents/skills/shared/asking-the-user.md`` §§ 2-5 and the two checks of
#6832 decision 11; the prompts say them in full, because the reader has no
access to that file.
"""

from __future__ import annotations

from collections.abc import Mapping

from vultron.metadata.planning.ask_check.models import (
    DECISION_REASONS,
    WORDING_REASONS,
    FindingReason,
    ItemKind,
)

COLD_READER_SYSTEM = """\
You are a careful reader who has seen nothing of the work that produced the
text you are given: not the code, not the conversation, not the project's
documents. The text is about to be shown to the maintainer of a software
project, who must answer or act on it without asking anyone what it means.
Your job is to find what would stop that reader from understanding it.

Report only real obstacles. A text with none gets an empty findings list.
Each finding quotes the exact words it is about in "excerpt" and says in one
or two sentences what is missing or unclear in "explanation".
"""

_WORDING_RULES = """\
- "jargon": a term the text uses without explaining it, and that a reader
  outside this project would not know. Code names (class, function, file,
  field or variable names), terms the project coined, and unexpanded
  abbreviations count. Ordinary software terms (pull request, test, branch,
  commit, API) and ordinary vulnerability-disclosure terms (vendor, reporter,
  embargo, case, coordinator) do not. Rule text quoted word for word counts as
  jargon unless a concrete example of what the rule means sits beside it.
- "bare-id": an identifier (an issue or pull request number such as #123, a
  requirement ID made of a letter code and two numbers, a decision record
  number such as "ADR" and four digits) with no words beside it saying what
  that item is or says.
"""

_DECISION_RULES = """\
- "no-decision": the text does not make clear the one thing the reader is
  asked to decide, and the choices.
- "no-stakes": the text does not say why the decision matters: what changes,
  and for whom, depending on the answer.
- "no-higher-level": the text does not say why the decision cannot be made
  one level up, at the level of intent (what the work is for), or does not
  ask that higher question itself. A narrow question about how to build
  something, when the purpose behind it would settle it, fails this check.
"""

PREMISE_CHECKER_SYSTEM = """\
You check the facts a text rests on against a software repository. The
current directory is a copy of the repository's main branch at the commit
the request names; read it with your tools. A claim about what is on main,
or what has been built or merged, is judged against this copy. The text is
about to be shown to the project's maintainer, who will make a decision based
on it, so a false premise leads to a wrong decision.

List each factual claim the text makes about the system: what the code,
tests, specifications, notes, decision records or documentation say or do.
Skip opinions, recommendations, plans and claims about the future. For each
claim, search the repository and classify it:

- "true": the repository supports it;
- "false": the repository contradicts it;
- "half-true": it holds only in part, only in some cases, or is overstated
  (for example, "the parser drops X" when only three of its callers lose X);
- "unverifiable": the repository cannot settle it (for example, a claim
  about a GitHub issue or a past conversation).

Cite the evidence as file:line with a short quote for every claim you
classify "true", "false" or "half-true", and say in "explanation" what the
evidence shows. For an "unverifiable" claim, "evidence" may be empty.
"""


def _wrap(text: str) -> str:
    return f"<text>\n{text}\n</text>"


def cold_reader_prompt(text: str, kind: ItemKind) -> str:
    rules = (
        _DECISION_RULES + _WORDING_RULES
        if kind.asks_for_decision
        else _WORDING_RULES
    )
    what = {
        ItemKind.QUESTION: "a question the maintainer is asked to answer",
        ItemKind.ITEM: "a decision an agent made, queued for the maintainer to review",
        ItemKind.BRIEF: "a short brief introducing a group of decisions",
    }[kind]
    return (
        f"The text below is {what}. Report a finding for each of these"
        f" problems you find, using the reason given in quotes:\n\n{rules}\n"
        f"{_wrap(text)}\n"
    )


def premise_checker_prompt(text: str, kind: ItemKind, revision: str) -> str:
    return (
        f"The current directory holds main at commit {revision}."
        f" Check every factual claim this {kind.value} rests on.\n\n"
        f"{_wrap(text)}\n"
    )


def cold_reader_reasons(kind: ItemKind) -> tuple[FindingReason, ...]:
    if kind.asks_for_decision:
        return DECISION_REASONS + WORDING_REASONS
    return WORDING_REASONS


def cold_reader_schema(kind: ItemKind) -> Mapping[str, object]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["findings"],
        "properties": {
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["reason", "excerpt", "explanation"],
                    "properties": {
                        "reason": {
                            "type": "string",
                            "enum": [
                                r.value for r in cold_reader_reasons(kind)
                            ],
                        },
                        "excerpt": {"type": "string"},
                        "explanation": {"type": "string"},
                    },
                },
            }
        },
    }


PREMISE_STATUSES = ("true", "false", "half-true", "unverifiable")

PREMISE_CHECKER_SCHEMA: Mapping[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["claims"],
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["claim", "status", "evidence", "explanation"],
                "properties": {
                    "claim": {"type": "string"},
                    "status": {
                        "type": "string",
                        "enum": list(PREMISE_STATUSES),
                    },
                    "evidence": {"type": "string"},
                    "explanation": {"type": "string"},
                },
            },
        }
    },
}

#: The read-only tools the premise checker may use.
PREMISE_CHECKER_TOOLS = ("Read", "Grep", "Glob")
