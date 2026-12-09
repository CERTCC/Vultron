#!/usr/bin/env python
"""Integration tests for AddLogEntryReceivedBT."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act, run_tree
from test.support.embargo_register import (
    activate,
    propose,
    terminate,
    write_consent_rows,
)
from test.support.objects import authored_at, make, with_times
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.nodes.addressee import (
    ActivityAddressedToReceiverNode,
)
from vultron.core.behaviors.case.nodes.path_branch import PathBranch
from vultron.core.behaviors.case.nodes.received_path import (
    ReceivedPath,
    ReceivedPathNode,
)
from vultron.core.behaviors.sender_guard import composed_sender_guard_in
from vultron.core.behaviors.sync.add_log_entry_tree import (
    AT_CASE_MANAGER,
    OFF_CASE_MANAGER,
    create_add_log_entry_tree,
)
from vultron.core.behaviors.sync.nodes import (
    genesis_reject as _genesis_reject,
    receive as _receive,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.behaviors.sync.nodes.replay_guard import (
    MAX_REPLAY_COOLDOWN_SECONDS,
)
from vultron.core.models._helpers import clock as helpers_clock
from vultron.core.models.activity import VultronActivity
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension, VfDimension
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_consent_semantic_types import (
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)
from vultron.core.models.events.actor import (
    AnnounceVulnerabilityCaseReceivedEvent,
)
from vultron.core.models.events.sync import AddLogEntryReceivedEvent
from vultron.core.models.participant_semantic_types import (
    ADD_CASE_PARTICIPANT_TO_CASE_SEMANTIC_TYPE,
    UPDATE_CASE_OWNER_SEMANTIC_TYPE,
    UPDATE_CASE_PARTICIPANT_SEMANTIC_TYPE,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.pending_case_inbox import VultronPendingCaseInbox
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.services.genesis_reject_limit import last_genesis_reject_at
from vultron.core.services.held_ledger_announces import held_ledger_announces
from vultron.core.states.cs import CS_vf
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.actor.announce import (
    AnnounceVulnerabilityCaseReceivedUseCase,
)
from vultron.core.use_cases.received.sync import (
    AddLedgerEntryReceivedUseCase,
)
from vultron.demo.determinism import SteppingClock
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    add_log_entry_activity,
    add_participant_to_case_activity,
    announce_vulnerability_case_activity,
)
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry as WireCaseLedgerEntry,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

# Populate vocabulary registry as side-effect.
_ = as_VulnerabilityCase

OWNER_ACTOR_ID = "https://example.org/actors/vendor"
PARTICIPANT_ACTOR_ID = "https://example.org/actors/reporter"
CASE_ID = "https://example.org/cases/case-sync"

_ZERO_HASH: str = "0" * 64  # arbitrary prev_log_hash for test chains


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    """The participant's own replica store (ADR-0073).

    Almost every tree here executes as PARTICIPANT_ACTOR_ID, applying an
    announced ledger entry to that participant's replica.  ``case_actor.id_``
    passed to ``_make_event`` is the entry's *author*, not the executing actor.
    """
    return SqliteDataLayer("sqlite:///:memory:", actor_id=PARTICIPANT_ACTOR_ID)


@pytest.fixture
def bridge(datalayer: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=datalayer)


@pytest.fixture
def case_actor(datalayer: SqliteDataLayer) -> VultronService:
    actor = make(
        VultronService,
        name="Case Actor",
        attributed_to=OWNER_ACTOR_ID,
        context=CASE_ID,
    )
    datalayer.create(actor)
    return actor


@pytest.fixture
def case_obj(datalayer: SqliteDataLayer) -> VulnerabilityCase:
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    datalayer.save(case)
    return case


def _make_entry(
    log_index: int, prev_hash: str = _ZERO_HASH
) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/log-{log_index}",
            semantic_type="test_event",
            payload_snapshot={
                "id": f"https://example.org/activities/log-{log_index}",
                "log_index": log_index,
            },
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


def _make_event(
    entry: CaseLedgerEntry,
    actor_id: str,
    to: list[str] | None = None,
) -> AddLogEntryReceivedEvent:
    """Build the received Add, addressed to the replica that receives it.

    The fan-out names each participant in ``to`` (SYNC-09-002); the tree's
    addressee door refuses a copy that names nobody it executes as (HP-01-005).
    """
    recipients = [PARTICIPANT_ACTOR_ID] if to is None else to
    wire_entry = WireCaseLedgerEntry.model_validate(
        with_times(WireCaseLedgerEntry, entry.model_dump(mode="json"))
    )
    activity = add_log_entry_activity(
        entry=wire_entry, actor=actor_id, to=recipients, at=authored_at()
    )
    event = cast(AddLogEntryReceivedEvent, received_event(activity))
    # The inbox pipeline attaches the core wire activity; intake archives it.
    event.activity = make(
        VultronActivity,
        id_=event.activity_id,
        type_="Add",
        actor=actor_id,
        to=recipients,
        object_=entry,
    )
    return event


def test_create_add_log_entry_tree_is_doors_intake_then_path_branches() -> (
    None
):
    tree = create_add_log_entry_tree(
        sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
    )
    assert tree.name == "AddLogEntryReceivedBT"
    # The doors in ADR-0154's order: the addressee door (HP-01-005), the
    # seen-before door, the path door stage that asks the one role question
    # (HP-01-035, ADR-0153), the post-close guard (CM-23-013), the sender
    # guard the factory composes (HP-01-008, #4696); then intake
    # (CLP-10-017) and the two declared branches.
    assert isinstance(tree.children[0], ActivityAddressedToReceiverNode)
    assert tree.children[1].name == "ActivityNotSeenBeforeNode"
    assert isinstance(tree.children[2], ReceivedPathNode)
    assert tree.children[2].declared == frozenset(
        {
            ReceivedPath.CASE_MANAGER,
            ReceivedPath.PARTICIPANT_REPLICA,
            ReceivedPath.NO_CASE,
        }
    )
    assert tree.children[3].name == "CaseOpenToExternalWrites"
    # The guard, in the stage that answers a refused participant
    # (CLP-10-085).
    guard = composed_sender_guard_in(tree.children[4])
    assert guard is not None
    assert guard.name == "SenderIsCaseManagerNode"
    assert tree.children[5].name == "IntakeReceivedActivityNode"
    assert [child.name for child in tree.children[6:]] == [
        AT_CASE_MANAGER,
        OFF_CASE_MANAGER,
    ]
    # Neither branch asks the role again: each reads the stage's answer
    # (HP-01-036).
    manager, off_manager = tree.children[6], tree.children[7]
    assert isinstance(manager, PathBranch)
    assert manager.paths == frozenset({ReceivedPath.CASE_MANAGER})
    assert isinstance(off_manager, PathBranch)
    assert off_manager.paths == frozenset(
        {ReceivedPath.PARTICIPANT_REPLICA, ReceivedPath.NO_CASE}
    )


def _archived(
    datalayer: SqliteDataLayer, event: AddLogEntryReceivedEvent
) -> bool:
    record = datalayer.read(ReceivedActivityRecord.build_id(event.activity_id))
    return isinstance(record, ReceivedActivityRecord)


@pytest.mark.spec("CLP-10-017")
def test_announce_archives_the_received_activity(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_obj: VulnerabilityCase,
) -> None:
    entry = _make_entry(0, case_obj.genesis_hash)
    event = _make_event(entry, actor_id=case_actor.id_)

    result = run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.status == Status.SUCCESS
    assert _archived(datalayer, event)


@pytest.fixture
def owner_bridge() -> BTBridge:
    """A BTBridge backed by a DataLayer scoped to OWNER_ACTOR_ID.

    Used by the bootstrap window test so that execute_with_setup(actor_id=
    OWNER_ACTOR_ID) doesn't clone an empty store for a foreign actor.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER_ACTOR_ID)
    participant = make(
        CaseParticipant,
        attributed_to=OWNER_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    dl.create(participant)
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    case.case_participants.append(participant)
    dl.save(case)
    return BTBridge(datalayer=dl)


@pytest.mark.spec("ARCH-24-003")
@pytest.mark.spec("CM-02-011")
@pytest.mark.spec("CM-02-012")
def test_case_manager_role_takes_authority_arm_without_service_object(
    owner_bridge: BTBridge,
) -> None:
    """CM-02-012 bootstrap window: the authority recognizes its own ledger entry.

    The actor enacting ``CVDRole.CASE_MANAGER`` must take the *authority* arm of
    the announce two-arm split on its own ledger entry even before any
    ``Service`` object carries the case ``context`` — the exact window in which
    the removed hosting-based ``CheckIsOwnCaseActorNode`` made the real
    authority fail its own test and fall through to the participant arm, where
    it would have validated the hash chain of a log it owns (ADR-0088).

    The two arms are ``CheckIsCaseManagerNode`` and its ``Inverter``, so this
    also pins CM-02-011: the split gates on the role, not on hosting.
    """
    entry = _make_entry(0)
    event = _make_event(entry, actor_id=OWNER_ACTOR_ID)

    result = run_tree(
        owner_bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=OWNER_ACTOR_ID,
        activity=event,
    )

    assert result.status == Status.SUCCESS
    # Verify no CaseActor Service was involved
    services = list(owner_bridge.datalayer.list_objects("Service"))
    assert not any(getattr(s, "context", None) == CASE_ID for s in services)


@pytest.mark.spec("SYNC-02-001")
@pytest.mark.spec("SYNC-12-002")
def test_participant_persists_valid_entry(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_obj: VulnerabilityCase,
) -> None:
    entry = _make_entry(0, case_obj.genesis_hash)
    event = _make_event(entry, actor_id=case_actor.id_)

    result = run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.status == Status.SUCCESS
    assert datalayer.read(entry.id_) is not None


@pytest.mark.spec("SYNC-13-005")
@pytest.mark.spec("SYNC-12-003")
def test_case_actor_round_trip_logs_delivery_without_repersisting(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_actor: VultronService
) -> None:
    entry = _make_entry(0)
    datalayer.save(entry)
    event = _make_event(entry, actor_id=case_actor.id_)

    # Runs as the replica holder whose store this is.  Neither this test nor
    # the spoofed-sender one below is about *which* participant receives the
    # announcement — they are about not re-persisting a known entry and about
    # rejecting an unauthorised author — so the receiver is the participant,
    # matching every other tree in this file.
    result = run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
    )

    assert result.status == Status.SUCCESS
    entries = list(datalayer.list_objects("CaseLedgerEntry"))
    assert len(entries) == 1


