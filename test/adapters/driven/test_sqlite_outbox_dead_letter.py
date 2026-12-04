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

"""Tests for per-activity outbox attempt counter and dead-letter store.

Covers SqliteDataLayer methods added for OX-13-001 through OX-13-004:
- get_outbox_attempt_count / set_outbox_attempt_count / clear_outbox_attempt_count
- dead_letter_append / dead_letter_list

Also covers the inbox counterparts added for IE-06-004 (#4168):
- get_inbox_attempt_count / set_inbox_attempt_count / clear_inbox_attempt_count
- inbox_dead_letter_append / inbox_dead_letter_list

Fixtures ``dl``, ``file_dl``, and ``tmp_db_url`` come from conftest.py.

Retry bookkeeping is *per actor* (ADR-0073): an attempt counter and a
dead-letter entry both describe one actor's own failed delivery, so they live in
that actor's store.  Each test therefore reads back from the same store it wrote
to.  These tests originally read back through a second DataLayer on the
assumption that ``clone_for_actor`` shared an engine; it does not, because a
clone is a *different actor's store*.
"""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from test.support.act_clock import ACT_AT
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.outbox_dead_letter import (
    InboxDeadLetterEntry,
    OutboxDeadLetterEntry,
)

_ALICE = "https://example.org/actors/alice"
_BOB = "https://example.org/actors/bob"
_ACT_ID = "urn:test:activity-001"


@pytest.fixture
def alice_dl(dl: SqliteDataLayer) -> SqliteDataLayer:
    """Alice's own store, reached from *dl* via the named cross-actor route."""
    return dl.clone_for_actor(_ALICE)


# ---------------------------------------------------------------------------
# Attempt counter — AC-1 (OX-13-001)
# ---------------------------------------------------------------------------


def test_get_outbox_attempt_count_default_zero(
    alice_dl: SqliteDataLayer,
) -> None:
    """Attempt count starts at 0 for an unseen activity."""
    assert alice_dl.get_outbox_attempt_count(_ACT_ID) == 0


def test_set_and_get_outbox_attempt_count(alice_dl: SqliteDataLayer) -> None:
    """set_outbox_attempt_count persists the value returned by get."""
    alice_dl.set_outbox_attempt_count(_ACT_ID, 5)
    assert alice_dl.get_outbox_attempt_count(_ACT_ID) == 5


def test_set_outbox_attempt_count_upsert(alice_dl: SqliteDataLayer) -> None:
    """Setting the count twice keeps only the latest value."""
    alice_dl.set_outbox_attempt_count(_ACT_ID, 3)
    alice_dl.set_outbox_attempt_count(_ACT_ID, 7)
    assert alice_dl.get_outbox_attempt_count(_ACT_ID) == 7


def test_clear_outbox_attempt_count_resets_to_zero(
    alice_dl: SqliteDataLayer,
) -> None:
    """clear_outbox_attempt_count makes the count return 0 again."""
    alice_dl.set_outbox_attempt_count(_ACT_ID, 5)
    alice_dl.clear_outbox_attempt_count(_ACT_ID)
    assert alice_dl.get_outbox_attempt_count(_ACT_ID) == 0


def test_clear_outbox_attempt_count_noop_if_absent(
    alice_dl: SqliteDataLayer,
) -> None:
    """clear_outbox_attempt_count is safe to call when no count is recorded."""
    alice_dl.clear_outbox_attempt_count(_ACT_ID)  # should not raise
    assert alice_dl.get_outbox_attempt_count(_ACT_ID) == 0


def test_attempt_counts_are_actor_scoped(dl: SqliteDataLayer) -> None:
    """Attempt counts for different actors are independent."""
    actor_a = dl.clone_for_actor(_ALICE)
    actor_b = dl.clone_for_actor(_BOB)

    actor_a.set_outbox_attempt_count(_ACT_ID, 5)
    assert actor_b.get_outbox_attempt_count(_ACT_ID) == 0


