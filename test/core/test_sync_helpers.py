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
"""Unit tests for :func:`vultron.core.sync_helpers.is_ledger_fresh_for_case`
and :func:`vultron.core.sync_helpers.reconstruct_tail_hash`.

Spec: SYNC-10-003, SYNC-10-004, SYNC-10-005, CLP-08-004, CLP-08-005.
"""

import pytest

from test.support.act_clock import ACT_AT
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import (
    HashChainLedgerRecord,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.ledger_position import (
    LedgerPosition,
    accepted_entry_hash,
)
from vultron.core.sync_helpers import (
    first_case_with_ledger,
    holds_ledger_position,
    is_ledger_fresh_for_case,
    ledger_tail_position,
    reconstruct_tail_hash,
)
from vultron.core.sync_helpers.recorded_entries import (
    _find_equivalent_recorded_entry,
    _find_prev_actor_published,
)
from vultron.errors import VultronValidationError

CASE_ID = "https://example.org/cases/catchup-test"
CASE_ACTOR_ID = "https://example.org/actors/case-actor"
OTHER_CASE_ID = "https://example.org/cases/other"
_ZERO_HASH: str = "0" * 64  # arbitrary hash for non-genesis test chains


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://test.example/api/v2/actors/test-actor",
    )


def _make_case(
    case_id: str = CASE_ID, case_actor_id: str = CASE_ACTOR_ID
) -> VulnerabilityCase:
    """Create a VulnerabilityCase with computed genesis_hash."""
    return make(VulnerabilityCase, id_=case_id, attributed_to=case_actor_id)


def _entry(
    log_index: int, prev_hash: str, case_id: str = CASE_ID
) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=case_id,
            log_index=log_index,
            object_id=f"https://example.org/activities/log-{log_index}",
            semantic_type="test_event",
            payload_snapshot={"log_index": log_index},
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


def _store(dl: SqliteDataLayer, entry: CaseLedgerEntry) -> CaseLedgerEntry:
    dl.save(entry)
    return entry


@pytest.mark.spec("CLP-04-008")
class TestEmptyLedger:
    def test_empty_ledger_is_fresh(self, dl: SqliteDataLayer) -> None:
        """SYNC-10-005: empty prefix is trivially contiguous."""
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is True
        assert reason == ""


@pytest.mark.spec("CLP-04-008")
class TestReconstructTailHash:
    def test_empty_log_with_case_returns_genesis(
        self, dl: SqliteDataLayer
    ) -> None:
        """CLP-08-005: empty ledger returns per-case genesis hash."""
        case = _make_case()
        dl.save(case)
        tail_hash, tail_index = reconstruct_tail_hash(CASE_ID, dl)
        assert tail_hash == case.genesis_hash
        assert len(tail_hash) == 64
        assert tail_index == -1

    def test_empty_log_no_case_raises(self, dl: SqliteDataLayer) -> None:
        """CLP-08-005 fail-closed: no case in DataLayer raises VultronValidationError."""
        with pytest.raises(VultronValidationError, match="genesis hash"):
            reconstruct_tail_hash(CASE_ID, dl)


@pytest.mark.spec("CLP-08-005")
def test_an_empty_ledgers_stated_position_starts_from_genesis(
    dl: SqliteDataLayer,
) -> None:
    """A requester holding no entry states the genesis hash (CLP-08-005).

    The position it stamps on a request names the case-specific genesis hash
    at index -1, so the request starts from a hash the chain knows.
    """
    case = _make_case()
    dl.save(case)

    position = ledger_tail_position(CASE_ID, dl)

    assert position.log_index == -1
    assert position.entry_hash == case.genesis_hash


