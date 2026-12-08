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

"""Regression: a pre-built CreateParticipantStatusNode is actor-scoped per tick.

Issue #3268: a node built once (BTND-10-004) with no ``actor_id`` (``None``)
records whichever actor is executing, as ``AddCaseActorParticipantNode``'s
bootstrap writers did when it ran them through
``BTBridge.execute_with_setup``.  ``initialise`` latches ``_actor_id`` from the
port only while it holds none, so before the fix the *first* actor's id stuck and
a second execution wrote to the first actor's participant.  ``stop`` now restores
the constructor value after every tick, making ``_actor_id`` execution-scoped.
"""

import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.participant_status import participant_status_rm_state
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.errors import VultronWiringError

# Co-hosted with the scenario's store owner, so each executes in its own store
# on the same container (BT-05-005).
ACTOR_A = "https://example.org/actors/a"
ACTOR_B = "https://example.org/actors/b"


def test_prebuilt_node_writes_to_the_executing_actor_each_tick(
    bt_scenario: BTTestScenario,
) -> None:
    """Re-using one node for two actors advances each actor's own participant.

    Both participants start auto-seeded at ``RM.START``.  One shared node
    (built with ``actor_id=None``, the pattern of the bootstrap containers) is
    executed once per actor; each must reach ``RM.RECEIVED``.  Before #3268 the
    second execution latched actor A again, leaving actor B at ``RM.START``.
    """
    case = make(VulnerabilityCase, name="reuse case", attributed_to=ACTOR_A)
    participant_a = make(
        CaseParticipant,
        id_=f"{case.id_}/participants/a",
        attributed_to=ACTOR_A,
        context=case.id_,
        case_roles=[CVDRole.COORDINATOR],
    )
    participant_b = make(
        CaseParticipant,
        id_=f"{case.id_}/participants/b",
        attributed_to=ACTOR_B,
        context=case.id_,
        case_roles=[CVDRole.COORDINATOR],
    )
    case.add_participant(participant_a)
    case.add_participant(participant_b)
    # Each actor executes in its own store (BT-05-005), so each holds a replica.
    stores = {
        actor: bt_scenario.dl.clone_for_actor(actor)
        for actor in (ACTOR_A, ACTOR_B)
    }
    for store in stores.values():
        for obj in (participant_a, participant_b, case):
            store.save(obj)

    # One node, built once (BTND-10-004) with no constructor actor_id.
    node = CreateParticipantStatusNode(
        actor_id=None,
        rm_state=RM.RECEIVED,
        vf_state=None,
        d_state=None,
        pxa_state=None,
    )
    bridge = BTBridge(datalayer=bt_scenario.dl)

    first = run_tree(bridge, node, actor_id=ACTOR_A, case_id=case.id_)
    assert first.status.name == "SUCCESS"

    # Same node object, different executing actor.
    second = run_tree(bridge, node, actor_id=ACTOR_B, case_id=case.id_)
    assert second.status.name == "SUCCESS"

    reloaded_a = stores[ACTOR_A].read(participant_a.id_)
    reloaded_b = stores[ACTOR_B].read(participant_b.id_)
    assert isinstance(reloaded_a, CaseParticipant)
    assert isinstance(reloaded_b, CaseParticipant)
    assert (
        participant_status_rm_state(reloaded_a.participant_status)
        == RM.RECEIVED
    )
    # The load-bearing assertion: actor B's write landed on actor B, not on the
    # first actor latched by the shared node.
    assert (
        participant_status_rm_state(reloaded_b.participant_status)
        == RM.RECEIVED
    )


def test_stop_restores_the_constructor_actor_id() -> None:
    """``stop`` resets ``_actor_id`` to the value handed to the constructor."""
    node = CreateParticipantStatusNode(
        actor_id=None,
        rm_state=RM.RECEIVED,
        vf_state=None,
        d_state=None,
        pxa_state=None,
    )
    node._actor_id = ACTOR_A  # simulate a latched execution
    node.stop()
    assert not CreateParticipantStatusNode._actor_id.is_latched(node)

    pinned = CreateParticipantStatusNode(
        actor_id=ACTOR_A,
        rm_state=RM.RECEIVED,
        vf_state=None,
        d_state=None,
        pxa_state=None,
    )
    pinned._actor_id = ACTOR_B
    pinned.stop()
    assert pinned._actor_id == ACTOR_A


def test_a_blank_constructor_actor_id_is_a_wiring_fault() -> None:
    """``None`` asks for the executing actor; a blank names no one (#3889)."""
    with pytest.raises(VultronWiringError, match="never blank"):
        CreateParticipantStatusNode(
            actor_id="",
            rm_state=RM.RECEIVED,
            vf_state=None,
            d_state=None,
            pxa_state=None,
        )


def test_an_unlatched_subject_is_a_wiring_fault() -> None:
    """Reading the subject before ``initialise`` latched one raises (#3889)."""
    node = CreateParticipantStatusNode(
        actor_id=None,
        rm_state=RM.RECEIVED,
        vf_state=None,
        d_state=None,
        pxa_state=None,
    )
    with pytest.raises(VultronWiringError, match="before the node"):
        _ = node._actor_id
