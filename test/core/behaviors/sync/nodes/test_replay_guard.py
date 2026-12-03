#!/usr/bin/env python
"""Unit tests for the Reject-replay convergence guard (SYNC-15-003)."""

from datetime import UTC, datetime, timedelta

import pytest

from test.core.behaviors.sync.nodes.conftest import (
    CASE_ID,
    PARTICIPANT_ACTOR_ID,
    _make_entry,
)
from test.support.act_clock import ACT_AT
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.sync.nodes.replay_guard import (
    GENESIS_REPLAY_COOLDOWN_SECONDS,
    MAX_REPLAY_COOLDOWN_SECONDS,
    REPLAY_COOLDOWN_SECONDS,
    genesis_reject_answered,
    record_replay,
    replay_from_hash,
    should_replay,
)
from vultron.core.models.replication_state import VultronReplicationState

#: The act's instant every check and record here is judged at (ADR-0176).
_AT = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)


class TestReplayFromHash:
    """``replay_from_hash`` maps a divergence index to a position hash."""

    @pytest.mark.spec("SYNC-15-008")
    def test_negative_index_is_genesis(self) -> None:
        assert replay_from_hash([_make_entry(0)], -1) == ""

    @pytest.mark.spec("SYNC-15-008")
    def test_returns_hash_at_matching_index(self) -> None:
        first = _make_entry(0)
        second = _make_entry(1, first.entry_hash)
        assert replay_from_hash([first, second], 1) == second.entry_hash

    @pytest.mark.spec("SYNC-15-008")
    def test_missing_index_falls_back_to_genesis(self) -> None:
        assert replay_from_hash([_make_entry(0)], 7) == ""

    @pytest.mark.spec("SYNC-15-008")
    def test_empty_entries_is_genesis(self) -> None:
        assert replay_from_hash([], 3) == ""


def claim_replay_position(
    datalayer: SqliteDataLayer, *, case_id: str, peer_id: str, from_hash: str
) -> bool:
    """Ask-then-record, as ``SendMissingEntriesNode`` does for a non-empty replay.

    The two steps are separate in production so a replay that sends nothing
    never records a position (see ``record_replay``); these tests exercise the
    common path where entries do go out.
    """
    if not should_replay(
        datalayer,
        case_id=case_id,
        peer_id=peer_id,
        from_hash=from_hash,
        at=_AT,
    ):
        return False
    record_replay(
        datalayer,
        case_id=case_id,
        peer_id=peer_id,
        from_hash=from_hash,
        through_index=0,
        at=_AT,
    )
    return True