@pytest.mark.spec("CLP-04-008")
class TestContiguousChain:
    def test_single_genesis_entry_is_fresh(self, dl: SqliteDataLayer) -> None:
        case = _make_case()
        dl.save(case)
        _store(dl, _entry(0, case.genesis_hash))
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is True, reason

    def test_two_entry_chain_is_fresh(self, dl: SqliteDataLayer) -> None:
        case = _make_case()
        dl.save(case)
        e0 = _store(dl, _entry(0, case.genesis_hash))
        _store(dl, _entry(1, e0.entry_hash))
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is True, reason

    def test_three_entry_chain_is_fresh(self, dl: SqliteDataLayer) -> None:
        case = _make_case()
        dl.save(case)
        e0 = _store(dl, _entry(0, case.genesis_hash))
        e1 = _store(dl, _entry(1, e0.entry_hash))
        _store(dl, _entry(2, e1.entry_hash))
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is True, reason

    def test_per_case_genesis_hash_chain_is_fresh(
        self, dl: SqliteDataLayer
    ) -> None:
        """CLP-08-004: chain anchored to per-case genesis hash is accepted as fresh.

        Positive path: with a VulnerabilityCase in the DataLayer, the genesis
        hash check is active; a correctly-anchored chain must still return fresh.
        """
        case = _make_case()
        dl.save(case)
        e0 = _store(dl, _entry(0, case.genesis_hash))
        e1 = _store(dl, _entry(1, e0.entry_hash))
        _store(dl, _entry(2, e1.entry_hash))
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is True, reason

    def test_only_checks_entries_for_requested_case(
        self, dl: SqliteDataLayer
    ) -> None:
        """Other cases' entries do not affect freshness of the requested case."""
        # Store entries for another case
        other_e0 = _store(dl, _entry(0, _ZERO_HASH, case_id=OTHER_CASE_ID))
        _store(dl, _entry(1, other_e0.entry_hash, case_id=OTHER_CASE_ID))
        # Requested case is empty → fresh
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is True, reason


@pytest.mark.spec("CLP-04-008")
class TestMissingGenesisEntry:
    def test_missing_genesis_is_stale(self, dl: SqliteDataLayer) -> None:
        """SYNC-10-004: a real gap (hash mismatch) is stale.

        Stores e0 and e2 where e2's prev_log_hash points to a missing entry
        at index 1 rather than to e0.  The hash chain is broken.
        """
        case = _make_case()
        dl.save(case)
        e0 = _store(dl, _entry(0, case.genesis_hash))
        # e2 points to a hash that isn't e0.entry_hash — real missing entry
        missing_e1_hash = "f" * 64
        e2 = make(
            CaseLedgerEntry,
            context=CASE_ID,
            log_index=2,
            log_object_id="https://example.org/activities/log-2",
            semantic_type="test_event",
            payload_snapshot={"log_index": 2},
            prev_log_hash=missing_e1_hash,
            entry_hash="a" * 64,
            received_at=ACT_AT,
            published=ACT_AT,
        )
        dl.save(e2)
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is False
        assert "hash mismatch" in reason
        assert e0  # used for setup — suppress unused warning

    def test_no_case_in_dl_with_entries_is_stale(
        self, dl: SqliteDataLayer
    ) -> None:
        """Fail-closed: entries present but case not in DataLayer → stale.

        CLP-08-004: genesis hash is unavailable when the case record is
        absent, so origin binding cannot be verified.
        """
        _store(dl, _entry(0, _ZERO_HASH))
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is False
        assert "genesis hash unavailable" in reason

    def test_non_zero_first_index_is_stale(self, dl: SqliteDataLayer) -> None:
        """Actor has no genesis entry; its first stored entry has index > 0."""
        # Create a single entry at index 1 (skipping genesis)
        e = make(
            CaseLedgerEntry,
            context=CASE_ID,
            log_index=1,
            log_object_id="https://example.org/activities/orphan",
            semantic_type="test_event",
            payload_snapshot={"note": "no genesis"},
            prev_log_hash=_ZERO_HASH,
            entry_hash="0" * 64,
            received_at=ACT_AT,
            published=ACT_AT,
        )
        dl.save(e)
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is False
        assert "genesis entry missing" in reason or "log_index=1" in reason


