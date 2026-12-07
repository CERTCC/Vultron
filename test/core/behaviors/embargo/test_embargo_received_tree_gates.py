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
"""Where the embargo received trees put their factory-owned branches.

The factory runs ``manager_effects`` last, after the ``replica_effects`` and
the declared path branches it builds among them (BT-17-008, HP-01-038).
These pin what that means for the embargo trees that had work after their
gate: the Invite tree writes its proposal index at the end of whichever arm
runs, and the Add tree's admission backfill is its gate.
"""

import py_trees
import pytest

from vultron.core.behaviors.act_key_scope import unscoped
from vultron.core.behaviors.case.nodes.path_branch import PathBranch
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.case.nodes.role_gates import CaseManagerGate
from vultron.core.behaviors.case.nodes.stub_reissue import (
    ReissueStubInvitesNode,
)
from vultron.core.behaviors.case.receive_activity_tree import received_stages
from vultron.core.behaviors.embargo.announce_teardown_tree import (
    invite_to_embargo_on_case_tree,
)
from vultron.core.behaviors.embargo.nodes import (
    AnnounceEmbargoChangeNode,
    CaptureActiveEmbargoNode,
    CommitAndApplyEmbargoActivationNode,
    IndexReceivedEmbargoProposalNode,
    ProposedEmbargoIsTheCasesNode,
)
from vultron.core.behaviors.embargo.owner_decision_tree import (
    activate_embargo_on_case_tree,
)
from vultron.core.behaviors.sync.nodes.embargo_backfill import (
    BackfillAdmittedParticipantsNode,
)
from vultron.core.use_cases.received.embargo.invite import (
    InviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.core.use_cases.received.embargo.owner_decision import (
    ActivateEmbargoOnCaseReceivedUseCase,
)

CASE_ID = "https://example.org/cases/c1"
EMBARGO_ID = "https://example.org/embargoes/e1"
INVITE_ID = "https://example.org/activities/invite1"
ACTOR_ID = "https://example.org/actors/a1"


def _invite_tree() -> py_trees.behaviour.Behaviour:
    return invite_to_embargo_on_case_tree(
        sender_rule=InviteToEmbargoOnCaseReceivedUseCase.sender_entitlement,
        case_id=CASE_ID,
        invitee_id=ACTOR_ID,
        invite_id=INVITE_ID,
        embargo_id=EMBARGO_ID,
        attributed_to=None,
        sender_actor_id=ACTOR_ID,
    )


@pytest.mark.spec("BT-17-008")
def test_invite_tree_gate_is_last_and_ends_with_the_index() -> None:
    tree = _invite_tree()

    gate = received_stages(tree)[-1]
    assert isinstance(gate, CaseManagerGate)
    assert gate.name == "AdjudicateEmbargoProposal"
    assert isinstance(
        unscoped(gate.gated_branch.children[-1]),
        IndexReceivedEmbargoProposalNode,
    )


@pytest.mark.spec("HP-01-038")
def test_invite_tree_replica_arm_is_a_declared_path_branch() -> None:
    tree = _invite_tree()

    (arm,) = [
        c for c in received_stages(tree) if c.name == "AnswerInviteOnReplica"
    ]
    assert isinstance(arm, PathBranch)
    assert arm.paths == frozenset({ReceivedPath.PARTICIPANT_REPLICA})
    body = arm.branch
    assert body.name == "AnswerInviteOnReplicaBody"
    assert isinstance(
        unscoped(body.children[-1]), IndexReceivedEmbargoProposalNode
    )


def test_invite_tree_indexes_once_per_arm() -> None:
    indexes = [
        n
        for n in _invite_tree().iterate()
        if isinstance(n, IndexReceivedEmbargoProposalNode)
    ]

    assert len(indexes) == 2


@pytest.mark.spec("BT-17-008")
def test_activate_embargo_backfill_is_the_factory_gate() -> None:
    tree = activate_embargo_on_case_tree(
        case_id=CASE_ID,
        embargo_id=EMBARGO_ID,
        sender_actor_id=ACTOR_ID,
        sender_rule=ActivateEmbargoOnCaseReceivedUseCase.sender_entitlement,
    )

    gate = received_stages(tree)[-1]
    assert isinstance(gate, CaseManagerGate)
    assert gate.name == "ActivateEmbargoOnCaseBTIfCaseManager"
    # The owner's activation is gated to the CASE_MANAGER (RSH-08-003): capture
    # the signatories bound before the write, run the ACTIVATE through the
    # lifecycle, announce a shorter revision (CM-31-030), backfill what the activation
    # admitted, then re-issue stale stub Invites (CM-11-016).
    # A seeded node sits one level below its seeding scope.
    assert [type(unscoped(n)) for n in gate.gated_branch.children] == [
        CaptureActiveEmbargoNode,
        CommitAndApplyEmbargoActivationNode,
        AnnounceEmbargoChangeNode,
        BackfillAdmittedParticipantsNode,
        ReissueStubInvitesNode,
    ]


@pytest.mark.spec("EMB-18-004")
def test_invite_tree_guards_the_proposed_embargo_is_the_cases() -> None:
    """The inline embargo routes as sent (ADR-0224), so the Invite tree reads
    the record held under its id in a precondition guard (HP-08-006)."""
    guards = [
        unscoped(node)
        for node in _invite_tree().iterate()
        if isinstance(unscoped(node), ProposedEmbargoIsTheCasesNode)
    ]
    assert guards
