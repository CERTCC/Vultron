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

"""Tests for SqliteDataLayer inbox/outbox queue operations and enqueue callback.

Covers: inbox_append/list/pop, outbox_append/list/pop, file-backed
integration, set_enqueue_callback, and clone_for_actor.
Fixtures (dl, file_dl, scoped_dl) come from conftest.
"""

import pytest

from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

# ---------------------------------------------------------------------------
# Inbox queue methods
# ---------------------------------------------------------------------------


def test_inbox_starts_empty(dl: SqliteDataLayer) -> None:
    assert dl.inbox_list() == []


def test_inbox_append_and_list(dl: SqliteDataLayer) -> None:
    dl.inbox_append("https://example.org/activities/001")
    assert "https://example.org/activities/001" in dl.inbox_list()


def test_inbox_pop_fifo_order(dl: SqliteDataLayer) -> None:
    dl.inbox_append("https://example.org/activities/001")
    dl.inbox_append("https://example.org/activities/002")
    assert dl.inbox_pop() == "https://example.org/activities/001"
    assert len(dl.inbox_list()) == 1


def test_inbox_pop_empty_returns_none(dl: SqliteDataLayer) -> None:
    assert dl.inbox_pop() is None


# ---------------------------------------------------------------------------
# Outbox queue methods
# ---------------------------------------------------------------------------


def test_outbox_starts_empty(dl: SqliteDataLayer) -> None:
    assert dl.outbox_list() == []


def test_outbox_append_and_list(dl: SqliteDataLayer) -> None:
    dl.outbox_append("https://example.org/activities/sent-001")
    assert "https://example.org/activities/sent-001" in dl.outbox_list()


def test_outbox_pop_fifo_order(dl: SqliteDataLayer) -> None:
    dl.outbox_append("https://example.org/activities/sent-001")
    dl.outbox_append("https://example.org/activities/sent-002")
    assert dl.outbox_pop() == "https://example.org/activities/sent-001"
    assert len(dl.outbox_list()) == 1


def test_outbox_pop_empty_returns_none(dl: SqliteDataLayer) -> None:
    assert dl.outbox_pop() is None


# ---------------------------------------------------------------------------
# Outbox-id idempotency check (OX-06-002, ADR-0119)
# ---------------------------------------------------------------------------


@pytest.mark.spec("OX-06-003")
def test_outbox_append_reports_that_it_queued(dl: SqliteDataLayer) -> None:
    assert dl.outbox_append("urn:test:once") is True
    assert dl.outbox_list() == ["urn:test:once"]


@pytest.mark.spec("OX-06-002")
@pytest.mark.spec("OX-06-003")
def test_an_id_already_pending_is_not_queued_again(
    dl: SqliteDataLayer,
) -> None:
    dl.outbox_append("urn:test:first")
    dl.outbox_append("urn:test:retried")
    dl.outbox_append("urn:test:last")

    assert dl.outbox_append("urn:test:retried") is False

    # One row, still in its first place: the retry did not move it.
    assert dl.outbox_list() == [
        "urn:test:first",
        "urn:test:retried",
        "urn:test:last",
    ]


@pytest.mark.spec("OX-06-004")
def test_an_id_no_longer_pending_is_queued_again(dl: SqliteDataLayer) -> None:
    """Delivery pops the row; the same id is queued again, not lost."""
    dl.outbox_append("urn:test:delivered")
    assert dl.outbox_pop() == "urn:test:delivered"

    assert dl.outbox_append("urn:test:delivered") is True
    assert dl.outbox_list() == ["urn:test:delivered"]


@pytest.mark.integration
@pytest.mark.spec("OX-06-002")
def test_concurrent_appends_to_a_file_backed_store_queue_one_row(
    file_dl: SqliteDataLayer,
) -> None:
    """File-backed sessions are not serialized; the one statement still is."""
    import threading

    writers = 8
    barrier = threading.Barrier(writers)
    results: list[bool] = []
    lock = threading.Lock()

    def _append() -> None:
        barrier.wait()
        queued = file_dl.outbox_append("urn:test:raced")
        with lock:
            results.append(queued)

    threads = [threading.Thread(target=_append) for _ in range(writers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == [False] * (writers - 1) + [True]
    assert file_dl.outbox_list() == ["urn:test:raced"]


@pytest.mark.spec("OX-06-002")
def test_the_inbox_does_not_take_the_outbox_check(dl: SqliteDataLayer) -> None:
    """The check is the outbox's: an id in the inbox does not block it."""
    dl.inbox_append("urn:test:shared")
    assert dl.outbox_append("urn:test:shared") is True
    assert dl.inbox_list() == ["urn:test:shared"]


# ---------------------------------------------------------------------------
# The store enforces OX-06-002: a partial UNIQUE index on outbox rows (#4629)
# ---------------------------------------------------------------------------


def _insert_raw_queue_row(
    dl: SqliteDataLayer, queue: str, activity_id: str
) -> None:
    """Insert a queue row with plain SQL, bypassing every code-level check."""
    from sqlalchemy import text

    with dl._engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO vultron_queue (queue, activity_id)"
                " VALUES (:queue, :activity_id)"
            ),
            {"queue": queue, "activity_id": activity_id},
        )


