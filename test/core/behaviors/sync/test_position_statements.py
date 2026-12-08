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

"""Participant position statements: a participant's ``Read(<case>/ledger)``.

The CASE_MANAGER answers an active participant's stated ledger position the
way it answers a ``Reject``: it records the position and replays the entries
after it, under the same rate bound and de-duplication (ADR-0155).
"""

import logging
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from test.core.behaviors.sync.nodes._embargo_gate_support import (
    MANAGER_ID,
    NON_SIGNATORY_ID,
    SIGNATORY_ID,
    close,
    manager_datalayer,
    seed_case,
    seed_ledger,
)
from test.core.behaviors.sync.nodes.conftest import CASE_ID, _make_entry
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import (
    CaseLedgerEntry,
    case_ledger_id,
)
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.sync import ReadLedgerReceivedEvent
from vultron.core.models.ledger_position import (
    EMPTY_LEDGER_LOG_INDEX,
    LedgerPosition,
)
from vultron.core.models.replication_state import VultronReplicationState
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.sync_helpers import store_ledger_entry
from vultron.core.use_cases.received.sync import (
    ReadLedgerReceivedUseCase,
)
from vultron.core.use_cases.triggers.sync import (
    state_ledger_positions_trigger,
)
from vultron.errors import (
    VultronActivityConstructionError,
    VultronBTInternalError,
)
from vultron.semantic_registry import find_matching_semantics
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.extractor import extract_intent
from vultron.wire.as2.factories import (
    read_ledger_at_entry_activity,
    read_ledger_position_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Read,
)
from vultron.wire.as2.vocab.base.objects.collections import (
    as_OrderedCollection,
)

#: A third participant, removed from the case (CM-31-001).
REMOVED_ID = "https://example.org/actors/removed"

#: An actor the case roster does not list at all.
UNLISTED_ID = "https://example.org/actors/unlisted"


@pytest.fixture
def dl() -> SqliteDataLayer:
    """The CASE_MANAGER's store, with no active embargo."""
    store = manager_datalayer()
    seed_case(store, embargo_active=False)
    return store


def _read(entry: CaseLedgerEntry, sender: str) -> ReadLedgerReceivedEvent:
    """*sender*'s ``Read(<case>/ledger)`` at *entry*, as delivered."""
    return cast(
        ReadLedgerReceivedEvent,
        received_event(
            read_ledger_at_entry_activity(
                entry, actor=sender, to=[MANAGER_ID], at=authored_at()
            )
        ),
    )


def _read_at(position: LedgerPosition, sender: str) -> ReadLedgerReceivedEvent:
    """*sender*'s ``Read(<case>/ledger)`` stating *position*, as delivered."""
    return cast(
        ReadLedgerReceivedEvent,
        received_event(
            read_ledger_position_activity(
                CASE_ID,
                position,
                actor=sender,
                to=[MANAGER_ID],
                at=authored_at(),
            )
        ),
    )


def _empty_ledger_position(dl: SqliteDataLayer) -> LedgerPosition:
    """The empty ledger's position in *dl*'s case: -1 and its genesis hash."""
    case = cast(VulnerabilityCase, dl.read(CASE_ID))
    return LedgerPosition(
        log_index=EMPTY_LEDGER_LOG_INDEX, entry_hash=case.genesis_hash
    )


def _answer(
    dl: SqliteDataLayer,
    event: ReadLedgerReceivedEvent,
    sync_port: SyncActivityPort,
) -> HandlerResult:
    return run_in_act(
        ReadLedgerReceivedUseCase(
            dl,
            event,
            sync_port=sync_port,
            wire_render_port=As2WireRenderAdapter(),
        )
    )


def _sync_port() -> MagicMock:
    port = MagicMock(spec=SyncActivityPort)
    port.send_add_log_entry.return_value = True
    return port


def _sent_indices(port: MagicMock) -> list[int]:
    return [
        call.kwargs["entry"].log_index
        for call in port.send_add_log_entry.call_args_list
    ]


