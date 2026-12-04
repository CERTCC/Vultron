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

"""``SyncActivityAdapter.send_add_log_entry`` does not queue a row it holds.

SYNC-15-012: an ``Add(CaseLedgerEntry)`` for an (entry, peer) pair that is
still pending in this actor's outbox is not queued a second time, and the
caller is told so.  A row already popped for delivery is no longer pending, so
a later request for the same pair queues again — the guard is against
duplicates *in the queue*, not against ever re-sending.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from test.support.act_clock import ACT_AT
from test.support.objects import authored_at
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import (
    SyncActivityAdapter,
    _read_queued_row,
)
from vultron.adapters.outbox_sealed_body import (
    SealedOutboundBody,
    read_sealed_body_dict,
    sealed_body_id,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.protocols import PersistableModel

OWNER = "https://example.org/actors/owner"
PEER_A = "https://example.org/actors/a"
PEER_B = "https://example.org/actors/b"
CASE = "https://example.org/cases/c"


def _entry(index: int) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE,
            log_index=index,
            object_id=f"urn:test:activity-{index}",
            semantic_type="add_note",
            payload_snapshot={
                "id": f"urn:test:activity-{index}",
                "log_index": index,
            },
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER)


@pytest.mark.spec("SYNC-15-012")
def test_same_entry_same_peer_is_queued_once_while_pending(
    dl: SqliteDataLayer,
) -> None:
    adapter = SyncActivityAdapter(dl)
    entry = _entry(1)

    assert (
        adapter.send_add_log_entry(entry, OWNER, [PEER_A], at=authored_at())
        is True
    )
    assert (
        adapter.send_add_log_entry(entry, OWNER, [PEER_A], at=authored_at())
        is False
    )

    assert len(dl.outbox_list()) == 1


@pytest.mark.spec("SYNC-15-012")
def test_same_entry_to_another_peer_is_still_queued(
    dl: SqliteDataLayer,
) -> None:
    adapter = SyncActivityAdapter(dl)
    entry = _entry(1)

    assert (
        adapter.send_add_log_entry(entry, OWNER, [PEER_A], at=authored_at())
        is True
    )
    assert (
        adapter.send_add_log_entry(entry, OWNER, [PEER_B], at=authored_at())
        is True
    )

    assert len(dl.outbox_list()) == 2


@pytest.mark.spec("SYNC-15-012")
def test_once_popped_for_delivery_the_pair_can_be_queued_again(
    dl: SqliteDataLayer,
) -> None:
    adapter = SyncActivityAdapter(dl)
    entry = _entry(1)
    adapter.send_add_log_entry(entry, OWNER, [PEER_A], at=authored_at())
    assert dl.outbox_pop() is not None  # the drain took it

    assert (
        adapter.send_add_log_entry(entry, OWNER, [PEER_A], at=authored_at())
        is True
    )
    assert len(dl.outbox_list()) == 1


@pytest.mark.spec("ID-04-004")
def test_same_mismatching_entry_is_rejected_under_one_id(
    dl: SqliteDataLayer,
) -> None:
    adapter = SyncActivityAdapter(dl)
    entry = _entry(2)

    adapter.send_reject_log_entry(
        entry,
        "a" * 64,
        OWNER,
        [PEER_A],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    (first,) = dl.outbox_list()
    assert dl.outbox_pop() == first  # the drain took it
    adapter.send_reject_log_entry(
        entry,
        "a" * 64,
        OWNER,
        [PEER_A],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    adapter.send_reject_log_entry(
        entry,
        "a" * 64,
        OWNER,
        [PEER_A],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )

    # Queued again under the same id (the receiver deduplicates), once.
    assert dl.outbox_list() == [first]


@pytest.mark.spec("ID-04-004")
@pytest.mark.spec("RF-08-004")
def test_a_repeat_prompted_by_a_later_announce_names_the_first(
    dl: SqliteDataLayer,
) -> None:
    """``inReplyTo`` does not key the Reject's id, so a repeat for the same
    entry under another Add sends the stored body, which names the
    first Add."""
    adapter = SyncActivityAdapter(dl)
    entry = _entry(2)
    first_announce = "https://example.org/activities/first-announce"

    adapter.send_reject_log_entry(
        entry,
        "a" * 64,
        OWNER,
        [PEER_A],
        in_reply_to=first_announce,
        at=authored_at(),
    )
    (first,) = dl.outbox_list()
    assert dl.outbox_pop() == first  # the drain took it
    adapter.send_reject_log_entry(
        entry,
        "a" * 64,
        OWNER,
        [PEER_A],
        in_reply_to="https://example.org/activities/later-announce",
        at=authored_at(),
    )

    assert dl.outbox_list() == [first]
    body = read_sealed_body_dict(dl, first)
    assert body is not None
    assert body["inReplyTo"] == first_announce


@pytest.mark.spec("ID-04-005")
def test_a_sealed_reject_that_was_never_queued_is_queued_on_redelivery(
    dl: SqliteDataLayer,
) -> None:
    from vultron.adapters.outbox_sealed_body import is_sealed
    from vultron.core.models.activity_ids import derived_activity_id

    adapter = SyncActivityAdapter(dl)
    entry = _entry(2)
    adapter.send_reject_log_entry(
        entry,
        "a" * 64,
        OWNER,
        [PEER_A],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    (reject_id,) = dl.outbox_list()
    assert reject_id == derived_activity_id(
        "reject-log-entry", OWNER, entry.id_, "a" * 64, PEER_A
    )
    # A crash between sealing and queueing: sealed, nothing queued.
    dl.outbox_pop()
    assert is_sealed(dl, reject_id)
    assert dl.outbox_list() == []

    adapter.send_reject_log_entry(
        entry,
        "a" * 64,
        OWNER,
        [PEER_A],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )

    assert dl.outbox_list() == [reject_id]


@pytest.mark.spec("ID-04-004")
def test_a_different_tail_hash_is_a_new_rejection(dl: SqliteDataLayer) -> None:
    adapter = SyncActivityAdapter(dl)
    entry = _entry(2)

    adapter.send_reject_log_entry(
        entry,
        "a" * 64,
        OWNER,
        [PEER_A],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    adapter.send_reject_log_entry(
        entry,
        "b" * 64,
        OWNER,
        [PEER_A],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )

    assert len(dl.outbox_list()) == 2


@pytest.mark.spec("SYNC-15-017")
@pytest.mark.spec("ID-04-004")
def test_a_genesis_reject_asked_at_another_time_is_a_new_activity(
    dl: SqliteDataLayer,
) -> None:
    """The ask time keys a genesis Reject's id; the same time reuses it."""
    adapter = SyncActivityAdapter(dl)
    entry = _entry(0)
    first_ask = datetime(2026, 1, 1, tzinfo=UTC)
    later_ask = first_ask + timedelta(seconds=601)

    adapter.send_reject_log_entry(
        entry,
        "",
        OWNER,
        [PEER_A],
        asked_at=first_ask,
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    adapter.send_reject_log_entry(
        entry,
        "",
        OWNER,
        [PEER_A],
        asked_at=first_ask,
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    adapter.send_reject_log_entry(
        entry,
        "",
        OWNER,
        [PEER_A],
        asked_at=later_ask,
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    adapter.send_reject_log_entry(
        entry,
        "",
        OWNER,
        [PEER_A],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )

    queued = dl.outbox_list()
    assert len(queued) == 3
    assert len(set(queued)) == 3


def _queue_announce(
    dl: SqliteDataLayer, entry: CaseLedgerEntry, to: str
) -> None:
    """Queue an ``Add`` of *entry* to *to*, as a fresh adapter would."""
    assert SyncActivityAdapter(dl).send_add_log_entry(
        entry, OWNER, [to], at=authored_at()
    )


@pytest.mark.spec("SYNC-15-012")
def test_the_pending_index_reads_sealed_bodies_not_activity_records(
    dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fresh adapter indexes the queue without rehydrating its activities.

    The index is rebuilt by every adapter, and one is composed per received
    activity, so a hydrating read of every queued ``Add`` made each
    fan-out cost O(queue) model validations (#4906).  The sealed body is what
    the outbox delivers (VM-08-003), so it is what the index reads.
    """
    for index in range(3):
        _queue_announce(dl, _entry(index), PEER_A)
    queued = set(dl.outbox_list())
    read_ids: list[str] = []
    original_read = dl.read

    def _spy(
        object_id: str, *args: Any, **kwargs: Any
    ) -> PersistableModel | None:
        read_ids.append(object_id)
        return original_read(object_id, *args, **kwargs)

    monkeypatch.setattr(dl, "read", _spy)

    adapter = SyncActivityAdapter(dl)
    assert (
        adapter.send_add_log_entry(
            _entry(1), OWNER, [PEER_A], at=authored_at()
        )
        is False
    )

    assert queued.isdisjoint(read_ids), sorted(queued & set(read_ids))


@pytest.mark.spec("SYNC-15-012")
def test_a_fresh_adapter_sees_the_rows_another_adapter_queued(
    dl: SqliteDataLayer,
) -> None:
    """The index is the store's queue, not the adapter's own history."""
    _queue_announce(dl, _entry(1), PEER_A)

    adapter = SyncActivityAdapter(dl)

    assert (
        adapter.send_add_log_entry(
            _entry(1), OWNER, [PEER_A], at=authored_at()
        )
        is False
    )
    assert (
        adapter.send_add_log_entry(
            _entry(1), OWNER, [PEER_B], at=authored_at()
        )
        is True
    )
    assert len(dl.outbox_list()) == 2


@pytest.mark.spec("SYNC-15-012")
def test_a_queued_row_with_no_sealed_body_is_not_pending(
    dl: SqliteDataLayer,
) -> None:
    """A row the outbox cannot deliver does not stand in for a real one.

    The outbox delivers only the sealed body (OX-07-001); a queued id with
    none is never delivered (OX-07-005), so it must not suppress the Add that would
    be (SYNC-15-012).
    """
    dl.outbox_append("urn:test:unsealed-announce")

    adapter = SyncActivityAdapter(dl)

    assert (
        adapter.send_add_log_entry(
            _entry(1), OWNER, [PEER_A], at=authored_at()
        )
        is True
    )


@pytest.mark.spec("SYNC-15-012")
def test_each_send_reads_only_the_rows_queued_since_the_last(
    dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fan-out does not re-read the whole queue for every Add.

    Every send queues a row, so the queue changes between any two sends; a
    rebuild that re-read every row made *n* sends cost O(n × queue) reads
    (#4906).  A sealed body is write-once, so a row read once stays read.
    """
    adapter = SyncActivityAdapter(dl)
    for index in range(4):
        assert adapter.send_add_log_entry(
            _entry(index), OWNER, [PEER_A], at=authored_at()
        )
    read_ids: list[str] = []
    original_read = dl.read

    def _spy(
        object_id: str, *args: Any, **kwargs: Any
    ) -> PersistableModel | None:
        read_ids.append(object_id)
        return original_read(object_id, *args, **kwargs)

    monkeypatch.setattr(dl, "read", _spy)
    newest = dl.outbox_list()[-1]

    assert adapter.send_add_log_entry(
        _entry(9), OWNER, [PEER_A], at=authored_at()
    )

    queued_reads = [
        object_id
        for object_id in read_ids
        if any(object_id.startswith(a) for a in dl.outbox_list()[:-1])
    ]
    assert all(object_id.startswith(newest) for object_id in queued_reads), (
        queued_reads
    )
    assert len(queued_reads) == 1, queued_reads


def _seal_raw(dl: SqliteDataLayer, activity_id: str, body: dict) -> None:
    """Seal *body* under *activity_id* as written, bypassing any factory."""
    dl.save(
        SealedOutboundBody(
            id_=sealed_body_id(activity_id),
            activity_id=activity_id,
            body=json.dumps(body),
        )
    )


_ENTRY = {"type": "CaseLedgerEntry", "id": "urn:test:entry"}


@pytest.mark.spec("SYNC-15-012")
@pytest.mark.parametrize(
    ("body", "entry_id", "recipients"),
    [
        (
            {"type": "Add", "object": _ENTRY, "to": [PEER_A, PEER_B]},
            "urn:test:entry",
            {PEER_A, PEER_B},
        ),
        (
            {"type": "Add", "object": _ENTRY, "to": PEER_A},
            "urn:test:entry",
            {PEER_A},
        ),
        (
            {"type": "Add", "object": _ENTRY, "to": [{"id": PEER_A}]},
            "urn:test:entry",
            {PEER_A},
        ),
        ({"type": "Reject", "object": _ENTRY, "to": [PEER_A]}, None, set()),
        (
            {"type": "Announce", "object": _ENTRY, "to": [PEER_A]},
            None,
            set(),
        ),
        ({"type": "Add", "object": "urn:test:entry"}, None, set()),
        (
            {"type": "Add", "object": {"type": "Note", "id": "urn:n"}},
            None,
            set(),
        ),
        (
            {"type": "Add", "object": {"type": "CaseLedgerEntry"}},
            None,
            set(),
        ),
    ],
    ids=[
        "add",
        "bare-recipient",
        "recipient-object",
        "not-an-add",
        "an-announce",
        "entry-by-reference",
        "not-a-ledger-entry",
        "entry-without-id",
    ],
)
def test_a_queued_row_is_read_from_its_sealed_body(
    dl: SqliteDataLayer, body: dict, entry_id: str | None, recipients: set[str]
) -> None:
    """Only an ``Add`` carrying an identified entry is indexed."""
    _seal_raw(dl, "urn:test:row", body)

    row = _read_queued_row(dl, "urn:test:row")

    assert row is not None
    assert row.entry_id == entry_id
    assert row.recipients == recipients


@pytest.mark.spec("SYNC-15-012")
def test_a_row_sealed_after_it_was_read_is_indexed_then(
    dl: SqliteDataLayer,
) -> None:
    """An unsealed row is not remembered as unsealed by the adapter."""
    entry = _entry(1)
    dl.outbox_append("urn:test:late-seal")
    adapter = SyncActivityAdapter(dl)
    assert adapter.send_add_log_entry(
        _entry(2), OWNER, [PEER_A], at=authored_at()
    )

    _seal_raw(
        dl,
        "urn:test:late-seal",
        {
            "type": "Add",
            "object": {"type": "CaseLedgerEntry", "id": entry.id_},
            "to": [PEER_B],
        },
    )

    assert (
        adapter.send_add_log_entry(entry, OWNER, [PEER_B], at=authored_at())
        is False
    )
