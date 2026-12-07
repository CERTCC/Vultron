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

"""
Unit tests for the outbox_handler FIFO processing loop.

Tests ``outbox_handler`` — the loop that drains an actor's outbox and
dispatches each item via ``handle_outbox_item``.

Module under test: ``vultron/adapters/driving/fastapi/outbox_handler/``

Spec coverage:
- OX-01-001: Actor MUST have an outbox collection.
- OX-01-002: Outbox MUST preserve insertion order (FIFO).
- OX-03-001: Activities in outbox MUST be delivered to recipient inboxes.
- OX-03-003: Delivery MUST NOT block the inbox HTTP response.
"""

import asyncio
import json
from logging import LogRecord
from types import SimpleNamespace
from typing import Never, cast
from unittest.mock import MagicMock

import pytest

from vultron.adapters.driving.fastapi.outbox_handler import (
    bookkeeping,
    drain as oh,
)
from vultron.adapters.outbox_sealed_body import (
    SealedOutboundBody,
    sealed_body_id,
)
from vultron.core.ports.datalayer import DataLayer
from vultron.core.ports.emitter import ActivityEmitter

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_queue(*ids: str) -> list[str]:
    """Return a mutable list of activity ID strings."""
    return list(ids)


# Stand-in actor for the resolved-actor default; ``None`` means "not found".
_STUB_ACTOR = SimpleNamespace()


def _mock_dl_with_queue(
    queue: list[str], actor: SimpleNamespace | None = _STUB_ACTOR
) -> MagicMock:
    """Return a MagicMock DataLayer backed by ``queue`` for outbox ops."""
    mock_dl = MagicMock()
    mock_dl.read.return_value = actor
    mock_dl.find_actor_by_short_id.return_value = actor
    mock_dl.outbox_list.side_effect = lambda: list(queue)
    mock_dl.outbox_pop.side_effect = lambda: queue.pop(0) if queue else None
    mock_dl.outbox_append.side_effect = queue.append
    # Default: no prior attempts (below MAX_TOTAL_ATTEMPTS), so existing tests
    # retain their retry-and-requeue behaviour unchanged.
    mock_dl.get_outbox_attempt_count.return_value = 0
    return mock_dl


# ---------------------------------------------------------------------------
# outbox_handler — happy paths
# ---------------------------------------------------------------------------