class TestClaimReplayPosition:
    """The ask-then-record pair admits progress and suppresses stalls."""

    @pytest.mark.spec("SYNC-15-003")
    @pytest.mark.spec("SYNC-15-008")
    def test_first_claim_is_admitted_and_persists_state(
        self, datalayer: SqliteDataLayer
    ) -> None:
        admitted = claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="abc",
        )

        assert admitted is True
        state_id = VultronReplicationState(
            case_id=CASE_ID, peer_id=PARTICIPANT_ACTOR_ID, updated_at=ACT_AT
        ).id_
        stored = datalayer.read(state_id)
        assert isinstance(stored, VultronReplicationState)
        assert stored.last_replayed_from_hash == "abc"

    @pytest.mark.spec("SYNC-15-003")
    @pytest.mark.spec("SYNC-15-009")
    def test_repeat_claim_at_same_hash_is_suppressed(
        self, datalayer: SqliteDataLayer
    ) -> None:
        for _ in range(2):
            admitted = claim_replay_position(
                datalayer,
                case_id=CASE_ID,
                peer_id=PARTICIPANT_ACTOR_ID,
                from_hash="abc",
            )
        assert admitted is False

    @pytest.mark.spec("SYNC-15-003")
    def test_suppression_lapses_after_cooldown(
        self, datalayer: SqliteDataLayer
    ) -> None:
        """The guard is a rate limit, not permanent suppression — otherwise a
        dropped replay would leave the peer un-synced forever.
        """
        claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="abc",
        )
        state_id = VultronReplicationState(
            case_id=CASE_ID, peer_id=PARTICIPANT_ACTOR_ID, updated_at=ACT_AT
        ).id_
        state = datalayer.read(state_id)
        assert isinstance(state, VultronReplicationState)
        assert state.last_replayed_at is not None
        state.last_replayed_at = state.last_replayed_at - timedelta(
            seconds=REPLAY_COOLDOWN_SECONDS + 1
        )
        datalayer.save(state)

        admitted = claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="abc",
        )

        assert admitted is True

    @pytest.mark.spec("SYNC-15-010")
    def test_claim_at_advanced_hash_is_admitted(
        self, datalayer: SqliteDataLayer
    ) -> None:
        claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="abc",
        )
        admitted = claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="def",
        )

        assert admitted is True

    @pytest.mark.spec("SYNC-15-003")
    def test_genesis_claim_is_admitted_once_then_rate_limited(
        self, datalayer: SqliteDataLayer
    ) -> None:
        """``""`` is a real position, not "unset" — it must still converge."""
        first = claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="",
        )
        second = claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="",
        )

        assert first is True
        assert second is False

    @pytest.mark.spec("SYNC-15-003")
    def test_genesis_uses_a_shorter_cooldown_than_mid_chain(
        self, datalayer: SqliteDataLayer
    ) -> None:
        """A genesis peer is mid-bootstrap (SYNC-15-015) and must not be starved.

        Regression guard: a full-length cooldown at genesis suppressed the
        replay that ``AnnounceCaseOnGenesisRejectNode`` depends on, leaving the
        peer with an empty replica ("LedgerFanout replication did not complete").
        Genesis still gets *a* cooldown, so the storm stays bounded.
        """
        assert GENESIS_REPLAY_COOLDOWN_SECONDS < REPLAY_COOLDOWN_SECONDS

        claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="",
        )
        state_id = VultronReplicationState(
            case_id=CASE_ID, peer_id=PARTICIPANT_ACTOR_ID, updated_at=ACT_AT
        ).id_
        state = datalayer.read(state_id)
        assert isinstance(state, VultronReplicationState)
        # Older than the genesis cooldown, but well inside the mid-chain one.
        assert state.last_replayed_at is not None
        state.last_replayed_at = state.last_replayed_at - timedelta(
            seconds=GENESIS_REPLAY_COOLDOWN_SECONDS + 1
        )
        datalayer.save(state)

        admitted = claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="",
        )

        assert admitted is True

    @pytest.mark.spec("SYNC-04-001")
    def test_peers_are_tracked_independently(
        self, datalayer: SqliteDataLayer
    ) -> None:
        other_peer = "https://example.org/actors/late-joiner"
        claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="abc",
        )
        admitted = claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=other_peer,
            from_hash="abc",
        )

        assert admitted is True


def _age_last_replay(
    datalayer: SqliteDataLayer, *, peer_id: str, seconds: float
) -> None:
    """Move *peer_id*'s recorded replay *seconds* into the past."""
    state_id = VultronReplicationState(
        case_id=CASE_ID, peer_id=peer_id, updated_at=ACT_AT
    ).id_
    state = datalayer.read(state_id)
    assert isinstance(state, VultronReplicationState)
    assert state.last_replayed_at is not None
    state.last_replayed_at = state.last_replayed_at - timedelta(
        seconds=seconds
    )
    datalayer.save(state)


