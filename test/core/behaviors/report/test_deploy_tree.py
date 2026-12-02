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
"""Tests for the deploy-tree combinator factory (issue #1985, BT-20-005).

Covers all acceptance criteria:

- AC-1: ``deploy_tree.py`` with ``create_deploy_tree(case_id, actor_id,
  fix_call_out, mitigation_call_out)`` building a ``DeployOrMitigateBT``
  Fallback with the fix arm first.
- AC-2: Fix arm delegates to ``create_deploy_fix_tree``; mitigation arm
  delegates to ``create_deploy_mitigation_tree``.
- AC-3: Unit tests covering tree structure and factory delegation.
"""

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.core.behaviors.call_out import unwrap_call_out
from vultron.core.behaviors.call_out.bundles.deploy_fix import (
    DEPLOY_FIX_DETERMINISTIC,
    DeployFixCallOutBundle,
)
from vultron.core.behaviors.call_out.bundles.deploy_mitigation import (
    DEPLOY_MITIGATION_DETERMINISTIC,
    DeployMitigationCallOutBundle,
)
from vultron.core.behaviors.call_out.nodes import AlwaysFail, AlwaysSucceed
from vultron.core.behaviors.report.deploy_fix_tree import (
    create_deploy_fix_tree,
)
from vultron.core.behaviors.report.deploy_mitigation_tree import (
    create_deploy_mitigation_tree,
)
from vultron.core.behaviors.report.deploy_tree import create_deploy_tree
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import DDimension, RmDimension, VfDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_d, CS_vf
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole

CASE_ID = "https://example.org/cases/test-deploy-combinator-001"
ACTOR_ID = "https://example.org/actors/deployer-combinator-001"
DEPLOYER_ACTOR_ID = ACTOR_ID


# ---------------------------------------------------------------------------
# AC-1: Tree structure — root is Fallback named "DeployOrMitigateBT" with 2 arms
# ---------------------------------------------------------------------------


def test_create_deploy_tree_returns_behaviour() -> None:
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    assert isinstance(tree, py_trees.behaviour.Behaviour)


def test_create_deploy_tree_root_name() -> None:
    """Root Fallback is named 'DeployOrMitigateBT' (AC-1)."""
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    assert tree.name == "DeployOrMitigateBT"


def test_root_selector_has_no_memory() -> None:
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    assert isinstance(tree, py_trees.composites.Selector)
    assert tree.memory is False


def test_tree_root_is_fallback() -> None:
    """Root node is a py_trees Selector (Fallback) (AC-1)."""
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    assert isinstance(tree, py_trees.composites.Selector)


def test_tree_has_exactly_two_arms() -> None:
    """DeployOrMitigateBT has exactly two children: fix arm then mitigation arm (AC-1)."""
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    assert len(tree.children) == 2


def test_fix_arm_is_first() -> None:
    """Fix arm (DeployFixBT) is child[0] — preferred over mitigation (AC-1)."""
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    assert tree.children[0].name == "DeployFixBT"


def test_mitigation_arm_is_second() -> None:
    """Mitigation arm (DeployMitigationBT) is child[1] — fallback (AC-1)."""
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    assert tree.children[1].name == "DeployMitigationBT"


# ---------------------------------------------------------------------------
# AC-2: Fix arm delegates to create_deploy_fix_tree;
#        mitigation arm delegates to create_deploy_mitigation_tree
# ---------------------------------------------------------------------------


def test_fix_arm_matches_standalone_deploy_fix_tree() -> None:
    """Fix arm has the same structure as a standalone create_deploy_fix_tree (AC-2)."""
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    standalone = create_deploy_fix_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    assert tree.children[0].name == standalone.name
    assert len(tree.children[0].children) == len(standalone.children)


def test_mitigation_arm_matches_standalone_deploy_mitigation_tree() -> None:
    """Mitigation arm has the same structure as a standalone create_deploy_mitigation_tree (AC-2)."""
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    standalone = create_deploy_mitigation_tree(
        case_id=CASE_ID, actor_id=ACTOR_ID
    )
    assert tree.children[1].name == standalone.name
    assert len(tree.children[1].children) == len(standalone.children)


# ---------------------------------------------------------------------------
# AC-2 / AC-3: Bundle injection — fix_call_out and mitigation_call_out are forwarded
# ---------------------------------------------------------------------------


