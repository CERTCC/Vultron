#!/usr/bin/env python
"""Tests for ApplyParticipantStatusFromLedgerNode and EmitImpossibleStateFaultNode.

Covers the participant-status round-trip: the carried ParticipantStatus is saved
to the DataLayer and then appended directly to the participant record.  The node
uses the in-memory ``status_obj`` rather than re-reading from the DataLayer,
since ParticipantStatus has no reference fields that rehydrate_fields would
expand (ADR-0034 makes the read-back vestigial).

Also covers RSH-09-006: an entry whose effective composite state violates the
RM↔VF, RM↔D, or VF↔D entailments must be refused (FAILURE, no DataLayer write)
and ``Create(ProcessingFault)`` must be emitted to the CaseActor via the
Selector(Apply, EmitFaultThenFail) tree structure in ``add_log_entry_tree/effect_slots.py``.

See: specs/multi-actor-demo.yaml DEMOMA-07-003 step 3,
     specs/received-status-handling.yaml RSH-09-006.
"""

import uuid
from datetime import UTC, datetime
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from py_trees.common import Status

from test.core.behaviors.sync.nodes.conftest import (
    CASE_ID,
    OWNER_ACTOR_ID,
    PARTICIPANT_ACTOR_ID,
    _make_event,
    _to_persistable_entry,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.sync.nodes.participant_status_effect import (
    ApplyParticipantStatusFromLedgerNode,
    EmitImpossibleStateFaultNode,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.case_ledger import (
    HashChainLedgerRecord,
    compute_genesis_hash,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_vf
from vultron.core.states.rm import RM
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant

_FIXED_CREATED_AT = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)
CASE_GENESIS_HASH = compute_genesis_hash(
    CASE_ID, _FIXED_CREATED_AT, OWNER_ACTOR_ID
)

VENDOR_ACTOR_ID = "https://example.org/actors/vendor"
VENDOR_PARTICIPANT_ID = f"urn:uuid:{uuid.uuid4()}"
STATUS_ID = f"urn:uuid:{uuid.uuid4()}"


def _make_participant(
    participant_id: str = VENDOR_PARTICIPANT_ID,
) -> as_CaseParticipant:
    return make(
        as_CaseParticipant,
        id_=participant_id,
        attributed_to=VENDOR_ACTOR_ID,
        context=CASE_ID,
    )


def _make_participant_status_snapshot(
    status_id: str,
    participant_id: str,
    vf_state: str = "VF",
    rm_state: str = "ACCEPTED",
    d_state: str | None = None,
) -> dict:
    obj: dict = {
        "id": status_id,
        "type": "ParticipantStatus",
        "published": "2026-01-01T00:00:00+00:00",
        "vfState": vf_state,
        "rmState": rm_state,
        "context": CASE_ID,
    }
    if d_state is not None:
        obj["dState"] = d_state
    return {
        "object": obj,
        # The participant's status history (ADR-0204).
        "target": f"{participant_id}/statuses",
        "context": CASE_ID,
    }


def _make_status_entry(
    status_id: str,
    participant_id: str,
    vf_state: str = "VF",
    rm_state: str = "ACCEPTED",
    d_state: str | None = None,
) -> CaseLedgerEntry:
    snapshot = _make_participant_status_snapshot(
        status_id=status_id,
        participant_id=participant_id,
        vf_state=vf_state,
        rm_state=rm_state,
        d_state=d_state,
    )
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="https://example.org/activities/add-status",
            semantic_type="add_participant_status_to_participant",
            payload_snapshot={
                "id": "https://example.org/activities/add-status",
                **snapshot,
            },
            prev_log_hash=CASE_GENESIS_HASH,
            received_at=ACT_AT,
        )
    )


@pytest.fixture
def participant(datalayer: SqliteDataLayer) -> CaseParticipant:
    p = _make_participant()
    datalayer.save(p)
    return p