def _state(dl: SqliteDataLayer, peer_id: str) -> object | None:
    return dl.read(
        VultronReplicationState(
            case_id=CASE_ID, peer_id=peer_id, updated_at=ACT_AT
        ).id_
    )


def _ledger_ids(dl: SqliteDataLayer) -> list[str]:
    return sorted(e.id_ for e in dl.list_objects("CaseLedgerEntry"))


# ---------------------------------------------------------------------------
# SYNC-17-001: the message
# ---------------------------------------------------------------------------


@pytest.mark.spec("SYNC-17-001")
def test_factory_reads_the_cases_ledger() -> None:
    """The ``Read``'s object is the case's ledger, its context the case."""
    entry = _make_entry(0)

    activity = read_ledger_at_entry_activity(
        entry, actor=SIGNATORY_ID, to=[MANAGER_ID], at=authored_at()
    )

    assert isinstance(activity, as_Read)
    assert activity.type_ == "Read"
    assert _as_id(activity.object_) == case_ledger_id(entry.context)
    assert activity.context == entry.context
    assert activity.ledger_position is not None
    assert activity.ledger_position.log_index == entry.log_index
    assert activity.ledger_position.entry_hash == entry.entry_hash
    body = activity.model_dump(by_alias=True, mode="json", exclude_none=True)
    # Identity only: the ledger carries no items (ADR-0204).
    assert body["object"] == {
        "id": case_ledger_id(entry.context),
        "type": "OrderedCollection",
    }
    assert body["ledgerPosition"] == {
        "logIndex": entry.log_index,
        "entryHash": entry.entry_hash,
    }


@pytest.mark.spec("SYNC-17-001")
def test_a_read_of_another_cases_ledger_is_refused() -> None:
    """The ``Read``'s object must be the ledger of the case in its context."""
    with pytest.raises(VultronActivityConstructionError, match="ledger"):
        read_ledger_position_activity(
            CASE_ID,
            LedgerPosition(log_index=0, entry_hash="ab" * 32),
            object_=make(
                as_OrderedCollection,
                id_="https://example.org/cases/other/ledger",
            ),
            actor=SIGNATORY_ID,
            at=authored_at(),
        )


@pytest.mark.spec("SYNC-17-001")
def test_read_case_ledger_is_a_message_semantic() -> None:
    """A delivered ``Read(<case>/ledger)`` has its own semantic type."""
    # One entry: its hash covers a commit stamp, so a second build in a later
    # second would not match.
    entry = _make_entry(0)
    event = _read(entry, SIGNATORY_ID)

    assert event.semantic_type is MessageSemantics.READ_CASE_LEDGER
    assert event.ledger_id == case_ledger_id(CASE_ID)
    assert event.replay_case_id == CASE_ID
    assert event.last_accepted_hash == entry.entry_hash


@pytest.mark.spec("SYNC-17-001")
def test_read_without_a_ledger_position_is_not_a_position_statement() -> None:
    """A ``Read`` of the ledger with no position is not matched."""
    activity = make(
        as_Read,
        actor=SIGNATORY_ID,
        object_=make(as_OrderedCollection, id_=case_ledger_id(CASE_ID)),
        context=CASE_ID,
    )

    assert find_matching_semantics(activity) is not (
        MessageSemantics.READ_CASE_LEDGER
    )


# ---------------------------------------------------------------------------
# SYNC-17-002: active senders only
# ---------------------------------------------------------------------------


def _assert_refused_with_nothing(
    dl: SqliteDataLayer,
    sender: str,
    result: HandlerResult,
    port: MagicMock,
    *,
    reason: str = "not an active participant",
) -> None:
    assert result.disposition is HandlerDisposition.REFUSED
    assert reason in (result.reason or "")
    assert _state(dl, sender) is None
    port.send_add_log_entry.assert_not_called()
    # It holds no Invite it owes an answer to, so none is resent either
    # (SYNC-20-001).
    port.resend_sealed_activity.assert_not_called()