def test_fix_call_out_bundle_forwarded_to_fix_arm() -> None:
    """fix_call_out bundle is forwarded to the fix arm (AC-2)."""
    sentinel = {"called": False}

    def custom_deploy_fix(name: str) -> py_trees.behaviour.Behaviour:
        sentinel["called"] = True
        return AlwaysSucceed(name)

    bundle = DeployFixCallOutBundle(
        deploy_fix_factory=custom_deploy_fix,  # type: ignore[arg-type]
    )
    create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID, fix_call_out=bundle)
    assert sentinel["called"]


def test_mitigation_call_out_bundle_forwarded_to_mitigation_arm() -> None:
    """mitigation_call_out bundle is forwarded to the mitigation arm (AC-2)."""
    sentinel = {"called": False}

    def custom_mitigation_deployed(name: str) -> py_trees.behaviour.Behaviour:
        sentinel["called"] = True
        return AlwaysFail(name)

    bundle = DeployMitigationCallOutBundle(
        mitigation_deployed_factory=custom_mitigation_deployed,  # type: ignore[arg-type]
    )
    create_deploy_tree(
        case_id=CASE_ID, actor_id=ACTOR_ID, mitigation_call_out=bundle
    )
    assert sentinel["called"]


def test_default_bundles_are_deterministic_singletons() -> None:
    """Default call_out=None uses DETERMINISTIC singletons for both arms (AC-3).

    Checks only what the combinator owns: that the fix arm contains a
    "DeployFix" node backed by AlwaysFail (p=0.10 ceiling) and the mitigation
    arm's first child is named "MitigationDeployed" and is AlwaysFail
    (p=0.25 floor).  Uses name-based lookup so adding guards inside either
    subtree does not silently misdirect the assertion.
    """
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    fix_arm = tree.children[0]
    mit_arm = tree.children[1]

    # Fix arm: locate DeployFix call-out node by name, verify AlwaysFail
    deploy_if_ready = next(
        c for c in fix_arm.children if c.name == "_DeployFixIfReady"
    )
    deploy_fix_node = next(
        c for c in deploy_if_ready.children if c.name == "DeployFix"
    )
    assert isinstance(unwrap_call_out(deploy_fix_node), AlwaysFail)

    # Mitigation arm: MitigationDeployed is arm's first child (direct Fallback child)
    assert mit_arm.children[0].name == "MitigationDeployed"
    assert isinstance(unwrap_call_out(mit_arm.children[0]), AlwaysFail)


def test_explicit_deterministic_bundles_accepted() -> None:
    """Passing DETERMINISTIC singletons explicitly produces the same tree (AC-3)."""
    tree = create_deploy_tree(
        case_id=CASE_ID,
        actor_id=ACTOR_ID,
        fix_call_out=DEPLOY_FIX_DETERMINISTIC,
        mitigation_call_out=DEPLOY_MITIGATION_DETERMINISTIC,
    )
    assert isinstance(tree, py_trees.behaviour.Behaviour)
    assert tree.name == "DeployOrMitigateBT"


# ---------------------------------------------------------------------------
# AC-3: Fallback ordering — fix arm is tried before mitigation arm
# ---------------------------------------------------------------------------


def test_both_bundles_are_invoked_during_construction() -> None:
    """Both fix and mitigation bundles are called when the tree is built (AC-2/3).

    Verifies that `fix_call_out` and `mitigation_call_out` are each forwarded
    to their respective subtree factories during construction — confirmed by
    sentinel dicts in custom factory functions.

    """
    fix_invoked = {"called": False}
    mit_invoked = {"called": False}

    def tracking_deploy_fix(name: str) -> py_trees.behaviour.Behaviour:
        fix_invoked["called"] = True
        return AlwaysSucceed(name)

    def tracking_mitigation_deployed(
        name: str,
    ) -> py_trees.behaviour.Behaviour:
        mit_invoked["called"] = True
        return AlwaysFail(name)

    fix_bundle = DeployFixCallOutBundle(
        deploy_fix_factory=tracking_deploy_fix,  # type: ignore[arg-type]
    )
    mit_bundle = DeployMitigationCallOutBundle(
        mitigation_deployed_factory=tracking_mitigation_deployed,  # type: ignore[arg-type]
    )

    create_deploy_tree(
        case_id=CASE_ID,
        actor_id=ACTOR_ID,
        fix_call_out=fix_bundle,
        mitigation_call_out=mit_bundle,
    )

    assert fix_invoked["called"]
    assert mit_invoked["called"]