def test_attempt_count_distinct_per_activity(
    alice_dl: SqliteDataLayer,
) -> None:
    """Different activity IDs maintain independent counters."""
    act2 = "urn:test:activity-002"
    alice_dl.set_outbox_attempt_count(_ACT_ID, 3)
    alice_dl.set_outbox_attempt_count(act2, 7)
    assert alice_dl.get_outbox_attempt_count(_ACT_ID) == 3
    assert alice_dl.get_outbox_attempt_count(act2) == 7


# ---------------------------------------------------------------------------
# Dead-letter store — AC-2/AC-4 (OX-13-002, OX-13-004)
# ---------------------------------------------------------------------------


def test_dead_letter_list_initially_empty(dl: SqliteDataLayer) -> None:
    """dead_letter_list returns [] before any entries are appended."""
    assert dl.dead_letter_list() == []


def test_dead_letter_append_and_list(alice_dl: SqliteDataLayer) -> None:
    """dead_letter_append writes a record readable via dead_letter_list."""
    alice_dl.dead_letter_append(
        _ACT_ID,
        reason="max_attempts_exhausted",
        total_attempts=12,
        failed_recipients=[_BOB],
    )
    entries = alice_dl.dead_letter_list()
    assert len(entries) == 1
    entry = entries[0]
    assert entry.activity_id == _ACT_ID
    assert entry.reason == "max_attempts_exhausted"
    assert entry.total_attempts == 12
    assert _BOB in entry.failed_recipients


def test_dead_letter_entry_carries_actor_id(alice_dl: SqliteDataLayer) -> None:
    """dead_letter_append records the actor that owned the failing outbox.

    The store already fixes whose outbox this was, so ``actor_id`` is not an
    argument — it is read off the DataLayer.  The field survives because a
    fanned-out operator view needs each entry to name its origin once the
    entries are pooled outside their stores.
    """
    alice_dl.dead_letter_append(
        _ACT_ID,
        reason="max_attempts_exhausted",
        total_attempts=12,
        failed_recipients=[],
    )
    entries = alice_dl.dead_letter_list()
    assert entries[0].actor_id == _ALICE


def test_dead_letter_list_is_actor_scoped(dl: SqliteDataLayer) -> None:
    """Each actor's dead-letter list holds only that actor's entries.

    This replaces a test that asserted ``dead_letter_list`` "returns all
    entries regardless of originating actor" — true of the shared pool it was
    written against, and made impossible by ADR-0073.  A node-wide operator
    view is an explicit fan-out over hosted actors, which is what the second
    half of this test performs.
    """
    actor_ids = [f"https://example.org/actors/actor-{i}" for i in range(3)]
    for i, actor_id in enumerate(actor_ids):
        actor = dl.clone_for_actor(actor_id)
        actor.dead_letter_append(
            f"urn:test:activity-{i}",
            reason="max_attempts_exhausted",
            total_attempts=12,
            failed_recipients=[],
        )

    # No actor sees another's entry, and the store the clones were made from
    # sees none of them.
    for i, actor_id in enumerate(actor_ids):
        entries = dl.clone_for_actor(actor_id).dead_letter_list()
        assert [e.activity_id for e in entries] == [f"urn:test:activity-{i}"]
    assert dl.dead_letter_list() == []

    # The node-wide view is assembled, not queried.
    pooled = [
        entry
        for actor_id in actor_ids
        for entry in dl.clone_for_actor(actor_id).dead_letter_list()
    ]
    assert len(pooled) == 3
    assert {e.actor_id for e in pooled} == set(actor_ids)


def test_dead_letter_entry_has_timestamp(alice_dl: SqliteDataLayer) -> None:
    """Each dead-letter entry carries a recorded_at timestamp."""
    alice_dl.dead_letter_append(
        _ACT_ID,
        reason="max_attempts_exhausted",
        total_attempts=12,
        failed_recipients=[],
    )
    entry = alice_dl.dead_letter_list()[0]
    assert entry.recorded_at is not None


