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
"""The terms mark of one embargo decision (ADR-0230).

Each proposal, and each Case Owner decision on one, gets one mark: good, bad
or no mark, from the end times the case event history records
(``notes/embargo-terms.md`` § "The Marks for Each Decision").  A
:class:`EmbargoTermsMark` holds the mark, the rule that gave it and the facts
the rule read, so a reader, or a later check, can see why.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from fractions import Fraction

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    model_validator,
)

from vultron.core.models._helpers import timestamp_serializer
from vultron.core.models.ledger_position import EMPTY_LEDGER_LOG_INDEX
from vultron.primitives import NonEmptyString

#: The extension threshold: once every vendor's fix is ready, an extension
#: that adds more than this is bad to propose or accept and good to reject
#: (CEH-09-009).  A choice of this prototype, not a protocol rule; a caller
#: passes another to :func:`~vultron.measure.preferences.path_preferences`.
EMBARGO_EXTENSION_THRESHOLD = timedelta(days=30)

#: The small-extension share: while some vendor's fix is not ready, an
#: extension is small when the time it adds past the end time of the case's
#: first activated embargo is at most this share of that embargo's length
#: (CEH-09-020, CEH-09-023).  A choice of this prototype, not a protocol rule.
SMALL_EXTENSION_SHARE = Fraction(1, 4)

#: The quorum share: a Case Owner decision on an extension is quorum-agreed
#: when at least this share of the counted participants agreed to it
#: (VP-14-016, CEH-09-024, CEH-09-028).  One means every counted
#: participant; the production value is an open policy question.
EXTENSION_QUORUM_SHARE = Fraction(1)


class ExtensionShares(BaseModel):
    """The two shares that make an extension reasonable while some vendor's
    fix is not ready (VP-14-009, VP-14-016).

    Fields:
        small_extension_share: How much of the first activated embargo's
            length an extension may add, in total, and still be small.
            Not negative.
        quorum_share: How much of the counted participants must agree to
            an extension for a Case Owner decision on it to be
            quorum-agreed.  More than zero and at most one.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    small_extension_share: Fraction = Field(
        default=SMALL_EXTENSION_SHARE, ge=0
    )
    quorum_share: Fraction = Field(default=EXTENSION_QUORUM_SHARE, gt=0, le=1)


class TermsDecision(StrEnum):
    """The decision a terms mark judges."""

    #: Any participant proposes an embargo or a revision (``em.propose``).
    PROPOSE = "propose"
    #: The Case Owner accepts one, activating it (``em.accept``).
    ACCEPT = "accept"
    #: The Case Owner rejects one (``em.reject``).
    REJECT = "reject"


class TermsMark(StrEnum):
    """The mark a decision gets by its terms."""

    GOOD = "good"
    BAD = "bad"
    #: The table gives no mark: the decision turns on why, or on how long,
    #: which the case does not record.
    NO_MARK = "no_mark"


class TermsRelation(StrEnum):
    """How the terms compare with the embargo they are judged against."""

    #: No embargo was in force: a first proposal.
    FIRST = "first"
    #: The terms end later than the embargo in force.
    EXTENSION = "extension"
    #: The terms end earlier than the embargo in force.
    SHORTENING = "shortening"
    #: The terms end when the embargo in force ends.
    SAME_END = "same_end"
    #: The terms, or the embargo in force, state no end time.
    UNKNOWN = "unknown"


class TermsRule(StrEnum):
    """The rule of ``notes/embargo-terms.md`` that gave the mark: a row of
    the marks table, or a rule that leaves a decision unmarked."""

    #: Reject the only proposal, no embargo in force.
    REJECT_ONLY_PROPOSAL = "reject_only_proposal"
    #: Propose or accept a first proposal.
    FIRST_PROPOSAL = "first_proposal"
    #: Propose or accept an extension.
    EXTENSION = "extension"
    #: Reject an extension.
    REJECT_EXTENSION = "reject_extension"
    #: Propose or accept a shortening.
    SHORTENING = "shortening"
    #: Reject a shortening.
    REJECT_SHORTENING = "reject_shortening"
    #: Propose or accept terms past one year: bad over every other rule.
    PAST_ONE_YEAR = "past_one_year"
    #: Reject terms past one year: good over every other rule.
    REJECT_PAST_ONE_YEAR = "reject_past_one_year"
    #: With no embargo in force, a Case Owner decision on an open first
    #: proposal that does not end earliest (EP-08-001).
    LATER_FIRST_PROPOSAL = "later_first_proposal"
    #: A rejection of a revision that was open when the Case Owner rejected
    #: another revision of the same embargo in force (EP-08-005).
    LATER_REJECTION = "later_rejection"
    #: Anything the table does not list.
    NOT_LISTED = "not_listed"


#: The rules that never give a mark.
UNMARKED_RULES = frozenset(
    {
        TermsRule.LATER_FIRST_PROPOSAL,
        TermsRule.LATER_REJECTION,
        TermsRule.NOT_LISTED,
    }
)

_PROPOSE_OR_ACCEPT = frozenset({TermsDecision.PROPOSE, TermsDecision.ACCEPT})
_REJECT = frozenset({TermsDecision.REJECT})

