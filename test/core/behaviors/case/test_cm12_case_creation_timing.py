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
"""What a case holds before its creation goes out (CM-12-002, CM-12-004).

CM-12-004's default embargo is CM-14-010's, so its tests carry both.

The CASE_MANAGER creates the case when it accepts the report receiver's
``Create(CaseProposal)`` (CM-12-001, CP-09-001), so each test runs
``CreateCaseProposalReceivedUseCase`` as the inbox does, in one act
(:func:`~test.support.case_creation.accept_case_proposal`).  What matters is
that the records are present before the ``Create(VulnerabilityCase)`` goes
out, not the order they were written in (CM-14-001), so each test reads the
case as it stood when the ``Create`` was queued
(:class:`~test.support.case_creation.StateAtCreate`) and the case that
``Create`` carries.
"""

from datetime import datetime, timedelta

import pytest

from test.support.case_creation import (
    ACTOR_DEFAULT,
    MANAGER,
    OWNER,
    PROTOCOL_DEFAULT,
    REPORTER,
    CaseCreation,
    accept_case_proposal,
)
from vultron.core.models._helpers import now_utc
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole


def _create_case(
    *,
    with_policy: bool = False,
    exploit_public: bool = False,
    at: datetime | None = None,
) -> CaseCreation:
    """Accept the proposal (see :func:`accept_case_proposal`); it applies."""
    creation = accept_case_proposal(
        with_policy=with_policy, exploit_public=exploit_public, at=at
    )
    assert creation.result.disposition is HandlerDisposition.APPLIED, (
        creation.result.reason
    )
    return creation


@pytest.mark.spec("CM-12-002")
def test_the_create_goes_out_with_the_owner_and_the_reporter_records() -> None:
    """Both initial records exist when the ``Create`` is queued, and it
    carries them.

    The CASE_MANAGER's own record, which ADR-0041 adds when it is not the
    receiver, is a third record; the two the creation makes for the
    parties it knows at receipt are the Case Owner's and the reporter's.
    """
    at_create = _create_case().at_create()

    assert set(at_create.records) == {MANAGER, OWNER, REPORTER}
    owner = at_create.records[OWNER]
    reporter = at_create.records[REPORTER]
    assert CVDRole.CASE_OWNER in owner.case_roles
    assert [s.rm.state for s in owner.participant_statuses if s.rm] == [
        RM.RECEIVED
    ]
    assert CVDRole.REPORTER in reporter.case_roles
    assert [s.rm.state for s in reporter.participant_statuses if s.rm] == [
        RM.ACCEPTED
    ]


@pytest.mark.spec("CM-12-002")
def test_the_create_carries_the_owner_and_the_reporter_records() -> None:
    """The records travel inline, with their roles and RM states as stored."""
    carried = _create_case().carried_records()

    assert {OWNER, REPORTER} <= set(carried)
    for actor, role, state in (
        (OWNER, "case_owner", "RECEIVED"),
        (REPORTER, "reporter", "ACCEPTED"),
    ):
        assert role in carried[actor]["caseRoles"]
        assert [
            s["rmState"] for s in carried[actor]["participantStatuses"]
        ] == [state]


@pytest.mark.spec("CM-12-004")
@pytest.mark.spec("CM-14-010")
@pytest.mark.parametrize(
    ("with_policy", "expected_duration"),
    [
        pytest.param(True, ACTOR_DEFAULT, id="actor-default"),
        pytest.param(False, PROTOCOL_DEFAULT, id="protocol-default"),
    ],
)
def test_an_eligible_case_starts_under_the_default_embargo(
    with_policy: bool, expected_duration: timedelta
) -> None:
    """Active, with the owner its signatory, when the ``Create`` is queued,
    and carried by it; from the receiver's actor default, else the
    protocol one."""
    at = now_utc()
    creation = _create_case(with_policy=with_policy, at=at)
    at_create = creation.at_create()
    case = at_create.case

    assert case.em_state == EM.ACTIVE
    assert case.current_status.em.state == EM.ACTIVE
    embargo = at_create.embargo
    assert embargo is not None
    assert embargo.end_time == at + expected_duration
    owner = at_create.records[OWNER]
    assert [s.rm.state for s in owner.participant_statuses if s.rm] == [
        RM.RECEIVED
    ]
    assert owner.is_signatory(embargo.id_)
    assert [e["id"] for e in creation.carried()["embargoRegister"]] == [
        embargo.id_
    ]


@pytest.mark.spec("CM-12-004")
@pytest.mark.spec("CM-14-010")
@pytest.mark.parametrize("with_policy", [True, False], ids=["actor", "none"])
def test_an_ineligible_case_starts_with_no_embargo(with_policy: bool) -> None:
    """X (and so P) set at creation: no default embargo, either default."""
    creation = _create_case(with_policy=with_policy, exploit_public=True)
    case = creation.case()

    assert case.current_status.pxa.state.name.startswith("PX")
    assert case.active_embargo is None
    assert case.embargo_register == []
    assert case.em_state == EM.NONE
    assert creation.dl.list_objects("EmbargoEvent") == []
    assert creation.at_create().embargo is None
    assert creation.carried()["embargoRegister"] == []