def test_dead_letter_list_skips_corrupted_entries(
    alice_dl: SqliteDataLayer,
    dl: SqliteDataLayer,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """dead_letter_list silently skips undeserializable entries and returns valid ones."""
    from datetime import UTC, datetime

    valid_data = {
        "type_": "OutboxDeadLetterEntry",
        "id_": "urn:test:valid-dl-entry",
        "activity_id": _ACT_ID,
        "actor_id": _ALICE,
        "reason": "max_attempts_exhausted",
        "total_attempts": 12,
        "failed_recipients": [],
        "recorded_at": datetime.now(UTC).isoformat(),
    }
    corrupted_data = {
        "type_": "OutboxDeadLetterEntry"
    }  # missing required fields

    monkeypatch.setattr(
        dl,
        "by_type",
        lambda _type: {"id-valid": valid_data, "id-corrupt": corrupted_data},
    )

    import logging

    with caplog.at_level(logging.WARNING):
        entries = dl.dead_letter_list()

    assert len(entries) == 1
    assert entries[0].activity_id == _ACT_ID
    assert "could not reconstruct" in caplog.text


def test_dead_letter_ledger_entry_id_roundtrip(
    alice_dl: SqliteDataLayer,
) -> None:
    """ledger_entry_id is persisted and readable from the dead-letter store.

    OX-14-001: the entry correlates an exhausted activity to its canonical
    CaseLedgerEntry.
    """
    ledger_id = "urn:case:test-case/log/0"
    alice_dl.dead_letter_append(
        _ACT_ID,
        reason="max_attempts_exhausted",
        total_attempts=12,
        failed_recipients=[_BOB],
        ledger_entry_id=ledger_id,
    )
    entries = alice_dl.dead_letter_list()
    assert len(entries) == 1
    assert entries[0].ledger_entry_id == ledger_id


def test_dead_letter_ledger_entry_id_defaults_to_none(
    alice_dl: SqliteDataLayer,
) -> None:
    """ledger_entry_id is None when not provided (non-ledger activities).

    OX-14-001 (AC-4): non-ledger activities dead-letter with the correlation
    absent rather than fabricated.
    """
    alice_dl.dead_letter_append(
        _ACT_ID,
        reason="max_attempts_exhausted",
        total_attempts=12,
        failed_recipients=[],
    )
    entries = alice_dl.dead_letter_list()
    assert len(entries) == 1
    assert entries[0].ledger_entry_id is None


@pytest.mark.spec("OX-14-001", "OX-14-002")
def test_resolve_ledger_entry_id_reads_inline_object_from_sqlite(
    alice_dl: SqliteDataLayer,
) -> None:
    """_resolve_ledger_entry_id extracts the entry ID from a stored Add(CaseLedgerEntry).

    AC-7 (seam): verifies that a real Add(CaseLedgerEntry) activity sealed
    into SqliteDataLayer, as the sync adapter seals it, carries its inline
    CaseLedgerEntry with an accessible id.  The CaseLedgerEntry is committed
    (saved) before the Announce is queued — the emit-after-commit invariant
    (OX-14-002) means the entry is always resolvable when
    _resolve_ledger_entry_id runs.
    """
    from vultron.adapters.driving.fastapi.outbox_handler.bookkeeping import (
        _resolve_ledger_entry_id,
    )
    from vultron.adapters.outbox_sealed_body import seal_outbound_body
    from vultron.wire.as2.factories import add_log_entry_activity
    from vultron.wire.as2.vocab.objects.case_ledger_entry import (
        as_CaseLedgerEntry,
    )

    wire_entry = make(
        as_CaseLedgerEntry,
        context="urn:case:seam-test",
        log_index=0,
        log_object_id="urn:activity:seam-object",
        semantic_type="SeamTest",
        payload_snapshot={"id": "urn:activity:seam-object"},
        received_at=ACT_AT,
        published=ACT_AT,
    )
    ledger_entry_id = wire_entry.id_
    announce = add_log_entry_activity(
        entry=wire_entry,
        actor=_ALICE,
        to=[_BOB],
        at=authored_at(),
    )
    alice_dl.save(announce)
    seal_outbound_body(alice_dl, announce)

    result = _resolve_ledger_entry_id(announce.id_, alice_dl)

    assert result == ledger_entry_id


# ---------------------------------------------------------------------------
# Inbox attempt counter (IE-06-004, #4168 AC-3)
# ---------------------------------------------------------------------------


def test_get_inbox_attempt_count_default_zero(
    alice_dl: SqliteDataLayer,
) -> None:
    """Inbox attempt count starts at 0 for an unseen activity."""
    assert alice_dl.get_inbox_attempt_count(_ACT_ID) == 0


def test_set_and_get_inbox_attempt_count(alice_dl: SqliteDataLayer) -> None:
    """set_inbox_attempt_count persists the value returned by get."""
    alice_dl.set_inbox_attempt_count(_ACT_ID, 4)
    assert alice_dl.get_inbox_attempt_count(_ACT_ID) == 4


def test_set_inbox_attempt_count_upsert(alice_dl: SqliteDataLayer) -> None:
    """Setting the inbox count twice keeps only the latest value."""
    alice_dl.set_inbox_attempt_count(_ACT_ID, 2)
    alice_dl.set_inbox_attempt_count(_ACT_ID, 9)
    assert alice_dl.get_inbox_attempt_count(_ACT_ID) == 9


def test_clear_inbox_attempt_count_resets_to_zero(
    alice_dl: SqliteDataLayer,
) -> None:
    """clear_inbox_attempt_count makes the count return 0 again."""
    alice_dl.set_inbox_attempt_count(_ACT_ID, 4)
    alice_dl.clear_inbox_attempt_count(_ACT_ID)
    assert alice_dl.get_inbox_attempt_count(_ACT_ID) == 0


def test_clear_inbox_attempt_count_noop_if_absent(
    alice_dl: SqliteDataLayer,
) -> None:
    """clear_inbox_attempt_count is safe to call when no count is recorded."""
    alice_dl.clear_inbox_attempt_count(_ACT_ID)  # should not raise
    assert alice_dl.get_inbox_attempt_count(_ACT_ID) == 0


@pytest.mark.spec("IE-06-011")
def test_inbox_and_outbox_attempt_counts_are_independent(
    alice_dl: SqliteDataLayer,
) -> None:
    """Inbox and outbox counters for the same activity ID are independent."""
    alice_dl.set_inbox_attempt_count(_ACT_ID, 3)
    alice_dl.set_outbox_attempt_count(_ACT_ID, 7)
    assert alice_dl.get_inbox_attempt_count(_ACT_ID) == 3
    assert alice_dl.get_outbox_attempt_count(_ACT_ID) == 7


@pytest.mark.spec("IE-06-004")
@pytest.mark.spec("IE-06-011")
def test_inbox_attempt_count_survives_store_restart(tmp_db_url: str) -> None:
    """Inbox attempt count persists after closing and re-opening the store.

    AC-3 of #4168 and the IE-06-004 verification clause: "the attempt count
    survives a restart of the store".  Uses a file-backed store (not
    :memory:) so the SQLite file outlives the first DataLayer instance.
    """
    actor_id = _ALICE

    dl_first = SqliteDataLayer(tmp_db_url, actor_id=actor_id)
    dl_first.set_inbox_attempt_count(_ACT_ID, 5)
    dl_first.close()

    # Simulate a process restart by creating a new DataLayer instance
    # against the same file.
    dl_second = SqliteDataLayer(tmp_db_url, actor_id=actor_id)
    count_after_restart = dl_second.get_inbox_attempt_count(_ACT_ID)
    dl_second.close()

    assert count_after_restart == 5, (
        "Inbox attempt count must survive closing and re-opening the store"
        " (IE-06-004, #4168 AC-3)"
    )


# ---------------------------------------------------------------------------
# Inbox dead-letter store (IE-06-004, #4168)
# ---------------------------------------------------------------------------


def test_inbox_dead_letter_list_initially_empty(
    alice_dl: SqliteDataLayer,
) -> None:
    """inbox_dead_letter_list returns [] before any entries are appended."""
    assert alice_dl.inbox_dead_letter_list() == []


def test_inbox_dead_letter_append_and_list(alice_dl: SqliteDataLayer) -> None:
    """inbox_dead_letter_append writes a record readable via inbox_dead_letter_list."""
    alice_dl.inbox_dead_letter_append(
        _ACT_ID,
        reason="processing_error",
        total_attempts=12,
        last_error="RuntimeError: handler bug",
    )
    entries = alice_dl.inbox_dead_letter_list()
    assert len(entries) == 1
    entry = entries[0]
    assert entry.activity_id == _ACT_ID
    assert entry.reason == "processing_error"
    assert entry.total_attempts == 12
    assert entry.last_error == "RuntimeError: handler bug"


def test_inbox_dead_letter_entry_carries_actor_id(
    alice_dl: SqliteDataLayer,
) -> None:
    """inbox_dead_letter_append records the actor that owned the failing inbox."""
    alice_dl.inbox_dead_letter_append(
        _ACT_ID,
        reason="processing_error",
        total_attempts=1,
    )
    entries = alice_dl.inbox_dead_letter_list()
    assert len(entries) == 1
    assert entries[0].actor_id == _ALICE


@pytest.mark.spec("IE-06-004")
@pytest.mark.spec("IE-06-011")
def test_inbox_dead_letter_survives_store_restart(tmp_db_url: str) -> None:
    """Inbox dead-letter entries persist after closing and re-opening the store.

    Companion to test_inbox_attempt_count_survives_store_restart: verifies
    the dead-letter record itself also survives (IE-06-004, #4168 AC-3).
    """
    actor_id = _ALICE

    dl_first = SqliteDataLayer(tmp_db_url, actor_id=actor_id)
    dl_first.inbox_dead_letter_append(
        _ACT_ID,
        reason="processing_error",
        total_attempts=12,
        last_error="RuntimeError: deterministic bug",
    )
    dl_first.close()

    dl_second = SqliteDataLayer(tmp_db_url, actor_id=actor_id)
    entries = dl_second.inbox_dead_letter_list()
    dl_second.close()

    assert len(entries) == 1, (
        "Dead-letter entries must survive closing and re-opening the store"
        " (IE-06-004, #4168 AC-3)"
    )
    assert entries[0].activity_id == _ACT_ID
    assert entries[0].total_attempts == 12


# ---------------------------------------------------------------------------
# recorded_at comes from the store's bookkeeping clock (ADR-0176)
# ---------------------------------------------------------------------------


class _FixedBookkeepingClock:
    def __init__(self, at: datetime) -> None:
        self.at = at
        self.reads = 0

    def bookkeeping_now(self) -> datetime:
        self.reads += 1
        return self.at


_BOOKKEPT = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)


