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
"""The verdict types the two readers return (#6832 decision 11).

A reader returns findings; this module decides what they mean. The cold reader
blocks on any finding. The premise checker lists every factual claim it
checked and blocks only on a false or half-true one, so a claim it could not
verify lets the item through. A reader that fails to answer (timeout, no model
access, an answer that is not the agreed shape) lets the item through with a
warning, so the check never stalls an agent.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vultron.primitives import NonEmptyString


class ItemKind(StrEnum):
    """What the maintainer is about to read.

    A question (one ending a reply, or an ``AskUserQuestion`` call) and a
    queue item each ask for a decision, so the cold reader checks that the
    decision, its stakes and why it is not decided a level higher are stated.
    A group brief asks for nothing; it is checked only for jargon and bare IDs.
    """

    QUESTION = "question"
    ITEM = "item"
    BRIEF = "brief"

    @property
    def asks_for_decision(self) -> bool:
        return self is not ItemKind.BRIEF


class FindingReason(StrEnum):
    """Why a reader sends the item back."""

    NO_DECISION = "no-decision"
    NO_STAKES = "no-stakes"
    NO_HIGHER_LEVEL = "no-higher-level"
    JARGON = "jargon"
    BARE_ID = "bare-id"
    FALSE_PREMISE = "false-premise"
    HALF_TRUE_PREMISE = "half-true-premise"


#: What each reason asks the agent to fix, in the words the agent reads.
REASON_TEXT: dict[FindingReason, str] = {
    FindingReason.NO_DECISION: "does not say what is to be decided",
    FindingReason.NO_STAKES: "does not say why the decision matters",
    FindingReason.NO_HIGHER_LEVEL: (
        "does not say why it cannot be decided one level higher"
        " (the intent question underneath)"
    ),
    FindingReason.JARGON: (
        "uses a term the reader has not seen explained"
        " (quoted rule text with no concrete example counts)"
    ),
    FindingReason.BARE_ID: "names an ID without saying what it is",
    FindingReason.FALSE_PREMISE: "rests on a claim the repository contradicts",
    FindingReason.HALF_TRUE_PREMISE: (
        "rests on a claim that holds only in part"
    ),
}

#: The reasons the cold reader may report for an item that asks for a decision.
DECISION_REASONS = (
    FindingReason.NO_DECISION,
    FindingReason.NO_STAKES,
    FindingReason.NO_HIGHER_LEVEL,
)

#: The reasons the cold reader may report for any item.
WORDING_REASONS = (FindingReason.JARGON, FindingReason.BARE_ID)


class Finding(BaseModel):
    """One reason a reader sends the item back."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reason: FindingReason
    excerpt: NonEmptyString | None = Field(
        default=None, description="The words in the item the finding is about."
    )
    explanation: NonEmptyString
    evidence: NonEmptyString | None = Field(
        default=None,
        description="What the premise checker found in the repository.",
    )

    def render(self) -> str:
        line = f"- [{self.reason.value}] {REASON_TEXT[self.reason]}"
        if self.excerpt:
            line += f': "{self.excerpt}"'
        line += f". {self.explanation}"
        if self.evidence:
            line += f" Evidence: {self.evidence}"
        return line


class ReaderName(StrEnum):
    COLD_READER = "cold reader"
    PREMISE_CHECKER = "premise checker"


class ReaderOutcome(BaseModel):
    """What one reader concluded, or why it could not.

    ``error`` means the reader gave no verdict, so it carries no findings.
    ``warning`` notes part of an answer that was set aside (such as a finding
    with a reason not checked for this kind) while the rest still counts.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    reader: ReaderName
    findings: tuple[Finding, ...] = ()
    error: NonEmptyString | None = None
    warning: NonEmptyString | None = None
    models: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _error_has_no_findings(self) -> Self:
        if self.error is not None and self.findings:
            raise ValueError("a reader that failed reports no findings")
        return self

    @property
    def blocked(self) -> bool:
        return self.error is None and bool(self.findings)


class CheckReport(BaseModel):
    """Both readers' outcomes for one item."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: ItemKind
    outcomes: tuple[ReaderOutcome, ...]

    @property
    def blocked(self) -> bool:
        return any(outcome.blocked for outcome in self.outcomes)

    @property
    def warnings(self) -> tuple[str, ...]:
        warnings: list[str] = []
        for o in self.outcomes:
            if o.error is not None:
                warnings.append(
                    f"ask-check: the {o.reader.value} could not check this"
                    f" {self.kind.value} and let it through: {o.error}"
                )
            if o.warning is not None:
                warnings.append(f"ask-check: the {o.reader.value} {o.warning}")
        return tuple(warnings)

    def render_findings(self) -> str:
        """The text handed back to the agent for its rewrite."""
        lines = [
            f"ask-check sent this {self.kind.value} back before it reached the"
            " maintainer. Rewrite it so a reader with none of this session's"
            " context can answer it, and correct any claim the repository"
            " contradicts:",
        ]
        for outcome in self.outcomes:
            if not outcome.blocked:
                continue
            lines.append(f"The {outcome.reader.value} found:")
            lines.extend(finding.render() for finding in outcome.findings)
        return "\n".join(lines)
