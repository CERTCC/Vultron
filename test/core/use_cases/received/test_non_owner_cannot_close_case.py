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
"""Only the Case Owner closes a case (CM-02-005).

A case is closed when the Case Owner leaves it: the CASE_MANAGER then
closes the owner and itself, and the CASE_MANAGER's own ``RM.CLOSED`` entry
is the point after which the case is fully closed (CM-23-002).  A participant
that is not the owner has two messages that could reach that point, and these
tests deliver each to the CASE_MANAGER:

- its own ``Leave(VulnerabilityCase)``, which is admitted as that
  participant's departure and closes nobody else (CM-23-003, CM-23-030), and
- an ``Add(ParticipantStatus)`` that writes ``RM.CLOSED`` onto the record
  of the CASE_MANAGER or the Case Owner, which is refused and changes
  nothing (CM-02-006).
"""

import pytest

from test.core.use_cases.received.actor._admission import (
    CASE_ID as ADMISSION_CASE_ID,
    MANAGER_ID as ADMISSION_MANAGER_ID,
    MEMBER_ID,
    OWNER_ID as ADMISSION_OWNER_ID,
    Admission,
    case_object,
)
from test.core.use_cases.received.conftest import (
    assert_only_refusal_notice,
    seed_case_participant,
)
from test.core.use_cases.received.test_close_case_role_semantics import (
    CASE_ACTOR_ID,
    CASE_ID,
    OWNER_ID,
    VENDOR_ID,
    _case_file,
    _case_is_fully_closed,
    _case_ledger,
    _close,
    _make_full_dl,
    _participant_id_for,
    _participant_rm_states,
)
from test.support.objects import authored_at, make
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.wire.as2.factories import add_status_to_participant_activity
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus

#: A second participant that is neither the owner nor the leaver.
OTHER_ID = "https://example.org/actors/other-roles"

_STATUS_ENTRY = "add_participant_status_to_participant"


@pytest.mark.spec("CM-02-005")
@pytest.mark.spec("CM-23-030")
def test_a_non_owner_leave_closes_only_its_sender_not_the_case() -> None:
    """A non-owner's ``Leave`` closes its sender and nobody else.

    The owner, the CASE_MANAGER and another participant keep their records
    and statuses as they were, the ledger records the sender's departure
    and its own status steps only, and the case is not fully closed.
    """
    dl = _make_full_dl()
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    seed_case_participant(dl, case, OTHER_ID)
    dl.save(case)
    others = (OWNER_ID, CASE_ACTOR_ID, OTHER_ID)
    before = {actor: _case_file(dl, actor) for actor in others}
    leave_id = "https://example.org/activities/non-owner-leave"

    result = _close(dl, VENDOR_ID, leave_id)

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert RM.CLOSED in _participant_rm_states(dl, VENDOR_ID)
    for actor in others:
        assert _case_file(dl, actor) == before[actor], actor
        assert RM.CLOSED not in _participant_rm_states(dl, actor), actor
    assert not _case_is_fully_closed(dl)
    ledger = _case_ledger(dl)
    assert ledger, "the departure was not recorded"
    closures = [e for e in ledger if e.semantic_type == "close_case"]
    assert [
        (e.log_object_id, e.payload_snapshot["actor"]) for e in closures
    ] == [(leave_id, VENDOR_ID)]
    statuses = [e for e in ledger if e.semantic_type == _STATUS_ENTRY]
    assert statuses, "the sender's closure steps were not recorded"
    leaver_statuses = f"{_participant_id_for(dl, VENDOR_ID)}/statuses"
    assert {e.payload_snapshot["target"] for e in statuses} == {
        leaver_statuses
    }
    assert len(closures) + len(statuses) == len(ledger), [
        e.semantic_type for e in ledger
    ]


@pytest.mark.spec("CM-02-005")
@pytest.mark.parametrize(
    "closed",
    [
        pytest.param(ADMISSION_MANAGER_ID, id="case-manager"),
        pytest.param(ADMISSION_OWNER_ID, id="case-owner"),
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
        context=ADMISSION_CASE_ID,
        attributed_to=closed,
        rm=RmDimension(state=RM.CLOSED),
    )
    activity = add_status_to_participant_activity(
        status=status,
        participant=make(
            as_CaseParticipant,
            id_=record.id_,
            context=ADMISSION_CASE_ID,
            attributed_to=closed,
        ),
        actor=MEMBER_ID,
        to=[ADMISSION_MANAGER_ID],
        context=case_object(),
        at=authored_at(),
    )

    result = admission.run(
        AddParticipantStatusToParticipantReceivedUseCase, activity
    )

    assert result.disposition is HandlerDisposition.REFUSED, result
    assert admission.record(closed).participant_statuses == statuses_before
    assert admission.dl.list_objects("CaseLedgerEntry") == []
    assert_only_refusal_notice(admission.dl, activity.id_, MEMBER_ID)
