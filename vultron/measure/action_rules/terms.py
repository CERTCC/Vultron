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
"""The terms marks a live case's terms check judges its terms-goal rules on
(ADR-0230, SHD-05-034).

A terms-goal rule names a decision the terms check marks: a proposal, or the
Case Owner's acceptance or rejection of one.  At a point of a live case, the
decision the rule names is the one the case records as made from that
point: judged on the case as it stood just after the point's entry.

* A Case Owner decision is judged at its own entry, on the case before it,
  so it is made from the point when its entry is the next one.
* A proposal is judged on its proposer's view, the entry its
  ``ledgerPosition`` names, or its own entry when it has none (CEH-09).

The marks come from the whole case, read through
:meth:`~vultron.measure.preferences.CasePathCounts.terms_mark_of` and
:attr:`~vultron.measure.preferences.CasePathCounts.terms_marks`: a decision
made from an earlier point is recorded after it.  A point of the one-vendor
model holds no dates, so it has no reading, and a terms-goal rule is
undecided there (SHD-06-008).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from vultron.core.models.ledger_position import EMPTY_LEDGER_LOG_INDEX
from vultron.measure.preferences import (
    CasePathCounts,
    EmbargoTermsMark,
    TermsDecision,
)


def made_from(mark: EmbargoTermsMark, after: int) -> bool:
    """Whether *mark*'s decision is judged on the case just after the entry
    *after*: its view is that entry, or, judged at its own entry, its entry
    is the next one.  A ledger's log indexes have no gaps."""
    if mark.view_log_index < mark.log_index:
        return mark.view_log_index == after
    return mark.log_index == after + 1


class TermsReading(BaseModel):
    """A live case's terms marks, read at one point.

    Fields:
        counts: The whole case's path-preference counts, which hold every
            mark, including those of decisions recorded after the point.
        after: The point: just after the entry with this log index.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    counts: CasePathCounts
    after: int = Field(ge=EMPTY_LEDGER_LOG_INDEX)

    def open_proposals(self) -> tuple[EmbargoTermsMark, ...]:
        """The proposals open at the point, in history order: recorded at or
        before it, and neither accepted nor rejected by then.

        The marks hold no cancellation, so a proposal cancelled by then
        still reads as open; it only widens what a shorter proposal is
        compared with.
        """
        decided = {
            m.embargo_id
            for m in self.counts.terms_marks
            if m.decision is not TermsDecision.PROPOSE
            and m.log_index <= self.after
        }
        return tuple(
            m
            for m in self.counts.terms_marks
            if m.decision is TermsDecision.PROPOSE
            and m.log_index <= self.after
            and m.embargo_id not in decided
        )

    def decisions(
        self, decision: TermsDecision, *, shorter: bool = False
    ) -> tuple[EmbargoTermsMark, ...]:
        """The marks of each *decision* made from the point, in history
        order.

        A Case Owner decision is on a proposal open at the point.  With
        *shorter*, a proposal counts only when its terms end before those of
        some open proposal: "propose shorter terms" names that one.
        """
        if decision is not TermsDecision.PROPOSE:
            found = (
                self.counts.terms_mark_of(decision, p.embargo_id)
                for p in self.open_proposals()
            )
            return tuple(
                m for m in found if m is not None and made_from(m, self.after)
            )
        made = [
            m
            for m in self.counts.terms_marks
            if m.decision is TermsDecision.PROPOSE and made_from(m, self.after)
        ]
        if not shorter:
            return tuple(made)
        ends = [
            p.end_time for p in self.open_proposals() if p.end_time is not None
        ]
        return tuple(
            m
            for m in made
            if m.end_time is not None and any(m.end_time < e for e in ends)
        )


__all__ = ["TermsReading", "made_from"]
