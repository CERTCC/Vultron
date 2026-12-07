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
"""The Case Owner never moves an invitee's RM state (PCR-08-014).

A Case Owner at RM Accepted, beside a separate CASE_MANAGER, invites one
actor and asserts awareness (``v→V``) on behalf of an invitee that has not
replied, the one assertion the Owner may make for another participant
(PRM-06-003).  Every activity either trigger queues is read as a receiver
reads it, by its semantics: none is an RM transition, a status it carries
for the invitee states the invitee's RM as it stands, and each names the
Owner as its ``actor``.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_vf
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers._base import SvcBTTriggerBase
from vultron.core.use_cases.triggers.actor import SvcInviteActorToCaseUseCase
from vultron.core.use_cases.triggers.case import SvcAddOnBehalfStatusUseCase
from vultron.core.use_cases.triggers.requests import (
    AddOnBehalfStatusTriggerRequest,
    InviteActorToCaseTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.semantic_registry import find_matching_semantics
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: The semantics whose activity reports an RM transition of its sender.
_RM_TRANSITIONS = frozenset(
    {
        MessageSemantics.ACK_REPORT,
        MessageSemantics.VALIDATE_REPORT,
        MessageSemantics.INVALIDATE_REPORT,
        MessageSemantics.CLOSE_REPORT,
        MessageSemantics.ENGAGE_CASE,
        MessageSemantics.DEFER_CASE,
        MessageSemantics.CLOSE_CASE,
    }
)


@dataclass
class _OwnerStore:
    dl: SqliteDataLayer
    owner_id: str
    case_id: str
    invitee_id: str
    awaiting_id: str


def _participant(
    case_id: str, actor_id: str, roles: list[CVDRole], *rm: RM
) -> as_CaseParticipant:
    participant = make(
        as_CaseParticipant,
        attributed_to=actor_id,
        context=case_id,
        case_roles=roles,
    )
    for state in rm:
        participant.add_participant_status(
            make(
                ParticipantStatus,
                context=case_id,
                attributed_to=actor_id,
                rm=RmDimension(state=state),
            )
        )
    return participant


@pytest.fixture
def owner_store() -> Iterator[_OwnerStore]:
    """The Owner at RM Accepted, the CASE_MANAGER, and an invitee that has
    not replied, seated inert at RM Received (CM-11-006)."""
    owner, manager, invitee, awaiting = (
        make(as_Service, name=name)
        for name in ("Case Owner", "Case Manager", "Invitee", "Awaiting")
    )
    with SqliteDataLayer(
        fresh_memory_url("owner-speaks-for-itself"), actor_id=owner.id_
    ) as dl:
        for actor in (owner, manager, invitee, awaiting):
            dl.create(actor)
        case = make(
            as_VulnerabilityCase,
            attributed_to=owner.id_,
            name="Case",
            content="Content",
            stub_summary="A flaw in a widget",
        )
        for participant in (
            _participant(
                case.id_,
                owner.id_,
                [CVDRole.CASE_OWNER, CVDRole.VENDOR],
                RM.RECEIVED,
                RM.VALID,
                RM.ACCEPTED,
            ),
            _participant(case.id_, manager.id_, [CVDRole.CASE_MANAGER]),
            _participant(
                case.id_, awaiting.id_, [CVDRole.VENDOR], RM.RECEIVED
            ),
        ):
            case.add_participant(participant)
            dl.create(participant)
        dl.create(case)
        yield _OwnerStore(
            dl=dl,
            owner_id=owner.id_,
            case_id=case.id_,
            invitee_id=invitee.id_,
            awaiting_id=awaiting.id_,
        )


def _invite(store: _OwnerStore) -> SvcInviteActorToCaseUseCase:
    return SvcInviteActorToCaseUseCase(
        store.dl,
        InviteActorToCaseTriggerRequest(
            actor_id=store.owner_id,
            case_id=store.case_id,
            invitee_id=store.invitee_id,
            roles=[CVDRole.VENDOR],
        ),
        trigger_activity=TriggerActivityAdapter(store.dl),
        sync_port=SyncActivityAdapter(store.dl),
        wire_render_port=As2WireRenderAdapter(),
        clock=SystemClock(),
    )


def _assert_awareness(store: _OwnerStore) -> SvcAddOnBehalfStatusUseCase:
    return SvcAddOnBehalfStatusUseCase(
        store.dl,
        AddOnBehalfStatusTriggerRequest(
            actor_id=store.owner_id,
            case_id=store.case_id,
            target_actor_id=store.awaiting_id,
            vf_state=CS_vf.Vf,
        ),
        trigger_activity=TriggerActivityAdapter(store.dl),
        clock=SystemClock(),
    )


def _current_rm(store: _OwnerStore, actor_id: str) -> RM | None:
    case = store.dl.read_case(store.case_id)
    assert case is not None
    participant_id = case.actor_participant_index.get(actor_id)
    if participant_id is None:
        return None
    participant = store.dl.read(participant_id)
    assert participant is not None
    statuses = getattr(participant, "participant_statuses", [])
    last = statuses[-1] if statuses else None
    return last.rm.state if last is not None and last.rm is not None else None


@pytest.mark.spec("PCR-08-014")
@pytest.mark.parametrize(
    "trigger",
    [
        pytest.param(_invite, id="invite"),
        pytest.param(_assert_awareness, id="on-behalf-awareness"),
    ],
)
def test_nothing_the_owner_sends_moves_an_invitees_rm_state(
    owner_store: _OwnerStore,
    trigger: Callable[[_OwnerStore], SvcBTTriggerBase[Any]],
) -> None:
    store = owner_store
    rm_before = {
        actor_id: _current_rm(store, actor_id)
        for actor_id in (store.invitee_id, store.awaiting_id)
    }
    queued_before = set(store.dl.outbox_list())

    run_in_act(trigger(store))

    queued = [a for a in store.dl.outbox_list() if a not in queued_before]
    assert queued, "the trigger queued nothing to check"
    statuses_checked = 0
    for activity_id in queued:
        body = read_sealed_body_dict(store.dl, activity_id)
        assert body is not None
        semantics = find_matching_semantics(parse_activity(body))
        assert semantics not in _RM_TRANSITIONS, (body["type"], semantics)
        assert body["actor"] == store.owner_id
        status = body.get("object")
        if (
            semantics is MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT
            and isinstance(status, dict)
        ):
            subject = str(status.get("attributedTo"))
            assert subject in rm_before, subject
            assert status.get("rmState") == rm_before[subject], (
                f"the status moves {subject}'s RM state"
            )
            statuses_checked += 1
    # The on-behalf assertion is a status for the invitee; the Invite is not.
    assert statuses_checked == (1 if trigger is _assert_awareness else 0)
    for actor_id, rm in rm_before.items():
        assert _current_rm(store, actor_id) == rm