@pytest.mark.spec("CLP-04-008")
class TestHashMismatch:
    def test_wrong_prev_log_hash_is_stale(self, dl: SqliteDataLayer) -> None:
        """SYNC-10-004: hash mismatch at any link is stale."""
        case = _make_case()
        dl.save(case)
        _store(dl, _entry(0, case.genesis_hash))
        # Build e1 with a deliberately wrong prev_log_hash
        bad_prev = "a" * 64
        bad_e1 = make(
            CaseLedgerEntry,
            context=CASE_ID,
            log_index=1,
            log_object_id="https://example.org/activities/log-1",
            semantic_type="test_event",
            payload_snapshot={"log_index": 1},
            prev_log_hash=bad_prev,
            entry_hash="b" * 64,
            received_at=ACT_AT,
            published=ACT_AT,
        )
        dl.save(bad_e1)
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is False
        assert "hash mismatch" in reason

    def test_wrong_genesis_prev_hash_is_stale(
        self, dl: SqliteDataLayer
    ) -> None:
        """Genesis entry prev_log_hash must match the per-case genesis hash."""
        case = _make_case()
        dl.save(case)
        bad_genesis = make(
            CaseLedgerEntry,
            context=CASE_ID,
            log_index=0,
            log_object_id="https://example.org/activities/log-0",
            semantic_type="test_event",
            payload_snapshot={"log_index": 0},
            prev_log_hash="c" * 64,  # not the per-case genesis hash
            entry_hash="d" * 64,
            received_at=ACT_AT,
            published=ACT_AT,
        )
        dl.save(bad_genesis)
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is False
        assert "prev_log_hash mismatch" in reason or "genesis" in reason


@pytest.mark.spec("CLP-04-008")
class TestIndexGap:
    def test_gap_in_middle_is_stale(self, dl: SqliteDataLayer) -> None:
        """A genuine missing entry (broken hash chain) is stale.

        Entries 0, 1, 3 where entry 3 points to a hash that doesn't match
        entry 1 — simulating a genuinely missing recorded entry at index 2.
        """
        case = _make_case()
        dl.save(case)
        e0 = _store(dl, _entry(0, case.genesis_hash))
        e1 = _store(dl, _entry(1, e0.entry_hash))
        # Entry 3 points to a missing entry at index 2, not to e1
        missing_e2_hash = "c" * 64
        e3 = make(
            CaseLedgerEntry,
            context=CASE_ID,
            log_index=3,
            log_object_id="https://example.org/activities/log-3",
            semantic_type="test_event",
            payload_snapshot={"log_index": 3},
            prev_log_hash=missing_e2_hash,
            entry_hash="e" * 64,
            received_at=ACT_AT,
            published=ACT_AT,
        )
        dl.save(e3)
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is False
        assert "hash mismatch" in reason
        assert e1  # used for setup — suppress unused warning

    def test_sequential_index_with_valid_chain_is_fresh(
        self, dl: SqliteDataLayer
    ) -> None:
        """Entries 0, 1, 3 where 3 chains correctly to 1 is fresh.

        This is the AC-3 regression test for issue #3053: previously, the
        log_index consecutive check (now removed) would have reported a
        false 'gap' for this scenario.  With only hash-chain verification,
        the ledger is correctly reported as fresh.
        """
        case = _make_case()
        dl.save(case)
        e0 = _store(dl, _entry(0, case.genesis_hash))
        e1 = _store(dl, _entry(1, e0.entry_hash))
        # Entry at index 3 chains correctly to e1 — no real gap
        e3 = _store(dl, _entry(3, e1.entry_hash))
        fresh, reason = is_ledger_fresh_for_case(CASE_ID, dl)
        assert fresh is True, reason
        assert e3  # used for setup — suppress unused warning


