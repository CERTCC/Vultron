#!/usr/bin/env python
r"""End-to-end: a held ledger Add converges through the inbox replay.

A held ``Add(CaseLedgerEntry)`` that a commit or a case seed makes
appliable is replayed as its own delivery (SYNC-14-009, ADR-0135).  These
tests drive the real chain: ``run_inbox_pipeline``, the FastAPI ingress and
dispatch adapters, the real dispatcher and port factories, the received use
cases and the ``InboxReplayAdapter``.  The only thing they assert about the
mechanism is what reaches the store: every entry in the chain, and an
archive that holds exactly the ``Add``\ s that were delivered, each
once, as they arrived, and nothing nobody sent.
"""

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

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock

import pytest

from test.support.act_clock import ACT_AT
from test.support.case_manager import add_case_manager_participant
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import (
    ledger_entry_to_wire,
)
from vultron.adapters.driving.fastapi.inbox_handler import make_dispatcher
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    run_inbox_pipeline,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.pending_case_inbox import VultronPendingCaseInbox
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.ports.dispatcher import ActivityDispatcher
from vultron.core.services.held_ledger_announces import held_ledger_announces
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    add_log_entry_activity,
    announce_vulnerability_case_activity,
    create_case_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

pytestmark = pytest.mark.integration

_CASE_MANAGER = "https://example.org/actors/case-manager-rp"
_RECEIVER = "https://example.org/actors/receiver-rp"
_CASE_ID = "https://example.org/cases/case-replay"


@pytest.fixture(autouse=True)
def clear_actor_locks() -> Iterator[None]:
    from vultron.adapters.driving.fastapi.inbox_orchestration import pipeline

    pipeline._actor_inbox_locks.clear()
    yield
    pipeline._actor_inbox_locks.clear()


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    """The receiving replica's own store (ADR-0073)."""
    db = SqliteDataLayer("sqlite:///:memory:", actor_id=_RECEIVER)
    yield db
    db.close()


@pytest.fixture
def dispatcher() -> ActivityDispatcher:
    """The production dispatcher, with the production port factories."""
    return make_dispatcher()


def _case() -> VulnerabilityCase:
    return make(VulnerabilityCase, id_=_CASE_ID, attributed_to=_CASE_MANAGER)


def _chain(genesis_hash: str, length: int) -> list[CaseLedgerEntry]:
    entries: list[CaseLedgerEntry] = []
    prev = genesis_hash
    for index in range(length):
        record = HashChainLedgerRecord(
            case_id=_CASE_ID,
            log_index=index,
            object_id=f"https://example.org/activities/rp-{index}",
            semantic_type="test_event",
            payload_snapshot={
                "id": f"https://example.org/activities/rp-{index}",
                "index": index,
            },
            prev_log_hash=prev,
            received_at=ACT_AT,
        )
        entry = _to_persistable_entry(record)
        entries.append(entry)
        prev = entry.entry_hash
    return entries


def _body(activity: as_Activity) -> dict[str, Any]:
    return delivered_body(activity)


def _add_entry(entry: CaseLedgerEntry) -> dict[str, Any]:
    """The CASE_MANAGER's fan-out of *entry* to the receiver."""
    return _body(
        add_log_entry_activity(
            ledger_entry_to_wire(entry),
            actor=_CASE_MANAGER,
            to=[_RECEIVER],
            at=authored_at(),
        )
    )


def _deliver(
    dl: SqliteDataLayer,
    dispatcher: ActivityDispatcher,
    body: dict[str, Any],
) -> None:
    """Run one inbound POST's background task to completion."""
    asyncio.run(
        run_inbox_pipeline(
            body, dl, _RECEIVER, dispatcher, AsyncMock(), arrived_at=ACT_AT
        )
    )


def _stored(dl: SqliteDataLayer, entries: list[CaseLedgerEntry]) -> list[bool]:
    return [dl.read(entry.id_) is not None for entry in entries]


def _assert_archive_is_what_was_delivered(
    dl: SqliteDataLayer, delivered: list[dict[str, Any]]
) -> None:
    """Intake archived each delivered body once, as it arrived, and nothing
    else: no record of an Add nobody sent (CLP-10-017, VM-08-002)."""
    records = [
        record
        for record in dl.list_objects("ReceivedActivityRecord")
        if isinstance(record, ReceivedActivityRecord)
    ]
    archived = {
        record.activity_id: record.received_body
        for record in records
        if record.stage is ReceivedStage.ARCHIVED
    }
    expected = {
        body["id"]: parse_activity(body).received_evidence_json
        for body in delivered
    }
    assert archived == expected
    # Every held body was consumed by its replay (IO-03-009): the archive
    # intake wrote stays, with no replay owed from it (CLP-10-018).
    assert [
        record.activity_id for record in records if record.replay_owed
    ] == []
    assert held_ledger_announces(dl, _CASE_ID) == []


@pytest.mark.spec("SYNC-14-003")
@pytest.mark.spec("SYNC-14-008")
@pytest.mark.spec("SYNC-14-009")
@pytest.mark.spec("CLP-10-017")
def test_out_of_order_pair_converges_through_the_replay(
    dl: SqliteDataLayer, dispatcher: ActivityDispatcher
) -> None:
    case = _case()
    add_case_manager_participant(dl, case, _CASE_MANAGER)
    e0, e1 = _chain(case.genesis_hash, 2)
    add_e0, add_e1 = _add_entry(e0), _add_entry(e1)

    # e1 arrives first: a forward gap, so its Add is held as received
    # (SYNC-14-001).
    _deliver(dl, dispatcher, add_e1)
    assert _stored(dl, [e0, e1]) == [False, False]
    [held] = held_ledger_announces(dl, _CASE_ID)
    assert held.activity_id == add_e1["id"]

    # e0 closes the gap; its delivery replays e1's Add, and the same
    # inbox loop then runs it as a delivery of its own.
    _deliver(dl, dispatcher, add_e0)

    assert _stored(dl, [e0, e1]) == [True, True]
    assert dl.inbox_list() == []
    _assert_archive_is_what_was_delivered(dl, [add_e1, add_e0])


