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

from collections.abc import Iterator
from typing import Any

import pytest

from test.adapters.driving.fastapi._ledger_inbox import (
    ReplicaInbox,
    case_with_roster,
    replica_inbox,
)
from test.support.act_clock import ACT_AT
from test.support.case_manager import add_case_manager_participant
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.services.held_ledger_announces import held_ledger_announces
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    announce_vulnerability_case_activity,
    create_case_activity,
)
from vultron.wire.as2.parser import parse_activity

pytestmark = pytest.mark.integration

_CASE_MANAGER = "https://example.org/actors/case-manager-rp"
_RECEIVER = "https://example.org/actors/receiver-rp"
_CASE_ID = "https://example.org/cases/case-replay"


@pytest.fixture
def inbox() -> Iterator[ReplicaInbox]:
    """The receiving replica's own store, behind the production dispatcher."""
    with replica_inbox(_RECEIVER, _CASE_MANAGER) as replica:
        yield replica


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
    inbox: ReplicaInbox,
) -> None:
    case = _case()
    add_case_manager_participant(inbox.dl, case, _CASE_MANAGER)
    e0, e1 = _chain(case.genesis_hash, 2)
    add_e0, add_e1 = inbox.add_entry(e0), inbox.add_entry(e1)

    # e1 arrives first: a forward gap, so its Add is held as received
    # (SYNC-14-001).
    inbox.deliver(add_e1)
    assert inbox.stored([e0, e1]) == [False, False]
    [held] = held_ledger_announces(inbox.dl, _CASE_ID)
    assert held.activity_id == add_e1["id"]

    # e0 closes the gap; its delivery replays e1's Add, and the same
    # inbox loop then runs it as a delivery of its own.
    inbox.deliver(add_e0)

    assert inbox.stored([e0, e1]) == [True, True]
    assert inbox.dl.inbox_list() == []
    _assert_archive_is_what_was_delivered(inbox.dl, [add_e1, add_e0])


@pytest.mark.spec("SYNC-15-005")
@pytest.mark.spec("SYNC-14-009")
@pytest.mark.spec("CLP-10-017")
def test_pre_genesis_entries_converge_through_the_replay(
    inbox: ReplicaInbox,
) -> None:
    # The CASE_MANAGER's case embeds its own participant record, as every
    # seeded replica does (CP-09-004); the entries chain from its genesis.
    case = case_with_roster(
        _CASE_ID, _CASE_MANAGER, {_CASE_MANAGER: CVDRole.CASE_MANAGER}
    )
    entries = _chain(case.genesis_hash, 2)
    # The receiver was invited by the CASE_MANAGER, so it trusts that
    # actor's case Announce before it holds the case (PCR-03-004).
    inbox.expect_case_from(_CASE_ID, _CASE_MANAGER)

    # Both entries arrive before the case is seeded (SYNC-15-004).
    adds = [inbox.add_entry(entry) for entry in entries]
    for body in adds:
        inbox.deliver(body)
    assert inbox.stored(entries) == [False, False]
    assert len(held_ledger_announces(inbox.dl, _CASE_ID)) == 2

    # The CASE_MANAGER's case Announce seeds the case; the seed replays the
    # genesis entry's Add, whose own commit replays the next.
    seed = delivered_body(
        announce_vulnerability_case_activity(
            case,
            actor=_CASE_MANAGER,
            to=[_RECEIVER],
            context=_CASE_ID,
            at=authored_at(),
        )
    )
    inbox.deliver(seed)

    assert inbox.dl.read(_CASE_ID) is not None
    assert inbox.stored(entries) == [True, True]
    _assert_archive_is_what_was_delivered(inbox.dl, [*adds, seed])


_REPORT_RECEIVER = "https://example.org/actors/report-receiver-rp"
_REPORT_ID = "https://example.org/reports/report-replay"


@pytest.mark.spec("SYNC-15-005")
@pytest.mark.spec("SYNC-14-009")
@pytest.mark.spec("CBT-01-001")
def test_pre_genesis_entries_converge_on_the_report_receivers_introduction(
    inbox: ReplicaInbox,
) -> None:
    """The reporter's replica drains on the Create that introduces the case.

    The report receiver, not the CASE_MANAGER, introduces the case to the
    reporter with its own ``Create(VulnerabilityCase)`` (CBT-01-001,
    ADR-0132), so the CASE_MANAGER's ledger fan-out can reach the reporter
    first.  Seeding the case through that Create anchors the genesis hash
    and must drain the held entries (SYNC-15-005), not leave them to the
    CASE_MANAGER's rate-limited replay (#5521).
    """
    case = case_with_roster(
        _CASE_ID,
        _REPORT_RECEIVER,
        {
            _CASE_MANAGER: CVDRole.CASE_MANAGER,
            _REPORT_RECEIVER: CVDRole.CASE_OWNER,
            _RECEIVER: CVDRole.REPORTER,
        },
        vulnerability_reports=[_REPORT_ID],
    )
    entries = _chain(case.genesis_hash, 2)
    # The reporter submitted the report to the report receiver, so it
    # expects the case from that actor (CBT-01-005).
    inbox.dl.save(
        VultronReportCaseLink(
            report_id=_REPORT_ID,
            case_id=None,
            case_creator_id=_REPORT_RECEIVER,
        )
    )

    # The CASE_MANAGER's fan-out arrives before the introduction.
    adds = [inbox.add_entry(entry) for entry in entries]
    for body in adds:
        inbox.deliver(body)
    assert inbox.stored(entries) == [False, False]
    assert len(held_ledger_announces(inbox.dl, _CASE_ID)) == 2

    introduction = delivered_body(
        create_case_activity(
            case, actor=_REPORT_RECEIVER, to=[_RECEIVER], at=authored_at()
        )
    )
    inbox.deliver(introduction)

    assert inbox.dl.read(_CASE_ID) is not None
    assert inbox.stored(entries) == [True, True]
    _assert_archive_is_what_was_delivered(inbox.dl, [*adds, introduction])