CASE_ACTOR_ACTOR_ID = "https://example.org/actors/case-actor"


def _seed_case_manager(
    datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """Register the case's CaseActor as a CVDRole.CASE_MANAGER participant.

    Authority is the role (ADR-0088), resolved by resolve_case_manager_id, not a
    Service object — so VerifySenderIsCaseActorNode resolves the CaseActor from
    the participant's ``attributed_to`` (``CASE_ACTOR_ACTOR_ID``), the id the
    legitimate Adds are sent from.
    """
    manager = make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/case-manager",
        attributed_to=CASE_ACTOR_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    datalayer.create(manager)
    case_obj.actor_participant_index[CASE_ACTOR_ACTOR_ID] = manager.id_
    case_obj.case_participants.append(manager.id_)
    datalayer.save(case_obj)


@pytest.mark.spec("CLP-01-003")
@pytest.mark.spec("SYNC-13-006")
@pytest.mark.spec("CM-06-002")
def test_case_actor_spoofed_sender_fails(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    # Discriminating spoof test: the case IS seeded with its CASE_MANAGER
    # (so the CaseActor resolves) and the entry is chain-consistent
    # (prev_log_hash == genesis), so both the missing-case path and the
    # hash-chain check would otherwise ACCEPT and persist this entry. The only
    # reason to reject is that the sender is not the CaseActor — exactly what
    # VerifySenderIsCaseActorNode must catch (CLP-01-003). Verified elsewhere:
    # with that node removed this entry persists.
    _seed_case_manager(datalayer, case_obj)
    entry = _make_entry(0, case_obj.genesis_hash)
    event = _make_event(
        entry, actor_id="https://example.org/actors/attacker-service"
    )

    result = run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.status == Status.FAILURE
    assert datalayer.read(entry.id_) is None


@pytest.mark.spec("CLP-01-003")
@pytest.mark.spec("CM-06-002")
def test_case_actor_legit_sender_accepted(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The CASE_MANAGER's own announce passes the participant sender gate."""
    _seed_case_manager(datalayer, case_obj)
    entry = _make_entry(0, case_obj.genesis_hash)
    event = _make_event(entry, actor_id=CASE_ACTOR_ACTOR_ID)

    result = run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.status == Status.SUCCESS
    assert datalayer.read(entry.id_) is not None


@pytest.mark.spec("SYNC-08-007")
@pytest.mark.spec("SYNC-03-001")
@pytest.mark.spec("SYNC-08-005")
def test_hash_mismatch_sends_reject_and_does_not_store(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_actor: VultronService
) -> None:
    first_entry = _make_entry(0)
    datalayer.save(first_entry)
    bad_entry = _make_entry(1, "badbadbadbadbad0" * 4)
    event = _make_event(bad_entry, actor_id=case_actor.id_)
    sync_port = MagicMock(spec=SyncActivityPort)

    result = run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
        sync_port=sync_port,
    )

    assert result.status == Status.FAILURE
    assert datalayer.read(bad_entry.id_) is None
    sync_port.send_reject_log_entry.assert_called_once()
    # The refused chain check leaves the archive of what arrived, and only
    # that: the inlined entry is not stored (CLP-10-038, CLP-10-018).
    assert _archived(datalayer, event)


@pytest.mark.spec("SYNC-03-001")
@pytest.mark.spec("MSM-05-008")
@pytest.mark.spec("RF-08-004")
def test_the_gap_nak_rejects_the_entry_and_names_the_add(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_actor: VultronService
) -> None:
    """The gap NAK is ``Reject(CaseLedgerEntry)``: its object is the entry
    it could not apply, and its ``inReplyTo`` the ``Add`` that carried it
    (ADR-0204)."""
    datalayer.save(_make_entry(0))
    bad_entry = _make_entry(1, "badbadbadbadbad0" * 4)
    event = _make_event(bad_entry, actor_id=case_actor.id_)

    run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
        sync_port=SyncActivityAdapter(datalayer),
        at=helpers_clock.now_utc(),
    )

    (reject_id,) = _queued_rejects(datalayer)
    body = read_sealed_body_dict(datalayer, reject_id)
    assert body is not None
    assert body["object"]["type"] == "CaseLedgerEntry"
    assert body["object"]["id"] == bad_entry.id_
    assert body["inReplyTo"] == event.activity_id


def _tampered(entry: CaseLedgerEntry) -> CaseLedgerEntry:
    """Return *entry* with content its ``entry_hash`` was not computed over."""
    return entry.model_copy(
        update={
            "payload_snapshot": {**entry.payload_snapshot, "tampered": True}
        }
    )


@pytest.mark.spec("SYNC-03-012")
@pytest.mark.spec("SYNC-03-006")
@pytest.mark.spec("SYNC-12-001")
@pytest.mark.spec("CLP-04-008")
def test_replica_refuses_entry_whose_hash_does_not_match_content(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_obj: VulnerabilityCase,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An entry that extends the tail but fails its own hash is refused (#3744).

    No effect, no store, and no ``Reject(CaseLedgerEntry)``: a replay would
    resend the same entry, so the refusal is logged instead.
    """
    entry = _tampered(_make_entry(0, case_obj.genesis_hash))
    event = _make_event(entry, actor_id=case_actor.id_)
    sync_port = MagicMock(spec=SyncActivityPort)

    with caplog.at_level("ERROR"):
        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=sync_port,
        )

    assert result.status == Status.FAILURE
    assert datalayer.read(entry.id_) is None
    sync_port.send_reject_log_entry.assert_not_called()
    assert any(
        r.levelname == "ERROR" and "entry_hash" in r.getMessage()
        for r in caplog.records
    )


@pytest.mark.spec("SYNC-03-012")
@pytest.mark.spec("SYNC-03-006")
def test_replica_does_not_buffer_forward_gap_entry_with_bad_hash(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_obj: VulnerabilityCase,
) -> None:
    """A tampered entry ahead of the tail is refused, not held for later."""
    entry = _tampered(_make_entry(2))
    event = _make_event(entry, actor_id=case_actor.id_)

    result = run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.status == Status.FAILURE
    assert held_ledger_announces(datalayer, CASE_ID) == []
    assert datalayer.read(entry.id_) is None


ACTIVE_EMBARGO_ID = f"{CASE_ID}/embargo_events/active"


def _make_termination_entry(
    log_index: int, prev_hash: str = _ZERO_HASH
) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/log-{log_index}",
            semantic_type="terminate_embargo_on_case",
            payload_snapshot={
                "id": f"https://example.org/activities/log-{log_index}",
                "type": "Update",
                "log_index": log_index,
                "object": {
                    "id": ACTIVE_EMBARGO_ID,
                    "type": "EmbargoEvent",
                    "status": "TERMINATED",
                    "termination": {"cause": {"kind": "OTHER"}},
                },
            },
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


def _make_case_with_em_active(
    datalayer: SqliteDataLayer,
) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Test Case",
        attributed_to=OWNER_ACTOR_ID,
    )
    activate(case, ACTIVE_EMBARGO_ID)
    datalayer.create(case)
    return case


class TestAddLogEntryAppliesEmbargoTeardown:
    """Participant receiving a termination entry must reach EM.EXITED."""

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("SYNC-12-002")
    def test_participant_reaches_em_exited_on_termination_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """BT applies EM.EXITED when entry has terminate_embargo_on_case."""
        case = _make_case_with_em_active(datalayer)
        entry = _make_termination_entry(0, case.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.current_status.em.state == EM.EXITED

    @pytest.mark.spec("SYNC-12-003")
    def test_already_stored_entry_early_exits_successfully(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """Already-stored entry exits early without re-applying effects (SYNC-12-003)."""
        case = make(
            VulnerabilityCase,
            id_=CASE_ID,
            name="Test Case",
            attributed_to=OWNER_ACTOR_ID,
        )
        # effect already applied
        activate(case, ACTIVE_EMBARGO_ID)
        terminate(case)
        datalayer.create(case)
        entry = _make_termination_entry(0)
        datalayer.save(
            entry
        )  # pre-store to trigger CheckLogEntryAlreadyStored
        event = _make_event(entry, actor_id=case_actor.id_)

        tree = create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        )
        apply_node = _find_node_by_name(tree, "ApplyEmbargoTeardownFromLedger")
        assert apply_node is not None
        call_count = 0
        real_update = apply_node.update

        def tracking_update() -> Status:
            nonlocal call_count
            call_count += 1
            return cast(Status, real_update())

        apply_node.update = tracking_update

        result = run_tree(
            bridge,
            tree=tree,
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        assert call_count == 0, (
            "ApplyEmbargoTeardown must NOT run on already-stored entry"
        )

    @pytest.mark.spec("SYNC-12-003")
    def test_em_exited_is_idempotent(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """Running BT when case is already EM.EXITED must succeed silently."""
        case = make(
            VulnerabilityCase,
            id_=CASE_ID,
            name="Test Case",
            attributed_to=OWNER_ACTOR_ID,
        )
        activate(case, ACTIVE_EMBARGO_ID)
        terminate(case)
        datalayer.create(case)
        entry = _make_termination_entry(0, case.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.current_status.em.state == EM.EXITED


NOTE_ID = "https://example.org/notes/test-note-1"


def _make_relayed_invite_entry(
    log_index: int, prev_hash: str = _ZERO_HASH
) -> CaseLedgerEntry:
    """Entry the CASE_MANAGER commits for a relayed ``Invite(EmbargoEvent)``.

    The relayed Invite carries the manager's RSVP deadline as ``endTime``
    (CM-28-012); the replica apply node records it on the invitee (CM-28-023).
    """
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/invite-{log_index}",
            semantic_type="invite_to_embargo_on_case",
            payload_snapshot={
                "type": "Invite",
                "id": f"https://example.org/activities/invite-{log_index}",
                "actor": CASE_ACTOR_ACTOR_ID,
                "attributedTo": OWNER_ACTOR_ID,
                "to": [PARTICIPANT_ACTOR_ID],
                "context": CASE_ID,
                "published": "2026-09-30T12:00:00+00:00",
                "endTime": "2026-10-07T12:00:00+00:00",
                "object": {
                    "type": "EmbargoEvent",
                    "published": "2026-01-01T00:00:00+00:00",
                    "id": f"{CASE_ID}/embargo_events/e1",
                    "context": CASE_ID,
                    "endTime": "2026-11-14T12:00:00+00:00",
                },
            },
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


_ENTRY_EMBARGO_ID = f"{CASE_ID}/embargo_events/e1"


def _make_consent_row_entry(
    log_index: int, prev_hash: str, row: EmbargoConsent
) -> CaseLedgerEntry:
    """The CASE_MANAGER's ``Update(EmbargoConsent)`` carrying *row* in full."""
    activity_id = f"https://example.org/activities/consent-{log_index}"
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=activity_id,
            semantic_type=UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
            payload_snapshot={
                "type": "Update",
                "published": "2026-01-01T00:00:00+00:00",
                "id": activity_id,
                "actor": CASE_ACTOR_ACTOR_ID,
                "context": CASE_ID,
                "object": row.model_dump(
                    mode="json", by_alias=True, exclude_none=True
                ),
            },
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


def _seed_invited_participant(
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    consent: EmbargoConsentState | None,
) -> str:
    """Give the replica a participant record for this store's actor.

    The embargo the ledger entries name is an open proposal, as the replica
    holds it once the proposal's entry has replayed.  *consent* is the state of
    the participant's row for it, or ``None`` for a participant never asked
    about it (``UNINVITED``, ADR-0122).
    """
    propose(case_obj, _ENTRY_EMBARGO_ID)
    participant = make(
        CaseParticipant,
        attributed_to=PARTICIPANT_ACTOR_ID,
        context=CASE_ID,
        embargo_consents=(
            []
            if consent is None
            else [EmbargoConsent(embargo_id=_ENTRY_EMBARGO_ID, state=consent)]
        ),
    )
    case_obj.add_participant(participant)
    datalayer.create(participant)
    datalayer.save(case_obj)
    write_consent_rows(datalayer, case_obj)
    return participant.id_


class TestAddLogEntryAppliesEmbargoInviteRelay:
    """Replicas learn the RSVP deadline and an expiry from the ledger, never
    by computing either themselves (CM-28-013, CM-28-014; ADR-0113)."""

    @pytest.mark.spec("CM-28-023")
    @pytest.mark.spec("EP-09-007")
    def test_replica_records_invitee_deadline_from_relayed_invite_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_obj: VulnerabilityCase,
    ) -> None:
        """The invitee's deadline appears in the replica after replay.

        The relayed Invite is followed by the CASE_MANAGER's
        ``Update(EmbargoConsent)`` carrying the invitee's row, deadline
        included, which the replica copies (ADR-0124).
        """
        _seed_case_manager(datalayer, case_obj)
        participant_id = _seed_invited_participant(datalayer, case_obj, None)
        invite = _make_relayed_invite_entry(0, case_obj.genesis_hash)
        row_entry = _make_consent_row_entry(
            1,
            invite.entry_hash,
            EmbargoConsent(
                embargo_id=_ENTRY_EMBARGO_ID,
                state=EmbargoConsentState.INVITED,
                rsvp_deadline=datetime(2026, 10, 7, 12, tzinfo=UTC),
                attributed_to=PARTICIPANT_ACTOR_ID,
            ),
        )

        for entry in (invite, row_entry):
            result = run_tree(
                bridge,
                tree=create_add_log_entry_tree(
                    sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
                ),
                actor_id=PARTICIPANT_ACTOR_ID,
                activity=_make_event(entry, actor_id=CASE_ACTOR_ACTOR_ID),
                sync_port=MagicMock(spec=SyncActivityPort),
            )
            assert result.status == Status.SUCCESS, result.feedback_message

        updated = datalayer.read(participant_id)
        assert isinstance(updated, CaseParticipant)
        assert updated.rsvp_deadline_for(_ENTRY_EMBARGO_ID) is not None
        assert (
            updated.consent_for(_ENTRY_EMBARGO_ID)
            is EmbargoConsentState.INVITED
        )

    @pytest.mark.spec("CM-28-014", "CM-28-030")
    def test_replica_reads_expired_from_expiry_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """A replica learns an expiry from the entry and never computes one.

        The expiry is the CASE_MANAGER's ``Update(EmbargoConsent)`` carrying
        the ``TIMED_OUT`` row, the one entry that records it (ADR-0140).
        """
        participant_id = _seed_invited_participant(
            datalayer, case_obj, EmbargoConsentState.INVITED
        )

        def _announce(announced: CaseLedgerEntry) -> None:
            result = run_tree(
                bridge,
                tree=create_add_log_entry_tree(
                    sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
                ),
                actor_id=PARTICIPANT_ACTOR_ID,
                activity=_make_event(announced, actor_id=case_actor.id_),
                sync_port=MagicMock(spec=SyncActivityPort),
            )
            assert result.status == Status.SUCCESS, result.feedback_message

        def _state() -> EmbargoConsentState:
            updated = datalayer.read(participant_id)
            assert isinstance(updated, CaseParticipant)
            return updated.consent_for(_ENTRY_EMBARGO_ID)

        assert _state() is EmbargoConsentState.INVITED
        # The CASE_MANAGER builds and signs the entry in its own store
        # (SIG-05-004); the participant's replica only receives it.
        manager_dl = SqliteDataLayer(
            "sqlite:///:memory:", actor_id=case_actor.id_
        )
        _, blob = TriggerActivityAdapter(
            manager_dl
        ).record_embargo_consent_updated(
            row=EmbargoConsent(
                embargo_id=_ENTRY_EMBARGO_ID,
                state=EmbargoConsentState.TIMED_OUT,
                attributed_to=PARTICIPANT_ACTOR_ID,
            ),
            case_id=CASE_ID,
            actor=case_actor.id_,
            cause_id="invite-expired:https://example.org/activities/invite-0",
            in_reply_to=None,
            at=authored_at(),
        )
        _announce(
            _to_persistable_entry(
                HashChainLedgerRecord(
                    case_id=CASE_ID,
                    log_index=0,
                    object_id=json.loads(blob)["id"],
                    semantic_type=UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
                    payload_snapshot={
                        "id": json.loads(blob)["id"],
                        **json.loads(blob),
                    },
                    prev_log_hash=case_obj.genesis_hash,
                    received_at=ACT_AT,
                )
            )
        )
        assert _state() is EmbargoConsentState.TIMED_OUT


def _make_add_note_entry(
    log_index: int, prev_hash: str = _ZERO_HASH
) -> CaseLedgerEntry:
    """Create a ledger entry with semantic_type='add_note_to_case'."""
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/add-note-{log_index}",
            semantic_type="add_note_to_case",
            payload_snapshot={
                "id": f"https://example.org/activities/add-note-{log_index}",
                "object": NOTE_ID,
            },
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


class TestAddLogEntryAppliesNoteAttachment:
    """Participant receiving add_note_to_case ledger entry attaches note."""

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("SYNC-02-001")
    def test_participant_attaches_note_on_add_note_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """BT attaches note ID to case replica when entry is add_note_to_case.

        A non-CaseActor participant must learn about note additions exclusively
        via Add(CaseLedgerEntry) fan-out (SYNC-02-001, SYNC-02-003, ADR-0022).
        """
        entry = _make_add_note_entry(0, case_obj.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert NOTE_ID in updated.notes

    @pytest.mark.spec("SYNC-12-003")
    def test_note_attachment_is_idempotent(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """Running BT twice with same note entry attaches note exactly once."""
        case_obj.notes.append(NOTE_ID)
        datalayer.save(case_obj)

        entry = _make_add_note_entry(0, case_obj.genesis_hash)
        # Pre-store entry so second run takes the already-stored path.
        datalayer.save(entry)
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.notes.count(NOTE_ID) == 1

    def test_note_not_attached_for_non_note_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """NoteEffects Selector short-circuits for unrelated semantic types."""
        entry = _make_entry(
            0, case_obj.genesis_hash
        )  # semantic_type="test_event"
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.notes == []


class TestAddLogEntryAppliesNoteRemoval:
    """A replica receiving remove_note_from_case detaches the note (RSH-08-004)."""

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("RSH-08-004")
    def test_participant_detaches_note_on_remove_note_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        case_obj.notes.append(NOTE_ID)
        datalayer.save(case_obj)
        entry = _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=CASE_ID,
                log_index=0,
                object_id="https://example.org/activities/remove-note-0",
                semantic_type="remove_note_from_case",
                payload_snapshot={
                    "id": "https://example.org/activities/remove-note-0",
                    "object": NOTE_ID,
                },
                prev_log_hash=case_obj.genesis_hash,
                received_at=ACT_AT,
            )
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert NOTE_ID not in updated.notes


class TestAddLogEntryAppliesReportAddition:
    """A replica receiving add_report_to_case lists the report (RSH-08-004)."""

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("RSH-08-004")
    def test_participant_lists_report_on_add_report_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """An entry with no offer still converges the report list."""
        report_id = "https://example.org/reports/added-later"
        entry = _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=CASE_ID,
                log_index=0,
                object_id="https://example.org/activities/add-report-0",
                semantic_type="add_report_to_case",
                payload_snapshot={
                    "id": "https://example.org/activities/add-report-0",
                    "object": report_id,
                },
                prev_log_hash=case_obj.genesis_hash,
                received_at=ACT_AT,
            )
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert list(updated.vulnerability_reports) == [report_id]


PARTICIPANT_STATUS_ID = "https://example.org/statuses/status-1"
PARTICIPANT_ID = "https://example.org/participants/reporter-participant"


def _make_participant_status_entry(
    log_index: int, prev_hash: str = _ZERO_HASH
) -> CaseLedgerEntry:
    """Create a ledger entry with semantic_type='add_participant_status_to_participant'."""
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/status-{log_index}",
            semantic_type="add_participant_status_to_participant",
            payload_snapshot={
                "id": f"https://example.org/activities/status-{log_index}",
                "object": {
                    "id": PARTICIPANT_STATUS_ID,
                    "type": "ParticipantStatus",
                    "published": "2026-01-01T00:00:00+00:00",
                    "name": "test_status",
                    "context": CASE_ID,
                },
                # The participant's status history (ADR-0204).
                "target": f"{PARTICIPANT_ID}/statuses",
                "context": CASE_ID,
            },
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


class TestAddLogEntryAppliesParticipantStatus:
    """Participant receiving add_participant_status_to_participant ledger entry updates
    participant."""

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("SYNC-12-002")
    def test_participant_status_applied_on_matching_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """BT applies participant status when entry has add_participant_status_to_participant."""
        from vultron.core.models.case_participant import CaseParticipant

        participant = make(
            CaseParticipant,
            id_=PARTICIPANT_ID,
            attributed_to=PARTICIPANT_ACTOR_ID,
            context=CASE_ID,
        )
        datalayer.create(participant)

        entry = _make_participant_status_entry(0, case_obj.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(PARTICIPANT_ID)
        assert isinstance(updated, CaseParticipant)
        status_ids = [
            getattr(s, "id_", s) for s in updated.participant_statuses
        ]
        assert PARTICIPANT_STATUS_ID in status_ids

    def test_participant_status_not_applied_for_other_semantic_types(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """ParticipantStatusEffects Selector short-circuits for unrelated semantic types."""
        entry = _make_entry(
            0, case_obj.genesis_hash
        )  # semantic_type="test_event"
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS


INVITEE_ACTOR_ID = "https://example.org/actors/vendor2"
INVITEE_RECORD_ID = f"{CASE_ID}/participants/vendor2"
_CREATED_AT = datetime(2026, 10, 9, 12, 0, 0, tzinfo=UTC)
_REPLIED_AT = datetime(2026, 10, 9, 13, 0, 0, tzinfo=UTC)


def _invitee_record() -> CaseParticipant:
    """The inert record as the CASE_MANAGER stored it, ids and times fixed."""
    status = make(
        ParticipantStatus,
        id_=f"{CASE_ID}/statuses/birth",
        context=CASE_ID,
        attributed_to=INVITEE_ACTOR_ID,
        rm=RmDimension(state=RM.RECEIVED),
        vf=VfDimension(state=CS_vf.vf),
        cvd_role=[CVDRole.VENDOR],
        published=_CREATED_AT,
        updated=_CREATED_AT,
    )
    record = make(
        CaseParticipant,
        id_=INVITEE_RECORD_ID,
        attributed_to=INVITEE_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.VENDOR],
        participant_statuses=[status],
        joined=False,
        published=_CREATED_AT,
        updated=_CREATED_AT,
    )
    record.embargo_consents = [
        EmbargoConsent(
            embargo_id=ACTIVE_EMBARGO_ID,
            state=EmbargoConsentState.INVITED,
        )
    ]
    return record


def _add_participant_entry(
    record: CaseParticipant,
    log_index: int,
    prev_hash: str,
    carried_actor: str | None = None,
    target: str | None = CASE_ID,
) -> CaseLedgerEntry:
    """The CASE_MANAGER's ``add_case_participant_to_case`` entry carrying *record*.

    *carried_actor* replaces the record's ``attributedTo`` in the snapshot,
    for a writer that spelled it differently from the record.  *target*
    replaces the snapshot's ``target``; ``None`` drops it.
    """
    snapshot = json.loads(
        dump_outbound_body(
            add_participant_to_case_activity(
                record,
                target=CASE_ID,
                actor="https://example.org/actors/manager",
                context=CASE_ID,
                at=authored_at(),
            )
        )
    )
    if carried_actor is not None:
        snapshot["object"]["attributedTo"] = carried_actor
    if target is None:
        del snapshot["target"]
    else:
        snapshot["target"] = target
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=record.id_,
            semantic_type=ADD_CASE_PARTICIPANT_TO_CASE_SEMANTIC_TYPE,
            payload_snapshot={"id": record.id_, **snapshot},
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


def _reply_entry(
    semantic_type: str,
    activity_type: str,
    log_index: int,
    prev_hash: str,
    published: datetime | None = _REPLIED_AT,
    actor: str = INVITEE_ACTOR_ID,
) -> CaseLedgerEntry:
    """The entry for the invitee's own reply message: its actor, the stub
    Invite it answers, and its ``published``, verbatim."""
    snapshot: dict[str, object] = {
        "type": activity_type,
        "id": f"urn:uuid:reply-{log_index}",
        "actor": actor,
        "object": {
            "type": "Invite",
            "published": "2026-01-01T00:00:00+00:00",
            "id": "https://example.org/invites/1",
            "object": {
                "type": "VulnerabilityCase",
                "id": CASE_ID,
                "preview": {
                    "type": "CasePreview",
                    "attributedTo": "https://example.org/actors/vendor",
                    "id": "https://example.org/previews/1",
                    "summary": "A case to join",
                },
            },
            "target": {"type": "Organization", "id": INVITEE_ACTOR_ID},
        },
        "context": CASE_ID,
    }
    if published is not None:
        snapshot["published"] = published.isoformat()
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"urn:uuid:reply-{log_index}",
            semantic_type=semantic_type,
            payload_snapshot={"id": f"urn:uuid:reply-{log_index}", **snapshot},
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


def _accept_entry(log_index: int, prev_hash: str) -> CaseLedgerEntry:
    return _reply_entry(
        "accept_invite_actor_to_case", "Accept", log_index, prev_hash
    )


def _reject_entry(log_index: int, prev_hash: str) -> CaseLedgerEntry:
    return _reply_entry(
        "reject_invite_actor_to_case", "Reject", log_index, prev_hash
    )


class TestAddLogEntryAppliesStubPath:
    """A replica applies the stub path's entries: the CASE_MANAGER's creation
    entry stores the record, and the invitee's own Accept and Reject messages
    are the entries for their effects (ADR-0114)."""

    def _announce(
        self,
        bridge: BTBridge,
        case_actor: VultronService,
        entry: CaseLedgerEntry,
    ) -> BTExecutionResult:
        return run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=_make_event(entry, actor_id=case_actor.id_),
            sync_port=MagicMock(spec=SyncActivityPort),
        )

    def _held(self, datalayer: SqliteDataLayer) -> CaseParticipant:
        case = datalayer.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        record = datalayer.read(case.actor_participant_index[INVITEE_ACTOR_ID])
        assert isinstance(record, CaseParticipant)
        return record

    def _embargoed_case(
        self, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
    ) -> None:
        activate(case_obj, ACTIVE_EMBARGO_ID)
        datalayer.save(case_obj)

    def _seat(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> CaseLedgerEntry:
        create = _add_participant_entry(
            _invitee_record(), 0, case_obj.genesis_hash
        )
        assert self._announce(bridge, case_actor, create).status == (
            Status.SUCCESS
        )
        return create

    @pytest.mark.spec("CM-11-025")
    @pytest.mark.spec("SYNC-12-001")
    def test_add_entry_stores_the_record_exactly_as_carried(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        sent = _invitee_record()
        entry = _add_participant_entry(sent, 0, case_obj.genesis_hash)

        assert (
            self._announce(bridge, case_actor, entry).status == Status.SUCCESS
        )

        held = self._held(datalayer)
        assert held.model_dump(mode="json") == sent.model_dump(mode="json")

    @pytest.mark.spec("CM-11-025", "CM-23-044", "VAM-06-004")
    def test_add_entry_seats_the_record_in_the_case_its_target_names(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """The record joins the participant list of the ``target`` case."""
        sent = _invitee_record()
        entry = _add_participant_entry(sent, 0, case_obj.genesis_hash)
        assert entry.payload_snapshot["type"] == "Add"
        assert entry.payload_snapshot["target"] == CASE_ID

        assert (
            self._announce(bridge, case_actor, entry).status == Status.SUCCESS
        )

        case = datalayer.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.actor_participant_index[INVITEE_ACTOR_ID] == sent.id_
        assert sent.id_ in {
            str(getattr(p, "id_", p)) for p in case.case_participants
        }

    @pytest.mark.spec("CM-11-025", "CM-23-044", "CLP-07-007", "SYNC-12-004")
    @pytest.mark.parametrize(
        ("target", "reason"),
        [
            (None, "names no case in 'target'"),
            (
                "https://example.org/cases/another",
                "adds the record to 'https://example.org/cases/another',"
                " not to its own case",
            ),
        ],
        ids=["no-target", "another-case"],
    )
    def test_add_entry_naming_no_case_or_another_case_seats_nothing(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
        caplog: pytest.LogCaptureFixture,
        target: str | None,
        reason: str,
    ) -> None:
        """The replica does not infer the list from the verb or ``context``."""
        sent = _invitee_record()
        entry = _add_participant_entry(
            sent, 0, case_obj.genesis_hash, target=target
        )

        with caplog.at_level("ERROR"):
            result = self._announce(bridge, case_actor, entry)

        assert result.status != Status.SUCCESS
        assert any(
            "ApplyAddCaseParticipantToCase" in r.name and reason in r.message
            for r in caplog.records
        ), [r.message for r in caplog.records]
        case = datalayer.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert INVITEE_ACTOR_ID not in case.actor_participant_index
        assert datalayer.read(sent.id_) is None
        # A failed effect keeps the entry out of the local ledger (SYNC-12-004).
        assert datalayer.list_objects("CaseLedgerEntry") == []

    @pytest.mark.spec("OID-01-006")
    @pytest.mark.spec("SYNC-12-001")
    def test_a_slash_spelled_carried_record_is_stored_canonical(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """The entry keeps its writer's spelling of the record's actor
        (OID-01-008); the replica stores the canonical one, which
        ``attributed_to``'s type requires, instead of refusing the entry
        the CASE_MANAGER admitted (#5919)."""
        entry = _add_participant_entry(
            _invitee_record(),
            0,
            case_obj.genesis_hash,
            carried_actor=f"{INVITEE_ACTOR_ID}/",
        )
        assert entry.payload_snapshot["object"]["attributedTo"] == (
            f"{INVITEE_ACTOR_ID}/"
        )

        result = self._announce(bridge, case_actor, entry)

        assert result.status == Status.SUCCESS, result.feedback_message
        assert self._held(datalayer).attributed_to == INVITEE_ACTOR_ID
        case = datalayer.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert INVITEE_RECORD_ID in {str(p) for p in case.case_participants}

    @pytest.mark.spec("CM-31-037")
    def test_the_accept_entry_signs_consent_and_marks_joined(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        self._embargoed_case(datalayer, case_obj)
        create = self._seat(bridge, datalayer, case_actor, case_obj)
        accept = _accept_entry(1, create.entry_hash)

        assert (
            self._announce(bridge, case_actor, accept).status == Status.SUCCESS
        )

        held = self._held(datalayer)
        assert held.joined is True
        assert held.consent_for(ACTIVE_EMBARGO_ID) == (
            EmbargoConsentState.AGREED
        )
        # The time is the Accept's own, as received; no clock is read.
        assert held.updated == _REPLIED_AT
        # VF is vendor-only and is not the Accept's to write: its status is
        # its own entry.
        assert [s.vf.state for s in held.participant_statuses if s.vf] == [
            CS_vf.vf
        ]

    @pytest.mark.spec("OID-01-006")
    @pytest.mark.spec("CM-31-012")
    def test_a_slash_spelled_accept_reaches_the_canonical_record(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """The Accept's snapshot keeps the invitee's trailing slash; the
        replica's index names it canonically, and the reply still lands."""
        self._embargoed_case(datalayer, case_obj)
        create = self._seat(bridge, datalayer, case_actor, case_obj)
        accept = _reply_entry(
            "accept_invite_actor_to_case",
            "Accept",
            1,
            create.entry_hash,
            actor=INVITEE_ACTOR_ID + "/",
        )

        assert (
            self._announce(bridge, case_actor, accept).status == Status.SUCCESS
        )

        held = self._held(datalayer)
        assert held.joined is True
        assert held.consent_for(ACTIVE_EMBARGO_ID) == (
            EmbargoConsentState.AGREED
        )

    @pytest.mark.spec("CM-11-027")
    def test_the_reject_entry_declines_the_embargo_in_force(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        self._embargoed_case(datalayer, case_obj)
        create = self._seat(bridge, datalayer, case_actor, case_obj)
        reject = _reject_entry(1, create.entry_hash)

        assert (
            self._announce(bridge, case_actor, reject).status == Status.SUCCESS
        )

        held = self._held(datalayer)
        assert held.consent_for(ACTIVE_EMBARGO_ID) == (
            EmbargoConsentState.DECLINED
        )
        assert held.joined is False
        assert held.updated == _REPLIED_AT

    @pytest.mark.spec("CM-31-039")
    @pytest.mark.parametrize(
        "build_entry", [_accept_entry, _reject_entry], ids=["accept", "reject"]
    )
    def test_a_reply_entry_with_no_record_fails_and_stores_nothing(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
        build_entry: Callable[..., Any],
    ) -> None:
        """No record held: a broken invariant, so the entry is refused."""
        entry = build_entry(0, case_obj.genesis_hash)

        result = self._announce(bridge, case_actor, entry)

        assert result.status == Status.FAILURE
        case = datalayer.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert INVITEE_ACTOR_ID not in case.actor_participant_index
        assert datalayer.read(entry.id_) is None

    @pytest.mark.spec("CLP-15-008")
    def test_an_accept_entry_without_published_fails_and_changes_nothing(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """A time the entry does not carry is never replaced by the clock."""
        self._embargoed_case(datalayer, case_obj)
        create = self._seat(bridge, datalayer, case_actor, case_obj)
        before = self._held(datalayer).model_dump(mode="json")
        accept = _reply_entry(
            "accept_invite_actor_to_case",
            "Accept",
            1,
            create.entry_hash,
            published=None,
        )

        result = self._announce(bridge, case_actor, accept)

        assert result.status == Status.FAILURE
        assert self._held(datalayer).model_dump(mode="json") == before

    @pytest.mark.spec("SYNC-12-003")
    def test_the_same_entries_applied_again_leave_one_identical_record(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        self._embargoed_case(datalayer, case_obj)
        create = self._seat(bridge, datalayer, case_actor, case_obj)
        accept = _accept_entry(1, create.entry_hash)
        assert (
            self._announce(bridge, case_actor, accept).status == Status.SUCCESS
        )
        once = self._held(datalayer).model_dump(mode="json")

        # A replay of the stream: the entries are stored, so each exits early
        # (CheckLedgerEntryAlreadyStored); applying them again is the same.
        for entry in (create, accept):
            assert self._announce(bridge, case_actor, entry).status == (
                Status.SUCCESS
            )

        case = datalayer.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert list(case.actor_participant_index).count(INVITEE_ACTOR_ID) == 1
        assert self._held(datalayer).model_dump(mode="json") == once

    @pytest.mark.spec("SYNC-12-003")
    def test_create_entry_for_a_record_already_held_changes_nothing(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        held = _invitee_record()
        held.joined = True
        datalayer.create(held)
        case_obj.add_participant(held)
        datalayer.save(case_obj)
        before = held.model_dump(mode="json")
        entry = _add_participant_entry(
            _invitee_record(), 0, case_obj.genesis_hash
        )

        assert (
            self._announce(bridge, case_actor, entry).status == Status.SUCCESS
        )

        assert self._held(datalayer).model_dump(mode="json") == before

    @pytest.mark.spec("SYNC-15-002")
    @pytest.mark.spec("CM-31-038")
    def test_a_stale_accept_replayed_over_a_seed_that_is_ahead_changes_nothing(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """A late joiner is seeded, then replays the ledger from genesis.

        The seed already holds the record joined and the consent AGREED and a
        row for a later embargo; applying the old Accept must not move it
        backwards.
        """
        self._embargoed_case(datalayer, case_obj)
        ahead = _invitee_record()
        ahead.joined = True
        later = f"{CASE_ID}/embargo_events/later"
        ahead.embargo_consents = [
            EmbargoConsent(
                embargo_id=ACTIVE_EMBARGO_ID,
                state=EmbargoConsentState.AGREED,
            ),
            EmbargoConsent(
                embargo_id=later,
                state=EmbargoConsentState.AGREED,
            ),
        ]
        ahead.updated = datetime(2026, 10, 9, 15, 0, 0, tzinfo=UTC)
        datalayer.create(ahead)
        stored_case = datalayer.read(CASE_ID)
        assert isinstance(stored_case, VulnerabilityCase)
        stored_case.add_participant(ahead)
        datalayer.save(stored_case)
        before = ahead.model_dump(mode="json")
        stale = _accept_entry(0, stored_case.genesis_hash)

        assert (
            self._announce(bridge, case_actor, stale).status == Status.SUCCESS
        )

        assert self._held(datalayer).model_dump(mode="json") == before

    def test_the_stub_path_slots_do_not_apply_to_other_semantic_types(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        entry = _make_entry(
            0, case_obj.genesis_hash
        )  # semantic_type="test_event"

        assert (
            self._announce(bridge, case_actor, entry).status == Status.SUCCESS
        )
        case = datalayer.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert INVITEE_ACTOR_ID not in case.actor_participant_index


def _find_node_by_name(
    root: py_trees.behaviour.Behaviour, name: str
) -> py_trees.behaviour.Behaviour | None:
    """Depth-first search for a node by its .name attribute."""
    if root.name == name:
        return root
    for child in getattr(root, "children", []):
        found = _find_node_by_name(child, name)
        if found is not None:
            return found
    return None


@pytest.mark.spec("SYNC-12-004")
class TestEffectsFailureBlocksPersist:
    """Apply* FAILURE must prevent PersistReceivedLogEntry from running (SYNC-12-001)."""

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("SYNC-12-002")
    def test_apply_embargo_failure_blocks_persist(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """PersistReceivedLogEntry must NOT run when ApplyEmbargoTeardown returns FAILURE."""
        case = _make_case_with_em_active(datalayer)
        entry = _make_termination_entry(0, case.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        tree = create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        )
        apply_node = _find_node_by_name(tree, "ApplyEmbargoTeardownFromLedger")
        assert apply_node is not None
        apply_node.update = lambda: Status.FAILURE

        result = run_tree(
            bridge,
            tree=tree,
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.FAILURE
        assert datalayer.read(entry.id_) is None

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("SYNC-12-002")
    def test_apply_participant_status_failure_blocks_persist(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """PersistReceivedLogEntry must NOT run when ApplyParticipantStatusFromLedger
        returns FAILURE."""
        entry = _make_participant_status_entry(0, case_obj.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        tree = create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        )
        apply_node = _find_node_by_name(
            tree, "ApplyParticipantStatusFromLedger"
        )
        assert apply_node is not None
        apply_node.update = lambda: Status.FAILURE

        result = run_tree(
            bridge,
            tree=tree,
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.FAILURE
        assert datalayer.read(entry.id_) is None

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("SYNC-12-002")
    def test_apply_note_failure_blocks_persist(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """PersistReceivedLogEntry must NOT run when ApplyNoteFromLedger returns FAILURE."""
        entry = _make_add_note_entry(0, case_obj.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        tree = create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        )
        apply_node = _find_node_by_name(tree, "ApplyNoteFromLedger")
        assert apply_node is not None
        apply_node.update = lambda: Status.FAILURE

        result = run_tree(
            bridge,
            tree=tree,
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.FAILURE
        assert datalayer.read(entry.id_) is None

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("SYNC-12-002")
    def test_apply_invite_accept_failure_blocks_persist(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """PersistReceivedLogEntry must NOT run when the Accept apply FAILS."""
        entry = _accept_entry(0, case_obj.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        tree = create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        )
        apply_node = _find_node_by_name(tree, "ApplyInviteAcceptFromLedger")
        assert apply_node is not None
        apply_node.update = lambda: Status.FAILURE

        result = run_tree(
            bridge,
            tree=tree,
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.FAILURE
        assert datalayer.read(entry.id_) is None


# ---------------------------------------------------------------------------
# A close_case ledger entry changes no RM state on a replica (CM-23-024)
# ---------------------------------------------------------------------------

DEPARTING_ACTOR_ID = "https://example.org/actors/departing"
DEPARTING_PARTICIPANT_ID = "https://example.org/participants/departing"


def _make_close_case_entry(
    log_index: int, prev_hash: str = _ZERO_HASH
) -> CaseLedgerEntry:
    """Build a close_case ledger entry with payload_snapshot carrying actor."""
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/leave-{log_index}",
            semantic_type="close_case",
            payload_snapshot={
                "id": f"https://example.org/activities/leave-{log_index}",
                "actor": DEPARTING_ACTOR_ID,
            },
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


def _make_case_with_departing_participant(
    datalayer: SqliteDataLayer,
) -> VulnerabilityCase:
    """Seed CASE_ID with a departing participant so the apply node can find them."""
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    participant = make(
        CaseParticipant,
        id_=DEPARTING_PARTICIPANT_ID,
        attributed_to=DEPARTING_ACTOR_ID,
        context=CASE_ID,
    )
    datalayer.create(participant)
    case.actor_participant_index[DEPARTING_ACTOR_ID] = DEPARTING_PARTICIPANT_ID
    datalayer.save(case)
    return case


class TestAddLogEntryCloseCaseChangesNoRmState:
    """A close_case entry is stored; the leaver's RM moves arrive as status entries."""

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("CM-23-024")
    def test_close_case_entry_alone_changes_no_rm_state(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """Applying close_case persists the entry and writes no status.

        The CASE_MANAGER commits one status entry per RM step after the
        close_case entry, and only those move the leaver on a replica; a
        replica never works out a closure path from its own state (#4091).
        """
        case_obj = _make_case_with_departing_participant(datalayer)
        before = datalayer.read(DEPARTING_PARTICIPANT_ID)
        assert isinstance(before, CaseParticipant)
        entry = _make_close_case_entry(0, case_obj.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        assert datalayer.read(entry.id_) is not None, (
            "the close_case entry is still persisted (SYNC-12-002)"
        )
        updated = datalayer.read(DEPARTING_PARTICIPANT_ID)
        assert isinstance(updated, CaseParticipant)
        assert updated.participant_statuses == before.participant_statuses, (
            "close_case must write no ParticipantStatus on a replica"
            f" (CM-23-024); got {updated.participant_statuses}"
        )

    @pytest.mark.spec("SYNC-12-003")
    def test_close_case_apply_is_idempotent(
        self, datalayer: SqliteDataLayer
    ) -> None:
        """The CASE_MANAGER's Leave advance, run twice, writes RM.CLOSED once.

        Runs the advance node alone, so this checks the node's own
        idempotency guard; the second run reports no step to record.
        """
        from vultron.core.behaviors.case.nodes.leave import (
            AdvanceParticipantToRMClosedNode,
        )

        _make_case_with_departing_participant(datalayer)

        def _run_advance() -> list[str]:
            steps: list[str] = []
            node = AdvanceParticipantToRMClosedNode(
                leaving_actor_id=DEPARTING_ACTOR_ID,
                case_id=CASE_ID,
                closure_steps=steps,
            )
            result = run_tree(
                BTBridge(datalayer=datalayer),
                tree=node,
                actor_id=datalayer.actor_id,
            )
            assert result.status == Status.SUCCESS
            return steps

        assert _run_advance(), "the first run writes the closure"
        assert _run_advance() == [], "the second run writes no step"

        updated = datalayer.read(DEPARTING_PARTICIPANT_ID)
        assert isinstance(updated, CaseParticipant)
        closed_count = sum(
            1
            for ps in updated.participant_statuses
            if hasattr(ps, "rm")
            and ps.rm is not None
            and ps.rm.state == RM.CLOSED
        )
        assert closed_count == 1, (
            f"Expected exactly 1 RM.CLOSED ParticipantStatus;"
            f" found {closed_count}"
        )


NEW_OWNER_ID = "https://example.org/actors/new-owner"


def _make_ownership_transfer_entry(
    log_index: int, new_owner_id: str | None, prev_hash: str = _ZERO_HASH
) -> CaseLedgerEntry:
    """The CASE_MANAGER's ``update_case_owner`` entry, carrying the case.

    *new_owner_id* ``None`` leaves ``attributedTo`` out of the carried case.
    """
    carried: dict[str, str] = {"id": CASE_ID, "type": "VulnerabilityCase"}
    if new_owner_id is not None:
        carried["attributedTo"] = new_owner_id
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/ownership-{log_index}",
            semantic_type=UPDATE_CASE_OWNER_SEMANTIC_TYPE,
            payload_snapshot={
                "id": f"https://example.org/activities/ownership-{log_index}",
                "type": "Update",
                "published": "2026-01-01T00:00:00+00:00",
                "actor": OWNER_ACTOR_ID,
                "object": carried,
            },
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


class TestAddLogEntryAppliesOwnershipTransfer:
    """A participant copies the new owner from the ``update_case_owner`` entry."""

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("SYNC-12-002")
    def test_participant_updates_attributed_to_on_ownership_transfer(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """BT copies attributed_to onto the replica from an update_case_owner entry."""
        entry = _make_ownership_transfer_entry(
            0, NEW_OWNER_ID, case_obj.genesis_hash
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.attributed_to == NEW_OWNER_ID

    @pytest.mark.spec("OID-01-006")
    def test_a_slash_spelled_new_owner_is_copied_canonical(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """The entry keeps its writer's spelling; the replica stores the
        canonical one, which ``attributed_to``'s type requires (#5919)."""
        entry = _make_ownership_transfer_entry(
            0, f"{NEW_OWNER_ID}/", case_obj.genesis_hash
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.attributed_to == NEW_OWNER_ID

    @pytest.mark.spec("SYNC-12-003")
    def test_ownership_transfer_is_idempotent(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        """Running BT when case already has correct owner must succeed silently."""
        case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=NEW_OWNER_ID)
        datalayer.save(case)
        entry = _make_ownership_transfer_entry(
            0, NEW_OWNER_ID, case.genesis_hash
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.attributed_to == NEW_OWNER_ID

    def test_ownership_transfer_not_applied_for_unrelated_event(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """OwnershipTransferEffects Selector short-circuits for unrelated semantic types."""
        entry = _make_entry(
            0, case_obj.genesis_hash
        )  # semantic_type="test_event"
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.attributed_to == OWNER_ACTOR_ID

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("CM-23-016")
    def test_an_entry_carrying_no_owner_fails_and_is_not_persisted(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """No owner to copy: the replica computes none, and stores no entry."""
        entry = _make_ownership_transfer_entry(0, None, case_obj.genesis_hash)
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.FAILURE
        assert datalayer.read(entry.id_) is None
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.attributed_to == OWNER_ACTOR_ID


def _run_announce(
    bridge: BTBridge, case_actor: VultronService, entry: CaseLedgerEntry
) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=_make_event(entry, actor_id=case_actor.id_),
        sync_port=MagicMock(spec=SyncActivityPort),
    )


class TestAddLogEntryAppliesParticipantUpdate:
    """A participant stores the record an ``update_case_participant`` carries.

    The CASE_MANAGER commits one per participant record an ownership transfer
    changes (CLP-07-013); a replica copies it and derives nothing (CM-23-016).
    """

    _HELD_ID = "https://example.org/participants/new-owner"

    def _held(
        self, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
    ) -> CaseParticipant:
        participant = make(
            CaseParticipant,
            id_=self._HELD_ID,
            attributed_to=NEW_OWNER_ID,
            context=CASE_ID,
            case_roles=[CVDRole.COORDINATOR],
        )
        datalayer.create(participant)
        case_obj.add_participant(participant)
        datalayer.save(case_obj)
        return participant

    def _entry(
        self, case_obj: VulnerabilityCase, record: CaseParticipant
    ) -> CaseLedgerEntry:
        return _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=CASE_ID,
                log_index=0,
                object_id="https://example.org/activities/participant-update",
                semantic_type=UPDATE_CASE_PARTICIPANT_SEMANTIC_TYPE,
                payload_snapshot={
                    "id": "https://example.org/activities/participant-update",
                    "type": "Update",
                    "published": "2026-01-01T00:00:00+00:00",
                    "actor": OWNER_ACTOR_ID,
                    "object": record.model_dump(mode="json", by_alias=True),
                },
                prev_log_hash=case_obj.genesis_hash,
                received_at=ACT_AT,
            )
        )

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("CM-21-002")
    def test_the_carried_record_replaces_the_held_one(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        held = self._held(datalayer, case_obj)
        carried = held.model_copy(deep=True)
        carried.add_role(CVDRole.CASE_OWNER)

        result = _run_announce(
            bridge, case_actor, self._entry(case_obj, carried)
        )

        assert result.status == Status.SUCCESS
        stored = datalayer.read(self._HELD_ID)
        assert isinstance(stored, CaseParticipant)
        assert stored.model_dump() == carried.model_dump()

    @pytest.mark.spec("CM-23-016")
    def test_a_record_the_replica_does_not_hold_is_not_created(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """An update seats no one: the roster entry that seats it does."""
        stranger = make(
            CaseParticipant,
            id_="https://example.org/participants/stranger",
            attributed_to="https://example.org/actors/stranger",
            context=CASE_ID,
            case_roles=[CVDRole.CASE_OWNER],
        )

        result = _run_announce(
            bridge, case_actor, self._entry(case_obj, stranger)
        )

        assert result.status == Status.SUCCESS
        assert datalayer.read(stranger.id_) is None

    @pytest.mark.spec("CM-23-016")
    def test_a_record_under_another_id_is_left_alone(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """The replica indexes the actor under another record: nothing stored."""
        held = self._held(datalayer, case_obj)
        carried = held.model_copy(
            deep=True,
            update={"id_": "https://example.org/participants/other-id"},
        )
        carried.add_role(CVDRole.CASE_OWNER)

        result = _run_announce(
            bridge, case_actor, self._entry(case_obj, carried)
        )

        assert result.status == Status.SUCCESS
        assert datalayer.read(carried.id_) is None
        stored = datalayer.read(self._HELD_ID)
        assert isinstance(stored, CaseParticipant)
        assert not stored.has_role(CVDRole.CASE_OWNER)

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("CM-21-007")
    def test_the_accept_entry_alone_moves_no_owner(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """The Accept's consequences are entries of their own (#4439)."""
        entry = _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=CASE_ID,
                log_index=0,
                object_id="https://example.org/activities/accept",
                semantic_type="accept_case_ownership_transfer",
                payload_snapshot={
                    "id": "https://example.org/activities/accept",
                    "type": "Accept",
                    "published": "2026-01-01T00:00:00+00:00",
                    "actor": NEW_OWNER_ID,
                },
                prev_log_hash=case_obj.genesis_hash,
                received_at=ACT_AT,
            )
        )

        result = _run_announce(bridge, case_actor, entry)

        assert result.status == Status.SUCCESS
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.attributed_to == OWNER_ACTOR_ID


class TestAddLogEntryOfOwnershipTransferReject:
    """A replica applies no state change from a declined transfer (CM-21-033).

    ``reject_case_ownership_transfer`` is declared ``NO_REPLICA_EFFECT``
    (RSH-08-004): the entry closes the Offer, which every reader learns from
    the ledger itself, and moves no owner or role.
    """

    @pytest.mark.spec("CM-21-012")
    @pytest.mark.spec("RSH-08-004")
    @pytest.mark.spec("CM-21-033")
    def test_reject_entry_is_persisted_and_ownership_unchanged(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
    ) -> None:
        case = make(
            VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID
        )
        roles: dict[str, list[CVDRole]] = {
            OWNER_ACTOR_ID: [CVDRole.CASE_OWNER],
            NEW_OWNER_ID: [],
        }
        for actor_id, case_roles in roles.items():
            participant = make(
                CaseParticipant,
                attributed_to=actor_id,
                context=CASE_ID,
                case_roles=case_roles,
            )
            datalayer.create(participant)
            case.actor_participant_index[actor_id] = participant.id_
            case.case_participants.append(participant.id_)
        datalayer.save(case)
        entry = _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=CASE_ID,
                log_index=0,
                object_id="https://example.org/activities/reject-ownership",
                semantic_type="reject_case_ownership_transfer",
                payload_snapshot={
                    "id": "https://example.org/activities/reject-ownership",
                    "type": "Reject",
                    "published": "2026-01-01T00:00:00+00:00",
                    "actor": NEW_OWNER_ID,
                },
                prev_log_hash=case.genesis_hash,
                received_at=ACT_AT,
            )
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.SUCCESS
        assert [
            e.semantic_type
            for e in datalayer.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
        ] == ["reject_case_ownership_transfer"]
        updated = datalayer.read(CASE_ID)
        assert isinstance(updated, VulnerabilityCase)
        assert isinstance(updated, VulnerabilityCase)
        assert updated.attributed_to == OWNER_ACTOR_ID
        for actor_id, case_roles in roles.items():
            participant = datalayer.read(
                updated.actor_participant_index[actor_id]
            )
            assert isinstance(participant, CaseParticipant)
            assert (CVDRole.CASE_OWNER in participant.case_roles) is (
                CVDRole.CASE_OWNER in case_roles
            )


# ---------------------------------------------------------------------------
# RSH-09-006: Selector(ApplyOrFault) — fault emission and persist blocking
# ---------------------------------------------------------------------------


def _make_participant_status_entry_with_states(
    log_index: int,
    prev_hash: str,
    status_id: str,
    participant_id: str,
    rm_state: str,
    vf_state: str,
) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/status-{log_index}",
            semantic_type="add_participant_status_to_participant",
            payload_snapshot={
                "id": f"https://example.org/activities/status-{log_index}",
                "object": {
                    "id": status_id,
                    "type": "ParticipantStatus",
                    "published": "2026-01-01T00:00:00+00:00",
                    "rmState": rm_state,
                    "vfState": vf_state,
                    "context": CASE_ID,
                },
                # The participant's status history (ADR-0204).
                "target": f"{participant_id}/statuses",
                "context": CASE_ID,
            },
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


class TestAnnounceTreeEmitImpossibleStateFault:
    """Full-tree tests: Selector(ApplyOrFault) emits fault and blocks persist.

    Covers RSH-09-006 (impossible composite state) and ARCH-15-001
    (malformed local participant record) end-to-end through
    ``create_add_log_entry_tree()``.
    """

    @pytest.mark.spec("RSH-09-006")
    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("RSH-09-013")
    def test_impossible_composite_state_emits_fault_and_blocks_persist(
        self,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """Full tree: rm=VALID+vf=VF violates RM↔VF entailment.

        EmitImpossibleStateFaultNode must fire (emit_processing_fault called
        with ImpossibleState class), and PersistReceivedLogEntry must NOT
        store the entry (RSH-09-006, SYNC-12-001).
        """
        from vultron.core.behaviors.bridge import BTBridge
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.fault_classes import (
            VULTRON_FAILURE_STATUS_ASSERTION_REFUSED_IMPOSSIBLE_STATE,
        )
        from vultron.core.ports.trigger_activity import TriggerActivityPort

        trigger_activity = MagicMock(spec=TriggerActivityPort)
        trigger_bridge = BTBridge(
            datalayer=datalayer, trigger_activity=trigger_activity
        )

        participant = make(
            CaseParticipant,
            id_=PARTICIPANT_ID,
            attributed_to=PARTICIPANT_ACTOR_ID,
            context=CASE_ID,
        )
        datalayer.create(participant)
        # The fault goes to the case's CASE_MANAGER, the announcing actor.
        manager = make(
            CaseParticipant,
            id_=f"{CASE_ID}/participants/case-manager",
            attributed_to=case_actor.id_,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        datalayer.create(manager)
        case_obj.actor_participant_index[case_actor.id_] = manager.id_
        case_obj.case_participants.append(manager.id_)
        datalayer.save(case_obj)

        status_id = "https://example.org/statuses/impossible-rm-valid-vf"
        entry = _make_participant_status_entry_with_states(
            log_index=0,
            prev_hash=case_obj.genesis_hash,
            status_id=status_id,
            participant_id=PARTICIPANT_ID,
            rm_state="VALID",
            vf_state="VF",
        )
        event = _make_event(entry, actor_id=case_actor.id_)

        result = run_tree(
            trigger_bridge,
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert result.status == Status.FAILURE
        assert datalayer.read(entry.id_) is None, "entry must not be stored"
        trigger_activity.emit_processing_fault.assert_called_once()
        call_kwargs = trigger_activity.emit_processing_fault.call_args.kwargs
        assert (
            call_kwargs["failure_class"]
            == VULTRON_FAILURE_STATUS_ASSERTION_REFUSED_IMPOSSIBLE_STATE
        )
        assert case_actor.id_ in call_kwargs["to"]

    @pytest.mark.spec("RSH-09-013")
    @pytest.mark.spec("SYNC-16-002")
    def test_the_use_case_queues_the_impossible_state_fault(
        self,
        datalayer: SqliteDataLayer,
        case_actor: VultronService,
        case_obj: VulnerabilityCase,
    ) -> None:
        """The received use case builds the fault through its own port.

        The inbox composes the use case with a trigger-activity port, and the
        use case hands it to the tree, so the fault reaches the replica's
        outbox addressed to the CASE_MANAGER, and nothing is ledgered.
        """
        participant = make(
            CaseParticipant,
            id_=PARTICIPANT_ID,
            attributed_to=PARTICIPANT_ACTOR_ID,
            context=CASE_ID,
        )
        datalayer.create(participant)
        manager = make(
            CaseParticipant,
            id_=f"{CASE_ID}/participants/case-manager",
            attributed_to=case_actor.id_,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        datalayer.create(manager)
        case_obj.actor_participant_index[case_actor.id_] = manager.id_
        case_obj.case_participants.append(manager.id_)
        datalayer.save(case_obj)
        entry = _make_participant_status_entry_with_states(
            log_index=0,
            prev_hash=case_obj.genesis_hash,
            status_id="https://example.org/statuses/impossible-via-use-case",
            participant_id=PARTICIPANT_ID,
            rm_state="VALID",
            vf_state="VF",
        )
        event = _make_event(entry, actor_id=case_actor.id_).model_copy(
            update={"receiving_actor_id": PARTICIPANT_ACTOR_ID}
        )

        run_in_act(
            AddLedgerEntryReceivedUseCase(
                datalayer,
                event,
                sync_port=MagicMock(spec=SyncActivityPort),
                trigger_activity=TriggerActivityAdapter(datalayer),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        (fault_id,) = datalayer.outbox_list()
        body = read_sealed_body_dict(datalayer, fault_id)
        assert body is not None
        assert body["to"] == [case_actor.id_]
        assert body["object"]["failureClass"].endswith(
            "StatusAssertionRefused/ImpossibleState"
        )
        assert body["object"]["inReplyTo"] == event.activity_id
        assert datalayer.read(entry.id_) is None
        assert list(datalayer.list_objects("CaseLedgerEntry")) == []


# ---------------------------------------------------------------------------
# Genesis Reject limit at the participant (SYNC-15-016–023, #5555)
# ---------------------------------------------------------------------------

_GENESIS_WAIT_START = datetime(2026, 1, 1, tzinfo=UTC)


def _set_clock(monkeypatch: pytest.MonkeyPatch, at: datetime) -> None:
    """Freeze ``now_utc()`` at *at*."""
    monkeypatch.setattr(
        helpers_clock, "datetime", SteppingClock(at, step=timedelta(0))
    )


def _deliver_early_entry(
    datalayer: SqliteDataLayer, entry: CaseLedgerEntry
) -> str:
    """Deliver *entry* for the missing case through a fresh bridge and tree.

    A fresh bridge on the same store stands in for a restart: whatever the
    limit remembers must be in the store (SYNC-15-021).  Returns the id of
    the delivered ``Add``.
    """
    py_trees.blackboard.Blackboard.storage.clear()
    event = _make_event(entry, actor_id=CASE_ACTOR_ACTOR_ID)
    run_tree(
        BTBridge(datalayer=datalayer),
        tree=create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
        sync_port=SyncActivityAdapter(datalayer),
        # The act opens at the frozen clock, as the inbox's act clock would.
        at=helpers_clock.now_utc(),
    )
    return event.activity_id


def _queued_rejects(datalayer: SqliteDataLayer) -> list[str]:
    """The ids of the Rejects in the participant's outbox, in queue order."""
    return [
        activity_id
        for activity_id in datalayer.outbox_list()
        if (read_sealed_body_dict(datalayer, activity_id) or {}).get("type")
        == "Reject"
    ]


def _early_entries(count: int) -> list[CaseLedgerEntry]:
    entries = [_make_entry(0)]
    for index in range(1, count):
        entries.append(_make_entry(index, entries[-1].entry_hash))
    return entries


@pytest.mark.spec("SYNC-15-001")
@pytest.mark.spec("SYNC-15-016")
@pytest.mark.spec("SYNC-15-020")
@pytest.mark.spec("SYNC-15-021")
def test_early_entries_within_the_interval_send_one_genesis_reject(
    datalayer: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Early entries just under the ceiling apart draw one genesis Reject."""
    just_under = timedelta(seconds=MAX_REPLAY_COOLDOWN_SECONDS - 1)
    times = [
        _GENESIS_WAIT_START,
        _GENESIS_WAIT_START + just_under / 2,
        _GENESIS_WAIT_START + just_under,
    ]
    for entry, at in zip(_early_entries(3), times, strict=True):
        _set_clock(monkeypatch, at)
        _deliver_early_entry(datalayer, entry)

    assert len(held_ledger_announces(datalayer, CASE_ID)) == 3
    assert len(_queued_rejects(datalayer)) == 1


@pytest.mark.spec("RF-08-004")
def test_a_genesis_reject_names_the_announce_that_prompted_it(
    datalayer: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The genesis Reject answers the early entry's ``Add``."""
    (entry,) = _early_entries(1)
    _set_clock(monkeypatch, _GENESIS_WAIT_START)
    announce_id = _deliver_early_entry(datalayer, entry)

    (reject_id,) = _queued_rejects(datalayer)
    body = read_sealed_body_dict(datalayer, reject_id)
    assert body is not None
    assert body["inReplyTo"] == announce_id


@pytest.mark.spec("SYNC-15-001")
@pytest.mark.spec("SYNC-15-017")
@pytest.mark.spec("SYNC-15-018")
def test_early_entry_after_the_interval_sends_a_new_genesis_reject(
    datalayer: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A redelivered early entry past the ceiling draws a second Reject."""
    (entry,) = _early_entries(1)
    _set_clock(monkeypatch, _GENESIS_WAIT_START)
    _deliver_early_entry(datalayer, entry)
    _set_clock(
        monkeypatch,
        _GENESIS_WAIT_START
        + timedelta(seconds=MAX_REPLAY_COOLDOWN_SECONDS + 1),
    )
    _deliver_early_entry(datalayer, entry)

    rejects = _queued_rejects(datalayer)
    assert len(rejects) == 2
    assert rejects[0] != rejects[1]


@pytest.mark.spec("SYNC-15-023")
def test_seeding_the_case_clears_the_genesis_reject_record(
    datalayer: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A genesis wait after the case was seeded and lost asks again at once."""
    first, second, third = _early_entries(3)
    _set_clock(monkeypatch, _GENESIS_WAIT_START)
    _deliver_early_entry(datalayer, first)
    assert len(_queued_rejects(datalayer)) == 1

    datalayer.save(
        VultronPendingCaseInbox(
            case_id=CASE_ID,
            case_actor_id=CASE_ACTOR_ACTOR_ID,
            invite_anchored=True,
            queued_at=ACT_AT,
        )
    )
    seed = cast(
        AnnounceVulnerabilityCaseReceivedEvent,
        received_event(
            announce_vulnerability_case_activity(
                make(
                    as_VulnerabilityCase,
                    id_=CASE_ID,
                    attributed_to=OWNER_ACTOR_ID,
                ),
                actor=CASE_ACTOR_ACTOR_ID,
                context=CASE_ID,
                to=[PARTICIPANT_ACTOR_ID],
                at=authored_at(),
            )
        ),
    )
    py_trees.blackboard.Blackboard.storage.clear()
    seeded = run_in_act(
        AnnounceVulnerabilityCaseReceivedUseCase(
            datalayer,
            seed,
            sync_port=SyncActivityAdapter(datalayer),
            wire_render_port=As2WireRenderAdapter(),
        )
    )
    assert seeded.disposition == HandlerDisposition.APPLIED
    assert datalayer.read(CASE_ID) is not None

    # The case leaves the store, so a new genesis wait begins, well inside
    # the interval of the first one.
    datalayer.delete("VulnerabilityCase", CASE_ID)
    _set_clock(monkeypatch, _GENESIS_WAIT_START + timedelta(seconds=10))
    _deliver_early_entry(datalayer, second)
    _deliver_early_entry(datalayer, third)

    assert len(_queued_rejects(datalayer)) == 2


@pytest.mark.spec("SYNC-15-016")
def test_an_unheld_early_entry_inside_the_interval_names_the_withheld_reject(
    datalayer: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An entry the holding area dropped, inside the interval, says why.

    The Reject already sent asks for the whole ledger, so the dropped entry
    is not lost; the verdict names the withheld Reject, not a sent one.
    """
    first, second = _early_entries(2)
    _set_clock(monkeypatch, _GENESIS_WAIT_START)
    _deliver_early_entry(datalayer, first)
    monkeypatch.setattr(_receive, "hold_received_announce", lambda *a: False)

    py_trees.blackboard.Blackboard.storage.clear()
    result = run_in_act(
        AddLedgerEntryReceivedUseCase(
            datalayer,
            _make_event(second, actor_id=CASE_ACTOR_ACTOR_ID),
            sync_port=SyncActivityAdapter(datalayer),
            trigger_activity=TriggerActivityAdapter(datalayer),
            wire_render_port=As2WireRenderAdapter(),
        ),
        at=helpers_clock.now_utc(),
    )

    assert result.disposition == HandlerDisposition.REFUSED
    assert result.reason is not None
    assert "SYNC-15-016" in result.reason
    # The Reject node declares the whole reason (#5775).
    assert result.reason == (
        f"case '{second.context}' is not seeded here; a Reject for replay"
        " from genesis was already sent within the interval, so none is"
        " sent again (SYNC-15-016)"
    )
    assert len(_queued_rejects(datalayer)) == 1


@pytest.mark.spec("SYNC-15-001")
def test_an_unheld_early_entry_names_the_genesis_reject_it_sent(
    datalayer: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An entry the holding area dropped, with no recent Reject, asks for
    the case and is refused for it."""
    (first,) = _early_entries(1)
    _set_clock(monkeypatch, _GENESIS_WAIT_START)
    monkeypatch.setattr(_receive, "hold_received_announce", lambda *a: False)

    py_trees.blackboard.Blackboard.storage.clear()
    result = run_in_act(
        AddLedgerEntryReceivedUseCase(
            datalayer,
            _make_event(first, actor_id=CASE_ACTOR_ACTOR_ID),
            sync_port=SyncActivityAdapter(datalayer),
            trigger_activity=TriggerActivityAdapter(datalayer),
            wire_render_port=As2WireRenderAdapter(),
        ),
        at=helpers_clock.now_utc(),
    )

    assert result == HandlerResult.refused(
        f"case '{first.context}' is not seeded here; Reject sent for replay"
        " from genesis (SYNC-15-001)"
    )
    assert len(_queued_rejects(datalayer)) == 1


class _RecordWriteFailed(RuntimeError):
    """A store fault injected into the genesis Reject record write."""


@pytest.mark.spec("SYNC-15-021")
def test_a_failed_genesis_reject_record_leaves_no_queued_reject(
    datalayer: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Reject and its record commit together, so a failed write leaves
    neither, and the next early entry asks again (ADR-0146)."""
    first, second = _early_entries(2)
    _set_clock(monkeypatch, _GENESIS_WAIT_START)

    def _fail(*_args: object) -> None:
        raise _RecordWriteFailed("store fault")

    with monkeypatch.context() as patch:
        patch.setattr(_genesis_reject, "record_genesis_reject", _fail)
        try:
            _deliver_early_entry(datalayer, first)
        except _RecordWriteFailed:
            pass

    assert _queued_rejects(datalayer) == []
    assert last_genesis_reject_at(datalayer, CASE_ID) is None

    _deliver_early_entry(datalayer, second)

    assert len(_queued_rejects(datalayer)) == 1
