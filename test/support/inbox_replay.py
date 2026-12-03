#!/usr/bin/env python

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

"""A recording ``InboxReplayPort``, and a driver that delivers what it queued.

Use-case tests construct a received use case directly, with no inbox in
front of it, so a held ``Add(CaseLedgerEntry)`` the tree replays
(SYNC-14-009) goes nowhere unless the test delivers it.
:class:`RecordingInboxReplay` records each replay and runs nothing, which is
what lets a test assert that no second tree ran; :func:`deliver_replayed` then
plays the inbox loop's part, rebuilding each held ``Announce`` from the body
held for it, as the inbox replay does, and delivering it.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import cast

from test.support.act_clock import ACT_AT
from test.support.objects import authored_at, with_times
from test.support.received import delivered_body, received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.inbox_staging import InlineObjectStaging
from vultron.core.models._helpers import now_utc
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.events.sync import AddLogEntryReceivedEvent
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.datalayer import DataLayer
from vultron.core.services.held_ledger_announces import (
    held_ledger_announces,
    hold_ledger_announce,
)
from vultron.semantic_registry import extract_event
from vultron.wire.as2.factories import add_log_entry_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.objects.case_ledger_entry import as_CaseLedgerEntry


def ledger_announce_event(
    entry: CaseLedgerEntry, *, actor: str, to: str
) -> AddLogEntryReceivedEvent:
    """The received ``Add`` of *entry* from *actor* to *to*, delivered.

    It carries its body as received evidence, as the inbox hands it on, and
    names *to* as the receiving actor.
    """
    activity = add_log_entry_activity(
        as_CaseLedgerEntry.model_validate(
            with_times(as_CaseLedgerEntry, entry.model_dump(mode="json"))
        ),
        actor=actor,
        to=[to],
        at=authored_at(),
    )
    return cast(
        AddLogEntryReceivedEvent,
        received_event(activity, receiving_actor_id=to),
    )


@dataclass
class RecordingInboxReplay:
    """``InboxReplayPort`` double: records each replay, runs nothing."""

    replayed: list[str] = field(default_factory=list)
    _delivered: int = 0

    def replay_held(self, activity_id: str) -> None:
        self.replayed.append(activity_id)

    def take_pending(self) -> str | None:
        """The oldest replay not yet delivered, or ``None``."""
        if self._delivered >= len(self.replayed):
            return None
        pending = self.replayed[self._delivered]
        self._delivered += 1
        return pending


def replayed_event(
    dl: DataLayer, activity_id: str, receiving_actor_id: str
) -> AddLogEntryReceivedEvent:
    """The event the inbox routes when it replays the held *activity_id*.

    Rebuilt from the body held for it, as the inbox replay does, so it
    carries the first delivery's received evidence (VM-08-008); the held
    record is released.
    """
    activity = InlineObjectStaging(dl).rehydrate_deferred(activity_id)
    assert activity is not None, f"nothing holds {activity_id}"
    event = cast(AddLogEntryReceivedEvent, extract_event(activity))
    return event.model_copy(update={"receiving_actor_id": receiving_actor_id})


def deliver_replayed(
    port: RecordingInboxReplay,
    dl: DataLayer,
    receiving_actor_id: str,
    deliver: Callable[[AddLogEntryReceivedEvent], object],
) -> int:
    """Deliver every pending replay, oldest first, as the inbox loop does.

    A delivered entry's own tree may replay the next one, which is then
    delivered in turn.  Returns how many deliveries ran.
    """
    count = 0
    while (pending := port.take_pending()) is not None:
        deliver(replayed_event(dl, pending, receiving_actor_id))
        count += 1
    return count


def archive_event(dl: DataLayer, event: AddLogEntryReceivedEvent) -> None:
    """Record *event*'s ``Announce`` in *dl* as intake does (CLP-10-017).

    Intake writes a ``HELD`` record owing nothing; the outcome stage then
    archives it or reduces it to a receipt stub (CLP-10-073).
    """
    assert event.received_evidence is not None
    dl.save(
        ReceivedActivityRecord(
            activity_id=event.activity_id,
            received_body=event.received_evidence,
            stage=ReceivedStage.HELD,
            replay_owed=False,
            received_at=ACT_AT,
        )
    )


def hold_received(
    dl: SqliteDataLayer, event: AddLogEntryReceivedEvent
) -> None:
    """Hold *event*'s ``Announce`` in *dl* as an earlier delivery would have.

    Records it as intake does, then holds it (SYNC-14-001).
    """
    entry = event.log_entry
    assert entry is not None
    archive_event(dl, event)
    assert hold_ledger_announce(dl, entry, event.activity_id)


def held_depth(dl: CasePersistence, case_id: str) -> int:
    """How many ``Announce``\\ s *dl* holds for *case_id*."""
    return len(held_ledger_announces(dl, case_id))


def hold_activity(
    dl: DataLayer,
    activity: as_Activity,
    *,
    received_at: datetime | None = None,
) -> bool:
    """Hold *activity* in *dl* for a replay through the inbox queue.

    For a test that queues an activity by id outside a delivery: the activity
    is held as a deferred record would hold it, never under its own id
    (DL-06-006), as its received body, and the inbox replay rebuilds it from
    there.  An activity built in process carries no body, so it is delivered
    as a sender would send it and held as that sealed body (VM-08-002).

    *received_at* is its arrival stamp, which the replay runs at (ADR-0176);
    the current time when the test does not care which.

    Returns whether this call held it; ``False`` when a record for the same
    id is already held.
    """
    if activity.received_evidence_json is None:
        activity = parse_activity(delivered_body(activity))
    staging = InlineObjectStaging(dl)
    staging.rehydrate_parsed(activity)
    return staging.hold_for_replay(
        activity.id_,
        received_at=now_utc() if received_at is None else received_at,
    )
