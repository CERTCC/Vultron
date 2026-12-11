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
"""An Observer joins a case only through the stub Invite and its Accept
(CM-25-002).

``test_cm25_observer_participant.py`` shows that route admits an Observer.
These tests deliver the other messages that would seat one, to the
CASE_MANAGER's inbox, and check that each is refused and seats nobody:

- the would-be Observer's ``Accept`` of an Invite the CASE_MANAGER never
  sent,
- the would-be Observer's own ``Join(VulnerabilityCase)`` (the engage-case
  decision), sent without ever being invited, and
- an ``Add(CaseParticipant)`` of an Observer record from a sender that is
  not the CASE_MANAGER.  No received use case handles that type (only the
  CASE_MANAGER sends it, ADR-0140 item 5), so it is routed through the
  inbox's own dispatcher, which refuses it as unhandled.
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
from test.core.use_cases.received.conftest import refusal_notices_since
from test.support.act_runner import run_dispatch
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driving.fastapi.inbox_handler import make_dispatcher
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.use_cases.received.actor.invite import (
    AcceptInviteActorToCaseReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    add_participant_to_case_activity,
    rm_accept_invite_to_case_activity,
    rm_engage_case_activity,
    rm_invite_to_case_activity,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant

OBSERVER_ID = "https://example.org/actors/cm25-would-be-observer"


def _assert_seats_nobody(admission: Admission) -> None:
    """The roster is as it was, and nothing was committed."""
    assert OBSERVER_ID not in admission.case().actor_participant_index
    assert admission.dl.list_objects("CaseLedgerEntry") == []


@pytest.mark.spec("CM-25-002")
def test_an_accept_of_an_invite_never_sent_does_not_admit_an_observer() -> (
    None
):
    """An actor that answers an Observer Invite the CASE_MANAGER never sent
    is refused: the ``Accept`` is no way in without the stub Invite."""
    admission = Admission()
    never_sent = rm_invite_to_case_activity(
        make(as_Actor, id_=OBSERVER_ID),
        case=admission.case(),
        roles=["observer"],
        actor=MANAGER_ID,
        to=[OBSERVER_ID],
        at=authored_at(),
    )
    accept = rm_accept_invite_to_case_activity(
        never_sent, actor=OBSERVER_ID, to=[MANAGER_ID], at=authored_at()
    )

    result = admission.run(AcceptInviteActorToCaseReceivedUseCase, accept)

    assert result.disposition is HandlerDisposition.REFUSED, result
    assert "never recorded" in (result.reason or "")
    _assert_seats_nobody(admission)
    # Nothing but a refusal notice may leave: no Invite, no record (CLP-05-001).
    refusal_notices_since(admission.dl, [], OBSERVER_ID)


@pytest.mark.spec("CM-25-002")
@pytest.mark.parametrize(
    "sender",
    [
        pytest.param(OWNER_ID, id="case-owner"),
        pytest.param(MEMBER_ID, id="participant"),
        pytest.param(OBSERVER_ID, id="the-observer-itself"),
    ],
)
def test_an_add_of_an_observer_record_does_not_admit_it(sender: str) -> None:
    """An ``Add(CaseParticipant)`` of an Observer record that the
    CASE_MANAGER did not send seats nobody, whoever sends it.

    Today every sender meets the same unhandled refusal.  The senders are
    kept apart because a handler added for this type would judge its
    sender: the Case Owner is the one it is likeliest to admit, and the
    test then still requires that the Add seats nobody (CM-25-002)."""
    admission = Admission()
    observer = make(
        as_CaseParticipant,
        attributed_to=OBSERVER_ID,
        context=CASE_ID,
        case_roles=[CVDRole.OBSERVER],
    )
    add = add_participant_to_case_activity(
        observer,
        target=case_object(),
        actor=sender,
        to=[MANAGER_ID],
        at=authored_at(),
    )
    event = received_event(add, receiving_actor_id=MANAGER_ID, at=admission.dl)

    assert event.semantic_type is MessageSemantics.ADD_CASE_PARTICIPANT_TO_CASE

    result = run_dispatch(make_dispatcher(), event, admission.dl)

    assert result.disposition is HandlerDisposition.REFUSED, result
    assert result.unhandled
    _assert_seats_nobody(admission)
    assert admission.dl.read(observer.id_) is None
    assert admission.dl.outbox_list() == []


@pytest.mark.spec("CM-25-002")
def test_a_join_from_an_actor_never_invited_does_not_admit_it() -> None:
    """An actor off the roster that sends ``Join(VulnerabilityCase)`` is
    refused: the engage-case decision is a participant's RM move, never a
    way onto the case.  It seats nobody, commits nothing, and the
    non-participant is sent nothing: a notice would tell it the case exists
    (CLP-05-006)."""
    admission = Admission()
    join = rm_engage_case_activity(
        case_object(), actor=OBSERVER_ID, to=[MANAGER_ID], at=authored_at()
    )
    event = received_event(
        join, receiving_actor_id=MANAGER_ID, at=admission.dl
    )
    assert event.semantic_type is MessageSemantics.ENGAGE_CASE

    result = run_dispatch(make_dispatcher(), event, admission.dl)

    assert result.disposition is HandlerDisposition.REFUSED, result
    assert "is not a participant" in (result.reason or "")
    _assert_seats_nobody(admission)
    assert refusal_notices_since(admission.dl, [], OBSERVER_ID) == []