class TestEquivalentRecordedEntry:
    """``_find_equivalent_recorded_entry`` is what makes a retry idempotent.

    A miss appends a *new* ledger index for an assertion already recorded, which
    is exactly the ledger-index instability ADR-0041 forbids.  The snapshots a
    retry rebuilds are not byte-identical to the originals: the CaseActor stamps
    the snapshot's own top-level ``published`` with ``now_utc`` every time it
    builds one (CLP-14-002).  The objects embedded in it carry their own time,
    which a rebuild does not change (ISSUE-2553).  These tests fix which
    differences count.
    """

    _OBJECT_ID = "https://example.org/activities/log-0"
    _EVENT = "add_participant_status_to_participant"
    _CARRIED = "2025-05-05T05:05:05+00:00"

    def _snapshot(
        self,
        stamp: str,
        rm_state: str = "RECEIVED",
        carried: str = _CARRIED,
    ) -> dict:
        """An ``Add(ParticipantStatus)`` snapshot: the build stamp on top,
        over the status, which carries its own time, added to the
        participant's status history (ADR-0204)."""
        return {
            "type": "Add",
            "actor": CASE_ACTOR_ID,
            "context": CASE_ID,
            "published": stamp,
            "object": {
                "id": "https://example.org/statuses/ps-0",
                "type": "ParticipantStatus",
                "rmState": rm_state,
                "published": carried,
                "updated": carried,
            },
            "target": "https://example.org/participants/p-0/statuses",
        }

    def _record(self, dl: SqliteDataLayer, snapshot: dict) -> CaseLedgerEntry:
        entry = make(
            CaseLedgerEntry,
            context=CASE_ID,
            log_index=0,
            log_object_id=self._OBJECT_ID,
            semantic_type=self._EVENT,
            payload_snapshot=snapshot,
            prev_log_hash=_ZERO_HASH,
            entry_hash="a" * 64,
            received_at=ACT_AT,
            published=ACT_AT,
        )
        dl.save(entry)
        return entry

    def _find(
        self, dl: SqliteDataLayer, snapshot: dict
    ) -> CaseLedgerEntry | None:
        return _find_equivalent_recorded_entry(
            case_id=CASE_ID,
            object_id=self._OBJECT_ID,
            semantic_type=self._EVENT,
            payload_snapshot=snapshot,
            dl=dl,
        )

    def test_a_rebuilt_snapshot_still_matches(
        self, dl: SqliteDataLayer
    ) -> None:
        """The regression: a retry re-stamps only the snapshot's build time.

        Byte equality made this a coin flip on whether the retry read the
        same clock tick as the original — passing locally and failing on
        slower CI.
        """
        self._record(dl, self._snapshot("2026-01-01T00:00:00+00:00"))

        found = self._find(dl, self._snapshot("2026-01-01T00:00:07+00:00"))

        assert found is not None, (
            "a retry whose snapshot differs only in its own build stamp is the"
            " same assertion, and must not append a new index"
        )
        assert found.log_index == 0

    def test_a_different_carried_time_is_a_new_assertion(
        self, dl: SqliteDataLayer
    ) -> None:
        """An embedded object's own time is part of what the entry asserts.

        Core objects carry the time they were authored or received with, and
        re-rendering does not change it (ISSUE-2553).  So a nested
        ``published``/``updated`` that differs is a different object state, not
        render noise, and must not be folded into the recorded entry.
        """
        stamp = "2026-01-01T00:00:00+00:00"
        self._record(dl, self._snapshot(stamp))

        found = self._find(
            dl, self._snapshot(stamp, carried="2025-06-06T06:06:06+00:00")
        )

        assert found is None

    def test_a_real_difference_still_misses(self, dl: SqliteDataLayer) -> None:
        """The dedup must stay a dedup: a changed state is a new assertion.

        Timestamps are dropped from the comparison, not the whole payload — if
        they were, a genuine status change carrying the same object id would be
        swallowed and never recorded.
        """
        self._record(dl, self._snapshot("2026-01-01T00:00:00+00:00"))

        found = self._find(
            dl, self._snapshot("2026-01-01T00:00:00+00:00", rm_state="VALID")
        )

        assert found is None