class TestNoProgressBackoff:
    """Each no-progress replay doubles the next cooldown (SYNC-15-013).

    A fixed cooldown ends the Reject/replay loop only when one round trip is
    faster than the cooldown, so a slow host — or a peer that can never anchor
    its chain — kept it running forever (#4882).  Doubling the wait bounds a
    stuck peer to a logarithmic number of replays over any period.
    """

    def _claim(self, datalayer: SqliteDataLayer, from_hash: str = "") -> bool:
        return claim_replay_position(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash=from_hash,
        )

    @pytest.mark.spec("SYNC-15-003")
    @pytest.mark.spec("SYNC-15-009")
    @pytest.mark.spec("SYNC-15-013")
    def test_unchanged_position_cooldown_doubles_per_replay(
        self, datalayer: SqliteDataLayer
    ) -> None:
        assert self._claim(datalayer)
        _age_last_replay(
            datalayer,
            peer_id=PARTICIPANT_ACTOR_ID,
            seconds=GENESIS_REPLAY_COOLDOWN_SECONDS + 0.5,
        )
        assert self._claim(datalayer), "first cooldown is the base value"

        # Second replay at the same position: the base cooldown no longer
        # suffices, twice the base does.
        _age_last_replay(
            datalayer,
            peer_id=PARTICIPANT_ACTOR_ID,
            seconds=GENESIS_REPLAY_COOLDOWN_SECONDS + 0.5,
        )
        assert not self._claim(datalayer)
        _age_last_replay(
            datalayer,
            peer_id=PARTICIPANT_ACTOR_ID,
            seconds=GENESIS_REPLAY_COOLDOWN_SECONDS,
        )
        assert self._claim(datalayer)

    @pytest.mark.spec("SYNC-15-003")
    @pytest.mark.spec("SYNC-15-008")
    @pytest.mark.spec("SYNC-15-013")
    def test_replay_count_is_recorded_per_position(
        self, datalayer: SqliteDataLayer
    ) -> None:
        self._claim(datalayer, "abc")
        _age_last_replay(datalayer, peer_id=PARTICIPANT_ACTOR_ID, seconds=3600)
        self._claim(datalayer, "abc")

        state_id = VultronReplicationState(
            case_id=CASE_ID, peer_id=PARTICIPANT_ACTOR_ID, updated_at=ACT_AT
        ).id_
        state = datalayer.read(state_id)
        assert isinstance(state, VultronReplicationState)
        assert state.replays_at_position == 2

    @pytest.mark.spec("SYNC-15-010")
    @pytest.mark.spec("SYNC-15-013")
    def test_cooldown_resets_when_position_advances(
        self, datalayer: SqliteDataLayer
    ) -> None:
        for _ in range(3):
            self._claim(datalayer, "abc")
            _age_last_replay(
                datalayer, peer_id=PARTICIPANT_ACTOR_ID, seconds=3600
            )
        assert self._claim(datalayer, "def"), "progress always replays"

        # Back to the base cooldown at the new position.
        _age_last_replay(
            datalayer,
            peer_id=PARTICIPANT_ACTOR_ID,
            seconds=REPLAY_COOLDOWN_SECONDS + 1,
        )
        assert self._claim(datalayer, "def")

    @pytest.mark.spec("SYNC-15-011")
    @pytest.mark.spec("SYNC-15-013")
    def test_backoff_is_capped_so_a_stuck_peer_is_still_retried(
        self, datalayer: SqliteDataLayer
    ) -> None:
        """A rate limit, never permanent suppression (SYNC-15-011 note)."""
        for _ in range(30):
            self._claim(datalayer, "abc")
            _age_last_replay(
                datalayer,
                peer_id=PARTICIPANT_ACTOR_ID,
                seconds=MAX_REPLAY_COOLDOWN_SECONDS + 1,
            )
        assert self._claim(datalayer, "abc")


class TestZeroEntryReplayDoesNotRecordPosition:
    """A replay that sends nothing must not start a cooldown.

    Regression guard: recording the position before knowing whether any entry
    would be sent meant a peer already at the ledger tail (0 entries replayed)
    started a cooldown anyway.  Once the ledger grew, that peer's next Reject —
    now naming a genuinely stale position — was suppressed, so it waited out the
    full cooldown having received nothing.  That is the stall the guard exists
    to prevent, reintroduced by the guard itself.
    """

    @pytest.mark.spec("SYNC-15-011")
    def test_position_is_unrecorded_when_nothing_was_replayed(
        self, datalayer: SqliteDataLayer
    ) -> None:
        assert should_replay(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="tail",
            at=_AT,
        )
        # No record_replay() — the caller sent zero entries.
        state_id = VultronReplicationState(
            case_id=CASE_ID, peer_id=PARTICIPANT_ACTOR_ID, updated_at=ACT_AT
        ).id_
        assert datalayer.read(state_id) is None

    @pytest.mark.spec("SYNC-15-011")
    def test_later_reject_at_same_position_still_replays(
        self, datalayer: SqliteDataLayer
    ) -> None:
        should_replay(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="tail",
            at=_AT,
        )
        # Ledger has since grown; the peer Rejects at the same position, and a
        # real suffix is now missing.  It must not be suppressed.
        assert should_replay(
            datalayer,
            case_id=CASE_ID,
            peer_id=PARTICIPANT_ACTOR_ID,
            from_hash="tail",
            at=_AT,
        )


def _record(
    datalayer: SqliteDataLayer, *, from_hash: str, through_index: int | None
) -> None:
    record_replay(
        datalayer,
        case_id=CASE_ID,
        peer_id=PARTICIPANT_ACTOR_ID,
        from_hash=from_hash,
        through_index=through_index,
        at=_AT,
    )


def _answered(datalayer: SqliteDataLayer, rejected_index: int) -> bool:
    return genesis_reject_answered(
        datalayer,
        case_id=CASE_ID,
        peer_id=PARTICIPANT_ACTOR_ID,
        rejected_index=rejected_index,
        at=_AT,
    )


