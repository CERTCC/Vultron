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
"""Whether an extension is reasonable while some vendor's fix is not ready
(VP-14-009, VP-14-016, CEH-09-018 to CEH-09-030).

The case does not record why an extension was asked for, so the terms check
counts one as reasonable only on two facts the
:class:`~vultron.measure.history.CaseEventHistory` holds
(``notes/embargo-terms.md`` § "The reasonable extension"):

* :class:`FirstEmbargo` — it is *small*: the time it adds past the end time
  the case's first activated embargo was accepted with is at most the
  small-extension share of that embargo's length.  The total is counted, not
  each step, so a run of small extensions is not small all the way to a long
  embargo.
* :class:`QuorumReader` — a Case Owner decision on it is *quorum-agreed*: at
  the decision, at least the quorum share of the counted participants holds
  an ``AGREED`` consent row for it.  A proposal is judged on its proposer's
  view, before anyone else answered, so only the small rule makes one
  reasonable.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction

from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.enums.roles import CVDRole
from vultron.measure.history import (
    CaseEventHistory,
    CaseEventKind,
    EventKind,
)
from vultron.measure.history.kinds import CONSENT_EVENT_KINDS

#: The roles of a participant whose only role is CASE_MANAGER: it relays
#: and records, and never answers, so it is not counted.
_MANAGER_ONLY = (CVDRole.CASE_MANAGER.name,)
#: The role whose holder decides, so is never counted.
_CASE_OWNER = CVDRole.CASE_OWNER.name

_STATE_OF: dict[CaseEventKind, EmbargoConsentState] = {
    kind: state for state, kind in CONSENT_EVENT_KINDS.items()
}


@dataclass(frozen=True)
class FirstEmbargo:
    """The case's first activated embargo: its start, the commit stamp of
    the entry that activated it, and the end time it was accepted with
    (CEH-09-021).  Later revisions change neither."""

    log_index: int
    start: datetime
    end_time: datetime | None

    @classmethod
    def of(cls, history: CaseEventHistory) -> FirstEmbargo | None:
        """The first ``EMBARGO_START`` of *history*, or ``None``."""
        for event in history.of_kind(EventKind.EMBARGO_START):
            return cls(event.log_index, event.committed_at, event.end_time)
        return None

    def is_small(
        self, end_time: datetime | None, view: int, share: Fraction
    ) -> bool:
        """Whether terms ending at *end_time*, judged at the entry *view*,
        add at most *share* of this embargo's length past its end time
        (CEH-09-020).

        Terms or an embargo stating no end time add no time the check can
        read, so they are not small; nor is anything judged before this
        embargo was activated.
        """
        if end_time is None or self.end_time is None or view < self.log_index:
            return False
        added = end_time - self.end_time
        length = self.end_time - self.start
        # Exact: a timedelta times an int is exact, a float share is not.
        return added * share.denominator <= length * share.numerator


class QuorumReader:
    """Who agreed to which embargo, and who is counted, at a log index.

    The counted participants are every joined participant but the Case Owner
    and any participant whose only role is CASE_MANAGER, by the roles the
    history records at the decision (CEH-04-028, CEH-09-025).  A participant
    agreed to an embargo when its consent row for it reads ``AGREED`` at the
    decision; an unanswered, declined or timed-out row has not agreed.
    """

    def __init__(self, history: CaseEventHistory) -> None:
        self._roles = history.participant_roles
        self._answers = [
            (e.log_index, e.participant, e.embargo_id, _STATE_OF[e.kind])
            for e in history.events
            if e.kind in _STATE_OF
            and e.participant is not None
            and e.embargo_id is not None
        ]

    def counted_at(self, log_index: int) -> list[str]:
        """The counted participants at the entry *log_index*, in the order
        the history first records each."""
        held: dict[str, tuple[tuple[str, ...], bool]] = {}
        for record in self._roles:
            if record.log_index > log_index:
                break
            held[record.participant] = (record.roles, record.joined)
        return [
            participant
            for participant, (roles, joined) in held.items()
            if joined
            and _CASE_OWNER not in roles
            and tuple(roles) != _MANAGER_ONLY
        ]

    def agreed_at(self, embargo_id: str, log_index: int) -> set[str]:
        """The participants whose row for *embargo_id* reads ``AGREED`` at
        the entry *log_index*."""
        state: dict[str, EmbargoConsentState] = {}
        for index, participant, embargo, answer in self._answers:
            if index > log_index:
                break
            if embargo == embargo_id:
                state[participant] = answer
        return {p for p, s in state.items() if s is EmbargoConsentState.AGREED}

    def is_quorum_agreed(
        self, embargo_id: str, log_index: int, share: Fraction
    ) -> bool:
        """Whether at least *share* of the counted participants agreed to
        *embargo_id* at the entry *log_index* (CEH-09-024).  With no counted
        participant no one agreed, so there is no quorum (CEH-09-026)."""
        counted = self.counted_at(log_index)
        if not counted:
            return False
        agreed = self.agreed_at(embargo_id, log_index)
        yes = sum(1 for participant in counted if participant in agreed)
        return yes >= share * len(counted)


__all__ = ["FirstEmbargo", "QuorumReader"]
