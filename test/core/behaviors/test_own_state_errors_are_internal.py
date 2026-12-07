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

"""A read of this actor's own expected state that finds nothing is internal.

``BTBridge`` reports only an escaping ``VultronRefusalError`` as the sender's
fault (BTND-09-004, ADR-0223).  #6922 split the classes that mixed the two
sides: a record or state this actor's own records say must exist, and which
is missing, raises an internal type.  Each test pins one split class in one
handler area: the run reports an internal error, not a refusal.
"""

import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.case_owner import CASE_OWNER_ID
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.core.behaviors.case.nodes.embargo_resolution import (
    CaseEmbargoAlreadyInitializedNode,
)
from vultron.core.behaviors.case.nodes.on_behalf_guards import (
    CheckOnBehalfTargetIsParticipantNode,
)
from vultron.core.behaviors.embargo.rsvp_stamp import (
    stamp_invite_rsvp_deadline,
)
from vultron.core.behaviors.embargo_case_file import read_embargo_case_file
from vultron.core.behaviors.helpers.object_nodes import CreateObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.report import VulnerabilityReport
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronAlreadyExistsError,
    VultronNotFoundError,
    VultronOwnRecordMissingError,
    VultronRefusalError,
    own_record_expected,
)

CASE_ID = "https://example.org/cases/own-state-001"
ACTOR_ID = "https://example.org/actors/case-manager"
TARGET_ID = "https://example.org/actors/vendor"
MISSING_PARTICIPANT = "https://example.org/participants/never-stored"

# The store follows the executing actor (ADR-0073).
pytestmark = pytest.mark.executes_as(ACTOR_ID)


@pytest.mark.spec("BTND-09-004")
def test_an_indexed_participant_record_that_is_gone_is_internal(
    bt_scenario: BTTestScenario,
) -> None:
    """ParticipantRecordUnreadableError: the case's own index names a record
    the store does not hold, so the guard does not refuse the sender."""
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Own state",
        case_participants=[MISSING_PARTICIPANT],
        actor_participant_index={TARGET_ID: MISSING_PARTICIPANT},
    )
    bt_scenario.seed(case)

    result = bt_scenario.run(
        CheckOnBehalfTargetIsParticipantNode(
            case_id=CASE_ID,
            target_actor_id=TARGET_ID,
            on_behalf_roles=[CVDRole.VENDOR],
        ),
        actor_id=ACTOR_ID,
    )

    assert result.status is Status.FAILURE
    assert result.internal_error is True
    assert "ParticipantRecordUnreadableError" in (
        result.feedback_message or ""
    )


@pytest.mark.spec("BTND-09-004")
def test_an_unreadable_case_in_the_embargo_init_guard_is_internal(
    bt_scenario: BTTestScenario,
) -> None:
    """BtNodePreconditionError's split: the case this delivery creates or
    reuses is this actor's own, so a case it cannot read is internal."""
    result = bt_scenario.run(
        CaseEmbargoAlreadyInitializedNode(),
        actor_id=ACTOR_ID,
        case_id="https://example.org/cases/absent",
    )

    assert result.status is Status.FAILURE
    assert result.internal_error is True
    assert "VultronOwnStateError" in (result.feedback_message or "")


@pytest.mark.spec("BTND-09-004")
def test_a_missing_own_case_file_is_not_a_refusal(
    bt_scenario: BTTestScenario,
) -> None:
    """VultronNotFoundError's split: every caller reads the case first."""
    with pytest.raises(VultronOwnRecordMissingError) as raised:
        read_embargo_case_file(bt_scenario.dl, CASE_ID)

    assert not isinstance(raised.value, VultronRefusalError)
    assert raised.value.resource_id == CASE_ID


@pytest.mark.spec("BTND-09-004")
def test_a_missing_own_embargo_to_stamp_is_not_a_refusal(
    bt_scenario: BTTestScenario,
) -> None:
    """The CASE_MANAGER relays an embargo it holds itself."""
    with pytest.raises(VultronOwnRecordMissingError) as raised:
        stamp_invite_rsvp_deadline(
            bt_scenario.dl, "urn:embargo:never-stored", days_from_now(1)
        )

    assert not isinstance(raised.value, VultronRefusalError)


def test_own_record_expected_turns_a_not_found_into_our_own_fault() -> None:
    """The shared lookup stays a refusal; the caller that knows the id is
    its own says so."""
    with pytest.raises(VultronOwnRecordMissingError) as raised:
        with own_record_expected():
            raise VultronNotFoundError("EmbargoEvent", "urn:embargo:1")

    assert not isinstance(raised.value, VultronRefusalError)
    assert raised.value.resource_type == "EmbargoEvent"
    assert isinstance(raised.value.__cause__, VultronNotFoundError)


def test_a_duplicate_create_is_not_a_refusal(
    bt_scenario: BTTestScenario,
) -> None:
    """VultronAlreadyExistsError: the store cannot tell whose id collided,
    so an escaping one is this actor's own fault."""
    report = make(
        VulnerabilityReport,
        id_="https://example.org/reports/dup-001",
        attributed_to=TARGET_ID,
        content="a duplicate",
    )
    bt_scenario.seed(report)

    with pytest.raises(VultronAlreadyExistsError) as raised:
        bt_scenario.dl.create(report)

    assert not isinstance(raised.value, VultronRefusalError)


def test_create_object_still_fails_a_duplicate_create(
    bt_scenario: BTTestScenario,
) -> None:
    """``CreateObject`` names a duplicate a domain FAILURE in its contract;
    the class moving off the refusal side does not turn it into a crash."""
    record = {"id_": "https://example.org/notes/dup-001", "type_": "Note"}
    first = bt_scenario.run(
        CreateObject("Note", dict(record)), actor_id=ACTOR_ID
    )
    bt_scenario.assert_success(first)

    second = bt_scenario.run(
        CreateObject("Note", dict(record)), actor_id=ACTOR_ID
    )

    bt_scenario.assert_failure(second, reason="Error creating object")
