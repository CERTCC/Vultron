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
"""What checking a terms-goal rule on a live case finds (ADR-0230,
SHD-05-034): each result's kind, the result, and the results at one
position.  :mod:`.terms_check` makes them.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, model_validator

from vultron.measure.action_rules.kinds import FORCED_STEP, NO_STATE_CHANGE
from vultron.measure.action_rules.model import AuthoredRule, Position
from vultron.measure.preferences import EmbargoTermsMark, TermsMark
from vultron.primitives import NonEmptyString


class ResultKind(StrEnum):
    """What the terms check finds for one rule at a position."""

    AGREEMENT = "agreement"
    RULE_DISAGREEMENT = "rule disagreement"
    MISPLACED_RULE = "misplaced rule"
    UNSCORED_RULE = "unscored rule"


#: The results the case shadow tool flags: an authoring error, or a
#: decision its terms mark calls bad (SHD-06-009).
FLAGGED: frozenset[ResultKind] = frozenset(
    {ResultKind.RULE_DISAGREEMENT, ResultKind.MISPLACED_RULE}
)

NO_TERMS_DECISION = "the case records no such decision made from this point"
"""Why a terms-goal rule has no terms mark to be judged on (SHD-05-034)."""

CONSENT_UNDECIDED = (
    "the reading holds no consent state, and the rule's pattern reads it"
)
"""Why a rule with a PEC part is undecided (SHD-05-003)."""

TERMS_UNDECIDED = (
    "the reading holds no dates, and the rule's terms goal reads them"
)
"""Why a terms-goal rule is undecided (SHD-06-008)."""

#: The result each terms mark gives a terms-goal rule (SHD-05-034).
TERMS_KINDS: Mapping[TermsMark, ResultKind] = MappingProxyType(
    {
        TermsMark.GOOD: ResultKind.AGREEMENT,
        TermsMark.BAD: ResultKind.RULE_DISAGREEMENT,
        TermsMark.NO_MARK: ResultKind.UNSCORED_RULE,
    }
)


class RuleResult(BaseModel):
    """One terms-goal rule's result at one position.

    Fields:
        kind: The result.
        vendor: The vendor whose position it is.
        rule: The authored rule.
        proposal: The embargo proposal whose terms mark judges the rule;
            ``None`` for a result no terms mark gives.
        option: The option the rule's action is here; ``None`` for an action
            that changes no state, or one whose step the state model forces
            next.
        participant: The participant who makes the option.
        terms_mark: The terms mark of the decision the rule names, which
            gives an agreement or a rule disagreement (SHD-05-034).
        reason: Why a misplaced rule is misplaced, or why an unscored rule
            has no terms mark.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ResultKind
    vendor: NonEmptyString
    rule: AuthoredRule
    proposal: NonEmptyString | None = None
    option: NonEmptyString | None = None
    participant: NonEmptyString | None = None
    terms_mark: EmbargoTermsMark | None = None
    reason: NonEmptyString | None = None

    @model_validator(mode="after")
    def _fields_fit_the_kind(self) -> RuleResult:
        problems: list[str] = []
        judged = self.kind in (
            ResultKind.AGREEMENT,
            ResultKind.RULE_DISAGREEMENT,
        )
        mark = self.terms_mark
        if judged and mark is None:
            problems.append(
                "an agreement and a rule disagreement carry a terms mark"
            )
        if mark is not None and TERMS_KINDS[mark.mark] is not self.kind:
            problems.append("a terms mark gives the result its kind")
        needs_reason = self.kind in (
            ResultKind.MISPLACED_RULE,
            ResultKind.UNSCORED_RULE,
        )
        if needs_reason != (self.reason is not None):
            problems.append(
                "a misplaced or unscored rule says why, and nothing else does"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self


class PointComparison(BaseModel):
    """The terms check at one vendor's position.

    Fields:
        position: The position.
        results: One result for each matching terms-goal rule (once for each
            decision it names made from the point) in rule order.
        undecided: Each terms-goal rule undecided here, in rule order
            (SHD-05-003, SHD-06-008).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    position: Position
    results: tuple[RuleResult, ...] = ()
    undecided: tuple[AuthoredRule, ...] = ()


__all__ = [
    "CONSENT_UNDECIDED",
    "FLAGGED",
    "FORCED_STEP",
    "NO_STATE_CHANGE",
    "NO_TERMS_DECISION",
    "TERMS_KINDS",
    "TERMS_UNDECIDED",
    "PointComparison",
    "ResultKind",
    "RuleResult",
]
