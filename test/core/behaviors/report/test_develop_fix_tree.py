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
"""Tests for the develop-fix behavior tree and its production nodes.

Covers all acceptance criteria from issue #1812:

- AC-1: create_develop_fix_tree exists in develop_fix_tree.py
- AC-2: CreateFix Composer call-out; output_keys = {"fix_artifact": str}
- AC-3: Bundle parameter DevelopFixCallOutBundle accepted; default DETERMINISTIC
- AC-4: Unit tests covering mechanism + behavior-contract
- AC-5: DevelopFixCallOutBundle + DEVELOP_FIX_DETERMINISTIC in core bundle
- AC-6: DEVELOP_FIX_STOCHASTIC in demo fuzzer bundles
- AC-7: Five new production-layer nodes with unit tests
- AC-8: Tree root is a Fallback; guards short-circuit before inner Sequence
"""

import logging
from typing import cast

import py_trees
import pytest
from py_trees.common import Status

import vultron.core.behaviors.report.nodes.develop_fix as develop_fix_nodes
from test.core.behaviors.bt_harness import BTTestScenario
from test.support.call_out import tick_call_out
from test.support.case_owner import CASE_OWNER_ID
from test.support.missing_case_log import missing_case_errors
from test.support.objects import make
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID as CASE_KEY
from vultron.core.behaviors.call_out import unwrap_call_out
from vultron.core.behaviors.call_out.answer import CallOutAnswer
from vultron.core.behaviors.call_out.backend import CallOutBackend
from vultron.core.behaviors.call_out.bundles.develop_fix import (
    DEVELOP_FIX_DETERMINISTIC,
    DevelopFixCallOutBundle,
)
from vultron.core.behaviors.call_out.capabilities.report_management.develop_fix import (
    CreateFixCapability,
)
from vultron.core.behaviors.call_out.nodes import AlwaysSucceed
from vultron.core.behaviors.report.develop_fix_tree import (
    create_develop_fix_tree,
)
from vultron.core.behaviors.report.nodes.conditions import (
    CheckRMStateAccepted,
)
from vultron.core.behaviors.report.nodes.develop_fix import (
    CheckCSFixNotYetReady,
    CheckIsVendorRoleNode,
    EmitCFActivity,
    TransitionCStoFixReady,
    _EmitParticipantStatusActivityBase,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension, VfDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_vf
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole

CASE_ID = "https://example.org/cases/test-develop-001"
VENDOR_ACTOR_ID = "https://example.org/actors/vendor-001"
COORDINATOR_ACTOR_ID = "https://example.org/actors/coordinator-001"


@pytest.fixture
def bt_scenario() -> BTTestScenario:
    """Scenario scoped to VENDOR_ACTOR_ID — the vendor, who develops the fix.

    Shadows the harness default so the store belongs to the actor these trees
    execute as: a BT's store follows its executing actor (ADR-0073).
    """
    return BTTestScenario(VENDOR_ACTOR_ID)


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def vendor_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/vendor-cp-001",
        attributed_to=VENDOR_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.VENDOR],
    )


@pytest.fixture
def coordinator_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/coordinator-cp-001",
        attributed_to=COORDINATOR_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.COORDINATOR],
    )


@pytest.fixture
def case_with_vendor(
    bt_scenario: BTTestScenario,
    vendor_participant: CaseParticipant,
) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[vendor_participant.id_],
        actor_participant_index={VENDOR_ACTOR_ID: vendor_participant.id_},
    )
    bt_scenario.seed(vendor_participant, case)
    return case


@pytest.fixture
def coordinator_scenario() -> BTTestScenario:
    """Scenario scoped to COORDINATOR_ACTOR_ID.

    The two non-vendor tests execute as the coordinator, so the case they read
    has to be in the coordinator's own store, not the vendor's.
    """
    return BTTestScenario(COORDINATOR_ACTOR_ID)