_SENDER = "https://example.org/actors/vendor"


def _asserted(
    log_index: int, actor: object, published: str, note: str
) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/{note}",
            semantic_type="add_note_to_case",
            payload_snapshot={
                "type": "Add",
                "actor": actor,
                "object": f"https://example.org/notes/{note}",
                "published": published,
            },
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
    )


@pytest.mark.spec("OID-01-006")
@pytest.mark.spec("CLP-15-003")
@pytest.mark.parametrize(
    ("recorded_actor", "candidate_actor"),
    [
        pytest.param(_SENDER + "/", _SENDER, id="recorded-slash"),
        pytest.param(_SENDER, _SENDER + "/", id="candidate-slash"),
        pytest.param(
            {"id": _SENDER + "/", "type": "Organization"},
            _SENDER,
            id="inline-recorded",
        ),
    ],
)
def test_prev_actor_published_is_one_stream_whatever_the_spelling(
    dl: SqliteDataLayer, recorded_actor: object, candidate_actor: str
) -> None:
    """The snapshots keep each sender's spelling; one actor's assertions are
    one stream however each spelled its id (CLP-15-003)."""
    earlier = _asserted(0, recorded_actor, "2026-10-01T12:00:00+00:00", "n1")
    candidate = {
        "type": "Add",
        "actor": candidate_actor,
        "object": "https://example.org/notes/n2",
        "published": "2026-10-02T12:00:00+00:00",
    }

    prev = _find_prev_actor_published(
        case_id=CASE_ID, payload_snapshot=candidate, dl=dl, entries=[earlier]
    )

    assert prev is not None
    assert prev.isoformat() == "2026-10-01T12:00:00+00:00"


@pytest.mark.spec("CLP-15-003")
def test_prev_actor_published_ignores_another_actor(
    dl: SqliteDataLayer,
) -> None:
    earlier = _asserted(
        0,
        "https://example.org/actors/finder/",
        "2026-10-01T12:00:00+00:00",
        "n1",
    )
    candidate = {
        "type": "Add",
        "actor": _SENDER,
        "object": "https://example.org/notes/n2",
        "published": "2026-10-02T12:00:00+00:00",
    }

    assert (
        _find_prev_actor_published(
            case_id=CASE_ID,
            payload_snapshot=candidate,
            dl=dl,
            entries=[earlier],
        )
        is None
    )


@pytest.mark.spec("SYNC-18-001")
class TestFirstCaseWithLedger:
    """Which named case's ledger a sender holds, to state its tail."""

    def test_a_held_case_is_found_past_ids_that_name_no_case(
        self, dl: SqliteDataLayer
    ) -> None:
        dl.create(_make_case())
        note_id = "https://example.org/notes/1"

        assert first_case_with_ledger([note_id, CASE_ID], dl) == CASE_ID

    def test_a_chain_without_its_case_is_held(
        self, dl: SqliteDataLayer
    ) -> None:
        _store(dl, _entry(0, _ZERO_HASH))

        assert first_case_with_ledger([OTHER_CASE_ID, CASE_ID], dl) == CASE_ID

    def test_a_stored_case_wins_over_an_earlier_chain_only_id(
        self, dl: SqliteDataLayer
    ) -> None:
        dl.create(_make_case())
        _store(dl, _entry(0, _ZERO_HASH, case_id=OTHER_CASE_ID))

        assert first_case_with_ledger([OTHER_CASE_ID, CASE_ID], dl) == CASE_ID

    def test_the_first_chain_only_id_wins_when_no_case_is_stored(
        self, dl: SqliteDataLayer
    ) -> None:
        _store(dl, _entry(0, _ZERO_HASH))
        _store(dl, _entry(0, _ZERO_HASH, case_id=OTHER_CASE_ID))

        assert first_case_with_ledger([OTHER_CASE_ID, CASE_ID], dl) == (
            OTHER_CASE_ID
        )

    def test_no_case_and_no_chain_is_none(self, dl: SqliteDataLayer) -> None:
        _store(dl, _entry(0, _ZERO_HASH, case_id=OTHER_CASE_ID))

        assert first_case_with_ledger([CASE_ID], dl) is None

    def test_no_candidates_is_none(self, dl: SqliteDataLayer) -> None:
        assert first_case_with_ledger([], dl) is None


