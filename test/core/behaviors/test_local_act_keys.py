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
"""A subtree that is an act of its own keeps its per-act key writes.

``LocalActKeys`` and the clock decision stage restore every per-act key
their subtree publishes once its tick ends, so a value the subtree finds
for itself never replaces the one the enclosing tree's lookup published.
The one-source check (BT-25-011) counts nothing under such a node as a
source of the enclosing tree's keys.
"""

import py_trees
import pytest
from py_trees.common import Status
from py_trees.ports import PortInformation

from test.core.behaviors.bt_harness import BlackboardKeyProbe, BTTestScenario
from vultron.core.behaviors.act_inputs import (
    declare_inputs,
    seed_act_inputs,
)
from vultron.core.behaviors.act_keys import CASE_ID, EMBARGO_ID
from vultron.core.behaviors.case.nodes.clock_decision_stage import (
    ClockDecision,
)
from vultron.core.behaviors.helpers.ports_base import DataLayerActionWithPorts
from vultron.core.behaviors.local_act_keys import (
    LocalActKeys,
    published_keys_restored,
    with_local_act_keys,
)
from vultron.core.use_cases.triggers.requests import (
    WithdrawEmbargoTriggerRequest,
)
from vultron.errors import VultronWiringError

_INNER = "https://example.org/embargoes/inner"
_OUTER = "https://example.org/embargoes/outer"


class _PublishesEmbargoId(DataLayerActionWithPorts, register=False):
    """A lookup node that publishes ``/embargo_id`` (BT-25-009)."""

    OUTPUT_PORTS = {
        "embargo_id": PortInformation(data_type=str, required=True)
    }

    def __init__(self, name: str = "Publishes", value: str = _INNER) -> None:
        super().__init__(name=name)
        self._value = value

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"embargo_id": EMBARGO_ID.path}

    def update(self) -> Status:
        self._set_output("embargo_id", self._value)
        return Status.SUCCESS


class _Reads(py_trees.behaviour.Behaviour):
    """Records ``/embargo_id`` as it sees it, then answers *status*."""

    def __init__(self, status: Status = Status.SUCCESS) -> None:
        super().__init__(name="Reads")
        self._status = status
        self.seen: object = None

    def update(self) -> Status:
        self.seen = py_trees.blackboard.Blackboard.storage.get(EMBARGO_ID.path)
        return self._status


def _then_probe(
    *children: py_trees.behaviour.Behaviour,
) -> tuple[py_trees.behaviour.Behaviour, BlackboardKeyProbe]:
    probe = BlackboardKeyProbe(EMBARGO_ID.name)
    root = py_trees.composites.Sequence(
        name="Root", memory=False, children=[*children, probe]
    )
    return root, probe


@pytest.mark.spec("BT-25-011")
@pytest.mark.parametrize("ending", [Status.SUCCESS, Status.FAILURE])
def test_the_subtree_sees_its_value_and_the_tree_gets_its_own_back(
    bt_scenario: BTTestScenario, ending: Status
) -> None:
    reads = _Reads(ending)
    inner = py_trees.composites.Sequence(
        name="Inner", memory=False, children=[_PublishesEmbargoId(), reads]
    )
    # A Selector, so the probe runs whichever way the subtree ends.
    local = py_trees.composites.Selector(
        name="EitherWay",
        memory=False,
        children=[
            with_local_act_keys(inner),
            py_trees.behaviours.Success(name="WentOn"),
        ],
    )
    root, probe = _then_probe(
        _PublishesEmbargoId(name="Lookup", value=_OUTER), local
    )

    bt_scenario.assert_success(bt_scenario.run(root))

    assert reads.seen == _INNER
    assert probe.value == _OUTER


@pytest.mark.spec("BT-25-011")
def test_a_key_absent_before_the_subtree_is_absent_after_it(
    bt_scenario: BTTestScenario,
) -> None:
    root, probe = _then_probe(LocalActKeys(_PublishesEmbargoId()))

    bt_scenario.assert_success(bt_scenario.run(root))

    assert probe.ran
    assert probe.value is None


@pytest.mark.spec("BT-25-011")
def test_the_restored_keys_are_the_subtrees_published_keys() -> None:
    subtree = _PublishesEmbargoId()
    assert LocalActKeys(subtree).restored_act_keys() == frozenset({EMBARGO_ID})
    with published_keys_restored(subtree) as keys:
        assert keys == frozenset({EMBARGO_ID})


def _two_publishers(local: bool) -> py_trees.behaviour.Behaviour:
    own_act = _PublishesEmbargoId(name="OwnAct")
    root = py_trees.composites.Sequence(
        name="Root",
        memory=False,
        children=[
            _PublishesEmbargoId(name="Lookup", value=_OUTER),
            with_local_act_keys(own_act) if local else own_act,
        ],
    )
    return declare_inputs(root, published=[EMBARGO_ID])


_REQUEST = WithdrawEmbargoTriggerRequest(
    actor_id="https://example.org/actors/finder",
    case_id="https://example.org/cases/case-local-keys",
)


@pytest.mark.spec("BT-25-011")
def test_a_publisher_under_a_restoring_node_is_no_source_of_the_trees_key() -> (
    None
):
    """The enclosing tree's lookup stays its key's one source."""
    assert seed_act_inputs(_two_publishers(local=True), _REQUEST) == {}


@pytest.mark.spec("BT-25-011")
def test_the_same_publisher_outside_one_is_a_second_source() -> None:
    with pytest.raises(VultronWiringError, match="2 nodes"):
        seed_act_inputs(_two_publishers(local=False), _REQUEST)


@pytest.mark.spec("BT-25-011")
@pytest.mark.spec("CLP-10-025")
def test_the_clock_decision_stage_restores_what_its_subtree_publishes() -> (
    None
):
    stage = ClockDecision(name="ClockDecision", child=_PublishesEmbargoId())

    assert stage.restored_act_keys() == frozenset({EMBARGO_ID})
    assert CASE_ID not in stage.restored_act_keys()
