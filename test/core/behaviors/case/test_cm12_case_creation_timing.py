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
"""What a case's creation writes, and in which order (CM-12-002, CM-12-004).

CM-12-004's default embargo is CM-14-010's step 3, so its tests carry both.

The CASE_MANAGER creates the case when it accepts the report receiver's
``Create(CaseProposal)`` (CM-12-001, CP-09-001), so each test runs
``CreateCaseProposalReceivedUseCase`` as the inbox does, in one act
(:func:`~test.support.case_creation.accept_case_proposal`).  The order is
read from the store's own writes, which
:class:`~test.support.case_creation.CreationOrderStore` notes against
CM-14-001's six steps:

1. the case; 2. the Case Owner's record at ``RM.RECEIVED``; 3. the default
embargo, the owner its signatory; 4. the ``Create`` queued; 5. the
reporter's record; 6. the ledger entries.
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
from vultron.core.models.embargo_event import EmbargoEvent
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


#: The notes CM-12-002's order is read among, besides the participant
#: records: the embargo and the queued ``Create`` that come between them.
_CM12_STEPS = frozenset({"embargo", "create-queued"})


@pytest.mark.spec("CM-12-002")
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="CM-12-002: the case-proposal tree adds the reporter's record"
    " before it initializes the default embargo and queues the Create"
    " (CM-14-001 steps 3-5). Tracked by #6980.",
)
def test_creation_makes_the_owner_then_the_reporter_record_in_order() -> None:
    """The Case Owner's record is step 2, the reporter's step 5.

    The CASE_MANAGER's own record, which ADR-0041 adds when it is not the
    receiver, is not one of CM-14-001's steps; the two records the
    sequence creates are the Case Owner's and the reporter's.
    """
    creation = _create_case()

    owner = creation.record(OWNER)
    reporter = creation.record(REPORTER)
    assert CVDRole.CASE_OWNER in owner.case_roles
    assert [s.rm.state for s in owner.participant_statuses if s.rm] == [
        RM.RECEIVED
    ]
    assert CVDRole.REPORTER in reporter.case_roles
    assert [s.rm.state for s in reporter.participant_statuses if s.rm] == [
        RM.ACCEPTED
    ]
    sequence = [
        step
        for step in creation.dl.order
        if step.startswith("participant:") or step in _CM12_STEPS
    ]
    sequence.remove(f"participant:{MANAGER}")
    assert sequence == [
        f"participant:{OWNER}",
        "embargo",
        "create-queued",
        f"participant:{REPORTER}",
    ]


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
    """Initialized at ``RM.RECEIVED``, after the owner's record, before the
    ``Create``; from the receiver's actor default, else the protocol one."""
    at = now_utc()
    creation = _create_case(with_policy=with_policy, at=at)
    case = creation.case()

    assert case.em_state == EM.ACTIVE
    assert case.current_status.em.state == EM.ACTIVE
    assert case.active_embargo_id is not None
    embargo = creation.dl.read(case.active_embargo_id)
    assert isinstance(embargo, EmbargoEvent)
    assert embargo.end_time == at + expected_duration
    owner = creation.record(OWNER)
    assert [s.rm.state for s in owner.participant_statuses if s.rm] == [
        RM.RECEIVED
    ]
    assert owner.is_signatory(case.active_embargo_id)
    order = creation.dl.order
    assert (
        order.index(f"participant:{OWNER}")
        < order.index("embargo")
        < order.index("create-queued")
    )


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
    assert "embargo" not in creation.dl.order