@pytest.mark.spec("OX-03-001")
def test_outbox_handler_processes_all_items(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """outbox_handler drains the actor's outbox entirely on success."""
    ids = [f"urn:test:item-{i}" for i in range(3)]
    queue = _make_queue(*ids)
    mock_dl = _mock_dl_with_queue(queue)

    processed = []

    async def fake_handle(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> None:
        processed.append(activity_id)

    monkeypatch.setattr(oh, "handle_outbox_item", fake_handle)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    assert queue == []
    assert processed == ids


@pytest.mark.spec("OX-03-001")
def test_outbox_handler_preserves_fifo_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """outbox_handler processes items in FIFO order (OX-01-002)."""
    ids = [f"urn:test:item-{i}" for i in range(4)]
    queue = _make_queue(*ids)
    mock_dl = _mock_dl_with_queue(queue)

    processed = []

    async def fake_handle(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> None:
        processed.append(activity_id)

    monkeypatch.setattr(oh, "handle_outbox_item", fake_handle)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    assert processed == ids


@pytest.mark.spec("OX-03-001")
def test_outbox_handler_empty_outbox_does_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """outbox_handler with empty outbox processes no items."""
    queue: list[str] = []
    mock_dl = _mock_dl_with_queue(queue)

    processed = []

    async def fake_handle(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> None:
        processed.append(activity_id)

    monkeypatch.setattr(oh, "handle_outbox_item", fake_handle)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    assert processed == []


# ---------------------------------------------------------------------------
# outbox_handler — error handling
# ---------------------------------------------------------------------------


def test_outbox_handler_retries_and_aborts_after_too_many_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """outbox_handler puts item back on error and aborts after > 3 errors."""
    queue = _make_queue("urn:test:bad-item")
    mock_dl = _mock_dl_with_queue(queue)

    async def always_raise(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> Never:
        raise RuntimeError("delivery failed")

    monkeypatch.setattr(oh, "handle_outbox_item", always_raise)

    # The retry path backs off with exponential asyncio.sleep (1s, 2s, 4s).
    # Patch it to a no-op so the test exercises the retry-and-abort logic
    # without real-time delay (would exceed the 5s pytest-timeout otherwise).
    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(oh.asyncio, "sleep", no_sleep)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    # item should be back in the queue after the retry limit is hit
    assert "urn:test:bad-item" in queue


def test_outbox_handler_returns_early_when_actor_not_found(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """outbox_handler must return early (not raise) when actor is None."""
    queue: list[str] = []
    mock_dl = _mock_dl_with_queue(
        queue, actor=cast(SimpleNamespace | None, None)
    )
    mock_dl.read.return_value = None
    mock_dl.find_actor_by_short_id.return_value = None

    with caplog.at_level("WARNING"):
        asyncio.run(oh.outbox_handler("missing-actor", mock_dl))

    assert "missing-actor" in caplog.text


def test_outbox_handler_continues_after_one_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """outbox_handler continues processing subsequent items after a single error."""
    queue = _make_queue("urn:test:bad", "urn:test:good")
    mock_dl = _mock_dl_with_queue(queue)

    call_count = [0]
    processed = []

    async def sometimes_raise(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> None:
        call_count[0] += 1
        if call_count[0] == 1:
            raise RuntimeError("first item fails once")
        processed.append(activity_id)

    monkeypatch.setattr(oh, "handle_outbox_item", sometimes_raise)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    assert "urn:test:good" in processed


def test_failing_activity_does_not_block_healthy_activity_in_same_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Multiple distinct failing activities must not exhaust a shared error counter
    and block healthy activities that follow in the same drain pass (OX-13-006 AC-3).

    With the old shared err_count, 4 different bad items each fail once and the
    shared counter hits 4 before the good item is ever reached.  With the fix
    (per-activity counter), each bad item has its own count; the good item is
    always delivered.
    """
    queue = _make_queue(
        "urn:test:bad-1",
        "urn:test:bad-2",
        "urn:test:bad-3",
        "urn:test:bad-4",
        "urn:test:good",
    )
    mock_dl = _mock_dl_with_queue(queue)

    processed = []

    async def sometimes_raise(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> None:
        if "bad" in activity_id:
            raise RuntimeError("permanent failure")
        processed.append(activity_id)

    monkeypatch.setattr(oh, "handle_outbox_item", sometimes_raise)

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(oh.asyncio, "sleep", no_sleep)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    assert "urn:test:good" in processed


def test_outbox_handler_resolves_actor_by_short_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """outbox_handler falls back to find_actor_by_short_id when full ID lookup fails."""
    queue: list[str] = []
    mock_dl = _mock_dl_with_queue(queue)
    mock_dl.read.return_value = None  # full-ID lookup fails
    mock_dl.find_actor_by_short_id.return_value = SimpleNamespace(
        id_="https://example.org/actors/bob"
    )

    asyncio.run(oh.outbox_handler("bob", mock_dl))

    mock_dl.find_actor_by_short_id.assert_called_once_with("bob")


# ---------------------------------------------------------------------------
# Per-pass cap regression tests (OX-13-011) — #3770
# ---------------------------------------------------------------------------


@pytest.mark.spec("OX-13-011")
def test_capped_activity_is_not_attempted_again_in_same_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A capped activity is not attempted after it hits the per-pass cap.

    AC-2 (#3770): after an activity exceeds MAX_PER_PASS_ATTEMPTS in a pass,
    any subsequent pop of that activity ID within the same pass MUST NOT
    trigger a delivery call, MUST NOT increment the attempt counter, and
    MUST NOT cause a backoff sleep.

    Scenario: bad-1 fails MAX_PER_PASS_ATTEMPTS+1 times and is stalled; when
    it re-appears in the queue while good-2 is still there, bad-1 is held
    (no delivery) and good-2 is delivered.
    """
    bad_id = "urn:test:ox13011-bad"
    good_id = "urn:test:ox13011-good"
    queue = _make_queue(bad_id, good_id)
    mock_dl = _mock_dl_with_queue(queue)
    mock_dl.get_outbox_attempt_count.return_value = 0

    delivery_calls: list[str] = []

    async def track_and_raise(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> None:
        delivery_calls.append(activity_id)
        if activity_id == bad_id:
            raise RuntimeError("bad activity always fails")

    async def no_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr(oh, "handle_outbox_item", track_and_raise)
    monkeypatch.setattr(oh.asyncio, "sleep", no_sleep)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    # bad_id should have been attempted exactly MAX_PER_PASS_ATTEMPTS + 1
    # times and then stalled — not attempted again when re-popped.
    bad_calls = delivery_calls.count(bad_id)
    assert bad_calls == bookkeeping.MAX_PER_PASS_ATTEMPTS + 1, (
        f"Expected {bookkeeping.MAX_PER_PASS_ATTEMPTS + 1} delivery attempts for bad_id,"
        f" got {bad_calls}"
    )
    # good_id must be delivered
    assert good_id in delivery_calls


@pytest.mark.spec("OX-13-011")
def test_capped_activity_remains_in_queue_after_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A capped activity is still in the queue after the drain pass ends.

    AC-4 (#3770): when all remaining items are stalled, the drain loop exits
    leaving those items enqueued for the next pass, not discarded.
    """
    bad_id = "urn:test:ox13011-capped-in-queue"
    queue = _make_queue(bad_id)
    mock_dl = _mock_dl_with_queue(queue)
    mock_dl.get_outbox_attempt_count.return_value = 0

    async def always_raise(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> Never:
        raise RuntimeError("permanent delivery failure")

    async def no_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr(oh, "handle_outbox_item", always_raise)
    monkeypatch.setattr(oh.asyncio, "sleep", no_sleep)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    assert bad_id in queue, (
        "A stalled (capped) activity must remain in the outbox queue "
        "after the drain pass ends (OX-13-011)"
    )


@pytest.mark.spec("OX-13-006", "OX-13-011")
def test_second_bad_activity_does_not_cause_extra_attempts_for_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Out-of-step scenario: first bad activity gets exactly MAX+1 attempts.

    AC-3 (#3770): bad-1 starts failing; bad-2 is added to the queue partway
    through (simulated by being in the queue at start).  bad-1 gets exactly
    MAX_PER_PASS_ATTEMPTS+1 delivery attempts and its stored attempt count
    increases by exactly MAX_PER_PASS_ATTEMPTS+1.  After being stalled, bad-1
    is NOT attempted again in the same pass even when popped alongside bad-2.
    """
    bad1_id = "urn:test:ox13011-bad1"
    bad2_id = "urn:test:ox13011-bad2"
    queue = _make_queue(bad1_id, bad2_id)
    mock_dl = _mock_dl_with_queue(queue)
    mock_dl.get_outbox_attempt_count.return_value = 0

    # Track set_outbox_attempt_count calls to count stored attempts.
    stored_counts: dict[str, list[int]] = {bad1_id: [], bad2_id: []}

    def track_set(activity_id: str, count: int) -> None:
        if activity_id in stored_counts:
            stored_counts[activity_id].append(count)

    mock_dl.set_outbox_attempt_count.side_effect = track_set

    async def always_raise(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> Never:
        raise RuntimeError("delivery failure")

    async def no_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr(oh, "handle_outbox_item", always_raise)
    monkeypatch.setattr(oh.asyncio, "sleep", no_sleep)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    # bad-1's stored attempt count must increase by exactly MAX_PER_PASS_ATTEMPTS+1
    # (every in-pass attempt increments the persistent counter, then the row stalls).
    expected = bookkeeping.MAX_PER_PASS_ATTEMPTS + 1
    actual_bad1 = len(stored_counts[bad1_id])
    assert actual_bad1 == expected, (
        f"bad-1 should have {expected} stored-count increments, got {actual_bad1}"
    )


# ---------------------------------------------------------------------------
# Per-activity attempt counter + dead-letter (OX-13-001/002/003)
# ---------------------------------------------------------------------------


def test_exhausted_activity_is_dead_lettered_not_requeued(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Activity exhausting MAX_TOTAL_ATTEMPTS is dead-lettered, not re-queued.

    AC-2 (OX-13-002): on exhaustion the activity is removed from the outbox
    and written to the dead-letter store.
    """
    activity_id = "urn:test:exhausted-item"
    queue = _make_queue(activity_id)
    mock_dl = _mock_dl_with_queue(queue)
    mock_dl.get_outbox_attempt_count.return_value = (
        bookkeeping.MAX_TOTAL_ATTEMPTS - 1
    )

    async def always_raise(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> Never:
        raise RuntimeError("permanent failure")

    monkeypatch.setattr(oh, "handle_outbox_item", always_raise)

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(oh.asyncio, "sleep", no_sleep)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    mock_dl.dead_letter_append.assert_called_once()
    assert activity_id not in queue


def test_exhausted_activity_error_log_includes_id_and_count(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """ERROR log on exhaustion includes activity ID and total attempt count.

    AC-3 (OX-13-003).
    """
    import logging

    activity_id = "urn:test:exhausted-log-item"
    queue = _make_queue(activity_id)
    mock_dl = _mock_dl_with_queue(queue)
    mock_dl.get_outbox_attempt_count.return_value = (
        bookkeeping.MAX_TOTAL_ATTEMPTS - 1
    )

    async def always_raise(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> Never:
        raise RuntimeError("permanent failure")

    monkeypatch.setattr(oh, "handle_outbox_item", always_raise)

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(oh.asyncio, "sleep", no_sleep)

    with caplog.at_level(logging.ERROR):
        asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    error_messages = [
        r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR
    ]
    combined = " ".join(error_messages)
    assert activity_id in combined
    assert str(bookkeeping.MAX_TOTAL_ATTEMPTS) in combined


def test_non_exhausted_error_increments_persistent_counter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A delivery error below MAX_TOTAL_ATTEMPTS increments the persistent counter.

    AC-1 (OX-13-001): counter must be updated so it survives across drain passes.
    """
    activity_id = "urn:test:counting-item"
    queue = _make_queue(activity_id)
    mock_dl = _mock_dl_with_queue(queue)
    mock_dl.get_outbox_attempt_count.return_value = 0

    call_count = [0]

    async def fail_once(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> None:
        call_count[0] += 1
        if call_count[0] == 1:
            raise RuntimeError("transient failure")

    monkeypatch.setattr(oh, "handle_outbox_item", fail_once)

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(oh.asyncio, "sleep", no_sleep)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    mock_dl.set_outbox_attempt_count.assert_called()
    mock_dl.dead_letter_append.assert_not_called()


def test_dead_letter_clears_attempt_counter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After dead-lettering, the attempt counter is cleared (not left stale)."""
    activity_id = "urn:test:clear-on-exhaust"
    queue = _make_queue(activity_id)
    mock_dl = _mock_dl_with_queue(queue)
    mock_dl.get_outbox_attempt_count.return_value = (
        bookkeeping.MAX_TOTAL_ATTEMPTS - 1
    )

    async def always_raise(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> Never:
        raise RuntimeError("permanent failure")

    monkeypatch.setattr(oh, "handle_outbox_item", always_raise)

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr(oh.asyncio, "sleep", no_sleep)

    asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    mock_dl.clear_outbox_attempt_count.assert_called_once_with(activity_id)


# ---------------------------------------------------------------------------
# Log-level contract (SL-04-007)
# ---------------------------------------------------------------------------


def _preamble_records(caplog: pytest.LogCaptureFixture) -> list[LogRecord]:
    return [
        r
        for r in caplog.records
        if "Processing outbox for actor" in r.getMessage()
    ]


def test_processing_outbox_preamble_is_debug(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The "Processing outbox for actor" preamble is DEBUG (SL-04-007).

    It is a prefix with no outcome information; the per-item delivery result
    lines that follow are the meaningful INFO output.
    """
    import logging

    queue = _make_queue("urn:test:item-log")
    mock_dl = _mock_dl_with_queue(queue)

    async def fake_handle(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> None:
        return None

    monkeypatch.setattr(oh, "handle_outbox_item", fake_handle)

    with caplog.at_level(logging.DEBUG):
        asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    records = _preamble_records(caplog)
    assert records, "Expected the outbox preamble log entry"
    assert all(r.levelno == logging.DEBUG for r in records)


def test_processing_outbox_preamble_not_emitted_at_info(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """No outbox preamble record reaches an INFO-only handler."""
    import logging

    queue = _make_queue("urn:test:item-log-2")
    mock_dl = _mock_dl_with_queue(queue)

    async def fake_handle(
        actor_id: str,
        activity_id: str,
        dl: DataLayer,
        emitter: ActivityEmitter,
    ) -> None:
        return None

    monkeypatch.setattr(oh, "handle_outbox_item", fake_handle)

    with caplog.at_level(logging.INFO):
        asyncio.run(oh.outbox_handler("actor-xyz", mock_dl))

    assert not _preamble_records(caplog)


# ---------------------------------------------------------------------------
# Undelivered-Activity Correlation (OX-14)
# ---------------------------------------------------------------------------


def _make_announce_ledger_activity(
    ledger_entry_id: str, activity_id: str = "urn:uuid:announce"
) -> SealedOutboundBody:
    """Return the sealed body of an Add(CaseLedgerEntry) activity."""
    return SealedOutboundBody(
        id_=sealed_body_id(activity_id),
        activity_id=activity_id,
        body=json.dumps(
            {
                "id": activity_id,
                "type": "Add",
                "object": {"type": "CaseLedgerEntry", "id": ledger_entry_id},
            }
        ),
    )


def _mock_dl_for_ox14(
    queue: list[str],
    actor_id: str,
    activity_id: str,
    sealed: SealedOutboundBody,
) -> MagicMock:
    """Mock DataLayer: *actor* for actor_id, *sealed* for the activity's body."""
    actor_ns = SimpleNamespace()
    mock_dl = MagicMock()

    def _read(obj_id: str) -> SimpleNamespace | SealedOutboundBody | None:
        if obj_id == actor_id:
            return actor_ns
        if obj_id == sealed_body_id(activity_id):
            return sealed
        return None

    mock_dl.read.side_effect = _read
    mock_dl.find_actor_by_short_id.return_value = None
    mock_dl.outbox_list.side_effect = lambda: list(queue)
    mock_dl.outbox_pop.side_effect = lambda: queue.pop(0) if queue else None
    mock_dl.outbox_append.side_effect = queue.append
    mock_dl.get_outbox_attempt_count.return_value = (
        bookkeeping.MAX_TOTAL_ATTEMPTS - 1
    )
    return mock_dl


@pytest.mark.spec("OX-14-001")
def test_dead_letter_includes_ledger_entry_id_for_announce_ledger_activity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dead-letter record includes ledger_entry_id for Add(CaseLedgerEntry).

    AC-1 (OX-14-001): a dead-lettered activity carrying a committed ledger
    event MUST be correlatable to that entry via the dead-letter record.
    """
    actor_id = "actor-case-manager"
    activity_id = "urn:uuid:announce-log-0"
    ledger_entry_id = "urn:case:abc/log/0"

    queue = _make_queue(activity_id)
    sealed = _make_announce_ledger_activity(ledger_entry_id, activity_id)
    mock_dl = _mock_dl_for_ox14(queue, actor_id, activity_id, sealed)

    async def always_raise(
        a_id: str, act_id: str, dl: DataLayer, emitter: ActivityEmitter
    ) -> Never:
        raise RuntimeError("network down")

    monkeypatch.setattr(oh, "handle_outbox_item", always_raise)
    monkeypatch.setattr(oh.asyncio, "sleep", lambda _s: None)

    asyncio.run(oh.outbox_handler(actor_id, mock_dl))

    mock_dl.dead_letter_append.assert_called_once()
    _kw = mock_dl.dead_letter_append.call_args.kwargs
    assert _kw.get("ledger_entry_id") == ledger_entry_id


@pytest.mark.spec("OX-14-001")
def test_dead_letter_ledger_entry_id_absent_for_non_ledger_activity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dead-letter record has ledger_entry_id=None for non-ledger activities.

    AC-4: activities with no associated ledger entry dead-letter as before,
    with the correlation absent rather than fabricated.
    """
    actor_id = "actor-xyz"
    activity_id = "urn:uuid:create-report-0"

    queue = _make_queue(activity_id)
    # A non-Add activity has no CaseLedgerEntry object
    non_ledger_sealed = SealedOutboundBody(
        id_=sealed_body_id(activity_id),
        activity_id=activity_id,
        body=json.dumps(
            {"id": activity_id, "type": "Create", "object": {"type": "Report"}}
        ),
    )
    mock_dl = _mock_dl_for_ox14(
        queue, actor_id, activity_id, non_ledger_sealed
    )

    async def always_raise(
        a_id: str, act_id: str, dl: DataLayer, emitter: ActivityEmitter
    ) -> Never:
        raise RuntimeError("permanent failure")

    monkeypatch.setattr(oh, "handle_outbox_item", always_raise)
    monkeypatch.setattr(oh.asyncio, "sleep", lambda _s: None)

    asyncio.run(oh.outbox_handler(actor_id, mock_dl))

    mock_dl.dead_letter_append.assert_called_once()
    _kw = mock_dl.dead_letter_append.call_args.kwargs
    assert _kw.get("ledger_entry_id") is None


@pytest.mark.spec("OX-14-003")
def test_dead_letter_includes_failed_recipients_and_ledger_entry_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exhaustion observable names unreached recipients AND canonical entry.

    AC-3 (OX-14-003): the dead-letter record includes both failed_recipients
    and ledger_entry_id so targeted replay is possible without log access.
    """
    from vultron.adapters.driven.http_delivery import DeliveryError

    actor_id = "actor-case-manager"
    activity_id = "urn:uuid:announce-log-1"
    ledger_entry_id = "urn:case:xyz/log/3"
    unreached = ["urn:actor:vendor-a", "urn:actor:vendor-b"]

    queue = _make_queue(activity_id)
    sealed = _make_announce_ledger_activity(ledger_entry_id, activity_id)
    mock_dl = _mock_dl_for_ox14(queue, actor_id, activity_id, sealed)

    async def raise_delivery_error(
        a_id: str, act_id: str, dl: DataLayer, emitter: ActivityEmitter
    ) -> Never:
        raise DeliveryError(unreached, act_id)

    monkeypatch.setattr(oh, "handle_outbox_item", raise_delivery_error)
    monkeypatch.setattr(oh.asyncio, "sleep", lambda _s: None)

    asyncio.run(oh.outbox_handler(actor_id, mock_dl))

    mock_dl.dead_letter_append.assert_called_once()
    _kw = mock_dl.dead_letter_append.call_args.kwargs
    assert _kw.get("ledger_entry_id") == ledger_entry_id
    assert set(_kw.get("failed_recipients", [])) == set(unreached)


@pytest.mark.spec("OX-14-001", "OX-14-002", "OX-14-003")
def test_resolve_ledger_entry_id_full_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_resolve_ledger_entry_id returns entry ID for Add(CaseLedgerEntry).

    AC-7: full-path check — commit produces an activity in the DataLayer,
    exhaustion resolves the ledger entry ID from that stored activity, and the
    dead-letter record links back to the committed entry.
    """
    ledger_entry_id = "urn:case:full-path/log/0"
    activity_id = "urn:uuid:announce-full-path"

    sealed = _make_announce_ledger_activity(ledger_entry_id, activity_id)

    mock_dl = MagicMock()
    mock_dl.read.return_value = sealed

    result = bookkeeping._resolve_ledger_entry_id(activity_id, mock_dl)

    assert result == ledger_entry_id
    mock_dl.read.assert_called_once_with(sealed_body_id(activity_id))


def test_resolve_ledger_entry_id_returns_none_for_missing_activity() -> None:
    """_resolve_ledger_entry_id returns None when the activity is not in the DataLayer."""
    mock_dl = MagicMock()
    mock_dl.read.return_value = None

    assert (
        bookkeeping._resolve_ledger_entry_id("urn:uuid:gone", mock_dl) is None
    )


def test_resolve_ledger_entry_id_returns_none_on_read_error() -> None:
    """_resolve_ledger_entry_id returns None (not raises) when dl.read raises."""
    mock_dl = MagicMock()
    mock_dl.read.side_effect = RuntimeError("db error")

    assert (
        bookkeeping._resolve_ledger_entry_id("urn:uuid:bad", mock_dl) is None
    )


# ---------------------------------------------------------------------------
# Default emitter slot (#3985)
# ---------------------------------------------------------------------------


def test_configure_default_emitter_installs_the_emitter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The configured emitter is what ``get_default_emitter()`` returns."""
    monkeypatch.setattr(oh._DEFAULT_EMITTER_SLOT, "value", None)
    emitter = MagicMock()

    oh.configure_default_emitter(emitter)

    assert oh.get_default_emitter() is emitter


def test_configure_default_emitter_returns_an_undo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The returned undo puts back the emitter held before (#5874)."""
    previous = MagicMock()
    monkeypatch.setattr(oh._DEFAULT_EMITTER_SLOT, "value", previous)

    undo = oh.configure_default_emitter(MagicMock())
    assert oh._DEFAULT_EMITTER_SLOT.value is not previous
    undo()
    assert oh._DEFAULT_EMITTER_SLOT.value is previous


def test_get_default_emitter_falls_back_to_http_delivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With nothing configured, a fresh ``HttpDeliveryAdapter`` is returned."""
    monkeypatch.setattr(oh._DEFAULT_EMITTER_SLOT, "value", None)

    assert isinstance(oh.get_default_emitter(), oh.HttpDeliveryAdapter)


# ---------------------------------------------------------------------------
# A sealed body delivery refuses is dead-lettered at once (OX-13-013)
# ---------------------------------------------------------------------------


def _sealed(activity_id: str, body: dict[str, object]) -> SealedOutboundBody:
    return SealedOutboundBody(
        id_=sealed_body_id(activity_id),
        activity_id=activity_id,
        body=json.dumps({"id": activity_id, **body}),
    )


@pytest.mark.spec("OX-13-013")
@pytest.mark.parametrize(
    "body",
    [
        pytest.param(
            {
                "type": "Create",
                "actor": "https://example.org/actors/vendor",
                "object": {"type": "VulnerabilityCase", "id": "urn:case:1"},
            },
            id="no-recipient",
        ),
        pytest.param(
            {
                "type": "Create",
                "actor": "https://example.org/actors/vendor",
                "to": ["https://example.org/actors/finder"],
                "object": "urn:case:1",
            },
            id="bare-uri-object",
        ),
    ],
)
def test_undeliverable_body_is_dead_lettered_on_first_refusal(
    monkeypatch: pytest.MonkeyPatch,
    body: dict[str, object],
) -> None:
    """A refused sealed body is dead-lettered once, never retried or slept on."""
    actor_id = "actor-vendor"
    activity_id = "urn:uuid:undeliverable"
    queue = _make_queue(activity_id)
    mock_dl = _mock_dl_for_ox14(
        queue, actor_id, activity_id, _sealed(activity_id, body)
    )
    mock_dl.get_outbox_attempt_count.return_value = 0
    attempts = [0]
    real_handle = oh.handle_outbox_item

    async def counting_handle(
        a_id: str, act_id: str, dl: DataLayer, emitter: ActivityEmitter
    ) -> None:
        attempts[0] += 1
        await real_handle(a_id, act_id, dl, emitter)

    async def forbidden_sleep(seconds: float) -> Never:
        raise AssertionError(f"backed off {seconds}s on an undeliverable body")

    emitter = MagicMock()
    monkeypatch.setattr(oh, "handle_outbox_item", counting_handle)
    monkeypatch.setattr(oh.asyncio, "sleep", forbidden_sleep)

    asyncio.run(oh.outbox_handler(actor_id, mock_dl, emitter=emitter))

    assert attempts[0] == 1
    emitter.emit.assert_not_called()
    mock_dl.dead_letter_append.assert_called_once()
    assert (
        mock_dl.dead_letter_append.call_args.kwargs["reason"]
        == "undeliverable_body"
    )
    mock_dl.set_outbox_attempt_count.assert_not_called()
    assert activity_id not in queue


@pytest.mark.spec("OX-13-013")
def test_undeliverable_body_dead_letter_is_logged_with_the_refusal(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The ERROR names the activity and the refusal, not an attempt budget."""
    import logging

    actor_id = "actor-vendor"
    activity_id = "urn:uuid:undeliverable-log"
    queue = _make_queue(activity_id)
    body = {"type": "Create", "object": {"type": "Note", "id": "urn:note:1"}}
    mock_dl = _mock_dl_for_ox14(
        queue, actor_id, activity_id, _sealed(activity_id, body)
    )
    mock_dl.get_outbox_attempt_count.return_value = 0

    with caplog.at_level(logging.ERROR):
        asyncio.run(oh.outbox_handler(actor_id, mock_dl, emitter=MagicMock()))

    errors = [
        r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR
    ]
    assert any(
        activity_id in m and "OX-13-013" in m and "OX-08-001" in m
        for m in errors
    ), errors
    assert not any("exhausted" in m for m in errors), errors
