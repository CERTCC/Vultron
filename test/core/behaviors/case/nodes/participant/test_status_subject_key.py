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

"""A status writer that reads its subject from the blackboard (BT-25-003).

A parent composing :class:`CreateParticipantStatusNode` as a child, with the
subject found only at run time, builds it with ``subject_key``: the writer
reads the subject from that key on every tick, so one built writer records
whichever subject each tick names, and an absent subject is a wiring fault.
"""

from typing import Any

import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.objects import make
from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.participant_status import participant_status_rm_state
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.errors import VultronWiringError

ACTOR_A = "https://example.org/actors/subject-a"
ACTOR_B = "https://example.org/actors/subject-b"
KEY = "probe_status_subject"


def _writer() -> CreateParticipantStatusNode:
    return CreateParticipantStatusNode(
        actor_id=None,
        rm_state=RM.RECEIVED,
        vf_state=None,
        d_state=None,
        pxa_state=None,
        subject_key=KEY,
    )


def _seed(bt_scenario: BTTestScenario) -> VulnerabilityCase:
    case = make(VulnerabilityCase, name="subject case", attributed_to=ACTOR_A)
    for actor_id in (ACTOR_A, ACTOR_B):
        participant = make(
            CaseParticipant,
            id_=f"{case.id_}/participants/{actor_id.rsplit('/', 1)[-1]}",
            attributed_to=actor_id,
            context=case.id_,
            case_roles=[CVDRole.COORDINATOR],
        )
        case.add_participant(participant)
        bt_scenario.seed(participant)
    bt_scenario.seed(case)
    return case


def _rm_states(
    bt_scenario: BTTestScenario, case: VulnerabilityCase, actor_id: str
) -> list[RM]:
    stored = bt_scenario.dl.read(case.actor_participant_index[actor_id])
    assert isinstance(stored, CaseParticipant)
    return [
        participant_status_rm_state(ps) for ps in stored.participant_statuses
    ]


@pytest.mark.spec("BT-25-003")
def test_one_writer_records_the_subject_each_tick_names(
    bt_scenario: BTTestScenario,
) -> None:
    case = _seed(bt_scenario)
    writer = _writer()

    for actor_id in (ACTOR_A, ACTOR_B):
        bt_scenario.assert_success(
            bt_scenario.run(writer, case_id=case.id_, **{KEY: actor_id})
        )

    assert _rm_states(bt_scenario, case, ACTOR_A)[-1] is RM.RECEIVED
    assert _rm_states(bt_scenario, case, ACTOR_B)[-1] is RM.RECEIVED


@pytest.mark.spec("BT-25-003")
@pytest.mark.parametrize(
    "subject",
    [None, "", "   ", 42],
    ids=["absent", "empty", "blank", "not-a-string"],
)
def test_a_missing_subject_is_a_wiring_fault(
    bt_scenario: BTTestScenario, subject: object
) -> None:
    """No subject on the key is the tree's fault, never a refusal."""
    case = _seed(bt_scenario)
    before = _rm_states(bt_scenario, case, ACTOR_A)
    seeded: dict[str, Any] = {} if subject is None else {KEY: subject}

    result = bt_scenario.run(_writer(), case_id=case.id_, **seeded)

    assert result.status == Status.FAILURE
    assert result.internal_error
    assert "no subject on" in result.feedback_message
    assert _rm_states(bt_scenario, case, ACTOR_A) == before


@pytest.mark.parametrize(
    ("actor_id", "subject_key"),
    [(ACTOR_A, KEY), (None, ""), (None, "/probe_status_subject")],
    ids=["two-channels", "empty-key", "absolute-key"],
)
def test_a_subject_key_takes_no_constructor_subject(
    actor_id: str | None, subject_key: str
) -> None:
    """Two channels for one value, or a key the port cannot bind, is wiring."""
    with pytest.raises(VultronWiringError, match="subject_key"):
        CreateParticipantStatusNode(
            actor_id=actor_id,
            rm_state=RM.RECEIVED,
            vf_state=None,
            d_state=None,
            pxa_state=None,
            subject_key=subject_key,
        )
