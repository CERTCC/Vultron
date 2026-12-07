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

"""A participant draws others into a case only from RM Accepted.

A participant initiates CVD with another actor, and passes it the case's
report, by inviting it to the case: the Case Owner's
``Invite(<case preview>)[target=<invitee>]``, the existing-case counterpart
of the Report Submission a Reporter sends before a case exists.  VP-02-003,
VP-03-001 and RMB-13-001 (constraint C-04) require the sender to be in RM
Accepted, so an Owner at Received, Valid, Deferred or Closed is refused
before anything is queued.
"""

from dataclasses import dataclass

import pytest

from test.core.use_cases.triggers.conftest import ActorStore
from test.support.act_runner import run_in_act
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.actor import SvcInviteActorToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    InviteActorToCaseTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronValidationError
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: The Case Owner's RM path to each state other than Accepted.  Deferred
#: and Closed are reached without passing Accepted, so the owner never
#: committed to the report there either.
_STEPS_OTHER_THAN_ACCEPTED = {
    RM.RECEIVED: (RM.RECEIVED,),
    RM.VALID: (RM.RECEIVED, RM.VALID),
    RM.DEFERRED: (RM.RECEIVED, RM.VALID, RM.DEFERRED),
    RM.CLOSED: (RM.RECEIVED, RM.VALID, RM.DEFERRED, RM.CLOSED),
}


@dataclass
class _OwnerStore:
    dl: SqliteDataLayer
    owner_id: str
    case_id: str
    invitee_id: str


def _owner_at(actor_store: ActorStore, rm_state: RM) -> _OwnerStore:
    """The Case Owner's store, its own RM state *rm_state* in the case."""
    owner, dl = actor_store("Case Owner")
    manager = make(as_Service, name="Case Manager")
    invitee = make(as_Service, name="Invitee")
    for actor in (manager, invitee):
        dl.create(actor)
    case = make(
        as_VulnerabilityCase,
        attributed_to=owner.id_,
        name="Case",
        content="Content",
        stub_summary="Security issue — details shared after acceptance",
    )
    owner_participant = make(
        as_CaseParticipant,
        attributed_to=owner.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_OWNER, CVDRole.VENDOR],
    )
    for step in _STEPS_OTHER_THAN_ACCEPTED[rm_state]:
        owner_participant.add_participant_status(
            make(
                ParticipantStatus,
                context=case.id_,
                rm=RmDimension(state=step),
            )
        )
    manager_participant = make(
        as_CaseParticipant,
        attributed_to=manager.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    for participant in (owner_participant, manager_participant):
        case.add_participant(participant)
        dl.create(participant)
    dl.create(case)
    return _OwnerStore(
        dl=dl, owner_id=owner.id_, case_id=case.id_, invitee_id=invitee.id_
    )


@pytest.fixture(
    params=list(_STEPS_OTHER_THAN_ACCEPTED),
    ids=lambda rm_state: rm_state.name.lower(),
)
def owner_store(
    request: pytest.FixtureRequest, actor_store: ActorStore
) -> _OwnerStore:
    return _owner_at(actor_store, request.param)


@pytest.mark.spec("VP-02-003")
@pytest.mark.spec("VP-03-001")
@pytest.mark.spec("RMB-13-001")
@pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason=(
        "VP-02-003, VP-03-001, RMB-13-001: the invite trigger checks the"
        " inviter's role, never its RM state, so a Case Owner at RM"
        " Received, Valid, Deferred or Closed can draw another actor into"
        " the case. Tracked by #6987."
    ),
)
def test_an_owner_not_yet_accepted_cannot_invite(
    owner_store: _OwnerStore,
) -> None:
    """The Invite is refused, and nothing is queued, before RM Accepted."""
    request = InviteActorToCaseTriggerRequest(
        actor_id=owner_store.owner_id,
        case_id=owner_store.case_id,
        invitee_id=owner_store.invitee_id,
        roles=[CVDRole.VENDOR],
    )

    # The refusal names the RM state the inviter lacks, so an Invite
    # refused for another reason does not pass this test.
    with pytest.raises(VultronValidationError, match=r"(?i)\baccepted\b"):
        run_in_act(
            SvcInviteActorToCaseUseCase(
                owner_store.dl,
                request,
                trigger_activity=TriggerActivityAdapter(owner_store.dl),
                sync_port=SyncActivityAdapter(owner_store.dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )
    assert owner_store.dl.outbox_list() == []
