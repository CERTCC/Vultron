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
"""A hand-built event history for the terms-check tests (CEH-09).

Each event takes the next log index, and its commit stamp is that many hours
after :data:`T0`, so stamps never go back (CLP-14-003).  End times are given
in days after :data:`T0`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from test.measure.history.builders import (
    CASE,
    OWNER,
    REPORTER,
    VENDOR,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    CaseEventKind,
    EventKind,
    GapLabel,
    ParticipantRoles,
)
from vultron.measure.ledger import LedgerSource
from vultron.measure.preferences import (
    EMBARGO_EXTENSION_THRESHOLD,
    EmbargoTermsMark,
    ExtensionShares,
    TermsDecision,
    terms_marks,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)

_SEMANTICS: dict[CaseEventKind, MessageSemantics] = {
    EventKind.EMBARGO_PROPOSED: MessageSemantics.INVITE_TO_EMBARGO_ON_CASE,
    EventKind.EMBARGO_START: MessageSemantics.ACTIVATE_EMBARGO_ON_CASE,
    EventKind.EMBARGO_REJECTED: (
        MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE
    ),
    EventKind.EMBARGO_CANCELLED: (
        MessageSemantics.UNDO_INVITE_TO_EMBARGO_ON_CASE
    ),
    EventKind.EMBARGO_EXIT: MessageSemantics.TERMINATE_EMBARGO_ON_CASE,
}


def day(n: float) -> datetime:
    """*n* days after :data:`T0`."""
    return T0 + timedelta(days=n)


@dataclass
class TermsHistory:
    """An event history built one event at a time."""

    events: list[CaseEvent] = field(default_factory=list)
    roles: list[ParticipantRoles] = field(default_factory=list)
    shares: ExtensionShares = field(default_factory=ExtensionShares)

    @property
    def next_index(self) -> int:
        return len(self.events)

    def add(self, kind: CaseEventKind, **fields: object) -> int:
        index = self.next_index
        self.events.append(
            CaseEvent.model_validate(
                {
                    "kind": kind,
                    "semantic_type": _SEMANTICS.get(
                        kind,
                        MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
                    ),
                    "log_index": index,
                    "committed_at": fields.pop(
                        "committed_at", T0 + timedelta(hours=index)
                    ),
                    **fields,
                }
            )
        )
        return index

    def aware(self, vendor: str = VENDOR) -> int:
        return self.add(CSEvent.V, participant=vendor)

    def fixed(self, vendor: str = VENDOR) -> int:
        return self.add(CSEvent.F, participant=vendor)

    def propose(
        self,
        embargo_id: str,
        end: datetime | None,
        *,
        proposer: str = REPORTER,
        seen: int | None = None,
        committed_at: datetime | None = None,
    ) -> int:
        """Propose *embargo_id*; *seen* is the last entry the proposer held,
        its ``ledgerPosition``."""
        fields: dict[str, object] = {
            "embargo_id": embargo_id,
            "proposer": proposer,
            "end_time": end,
        }
        if seen is not None:
            fields["ledger_position"] = LedgerPosition(
                log_index=seen, entry_hash="0" * 64
            )
        if committed_at is not None:
            fields["committed_at"] = committed_at
        return self.add(EventKind.EMBARGO_PROPOSED, **fields)

    def start(
        self,
        embargo_id: str,
        end: datetime | None,
        *,
        replaces: str | None = None,
        seated: bool = False,
        committed_at: datetime | None = None,
    ) -> int:
        fields: dict[str, object] = {
            "embargo_id": embargo_id,
            "end_time": end,
            "replaces_embargo_id": replaces,
        }
        if seated:
            fields["gaps"] = [GapLabel.SEATED_AT_CREATION]
        if committed_at is not None:
            fields["committed_at"] = committed_at
        return self.add(EventKind.EMBARGO_START, **fields)

    def reject(
        self, embargo_id: str, *, committed_at: datetime | None = None
    ) -> int:
        fields: dict[str, object] = {
            "embargo_id": embargo_id,
            "closed_by": OWNER,
        }
        if committed_at is not None:
            fields["committed_at"] = committed_at
        return self.add(EventKind.EMBARGO_REJECTED, **fields)

    def seat(self, actor: str, *roles: str, joined: bool = True) -> int:
        """Record *actor*'s case roles from a new entry on (CEH-04-028)."""
        index = self.add(EventKind.REPORT_RECEIVED, participant=actor)
        self.roles.append(
            ParticipantRoles(
                participant=actor,
                log_index=index,
                roles=tuple(sorted(roles)),
                joined=joined,
            )
        )
        return index

    def answer(
        self, actor: str, embargo_id: str, *, agreed: bool = True
    ) -> int:
        """*actor*'s consent row for *embargo_id* reads ``AGREED``, or
        ``DECLINED`` when not *agreed*."""
        kind = (
            EventKind.CONSENT_AGREED if agreed else EventKind.CONSENT_DECLINED
        )
        return self.add(kind, participant=actor, embargo_id=embargo_id)

    def cancel(self, embargo_id: str) -> int:
        return self.add(
            EventKind.EMBARGO_CANCELLED, embargo_id=embargo_id, closed_by=OWNER
        )

    def exit(self, embargo_id: str) -> int:
        return self.add(EventKind.EMBARGO_EXIT, embargo_id=embargo_id)

    def history(self) -> CaseEventHistory:
        return CaseEventHistory(
            case_id=CASE,
            source=LedgerSource.COMPLETE_COPY,
            end_confirmed=True,
            events=list(self.events),
            participant_roles=list(self.roles),
        )

    def marks(
        self, threshold: timedelta = EMBARGO_EXTENSION_THRESHOLD
    ) -> list[EmbargoTermsMark]:
        return terms_marks(
            self.history(),
            extension_threshold=threshold,
            extension_shares=self.shares,
        )

    def mark(
        self,
        decision: TermsDecision,
        embargo_id: str,
        threshold: timedelta = EMBARGO_EXTENSION_THRESHOLD,
    ) -> EmbargoTermsMark:
        """The one mark of *decision* on *embargo_id*."""
        found = [
            m
            for m in self.marks(threshold)
            if (m.decision, m.embargo_id) == (decision, embargo_id)
        ]
        assert len(found) == 1, found
        return found[0]


__all__ = ["T0", "TermsHistory", "day"]
