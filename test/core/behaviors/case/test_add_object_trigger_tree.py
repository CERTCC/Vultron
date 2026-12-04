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
"""The add-object trigger's classification and pending-repeat nodes.

``ClassifyAddedObjectNode`` refuses an ``Add`` no receiver routes as an
addition to the case (TRIG-10-001), and ``AddIsPendingRepeatNode`` answers
a repeat still pending (SYNC-11-002); both need what the trigger seeds.
"""

import logging
from unittest.mock import patch

import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.act_runner import run_tree
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.add_object_trigger_tree import (
    SEMANTICS_KEY,
    AddIsPendingRepeatNode,
    ClassifyAddedObjectNode,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.errors import (
    VultronActivityConstructionError,
    VultronNotFoundError,
    VultronValidationError,
    VultronWiringError,
)

CASE_ID = "https://example.org/cases/c-1"
OBJECT_ID = "https://example.org/objects/o-1"


def _classify(
    bt_scenario: BTTestScenario, error: Exception
) -> dict[str, object]:
    """Run the classification with the port raising *error*."""
    out: dict[str, object] = {}
    with patch.object(
        TriggerActivityAdapter,
        "add_object_to_case_semantics",
        side_effect=error,
    ):
        result = bt_scenario.run(
            ClassifyAddedObjectNode(out), case_id=CASE_ID, object_id=OBJECT_ID
        )
    bt_scenario.assert_failure(result)
    return out


@pytest.mark.spec("TRIG-10-001")
def test_an_object_with_no_wire_form_is_refused_as_a_bad_request(
    bt_scenario: BTTestScenario,
) -> None:
    out = _classify(
        bt_scenario, VultronActivityConstructionError("is not an AS2 object")
    )

    error = out["error"]
    assert isinstance(error, VultronValidationError)
    assert "is not an AS2 object" in str(error)
    assert SEMANTICS_KEY not in out


@pytest.mark.spec("TRIG-10-001")
@pytest.mark.parametrize(
    "error",
    [
        VultronValidationError("no receiver adds this type"),
        VultronNotFoundError("AS2Object", OBJECT_ID),
    ],
    ids=["refused-type", "not-found"],
)
def test_a_classification_refusal_is_the_trigger_error(
    bt_scenario: BTTestScenario,
    error: Exception,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Recorded as is, and logged as a refusal, never a WARNING fault."""
    with caplog.at_level(logging.DEBUG, logger="vultron"):
        out = _classify(bt_scenario, error)

    assert out["error"] is error
    lines = [
        record
        for record in caplog.records
        if record.name.endswith(".ClassifyAddedObjectNode")
    ]
    assert [r for r in lines if r.levelno >= logging.WARNING] == []
    assert [
        r
        for r in lines
        if r.levelno == logging.DEBUG and str(error) in r.getMessage()
    ]


def test_classification_without_a_trigger_port_is_a_fault(
    bt_scenario: BTTestScenario,
) -> None:
    """No port to classify through is our wiring, not the client's error."""
    out: dict[str, object] = {}

    result = run_tree(
        BTBridge(datalayer=bt_scenario.dl),
        tree=ClassifyAddedObjectNode(out),
        actor_id=bt_scenario.actor_id,
        case_id=CASE_ID,
        object_id=OBJECT_ID,
    )

    assert result.status.name == "FAILURE"
    assert "no TriggerActivityPort" in result.feedback_message
    assert "error" not in out


@pytest.mark.parametrize(
    "result_out",
    [{}, {SEMANTICS_KEY: "not-semantics"}],
    ids=["unclassified", "wrong-type"],
)
def test_a_pending_check_with_no_classified_add_is_a_wiring_fault(
    result_out: dict[str, object],
) -> None:
    node = AddIsPendingRepeatNode(result_out)
    node.actor_id = "https://example.org/actors/vendor"

    with pytest.raises(VultronWiringError, match="ClassifyAddedObjectNode"):
        node.update()


def test_a_pending_check_with_no_executing_actor_is_a_wiring_fault() -> None:
    node = AddIsPendingRepeatNode(
        {SEMANTICS_KEY: MessageSemantics.ADD_REPORT_TO_CASE}
    )

    with pytest.raises(VultronWiringError, match="no executing actor"):
        node.update()
