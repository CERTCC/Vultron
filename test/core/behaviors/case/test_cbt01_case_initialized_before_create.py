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
"""The case is fully initialized when its ``Create`` is queued (CBT-01-009).

The CASE_MANAGER creates the case when it accepts the report receiver's
``Create(CaseProposal)`` (CP-09).  Fully initialized means every participant
is at its correct initial RM state and every role is assigned, so each test
reads the case as it stood when the ``Create(VulnerabilityCase)`` was queued
(:class:`~test.support.case_creation.StateAtCreate`) and the case the
``Create``'s sealed body carries, never the case after the act ends.

The initial states are the bootstrap ones: the CASE_MANAGER's own record
runs ``RECEIVED → VALID → ACCEPTED`` (CM-23-005), the Case Owner's is at
``RECEIVED``, with VF ``Vf`` when it is a vendor (ADR-0041, VP-03-002), and
the reporter's is at ``ACCEPTED`` (CM-14-012).
"""

from typing import Any

import pytest

from test.support.case_creation import (
    MANAGER,
    OWNER,
    REPORTER,
    CaseCreation,
    accept_case_proposal,
    case_proposal_event,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.enums.roles import CVDRole

#: Each participant's roles and its RM (and VF) states at creation, oldest
#: first, by actor; *vendor* says whether the Case Owner is a vendor.
_Expected = dict[str, tuple[set[CVDRole], list[tuple[str, str | None]]]]


def _expected(vendor: bool) -> _Expected:
    owner_roles = {CVDRole.CASE_OWNER} | (
        {CVDRole.VENDOR} if vendor else set()
    )
    return {
        MANAGER: (
            {CVDRole.COORDINATOR, CVDRole.CASE_MANAGER},
            [("RECEIVED", None), ("VALID", None), ("ACCEPTED", None)],
        ),
        OWNER: (owner_roles, [("RECEIVED", "Vf" if vendor else None)]),
        REPORTER: ({CVDRole.REPORTER}, [("ACCEPTED", None)]),
    }


def _created(vendor: bool) -> CaseCreation:
    """The CASE_MANAGER's acceptance of the proposal, which applies."""
    roles = [CVDRole.VENDOR] if vendor else []
    creation = accept_case_proposal(
        event=case_proposal_event(proposer_case_roles=roles)
    )
    assert creation.result.disposition is HandlerDisposition.APPLIED, (
        creation.result.reason
    )
    return creation


@pytest.mark.spec("CBT-01-009")
@pytest.mark.parametrize(
    "vendor", [False, True], ids=["owner", "vendor-owner"]
)
def test_every_participant_is_initialized_when_the_create_is_queued(
    vendor: bool,
) -> None:
    """Each record holds its roles and initial statuses before the Create."""
    at_create = _created(vendor).at_create()

    observed = {
        actor: (
            set(record.case_roles),
            [
                (
                    status.rm.state.value,
                    status.vf.state.value if status.vf is not None else None,
                )
                for status in record.participant_statuses
            ],
        )
        for actor, record in at_create.records.items()
    }
    assert observed == _expected(vendor)


@pytest.mark.spec("CBT-01-009")
@pytest.mark.parametrize(
    "vendor", [False, True], ids=["owner", "vendor-owner"]
)
def test_the_create_carries_every_initialized_participant(
    vendor: bool,
) -> None:
    """The sealed ``Create`` records the completed initialization as sent."""
    carried = _created(vendor).carried_records()

    def _roles(record: dict[str, Any]) -> set[CVDRole]:
        return {CVDRole(role) for role in record["caseRoles"]}

    observed = {
        actor: (
            _roles(record),
            [
                (status["rmState"], status.get("vfState"))
                for status in record["participantStatuses"]
            ],
        )
        for actor, record in carried.items()
    }
    assert observed == _expected(vendor)


@pytest.mark.spec("CBT-01-009")
def test_every_case_role_is_held_when_the_create_is_queued() -> None:
    """The CASE_MANAGER, CASE_OWNER and REPORTER roles are each assigned.

    Each is held by exactly the actor the creation names for it: the
    CASE_MANAGER by the creating service, the CASE_OWNER by the report
    receiver the case is attributed to, the REPORTER by the report's author.
    """
    at_create = _created(vendor=False).at_create()

    holders = {
        role: sorted(
            actor
            for actor, record in at_create.records.items()
            if role in record.case_roles
        )
        for role in (
            CVDRole.CASE_MANAGER,
            CVDRole.CASE_OWNER,
            CVDRole.REPORTER,
        )
    }
    assert holders == {
        CVDRole.CASE_MANAGER: [MANAGER],
        CVDRole.CASE_OWNER: [OWNER],
        CVDRole.REPORTER: [REPORTER],
    }
    assert at_create.case.attributed_to == OWNER
