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
"""A non-owner cannot close the case by writing a closure status (CM-02-005).

A case is closed when the Case Owner leaves it: the CASE_MANAGER then
closes the owner and itself, and the CASE_MANAGER's own ``RM.CLOSED`` entry
is the point after which the case is fully closed (CM-23-002).  A participant
that is not the owner has two messages that could reach that point.  Its own
``Leave(VulnerabilityCase)`` closes only its sender
(``test_a_non_owner_leave_closes_only_its_sender_not_the_case`` in
``test_close_case_role_semantics.py``).  The other, tested here, is an
``Add(ParticipantStatus)`` that writes ``RM.CLOSED`` onto the record of the
CASE_MANAGER or the Case Owner, which is refused and changes nothing.
"""

import pytest

from test.core.use_cases.received.actor._admission import (
    CASE_ID,
    MANAGER_ID,
    MEMBER_ID,
    OWNER_ID,
    Admission,
    case_object,
)
from test.core.use_cases.received.conftest import assert_only_refusal_notice
from test.support.objects import authored_at, make
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.wire.as2.factories import add_status_to_participant_activity
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus


@pytest.mark.spec("CM-02-005")
@pytest.mark.parametrize(
    "closed",
    [
        pytest.param(MANAGER_ID, id="case-manager"),
        pytest.param(OWNER_ID, id="case-owner"),
    ],
)
def test_a_non_owner_cannot_close_the_case_by_a_status_write(
    closed: str,
) -> None:
    """A participant that writes ``RM.CLOSED`` onto the record of the
    CASE_MANAGER or the Case Owner is refused: nothing is committed, the
    record keeps its statuses, and only the refusal notice goes out."""
    admission = Admission()
    record = admission.record(closed)
    statuses_before = list(record.participant_statuses)
    status = make(
        as_ParticipantStatus,
        context=CASE_ID,
        attributed_to=closed,
        rm=RmDimension(state=RM.CLOSED),
    )
    activity = add_status_to_participant_activity(
        status=status,
        participant=make(
            as_CaseParticipant,
            id_=record.id_,
            context=CASE_ID,
            attributed_to=closed,
        ),
        actor=MEMBER_ID,
        to=[MANAGER_ID],
        context=case_object(),
        at=authored_at(),
    )

    result = admission.run(
        AddParticipantStatusToParticipantReceivedUseCase, activity
    )

    assert result.disposition is HandlerDisposition.REFUSED, result
    # Refused for who sent it: the sender is neither the record's author
    # nor the Case Owner or the CASE_MANAGER (HP-01-006).
    assert "holds none of the standings" in (result.reason or ""), result
    assert admission.record(closed).participant_statuses == statuses_before
    assert admission.dl.list_objects("CaseLedgerEntry") == []
    assert_only_refusal_notice(admission.dl, activity.id_, MEMBER_ID)