def test_dead_letters_stamp_from_the_bookkeeping_clock() -> None:
    clock = _FixedBookkeepingClock(_BOOKKEPT)
    store = SqliteDataLayer(
        "sqlite:///:memory:", actor_id=_ALICE, bookkeeping_clock=clock
    )
    store.dead_letter_append(
        _ACT_ID, reason="max", total_attempts=1, failed_recipients=[_BOB]
    )
    store.inbox_dead_letter_append(_ACT_ID, reason="max", total_attempts=1)

    assert [e.recorded_at for e in store.dead_letter_list()] == [_BOOKKEPT]
    assert [e.recorded_at for e in store.inbox_dead_letter_list()] == [
        _BOOKKEPT
    ]
    assert clock.reads == 2


def test_a_cloned_store_keeps_the_bookkeeping_clock() -> None:
    clock = _FixedBookkeepingClock(_BOOKKEPT)
    store = SqliteDataLayer(
        "sqlite:///:memory:", actor_id=_ALICE, bookkeeping_clock=clock
    )
    clone = store.clone_for_actor(_BOB)
    clone.dead_letter_append(
        _ACT_ID, reason="max", total_attempts=1, failed_recipients=[_ALICE]
    )

    assert [e.recorded_at for e in clone.dead_letter_list()] == [_BOOKKEPT]


@pytest.mark.parametrize(
    "entry_type", [OutboxDeadLetterEntry, InboxDeadLetterEntry]
)
def test_a_dead_letter_entry_needs_its_recorded_at(
    entry_type: type[InboxDeadLetterEntry | OutboxDeadLetterEntry],
) -> None:
    with pytest.raises(ValidationError, match="recorded_at"):
        # The missing ``recorded_at`` is the refusal under test.
        entry_type(  # pyright: ignore[reportCallIssue]
            activity_id=_ACT_ID,
            actor_id=_ALICE,
            reason="max",
            total_attempts=1,
        )