@pytest.mark.spec("SYNC-18-005")
@pytest.mark.spec("CM-11-012")
class TestHoldsLedgerPosition:
    """Whether a ledger holds a stated position (SYNC-18-005, CM-11-012)."""

    @pytest.fixture
    def chain(
        self, dl: SqliteDataLayer
    ) -> tuple[VulnerabilityCase, CaseLedgerEntry, CaseLedgerEntry]:
        case = _make_case()
        dl.create(case)
        first = _store(dl, _entry(0, case.genesis_hash))
        second = _store(dl, _entry(1, first.entry_hash))
        return case, first, second

    def test_an_entry_it_holds_is_held(
        self,
        dl: SqliteDataLayer,
        chain: tuple[VulnerabilityCase, CaseLedgerEntry, CaseLedgerEntry],
    ) -> None:
        _case, first, _second = chain
        position = LedgerPosition(log_index=0, entry_hash=first.entry_hash)
        assert holds_ledger_position(CASE_ID, dl, position)

    def test_the_genesis_position_is_held(
        self,
        dl: SqliteDataLayer,
        chain: tuple[VulnerabilityCase, CaseLedgerEntry, CaseLedgerEntry],
    ) -> None:
        case, _first, _second = chain
        position = LedgerPosition(log_index=-1, entry_hash=case.genesis_hash)
        assert holds_ledger_position(CASE_ID, dl, position)

    @pytest.mark.parametrize(
        "position",
        [
            LedgerPosition(log_index=0, entry_hash=_ZERO_HASH),
            LedgerPosition(log_index=-1, entry_hash=_ZERO_HASH),
            LedgerPosition(log_index=5, entry_hash=_ZERO_HASH),
        ],
        ids=["another-hash", "another-genesis", "past-the-tail"],
    )
    def test_a_position_it_never_had_is_not_held(
        self,
        dl: SqliteDataLayer,
        chain: tuple[VulnerabilityCase, CaseLedgerEntry, CaseLedgerEntry],
        position: LedgerPosition,
    ) -> None:
        assert not holds_ledger_position(CASE_ID, dl, position)

    def test_another_cases_entry_is_not_held(
        self,
        dl: SqliteDataLayer,
        chain: tuple[VulnerabilityCase, CaseLedgerEntry, CaseLedgerEntry],
    ) -> None:
        _case, first, _second = chain
        position = LedgerPosition(log_index=0, entry_hash=first.entry_hash)
        assert not holds_ledger_position(OTHER_CASE_ID, dl, position)


@pytest.mark.spec("SYNC-18-007")
@pytest.mark.spec("SYNC-16-029")
@pytest.mark.parametrize(
    ("position", "expected"),
    [
        (None, ""),
        (LedgerPosition(log_index=-1, entry_hash=_ZERO_HASH), ""),
        (LedgerPosition(log_index=2, entry_hash="a" * 64), "a" * 64),
    ],
    ids=["none", "empty-ledger", "an-entry"],
)
def test_the_accepted_hash_of_a_position(
    position: LedgerPosition | None, expected: str
) -> None:
    """An empty ledger accepted no entry, so a replay starts at the first."""
    assert accepted_entry_hash(position) == expected
