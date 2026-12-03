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

"""A re-run is told from a first run by the record alone (ADR-0154).

``began_in_an_earlier_run`` answers from the message's record, and
:class:`FirstRunOfMessageNode` is the condition the refusal stages ask it
through.  Each record a message can have is checked from both sides of
intake: before intake a record owed no replay in holding means a run left
it; after intake only ``HANDLED`` does, because intake writes a new message
``HELD`` and moves the record a run left to ``HANDLED``.
"""

from typing import Any

import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.core.behaviors.case.nodes.test_seen_before import (
    ACTIVITY_ID,
    RECEIVER,
    _event,
)
from test.support.act_clock import ACT_AT
from test.support.received import body_of
from vultron.core.behaviors.case.nodes.earlier_run import (
    FirstRunOfMessageNode,
)
from vultron.core.behaviors.helpers import ACTIVITY_UNAVAILABLE
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)
from vultron.core.services.received_activity import began_in_an_earlier_run
from vultron.errors import VultronWiringError


@pytest.fixture
def scenario() -> BTTestScenario:
    return BTTestScenario(actor_id=RECEIVER)


def _hold(scenario: BTTestScenario, **fields: Any) -> None:
    activity = _event().activity
    assert activity is not None
    scenario.dl.create(
        ReceivedActivityRecord(
            activity_id=ACTIVITY_ID,
            received_body=body_of(activity),
            received_at=ACT_AT,
            **fields,
        )
    )


#: (record, began in an earlier run: before intake, after intake)
_CASES = {
    "no record": (None, False, False),
    "intake's record": (
        {"stage": ReceivedStage.HELD, "replay_owed": False},
        True,
        False,
    ),
    "handled again": (
        {"stage": ReceivedStage.HANDLED, "replay_owed": False},
        True,
        True,
    ),
    "waiting": (
        {"stage": ReceivedStage.HELD, "replay_owed": True},
        False,
        False,
    ),
    "archived": ({"stage": ReceivedStage.ARCHIVED}, False, False),
}


@pytest.mark.spec("CLP-10-080")
@pytest.mark.spec("CLP-10-074")
@pytest.mark.spec("CLP-10-044")
@pytest.mark.parametrize(
    ("fields", "before", "after"), _CASES.values(), ids=list(_CASES)
)
def test_the_record_tells_a_rerun_on_each_side_of_intake(
    scenario: BTTestScenario,
    fields: dict[str, ReceivedStage | bool] | dict[str, ReceivedStage] | None,
    before: bool,
    after: bool,
) -> None:
    if fields is not None:
        _hold(scenario, **fields)

    assert (
        began_in_an_earlier_run(scenario.dl, ACTIVITY_ID, intake_ran=False)
        is before
    )
    assert (
        began_in_an_earlier_run(scenario.dl, ACTIVITY_ID, intake_ran=True)
        is after
    )


@pytest.mark.spec("CLP-10-044")
@pytest.mark.parametrize("intake_ran", [False, True])
def test_the_condition_fails_on_a_rerun_and_passes_a_first_run(
    scenario: BTTestScenario, intake_ran: bool
) -> None:
    first = scenario.run(
        FirstRunOfMessageNode(intake_ran=intake_ran), activity=_event()
    )
    _hold(scenario, stage=ReceivedStage.HANDLED)
    rerun = scenario.run(
        FirstRunOfMessageNode(intake_ran=intake_ran), activity=_event()
    )

    assert first.status == Status.SUCCESS
    assert rerun.status == Status.FAILURE


@pytest.mark.spec("ARCH-15-001")
def test_a_missing_received_event_raises_rather_than_reading_as_a_rerun(
    scenario: BTTestScenario,
) -> None:
    """FAILURE means "re-run" to a refusal stage, so a fault raises instead.

    A refusal arm fails toward admit: a fault read as a re-run would skip
    the refusal effects of a first run.
    """
    node = FirstRunOfMessageNode(intake_ran=True)
    node.datalayer = scenario.dl
    node._activity = "not-an-event"

    with pytest.raises(VultronWiringError):
        node.update()
    assert node.feedback_message == ACTIVITY_UNAVAILABLE


@pytest.mark.spec("ARCH-15-001")
def test_a_missing_datalayer_raises(scenario: BTTestScenario) -> None:
    node = FirstRunOfMessageNode(intake_ran=True)
    node.datalayer = None
    node._activity = _event()

    with pytest.raises(VultronWiringError):
        node.update()