def _add_removed_participant(dl: SqliteDataLayer) -> None:
    """Put REMOVED_ID on the case's roster, its removal recorded."""
    removed = make(
        CaseParticipant,
        id_=f"{REMOVED_ID}/participant",
        attributed_to=REMOVED_ID,
        context=CASE_ID,
    )
    removed.record_removal("https://example.org/activities/remove-1")
    dl.create(removed)
    case = cast(VulnerabilityCase, dl.read(CASE_ID))
    case.add_participant(removed)
    dl.save(case)


@pytest.mark.spec("SYNC-17-009")
@pytest.mark.spec("SYNC-17-002")
@pytest.mark.spec("CM-10-004")
@pytest.mark.spec("CM-31-017")
def test_removed_participant_with_lagging_position_is_refused(
    dl: SqliteDataLayer,
) -> None:
    """A removed participant's lagging statement gets nothing (CM-31-001)."""
    entries = seed_ledger(dl, 3)
    _add_removed_participant(dl)
    port = _sync_port()

    result = _answer(dl, _read(entries[0], REMOVED_ID), port)

    _assert_refused_with_nothing(dl, REMOVED_ID, result, port)


@pytest.mark.spec("SYNC-17-009")
@pytest.mark.spec("SYNC-17-002")
@pytest.mark.spec("CM-10-005")
def test_unconsented_participant_with_lagging_position_is_refused() -> None:
    """With an embargo active, a participant that has not agreed gets nothing."""
    dl = manager_datalayer()
    seed_case(dl, embargo_active=True)
    entries = seed_ledger(dl, 3)
    port = _sync_port()

    result = _answer(dl, _read(entries[0], NON_SIGNATORY_ID), port)

    _assert_refused_with_nothing(dl, NON_SIGNATORY_ID, result, port)


@pytest.mark.spec("SYNC-17-009")
@pytest.mark.spec("SYNC-17-002")
@pytest.mark.spec("CM-23-018")
@pytest.mark.spec("SYNC-20-008")
def test_closed_participant_with_lagging_position_is_refused(
    dl: SqliteDataLayer,
) -> None:
    """A participant that has left the case may act on nothing further."""
    entries = seed_ledger(dl, 3)
    close(dl, SIGNATORY_ID)
    port = _sync_port()

    result = _answer(dl, _read(entries[0], SIGNATORY_ID), port)

    # Refused at the door: its closure is recorded (CM-23-018).
    _assert_refused_with_nothing(
        dl, SIGNATORY_ID, result, port, reason="has left case"
    )


@pytest.mark.spec("SYNC-17-002")
@pytest.mark.spec("HP-01-005")
def test_replica_that_is_not_the_case_manager_refuses_a_read() -> None:
    """Only the CASE_MANAGER answers a ``Read``; a replica records nothing."""
    replica = SqliteDataLayer("sqlite:///:memory:", actor_id=SIGNATORY_ID)
    seed_case(replica, embargo_active=False)
    entries = seed_ledger(replica, 2)
    port = _sync_port()
    event = cast(
        ReadLedgerReceivedEvent,
        received_event(
            read_ledger_at_entry_activity(
                entries[0],
                actor=NON_SIGNATORY_ID,
                to=[MANAGER_ID, SIGNATORY_ID],
                at=authored_at(),
            )
        ),
    )

    result = _answer(replica, event, port)

    assert result.disposition is HandlerDisposition.REFUSED
    assert "not the CASE_MANAGER" in (result.reason or "")
    assert _state(replica, NON_SIGNATORY_ID) is None
    port.send_add_log_entry.assert_not_called()


# ---------------------------------------------------------------------------
# SYNC-17-003, SYNC-17-004, SYNC-17-006: the answer
# ---------------------------------------------------------------------------


