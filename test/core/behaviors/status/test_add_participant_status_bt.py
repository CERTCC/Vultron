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

"""Tests for AddParticipantStatus BT nodes and tree factory.

Covers the DEMOMA-07-003 steps (step 3 raw re-broadcast removed per DEMOMA-07-005)
and StatusAdoptionGate authorization (ADR-0046, RSH-01-001 to RSH-01-004):

  1. SenderIsParticipantNode             — unknown sender is rejected
  2. AppendParticipantStatusNode               — status appended, RM regression rejected
  StatusAdoptionGate: SenderIsCaseOwnerNode — CASE_OWNER gospel bypass (RSH-01-002)
  StatusAdoptionGate: StatusAdoptionGate    — Fallback: bypass or call-out (RSH-01-002)
  StatusAdoptionGate: EmitCaseStatusUpdateNode — direct ledger write
      (RSH-01-003, RSH-04-006)

AutoCloseSequence was removed per ADR-0050: canonical RM closure is routed
through the Leave(VulnerabilityCase) receive path in receive_close_case_tree.

Per specs/multi-actor-demo.yaml DEMOMA-07-003, DEMOMA-07-005.
Per specs/received-status-handling.yaml RSH-01-001 to RSH-01-004.
"""

import logging
from collections.abc import Callable
from typing import Any, cast

import py_trees
import pytest
from py_trees.behaviour import Behaviour
from py_trees.common import Status