@pytest.mark.spec("SYNC-12-001")
@pytest.mark.spec("SYNC-12-002")
def test_apply_participant_status_roundtrip_preserves_vf_state(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    participant: CaseParticipant,
) -> None:
    """vf_state must round-trip correctly through DataLayer save/read.

    Regression: CORE ParticipantStatus appended to list[WireParticipantStatus]
    was serialized with default values rather than actual values.  After the fix
    the saved participant must have the correct vf_state from the ledger entry
    payload snapshot.
    """
    status_id = f"urn:uuid:{uuid.uuid4()}"
    initial_count = len(participant.participant_statuses)

    entry = _make_status_entry(
        status_id=status_id,
        participant_id=participant.id_,
        vf_state="VF",
        rm_state="ACCEPTED",
    )
    event = _make_event(entry, actor_id=case_actor.id_)

    result = run_tree(
        bridge,
        tree=ApplyParticipantStatusFromLedgerNode(
            name="ApplyParticipantStatusFromLedger"
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
    )

    assert result.status == Status.SUCCESS

    updated = cast(as_CaseParticipant, datalayer.read(participant.id_))
    assert updated is not None
    assert len(updated.participant_statuses) == initial_count + 1

    new_status = cast(ParticipantStatus, updated.participant_statuses[-1])
    assert new_status.vf is not None
    assert new_status.vf.state == CS_vf.VF
    assert new_status.rm.state == RM.ACCEPTED


def _apply_status_entry(
    bridge: BTBridge,
    case_actor: VultronService,
    participant: CaseParticipant,
    **extra: Any,
) -> str:
    """Apply one ``ParticipantStatus`` entry carrying *extra* keys; return
    the status id."""
    status_id = f"urn:uuid:{uuid.uuid4()}"
    entry = _make_status_entry(
        status_id=status_id, participant_id=participant.id_
    )
    entry.payload_snapshot["object"].update(extra)
    result = run_tree(
        bridge,
        tree=ApplyParticipantStatusFromLedgerNode(
            name="ApplyParticipantStatusFromLedger"
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=_make_event(entry, actor_id=case_actor.id_),
    )
    assert result.status == Status.SUCCESS, result.feedback_message
    return status_id


@pytest.mark.spec("SYNC-12-001", "RMB-14-005")
@pytest.mark.parametrize(
    ("key", "value"), [("forceRmState", True), ("previousRmState", "VALID")]
)
def test_a_peers_rm_check_key_in_a_snapshot_is_any_unknown_key(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    participant: CaseParticipant,
    key: str,
    value: bool | str,
) -> None:
    """A replica takes nothing from a peer's RM-check key (#6566).

    The CASE_MANAGER ledgers the received body verbatim, so a key its parse
    edge set aside is still in the snapshot a replica rebuilds from.  A
    status carries no RM-check field, so the key can set no RM-check state:
    the rebuild treats it exactly as a foreign key (``fooBar``), which
    #6858 owns.
    """
    with_key = _apply_status_entry(
        bridge, case_actor, participant, **{key: value}
    )
    with_foreign_key = _apply_status_entry(
        bridge, case_actor, participant, fooBar=1
    )

    updated = cast(as_CaseParticipant, datalayer.read(participant.id_))
    held = {
        status.id_: status
        for status in cast(
            list[ParticipantStatus], updated.participant_statuses
        )
    }
    assert not {"force_rm_state", "previous_rm_state"} & set(
        ParticipantStatus.model_fields
    )
    assert (with_key in held) == (with_foreign_key in held)


@pytest.mark.spec("SYNC-12-001")
def test_an_entry_targeting_no_status_history_is_skipped(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    participant: CaseParticipant,
) -> None:
    """ADR-0204: the participant is the owner of the target history, so an
    entry whose target is the record itself names no participant; the node
    skips it without error and appends nothing."""
    initial_count = len(participant.participant_statuses)
    entry = _make_status_entry(
        status_id=f"urn:uuid:{uuid.uuid4()}",
        participant_id=participant.id_,
    )
    entry.payload_snapshot["target"] = participant.id_
    event = _make_event(entry, actor_id=case_actor.id_)

    result = run_tree(
        bridge,
        tree=ApplyParticipantStatusFromLedgerNode(
            name="ApplyParticipantStatusFromLedger"
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
    )

    assert result.status == Status.SUCCESS
    updated = cast(as_CaseParticipant, datalayer.read(participant.id_))
    assert len(updated.participant_statuses) == initial_count


@pytest.mark.spec("SYNC-12-003")
def test_apply_participant_status_idempotent(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    participant: CaseParticipant,
) -> None:
    """Applying the same status twice must not duplicate entries."""
    status_id = f"urn:uuid:{uuid.uuid4()}"
    initial_count = len(participant.participant_statuses)
    entry = _make_status_entry(
        status_id=status_id,
        participant_id=participant.id_,
    )
    event = _make_event(entry, actor_id=case_actor.id_)

    for _ in range(2):
        result = run_tree(
            bridge,
            tree=ApplyParticipantStatusFromLedgerNode(
                name="ApplyParticipantStatusFromLedger"
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
        )
        assert result.status == Status.SUCCESS

    updated = cast(as_CaseParticipant, datalayer.read(participant.id_))
    assert updated is not None
    assert len(updated.participant_statuses) == initial_count + 1


@pytest.mark.spec("SYNC-12-001")
def test_apply_participant_status_skips_missing_participant(
    bridge: BTBridge, case_actor: VultronService
) -> None:
    """Node returns SUCCESS without error when participant not found locally."""
    status_id = f"urn:uuid:{uuid.uuid4()}"
    nonexistent_participant_id = f"urn:uuid:{uuid.uuid4()}"
    entry = _make_status_entry(
        status_id=status_id,
        participant_id=nonexistent_participant_id,
    )
    event = _make_event(entry, actor_id=case_actor.id_)

    result = run_tree(
        bridge,
        tree=ApplyParticipantStatusFromLedgerNode(
            name="ApplyParticipantStatusFromLedger"
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
    )

    assert result.status == Status.SUCCESS


# ---------------------------------------------------------------------------
# RSH-09-006: composite-state entailment enforcement on the replica-apply path
# ---------------------------------------------------------------------------


class TestApplyParticipantStatusCompositeStateViolation:
    """ApplyParticipantStatusFromLedgerNode refuses impossible composite states.

    RSH-09-006: if the entry's effective state violates composite-state
    entailments (RM↔VF, RM↔D, VF↔D), the node MUST return FAILURE and MUST NOT
    write to the DataLayer.
    """

    @pytest.mark.spec("RSH-09-006")
    def test_valid_composite_state_succeeds(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        participant: CaseParticipant,
    ) -> None:
        """A well-formed entry (rm=ACCEPTED, vf=VF) is applied successfully."""
        status_id = f"urn:uuid:{uuid.uuid4()}"
        initial_count = len(participant.participant_statuses)
        entry = _make_status_entry(
            status_id=status_id,
            participant_id=participant.id_,
            rm_state="ACCEPTED",
            vf_state="VF",
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=ApplyParticipantStatusFromLedgerNode(
                name="ApplyParticipantStatusFromLedger"
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.SUCCESS
        updated = cast(as_CaseParticipant, datalayer.read(participant.id_))
        assert len(updated.participant_statuses) == initial_count + 1

    @pytest.mark.spec("RSH-09-006")
    def test_impossible_state_rm_valid_vf_ready_fails(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        participant: CaseParticipant,
    ) -> None:
        """rm=VALID + vf=VF violates RM↔VF entailment — FAILURE, no DataLayer write."""
        initial_count = len(participant.participant_statuses)
        status_id = f"urn:uuid:{uuid.uuid4()}"
        entry = _make_status_entry(
            status_id=status_id,
            participant_id=participant.id_,
            rm_state="VALID",
            vf_state="VF",
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=ApplyParticipantStatusFromLedgerNode(
                name="ApplyParticipantStatusFromLedger"
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.FAILURE
        updated = cast(as_CaseParticipant, datalayer.read(participant.id_))
        assert len(updated.participant_statuses) == initial_count, (
            "FAILURE must not write to DataLayer"
        )

    @pytest.mark.spec("RSH-09-006")
    def test_impossible_state_vf_not_ready_d_deployed_fails(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        participant: CaseParticipant,
    ) -> None:
        """vf=Vf + d=D violates VF↔D entailment — FAILURE, no DataLayer write."""
        initial_count = len(participant.participant_statuses)
        status_id = f"urn:uuid:{uuid.uuid4()}"
        entry = _make_status_entry(
            status_id=status_id,
            participant_id=participant.id_,
            rm_state="ACCEPTED",
            vf_state="Vf",
            d_state="D",
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=ApplyParticipantStatusFromLedgerNode(
                name="ApplyParticipantStatusFromLedger"
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.FAILURE
        updated = cast(as_CaseParticipant, datalayer.read(participant.id_))
        assert len(updated.participant_statuses) == initial_count, (
            "FAILURE must not write to DataLayer"
        )

    @pytest.mark.spec("RSH-09-006")
    @pytest.mark.spec("CM-23-016")
    def test_composite_state_check_reads_the_entry_as_carried(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        participant: CaseParticipant,
    ) -> None:
        """The entailment check judges the entry's status, not a blend.

        Apply a valid entry first to establish rm=ACCEPTED on the replica.
        Then send an entry recording rm=VALID + vf=VF.  The replica never
        carries its own RM over the entry's (CM-23-016), so the status is
        judged as carried, rm=VALID+vf=VF, which is impossible: the node
        fails and appends nothing.
        """
        initial_count = len(participant.participant_statuses)

        status_id_1 = f"urn:uuid:{uuid.uuid4()}"
        entry1 = _make_status_entry(
            status_id=status_id_1,
            participant_id=participant.id_,
            rm_state="ACCEPTED",
            vf_state="VF",
        )
        result1 = run_tree(
            bridge,
            tree=ApplyParticipantStatusFromLedgerNode(name="Apply1"),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=_make_event(entry1, actor_id=case_actor.id_),
        )
        assert result1.status == Status.SUCCESS

        status_id_2 = f"urn:uuid:{uuid.uuid4()}"
        entry2 = _make_status_entry(
            status_id=status_id_2,
            participant_id=participant.id_,
            rm_state="VALID",
            vf_state="VF",
        )
        result2 = run_tree(
            bridge,
            tree=ApplyParticipantStatusFromLedgerNode(name="Apply2"),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=_make_event(entry2, actor_id=case_actor.id_),
        )
        assert result2.status == Status.FAILURE
        updated = cast(as_CaseParticipant, datalayer.read(participant.id_))
        assert len(updated.participant_statuses) == initial_count + 1


class TestEmitImpossibleStateFaultNode:
    """EmitImpossibleStateFaultNode emits the fault and returns FAILURE."""

    @pytest.mark.spec("RSH-09-013")
    def test_emits_fault_with_impossible_state_class(
        self, datalayer: SqliteDataLayer, case_actor: VultronService
    ) -> None:
        """Node emits ProcessingFault with ImpossibleState class and returns FAILURE.

        The fault goes to the case's CASE_MANAGER, so the replica's case
        names the announcing actor in that role.
        """
        from vultron.core.behaviors.bridge import BTBridge
        from vultron.core.models.case import VulnerabilityCase
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.fault_classes import (
            VULTRON_FAILURE_STATUS_ASSERTION_REFUSED_IMPOSSIBLE_STATE,
        )
        from vultron.core.ports.trigger_activity import TriggerActivityPort
        from vultron.enums.roles import CVDRole

        manager = make(
            CaseParticipant,
            id_=f"{CASE_ID}/participants/case-manager",
            attributed_to=case_actor.id_,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        datalayer.create(manager)
        datalayer.save(
            make(
                VulnerabilityCase,
                id_=CASE_ID,
                attributed_to=OWNER_ACTOR_ID,
                case_participants=[manager.id_],
                actor_participant_index={case_actor.id_: manager.id_},
            )
        )

        trigger_activity = MagicMock(spec=TriggerActivityPort)
        trigger_activity.emit_processing_fault.return_value = (
            f"urn:uuid:{uuid.uuid4()}"
        )
        trigger_bridge = BTBridge(
            datalayer=datalayer, trigger_activity=trigger_activity
        )

        status_id = f"urn:uuid:{uuid.uuid4()}"
        entry = _make_status_entry(
            status_id=status_id,
            participant_id=f"urn:uuid:{uuid.uuid4()}",
            rm_state="VALID",
            vf_state="VF",
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            trigger_bridge,
            tree=EmitImpossibleStateFaultNode(name="EmitImpossibleStateFault"),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.FAILURE
        trigger_activity.emit_processing_fault.assert_called_once()
        call_kwargs = trigger_activity.emit_processing_fault.call_args.kwargs
        assert (
            call_kwargs["failure_class"]
            == VULTRON_FAILURE_STATUS_ASSERTION_REFUSED_IMPOSSIBLE_STATE
        )
        assert case_actor.id_ in call_kwargs["to"]

    @pytest.mark.spec("RSH-09-006")
    def test_returns_failure_without_trigger_activity(
        self, bridge: BTBridge, case_actor: VultronService
    ) -> None:
        """Node still returns FAILURE gracefully when no TriggerActivityPort is wired."""
        status_id = f"urn:uuid:{uuid.uuid4()}"
        entry = _make_status_entry(
            status_id=status_id,
            participant_id=f"urn:uuid:{uuid.uuid4()}",
            rm_state="VALID",
            vf_state="VF",
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=EmitImpossibleStateFaultNode(name="EmitImpossibleStateFault"),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.FAILURE


@pytest.mark.spec("CLP-15-007")
@pytest.mark.spec("CLP-15-011")
def test_a_replicated_status_without_a_time_is_never_given_the_replica_clock(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    participant: CaseParticipant,
) -> None:
    """A snapshot status with no ``published`` is not applied (ISSUE-3257).

    A payload snapshot is the body as received, and a received status carries
    its author's time (CLP-15-011), so a snapshot without one holds a status
    no conformant sender made.  Rebuilding it once let the core
    ``default_factory`` stamp *this replica's* clock, so the asserting actor
    and every replica disagreed about which status was current.  Now no time
    is supplied at all: the node skips the malformed snapshot, as it skips
    any other, and the record is unchanged.
    """
    entry = _make_status_entry(
        status_id=f"urn:uuid:{uuid.uuid4()}",
        participant_id=participant.id_,
    )
    entry.payload_snapshot["object"].pop("published")
    before = cast(as_CaseParticipant, datalayer.read(participant.id_))

    result = run_tree(
        bridge,
        tree=ApplyParticipantStatusFromLedgerNode(
            name="ApplyParticipantStatusFromLedger"
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=_make_event(entry, actor_id=case_actor.id_),
    )

    assert result.internal_error is False
    after = cast(as_CaseParticipant, datalayer.read(participant.id_))
    assert after.participant_statuses == before.participant_statuses
