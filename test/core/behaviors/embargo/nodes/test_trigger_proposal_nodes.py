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

"""The propose trigger's admission guard and the manager's own-proposal index."""

import py_trees
import pytest

from test.core.behaviors.embargo.nodes.conftest import (
    make_case_and_embargo,
    setup_blackboard,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, EMBARGO_ID, INVITE_ID
from vultron.core.behaviors.embargo.nodes import (
    COMMITTED_ACTIVITY_KEY,
    IndexOwnEmbargoProposalNode,
    ValidateEmbargoProposalStateNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.states.em import EM
from vultron.errors import VultronInvalidStateTransitionError

ACTOR = "https://test.example/api/v2/actors/test-actor"


def _store_with_case(suffix: str, em_state: EM) -> tuple[SqliteDataLayer, str]:
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=ACTOR)
    case, _embargo = make_case_and_embargo(suffix, em_state=em_state)
    dl.create(case)
    setup_blackboard(dl)
    return dl, case.id_


def _tick(node: py_trees.behaviour.Behaviour) -> py_trees.common.Status:
    bt = py_trees.trees.BehaviourTree(root=node)
    bt.setup()
    bt.tick()
    return node.status


@pytest.mark.spec("EP-09-001")
@pytest.mark.parametrize(
    "em_state", [EM.NONE, EM.PROPOSED, EM.ACTIVE, EM.REVISE]
)
def test_proposal_state_guard_admits_every_state_but_exited(
    em_state: EM,
) -> None:
    _dl, case_id = _store_with_case(f"admit-{em_state.name}", em_state)
    result_out: dict[str, object] = {}

    status = _tick(
        ValidateEmbargoProposalStateNode(
            case_id=case_id, result_out=result_out
        )
    )

    assert status == py_trees.common.Status.SUCCESS
    assert "error" not in result_out


@pytest.mark.spec("EP-09-001")
def test_proposal_state_guard_refuses_exited_with_an_error() -> None:
    _dl, case_id = _store_with_case("refuse-exited", EM.EXITED)
    result_out: dict[str, object] = {}

    status = _tick(
        ValidateEmbargoProposalStateNode(
            case_id=case_id, result_out=result_out
        )
    )

    assert status == py_trees.common.Status.FAILURE
    assert isinstance(result_out["error"], VultronInvalidStateTransitionError)


@pytest.mark.spec("ID-04-005")
def test_index_own_proposal_records_the_committed_proposal() -> None:
    dl, case_id = _store_with_case("index-own", EM.PROPOSED)
    embargo_id = f"{case_id}/embargo_events/e2"
    proposal_id = f"{case_id}/proposals/p2"
    result_out: dict[str, object] = {COMMITTED_ACTIVITY_KEY: proposal_id}

    status = _tick(
        with_act_keys(
            IndexOwnEmbargoProposalNode(result_out=result_out),
            {CASE_ID: case_id, EMBARGO_ID: embargo_id},
        )
    )

    assert status == py_trees.common.Status.SUCCESS
    case = dl.read(case_id)
    assert isinstance(case, VulnerabilityCase)
    assert case.pending_embargo_proposal_index[embargo_id] == proposal_id


def test_index_own_proposal_raises_without_a_committed_proposal() -> None:
    """A missing id is a fault in the tree, not a refusal (BT-14-001)."""
    _dl, case_id = _store_with_case("index-missing", EM.PROPOSED)
    node = with_act_keys(
        IndexOwnEmbargoProposalNode(result_out={}),
        {CASE_ID: case_id, EMBARGO_ID: f"{case_id}/embargo_events/e2"},
    )
    bt = py_trees.trees.BehaviourTree(root=node)
    bt.setup()

    with pytest.raises(RuntimeError, match="no committed proposal id"):
        bt.tick()


@pytest.mark.spec("ID-04-005")
def test_index_received_proposal_records_the_invite() -> None:
    from vultron.core.behaviors.embargo.nodes import (
        IndexReceivedEmbargoProposalNode,
    )

    dl, case_id = _store_with_case("index-recv", EM.PROPOSED)
    embargo_id = f"{case_id}/embargo_events/e3"
    invite_id = f"{case_id}/invites/i3"

    status = _tick(
        with_act_keys(
            IndexReceivedEmbargoProposalNode(),
            {CASE_ID: case_id, EMBARGO_ID: embargo_id, INVITE_ID: invite_id},
        )
    )

    assert status == py_trees.common.Status.SUCCESS
    case = dl.read(case_id)
    assert isinstance(case, VulnerabilityCase)
    assert case.pending_embargo_proposal_index[embargo_id] == invite_id


def test_index_received_proposal_tolerates_a_case_not_held() -> None:
    """A partial replica keeps the Invite and indexes nothing (ADR-0087)."""
    from vultron.core.behaviors.embargo.nodes import (
        IndexReceivedEmbargoProposalNode,
    )

    _store_with_case("index-recv-none", EM.PROPOSED)
    status = _tick(
        with_act_keys(
            IndexReceivedEmbargoProposalNode(),
            {
                CASE_ID: "https://example.org/cases/not-held",
                EMBARGO_ID: "urn:e",
                INVITE_ID: "urn:i",
            },
        )
    )
    assert status == py_trees.common.Status.SUCCESS


@pytest.mark.spec("EP-08-003")
def test_index_received_proposal_succeeds_without_indexing_a_decided_one() -> (
    None
):
    """An Invite for a decided proposal is stored, its proposal not indexed."""
    from test.support.embargo_register import activate
    from vultron.core.behaviors.embargo.nodes import (
        IndexReceivedEmbargoProposalNode,
    )

    dl, case_id = _store_with_case("index-recv-decided", EM.NONE)
    embargo_id = f"{case_id}/embargo_events/decided"
    case = dl.read_case(case_id)
    assert case is not None
    activate(case, embargo_id)
    dl.save(case)
    node = IndexReceivedEmbargoProposalNode()

    status = _tick(
        with_act_keys(
            node,
            {
                CASE_ID: case_id,
                EMBARGO_ID: embargo_id,
                INVITE_ID: "urn:late-invite",
            },
        )
    )

    assert status == py_trees.common.Status.SUCCESS
    assert "not indexed" in (node.feedback_message or "")
    stored = dl.read_case(case_id)
    assert stored is not None
    assert stored.pending_embargo_proposal_index == {}