#: The decisions each rule judges.
DECISIONS_OF: dict[TermsRule, frozenset[TermsDecision]] = {
    TermsRule.REJECT_ONLY_PROPOSAL: _REJECT,
    TermsRule.FIRST_PROPOSAL: _PROPOSE_OR_ACCEPT,
    TermsRule.EXTENSION: _PROPOSE_OR_ACCEPT,
    TermsRule.REJECT_EXTENSION: _REJECT,
    TermsRule.SHORTENING: _PROPOSE_OR_ACCEPT,
    TermsRule.REJECT_SHORTENING: _REJECT,
    TermsRule.PAST_ONE_YEAR: _PROPOSE_OR_ACCEPT,
    TermsRule.REJECT_PAST_ONE_YEAR: _REJECT,
    TermsRule.LATER_FIRST_PROPOSAL: frozenset(
        {TermsDecision.ACCEPT, TermsDecision.REJECT}
    ),
    TermsRule.LATER_REJECTION: _REJECT,
    TermsRule.NOT_LISTED: frozenset(TermsDecision),
}


def added_time(
    relation: TermsRelation,
    end_time: datetime | None,
    in_force_end_time: datetime | None,
) -> timedelta | None:
    """The time an extension adds: its end time less that of the embargo in
    force (CEH-09-015); ``None`` for anything but an extension."""
    if (
        relation is not TermsRelation.EXTENSION
        or end_time is None
        or in_force_end_time is None
    ):
        return None
    return end_time - in_force_end_time


class EmbargoTermsMark(BaseModel):
    """The terms mark of one proposal or Case Owner decision (ADR-0230).

    Fields:
        decision: What was decided.
        embargo_id: The embargo proposed, accepted or rejected.
        decided_by: The proposer of a proposal, or the actor whose entry
            recorded a rejection (CEH-04-025); ``None`` for an acceptance,
            whose start event names no actor.
        log_index: The entry recording the decision.
        committed_at: That entry's commit stamp, from the CASE_MANAGER's
            clock (CLP-14-003); one year is counted from it.
        view_log_index: The entry the decision is judged at: for a
            proposal, the one its ``ledgerPosition`` names, or its own when
            it has none or a split one; for a Case Owner decision, its own.
            ``-1`` is a proposer that held no entry.
        end_time: The end time of the terms, or ``None`` when the history
            states none.
        in_force: The embargo in force at the view, or ``None``.
        in_force_end_time: That embargo's end time, when it states one.
        relation: How the terms compare with the embargo in force.
        fixes_ready: Whether every vendor was at ``VF`` at the view.
        past_one_year: Whether the terms end more than one year after
            :attr:`committed_at` (VP-05-002).
        small: Whether the terms are a small extension: one ending at most
            the small-extension share of the case's first activated
            embargo's length past that embargo's end time (CEH-09-020).
        quorum_agreed: Whether, at a Case Owner decision on an extension,
            the quorum share of the counted participants held an
            ``AGREED`` consent row for it (CEH-09-024).  Never for a
            proposal, judged before anyone else answered.
        rule: The rule that gave the mark.
        mark: Good, bad or no mark.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    decision: TermsDecision
    embargo_id: NonEmptyString
    decided_by: NonEmptyString | None = None
    log_index: int = Field(ge=0)
    committed_at: datetime
    view_log_index: int = Field(ge=EMPTY_LEDGER_LOG_INDEX)
    end_time: datetime | None = None
    in_force: NonEmptyString | None = None
    in_force_end_time: datetime | None = None
    relation: TermsRelation
    fixes_ready: bool
    past_one_year: bool
    small: bool = False
    quorum_agreed: bool = False
    rule: TermsRule
    mark: TermsMark

    _serialize_times = timestamp_serializer(
        "committed_at", "end_time", "in_force_end_time"
    )

    @computed_field
    @property
    def added(self) -> timedelta | None:
        """The time an extension adds: its end time less that of the
        embargo in force; ``None`` for anything but an extension."""
        return added_time(self.relation, self.end_time, self.in_force_end_time)

    @model_validator(mode="after")
    def _facts_agree(self) -> EmbargoTermsMark:
        """Refuse a record whose facts contradict one another."""
        problems: list[str] = []
        if self.view_log_index > self.log_index:
            problems.append("the view comes after the decision")
        if self.decision is not TermsDecision.PROPOSE and (
            self.view_log_index != self.log_index
        ):
            problems.append("a Case Owner decision is judged at its own entry")
        if (self.in_force is None) != (self.relation is TermsRelation.FIRST):
            problems.append("a first proposal is one with no embargo in force")
        if self.in_force is None and self.in_force_end_time is not None:
            problems.append("no embargo in force has no end time")
        if self.past_one_year and self.end_time is None:
            problems.append("terms past one year state their end time")
        problems.extend(self._reasonable_problems())
        if self.decision not in DECISIONS_OF[self.rule]:
            problems.append(
                f"the {self.rule} rule does not judge a {self.decision}"
            )
        if self.rule in UNMARKED_RULES and self.mark is not TermsMark.NO_MARK:
            problems.append(f"the {self.rule} rule gives no mark")
        if self.past_one_year != (
            self.rule
            in {TermsRule.PAST_ONE_YEAR, TermsRule.REJECT_PAST_ONE_YEAR}
        ):
            problems.append("terms past one year take the past-one-year rows")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _reasonable_problems(self) -> list[str]:
        """Only an extension is small or quorum-agreed, and only a Case
        Owner decision on one is quorum-agreed."""
        problems: list[str] = []
        if (self.small or self.quorum_agreed) and (
            self.relation is not TermsRelation.EXTENSION
        ):
            problems.append("only an extension is small or quorum-agreed")
        if self.quorum_agreed and self.decision is TermsDecision.PROPOSE:
            problems.append("a proposal is never quorum-agreed")
        return problems


__all__ = [
    "EMBARGO_EXTENSION_THRESHOLD",
    "EXTENSION_QUORUM_SHARE",
    "SMALL_EXTENSION_SHARE",
    "EmbargoTermsMark",
    "ExtensionShares",
    "TermsDecision",
    "TermsMark",
    "TermsRelation",
    "TermsRule",
    "added_time",
]