@pytest.mark.spec("SYNC-17-003")
@pytest.mark.spec("SYNC-17-004")
@pytest.mark.spec("SYNC-17-006")
def test_lagging_position_is_recorded_and_the_suffix_replayed(
    dl: SqliteDataLayer,
) -> None:
    """A position behind the tail: the hash is recorded, the rest is sent."""
    entries = seed_ledger(dl, 3)
    before = _ledger_ids(dl)
    port = _sync_port()

    result = _answer(dl, _read(entries[0], SIGNATORY_ID), port)

    assert result.disposition is HandlerDisposition.APPLIED
    state = _state(dl, SIGNATORY_ID)
    assert isinstance(state, VultronReplicationState)
    assert state.last_acknowledged_hash == entries[0].entry_hash
    assert _sent_indices(port) == [1, 2]
    assert all(
        call.kwargs["to"] == [SIGNATORY_ID]
        and call.kwargs["actor_id"] == MANAGER_ID
        for call in port.send_add_log_entry.call_args_list
    )
    assert _ledger_ids(dl) == before


@pytest.mark.spec("SYNC-17-010")
@pytest.mark.spec("SYNC-17-003")
@pytest.mark.spec("SYNC-17-006")
def test_position_at_the_tail_is_recorded_and_sends_nothing(
    dl: SqliteDataLayer,
) -> None:
    entries = seed_ledger(dl, 3)
    before = _ledger_ids(dl)
    port = _sync_port()

    result = _answer(dl, _read(entries[-1], SIGNATORY_ID), port)

    assert result.disposition is HandlerDisposition.APPLIED
    state = _state(dl, SIGNATORY_ID)
    assert isinstance(state, VultronReplicationState)
    assert state.last_acknowledged_hash == entries[-1].entry_hash
    port.send_add_log_entry.assert_not_called()
    assert _ledger_ids(dl) == before