def test_tree_ascii_contains_both_arm_names() -> None:
    """ASCII tree representation includes both subtree root names (AC-3)."""
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=ACTOR_ID)
    tree_str = py_trees.display.ascii_tree(tree)
    assert "DeployFixBT" in tree_str
    assert "DeployMitigationBT" in tree_str


# ---------------------------------------------------------------------------
# AC-4 (issue #2002): Tick-level Fallback ordering — DataLayer integration
# ---------------------------------------------------------------------------


@pytest.fixture
def deployer_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/deployer-comb-cp-001",
        attributed_to=DEPLOYER_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.DEPLOYER],
    )


@pytest.fixture
def case_with_deployer(
    bt_scenario: BTTestScenario,
    deployer_participant: CaseParticipant,
) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Deploy Combinator Case",
        case_participants=[deployer_participant.id_],
        actor_participant_index={DEPLOYER_ACTOR_ID: deployer_participant.id_},
    )
    bt_scenario.seed(deployer_participant, case)
    return case


def _seed_status(
    bt_scenario: BTTestScenario,
    case_id: str,
    actor_id: str,
    rm: RM = RM.ACCEPTED,
    vf: CS_vf | None = CS_vf.VF,
    d: CS_d | None = None,
) -> None:
    """Seed a ParticipantStatus record with the given RM, vf, and d states."""
    status = make(
        ParticipantStatus,
        context=case_id,
        attributed_to=actor_id,
        rm=RmDimension(state=rm),
        vf=VfDimension(state=vf) if vf is not None else None,
        d=DDimension(state=d) if d is not None else None,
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


def test_fix_arm_success_skips_mitigation_arm(
    bt_scenario: BTTestScenario,
    case_with_deployer: VulnerabilityCase,
) -> None:
    """Fix arm succeeds via CSinStateFixDeployed → DeployMitigationBT never ticked (issue #2002 AC-1).

    Seeds VFD participant status so the fix arm's early-exit guard (arm 0 of
    DeployFixBT) returns SUCCESS.  The Selector short-circuits: child[1]
    (DeployMitigationBT) is never ticked and its status remains INVALID.
    """
    _seed_status(
        bt_scenario, CASE_ID, DEPLOYER_ACTOR_ID, vf=CS_vf.VF, d=CS_d.D
    )
    tree = create_deploy_tree(case_id=CASE_ID, actor_id=DEPLOYER_ACTOR_ID)
    result = bt_scenario.run(tree, actor_id=DEPLOYER_ACTOR_ID)
    assert result.status == Status.SUCCESS
    assert tree.children[1].status == Status.INVALID


def test_all_fix_arms_fail_mitigation_arm_rescues(
    bt_scenario: BTTestScenario,
    case_with_deployer: VulnerabilityCase,
) -> None:
    """All four fix arms fail → DeployMitigationBT ticks and succeeds (issue #2002 AC-2).

    Seed VFd + RM ACCEPTED so:
      - arm 0 (CSinStateFixDeployed): FAILURE (not VFD state)
      - arm 1 (_ShouldStayInRmDeferred): FAILURE (RM ACCEPTED, not DEFERRED)
      - arm 2 (_DeployFixIfReady): FAILURE (DETERMINISTIC DeployFix=AlwaysFail)
      - arm 3 (_MonitorDeploymentIfDesired): FAILURE (MonitoringRequirement overridden to AlwaysFail)

    With all fix arms failing, the combinator falls through to DeployMitigationBT.
    The DETERMINISTIC mitigation bundle succeeds via _DeployMitigationIfAvailable.
    """
    _seed_status(
        bt_scenario, CASE_ID, DEPLOYER_ACTOR_ID, rm=RM.ACCEPTED, vf=CS_vf.VF
    )

    fix_bundle = DeployFixCallOutBundle(
        monitoring_requirement_factory=AlwaysFail,
    )
    tree = create_deploy_tree(
        case_id=CASE_ID,
        actor_id=DEPLOYER_ACTOR_ID,
        fix_call_out=fix_bundle,
    )
    result = bt_scenario.run(tree, actor_id=DEPLOYER_ACTOR_ID)
    assert result.status == Status.SUCCESS
    assert tree.children[0].status == Status.FAILURE
    assert tree.children[1].status == Status.SUCCESS