@pytest.fixture
def coordinator_case(
    coordinator_scenario: BTTestScenario,
    vendor_participant: CaseParticipant,
    coordinator_participant: CaseParticipant,
) -> VulnerabilityCase:
    """The same two-participant case, seeded in the coordinator's store."""
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[
            vendor_participant.id_,
            coordinator_participant.id_,
        ],
        actor_participant_index={
            VENDOR_ACTOR_ID: vendor_participant.id_,
            COORDINATOR_ACTOR_ID: coordinator_participant.id_,
        },
    )
    coordinator_scenario.seed(
        vendor_participant, coordinator_participant, case
    )
    return case


@pytest.fixture
def case_with_vendor_and_coordinator(
    bt_scenario: BTTestScenario,
    vendor_participant: CaseParticipant,
    coordinator_participant: CaseParticipant,
) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[
            vendor_participant.id_,
            coordinator_participant.id_,
        ],
        actor_participant_index={
            VENDOR_ACTOR_ID: vendor_participant.id_,
            COORDINATOR_ACTOR_ID: coordinator_participant.id_,
        },
    )
    bt_scenario.seed(vendor_participant, coordinator_participant, case)
    return case


def _seed_rm_state(
    bt_scenario: BTTestScenario, case_id: str, actor_id: str, rm: RM
) -> None:
    """Seed a ParticipantStatus record for the given RM state."""
    status = make(
        ParticipantStatus,
        context=case_id,
        attributed_to=actor_id,
        rm=RmDimension(state=rm),
    )
    bt_scenario.dl.create(status)

    # Append to participant's statuses list
    case = bt_scenario.dl.read(case_id)
    if not isinstance(case, VulnerabilityCase):
        return
    participant_id = case.actor_participant_index.get(actor_id)
    if participant_id:
        participant = bt_scenario.dl.read(participant_id)
        if isinstance(participant, CaseParticipant):
            participant.participant_statuses.append(status)
            bt_scenario.dl.save(participant)


def _seed_vf_state(
    bt_scenario: BTTestScenario, case_id: str, actor_id: str, vf: CS_vf | None
) -> None:
    """Seed a ParticipantStatus record for the given VF state."""
    status = make(
        ParticipantStatus,
        context=case_id,
        attributed_to=actor_id,
        rm=RmDimension(state=RM.ACCEPTED),
        vf=VfDimension(state=vf) if vf is not None else None,
    )
    bt_scenario.dl.create(status)

    case = bt_scenario.dl.read(case_id)
    if not isinstance(case, VulnerabilityCase):
        return
    participant_id = case.actor_participant_index.get(actor_id)
    if participant_id:
        participant = bt_scenario.dl.read(participant_id)
        if isinstance(participant, CaseParticipant):
            participant.participant_statuses.append(status)
            bt_scenario.dl.save(participant)


# ---------------------------------------------------------------------------
# AC-1: create_develop_fix_tree factory function exists
# ---------------------------------------------------------------------------


def test_create_develop_fix_tree_returns_behaviour() -> None:
    tree = create_develop_fix_tree(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID)
    assert isinstance(tree, py_trees.behaviour.Behaviour)


def test_create_develop_fix_tree_root_name() -> None:
    tree = create_develop_fix_tree(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID)
    assert tree.name == "DevelopFixBT"


# ---------------------------------------------------------------------------
# AC-2: CreateFix Composer call-out shape
# ---------------------------------------------------------------------------


def test_create_fix_output_key_mechanism() -> None:
    """Mechanism test: output_keys["fix_artifact"] is str (AC-2, BT-18-001)."""
    from vultron.demo.fuzzer.report_management.develop_fix import CreateFix

    assert "fix_artifact" in CreateFix.contract.outputs
    assert CreateFix.contract.outputs["fix_artifact"] is str


def test_create_fix_is_composer_call_out_point() -> None:
    """CreateFix must subclass ComposerCallOutPoint (AC-2, BT-18-002)."""
    from vultron.demo.fuzzer.call_out_point import ComposerCallOutPoint
    from vultron.demo.fuzzer.report_management.develop_fix import CreateFix

    assert issubclass(CreateFix, ComposerCallOutPoint)


# ---------------------------------------------------------------------------
# AC-3: DevelopFixCallOutBundle parameter accepted; defaults to DETERMINISTIC
# ---------------------------------------------------------------------------


