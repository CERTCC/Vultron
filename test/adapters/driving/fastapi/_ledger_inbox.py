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
"""One receiver's store driven through the real inbox pipeline.

Shared by the tests that deliver ledger ``Add``\\ s and case messages to a
replica as inbound POSTs: ``run_inbox_pipeline``, the FastAPI ingress and
dispatch adapters and the production dispatcher.  :func:`replica_inbox`
opens the receiver's own store (ADR-0073) with the per-actor inbox locks
cleared, and the :class:`ReplicaInbox` it yields delivers bodies, builds the
CASE_MANAGER's ``Add`` of an entry, writes the receiver's trust anchor and
reads back what each delivery decided.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any
from unittest.mock import AsyncMock

from test.support.act_clock import ACT_AT
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.adapters.driven.sync_activity_adapter import (
    ledger_entry_to_wire,
)
from vultron.adapters.driving.fastapi.inbox_handler import make_dispatcher
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    pipeline,
    run_inbox_pipeline,
)
from vultron.adapters.driving.fastapi.inbox_orchestration.pipeline import (
    replay_inbox_queue,
    run_delivery_without_replay,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.pending_case_inbox import VultronPendingCaseInbox
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)
from vultron.core.models.verified_proof import VerifiedProof
from vultron.core.ports.dispatcher import ActivityDispatcher
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import add_log_entry_activity


@dataclass
class ReplicaInbox:
    """The receiver's store, and the inbox that delivers into it."""

    dl: SqliteDataLayer
    receiver: str
    case_manager: str
    dispatcher: ActivityDispatcher

    def add_entry(self, entry: CaseLedgerEntry) -> dict[str, Any]:
        """The CASE_MANAGER's ``Add`` of *entry* to the receiver, as sent.

        Each call mints a fresh activity id, as each fan-out or replay of
        the entry does (SYNC-02-003).
        """
        return delivered_body(
            add_log_entry_activity(
                ledger_entry_to_wire(entry),
                actor=self.case_manager,
                to=[self.receiver],
                at=authored_at(),
            )
        )

    def deliver(
        self,
        body: dict[str, Any],
        *,
        verified_proofs: Sequence[VerifiedProof] = (),
    ) -> None:
        """Run one inbound POST's background task to completion, the
        replays it queued included."""
        asyncio.run(
            run_inbox_pipeline(
                body,
                self.dl,
                self.receiver,
                self.dispatcher,
                AsyncMock(),
                arrived_at=ACT_AT,
                verified_proofs=verified_proofs,
            )
        )

    def deliver_only(self, body: dict[str, Any]) -> None:
        """Run one delivery, leaving what it queued for replay in the inbox."""
        asyncio.run(
            run_delivery_without_replay(
                body,
                self.dl,
                self.receiver,
                self.dispatcher,
                AsyncMock(),
                arrived_at=ACT_AT,
            )
        )

    def replay_queue(self) -> None:
        """Run what the inbox holds queued, as the next delivery's loop would."""
        asyncio.run(
            replay_inbox_queue(
                self.dl, self.receiver, self.dispatcher, AsyncMock()
            )
        )

    def stored(self, entries: Sequence[CaseLedgerEntry]) -> list[bool]:
        """Whether the receiver's ledger holds each of *entries*."""
        return [self.dl.read(entry.id_) is not None for entry in entries]

    def expect_case_from(self, case_id: str, case_actor_id: str) -> None:
        """Write the trust anchor a stub Invite from *case_actor_id* leaves:
        the receiver accepts that actor's case ``Announce`` before it holds
        the case (PCR-03-004)."""
        self.dl.save(
            VultronPendingCaseInbox(
                case_id=case_id,
                case_actor_id=case_actor_id,
                invite_anchored=True,
                queued_at=ACT_AT,
            )
        )

    def record(self, body: Mapping[str, Any]) -> ReceivedActivityRecord:
        """The receiver's record of the delivery of *body*."""
        record = self.dl.read(ReceivedActivityRecord.build_id(body["id"]))
        assert isinstance(record, ReceivedActivityRecord), body["id"]
        return record

    def assert_refused(self, body: Mapping[str, Any]) -> str:
        """The delivery of *body* ended in a refusal; returns its reason.

        A refusal leaves a receipt stub with its reason (CLP-10-018), so a
        delivery that crashed, or is still held, does not pass.
        """
        record = self.record(body)
        assert record.stage is ReceivedStage.REFUSED, record.stage
        assert record.refusal_reason is not None
        return record.refusal_reason

    def assert_held(self, body: Mapping[str, Any]) -> None:
        """The delivery of *body* is held for a replay, not refused: its
        archived record still owes the replay (IO-03-009)."""
        record = self.record(body)
        assert record.refusal_reason is None, record.refusal_reason
        assert record.replay_owed, record.stage

    def assert_applied(self, body: Mapping[str, Any]) -> None:
        """The delivery of *body* was handled and archived, not refused."""
        record = self.record(body)
        assert record.stage is ReceivedStage.ARCHIVED, (
            record.stage,
            record.refusal_reason,
        )
        assert not record.replay_owed


@contextmanager
def replica_inbox(receiver: str, case_manager: str) -> Iterator[ReplicaInbox]:
    """*receiver*'s empty store behind the production dispatcher.

    The per-actor inbox locks are process-global, so they are cleared on the
    way in and out.
    """
    pipeline._actor_inbox_locks.clear()
    # Its own engine (DL-07-004): a bare in-memory URL reaches any other
    # store opened for *receiver* in the same test.
    dl = SqliteDataLayer(fresh_memory_url("replica-inbox"), actor_id=receiver)
    try:
        yield ReplicaInbox(
            dl=dl,
            receiver=receiver,
            case_manager=case_manager,
            dispatcher=make_dispatcher(),
        )
    finally:
        dl.close()
        pipeline._actor_inbox_locks.clear()


def case_with_roster(
    case_id: str,
    owner: str,
    roles: Mapping[str, CVDRole],
    *,
    vulnerability_reports: Sequence[str] = (),
) -> VulnerabilityCase:
    """The case as it is sent, attributed to *owner*, its roster inline.

    Each actor in *roles* has a participant record with that role, as a
    seeded replica's case embeds them (CP-09-004).
    """
    records = {
        actor: make(
            CaseParticipant,
            attributed_to=actor,
            context=case_id,
            case_roles=[role],
        )
        for actor, role in roles.items()
    }
    return make(
        VulnerabilityCase,
        id_=case_id,
        attributed_to=owner,
        case_participants=list(records.values()),
        actor_participant_index={
            actor: record.id_ for actor, record in records.items()
        },
        vulnerability_reports=list(vulnerability_reports),
    )
