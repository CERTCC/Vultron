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
"""The content-offer nodes refuse a run wired without what they read.

Each is a wiring fault, never a protocol outcome (BT-25-008): a run that
names no offer, carries no offered record, or has no store to read the
offer from.
"""

import py_trees
import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.case.nodes.content_offer import (
    ApplyAdmittedCaseContentNode,
)
from vultron.core.behaviors.case.nodes.content_offer_guards import (
    OfferIsNotARepeatNode,
)
from vultron.core.models.case_content_offer import CASE_CONTENT_OFFER_KINDS
from vultron.errors import VultronWiringError

_CASE = "https://example.org/cases/content-offer-nodes"


def _wiring_error(
    bt_scenario: BTTestScenario, node: py_trees.behaviour.Behaviour
) -> str:
    result = bt_scenario.run(with_act_keys(node, {CASE_ID: _CASE}))
    assert result.internal_error is True
    (error,) = result.errors or []
    assert "VultronWiringError" in error
    return error


@pytest.mark.spec("BT-25-008")
def test_a_decision_node_refuses_a_run_that_names_no_offer(
    bt_scenario: BTTestScenario,
) -> None:
    error = _wiring_error(bt_scenario, ApplyAdmittedCaseContentNode())
    assert "names no offer" in error


@pytest.mark.spec("BT-25-008")
def test_the_repeat_guard_refuses_a_run_carrying_no_offered_record(
    bt_scenario: BTTestScenario,
) -> None:
    kind = next(iter(CASE_CONTENT_OFFER_KINDS.values()))
    error = _wiring_error(bt_scenario, OfferIsNotARepeatNode(kind))
    assert "no offered record" in error


def test_a_decision_node_with_no_store_cannot_read_its_offer() -> None:
    node = ApplyAdmittedCaseContentNode()
    node.offer_id = f"{_CASE}/offers/o1"
    with pytest.raises(VultronWiringError, match="no datalayer"):
        node._recorded_offer()