@pytest.mark.spec("OX-06-002")
def test_the_store_refuses_a_second_pending_outbox_row(
    dl: SqliteDataLayer,
) -> None:
    """The index, not the append code, rejects a raw duplicate outbox row."""
    from sqlalchemy.exc import IntegrityError

    _insert_raw_queue_row(dl, "outbox", "urn:test:dup")
    with pytest.raises(IntegrityError):
        _insert_raw_queue_row(dl, "outbox", "urn:test:dup")
    assert dl.outbox_list() == ["urn:test:dup"]


def test_the_outbox_index_does_not_cover_the_inbox(
    dl: SqliteDataLayer,
) -> None:
    """The inbox has no no-duplicate rule; a repeated inbox id is kept."""
    dl.inbox_append("urn:test:again")
    dl.inbox_append("urn:test:again")
    assert dl.inbox_list() == ["urn:test:again", "urn:test:again"]


@pytest.mark.integration
@pytest.mark.spec("OX-06-002")
def test_a_store_without_the_outbox_index_is_refused_at_open(
    file_dl: SqliteDataLayer,
) -> None:
    """A store written before the index fails loudly, naming the reset."""
    from sqlalchemy import text

    from vultron.adapters.driven.datalayer_sqlite.schema import (
        OUTBOX_PENDING_INDEX,
    )
    from vultron.errors import VultronStaleStoreError

    with file_dl._engine.begin() as conn:
        conn.execute(text(f"DROP INDEX {OUTBOX_PENDING_INDEX}"))

    with pytest.raises(VultronStaleStoreError, match="must be reset"):
        SqliteDataLayer(file_dl.db_url, actor_id=file_dl.actor_id)


# ---------------------------------------------------------------------------
# File-backed integration test
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_file_backed_store_and_retrieve(file_dl: SqliteDataLayer) -> None:
    """Data written to a file-backed DataLayer is readable from the same URL."""
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    note = make(as_Note, content="Integration test note")
    file_dl.save(note)
    result = file_dl.read(note.id_)
    assert result is not None
    assert result.id_ == note.id_  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# enqueue_callback — outbox_append (AC-1)
#
# There is no ``record_outbox_item`` counterpart.  Its distinguishing behaviour
# was firing the callback for an actor *other* than the DataLayer's own, which
# ADR-0073 removes: the queue is in the owning actor's store, so the only actor
# an append can notify is that store's.  Two tests that had been mechanically
# rewritten to call ``outbox_append`` were left here asserting the old explicit
# actor, and once corrected were exact duplicates of the two above.
# ---------------------------------------------------------------------------


def test_outbox_append_calls_callback_with_actor_id(
    scoped_dl: SqliteDataLayer,
) -> None:
    """outbox_append fires the enqueue_callback with the actor_id."""
    calls: list[str] = []
    scoped_dl.set_enqueue_callback(calls.append)
    scoped_dl.outbox_append("urn:test:act-001")
    assert calls == ["https://example.org/alice"]


@pytest.mark.spec("OX-06-002")
def test_outbox_append_does_not_call_back_for_an_id_already_pending(
    scoped_dl: SqliteDataLayer,
) -> None:
    """Nothing was queued, so there is nothing new for the drain to wake on."""
    calls: list[str] = []
    scoped_dl.set_enqueue_callback(calls.append)
    scoped_dl.outbox_append("urn:test:act-001")
    scoped_dl.outbox_append("urn:test:act-001")
    assert calls == ["https://example.org/alice"]


def test_outbox_append_no_callback_by_default() -> None:
    """outbox_append does not raise when no callback is set (default)."""
    dl = SqliteDataLayer(
        "sqlite:///:memory:", actor_id="https://example.org/bob"
    )
    dl.outbox_append("urn:test:act-001")  # should not raise
    dl.clear_all()
    dl.close()


def test_outbox_append_callback_cleared_by_set_none(
    scoped_dl: SqliteDataLayer,
) -> None:
    """set_enqueue_callback(None) disables future notifications."""
    calls: list[str] = []
    scoped_dl.set_enqueue_callback(calls.append)
    scoped_dl.set_enqueue_callback(None)
    scoped_dl.outbox_append("urn:test:act-001")
    assert calls == []


def test_clone_for_actor_inherits_callback() -> None:
    """clone_for_actor() inherits the parent's enqueue_callback."""
    calls: list[str] = []
    parent = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://test.example/api/v2/actors/test-actor",
    )
    parent.set_enqueue_callback(calls.append)
    clone = parent.clone_for_actor("https://example.org/alice")
    clone.outbox_append("urn:test:act-003")
    assert calls == ["https://example.org/alice"]
    parent.clear_all()
    parent.close()


def test_enqueue_callback_exception_does_not_propagate(
    scoped_dl: SqliteDataLayer,
) -> None:
    """A callback that raises must not abort the outbox_append operation."""

    def bad_callback(actor_id: str) -> None:
        raise RuntimeError("callback failure")

    scoped_dl.set_enqueue_callback(bad_callback)
    scoped_dl.outbox_append("urn:test:act-001")
    assert "urn:test:act-001" in scoped_dl.outbox_list()


def test_set_enqueue_callback_replaces_previous(
    scoped_dl: SqliteDataLayer,
) -> None:
    """set_enqueue_callback replaces any previously registered callback."""
    calls_a: list[str] = []
    calls_b: list[str] = []
    scoped_dl.set_enqueue_callback(calls_a.append)
    scoped_dl.set_enqueue_callback(calls_b.append)
    scoped_dl.outbox_append("urn:test:act-001")
    assert calls_a == []
    assert calls_b == ["https://example.org/alice"]