def _stored_state(datalayer: SqliteDataLayer) -> VultronReplicationState:
    state = datalayer.read(
        VultronReplicationState(
            case_id=CASE_ID, peer_id=PARTICIPANT_ACTOR_ID, updated_at=ACT_AT
        ).id_
    )
    assert isinstance(state, VultronReplicationState)
    return state


class TestGenesisReplayCoverage:
    """The last replay from genesis records, and declines, what it sent.

    Spec: SYNC-15-022, SYNC-15-024.
    """

    @pytest.mark.spec("SYNC-15-022")
    def test_a_genesis_replay_records_the_highest_index_it_sent(
        self, datalayer: SqliteDataLayer
    ) -> None:
        _record(datalayer, from_hash="", through_index=4)
        assert _stored_state(datalayer).last_genesis_replay_through_index == 4

    @pytest.mark.spec("SYNC-15-022")
    def test_a_replay_from_another_position_keeps_the_genesis_index(
        self, datalayer: SqliteDataLayer
    ) -> None:
        _record(datalayer, from_hash="", through_index=4)
        _record(datalayer, from_hash="abc", through_index=6)
        state = _stored_state(datalayer)
        assert state.last_genesis_replay_through_index == 4
        assert state.last_replayed_from_hash == "abc"

    @pytest.mark.spec("SYNC-15-024")
    @pytest.mark.parametrize("rejected_index", [0, 3, 4])
    def test_a_reject_at_or_below_the_index_is_answered(
        self, datalayer: SqliteDataLayer, rejected_index: int
    ) -> None:
        _record(datalayer, from_hash="", through_index=4)
        assert _answered(datalayer, rejected_index) is True

    @pytest.mark.spec("SYNC-15-024")
    def test_a_reject_above_the_index_is_not_answered(
        self, datalayer: SqliteDataLayer
    ) -> None:
        _record(datalayer, from_hash="", through_index=4)
        assert _answered(datalayer, 5) is False

    @pytest.mark.spec("SYNC-15-024")
    def test_no_record_answers_nothing(
        self, datalayer: SqliteDataLayer
    ) -> None:
        assert _answered(datalayer, 0) is False

    @pytest.mark.spec("SYNC-15-024")
    def test_a_record_with_no_replay_answers_nothing(
        self, datalayer: SqliteDataLayer
    ) -> None:
        """A peer whose record holds only its acknowledged position."""
        datalayer.save(
            VultronReplicationState(
                case_id=CASE_ID,
                peer_id=PARTICIPANT_ACTOR_ID,
                updated_at=ACT_AT,
            )
        )
        assert _answered(datalayer, 0) is False

    @pytest.mark.spec("SYNC-15-024")
    def test_a_recorded_position_past_genesis_answers_nothing(
        self, datalayer: SqliteDataLayer
    ) -> None:
        _record(datalayer, from_hash="", through_index=4)
        _record(datalayer, from_hash="abc", through_index=6)
        assert _answered(datalayer, 2) is False

    @pytest.mark.spec("SYNC-15-024")
    def test_a_genesis_replay_with_no_index_answers_nothing(
        self, datalayer: SqliteDataLayer
    ) -> None:
        """A record stored before the index existed reads as nothing covered."""
        _record(datalayer, from_hash="", through_index=None)
        assert _answered(datalayer, 0) is False

    @pytest.mark.spec("SYNC-15-018")
    @pytest.mark.spec("SYNC-15-024")
    def test_the_ceiling_ends_the_decline(
        self, datalayer: SqliteDataLayer
    ) -> None:
        _record(datalayer, from_hash="", through_index=4)
        _age_last_replay(
            datalayer,
            peer_id=PARTICIPANT_ACTOR_ID,
            seconds=MAX_REPLAY_COOLDOWN_SECONDS - 1,
        )
        assert _answered(datalayer, 2) is True
        _age_last_replay(datalayer, peer_id=PARTICIPANT_ACTOR_ID, seconds=1)
        assert _answered(datalayer, 2) is False

    @pytest.mark.spec("SYNC-15-025")
    def test_the_check_writes_nothing(
        self, datalayer: SqliteDataLayer
    ) -> None:
        _record(datalayer, from_hash="", through_index=4)
        before = _stored_state(datalayer).model_dump()
        _answered(datalayer, 2)
        assert _stored_state(datalayer).model_dump() == before
