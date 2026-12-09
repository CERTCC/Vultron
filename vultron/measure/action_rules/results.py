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
"""What the comparison of authored rules with case advice finds (ADR-0216,
SHD-05-010): each result's kind, the result, and the comparison at one
position.  :mod:`.compare` makes them.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from fractions import Fraction
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, model_validator

from vultron.measure.action_rules.model import AuthoredRule, Position
from vultron.measure.advice.bands import Band, Part
from vultron.measure.preferences import EmbargoTermsMark, TermsMark
from vultron.primitives import NonEmptyString


class ResultKind(StrEnum):
    """What the comparison finds for one rule, or one option, at a position."""

    AGREEMENT = "agreement"
    RULE_DISAGREEMENT = "rule disagreement"
    MISPLACED_RULE = "misplaced rule"
    UNSCORED_RULE = "unscored rule"
    UNCLAIMED_OPTION = "unclaimed option"


#: The results the case shadow tool and the docs page flag: an authoring
#: error, or a claim the bands contradict (SHD-06-003).
FLAGGED: frozenset[ResultKind] = frozenset(
    {ResultKind.RULE_DISAGREEMENT, ResultKind.MISPLACED_RULE}
)

#: The results that carry a band, the deciding part and the named changes.
_BANDED = frozenset({ResultKind.AGREEMENT, ResultKind.RULE_DISAGREEMENT})

NO_STATE_CHANGE = "the action changes no state here"
"""Why a rule whose action changes no state at a position is unscored."""

FORCED_STEP = "not measured: this step happens anyway"
"""Why a rule joined to a step the state model forces next is unscored, such
as notifying a vendor that public awareness forces to become aware, or a
publication beside a public exploit and an unaware public (#6676, D19;
SHD-05-030)."""

NOT_MEASURED = "not measured: the rule names no desideratum"
"""Why a rule whose reason is not a desideratum is unscored (SHD-05-028)."""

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


class DesideratumShift(BaseModel):
    """The vendor's change in one desideratum a rule names.

    Fields:
        desideratum: The desideratum, by plain name.
        change: The change in its expected outcome.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    desideratum: NonEmptyString
    change: Fraction


class RuleResult(BaseModel):
    """One result of the comparison at one position.

    Fields:
        kind: The result.
        vendor: The vendor whose position it is.
        rule: The authored rule; ``None`` only for an unclaimed option.
        proposal: The open proposal a rule with a proposal part matched.
        option: The option joined: the rule's option, or the option its action is
            here; ``None`` for an action that changes no state, or one
            whose step the state model forces next.
        participant: The participant who makes the joined option.
        band: The option's band for the vendor, for an agreement, a rule
            disagreement and an unclaimed option.
        deciding_part: The part that decides that band.
        deciding_size: That part's size.
        changes: For an agreement and a rule disagreement, the vendor's
            change in each desideratum the rule names (SHD-05-012).
        blind_spot: For a rule disagreement, the issue its rule cites as a
            chance-model blind spot (SHD-05-014).
        terms_mark: For a terms-goal rule, the terms mark of the decision it
            names, which gives the result in place of a band (SHD-05-034).
        reason: Why a misplaced rule is misplaced, or why an unscored rule
            has no band.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ResultKind
    vendor: NonEmptyString
    rule: AuthoredRule | None = None
    proposal: NonEmptyString | None = None
    option: NonEmptyString | None = None
    participant: NonEmptyString | None = None
    band: Band | None = None
    deciding_part: Part | None = None
    deciding_size: Fraction | None = None
    changes: tuple[DesideratumShift, ...] = ()
    blind_spot: int | None = None
    terms_mark: EmbargoTermsMark | None = None
    reason: NonEmptyString | None = None

    @model_validator(mode="after")
    def _fields_fit_the_kind(self) -> RuleResult:
        problems: list[str] = []
        unclaimed = self.kind is ResultKind.UNCLAIMED_OPTION
        if (self.rule is None) != unclaimed:
            problems.append("only an unclaimed option has no rule")
        termed = self.terms_mark is not None
        scored = (self.kind in _BANDED and not termed) or unclaimed
        if scored != (self.band is not None):
            problems.append(
                "an agreement, a rule disagreement and an unclaimed option"
                " carry a band or a terms mark, and nothing else a band"
            )
        mark = self.terms_mark
        if mark is not None and TERMS_KINDS[mark.mark] is not self.kind:
            problems.append("a terms mark gives the result its kind")
        if scored and (self.deciding_part is None or self.option is None):
            problems.append("a banded result names its option and its part")
        if self.kind not in _BANDED and self.changes:
            problems.append("only a banded rule result carries its changes")
        if self.blind_spot is not None and (
            self.kind is not ResultKind.RULE_DISAGREEMENT
        ):
            problems.append("only a rule disagreement carries a blind spot")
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
    """The comparison at one vendor's position.

    Fields:
        position: The position.
        results: One result for each matching rule (once for each open
            proposal it matches) in rule order, then each unclaimed option.
        undecided: Each rule undecided here, in rule order (SHD-05-003).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    position: Position
    results: tuple[RuleResult, ...] = ()
    undecided: tuple[AuthoredRule, ...] = ()


__all__ = [
    "CONSENT_UNDECIDED",
    "FLAGGED",
    "FORCED_STEP",
    "NOT_MEASURED",
    "NO_STATE_CHANGE",
    "NO_TERMS_DECISION",
    "TERMS_KINDS",
    "TERMS_UNDECIDED",
    "DesideratumShift",
    "PointComparison",
    "ResultKind",
    "RuleResult",
]