@pytest.mark.spec("SYNC-15-005")
@pytest.mark.spec("SYNC-14-009")
@pytest.mark.spec("CLP-10-017")
def test_pre_genesis_entries_converge_through_the_replay(
    dl: SqliteDataLayer, dispatcher: ActivityDispatcher
) -> None:
    # The CASE_MANAGER's case embeds its own participant record, as every
    # seeded replica does (CP-09-004); the entries chain from its genesis.
    manager = make(
        CaseParticipant,
        attributed_to=_CASE_MANAGER,
        context=_CASE_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case = make(
        VulnerabilityCase,
        id_=_CASE_ID,
        attributed_to=_CASE_MANAGER,
        case_participants=[manager],
        actor_participant_index={_CASE_MANAGER: manager.id_},
    )
    entries = _chain(case.genesis_hash, 2)
    # The receiver was invited by the CASE_MANAGER, so it trusts that
    # actor's case Announce before it holds the case (PCR-03-004).
    dl.save(
        VultronPendingCaseInbox(
            case_id=_CASE_ID,
            case_actor_id=_CASE_MANAGER,
            invite_anchored=True,
            queued_at=ACT_AT,
        )
    )

    # Both entries arrive before the case is seeded (SYNC-15-004).
    adds = [_add_entry(entry) for entry in entries]
    for body in adds:
        _deliver(dl, dispatcher, body)
    assert _stored(dl, entries) == [False, False]
    assert len(held_ledger_announces(dl, _CASE_ID)) == 2

    # The CASE_MANAGER's case Announce seeds the case; the seed replays the
    # genesis entry's Add, whose own commit replays the next.
    seed = _body(
        announce_vulnerability_case_activity(
            case,
            actor=_CASE_MANAGER,
            to=[_RECEIVER],
            context=_CASE_ID,
            at=authored_at(),
        )
    )
    _deliver(dl, dispatcher, seed)

    assert dl.read(_CASE_ID) is not None
    assert _stored(dl, entries) == [True, True]
    _assert_archive_is_what_was_delivered(dl, [*adds, seed])


_REPORT_RECEIVER = "https://example.org/actors/report-receiver-rp"
_REPORT_ID = "https://example.org/reports/report-replay"


@pytest.mark.spec("SYNC-15-005")
@pytest.mark.spec("SYNC-14-009")
@pytest.mark.spec("CBT-01-001")
def test_pre_genesis_entries_converge_on_the_report_receivers_introduction(
    dl: SqliteDataLayer, dispatcher: ActivityDispatcher
) -> None:
    """The reporter's replica drains on the Create that introduces the case.

    The report receiver, not the CASE_MANAGER, introduces the case to the
    reporter with its own ``Create(VulnerabilityCase)`` (CBT-01-001,
    ADR-0132), so the CASE_MANAGER's ledger fan-out can reach the reporter
    first.  Seeding the case through that Create anchors the genesis hash
    and must drain the held entries (SYNC-15-005), not leave them to the
    CASE_MANAGER's rate-limited replay (#5521).
    """
    manager = make(
        CaseParticipant,
        attributed_to=_CASE_MANAGER,
        context=_CASE_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    owner = make(
        CaseParticipant,
        attributed_to=_REPORT_RECEIVER,
        context=_CASE_ID,
        case_roles=[CVDRole.CASE_OWNER],
    )
    reporter = make(
        CaseParticipant,
        attributed_to=_RECEIVER,
        context=_CASE_ID,
        case_roles=[CVDRole.REPORTER],
    )
    case = make(
        VulnerabilityCase,
        id_=_CASE_ID,
        attributed_to=_REPORT_RECEIVER,
        case_participants=[manager, owner, reporter],
        actor_participant_index={
            _CASE_MANAGER: manager.id_,
            _REPORT_RECEIVER: owner.id_,
            _RECEIVER: reporter.id_,
        },
        vulnerability_reports=[_REPORT_ID],
    )
    entries = _chain(case.genesis_hash, 2)
    # The reporter submitted the report to the report receiver, so it
    # expects the case from that actor (CBT-01-005).
    dl.save(
        VultronReportCaseLink(
            report_id=_REPORT_ID,
            case_id=None,
            case_creator_id=_REPORT_RECEIVER,
        )
    )

    # The CASE_MANAGER's fan-out arrives before the introduction.
    adds = [_add_entry(entry) for entry in entries]
    for body in adds:
        _deliver(dl, dispatcher, body)
    assert _stored(dl, entries) == [False, False]
    assert len(held_ledger_announces(dl, _CASE_ID)) == 2

    introduction = _body(
        create_case_activity(
            case, actor=_REPORT_RECEIVER, to=[_RECEIVER], at=authored_at()
        )
    )
    _deliver(dl, dispatcher, introduction)

    assert dl.read(_CASE_ID) is not None
    assert _stored(dl, entries) == [True, True]
    _assert_archive_is_what_was_delivered(dl, [*adds, introduction])