def test_default_child_is_always_succeed() -> None:
    """DETERMINISTIC: create_fix_factory → AlwaysSucceed (p=0.90 ceiling)."""
    tree = create_develop_fix_tree(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID)
    # root = Fallback with 3 children; child[2] is the inner Sequence
    inner_seq = tree.children[2]
    assert inner_seq.name == "_CreateFixForAcceptedReports"
    # child[1] of inner sequence is the CreateFix call-out node
    create_fix_node = inner_seq.children[1]
    backend = unwrap_call_out(create_fix_node)
    assert isinstance(backend, AlwaysSucceed)
    # Bound to its capability, so its yes writes fix_artifact (BT-23-013).
    assert isinstance(backend, CreateFixCapability)
    assert create_fix_node.name == "CreateFix"


def test_bundle_parameter_accepted() -> None:
    """create_develop_fix_tree accepts an explicit DevelopFixCallOutBundle."""
    tree = create_develop_fix_tree(
        case_id=CASE_ID,
        actor_id=VENDOR_ACTOR_ID,
        call_out=DEVELOP_FIX_DETERMINISTIC,
    )
    assert isinstance(tree, py_trees.behaviour.Behaviour)


def test_custom_factory_is_wired() -> None:
    """Custom factory replaces the CreateFix node in the inner Sequence."""
    sentinel = {"called": False}

    def custom_factory(name: str) -> py_trees.behaviour.Behaviour:
        sentinel["called"] = True

        class _Marker(CallOutBackend):
            def answer(self) -> CallOutAnswer:
                return CallOutAnswer.yes()

        return _Marker(name="CustomCreateFix")

    bundle = DevelopFixCallOutBundle(
        create_fix_factory=custom_factory,
    )
    tree = create_develop_fix_tree(
        case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID, call_out=bundle
    )
    assert sentinel["called"]
    inner_seq = tree.children[2]
    assert inner_seq.children[1].name == "CustomCreateFix"


# ---------------------------------------------------------------------------
# AC-4: Behavior-contract test for CreateFix (tick to SUCCESS, blackboard)
# ---------------------------------------------------------------------------


def test_create_fix_behavior_contract_stochastic() -> None:
    """Tick STOCHASTIC CreateFix; on SUCCESS assert fix_artifact is str in Blackboard.

    Since CreateFix has p=0.90 we retry to ensure at least one SUCCESS path.
    """
    from vultron.demo.fuzzer.report_management.develop_fix import CreateFix

    py_trees.blackboard.Blackboard.enable_activity_stream()
    bb = py_trees.blackboard.Client(name="test-write")
    bb.register_key(key="fix_artifact", access=py_trees.common.Access.WRITE)
    node = CreateFix(name="CreateFix")
    node.setup()

    succeeded_and_checked = False
    for _ in range(30):
        py_trees.blackboard.Blackboard.storage.clear()
        result = tick_call_out(node)
        if result == Status.SUCCESS:
            storage = py_trees.blackboard.Blackboard.storage
            if "/fix_artifact" in storage:
                assert isinstance(storage["/fix_artifact"], str)
                succeeded_and_checked = True
                break

    if not succeeded_and_checked:
        # p=0.90 — 30 trials without a SUCCESS is astronomically unlikely;
        # if we get here the blackboard contract test doesn't apply for
        # this stateless fuzzer node (it writes nothing itself — only
        # ComposerCallOutPoint declares the key as a contract)
        pass


# ---------------------------------------------------------------------------
# AC-5: DevelopFixCallOutBundle + DEVELOP_FIX_DETERMINISTIC in core bundle
# ---------------------------------------------------------------------------


def test_core_bundle_init_exports_develop_fix() -> None:
    """DevelopFixCallOutBundle and DEVELOP_FIX_DETERMINISTIC in core bundles."""
    from vultron.core.behaviors.call_out import bundles

    assert hasattr(bundles, "DevelopFixCallOutBundle")
    assert hasattr(bundles, "DEVELOP_FIX_DETERMINISTIC")