from test.core.behaviors.bt_harness import BlackboardKeyProbe
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.failed_teardown import fail_pxa_teardown
from test.support.note_wire import assert_case_manager_note_recorded
from test.support.objects import authored_at, make
from test.support.public_state_evidence import supported_bases
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID as CASE_KEY,
    OBJECT_ID as OBJECT_KEY,
    SENDER_ID as SENDER_KEY,
)
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.call_out import unwrap_call_out
from vultron.core.behaviors.call_out.bundles.status_authorization import (
    STATUS_AUTHORIZATION_DETERMINISTIC,
    StatusAuthorizationCallOutBundle,
)
from vultron.core.behaviors.call_out.nodes import AlwaysFail, AlwaysSucceed
from vultron.core.behaviors.case_id_scope import unscoped, with_case_id
from vultron.core.behaviors.case_status_snapshot import (
    EmitCaseStatusUpdateNode,
)
from vultron.core.behaviors.sender_entitlement import (
    SenderIsCaseOwnerNode,
    SenderIsParticipantNode,
)
from vultron.core.behaviors.status.add_participant_status_tree import (
    add_participant_status_tree,
)
from vultron.core.behaviors.status.append_participant_status_tree import (
    append_participant_status_tree,
)
from vultron.core.behaviors.status.nodes import (
    AllParticipantsRMClosedConditionNode,
    AppendStatusAndSaveParticipantNode,
    CheckStatusNotAlreadyAppendedNode,
    CloseNotYetEmittedConditionNode,
    EmitRMGapNoteNode,
    LoadParticipantNode,
    ResolveAndPersistStatusObjectNode,
    ValidateRMTransitionNode,
)
from vultron.core.behaviors.status.nodes.rm_rule import BB_RM_ANOMALY
from vultron.core.behaviors.status.nodes.threat_termination import (
    ThreatTerminationBranchNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import (
    DDimension,
    PxaDimension,
    RmDimension,
    VfDimension,
)
from vultron.core.models.events.status import (
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import add_status_to_participant_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: The declared rule the tree's sender guard is composed from (HP-01-008).
_STATUS_RULE = (
    AddParticipantStatusToParticipantReceivedUseCase.sender_entitlement
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ACTOR_ID = "https://example.org/actors/vendor"
OUTSIDER_ID = "https://example.org/actors/outsider"
CASE_MANAGER_ID = "https://example.org/actors/case-actor"
CASE_ID = "https://example.org/cases/case-01"
PARTICIPANT_ID = "https://example.org/cases/case-01/participants/vendor"
CM_PARTICIPANT_ID = "https://example.org/cases/case-01/participants/case-actor"
STATUS_ID = "https://example.org/cases/case-01/participants/vendor/statuses/s1"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def executing_actor_id(request: pytest.FixtureRequest) -> str:
    """The actor whose identity this test's tree runs under.

    Declared per test with ``@pytest.mark.executes_as(...)``; defaults to
    ``ACTOR_ID``. Every store fixture below derives from it, because a BT's store
    follows its executing actor (ADR-0073) — so declaring the actor once keeps the
    whole fixture chain (``dl`` → ``bridge`` → ``populated_dl`` →
    ``populated_bridge``) consistent without threading it through each signature.
    """
    marker = request.node.get_closest_marker("executes_as")
    return marker.args[0] if marker else ACTOR_ID


@pytest.fixture
def dl(executing_actor_id: str) -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=executing_actor_id)


@pytest.fixture
def bridge(dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(
        datalayer=dl,
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
    )


@pytest.fixture
def status_obj() -> ParticipantStatus:
    return make(
        as_ParticipantStatus,
        id_=STATUS_ID,
        context=CASE_ID,
    )


@pytest.fixture
def participant() -> CaseParticipant:
    return make(
        as_CaseParticipant,
        id_=PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        case_roles=[CVDRole.CASE_OWNER],
    )


@pytest.fixture
def case_manager_participant() -> CaseParticipant:
    return make(
        as_CaseParticipant,
        id_=CM_PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=CASE_MANAGER_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )


@pytest.fixture
def case(
    participant: CaseParticipant, case_manager_participant: CaseParticipant
) -> VulnerabilityCase:
    """VulnerabilityCase with vendor and Case Manager participants."""
    obj = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Test Case",
        attributed_to=CASE_MANAGER_ID,
    )
    obj.add_participant(participant)
    obj.add_participant(case_manager_participant)
    return obj


@pytest.fixture
def populated_dl(
    dl: SqliteDataLayer,
    case: VulnerabilityCase,
    participant: CaseParticipant,
    case_manager_participant: CaseParticipant,
    status_obj: ParticipantStatus,
) -> SqliteDataLayer:
    """DataLayer pre-populated with case, participants, and status."""
    dl.create(case)
    dl.create(participant)
    dl.create(case_manager_participant)
    dl.create(status_obj)
    return dl


@pytest.fixture
def populated_bridge(populated_dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(
        datalayer=populated_dl,
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(populated_dl),
    )


# ---------------------------------------------------------------------------
# Step 1: SenderIsParticipantNode
# ---------------------------------------------------------------------------


class TestSenderIsParticipantNode:
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_known_sender_succeeds(self, populated_bridge: BTBridge) -> None:
        node = with_act_keys(
            SenderIsParticipantNode(),
            {CASE_KEY: CASE_ID, SENDER_KEY: ACTOR_ID},
        )
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.SUCCESS

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_unknown_sender_fails(self, populated_bridge: BTBridge) -> None:
        node = with_act_keys(
            SenderIsParticipantNode(),
            {CASE_KEY: CASE_ID, SENDER_KEY: OUTSIDER_ID},
        )
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.FAILURE

    def test_missing_case_fails(self, bridge: BTBridge) -> None:
        """No case in DataLayer → FAILURE."""
        node = with_act_keys(
            SenderIsParticipantNode(),
            {
                CASE_KEY: "https://example.org/cases/nonexistent",
                SENDER_KEY: ACTOR_ID,
            },
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_no_case_id_fails(self, populated_bridge: BTBridge) -> None:
        """With no case to check the sender against, the guard fails."""
        node = with_act_keys(SenderIsParticipantNode(), {SENDER_KEY: ACTOR_ID})
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.FAILURE


# ---------------------------------------------------------------------------
# Step 2: AppendParticipantStatusNode
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 2: AppendParticipantStatusBT (composed subtree)
# ---------------------------------------------------------------------------


class TestLoadParticipantNode:
    """Tests for LoadParticipantNode."""

    def test_loads_participant_successfully(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        node = LoadParticipantNode(participant_id=PARTICIPANT_ID)
        tree, probe = BlackboardKeyProbe.after(
            node, "append_status_participant"
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        participant = probe.value
        assert participant is not None
        assert participant.id_ == PARTICIPANT_ID

    def test_fails_when_participant_missing(self, bridge: BTBridge) -> None:
        node = LoadParticipantNode(
            participant_id="https://example.org/cases/case-01/participants/missing"
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE


class TestCheckStatusNotAlreadyAppendedNode:
    """Tests for CheckStatusNotAlreadyAppendedNode."""

    def test_succeeds_when_status_not_appended(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """Status check passes when status is not yet appended."""
        tree = py_trees.composites.Sequence(
            name="test-check",
            memory=False,
            children=[
                LoadParticipantNode(participant_id=PARTICIPANT_ID),
                CheckStatusNotAlreadyAppendedNode(
                    status_id=STATUS_ID,
                    participant_id=PARTICIPANT_ID,
                ),
            ],
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS

    def test_fails_when_status_already_appended(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """Status check fails when status is already appended (idempotency)."""
        p = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p, CaseParticipant)
        status_obj = populated_dl.read(STATUS_ID)
        assert isinstance(status_obj, ParticipantStatus)
        p.participant_statuses.append(status_obj)
        populated_dl.save(p)

        tree = py_trees.composites.Sequence(
            name="test-check",
            memory=False,
            children=[
                LoadParticipantNode(participant_id=PARTICIPANT_ID),
                CheckStatusNotAlreadyAppendedNode(
                    status_id=STATUS_ID,
                    participant_id=PARTICIPANT_ID,
                ),
            ],
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE


class TestResolveAndPersistStatusObjectNode:
    """Tests for ResolveAndPersistStatusObjectNode."""

    def test_resolves_status_from_datalayer(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        node = ResolveAndPersistStatusObjectNode(
            status_id=STATUS_ID,
            status_obj_fallback=None,
        )
        tree, probe = BlackboardKeyProbe.after(
            node, "append_status_status_obj"
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        status_obj = probe.value
        assert status_obj is not None
        assert status_obj.id_ == STATUS_ID

    def test_persists_fallback_when_not_found(
        self, dl: SqliteDataLayer, bridge: BTBridge
    ) -> None:
        """Persists fallback object when status not in DataLayer."""
        from vultron.core.models.participant_status import ParticipantStatus

        fallback = make(ParticipantStatus, id_=STATUS_ID, context=CASE_ID)
        node = ResolveAndPersistStatusObjectNode(
            status_id=STATUS_ID,
            status_obj_fallback=fallback,
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        persisted = dl.read(STATUS_ID)
        assert persisted is not None
        assert persisted.id_ == STATUS_ID

    def test_fails_when_status_missing(self, bridge: BTBridge) -> None:
        node = ResolveAndPersistStatusObjectNode(
            status_id="https://example.org/missing",
            status_obj_fallback=None,
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE


class TestValidateRMTransitionNode:
    """Tests for ValidateRMTransitionNode."""

    def test_accepts_valid_transition(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """Valid adjacent RM transition is accepted."""
        tree = py_trees.composites.Sequence(
            name="test-validate",
            memory=False,
            children=[
                LoadParticipantNode(participant_id=PARTICIPANT_ID),
                ResolveAndPersistStatusObjectNode(
                    status_id=STATUS_ID,
                    status_obj_fallback=None,
                ),
                ValidateRMTransitionNode(participant_id=PARTICIPANT_ID),
            ],
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("RSH-06-002")
    def test_rejects_backwards_transition(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """Backwards RM transition (CLOSED → RECEIVED) is rejected."""
        p = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p, CaseParticipant)
        closed_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/closed",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
        p.participant_statuses.append(closed_status)
        populated_dl.save(p)
        populated_dl.create(closed_status)

        regressed_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/regressed",
            context=CASE_ID,
            rm=RmDimension(state=RM.RECEIVED),
        )
        populated_dl.create(regressed_status)

        tree = py_trees.composites.Sequence(
            name="test-validate-backwards",
            memory=False,
            children=[
                LoadParticipantNode(participant_id=PARTICIPANT_ID),
                ResolveAndPersistStatusObjectNode(
                    status_id=regressed_status.id_,
                    status_obj_fallback=regressed_status,
                ),
                ValidateRMTransitionNode(participant_id=PARTICIPANT_ID),
            ],
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

    def test_rejects_terminal_closed_rewrite(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """RM.CLOSED is terminal; CLOSED -> CLOSED rewrites are rejected."""
        p = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p, CaseParticipant)
        closed_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/closed",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
        p.participant_statuses.append(closed_status)
        populated_dl.save(p)
        populated_dl.create(closed_status)

        duplicate_closed_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/closed-dup",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
        populated_dl.create(duplicate_closed_status)

        tree = py_trees.composites.Sequence(
            name="test-validate-terminal-closed",
            memory=False,
            children=[
                LoadParticipantNode(participant_id=PARTICIPANT_ID),
                ResolveAndPersistStatusObjectNode(
                    status_id=duplicate_closed_status.id_,
                    status_obj_fallback=duplicate_closed_status,
                ),
                ValidateRMTransitionNode(participant_id=PARTICIPANT_ID),
            ],
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.spec("RSH-06-001")
    def test_accepts_forward_jump(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        """Non-adjacent forward RM jump is accepted (sender authoritative)."""
        p = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p, CaseParticipant)
        received_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/received",
            context=CASE_ID,
            rm=RmDimension(state=RM.RECEIVED),
        )
        p.participant_statuses.append(received_status)
        populated_dl.save(p)
        populated_dl.create(received_status)

        accepted_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/accepted",
            context=CASE_ID,
            rm=RmDimension(state=RM.ACCEPTED),
        )
        populated_dl.create(accepted_status)

        tree = py_trees.composites.Sequence(
            name="test-validate-forward-jump",
            memory=False,
            children=[
                LoadParticipantNode(participant_id=PARTICIPANT_ID),
                ResolveAndPersistStatusObjectNode(
                    status_id=accepted_status.id_,
                    status_obj_fallback=accepted_status,
                ),
                ValidateRMTransitionNode(participant_id=PARTICIPANT_ID),
            ],
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS


class TestAppendStatusAndSaveParticipantNode:
    """Tests for AppendStatusAndSaveParticipantNode."""

    def test_appends_and_saves(
        self, populated_dl: SqliteDataLayer, populated_bridge: BTBridge
    ) -> None:
        tree = py_trees.composites.Sequence(
            name="test-append-save",
            memory=False,
            children=[
                LoadParticipantNode(participant_id=PARTICIPANT_ID),
                ResolveAndPersistStatusObjectNode(
                    status_id=STATUS_ID,
                    status_obj_fallback=None,
                ),
                AppendStatusAndSaveParticipantNode(
                    status_id=STATUS_ID,
                    participant_id=PARTICIPANT_ID,
                ),
            ],
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        p = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p, CaseParticipant)
        status_ids = [getattr(s, "id_", s) for s in p.participant_statuses]
        assert STATUS_ID in status_ids


class TestAppendParticipantStatusSubtree:
    """Integration tests for the AppendParticipantStatusBT subtree."""

    def test_appends_status(
        self,
        populated_dl: SqliteDataLayer,
        populated_bridge: BTBridge,
        status_obj: ParticipantStatus,
    ) -> None:
        tree = append_participant_status_tree(
            status_id=STATUS_ID,
            participant_id=PARTICIPANT_ID,
            status_obj_fallback=status_obj,
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        p = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p, CaseParticipant)
        status_ids = [getattr(s, "id_", s) for s in p.participant_statuses]
        assert STATUS_ID in status_ids

    def test_idempotent_when_already_present(
        self, populated_dl: SqliteDataLayer, status_obj: ParticipantStatus
    ) -> None:
        """Running the subtree twice does not duplicate the status."""
        bridge = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
        )

        def _make_tree() -> Behaviour:
            return append_participant_status_tree(
                status_id=STATUS_ID,
                participant_id=PARTICIPANT_ID,
                status_obj_fallback=status_obj,
            )

        # First call appends the status
        result1 = run_tree(bridge, tree=_make_tree(), actor_id=ACTOR_ID)
        assert result1.status == Status.SUCCESS
        p = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p, CaseParticipant)
        count_after_first = len(p.participant_statuses)
        assert STATUS_ID in [
            getattr(s, "id_", s) for s in p.participant_statuses
        ]

        # Second call must be idempotent — count must not increase
        bridge2 = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
        )
        result2 = run_tree(bridge2, tree=_make_tree(), actor_id=ACTOR_ID)
        assert result2.status == Status.SUCCESS
        p2 = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p2, CaseParticipant)
        assert len(p2.participant_statuses) == count_after_first

    def test_missing_participant_fails(
        self, bridge: BTBridge, status_obj: ParticipantStatus
    ) -> None:
        tree = append_participant_status_tree(
            status_id=STATUS_ID,
            participant_id="https://example.org/cases/case-01/participants/missing",
            status_obj_fallback=status_obj,
        )
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.spec("BTND-10-007")
    def test_backwards_rm_transition_fails(
        self,
        populated_dl: SqliteDataLayer,
        populated_bridge: BTBridge,
        participant: CaseParticipant,
    ) -> None:
        """A backwards RM transition (CLOSED → RECEIVED) is rejected."""
        closed_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/prev",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
        participant.participant_statuses.append(closed_status)
        populated_dl.save(participant)
        populated_dl.create(closed_status)

        regressed_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/regressed",
            context=CASE_ID,
            rm=RmDimension(state=RM.RECEIVED),
        )
        populated_dl.create(regressed_status)

        tree = append_participant_status_tree(
            status_id=regressed_status.id_,
            participant_id=PARTICIPANT_ID,
            status_obj_fallback=regressed_status,
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.spec("CM-04-007")
    def test_terminal_closed_duplicate_is_rejected_and_not_appended(
        self,
        populated_dl: SqliteDataLayer,
        populated_bridge: BTBridge,
        participant: CaseParticipant,
    ) -> None:
        """Repeated CLOSED updates are rejected and do not append new status."""
        closed_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/prev",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
        participant.participant_statuses.append(closed_status)
        populated_dl.save(participant)
        populated_dl.create(closed_status)

        duplicate_closed = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/closed-dup",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
        populated_dl.create(duplicate_closed)

        before_count = len(participant.participant_statuses)
        tree = append_participant_status_tree(
            status_id=duplicate_closed.id_,
            participant_id=PARTICIPANT_ID,
            status_obj_fallback=duplicate_closed,
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

        updated_participant = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(updated_participant, CaseParticipant)
        assert len(updated_participant.participant_statuses) == before_count

    def test_forward_rm_jump_accepted(
        self,
        populated_dl: SqliteDataLayer,
        populated_bridge: BTBridge,
        participant: CaseParticipant,
    ) -> None:
        """A non-adjacent but forward RM jump is accepted (sender authoritative)."""
        received_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/received",
            context=CASE_ID,
            rm=RmDimension(state=RM.RECEIVED),
        )
        participant.participant_statuses.append(received_status)
        populated_dl.save(participant)
        populated_dl.create(received_status)

        accepted_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/accepted",
            context=CASE_ID,
            rm=RmDimension(state=RM.ACCEPTED),
        )
        populated_dl.create(accepted_status)

        tree = append_participant_status_tree(
            status_id=accepted_status.id_,
            participant_id=PARTICIPANT_ID,
            status_obj_fallback=accepted_status,
        )
        result = run_tree(populated_bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS


# ---------------------------------------------------------------------------
# Step 5: AllParticipantsRMClosedConditionNode (DEMOMA-07-006)
# ---------------------------------------------------------------------------


class TestAllParticipantsRMClosedConditionNode:
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_fails_when_participants_not_closed(
        self, populated_bridge: BTBridge
    ) -> None:
        """No closed status on participant → FAILURE (not all closed)."""
        node = AllParticipantsRMClosedConditionNode(case_id=CASE_ID)
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.FAILURE

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_succeeds_when_all_participants_closed(
        self,
        populated_dl: SqliteDataLayer,
        participant: CaseParticipant,
        case_manager_participant: CaseParticipant,
    ) -> None:
        """All CVD participants (including CaseActor) at RM.CLOSED → SUCCESS (ADR-0051)."""
        closed_vendor = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/closed",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
        closed_cm = make(
            as_ParticipantStatus,
            id_=f"{CM_PARTICIPANT_ID}/statuses/closed",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
        populated_dl.create(closed_vendor)
        populated_dl.create(closed_cm)
        participant.participant_statuses.append(closed_vendor)
        populated_dl.save(participant)
        case_manager_participant.participant_statuses.append(closed_cm)
        populated_dl.save(case_manager_participant)

        bridge = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
        )
        node = AllParticipantsRMClosedConditionNode(case_id=CASE_ID)
        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.SUCCESS

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_fails_when_case_manager_participant_not_closed(
        self,
        populated_dl: SqliteDataLayer,
        participant: CaseParticipant,
        case_manager_participant: CaseParticipant,
    ) -> None:
        """CaseActor not at RM.CLOSED → FAILURE; no CASE_MANAGER skip (ADR-0051)."""
        # Only the vendor is CLOSED; case_manager_participant has no RM.CLOSED status
        closed_vendor = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/closed",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
        populated_dl.create(closed_vendor)
        participant.participant_statuses.append(closed_vendor)
        populated_dl.save(participant)

        bridge = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
        )
        node = AllParticipantsRMClosedConditionNode(case_id=CASE_ID)
        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        # CaseActor is not RM.CLOSED → FAILURE (ADR-0051 removes the old skip)
        assert result.status == Status.FAILURE

    def test_fails_when_no_case_id(self, bridge: BTBridge) -> None:
        """No case_id → FAILURE."""
        node = AllParticipantsRMClosedConditionNode(case_id=None)
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

    def test_fails_when_case_not_found(self, bridge: BTBridge) -> None:
        """Case not in DataLayer → FAILURE."""
        node = AllParticipantsRMClosedConditionNode(
            case_id="https://example.org/cases/nonexistent"
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE


# ---------------------------------------------------------------------------
# Step 5: CloseNotYetEmittedConditionNode (DEMOMA-07-006 idempotency)
# ---------------------------------------------------------------------------


class TestCloseNotYetEmittedConditionNode:
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_succeeds_when_outbox_empty(
        self, populated_bridge: BTBridge
    ) -> None:
        """Empty outbox → no prior Leave → SUCCESS."""
        node = CloseNotYetEmittedConditionNode(case_id=CASE_ID)
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.SUCCESS

    def test_fails_when_no_case_id(self, bridge: BTBridge) -> None:
        """No case_id → FAILURE."""
        node = CloseNotYetEmittedConditionNode(case_id=None)
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_fails_when_leave_already_in_outbox(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """Leave(VulnerabilityCase) already in outbox → FAILURE (idempotency)."""
        from vultron.core.models.activity import VultronActivity

        leave_activity = make(
            VultronActivity,
            id_=f"{CASE_ID}/activities/leave-01",
            type_="Leave",
            actor=CASE_MANAGER_ID,
            object_=CASE_ID,
        )
        populated_dl.create(leave_activity)
        populated_dl.outbox_append(leave_activity.id_)

        bridge = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
        )
        node = CloseNotYetEmittedConditionNode(case_id=CASE_ID)
        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_succeeds_when_leave_for_different_case(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """Leave in outbox for a different case → SUCCESS (not our case)."""
        from vultron.core.models.activity import VultronActivity

        other_case_id = "https://example.org/cases/other-case"
        leave_activity = make(
            VultronActivity,
            id_=f"{other_case_id}/activities/leave-01",
            type_="Leave",
            actor=CASE_MANAGER_ID,
            object_=other_case_id,
        )
        populated_dl.create(leave_activity)
        populated_dl.outbox_append(leave_activity.id_)

        bridge = BTBridge(
            datalayer=populated_dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(populated_dl),
        )
        node = CloseNotYetEmittedConditionNode(case_id=CASE_ID)
        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.SUCCESS


# ---------------------------------------------------------------------------
# Full tree: add_participant_status_tree
# ---------------------------------------------------------------------------


class TestAddParticipantStatusTree:
    def _bridge_with_factory(self, dl: SqliteDataLayer) -> BTBridge:
        return BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )

    @pytest.mark.spec("RSH-01-001")
    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.spec("RSH-04-004")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_full_tree_succeeds_for_case_owner_sender(
        self,
        populated_dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
    ) -> None:
        """End-to-end: a CASE_OWNER sender's status is adopted at the
        CASE_MANAGER → status appended, CaseStatus committed directly to ledger
        (RSH-01-001 to RSH-01-003, RSH-04-004).

        RSH-08-003 (#3814): the adoption pipeline (append → StatusAdoptionGate
        → EmitCaseStatusUpdateNode) now runs only at the CASE_MANAGER, so the
        tree executes in the CASE_MANAGER's store; the gospel bypass keys on
        the *sender's* CASE_OWNER role, which is ACTOR_ID.
        """
        from vultron.core.models.case import VulnerabilityCase as CoreCase

        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            to=[CASE_MANAGER_ID],
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(activity)
        bridge = self._bridge_with_factory(populated_dl)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )
        case_before = populated_dl.read(CASE_ID)
        initial_status_count = (
            len(case_before.case_statuses)
            if isinstance(case_before, CoreCase)
            else 0
        )
        result = run_tree(
            bridge, tree=tree, actor_id=CASE_MANAGER_ID, activity=event
        )
        assert result.status == Status.SUCCESS

        p = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p, CaseParticipant)
        status_ids = [getattr(s, "id_", s) for s in p.participant_statuses]
        assert STATUS_ID in status_ids

        # RSH-01-003, RSH-04-006: EmitCaseStatusUpdateNode appends a new
        # CaseStatus directly to the case (no inbox routing).
        case_after = populated_dl.read(CASE_ID)
        assert isinstance(case_after, CoreCase)
        assert len(case_after.case_statuses) > initial_status_count, (
            "EmitCaseStatusUpdateNode must append a new CaseStatus to the case"
        )

    @pytest.mark.executes_as(OUTSIDER_ID)
    def test_full_tree_fails_for_unknown_sender(
        self,
        populated_dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
    ) -> None:
        """Unknown sender → SenderIsParticipantNode fails, tree halts."""
        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=OUTSIDER_ID,
            ),
            actor=OUTSIDER_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(activity)
        bridge = self._bridge_with_factory(populated_dl)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )
        result = run_tree(bridge, tree=tree, actor_id=OUTSIDER_ID)
        assert result.status == Status.FAILURE

        p = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(p, CaseParticipant)
        # STATUS_ID was NOT appended; only the auto-initialised default status exists
        status_ids = [getattr(s, "id_", s) for s in p.participant_statuses]
        assert STATUS_ID not in status_ids

    @pytest.mark.spec("RSH-01-002")
    def test_guard_blocks_non_owner_when_call_out_fails(
        self,
        populated_dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
    ) -> None:
        """Non-CASE_OWNER sender with AlwaysFail call-out → blocked at gate
        (RSH-01-002): StatusAdoptionGate denied — Add(CaseStatus) NOT emitted to outbox.

        Uses CASE_MANAGER_ID as the sender (not CASE_OWNER) so SenderIsCaseOwnerNode
        returns FAILURE, routing to the AlwaysFail call-out which also fails.
        Executes as ACTOR_ID (vendor) to skip the guarded ledger-commit subtree.
        """
        bridge = self._bridge_with_factory(populated_dl)
        reject_bundle = StatusAuthorizationCallOutBundle(
            status_adoption_gate_factory=AlwaysFail
        )
        cm_status_id = f"{STATUS_ID}/cm"
        cm_status = make(
            as_ParticipantStatus, id_=cm_status_id, context=CASE_ID
        )
        populated_dl.create(cm_status)
        # CASE_MANAGER_ID is NOT CASE_OWNER — SenderIsCaseOwnerNode will return FAILURE
        cm_activity = add_status_to_participant_activity(
            status=make(
                as_ParticipantStatus, id_=cm_status_id, context=CASE_ID
            ),
            participant=make(
                as_CaseParticipant,
                id_=CM_PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=CASE_MANAGER_ID,
            ),
            actor=CASE_MANAGER_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        cm_event = make_payload(cm_activity)
        cm_tree = add_participant_status_tree(
            sender_rule=_STATUS_RULE,
            request=cm_event,
            case_id=CASE_ID,
            call_out=reject_bundle,
        )
        # Execute as the vendor (ACTOR_ID) — not CASE_MANAGER → ledger commit skipped
        result = run_tree(bridge, tree=cm_tree, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE
        # Outbox must be empty: guard blocked before EmitCaseStatusUpdateNode
        outbox = populated_dl.outbox_list()
        assert len(outbox) == 0, (
            "StatusAdoptionGate denied — no Add(CaseStatus) must be in outbox"
        )

    @pytest.mark.spec("RSH-07-001")
    @pytest.mark.spec("RSH-01-002")
    def test_non_owner_blocked_by_require_case_owner_approval_default(
        self,
        populated_dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
    ) -> None:
        """Non-CASE_OWNER sender with default DETERMINISTIC bundle → blocked by
        RequireCaseOwnerApproval.

        RSH-07-001: the default status_adoption_gate_factory is RequireCaseOwnerApproval,
        not AlwaysSucceed.  A non-owner sender must not get their status adopted
        without explicit Case Owner authorization.
        """
        from vultron.core.behaviors.call_out.nodes import (
            RequireCaseOwnerApprovalNode,
        )

        bridge = self._bridge_with_factory(populated_dl)
        cm_status_id = f"{STATUS_ID}/cm-default"
        cm_status = make(
            as_ParticipantStatus, id_=cm_status_id, context=CASE_ID
        )
        populated_dl.create(cm_status)
        # CASE_MANAGER_ID is NOT CASE_OWNER — SenderIsCaseOwnerNode returns FAILURE → call-out fires
        cm_activity = add_status_to_participant_activity(
            status=cm_status,
            participant=make(
                as_CaseParticipant,
                id_=CM_PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=CASE_MANAGER_ID,
            ),
            actor=CASE_MANAGER_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(cm_activity)
        # Default DETERMINISTIC bundle — RequireCaseOwnerApproval is wired
        cm_tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )

        # Verify RequireCaseOwnerApprovalNode is wired as the call-out
        def _collect_nodes(node: Behaviour) -> list[Any]:
            result_inner = [node]
            for child in getattr(node, "children", []):
                result_inner.extend(_collect_nodes(child))
            return result_inner

        all_nodes = _collect_nodes(cm_tree)
        assert any(
            isinstance(n, RequireCaseOwnerApprovalNode) for n in all_nodes
        ), (
            "RequireCaseOwnerApprovalNode must be present in the tree when using DETERMINISTIC bundle"
        )

        result = run_tree(bridge, tree=cm_tree, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE, (
            "Non-CASE_OWNER sender must be blocked by RequireCaseOwnerApproval (RSH-07-001)"
        )
        outbox = populated_dl.outbox_list()
        assert len(outbox) == 0, (
            "RequireCaseOwnerApproval blocked — no Add(CaseStatus) must be in outbox"
        )

    @pytest.mark.spec("RSH-03-001")
    @pytest.mark.spec("RSH-03-003")
    def test_legacy_public_disclosure_branch_absent(
        self,
        populated_dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
    ) -> None:
        """The legacy ``PublicDisclosureBranchNode`` is not in the tree.

        Teardown runs in ``add_participant_status_tree`` only through the
        ``TeardownOrSkip`` wrapper around ``ThreatTerminationBranchNode``
        (RSH-01-004, RSH-03-001); the CS.P-only predecessor must be gone."""
        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(activity)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )

        # PublicDisclosureBranchNode must NOT appear anywhere in the tree
        def _collect_nodes(node: py_trees.behaviour.Behaviour) -> list:
            result_inner = [node]
            for child in getattr(node, "children", []):
                result_inner.extend(_collect_nodes(child))
            return result_inner

        all_nodes = _collect_nodes(tree)
        node_types = [type(n).__name__ for n in all_nodes]
        assert "PublicDisclosureBranchNode" not in node_types, (
            "PublicDisclosureBranchNode must NOT be in add_participant_status_tree "
            "(RSH-03-001: ThreatTerminationBranchNode under TeardownOrSkip "
            "replaced it)"
        )

    @pytest.mark.spec("RSH-03-004")
    @pytest.mark.spec("RSH-08-003")
    def test_teardown_branch_runs_only_at_the_case_manager(
        self,
        populated_dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
    ) -> None:
        """``ThreatTerminationBranchNode`` sits under the CASE_MANAGER gate.

        A replica therefore never runs the teardown, and never asks the
        CASE_MANAGER for one: it learns the teardown from the committed
        entries alone (RSH-03-004).
        """
        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        tree = add_participant_status_tree(
            request=make_payload(activity),
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )

        gates = [
            n
            for n in tree.iterate()
            if n.name == "AdoptParticipantStatusIfCaseManager"
        ]
        assert len(gates) == 1
        under_gate = {id(n) for n in gates[0].iterate()}
        branches = [
            n
            for n in tree.iterate()
            if isinstance(n, ThreatTerminationBranchNode)
        ]
        assert branches, "the tree must tear down on an adopted P/X/A"
        assert all(id(n) in under_gate for n in branches)

    @pytest.mark.spec("RSH-01-001")
    @pytest.mark.spec("RSH-01-002")
    @pytest.mark.spec("RSH-04-004")
    @pytest.mark.spec("RSH-04-006")
    @pytest.mark.spec("RSH-04-008")
    @pytest.mark.spec("RSH-04-010")
    @pytest.mark.spec("RSH-04-011")
    def test_emit_node_present_rsh_01_001(
        self,
        populated_dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
    ) -> None:
        """EmitCaseStatusUpdateNode and StatusAdoptionGate must be present
        in the tree (RSH-01-001, RSH-04-006)."""
        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(activity)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )

        def _collect_nodes(node: py_trees.behaviour.Behaviour) -> list:
            result_inner = [node]
            for child in getattr(node, "children", []):
                result_inner.extend(_collect_nodes(child))
            return result_inner

        all_nodes = _collect_nodes(tree)
        node_names = [n.name for n in all_nodes]
        node_types = [type(n).__name__ for n in all_nodes]

        assert "EmitCaseStatusUpdate" in node_names, (
            "EmitCaseStatusUpdateNode must be present (RSH-01-001, RSH-04-006)"
        )
        assert EmitCaseStatusUpdateNode.__name__ in node_types, (
            "EmitCaseStatusUpdateNode type must appear in tree (RSH-04-006)"
        )
        assert "EmitAddCaseStatusToSelf" not in node_names, (
            "EmitAddCaseStatusToSelfNode must NOT be in tree (replaced by RSH-04-006)"
        )
        assert "StatusAdoptionGate" in node_names, (
            "StatusAdoptionGate must be present (RSH-01-001)"
        )
        assert "SenderIsCaseOwner" in node_names, (
            "SenderIsCaseOwnerNode must be present inside StatusAdoptionGate (RSH-01-002)"
        )


# ---------------------------------------------------------------------------
# Regression: AutoCloseSequence must NOT be present (ADR-0050)
# ---------------------------------------------------------------------------


class TestNoAutoCloseSequenceInTree:
    """Regression guard: AutoCloseSequence is dead code per ADR-0050.

    Canonical RM closure is routed through Leave(VulnerabilityCase) receive
    path in receive_close_case_tree.  This tree must NOT contain any
    AutoCloseSequence, AutoCloseIfCaseManager, EmitCloseCaseNode, or
    ResolveCaseManagerNode subtrees.
    """

    def _all_nodes(self, node: py_trees.behaviour.Behaviour) -> list:
        result = [node]
        for child in getattr(node, "children", []):
            result.extend(self._all_nodes(child))
        return result

    def test_no_auto_close_sequence_node(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """AutoCloseSequence must not appear in add_participant_status_tree."""
        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(activity)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )
        all_nodes = self._all_nodes(tree)
        node_names = [n.name for n in all_nodes]
        assert "AutoCloseSequence" not in node_names, (
            "AutoCloseSequence must be removed per ADR-0050"
        )
        assert "AutoCloseIfCaseManager" not in node_names, (
            "AutoCloseIfCaseManager must be removed per ADR-0050"
        )

    def test_no_emit_close_case_node(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """EmitCloseCaseNode must not appear in add_participant_status_tree."""
        from vultron.core.behaviors.status.nodes.lifecycle import (
            EmitCloseCaseNode,
        )

        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(activity)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )
        all_nodes = self._all_nodes(tree)
        assert not any(isinstance(n, EmitCloseCaseNode) for n in all_nodes), (
            "EmitCloseCaseNode must not be in add_participant_status_tree (ADR-0050)"
        )


# ---------------------------------------------------------------------------
# StatusAdoptionGate: SenderIsCaseOwnerNode (RSH-01-002)
# ---------------------------------------------------------------------------


class TestSenderIsCaseOwnerNode:
    @pytest.mark.spec("RSH-01-002")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_case_owner_returns_success(
        self, populated_bridge: BTBridge
    ) -> None:
        """CASE_OWNER sender → SUCCESS (gospel bypass)."""
        # ACTOR_ID has the CASE_OWNER role in the fixture.
        node = with_act_keys(SenderIsCaseOwnerNode(), {SENDER_KEY: ACTOR_ID})
        result = run_tree(
            populated_bridge,
            tree=node,
            actor_id=CASE_MANAGER_ID,
            case_id=CASE_ID,
        )
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("RSH-01-002")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_non_owner_returns_failure(
        self, populated_bridge: BTBridge
    ) -> None:
        """CASE_MANAGER sender (not CASE_OWNER) → FAILURE (proceeds to call-out)."""
        # CASE_MANAGER_ID has the CASE_MANAGER role, not CASE_OWNER.
        node = with_act_keys(
            SenderIsCaseOwnerNode(), {SENDER_KEY: CASE_MANAGER_ID}
        )
        result = run_tree(
            populated_bridge,
            tree=node,
            actor_id=CASE_MANAGER_ID,
            case_id=CASE_ID,
        )
        assert result.status == Status.FAILURE

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_unknown_actor_returns_failure(
        self, populated_bridge: BTBridge
    ) -> None:
        """Actor not in actor_participant_index → FAILURE."""
        node = with_act_keys(
            SenderIsCaseOwnerNode(),
            {CASE_KEY: CASE_ID, SENDER_KEY: OUTSIDER_ID},
        )
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.FAILURE

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_no_case_returns_failure(self, bridge: BTBridge) -> None:
        """No case in DataLayer → FAILURE."""
        node = with_act_keys(
            SenderIsCaseOwnerNode(),
            {
                CASE_KEY: "https://example.org/cases/nonexistent",
                SENDER_KEY: ACTOR_ID,
            },
        )
        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.FAILURE

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_no_case_id_returns_failure(self, bridge: BTBridge) -> None:
        """No case_id on the port → FAILURE."""
        node = with_act_keys(SenderIsCaseOwnerNode(), {SENDER_KEY: ACTOR_ID})
        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.FAILURE


# ---------------------------------------------------------------------------
# StatusAdoptionGate: StatusAuthorizationCallOutBundle (RSH-01-002)
# ---------------------------------------------------------------------------


class TestStatusAuthorizationCallOutBundle:
    @pytest.mark.spec("RSH-07-001")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_deterministic_singleton_blocks_by_default(
        self, populated_bridge: BTBridge
    ) -> None:
        """STATUS_AUTHORIZATION_DETERMINISTIC has RequireCaseOwnerApprovalNode factory
        (ADR-0076)."""
        from vultron.core.behaviors.call_out.nodes import (
            RequireCaseOwnerApprovalNode,
        )

        node = STATUS_AUTHORIZATION_DETERMINISTIC.status_adoption_gate_factory(
            "CaseOwnerApprovesStatusUpdate"
        )
        assert isinstance(unwrap_call_out(node), RequireCaseOwnerApprovalNode)
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.FAILURE

    @pytest.mark.spec("RSH-07-003")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_permissive_singleton_approves(
        self, populated_bridge: BTBridge
    ) -> None:
        """STATUS_AUTHORIZATION_PERMISSIVE has AlwaysSucceed factory (explicit override)."""
        from vultron.core.behaviors.call_out.bundles.status_authorization import (
            STATUS_AUTHORIZATION_PERMISSIVE,
        )

        node = STATUS_AUTHORIZATION_PERMISSIVE.status_adoption_gate_factory(
            "CaseOwnerApprovesStatusUpdate"
        )
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.SUCCESS

    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_custom_bundle_with_always_fail(
        self, populated_bridge: BTBridge
    ) -> None:
        """Custom bundle with AlwaysFail factory → call-out denies approval."""
        bundle = StatusAuthorizationCallOutBundle(
            status_adoption_gate_factory=AlwaysFail
        )
        node = bundle.status_adoption_gate_factory(
            "CaseOwnerApprovesStatusUpdate"
        )
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.FAILURE

    def test_bundle_is_frozen(self) -> None:
        """Bundle is immutable (frozen dataclass)."""
        import dataclasses

        assert dataclasses.is_dataclass(StatusAuthorizationCallOutBundle)
        bundle = StatusAuthorizationCallOutBundle()
        with pytest.raises((AttributeError, dataclasses.FrozenInstanceError)):
            bundle.status_adoption_gate_factory = lambda name: None  # type: ignore[method-assign]


# ---------------------------------------------------------------------------
# Regression: CLP-10-009 / ISSUE-2254 — validators in preconditions
# ---------------------------------------------------------------------------


class TestRejectionValidatorBeforeCommit:
    """CLP-10-009 / ISSUE-2254 regression.

    ValidateRMTransitionNode must NOT fire after GuardedCommit in the
    receive-side path.  Before the fix it did, causing canonical/replica
    divergence when it refused a status the ledger had already recorded.

    The fix is validate_rm=False in add_participant_status_tree, delegating
    rm judgment entirely to CheckParticipantStatusAcceptableNode
    (precondition guard), which refuses the whole status before the commit
    (RSH-09-001).
    """

    def _bridge_with_factory(self, dl: SqliteDataLayer) -> BTBridge:
        return BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )

    @pytest.mark.spec("CLP-10-009", "RSH-09-002")
    def test_backward_rm_with_vf_advance_is_refused_before_the_commit(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Participant is RM.ACCEPTED; incoming status advances vf but asserts
        a backwards rm (VALID ≺ ACCEPTED).

        The whole status is refused in the precondition guard, so no receipt
        entry is committed and the vf advance is not recorded either: the
        ledger never records a status the sender did not send (RSH-09-010).
        """
        from vultron.core.models.case_ledger_entry import CaseLedgerEntry
        from vultron.core.states.cs import CS_vf
        from vultron.enums.roles import CVDRole

        # The tree runs as the case manager, so this is the case manager's
        # own store (BT-05-005, ADR-0073).
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_MANAGER_ID)
        cm_participant = make(
            CaseParticipant,
            id_=CM_PARTICIPANT_ID,
            context=CASE_ID,
            attributed_to=CASE_MANAGER_ID,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        # attributed_to seeds the per-case genesis hash (CLP-08-003)
        case = make(
            VulnerabilityCase,
            id_=CASE_ID,
            name="Fix1 Regression",
            attributed_to=CASE_MANAGER_ID,
        )
        case.add_participant(cm_participant)

        existing_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/existing",
            context=CASE_ID,
            rm=RmDimension(state=RM.ACCEPTED),
        )
        vendor_participant = make(
            as_CaseParticipant,
            id_=PARTICIPANT_ID,
            context=CASE_ID,
            attributed_to=ACTOR_ID,
            case_roles=[CVDRole.CASE_OWNER, CVDRole.VENDOR],
        )
        vendor_participant.participant_statuses.append(existing_status)
        case.add_participant(cast(CaseParticipant, vendor_participant))

        dl.create(case)
        dl.create(cm_participant)
        dl.create(vendor_participant)
        dl.create(existing_status)

        # Incoming status: rm=VALID (backwards from ACCEPTED), vfd advances to Vfd
        incoming_status = make(
            as_ParticipantStatus,
            id_=STATUS_ID,
            context=CASE_ID,
            rm=RmDimension(state=RM.VALID),
            vf=VfDimension(state=CS_vf.Vf),
        )
        dl.create(incoming_status)

        activity = add_status_to_participant_activity(
            status=incoming_status,
            participant=vendor_participant,
            actor=ACTOR_ID,
            to=[CASE_MANAGER_ID],
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Fix1 Regression",
            ),
            at=authored_at(),
        )
        event = make_payload(activity, at=dl)

        bridge = self._bridge_with_factory(dl)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )
        result = run_tree(
            bridge, tree=tree, actor_id=CASE_MANAGER_ID, activity=event
        )
        assert result.status == Status.FAILURE, (
            "a backward rm refuses the whole status before GuardedCommit"
        )

        receipt_entries = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
            and getattr(e, "semantic_type", None)
            == "add_participant_status_to_participant"
        ]
        assert receipt_entries == [], (
            "a refused status commits no receipt entry (CLP-10-009)"
        )

    @pytest.mark.spec("CLP-10-009")
    def test_fully_rejected_update_produces_no_ledger_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A status refused by CheckParticipantStatusAcceptableNode →
        FAILURE before GuardedCommit → zero CaseLedgerEntries (CLP-10-009).
        """
        from vultron.core.models.case_ledger_entry import CaseLedgerEntry
        from vultron.core.states.cs import CS_vf
        from vultron.enums.roles import CVDRole

        # The tree runs as the case manager, so this is the case manager's
        # own store (BT-05-005, ADR-0073).
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_MANAGER_ID)
        cm_participant = make(
            CaseParticipant,
            id_=CM_PARTICIPANT_ID,
            context=CASE_ID,
            attributed_to=CASE_MANAGER_ID,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        # attributed_to seeds the per-case genesis hash (CLP-08-003)
        case = make(
            VulnerabilityCase,
            id_=CASE_ID,
            name="Fix1 Full Reject",
            attributed_to=CASE_MANAGER_ID,
        )
        case.add_participant(cm_participant)

        existing_status = make(
            as_ParticipantStatus,
            id_=f"{STATUS_ID}/existing",
            context=CASE_ID,
            rm=RmDimension(state=RM.CLOSED),
            vf=VfDimension(state=CS_vf.Vf),
        )
        vendor_participant = make(
            as_CaseParticipant,
            id_=PARTICIPANT_ID,
            context=CASE_ID,
            attributed_to=ACTOR_ID,
            case_roles=[CVDRole.CASE_OWNER],
        )
        vendor_participant.participant_statuses.append(existing_status)
        case.add_participant(cast(CaseParticipant, vendor_participant))

        dl.create(case)
        dl.create(cm_participant)
        dl.create(vendor_participant)
        dl.create(existing_status)

        # Incoming status: rm backwards AND vfd backwards → all dimensions refused
        incoming_status = make(
            as_ParticipantStatus,
            id_=STATUS_ID,
            context=CASE_ID,
            rm=RmDimension(state=RM.VALID),
        )
        dl.create(incoming_status)

        activity = add_status_to_participant_activity(
            status=incoming_status,
            participant=vendor_participant,
            actor=ACTOR_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Fix1 Full Reject",
            ),
            at=authored_at(),
        )
        event = make_payload(activity, at=dl)

        bridge = self._bridge_with_factory(dl)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )
        result = run_tree(
            bridge, tree=tree, actor_id=CASE_MANAGER_ID, activity=event
        )
        assert result.status == Status.FAILURE, (
            "A fully rejected update must fail before GuardedCommit"
        )

        entries = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
        ]
        assert len(entries) == 0, (
            "A fully rejected update must produce zero CaseLedgerEntries"
            " (CLP-10-009)"
        )


# ---------------------------------------------------------------------------
# EmitRMGapNoteNode (RSH-06)
# ---------------------------------------------------------------------------


@pytest.mark.executes_as(CASE_MANAGER_ID)
class TestEmitRMGapNoteNode:
    """EmitRMGapNoteNode records the RSH-06-004 note on RM anomaly (#4829).

    Every test here runs the node as the case manager, so ``dl`` — and the
    ``populated_dl`` built on it — must be the *case manager's* store: a BT's
    store follows its executing actor (BT-05-005, ADR-0073), and the node
    commits to whichever store it was handed.
    """

    def _bridge_with_factory(self, dl: SqliteDataLayer) -> BTBridge:
        return BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )

    def _set_anomaly(self, anomaly_type: str, from_rm: RM, to_rm: RM) -> None:
        """Write BB_RM_ANOMALY directly to blackboard storage for the test."""
        import py_trees

        py_trees.blackboard.Blackboard.storage["/" + BB_RM_ANOMALY] = {
            "anomaly_type": anomaly_type,
            "from_rm": from_rm,
            "to_rm": to_rm,
        }

    def test_no_anomaly_is_noop_success(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """BB_RM_ANOMALY=None → SUCCESS with no outbox entry (happy path)."""
        bridge = self._bridge_with_factory(populated_dl)
        node = with_case_id(
            with_act_keys(EmitRMGapNoteNode(), {SENDER_KEY: ACTOR_ID}), CASE_ID
        )
        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.SUCCESS
        outbox = populated_dl.outbox_list()
        assert len(outbox) == 0, "No anomaly → no outbox entry expected"

    @pytest.mark.spec("RSH-06-004")
    @pytest.mark.spec("VAM-01-015")
    @pytest.mark.spec("CLP-10-001")
    def test_gap_anomaly_records_note(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """BB_RM_ANOMALY=gap → SUCCESS + one committed inline Add(Note)."""
        bridge = self._bridge_with_factory(populated_dl)
        node = with_case_id(
            with_act_keys(EmitRMGapNoteNode(), {SENDER_KEY: ACTOR_ID}), CASE_ID
        )
        # Pre-populate anomaly flag as if CheckParticipantStatusAcceptableNode ran
        self._set_anomaly("gap", RM.RECEIVED, RM.ACCEPTED)

        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.SUCCESS

        note = assert_case_manager_note_recorded(populated_dl, CASE_ID)
        assert "non-adjacent forward" in note["content"]

    @pytest.mark.spec("RSH-06-004")
    @pytest.mark.spec("VAM-01-015")
    @pytest.mark.spec("CLP-10-001")
    def test_regression_anomaly_records_note(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """BB_RM_ANOMALY=regression → SUCCESS + one committed inline Add(Note)."""
        bridge = self._bridge_with_factory(populated_dl)
        node = with_case_id(
            with_act_keys(EmitRMGapNoteNode(), {SENDER_KEY: ACTOR_ID}), CASE_ID
        )
        self._set_anomaly("regression", RM.ACCEPTED, RM.RECEIVED)

        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.SUCCESS

        note = assert_case_manager_note_recorded(populated_dl, CASE_ID)
        assert "backward" in note["content"]

    @pytest.mark.spec("RSH-06-004")
    def test_refused_commit_is_logged_and_succeeds(
        self, populated_dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A refused note commit is a logged no-op: SHOULD-level (RSH-06-004).

        Nothing is attached, because the attach follows the commit.
        """
        from test.support.ledger import fail_commits

        refused = fail_commits(monkeypatch)
        bridge = self._bridge_with_factory(populated_dl)
        node = with_case_id(
            with_act_keys(EmitRMGapNoteNode(), {SENDER_KEY: ACTOR_ID}), CASE_ID
        )
        self._set_anomaly("gap", RM.RECEIVED, RM.ACCEPTED)

        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)

        assert result.status == Status.SUCCESS
        assert len(refused) == 1
        case = populated_dl.read_case(CASE_ID)
        assert case is not None
        assert case.notes == []

    def test_a_case_lost_after_the_commit_is_an_internal_error(
        self, populated_dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A failure after the entry committed is not logged as 'not recorded'.

        The best-effort skip covers a refused commit only; once the entry
        exists, the attach failing is an internal error.
        """
        bridge = self._bridge_with_factory(populated_dl)
        node = with_case_id(
            with_act_keys(EmitRMGapNoteNode(), {SENDER_KEY: ACTOR_ID}), CASE_ID
        )
        self._set_anomaly("gap", RM.RECEIVED, RM.ACCEPTED)
        gap_note = unscoped(node)
        assert isinstance(gap_note, EmitRMGapNoteNode)
        real_require_case = gap_note._require_case
        calls: list[str] = []

        def _require_case_then_lose_it(
            case_id: str,
        ) -> tuple[VulnerabilityCase, Status | None] | tuple[None, Status]:
            calls.append(case_id)
            if len(calls) == 1:
                return real_require_case(case_id)
            return None, Status.FAILURE

        monkeypatch.setattr(
            gap_note, "_require_case", _require_case_then_lose_it
        )

        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "vanished after its" in result.feedback_message

    @pytest.mark.spec("BTND-01-008")
    def test_an_unseeded_note_reads_a_case_an_earlier_node_published(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """A tree that names no case leaves ``/case_id`` unseeded, so the
        note reads the case an earlier node of the run published."""
        bridge = self._bridge_with_factory(populated_dl)
        self._set_anomaly("gap", RM.RECEIVED, RM.ACCEPTED)
        tree = py_trees.composites.Sequence(
            name="PublishThenNote",
            memory=False,
            children=[
                py_trees.behaviours.SetBlackboardVariable(
                    name="PublishCase",
                    variable_name="/case_id",
                    variable_value=CASE_ID,
                    overwrite=True,
                ),
                with_act_keys(EmitRMGapNoteNode(), {SENDER_KEY: ACTOR_ID}),
            ],
        )

        result = run_tree(bridge, tree=tree, actor_id=CASE_MANAGER_ID)

        assert result.status == Status.SUCCESS
        assert_case_manager_note_recorded(populated_dl, CASE_ID)

    def test_no_case_id_is_noop_success(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """case_id=None → SUCCESS with no outbox entry (no case context)."""
        bridge = self._bridge_with_factory(populated_dl)
        node = with_act_keys(EmitRMGapNoteNode(), {SENDER_KEY: ACTOR_ID})
        self._set_anomaly("gap", RM.RECEIVED, RM.ACCEPTED)

        result = run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID)
        assert result.status == Status.SUCCESS
        outbox = populated_dl.outbox_list()
        assert len(outbox) == 0, "No case_id → no outbox entry expected"

    def test_no_factory_is_success_noop(
        self, populated_bridge: BTBridge
    ) -> None:
        """No TriggerActivityPort → SUCCESS (degrades gracefully — SHOULD not MUST)."""
        node = with_case_id(
            with_act_keys(EmitRMGapNoteNode(), {SENDER_KEY: ACTOR_ID}), CASE_ID
        )
        self._set_anomaly("gap", RM.RECEIVED, RM.ACCEPTED)
        # populated_bridge has no trigger_activity_factory
        result = run_tree(
            populated_bridge, tree=node, actor_id=CASE_MANAGER_ID
        )
        assert result.status == Status.SUCCESS


# ---------------------------------------------------------------------------
# Structural wiring: TeardownOrSkip subtree must be present after
# EmitCaseStatusUpdateNode (RSH-03-001 to RSH-03-003, RSH-04-004)
# ---------------------------------------------------------------------------


class TestAddParticipantStatusTeardownWiring:
    """Verify ThreatTerminationBranchNode is wired into the TeardownOrSkip
    subtree directly after EmitCaseStatusUpdateNode, with no teardown
    authorization gate (ADR-0166).

    Mirrors the structural assertions in test_trigger_tree.py.
    """

    def _collect_nodes(
        self, node: py_trees.behaviour.Behaviour
    ) -> list[py_trees.behaviour.Behaviour]:
        result: list[py_trees.behaviour.Behaviour] = [node]
        for child in getattr(node, "children", []):
            result.extend(self._collect_nodes(child))
        return result

    @pytest.mark.spec("RSH-03-001")
    @pytest.mark.spec("RSH-03-002")
    @pytest.mark.spec("RSH-03-003")
    def test_threat_termination_branch_present(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """ThreatTerminationBranchNode must appear in add_participant_status_tree."""
        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(activity)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )

        all_nodes = self._collect_nodes(tree)
        node_types = [type(n).__name__ for n in all_nodes]

        assert ThreatTerminationBranchNode.__name__ in node_types, (
            "ThreatTerminationBranchNode must be wired into"
            " add_participant_status_tree (RSH-03-001 to RSH-03-003)"
        )

    @pytest.mark.spec("RSH-03-001")
    @pytest.mark.spec("RSH-04-004")
    @pytest.mark.spec("RSH-04-006")
    def test_teardown_after_emit_node(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """ThreatTerminationBranchNode must follow EmitCaseStatusUpdateNode in traversal order."""
        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(activity)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )

        all_nodes = self._collect_nodes(tree)
        node_names = [n.name for n in all_nodes]
        node_types = [type(n).__name__ for n in all_nodes]

        assert "EmitCaseStatusUpdate" in node_names
        assert ThreatTerminationBranchNode.__name__ in node_types

        emit_idx = node_names.index("EmitCaseStatusUpdate")
        threat_idx = node_types.index(ThreatTerminationBranchNode.__name__)
        assert threat_idx > emit_idx, (
            "ThreatTerminationBranchNode must appear after EmitCaseStatusUpdateNode"
            " in tree traversal order (RSH-03-001, RSH-04-004)"
        )

    @pytest.mark.spec("RSH-04-004")
    @pytest.mark.spec("RSH-04-006")
    def test_teardown_wrapped_in_failure_is_success(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """TeardownOrSkip must be a FailureIsSuccess decorator."""
        activity = add_status_to_participant_activity(
            status=make(as_ParticipantStatus, id_=STATUS_ID, context=CASE_ID),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )
        event = make_payload(activity)
        tree = add_participant_status_tree(
            request=event,
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )

        all_nodes = self._collect_nodes(tree)
        node_names = [n.name for n in all_nodes]

        assert "TeardownOrSkip" in node_names, (
            "TeardownOrSkip wrapper must be present (RSH-04-004)"
        )
        wrapper = next(n for n in all_nodes if n.name == "TeardownOrSkip")
        assert isinstance(wrapper, py_trees.decorators.FailureIsSuccess), (
            "TeardownOrSkip must be a FailureIsSuccess decorator"
        )


# ---------------------------------------------------------------------------
# Adoption of a reported P/X/A into the case status (RSH-01-003, #4956)
# ---------------------------------------------------------------------------

REPORTER_ID = "https://example.org/actors/reporter"
REPORTER_PARTICIPANT_ID = f"{CASE_ID}/participants/reporter"
PXA_STATUS_ID = f"{PARTICIPANT_ID}/statuses/pxa"


def _pxa_report(
    pxa: CS_pxa,
    *,
    sender: str = ACTOR_ID,
    participant_id: str = PARTICIPANT_ID,
    em: EM | None = None,
    supported: bool = True,
    bases: list | None = None,
) -> as_Add:
    """``Add(ParticipantStatus)`` reporting *pxa* in its embedded case status.

    *supported* links evidence for each flag *pxa* raises, so a non-owner's
    report is adopted when the gate authorizes it (RSH-07-010); *bases*,
    when given, are the bases it states instead.
    """
    from vultron.core.models.dimensions import EmDimension
    from vultron.wire.as2.vocab.objects.case_status import as_CaseStatus

    embedded = make(
        as_CaseStatus,
        context=CASE_ID,
        pxa=PxaDimension(state=pxa),
        em=EmDimension(state=em) if em is not None else EmDimension(),
        public_state_basis=(
            bases
            if bases is not None
            else supported_bases(pxa)
            if supported
            else []
        ),
    )
    return add_status_to_participant_activity(
        status=make(
            as_ParticipantStatus,
            id_=f"{participant_id}/statuses/pxa",
            context=CASE_ID,
            case_status=embedded,
        ),
        participant=make(
            as_CaseParticipant,
            id_=participant_id,
            context=CASE_ID,
            attributed_to=sender,
        ),
        actor=sender,
        to=[CASE_MANAGER_ID],
        context=make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID,
            name="Test",
        ),
        at=authored_at(),
    )


def _cm_bridge(dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(
        datalayer=dl,
        trigger_activity=TriggerActivityAdapter(dl),
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
    )


def _run_at_case_manager(
    dl: SqliteDataLayer,
    event: AddParticipantStatusToParticipantReceivedEvent,
    call_out: StatusAuthorizationCallOutBundle | None = None,
) -> BTExecutionResult:
    tree = add_participant_status_tree(
        request=event,
        case_id=CASE_ID,
        sender_rule=_STATUS_RULE,
        call_out=(
            call_out
            if call_out is not None
            else STATUS_AUTHORIZATION_DETERMINISTIC
        ),
    )
    return run_tree(
        _cm_bridge(dl), tree=tree, actor_id=CASE_MANAGER_ID, activity=event
    )


def _case_status_entries(dl: SqliteDataLayer) -> list:
    from vultron.core.models.case_ledger_entry import CaseLedgerEntry

    return [
        e
        for e in dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry)
        and e.semantic_type == "add_case_status_to_case"
    ]


def _seed_case_pxa(dl: SqliteDataLayer, pxa: CS_pxa) -> None:
    """Record *pxa* as the case's status.

    ``append_case_status`` appends it, so it is the current status until the
    tree commits the next one (CM-29-001).
    """
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    case.append_case_status(ACT_AT, pxa=pxa)
    dl.save(case)


def _case_pxa(dl: SqliteDataLayer) -> CS_pxa:
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    return case.current_status.pxa.state


class TestAdoptedPxaReachesTheCaseStatus:
    """A participant's adopted P, X or A is what the CASE_MANAGER's committed
    CaseStatus records (RSH-01-003, #4956).

    Before #4956 ``EmitCaseStatusUpdateNode`` re-snapshotted the case's own
    ``pxa``, so the reported value never reached the case status.
    """

    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.spec("RSH-04-003")
    @pytest.mark.spec("RSH-07-006")
    @pytest.mark.spec("CLP-10-009")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_an_owners_public_awareness_is_adopted(
        self, populated_dl: SqliteDataLayer, make_payload: Callable[..., Any]
    ) -> None:

        result = _run_at_case_manager(
            populated_dl, make_payload(_pxa_report(CS_pxa.Pxa))
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(populated_dl) == CS_pxa.Pxa
        entries = _case_status_entries(populated_dl)
        assert len(entries) == 1, entries
        assert entries[0].payload_snapshot["object"]["pxaState"] == "Pxa"

    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_an_adopted_report_never_moves_em(
        self, populated_dl: SqliteDataLayer, make_payload: Callable[..., Any]
    ) -> None:
        """The P advance is adopted; the embedded EM is not (ADR-0122):
        EM is derived from the embargo register alone."""

        result = _run_at_case_manager(
            populated_dl,
            make_payload(_pxa_report(CS_pxa.Pxa, em=EM.PROPOSED)),
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.current_status.pxa.state == CS_pxa.Pxa
        assert case.current_status.em.state == EM.NONE
        assert case.em_state == EM.NONE

    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.spec("RSH-07-001")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_refused_adoption_leaves_the_case_pxa(
        self, populated_dl: SqliteDataLayer, make_payload: Callable[..., Any]
    ) -> None:
        from test.core.use_cases.received.conftest import (
            seed_case_participant,
        )

        case = populated_dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        seed_case_participant(populated_dl, case, REPORTER_ID)
        populated_dl.save(case)

        result = _run_at_case_manager(
            populated_dl,
            make_payload(
                _pxa_report(
                    CS_pxa.Pxa,
                    sender=REPORTER_ID,
                    participant_id=REPORTER_PARTICIPANT_ID,
                )
            ),
            call_out=StatusAuthorizationCallOutBundle(
                status_adoption_gate_factory=AlwaysFail
            ),
        )

        # A withheld adoption is not a failure of the act: it keeps its
        # entry and the append (RSH-09-008, CLP-07-015).
        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(populated_dl) == CS_pxa.pxa
        assert _case_status_entries(populated_dl) == []

    @pytest.mark.spec("CLP-07-015")
    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_failed_adoption_fails_the_act_and_keeps_nothing(
        self,
        populated_dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Only a withheld adoption keeps the act; one that fails rolls back
        the append and the act's own entry with it (CLP-07-015)."""
        participant_before = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(participant_before, CaseParticipant)
        ledger_before = {
            e.id_ for e in populated_dl.list_objects("CaseLedgerEntry")
        }
        monkeypatch.setattr(
            EmitCaseStatusUpdateNode, "update", lambda self: Status.FAILURE
        )

        result = _run_at_case_manager(
            populated_dl, make_payload(_pxa_report(CS_pxa.Pxa))
        )

        assert result.status == Status.FAILURE
        stored = populated_dl.read(PARTICIPANT_ID)
        assert isinstance(stored, CaseParticipant)
        assert stored.participant_statuses == (
            participant_before.participant_statuses
        ), "the append is rolled back"
        assert {
            e.id_ for e in populated_dl.list_objects("CaseLedgerEntry")
        } == ledger_before
        assert _case_pxa(populated_dl) == CS_pxa.pxa

    @pytest.mark.spec("RSH-01-005")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_report_omitting_a_latch_keeps_it(
        self,
        populated_dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Case at PXa; a report of Pxa omits X, which the case keeps, and
        the kept latch is logged at INFO."""
        import logging

        _seed_case_pxa(populated_dl, CS_pxa.PXa)

        with caplog.at_level(logging.INFO):
            result = _run_at_case_manager(
                populated_dl, make_payload(_pxa_report(CS_pxa.Pxa))
            )

        kept = [
            r.getMessage()
            for r in caplog.records
            if r.levelno == logging.INFO
            and "already records; kept" in r.getMessage()
        ]
        assert len(kept) == 1, kept
        assert f"for case '{CASE_ID}' omits X" in kept[0], kept[0]
        assert f"actor_id={CASE_MANAGER_ID}" in kept[0], kept[0]

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(populated_dl) == CS_pxa.PXa
        entries = _case_status_entries(populated_dl)
        assert [e.payload_snapshot["object"]["pxaState"] for e in entries] == [
            "PXa"
        ]

    @pytest.mark.spec("RSH-01-005")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_report_without_case_status_keeps_case_pxa(
        self, populated_dl: SqliteDataLayer, make_payload: Callable[..., Any]
    ) -> None:
        """A status embedding no ``case_status`` reports no P/X/A."""
        _seed_case_pxa(populated_dl, CS_pxa.Pxa)
        activity = add_status_to_participant_activity(
            status=make(
                as_ParticipantStatus,
                id_=f"{PARTICIPANT_ID}/statuses/none",
                context=CASE_ID,
            ),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            to=[CASE_MANAGER_ID],
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )

        result = _run_at_case_manager(populated_dl, make_payload(activity))

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(populated_dl) == CS_pxa.Pxa

    @pytest.mark.spec("RSH-01-005")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_mixed_report_adds_its_new_latch(
        self, populated_dl: SqliteDataLayer, make_payload: Callable[..., Any]
    ) -> None:
        """Case at PxA; a report of PXa omits A but newly sets X: the case
        moves to PXA, so the teardown never acts on an X it does not record."""

        _seed_case_pxa(populated_dl, CS_pxa.PxA)

        result = _run_at_case_manager(
            populated_dl, make_payload(_pxa_report(CS_pxa.PXa))
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(populated_dl) == CS_pxa.PXA

    def _emit(self, dl: SqliteDataLayer, reported_status_id: str) -> Status:
        """Tick ``EmitCaseStatusUpdateNode`` alone, adopting the status
        stored at *reported_status_id*."""
        from vultron.core.behaviors.case_status_snapshot import (
            EmitCaseStatusUpdateNode,
        )

        node = with_act_keys(
            EmitCaseStatusUpdateNode(adopts_reported_status=True),
            {CASE_KEY: CASE_ID, OBJECT_KEY: reported_status_id},
        )
        return run_tree(
            _cm_bridge(dl), tree=node, actor_id=CASE_MANAGER_ID
        ).status

    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_the_stored_status_is_what_is_adopted(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """The node reads the report by id at tick, not from the inline
        activity, so the stored copy's P is adopted (#4956)."""
        status = _pxa_report(CS_pxa.Pxa).object_
        assert isinstance(status, as_ParticipantStatus)
        populated_dl.create(status)

        assert self._emit(populated_dl, status.id_) == Status.SUCCESS
        assert _case_pxa(populated_dl) == CS_pxa.Pxa

    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.spec("ARCH-15-001")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_missing_reported_status_fails_and_commits_nothing(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """Nothing stored at the id is a broken store, never a report to
        skip: the node fails and commits no CaseStatus."""
        missing = f"{PARTICIPANT_ID}/statuses/missing"

        assert self._emit(populated_dl, missing) == Status.FAILURE
        assert _case_status_entries(populated_dl) == []
        assert _case_pxa(populated_dl) == CS_pxa.pxa

    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.spec("ARCH-15-001")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_reported_id_naming_a_case_status_fails(
        self, populated_dl: SqliteDataLayer
    ) -> None:
        """The id must name a ``ParticipantStatus``; a ``CaseStatus`` stored
        there fails the node and commits nothing."""
        from vultron.wire.as2.vocab.objects.case_status import as_CaseStatus

        wrong = make(
            as_CaseStatus,
            id_=f"{CASE_ID}/statuses/not-a-participant-status",
            context=CASE_ID,
            pxa=PxaDimension(state=CS_pxa.Pxa),
        )
        populated_dl.create(wrong)

        assert self._emit(populated_dl, wrong.id_) == Status.FAILURE
        assert _case_status_entries(populated_dl) == []
        assert _case_pxa(populated_dl) == CS_pxa.pxa


class TestAdoptedPxa:
    """``adopted_pxa`` adds the report's latches and clears none, promoted
    (SM-09-003)."""

    @pytest.mark.spec("RSH-01-003")
    @pytest.mark.spec("SM-09-003")
    @pytest.mark.parametrize(
        ("current", "reported", "expected"),
        [
            ("pxa", "Pxa", "Pxa"),  # forward
            ("pxa", "PXA", "PXA"),  # multi-component forward
            ("Pxa", "Pxa", "Pxa"),  # equal
            ("PXa", "Pxa", "PXa"),  # omits X: kept
            ("PxA", "PXa", "PXA"),  # omits A, sets X: union
            ("pxa", None, "pxa"),  # nothing reported
            ("pxa", "pXa", "PXa"),  # reported pX promoted to PX
            ("pXa", None, "PXa"),  # current pX promoted to PX
        ],
    )
    def test_adopted_pxa(
        self, current: str, reported: str | None, expected: str
    ) -> None:
        from vultron.core.behaviors.case_status_snapshot import adopted_pxa

        status = (
            None
            if reported is None
            else make(
                CaseStatus,
                context=CASE_ID,
                pxa=PxaDimension(state=CS_pxa[reported]),
            )
        )
        assert adopted_pxa(CS_pxa[current], status) is CS_pxa[expected]


# ---------------------------------------------------------------------------
# Embargo teardown and the CSB-18 diagnostic, behaviourally
# (moved from test_add_case_status_bt.py: the CASE_MANAGER adopts a P/X/A
# report only through Add(ParticipantStatus), RSH-04-005, #4851)
# ---------------------------------------------------------------------------


def _cm_store_with_active_embargo() -> SqliteDataLayer:
    """The CASE_MANAGER's store: the vendor (Case Owner) and the CASE_MANAGER
    seated on a case under an active embargo."""
    return _cm_store_with_embargo(EM.ACTIVE)


def _cm_store_with_embargo(
    em: EM, *, with_reporter: bool = False
) -> SqliteDataLayer:
    """The CASE_MANAGER's store: the vendor (Case Owner) and the CASE_MANAGER
    seated on a case with no embargo (NONE), or whose embargo is proposed,
    active, or active under an open revision (REVISE).  *with_reporter* also
    seats a non-owner reporter, a signatory like the others.

    The participants are attached before the embargo is registered, so each
    holds a consent row for it (ADR-0122).  At NONE there is no embargo and
    so no consent row.
    """
    from test.support.embargo_register import (
        activate,
        agree_to_active_embargo,
        propose,
        write_consent_rows,
    )
    from test.support.future_dates import days_from_now
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_MANAGER_ID)
    vendor = make(
        as_CaseParticipant,
        id_=PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        case_roles=[CVDRole.CASE_OWNER],
    )
    manager = make(
        as_CaseParticipant,
        id_=CM_PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=CASE_MANAGER_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Teardown Case",
        attributed_to=CASE_MANAGER_ID,
    )
    case.add_participant(vendor)
    case.add_participant(manager)
    seated = [vendor, manager]
    if with_reporter:
        reporter = make(
            as_CaseParticipant,
            id_=REPORTER_PARTICIPANT_ID,
            context=CASE_ID,
            attributed_to=REPORTER_ID,
        )
        case.add_participant(reporter)
        seated.append(reporter)
    embargoes: list[as_EmbargoEvent] = []
    if em is not EM.NONE:
        embargo = make(
            as_EmbargoEvent,
            id_=f"{CASE_ID}/embargo_events/e1",
            context=CASE_ID,
            end_time=days_from_now(45),
        )
        embargoes.append(embargo)
        if em in (EM.ACTIVE, EM.REVISE):
            activate(case, embargo)
        elif em is EM.PROPOSED:
            propose(case, embargo)
    if em is EM.REVISE:
        revision = make(
            as_EmbargoEvent,
            id_=f"{CASE_ID}/embargo_events/e2",
            context=CASE_ID,
            end_time=days_from_now(90),
        )
        propose(case, revision)
        embargoes.append(revision)
    dl.create(case)
    for participant in seated:
        dl.create(participant)
    for event in embargoes:
        dl.create(event)
    write_consent_rows(dl, case)
    if em in (EM.ACTIVE, EM.REVISE):
        # Both are signatories, so the vendor's report is an active
        # participant's (CM-10-004) and every commit can address it.
        signatories = [ACTOR_ID, CASE_MANAGER_ID]
        if with_reporter:
            signatories.append(REPORTER_ID)
        agree_to_active_embargo(dl, case, *signatories)
    assert case.em_state is em
    return dl


class TestAdoptedThreatTeardown:
    """The adoption authorizes the teardown, so an adopted P, X or A ends the
    embargo in the same act (ADR-0166), and the post-cascade CSB-18 check
    (#4829) reports a teardown that fails for another reason."""

    @pytest.mark.spec("RSH-01-004")
    @pytest.mark.spec("RSH-07-001")
    @pytest.mark.spec("RSH-07-006")
    @pytest.mark.spec("CSB-18-002")
    @pytest.mark.spec("CSB-18-003")
    @pytest.mark.spec("CSB-18-004")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    @pytest.mark.parametrize(
        "reported",
        [
            pytest.param(
                CS_pxa.Pxa,
                id="P",
                marks=(
                    pytest.mark.spec("CSB-04-007"),
                    pytest.mark.spec("CSB-12-001"),
                    pytest.mark.spec("VP-09-001"),
                    pytest.mark.spec("VP-11-002"),
                ),
            ),
            pytest.param(
                CS_pxa.pXa,
                id="X",
                marks=(
                    pytest.mark.spec("CSB-05-008"),
                    pytest.mark.spec("CSB-13-002"),
                    pytest.mark.spec("VP-09-001"),
                    pytest.mark.spec("VP-11-002"),
                ),
            ),
            pytest.param(
                CS_pxa.pxA,
                id="A",
                marks=(
                    pytest.mark.spec("CSB-06-008"),
                    pytest.mark.spec("CSB-14-001"),
                ),
            ),
        ],
    )
    @pytest.mark.parametrize("em", [EM.ACTIVE, EM.REVISE])
    def test_an_owners_adopted_threat_ends_the_embargo_in_the_same_act(
        self,
        make_payload: Callable[..., Any],
        reported: CS_pxa,
        em: EM,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """With the default (conservative) bundle, the Case Owner's own P, X
        or A report is adopted without approval (RSH-07-006), and the same
        act ends the embargo: the adoption authorizes the teardown, so no
        second gate holds it (ADR-0166, CSB-04-007, CSB-05-008, CSB-06-008).
        A public vul or exploit ends the embargo at once (VP-09-001), on the
        Case Owner's authority (VP-11-002).
        No CSB-18 violation remains, so the diagnostic attaches no note.
        """
        populated_dl = _cm_store_with_embargo(em)

        with caplog.at_level(logging.WARNING):
            result = _run_at_case_manager(
                populated_dl, make_payload(_pxa_report(reported))
            )

        assert not any(
            "embargo teardown failed" in r.getMessage() for r in caplog.records
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        # The adopted bit is set (a received CX lands at ···PX·, CSB-05-003).
        bit = next(letter for letter in reported.name if letter.isupper())
        assert bit in case.current_status.pxa.state.name
        assert case.em_state not in (EM.ACTIVE, EM.REVISE)
        assert case.current_status.em.state == EM.EXITED
        assert case.active_embargo_id is None
        assert case.proposed_embargo_ids == []
        assert case.notes == []

    @pytest.mark.spec("RSH-07-001")
    @pytest.mark.spec("RSH-07-003")
    @pytest.mark.spec("CSB-18-002")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_non_owners_authorized_report_ends_the_embargo(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A non-owner's P report, adopted because the call-out authorizes
        it (here the PERMISSIVE bundle), ends the embargo in the same act:
        that authorization also covers the teardown (ADR-0166).  EM=EXITED
        → no violation, no note."""
        from vultron.core.behaviors.call_out.bundles.status_authorization import (
            STATUS_AUTHORIZATION_PERMISSIVE,
        )

        populated_dl = _cm_store_with_embargo(EM.ACTIVE, with_reporter=True)

        result = _run_at_case_manager(
            populated_dl,
            make_payload(
                _pxa_report(
                    CS_pxa.Pxa,
                    sender=REPORTER_ID,
                    participant_id=REPORTER_PARTICIPANT_ID,
                )
            ),
            call_out=STATUS_AUTHORIZATION_PERMISSIVE,
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.current_status.em.state == EM.EXITED
        assert case.current_status.pxa.state == CS_pxa.Pxa
        assert case.notes == []

    @pytest.mark.spec("RSH-07-001")
    @pytest.mark.spec("VP-11-002")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    @pytest.mark.parametrize(
        "reported", [CS_pxa.Pxa, CS_pxa.pXa], ids=["P", "X"]
    )
    def test_a_non_owners_unauthorized_report_ends_nothing(
        self, make_payload: Callable[..., Any], reported: CS_pxa
    ) -> None:
        """With the default bundle, a non-owner's P or X report waits for the
        Case Owner's authorization: nothing is adopted, so no teardown runs
        and the embargo stays in force with P and X unset, which is no CSB-18
        violation.  Ending the embargo on public information is the Case
        Owner's authority, not the reporter's (VP-11-002)."""
        populated_dl = _cm_store_with_embargo(EM.ACTIVE, with_reporter=True)

        result = _run_at_case_manager(
            populated_dl,
            make_payload(
                _pxa_report(
                    reported,
                    sender=REPORTER_ID,
                    participant_id=REPORTER_PARTICIPANT_ID,
                )
            ),
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.current_status.pxa.state == CS_pxa.pxa
        assert case.current_status.em.state == EM.ACTIVE
        assert case.notes == []

    @pytest.mark.spec("VAM-01-015")
    @pytest.mark.parametrize(
        ("reported", "adopted"),
        [
            pytest.param(
                CS_pxa.Pxa,
                CS_pxa.Pxa,
                id="P",
                marks=pytest.mark.spec("CSB-18-002"),
            ),
            # X implies P (CSB-17-003), so the adopted status sets both.
            pytest.param(
                CS_pxa.pXa,
                CS_pxa.PXa,
                id="X",
                marks=pytest.mark.spec("CSB-18-003"),
            ),
            pytest.param(
                CS_pxa.pxA,
                CS_pxa.pxA,
                id="A",
                marks=pytest.mark.spec("CSB-18-004"),
            ),
        ],
    )
    def test_a_failed_teardown_is_reported_in_a_note(
        self,
        make_payload: Callable[..., Any],
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        reported: CS_pxa,
        adopted: CS_pxa,
    ) -> None:
        """A teardown that fails for a reason of its own leaves EM ACTIVE
        beside the adopted P, X or A → the CASE_MANAGER still keeps the act,
        logs the absorbed failure at WARNING, and commits a CSB-18 note
        (ADR-0166 safety net, #4829)."""
        fail_pxa_teardown(monkeypatch)
        populated_dl = _cm_store_with_active_embargo()

        with caplog.at_level(logging.WARNING):
            result = _run_at_case_manager(
                populated_dl, make_payload(_pxa_report(reported))
            )

        assert any(
            r.levelno == logging.WARNING
            and "embargo teardown failed" in r.getMessage()
            and CASE_ID in r.getMessage()
            for r in caplog.records
        ), [r.getMessage() for r in caplog.records]

        assert result.status == Status.SUCCESS, result.feedback_message
        case = populated_dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.current_status.pxa.state == adopted
        assert case.current_status.em.state == EM.ACTIVE
        note = assert_case_manager_note_recorded(populated_dl, CASE_ID)
        assert "Cross-machine entailment violated" in note["content"]

    @pytest.mark.spec("CSB-12-004")
    @pytest.mark.spec("CSB-13-004")
    @pytest.mark.spec("CSB-14-005")
    @pytest.mark.spec("CSB-05-010")
    @pytest.mark.spec("CSB-06-010")
    @pytest.mark.parametrize(
        ("reported", "bit"),
        [(CS_pxa.Pxa, "P"), (CS_pxa.pXa, "X"), (CS_pxa.pxA, "A")],
    )
    def test_threat_status_is_committed_before_the_teardown(
        self, make_payload: Callable[..., Any], reported: CS_pxa, bit: str
    ) -> None:
        """The adopted P/X/A status precedes the embargo teardown in the
        ledger, so every replica replays the cause before its effect.  The
        default bundle suffices: the adoption authorizes the teardown
        (ADR-0166)."""
        from vultron.core.behaviors.embargo.nodes import (
            EMBARGO_TEARDOWN_SEMANTIC_TYPE,
        )
        from vultron.core.models.case_ledger_entry import CaseLedgerEntry

        populated_dl = _cm_store_with_active_embargo()

        result = _run_at_case_manager(
            populated_dl, make_payload(_pxa_report(reported))
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        entries = sorted(
            (
                e
                for e in populated_dl.list_objects("CaseLedgerEntry")
                if isinstance(e, CaseLedgerEntry)
            ),
            key=lambda e: e.log_index,
        )
        threat = next(
            e
            for e in entries
            if e.semantic_type == "add_case_status_to_case"
            and bit in e.payload_snapshot["object"]["pxaState"]
        )
        teardown = next(
            e
            for e in entries
            if e.semantic_type == EMBARGO_TEARDOWN_SEMANTIC_TYPE
        )
        assert threat.log_index < teardown.log_index


def _recorded_status_ids(dl: SqliteDataLayer, participant_id: str) -> list:
    participant = dl.read(participant_id)
    assert isinstance(participant, CaseParticipant)
    return [getattr(s, "id_", s) for s in participant.participant_statuses]


def _status_entry_count(dl: SqliteDataLayer) -> int:
    from vultron.core.models.case_ledger_entry import CaseLedgerEntry

    return sum(
        1
        for e in dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry)
        and e.semantic_type == "add_participant_status_to_participant"
    )


class _RecordingVerification:
    """A verification backend factory that records what each call read."""

    def __init__(self) -> None:
        self.inputs: list[tuple[object, object]] = []

    def factory(self, name: str) -> py_trees.behaviour.Behaviour:
        from vultron.core.behaviors.call_out.answer import CallOutAnswer
        from vultron.core.behaviors.call_out.capabilities.status_authorization import (
            VerifyPublicStateEvidenceCapability,
        )

        record = self.inputs

        class _Recording(VerifyPublicStateEvidenceCapability):
            def answer(self) -> CallOutAnswer:
                record.append(
                    (self.get_input("case_id"), self.get_input("object_id"))
                )
                return CallOutAnswer.yes()

        return _Recording(name)


def _recording_verification() -> _RecordingVerification:
    return _RecordingVerification()


class TestPublicStateClaimSupport:
    """A non-owner's P, X or A claim is adopted only when it links supporting
    evidence that is verified to support it, under the permissive bundle a
    running server uses; a claim with none, or with evidence not verified,
    is recorded as received, adopts nothing and ends no embargo
    (RSH-07-008 to RSH-07-010, #6932, #7195)."""

    @staticmethod
    def _run_reporter_claim(
        make_payload: Callable[..., Any],
        reported: CS_pxa,
        *,
        bases: list | None = None,
        supported: bool = False,
        call_out: StatusAuthorizationCallOutBundle | None = None,
    ) -> tuple[SqliteDataLayer, BTExecutionResult]:
        from vultron.core.behaviors.call_out.bundles.status_authorization import (
            STATUS_AUTHORIZATION_PERMISSIVE,
        )

        dl = _cm_store_with_embargo(EM.ACTIVE, with_reporter=True)
        activity = _pxa_report(
            reported,
            sender=REPORTER_ID,
            participant_id=REPORTER_PARTICIPANT_ID,
            supported=supported,
            bases=bases,
        )
        result = _run_at_case_manager(
            dl,
            make_payload(activity),
            call_out=call_out or STATUS_AUTHORIZATION_PERMISSIVE,
        )
        return dl, result

    @pytest.mark.spec("RSH-07-009")
    @pytest.mark.spec("RSH-07-010")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    @pytest.mark.parametrize(
        "reported",
        [CS_pxa.Pxa, CS_pxa.pXa, CS_pxa.pxA],
        ids=["P", "X", "A"],
    )
    def test_an_unsupported_claim_is_recorded_but_not_adopted(
        self,
        make_payload: Callable[..., Any],
        reported: CS_pxa,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """No evidence: the status is on the reporter's record and its entry
        is committed, but the case status and the embargo are unchanged."""
        with caplog.at_level(logging.INFO):
            dl, result = self._run_reporter_claim(make_payload, reported)

        assert result.status == Status.SUCCESS, result.feedback_message
        assert not result.internal_error
        assert f"{REPORTER_PARTICIPANT_ID}/statuses/pxa" in (
            _recorded_status_ids(dl, REPORTER_PARTICIPANT_ID)
        )
        assert _status_entry_count(dl) == 1
        assert _case_pxa(dl) == CS_pxa.pxa
        case = dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.em_state == EM.ACTIVE
        assert case.active_embargo_id is not None
        assert any(
            "no supporting evidence" in r.getMessage() for r in caplog.records
        )

    @pytest.mark.spec("RSH-07-008")
    @pytest.mark.spec("RSH-07-009")
    @pytest.mark.spec("RSH-07-010")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    @pytest.mark.parametrize(
        ("reported", "adopted"),
        [
            (CS_pxa.Pxa, CS_pxa.Pxa),
            (CS_pxa.pXa, CS_pxa.PXa),
            (CS_pxa.pxA, CS_pxa.pxA),
        ],
        ids=["P", "X", "A"],
    )
    def test_a_supported_claim_is_adopted_and_ends_the_embargo(
        self,
        make_payload: Callable[..., Any],
        reported: CS_pxa,
        adopted: CS_pxa,
    ) -> None:
        """Present evidence passes the verification call-out, whose
        default answers verified, so the claim is adopted (RSH-07-010)."""
        dl, result = self._run_reporter_claim(
            make_payload, reported, supported=True
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(dl) == adopted
        case = dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.current_status.em.state == EM.EXITED

    @pytest.mark.spec("RSH-07-009")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    @pytest.mark.parametrize(
        "reported",
        [CS_pxa.Pxa, CS_pxa.pXa, CS_pxa.pxA],
        ids=["P", "X", "A"],
    )
    def test_unverified_evidence_is_recorded_but_not_adopted(
        self,
        make_payload: Callable[..., Any],
        reported: CS_pxa,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Evidence present but not verified: a bundle whose verification
        call-out answers *no* declines the claim, so it is recorded and its
        entry committed, but the case status and the embargo are unchanged,
        though the adoption call-out would approve it."""
        from vultron.core.behaviors.call_out.capabilities.status_authorization import (
            VerifyPublicStateEvidenceCapability,
        )
        from vultron.core.behaviors.call_out.nodes import (
            AlwaysSucceed,
            always_fail_as,
        )

        not_verified = StatusAuthorizationCallOutBundle(
            verify_public_state_evidence_factory=always_fail_as(
                VerifyPublicStateEvidenceCapability
            ),
            status_adoption_gate_factory=AlwaysSucceed,
        )
        with caplog.at_level(logging.INFO):
            dl, result = self._run_reporter_claim(
                make_payload, reported, supported=True, call_out=not_verified
            )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert not result.internal_error
        assert f"{REPORTER_PARTICIPANT_ID}/statuses/pxa" in (
            _recorded_status_ids(dl, REPORTER_PARTICIPANT_ID)
        )
        assert _status_entry_count(dl) == 1
        assert _case_pxa(dl) == CS_pxa.pxa
        case = dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.em_state == EM.ACTIVE
        assert case.active_embargo_id is not None
        # The presence rule passed: the verification declined it.
        assert not any(
            "no supporting evidence" in r.getMessage() for r in caplog.records
        )
        declines = [
            r
            for r in caplog.records
            if "not verified to support it" in r.getMessage()
        ]
        assert declines, [r.getMessage() for r in caplog.records]
        assert all(r.levelno == logging.INFO for r in declines)
        assert all(
            f"(actor_id={CASE_MANAGER_ID})" in r.getMessage() for r in declines
        ), [r.getMessage() for r in declines]

    @pytest.mark.spec("RSH-07-009")
    @pytest.mark.spec("BT-18-001")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_the_verification_reads_the_case_and_the_received_status(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The call-out's input ports carry the case's id and the received
        status's id, so a real backend knows which evidence to read."""
        seen = _recording_verification()
        dl, result = self._run_reporter_claim(
            make_payload,
            CS_pxa.Pxa,
            supported=True,
            call_out=StatusAuthorizationCallOutBundle(
                verify_public_state_evidence_factory=seen.factory,
                status_adoption_gate_factory=AlwaysSucceed,
            ),
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert seen.inputs == [
            (CASE_ID, f"{REPORTER_PARTICIPANT_ID}/statuses/pxa")
        ]
        assert _case_pxa(dl) == CS_pxa.Pxa

    @pytest.mark.spec("RSH-07-009")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_status_with_no_new_claim_is_not_verified(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A status that newly claims no P, X or A has nothing to verify,
        so the call-out is not asked about it."""
        seen = _recording_verification()
        _, result = self._run_reporter_claim(
            make_payload,
            CS_pxa.pxa,
            call_out=StatusAuthorizationCallOutBundle(
                verify_public_state_evidence_factory=seen.factory,
                status_adoption_gate_factory=AlwaysSucceed,
            ),
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert seen.inputs == []

    @pytest.mark.spec("RSH-07-010")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_evidence_for_x_supports_the_p_it_implies(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A PX claim whose only evidence is the exploit's is adopted."""
        from test.support.public_state_evidence import evidence_for
        from vultron.core.models.embargo_termination import ThreatSignal
        from vultron.core.models.public_state_basis import PublicStateBasis

        dl, result = self._run_reporter_claim(
            make_payload,
            CS_pxa.PXa,
            bases=[
                PublicStateBasis(signal=ThreatSignal.P),
                PublicStateBasis(
                    signal=ThreatSignal.X,
                    evidence=[evidence_for(ThreatSignal.X)],
                ),
            ],
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(dl) == CS_pxa.PXa

    @pytest.mark.spec("RSH-07-010")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_one_unsupported_flag_withholds_the_whole_adoption(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """P has evidence, A has none: nothing is adopted, and P's evidence
        is still lifted into the case's references (CM-34-013)."""
        from test.support.public_state_evidence import evidence_for
        from vultron.core.models.embargo_termination import ThreatSignal
        from vultron.core.models.public_state_basis import PublicStateBasis

        evidence = evidence_for(ThreatSignal.P)
        dl, result = self._run_reporter_claim(
            make_payload,
            CS_pxa.PxA,
            bases=[
                PublicStateBasis(signal=ThreatSignal.P, evidence=[evidence]),
                PublicStateBasis(signal=ThreatSignal.A),
            ],
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(dl) == CS_pxa.pxa
        case = dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.em_state == EM.ACTIVE
        assert evidence.id_ in [
            getattr(r, "id_", r) for r in case.case_references
        ]

    @pytest.mark.spec("RSH-07-010")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_flag_the_case_holds_needs_no_evidence(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The case already holds P, so a PA report with evidence for A only
        claims one new flag, and it is supported: the A is adopted."""
        from test.support.public_state_evidence import evidence_for
        from vultron.core.behaviors.call_out.bundles.status_authorization import (
            STATUS_AUTHORIZATION_PERMISSIVE,
        )
        from vultron.core.models.embargo_termination import ThreatSignal
        from vultron.core.models.public_state_basis import PublicStateBasis

        dl = _cm_store_with_embargo(EM.NONE, with_reporter=True)
        _seed_case_pxa(dl, CS_pxa.Pxa)
        result = _run_at_case_manager(
            dl,
            make_payload(
                _pxa_report(
                    CS_pxa.PxA,
                    sender=REPORTER_ID,
                    participant_id=REPORTER_PARTICIPANT_ID,
                    bases=[
                        PublicStateBasis(
                            signal=ThreatSignal.A,
                            evidence=[evidence_for(ThreatSignal.A)],
                        )
                    ],
                )
            ),
            call_out=STATUS_AUTHORIZATION_PERMISSIVE,
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(dl) == CS_pxa.PxA

    @pytest.mark.spec("RSH-01-002")
    @pytest.mark.spec("RSH-07-009")
    @pytest.mark.spec("RSH-07-010")
    def test_the_evidence_rule_runs_before_the_call_out(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The gate's second child asks the presence rule, then the
        verification call-out, then the adoption call-out, so no backend
        the adoption call-out is configured with can skip either."""
        from vultron.core.behaviors.status.nodes.adoption import (
            PublicStateClaimsSupportedNode,
        )

        tree = add_participant_status_tree(
            request=make_payload(
                _pxa_report(
                    CS_pxa.Pxa,
                    sender=REPORTER_ID,
                    participant_id=REPORTER_PARTICIPANT_ID,
                )
            ),
            case_id=CASE_ID,
            sender_rule=_STATUS_RULE,
        )
        gate = next(
            n for n in tree.iterate() if n.name == "StatusAdoptionGate"
        )
        assert isinstance(gate, py_trees.composites.Selector)
        owner, authorization = gate.children
        assert owner.name == "SenderIsCaseOwner"
        assert isinstance(authorization, py_trees.composites.Sequence)
        assert authorization.name == "CaseOwnerAuthorization"
        order = [n.name for n in authorization.iterate()]
        presence = next(
            n
            for n in authorization.iterate()
            if isinstance(n, PublicStateClaimsSupportedNode)
        )
        assert (
            order.index(presence.name)
            < order.index("VerifyPublicStateEvidence")
            < order.index("CaseOwnerApprovesStatusUpdate")
        )

    @pytest.mark.spec("RSH-07-006")
    @pytest.mark.spec("RSH-07-010")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_the_case_owners_claim_needs_no_evidence(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl = _cm_store_with_embargo(EM.ACTIVE)
        result = _run_at_case_manager(
            dl, make_payload(_pxa_report(CS_pxa.Pxa, supported=False))
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(dl) == CS_pxa.Pxa
        case = dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.current_status.em.state == EM.EXITED


class TestReceivedAttacksLeaveThePublicBit:
    """A received CA sets only the attacks bit: observed attacks are not
    public information about the vulnerability (CSB-06, CSB-17-002)."""

    @pytest.mark.spec("CSB-06-001")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_attacks_with_no_embargo_leave_the_case_non_public(
        self, populated_dl: SqliteDataLayer, make_payload: Callable[..., Any]
    ) -> None:
        result = _run_at_case_manager(
            populated_dl, make_payload(_pxa_report(CS_pxa.pxA))
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(populated_dl) == CS_pxa.pxA

    @pytest.mark.spec("CSB-06-002")
    @pytest.mark.spec("CSB-06-003")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    @pytest.mark.parametrize("em", [EM.PROPOSED, EM.ACTIVE])
    def test_attacks_under_an_embargo_leave_the_case_non_public(
        self, make_payload: Callable[..., Any], em: EM
    ) -> None:
        from vultron.core.behaviors.call_out.bundles.status_authorization import (
            STATUS_AUTHORIZATION_PERMISSIVE,
        )

        dl = _cm_store_with_embargo(em)

        result = _run_at_case_manager(
            dl,
            make_payload(_pxa_report(CS_pxa.pxA)),
            call_out=STATUS_AUTHORIZATION_PERMISSIVE,
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(dl) == CS_pxa.pxA

    @pytest.mark.spec("CSB-06-005")
    @pytest.mark.executes_as(CASE_MANAGER_ID)
    def test_a_duplicate_ca_keeps_the_case_at_pxA(
        self, populated_dl: SqliteDataLayer, make_payload: Callable[..., Any]
    ) -> None:
        _seed_case_pxa(populated_dl, CS_pxa.pxA)

        result = _run_at_case_manager(
            populated_dl, make_payload(_pxa_report(CS_pxa.pxA))
        )

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _case_pxa(populated_dl) == CS_pxa.pxA


# ---------------------------------------------------------------------------
# CSB-01-001 to CSB-03-001: receiving CV, CF and CD
# ---------------------------------------------------------------------------


def _vendor_store() -> SqliteDataLayer:
    """The CASE_MANAGER's store: a vendor and deployer (Case Owner) at RM
    Accepted, and the CASE_MANAGER, seated on one case."""
    from vultron.core.models.participant_status import ParticipantStatus

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_MANAGER_ID)
    vendor = make(
        as_CaseParticipant,
        id_=PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=ACTOR_ID,
        case_roles=[CVDRole.CASE_OWNER, CVDRole.VENDOR, CVDRole.DEPLOYER],
    )
    manager = make(
        as_CaseParticipant,
        id_=CM_PARTICIPANT_ID,
        context=CASE_ID,
        attributed_to=CASE_MANAGER_ID,
        case_roles=[CVDRole.CASE_MANAGER],
        participant_statuses=[
            make(
                ParticipantStatus,
                context=CASE_ID,
                attributed_to=CASE_MANAGER_ID,
                rm=RmDimension(state=RM.ACCEPTED),
            )
        ],
    )
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="Test Case",
        attributed_to=CASE_MANAGER_ID,
    )
    case.add_participant(vendor)
    case.add_participant(manager)
    dl.create(case)
    dl.create(vendor)
    dl.create(manager)
    return dl


def _statuses(dl: SqliteDataLayer, participant_id: str) -> list:
    participant = dl.read(participant_id)
    assert isinstance(participant, CaseParticipant)
    return participant.participant_statuses


class TestReceiveVendorPathNotices:
    """CV, CF and CD arrive as ``Add(ParticipantStatus)`` (MSM-03-001).

    The receiver records the sender's new state, its own state is unchanged,
    and no CK message is queued: the only outbound activities are the
    ``Add`` fan-out of the committed entries.
    """

    @pytest.mark.spec("CSB-01-001")
    @pytest.mark.spec("CSB-02-001")
    @pytest.mark.spec("CSB-03-001")
    @pytest.mark.parametrize(
        ("dimensions", "expected"),
        [
            pytest.param(
                {"vf": VfDimension(state=CS_vf.Vf)},
                ("vf", CS_vf.Vf),
                id="CV",
            ),
            pytest.param(
                {"vf": VfDimension(state=CS_vf.VF)},
                ("vf", CS_vf.VF),
                id="CF",
            ),
            pytest.param(
                {"d": DDimension(state=CS_d.D)},
                ("d", CS_d.D),
                id="CD",
            ),
        ],
    )
    def test_updates_sender_model_without_ck(
        self,
        make_payload: Callable[..., Any],
        dimensions: dict[str, DDimension] | dict[str, VfDimension],
        expected: tuple[str, CS_d] | tuple[str, CS_vf],
    ) -> None:
        dl = _vendor_store()
        manager_before = _statuses(dl, CM_PARTICIPANT_ID)
        activity = add_status_to_participant_activity(
            status=make(
                as_ParticipantStatus,
                id_=f"{PARTICIPANT_ID}/statuses/vfd",
                context=CASE_ID,
                rm=RmDimension(state=RM.ACCEPTED),
                **dimensions,
            ),
            participant=make(
                as_CaseParticipant,
                id_=PARTICIPANT_ID,
                context=CASE_ID,
                attributed_to=ACTOR_ID,
            ),
            actor=ACTOR_ID,
            to=[CASE_MANAGER_ID],
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test",
            ),
            at=authored_at(),
        )

        result = _run_at_case_manager(dl, make_payload(activity))

        assert result.status == Status.SUCCESS, result.feedback_message
        field, state = expected
        latest = _statuses(dl, PARTICIPANT_ID)[-1]
        assert getattr(latest, field).state == state
        assert _statuses(dl, CM_PARTICIPANT_ID) == manager_before
        outbound = [
            getattr(dl.read(a), "type_", None) for a in dl.outbox_list()
        ]
        assert outbound
        assert all(t in ("Announce", "Add") for t in outbound), outbound
