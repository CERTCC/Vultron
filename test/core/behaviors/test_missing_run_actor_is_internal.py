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
"""A run with no executing actor is a wiring fault, never a refusal (#3889).

These nodes once fell back to a blank actor id when ``/actor_id`` was unset
and refused, or wrote, under it.  Each now reads the actor through
``executing_actor_id``, so the run reports an internal error and no refusal
reaches the sender (BTND-09-004, ADR-0223).  A probe ahead of the node
clears ``/actor_id``, which ``BTBridge`` always seeds.
"""

import py_trees
import pytest
from py_trees.common import Access, Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.objects import make
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, INVITE_ID, SENDER_ID
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.behaviors.case.nodes.invite_received import (
    RecordInviteTrustAnchorNode,
)
from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.behaviors.sender_entitlement.invitee import (
    SenderIsInviteeNode,
)
from vultron.core.states.rm import RM
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
)

ACTOR_ID = "https://example.org/actors/receiver"
SENDER = "https://example.org/actors/invitee"
CASE = "https://example.org/cases/no-actor-case"
INVITE = "https://example.org/invites/no-actor-invite"

pytestmark = pytest.mark.executes_as(ACTOR_ID)


class _DropActorId(py_trees.behaviour.Behaviour):
    """Clear ``/actor_id``, as a composition that never seeded it would."""

    def setup(self, **kwargs: object) -> None:
        self._bb = self.attach_blackboard_client(name=self.name)
        self._bb.register_key(key="actor_id", access=Access.WRITE)

    def update(self) -> Status:
        self._bb.actor_id = None
        return Status.SUCCESS


def _without_actor(
    node: py_trees.behaviour.Behaviour,
) -> py_trees.behaviour.Behaviour:
    root = py_trees.composites.Sequence("NoActor", memory=False)
    root.add_children([_DropActorId("DropActorId"), node])
    return root


def _assert_internal(result: BTExecutionResult) -> None:
    assert result.status is Status.FAILURE
    assert result.internal_error is True
    feedback = result.feedback_message or ""
    assert "VultronWiringError" in feedback
    # executing_actor_id's own message: the node raises the wiring error for
    # other causes too, so the type name alone does not name the source.
    assert "the run carries no executing actor_id" in feedback


@pytest.mark.spec("BTND-09-004")
def test_the_status_writer_with_no_run_actor_is_internal(
    bt_scenario: BTTestScenario,
) -> None:
    node = CreateParticipantStatusNode(
        actor_id=None,
        rm_state=RM.RECEIVED,
        vf_state=None,
        d_state=None,
        pxa_state=None,
    )
    _assert_internal(
        bt_scenario.run(_without_actor(node), actor_id=ACTOR_ID, case_id=CASE)
    )


@pytest.mark.spec("BTND-09-004")
def test_the_trust_anchor_with_no_run_actor_is_internal(
    bt_scenario: BTTestScenario,
) -> None:
    node = RecordInviteTrustAnchorNode(
        case_id=CASE,
        invitee_id=ACTOR_ID,
        case_actor_id="https://example.org/actors/case-actor",
        invite_id=INVITE,
    )
    _assert_internal(bt_scenario.run(_without_actor(node), actor_id=ACTOR_ID))


@pytest.mark.spec("BTND-09-004")
def test_the_invitee_check_with_no_run_actor_is_internal(
    bt_scenario: BTTestScenario,
) -> None:
    """The case-join Invite the sender answers is held, so the node asks
    whether this actor issued it, which needs the run actor."""
    bt_scenario.seed(
        make(
            as_Invite,
            id_=INVITE,
            actor=ACTOR_ID,
            to=[SENDER],
            object_=CASE,
            target=SENDER,
        )
    )
    node = with_act_keys(
        SenderIsInviteeNode(case_join=True),
        {INVITE_ID: INVITE, SENDER_ID: SENDER, CASE_ID: CASE},
    )
    _assert_internal(bt_scenario.run(_without_actor(node), actor_id=ACTOR_ID))