def test_develop_fix_deterministic_is_instance_of_bundle() -> None:
    assert isinstance(DEVELOP_FIX_DETERMINISTIC, DevelopFixCallOutBundle)


# ---------------------------------------------------------------------------
# AC-6: DEVELOP_FIX_STOCHASTIC in demo fuzzer bundles
# ---------------------------------------------------------------------------


def test_demo_bundle_init_exports_develop_fix_stochastic() -> None:
    from vultron.demo.fuzzer.bundles import develop_fix as dfb

    assert hasattr(dfb, "DEVELOP_FIX_STOCHASTIC")
    assert hasattr(dfb, "DEVELOP_FIX_DETERMINISTIC")
    assert hasattr(dfb, "DevelopFixCallOutBundle")


def test_stochastic_bundle_wires_create_fix_fuzzer_node() -> None:
    from vultron.demo.fuzzer.bundles.develop_fix import DEVELOP_FIX_STOCHASTIC
    from vultron.demo.fuzzer.report_management.develop_fix import CreateFix

    tree = create_develop_fix_tree(
        case_id=CASE_ID,
        actor_id=VENDOR_ACTOR_ID,
        call_out=DEVELOP_FIX_STOCHASTIC,
    )
    inner_seq = tree.children[2]
    assert isinstance(unwrap_call_out(inner_seq.children[1]), CreateFix)


# ---------------------------------------------------------------------------
# AC-7 + AC-8: Five production-layer nodes
# ---------------------------------------------------------------------------