@pytest.mark.spec("SYNC-16-027")
@pytest.mark.spec("SYNC-16-029")
@pytest.mark.spec("SYNC-17-006")
def test_a_position_at_minus_one_replays_the_whole_ledger(
    dl: SqliteDataLayer,
) -> None:
    """Index -1 with the case's genesis hash says the sender holds no entry,
    so every entry is replayed, in log order (ADR-0204)."""
    seed_ledger(dl, 3)
    before = _ledger_ids(dl)
    port = _sync_port()

    result = _answer(
        dl, _read_at(_empty_ledger_position(dl), SIGNATORY_ID), port
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert _sent_indices(port) == [0, 1, 2]
    assert all(
        call.kwargs["to"] == [SIGNATORY_ID]
        for call in port.send_add_log_entry.call_args_list
    )
    assert isinstance(_state(dl, SIGNATORY_ID), VultronReplicationState)
    assert _ledger_ids(dl) == before


@pytest.mark.spec("SYNC-17-005")
@pytest.mark.spec("SYNC-16-027")
def test_a_position_at_minus_one_with_another_hash_is_refused(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    """Index -1 names the case's genesis hash; any other is not this case's
    empty ledger, so nothing is recorded or sent."""
    seed_ledger(dl, 2)

    _assert_unknown_position(
        dl,
        _read_at(
            LedgerPosition(
                log_index=EMPTY_LEDGER_LOG_INDEX, entry_hash="9" * 64
            ),
            SIGNATORY_ID,
        ),
        caplog,
    )


@pytest.mark.spec("SYNC-17-002")
@pytest.mark.spec("SYNC-16-027")
def test_a_removed_participant_at_minus_one_is_refused(
    dl: SqliteDataLayer,
) -> None:
    """The empty-ledger statement keeps the active-sender check."""
    seed_ledger(dl, 2)
    _add_removed_participant(dl)
    port = _sync_port()

    result = _answer(
        dl, _read_at(_empty_ledger_position(dl), REMOVED_ID), port
    )

    _assert_refused_with_nothing(dl, REMOVED_ID, result, port)


@pytest.mark.spec("SYNC-17-004")
@pytest.mark.spec("SYNC-15-003")
@pytest.mark.spec("SYNC-15-013")
def test_second_lagging_position_inside_the_cooldown_replays_nothing(
    dl: SqliteDataLayer,
) -> None:
    """The replay rate bound covers a ``Read`` as it covers a ``Reject``."""
    entries = seed_ledger(dl, 3)
    port = _sync_port()
    _answer(dl, _read(entries[0], SIGNATORY_ID), port)
    port.send_add_log_entry.reset_mock()

    result = _answer(dl, _read(entries[0], SIGNATORY_ID), port)

    assert result.disposition is HandlerDisposition.APPLIED
    port.send_add_log_entry.assert_not_called()


@pytest.mark.spec("SYNC-17-004")
@pytest.mark.spec("SYNC-15-012")
def test_replay_counts_only_rows_the_outbox_queued(
    dl: SqliteDataLayer,
) -> None:
    """An entry already pending to the peer is not queued again (SYNC-15-012).

    The port reports it declined, so the replay records no position and a
    later statement from the same position still replays.
    """
    entries = seed_ledger(dl, 2)
    port = _sync_port()
    port.send_add_log_entry.return_value = False
    _answer(dl, _read(entries[0], SIGNATORY_ID), port)
    port.send_add_log_entry.return_value = True
    port.send_add_log_entry.reset_mock()

    _answer(dl, _read(entries[0], SIGNATORY_ID), port)

    assert _sent_indices(port) == [1]


# ---------------------------------------------------------------------------
# SYNC-17-005: a position the ledger does not hold
# ---------------------------------------------------------------------------


def _assert_unknown_position(
    dl: SqliteDataLayer,
    event: ReadLedgerReceivedEvent,
    caplog: pytest.LogCaptureFixture,
) -> None:
    before = _ledger_ids(dl)
    port = _sync_port()

    with caplog.at_level(logging.WARNING):
        result = _answer(dl, event, port)

    assert result.disposition is HandlerDisposition.REFUSED
    assert "SYNC-17-005" in (result.reason or "")
    # The check declares the whole reason (#5775).
    position = event.ledger_position
    assert (result.reason or "").startswith(
        f"stated ledger position (log_index={position.log_index},"
        f" entry_hash={position.entry_hash:.16}…) "
    )
    assert (result.reason or "").endswith(
        "; nothing recorded or sent (SYNC-17-005)"
    )
    assert _state(dl, SIGNATORY_ID) is None
    port.send_add_log_entry.assert_not_called()
    warnings = [
        record
        for record in caplog.records
        if record.levelno == logging.WARNING
        and "SYNC-17-005" in record.getMessage()
    ]
    assert warnings, "expected a WARNING naming the stated position"
    message = warnings[0].getMessage()
    assert SIGNATORY_ID in message
    assert f"log_index={event.ledger_position.log_index}" in message
    assert _ledger_ids(dl) == before


@pytest.mark.spec("SYNC-17-005")
@pytest.mark.spec("SYNC-17-006")
def test_position_naming_an_entry_not_held_is_logged_and_answered_with_nothing(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    entries = seed_ledger(dl, 2)
    beyond = _make_entry(5, entries[-1].entry_hash)

    _assert_unknown_position(dl, _read(beyond, SIGNATORY_ID), caplog)


@pytest.mark.spec("SYNC-17-005")
def test_position_whose_index_holds_another_hash_is_answered_with_nothing(
    dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
) -> None:
    seed_ledger(dl, 3)
    other = _make_entry(1, "f" * 64)  # same index, another chain

    _assert_unknown_position(dl, _read(other, SIGNATORY_ID), caplog)


# ---------------------------------------------------------------------------
# SYNC-17-007: the participant states its positions
# ---------------------------------------------------------------------------


def _participant_store() -> SqliteDataLayer:
    """SIGNATORY_ID's replica of the case, which has incorporated two entries.

    Each is stored as a replica stores it, moving the case's position, which
    is what the participant states (SYNC-16-005, SYNC-18-001).
    """
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=SIGNATORY_ID)
    seed_case(store, embargo_active=False)
    for entry in seed_ledger(store, 2):
        store_ledger_entry(entry, store)
    return store


@pytest.mark.spec("CS-13-002")
def test_stating_positions_is_one_act(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lock, one read, and the tree run carries that instant (ADR-0176)."""
    from test.support.act_clock import ACT_AT, CountingClock, tree_lock_held
    from vultron.core.behaviors.bridge import BTBridge

    original = BTBridge.execute_with_setup
    seen: list[tuple[object, bool]] = []

    def _spy(bridge: BTBridge, *args: Any, **kwargs: Any) -> BTExecutionResult:
        seen.append((kwargs.get("at"), tree_lock_held()))
        return original(bridge, *args, **kwargs)

    monkeypatch.setattr(BTBridge, "execute_with_setup", _spy)
    clock = CountingClock()

    state_ledger_positions_trigger(
        _participant_store(),
        SIGNATORY_ID,
        MagicMock(spec=SyncActivityPort),
        clock=clock,
    )

    assert clock.reads == 1
    assert clock.locked_at_read == [True]
    assert seen[0] == (ACT_AT, True)


@pytest.mark.spec("SYNC-17-007")
@pytest.mark.spec("SYNC-17-001")
def test_participant_states_its_tail_to_the_case_manager() -> None:
    store = _participant_store()
    port = MagicMock(spec=SyncActivityPort)

    sent = state_ledger_positions_trigger(
        store, SIGNATORY_ID, port, clock=SystemClock()
    )

    assert sent == 1
    port.send_read_ledger.assert_called_once()
    call = port.send_read_ledger.call_args
    assert call.kwargs["case_id"] == CASE_ID
    tail = max(
        cast(list[CaseLedgerEntry], store.list_objects("CaseLedgerEntry")),
        key=lambda entry: entry.log_index,
    )
    assert call.kwargs["ledger_position"] == LedgerPosition(
        log_index=1, entry_hash=tail.entry_hash
    )
    assert call.kwargs["actor_id"] == SIGNATORY_ID
    assert call.kwargs["to"] == [MANAGER_ID]


@pytest.mark.spec("SYNC-17-001")
@pytest.mark.spec("SYNC-16-027")
def test_participant_at_the_empty_ledger_position_states_minus_one() -> None:
    """A replica holding no entry states index -1, asking for every entry."""
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=SIGNATORY_ID)
    seed_case(store, embargo_active=False)
    port = MagicMock(spec=SyncActivityPort)

    assert (
        state_ledger_positions_trigger(
            store, SIGNATORY_ID, port, clock=SystemClock()
        )
        == 1
    )
    call = port.send_read_ledger.call_args
    assert call.kwargs["ledger_position"] == _empty_ledger_position(store)
    assert call.kwargs["to"] == [MANAGER_ID]


@pytest.mark.spec("SYNC-17-007")
def test_case_manager_states_no_position_for_a_case_it_manages() -> None:
    store = manager_datalayer()
    seed_case(store, embargo_active=False)
    seed_ledger(store, 2)
    port = MagicMock(spec=SyncActivityPort)

    assert (
        state_ledger_positions_trigger(
            store, MANAGER_ID, port, clock=SystemClock()
        )
        == 0
    )
    port.send_read_ledger.assert_not_called()


@pytest.mark.spec("SYNC-17-007")
@pytest.mark.spec("CM-23-018")
def test_closed_participant_states_no_position() -> None:
    """The CASE_MANAGER refuses a closed sender, so none is sent."""
    store = _participant_store()
    close(store, SIGNATORY_ID)
    port = MagicMock(spec=SyncActivityPort)

    assert (
        state_ledger_positions_trigger(
            store, SIGNATORY_ID, port, clock=SystemClock()
        )
        == 0
    )
    port.send_read_ledger.assert_not_called()


@pytest.mark.spec("SYNC-17-007")
def test_case_naming_no_case_manager_gets_no_statement() -> None:
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=SIGNATORY_ID)
    store.create(
        make(VulnerabilityCase, id_=CASE_ID, attributed_to=MANAGER_ID)
    )
    store.save(_make_entry(0))
    port = MagicMock(spec=SyncActivityPort)

    assert (
        state_ledger_positions_trigger(
            store, SIGNATORY_ID, port, clock=SystemClock()
        )
        == 0
    )
    port.send_read_ledger.assert_not_called()


@pytest.mark.spec("SYNC-17-001")
def test_a_read_of_another_ledger_is_refused_at_the_edge() -> None:
    """The extractor refuses a ``Read`` whose object is not its case's ledger."""
    activity = make(
        as_Read,
        actor=SIGNATORY_ID,
        object_=make(
            as_OrderedCollection,
            id_="https://example.org/cases/other/ledger",
        ),
        context=CASE_ID,
        ledger_position=LedgerPosition(log_index=0, entry_hash="ab" * 32),
    )

    with pytest.raises(ValidationError, match="not the case's ledger"):
        extract_intent(
            activity,
            MessageSemantics.READ_CASE_LEDGER,
            ReadLedgerReceivedEvent,
        )


@pytest.mark.spec("SYNC-17-001")
def test_a_read_whose_ledger_carries_items_is_refused() -> None:
    """The ledger is identity only (ADR-0204): a ``Read`` whose ledger lists
    items is no position statement when it arrives, and is refused when it
    is built."""
    ledger = make(
        as_OrderedCollection,
        id_=case_ledger_id(CASE_ID),
        items=["https://example.org/cases/case-001/log/0"],
    )
    activity = make(
        as_Read,
        actor=SIGNATORY_ID,
        object_=ledger,
        context=CASE_ID,
        ledger_position=LedgerPosition(log_index=0, entry_hash="ab" * 32),
    )

    assert find_matching_semantics(activity) is not (
        MessageSemantics.READ_CASE_LEDGER
    )
    with pytest.raises(VultronActivityConstructionError) as caught:
        read_ledger_position_activity(
            CASE_ID,
            LedgerPosition(log_index=0, entry_hash="ab" * 32),
            object_=ledger,
            actor=SIGNATORY_ID,
            at=authored_at(),
        )
    assert "identity only" in str(caught.value.__cause__)


@pytest.mark.spec("SYNC-17-001")
def test_a_read_event_without_a_parsed_position_is_refused_at_the_edge() -> (
    None
):
    """The extractor never defaults a missing ``ledgerPosition``."""
    activity = make(
        as_Read,
        actor=SIGNATORY_ID,
        object_=make(as_OrderedCollection, id_=case_ledger_id(CASE_ID)),
        context=CASE_ID,
    )

    with pytest.raises(VultronParseValidationError, match="ledgerPosition"):
        extract_intent(
            activity,
            MessageSemantics.READ_CASE_LEDGER,
            ReadLedgerReceivedEvent,
        )


@pytest.mark.spec("SYNC-17-007")
def test_stating_positions_without_a_sync_port_is_a_wiring_fault() -> None:
    store = _participant_store()

    with pytest.raises(VultronBTInternalError, match="sync_port"):
        state_ledger_positions_trigger(
            store,
            SIGNATORY_ID,
            None,  # type: ignore[arg-type]
            clock=SystemClock(),
        )


@pytest.mark.spec("SYNC-17-007")
def test_actor_the_roster_does_not_list_states_no_position() -> None:
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=UNLISTED_ID)
    seed_case(store, embargo_active=False)
    seed_ledger(store, 2)
    port = MagicMock(spec=SyncActivityPort)

    assert (
        state_ledger_positions_trigger(
            store, UNLISTED_ID, port, clock=SystemClock()
        )
        == 0
    )
    port.send_read_ledger.assert_not_called()


@pytest.mark.spec("SYNC-17-007")
def test_removed_participant_still_states_its_position() -> None:
    """The entry that reinstated it may be the one its replica lost."""
    store = _participant_store()
    participant = cast(
        CaseParticipant, store.read(f"{SIGNATORY_ID}/participant")
    )
    participant.record_removal("https://example.org/activities/remove-2")
    store.save(participant)
    port = MagicMock(spec=SyncActivityPort)

    assert (
        state_ledger_positions_trigger(
            store, SIGNATORY_ID, port, clock=SystemClock()
        )
        == 1
    )