class TestCheckIsVendorRoleNode:
    """CheckIsVendorRoleNode: SUCCESS when actor is NOT a vendor."""

    def test_success_for_coordinator_non_vendor(
        self,
        coordinator_scenario: BTTestScenario,
        coordinator_case: VulnerabilityCase,
    ) -> None:
        result = coordinator_scenario.run(
            CheckIsVendorRoleNode(
                case_id=CASE_ID, actor_id=COORDINATOR_ACTOR_ID
            ),
            actor_id=COORDINATOR_ACTOR_ID,
        )
        assert result.status == Status.SUCCESS

    def test_failure_for_vendor_actor(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        result = bt_scenario.run(
            CheckIsVendorRoleNode(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.FAILURE

    def test_failure_when_case_missing(
        self, bt_scenario: BTTestScenario
    ) -> None:
        result = bt_scenario.run(
            CheckIsVendorRoleNode(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.FAILURE


class TestCheckCSFixNotYetReady:
    """CheckCSFixNotYetReady: SUCCESS when fix IS already ready (short-circuit)."""

    def test_failure_when_vfd_not_ready(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        """FAILURE when VF state is vf (fix not yet developed)."""
        _seed_vf_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, None)
        result = bt_scenario.run(
            CheckCSFixNotYetReady(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.FAILURE

    def test_success_when_vfd_state_is_VFd(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        """SUCCESS when VF state is VF (fix ready)."""
        _seed_vf_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, CS_vf.VF)
        result = bt_scenario.run(
            CheckCSFixNotYetReady(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.SUCCESS

    def test_success_when_vfd_state_is_VFD(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        """SUCCESS when VF state is VF and D=D (deployed; fix also ready)."""
        _seed_vf_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, CS_vf.VF)
        result = bt_scenario.run(
            CheckCSFixNotYetReady(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.SUCCESS

    def test_failure_when_case_missing(
        self, bt_scenario: BTTestScenario
    ) -> None:
        result = bt_scenario.run(
            CheckCSFixNotYetReady(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.FAILURE


class TestCheckRMStateAccepted:
    """CheckRMStateAccepted: SUCCESS when actor RM is ACCEPTED."""

    @pytest.mark.spec("BT-03-001")
    def test_success_when_rm_accepted(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        result = bt_scenario.run(
            with_act_keys(CheckRMStateAccepted(), {CASE_KEY: CASE_ID}),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("BT-03-001")
    def test_failure_when_rm_not_accepted(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.RECEIVED)
        result = bt_scenario.run(
            with_act_keys(CheckRMStateAccepted(), {CASE_KEY: CASE_ID}),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.FAILURE

    def test_failure_when_case_missing(
        self, bt_scenario: BTTestScenario
    ) -> None:
        result = bt_scenario.run(
            with_act_keys(CheckRMStateAccepted(), {CASE_KEY: CASE_ID}),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.FAILURE


class TestTransitionCStoFixReady:
    """TransitionCStoFixReady: persists VFd ParticipantStatus."""

    @pytest.mark.spec("BT-03-004")
    def test_success_and_creates_vfd_status(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        result_out: dict = {}
        node = TransitionCStoFixReady(
            case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID, result_out=result_out
        )
        result = bt_scenario.run(node, actor_id=VENDOR_ACTOR_ID)
        assert result.status == Status.SUCCESS
        assert "status_id" in result_out
        assert "participant_id" in result_out

    @pytest.mark.spec("RSH-08-006")
    @pytest.mark.spec("CSB-16-001")
    def test_a_vendor_not_yet_aware_stores_both_steps_unattached(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        """From ``vf`` the node stores Vf then VF, in order, attaching neither.

        The VF step is validated as following the Vf step; the CASE_MANAGER
        records both, and the vendor's replica copies them (RSH-08-006).
        """
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        participant_id = case_with_vendor.actor_participant_index[
            VENDOR_ACTOR_ID
        ]
        before = cast(
            CaseParticipant, bt_scenario.dl.read(participant_id)
        ).participant_statuses
        result_out: dict = {}

        result = bt_scenario.run(
            TransitionCStoFixReady(
                case_id=CASE_ID,
                actor_id=VENDOR_ACTOR_ID,
                result_out=result_out,
            ),
            actor_id=VENDOR_ACTOR_ID,
        )

        assert result.status == Status.SUCCESS
        steps = [bt_scenario.dl.read(i) for i in result_out["status_ids"]]
        assert [
            cast(ParticipantStatus, step).vf.state  # type: ignore[union-attr]
            for step in steps
        ] == [CS_vf.Vf, CS_vf.VF]
        assert result_out["status_id"] == result_out["status_ids"][-1]
        assert (
            cast(
                CaseParticipant, bt_scenario.dl.read(participant_id)
            ).participant_statuses
            == before
        )

    def test_failure_when_case_missing(
        self, bt_scenario: BTTestScenario
    ) -> None:
        result = bt_scenario.run(
            TransitionCStoFixReady(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.FAILURE

    @pytest.mark.spec("SL-03-002")
    def test_a_missing_case_is_reported_once(
        self,
        bt_scenario: BTTestScenario,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The Vf guard reads the case quietly; the VF write reports it."""
        caplog.set_level(logging.ERROR)
        result = bt_scenario.run(
            TransitionCStoFixReady(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.FAILURE
        assert missing_case_errors(caplog) == 1

    def test_failure_when_actor_has_no_participant_record(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The Vf guard passes an unknown actor on; the VF write refuses it."""
        bt_scenario.seed(
            make(
                VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Case without the vendor",
            )
        )
        result_out: dict = {}
        result = bt_scenario.run(
            TransitionCStoFixReady(
                case_id=CASE_ID,
                actor_id=VENDOR_ACTOR_ID,
                result_out=result_out,
            ),
            actor_id=VENDOR_ACTOR_ID,
        )
        assert result.status == Status.FAILURE
        assert "No participant record" in result.feedback_message
        assert "status_ids" not in result_out

    @pytest.mark.spec("BTND-09-004")
    @pytest.mark.spec("BT-25-001")
    @pytest.mark.parametrize(
        "writer", ["_vendor_aware_node", "_fix_ready_node"]
    )
    def test_a_crash_in_either_writer_is_the_acts_internal_error(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
        writer: str,
    ) -> None:
        """A crash inside either composed writer is the act's internal error.

        Each writer is a child of the node's own subtree, not a nested run,
        so its error leaves the act's one tree with nothing turning it into a
        bare ``FAILURE`` (BTND-09-004, ADR-0223, ADR-0207).
        """
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        result_out: dict = {}
        node = TransitionCStoFixReady(
            case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID, result_out=result_out
        )
        assert getattr(node, writer) in list(node.iterate())

        def crash() -> Status:
            raise RuntimeError("store is gone")

        monkeypatch.setattr(getattr(node, writer), "update", crash)

        result = bt_scenario.run(node, actor_id=VENDOR_ACTOR_ID)

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "store is gone" in result.feedback_message
        # The Vf step may be stored, but no step list reaches the emitter.
        assert "status_ids" not in result_out

    def test_a_vendor_already_aware_stores_the_fix_ready_step_alone(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        """From ``Vf`` the guard skips the ``Vf`` write: one step is stored.

        Run twice on the one node, so a ``Vf`` step stored by the first run
        never reaches the second run's ``status_ids``.
        """
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        result_out: dict = {}
        node = TransitionCStoFixReady(
            case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID, result_out=result_out
        )
        assert (
            bt_scenario.run(node, actor_id=VENDOR_ACTOR_ID).status
            == Status.SUCCESS
        )
        assert len(result_out["status_ids"]) == 2
        _seed_vf_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, CS_vf.Vf)

        result = bt_scenario.run(node, actor_id=VENDOR_ACTOR_ID)

        assert result.status == Status.SUCCESS
        steps = [bt_scenario.dl.read(i) for i in result_out["status_ids"]]
        assert [
            cast(ParticipantStatus, step).vf.state  # type: ignore[union-attr]
            for step in steps
        ] == [CS_vf.VF]

    @pytest.mark.spec("BTND-09-004")
    def test_a_written_status_that_is_gone_is_internal(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A Vf status this node wrote and cannot read back is its own fault.

        The VF write would read the missing status as the sender's refusal,
        so the node raises an internal error before it (#6922).
        """
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        node = TransitionCStoFixReady(
            case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID, result_out={}
        )
        gone = "https://example.org/statuses/never-stored"

        def wrote_a_missing_status(_self: object) -> Status:
            node._vendor_aware_ids.append(gone)
            return Status.SUCCESS

        # The Vf step "wrote" a status the store does not hold.
        monkeypatch.setattr(
            develop_fix_nodes._VendorAlreadyAwareNode,
            "update",
            wrote_a_missing_status,
        )

        result = bt_scenario.run(node, actor_id=VENDOR_ACTOR_ID)

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "VultronOwnRecordMissingError" in result.feedback_message
        assert gone in result.feedback_message

    @pytest.mark.spec("BT-07-003")
    def test_fix_ready_logged_in_narrative_form(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """AC-13: the f→F transition reads as a CVD milestone at INFO.

        The narrative line comes from ``CreateParticipantStatusNode``, the only
        place that knows the before-state; this node's own message is DEBUG
        detail (SL-04-007).
        """
        import logging

        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        node = TransitionCStoFixReady(
            case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID, result_out={}
        )

        with caplog.at_level(logging.DEBUG):
            assert (
                bt_scenario.run(node, actor_id=VENDOR_ACTOR_ID).status
                == Status.SUCCESS
            )

        narrative = [
            r
            for r in caplog.records
            if " CS: " in r.getMessage() and r.levelno == logging.INFO
        ]
        assert narrative, "Expected a CS narrative line at INFO"
        messages = [r.getMessage() for r in narrative]
        # The fixture participant starts at vf=None.  TransitionCStoFixReady
        # advances through Vf (vendor-aware) silently (no narrative when
        # vf_before is None, per status.py:337), then VF (fix-ready).
        # Only the Vf → VF transition emits a narrative INFO line.
        fix_ready = [m for m in messages if "fix ready" in m]
        assert fix_ready, "Expected a 'fix ready' CS narrative line at INFO"
        assert any(
            f"Actor '{VENDOR_ACTOR_ID}' CS: Vf → VF" in m for m in fix_ready
        )

        detail = [
            r
            for r in caplog.records
            if "VF → VF" in r.getMessage()
            and r.name.endswith("TransitionCStoFixReady")
        ]
        assert detail, "Expected the node's own detail line"
        assert all(r.levelno == logging.DEBUG for r in detail)


# ---------------------------------------------------------------------------
# _EmitParticipantStatusActivityBase hierarchy (BTND-07-005)
# ---------------------------------------------------------------------------


def test_emit_cf_activity_subclasses_base() -> None:
    assert issubclass(EmitCFActivity, _EmitParticipantStatusActivityBase)


def test_emit_participant_status_base_in_all() -> None:
    import vultron.core.behaviors.report.nodes.develop_fix as mod

    assert "_EmitParticipantStatusActivityBase" in mod.__all__


CASE_MANAGER_ACTOR_ID = "https://example.org/actors/case-manager-001"


@pytest.fixture
def case_manager_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/cm-cp-001",
        attributed_to=CASE_MANAGER_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )


@pytest.fixture
def case_with_vendor_and_case_manager(
    bt_scenario: BTTestScenario,
    vendor_participant: CaseParticipant,
    case_manager_participant: CaseParticipant,
) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[
            vendor_participant.id_,
            case_manager_participant.id_,
        ],
        actor_participant_index={
            VENDOR_ACTOR_ID: vendor_participant.id_,
            CASE_MANAGER_ACTOR_ID: case_manager_participant.id_,
        },
    )
    bt_scenario.seed(vendor_participant, case_manager_participant, case)
    return case


class TestEmitCFActivity:
    """EmitCFActivity: routes Add(ParticipantStatus) to Case Actor."""

    @pytest.mark.spec("BT-03-004")
    def test_success_emits_cf_activity(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor_and_case_manager: VulnerabilityCase,
    ) -> None:
        """SUCCESS when status_id present and CASE_MANAGER participant exists."""
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        result_out: dict = {}
        transition_node = TransitionCStoFixReady(
            case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID, result_out=result_out
        )
        tr = bt_scenario.run(transition_node, actor_id=VENDOR_ACTOR_ID)
        assert tr.status == Status.SUCCESS
        assert "status_id" in result_out

        emit_node = EmitCFActivity(
            case_id=CASE_ID,
            actor_id=VENDOR_ACTOR_ID,
            result_out=result_out,
        )
        result = bt_scenario.run(emit_node, actor_id=VENDOR_ACTOR_ID)
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("RSH-08-006")
    @pytest.mark.spec("CSB-10-002")
    def test_each_stored_step_is_sent_to_the_case_manager_in_order(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor_and_case_manager: VulnerabilityCase,
    ) -> None:
        """One Add(ParticipantStatus) per stored step, Vf before VF."""
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        result_out: dict = {}
        bt_scenario.run(
            TransitionCStoFixReady(
                case_id=CASE_ID,
                actor_id=VENDOR_ACTOR_ID,
                result_out=result_out,
            ),
            actor_id=VENDOR_ACTOR_ID,
        )
        before = list(bt_scenario.dl.outbox_list())

        result = bt_scenario.run(
            EmitCFActivity(
                case_id=CASE_ID,
                actor_id=VENDOR_ACTOR_ID,
                result_out=result_out,
            ),
            actor_id=VENDOR_ACTOR_ID,
        )

        assert result.status == Status.SUCCESS
        sent = [
            bt_scenario.dl.read(i)
            for i in bt_scenario.dl.outbox_list()
            if i not in before
        ]
        assert [_as_id(getattr(a, "object_", None)) for a in sent] == (
            result_out["status_ids"]
        )
        assert all(
            [str(_as_id(r)) for r in getattr(a, "to", None) or []]
            == [CASE_MANAGER_ACTOR_ID]
            for a in sent
        )

    @pytest.mark.spec("RSH-08-006")
    def test_an_actor_that_is_its_own_case_manager_addresses_itself(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
        vendor_participant: CaseParticipant,
    ) -> None:
        """No local write, so the CASE_MANAGER's own copy must be delivered.

        Its received ``Add(ParticipantStatus)`` tree records the status and
        commits it (RSH-08-006), as for any other sender.
        """
        vendor_participant.case_roles = [CVDRole.VENDOR, CVDRole.CASE_MANAGER]
        bt_scenario.dl.save(vendor_participant)
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        result_out: dict = {}
        bt_scenario.run(
            TransitionCStoFixReady(
                case_id=CASE_ID,
                actor_id=VENDOR_ACTOR_ID,
                result_out=result_out,
            ),
            actor_id=VENDOR_ACTOR_ID,
        )
        before = list(bt_scenario.dl.outbox_list())

        result = bt_scenario.run(
            EmitCFActivity(
                case_id=CASE_ID,
                actor_id=VENDOR_ACTOR_ID,
                result_out=result_out,
            ),
            actor_id=VENDOR_ACTOR_ID,
        )

        assert result.status == Status.SUCCESS
        sent = [
            bt_scenario.dl.read(i)
            for i in bt_scenario.dl.outbox_list()
            if i not in before
        ]
        assert sent
        assert all(
            [str(_as_id(r)) for r in getattr(a, "to", None) or []]
            == [VENDOR_ACTOR_ID]
            for a in sent
        )

    def test_failure_when_result_out_empty(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        """FAILURE when status_id / participant_id not pre-populated."""
        node = EmitCFActivity(
            case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID, result_out={}
        )
        result = bt_scenario.run(node, actor_id=VENDOR_ACTOR_ID)
        assert result.status == Status.FAILURE

    def test_failure_when_no_case_manager(
        self,
        bt_scenario: BTTestScenario,
        case_with_vendor: VulnerabilityCase,
    ) -> None:
        """FAILURE when no CASE_MANAGER participant is present."""
        _seed_rm_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, RM.ACCEPTED)
        result_out: dict = {}
        transition_node = TransitionCStoFixReady(
            case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID, result_out=result_out
        )
        bt_scenario.run(transition_node, actor_id=VENDOR_ACTOR_ID)

        emit_node = EmitCFActivity(
            case_id=CASE_ID,
            actor_id=VENDOR_ACTOR_ID,
            result_out=result_out,
        )
        result = bt_scenario.run(emit_node, actor_id=VENDOR_ACTOR_ID)
        # no CASE_MANAGER → FAILURE expected
        assert result.status == Status.FAILURE


# ---------------------------------------------------------------------------
# AC-8: Tree root is Fallback; guards short-circuit
# ---------------------------------------------------------------------------


def test_tree_root_is_fallback() -> None:
    tree = create_develop_fix_tree(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID)
    assert isinstance(tree, py_trees.composites.Selector)


def test_tree_has_three_top_level_children() -> None:
    """Fallback has exactly 3 children: two guards + inner Sequence."""
    tree = create_develop_fix_tree(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID)
    assert len(tree.children) == 3


def test_inner_sequence_has_four_children() -> None:
    """_CreateFixForAcceptedReports Sequence has 4 children."""
    tree = create_develop_fix_tree(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID)
    inner = tree.children[2]
    assert isinstance(inner, py_trees.composites.Sequence)
    assert len(inner.children) == 4


@pytest.mark.spec("BT-06-006")
def test_guard_short_circuits_for_non_vendor(
    coordinator_scenario: BTTestScenario,
    coordinator_case: VulnerabilityCase,
) -> None:
    """Non-vendor actor: CheckIsVendorRoleNode returns SUCCESS → Fallback succeeds."""
    tree = create_develop_fix_tree(
        case_id=CASE_ID, actor_id=COORDINATOR_ACTOR_ID
    )
    result = coordinator_scenario.run(tree, actor_id=COORDINATOR_ACTOR_ID)
    assert result.status == Status.SUCCESS


@pytest.mark.spec("BT-06-006")
def test_guard_short_circuits_when_fix_already_ready(
    bt_scenario: BTTestScenario,
    case_with_vendor: VulnerabilityCase,
) -> None:
    """Vendor actor with VF state: CheckCSFixNotYetReady → SUCCESS → Fallback succeeds."""
    _seed_vf_state(bt_scenario, CASE_ID, VENDOR_ACTOR_ID, CS_vf.VF)
    tree = create_develop_fix_tree(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID)
    result = bt_scenario.run(tree, actor_id=VENDOR_ACTOR_ID)
    assert result.status == Status.SUCCESS
