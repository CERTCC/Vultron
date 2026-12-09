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
"""A Coordinator as a regular participant, and its suggestions (CM-16, CM-20).

Each test admits or routes through the use cases the inbox dispatcher runs
(:class:`~test.core.use_cases.received.actor._admission.Admission`), so the
roles read are the ones the CASE_MANAGER's own store records, and the order
read is the CASE_MANAGER's outbox order.
"""

import pytest

from test.core.use_cases.received.actor._admission import (
    ADMISSION_PATHS,
    CASE_ID,
    MANAGER_ID,
    MEMBER_ID,
    OWNER_ID,
    Admission,
    replica,
)
from test.core.use_cases.received.conftest import queued_bodies
from test.support.act_runner import run_in_act
from test.support.trigger_results import activity_of
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.use_cases.received.actor.suggest import (
    OfferActorToCaseReceivedUseCase,
)
from vultron.core.use_cases.triggers.actor import (
    SvcSuggestActorToCaseUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    SuggestActorToCaseTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer

#: The Coordinator a test admits as a regular participant.
NEW_COORDINATOR_ID = "https://example.org/actors/cm20-new-coordinator"
#: A participant already seated that is not the suggestion's sender.
BYSTANDER_ID = "https://example.org/actors/cm20-bystander"
#: An invitee that has not answered its stub Invite: inert (CM-10-004).
INERT_ID = "https://example.org/actors/cm20-inert-invitee"
SUGGESTED_ID = "https://example.org/actors/cm20-suggested-vendor"


def _case_manager_holders(admission: Admission) -> list[str]:
    """Every roster actor whose record holds ``CASE_MANAGER``."""
    return [
        actor_id
        for actor_id in admission.case().actor_participant_index
        if CVDRole.CASE_MANAGER in admission.record(actor_id).case_roles
    ]


def _fan_out_of(dl: SqliteDataLayer, activity_id: str) -> list[int]:
    """Outbox positions of each ``Add(CaseLedgerEntry)`` recording *activity_id*."""
    return [
        position
        for position, body in enumerate(queued_bodies(dl))
        if body["type"] == "Add"
        and isinstance(entry := body.get("object"), dict)
        and entry.get("type") == "CaseLedgerEntry"
        and isinstance(snapshot := entry.get("payloadSnapshot"), dict)
        and snapshot.get("id") == activity_id
    ]


@pytest.mark.spec("CM-16-002")
def test_the_received_offer_is_ledgered_and_fanned_out_before_it_is_forwarded() -> (
    None
):
    """The CASE_MANAGER commits the Offer(Actor) it received, announces that
    entry to every active participant, and only then forwards anything.

    The case is under an embargo every seated participant agreed to, and
    holds an invitee that has not answered its stub Invite, so "every active
    participant" is the Case Owner, the suggesting member and a bystander,
    and not the inert invitee (CM-10-004).
    """
    admission = Admission(member_roles=[CVDRole.COORDINATOR], embargoed=True)
    admission.seat(BYSTANDER_ID, [CVDRole.VENDOR])
    invited = admission.owner_invites(INERT_ID, ["vendor"])
    assert invited.disposition is HandlerDisposition.APPLIED, invited
    entries_before = len(admission.dl.list_objects("CaseLedgerEntry"))

    recommendation = admission.suggest(SUGGESTED_ID, ["vendor"])

    entries = sorted(
        (
            entry
            for entry in admission.dl.list_objects("CaseLedgerEntry")
            if isinstance(entry, CaseLedgerEntry)
        ),
        key=lambda entry: entry.log_index,
    )[entries_before:]
    assert entries, "the received Offer was not committed"
    assert entries[0].payload_snapshot.get("id") == recommendation.id_, (
        "the first entry this delivery commits must record the received"
        " Offer(Actor)"
    )

    bodies = queued_bodies(admission.dl)
    fan_out = _fan_out_of(admission.dl, recommendation.id_)
    assert sorted(str(bodies[i]["to"]) for i in fan_out) == sorted(
        str([actor]) for actor in (OWNER_ID, MEMBER_ID, BYSTANDER_ID)
    )
    forwarded = [
        position
        for position, body in enumerate(bodies)
        if body["type"] == "Offer" and body.get("to") == [OWNER_ID]
    ]
    assert len(forwarded) == 1, bodies
    assert max(fan_out) < forwarded[0], (
        "the Offer(CaseParticipant) to the Case Owner was queued before the"
        " received Offer's entry reached every active participant"
    )


@pytest.mark.spec("CM-20-003")
@pytest.mark.spec("CM-16-001")
def test_a_coordinators_suggestion_goes_to_the_case_manager_inbox() -> None:
    """The Coordinator's ``Offer(Actor)`` is addressed to the CASE_MANAGER
    alone, and reaches the Case Owner only as the CASE_MANAGER's forward.

    The Coordinator holds ``COORDINATOR`` without ``CASE_MANAGER``, so it
    does not invite or address the Case Owner itself (ADR-0026, CM-16-001).
    """
    replica_store = replica(MEMBER_ID, [CVDRole.COORDINATOR])
    result = run_in_act(
        SvcSuggestActorToCaseUseCase(
            replica_store,
            SuggestActorToCaseTriggerRequest(
                actor_id=MEMBER_ID,
                case_id=CASE_ID,
                suggested_actor_id=SUGGESTED_ID,
                roles=[CVDRole.VENDOR],
            ),
            trigger_activity=TriggerActivityAdapter(replica_store),
            sync_port=SyncActivityAdapter(replica_store),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    sent = activity_of(result)
    assert sent["type"] == "Offer"
    assert sent["actor"] == MEMBER_ID
    assert sent["to"] == [MANAGER_ID]
    for field in ("cc", "bto", "bcc", "audience"):
        assert OWNER_ID not in (sent.get(field) or []), field
    queued = [replica_store.read(i) for i in replica_store.outbox_list()]
    assert [getattr(q, "id_", None) for q in queued] == [sent["id"]]
    assert all(str(getattr(q, "type_", "")) != "Invite" for q in queued)

    # The CASE_MANAGER takes it at its inbox and forwards it itself.
    admission = Admission(member_roles=[CVDRole.COORDINATOR])
    offer = queued[0]
    assert isinstance(offer, as_Offer)
    forwarded = admission.run(OfferActorToCaseReceivedUseCase, offer)
    assert forwarded.disposition is HandlerDisposition.APPLIED, forwarded
    to_owner = admission.forwarded_offer()
    assert str(to_owner.actor) == MANAGER_ID
    assert to_owner.in_reply_to == sent["id"]


def _admitted_coordinator(path: str) -> CaseParticipant:
    """The record of a Coordinator admitted by *path*, after its Accept."""
    admission = Admission()
    admission.admit(NEW_COORDINATOR_ID, ["coordinator"], path)
    record = admission.record(NEW_COORDINATOR_ID)
    assert record.joined, "the Coordinator's Accept did not seat it"
    assert _case_manager_holders(admission) == [MANAGER_ID]
    return record


@pytest.mark.spec("CM-20-001")
@pytest.mark.spec("CM-20-004")
@pytest.mark.spec("CM-20-005")
@pytest.mark.parametrize(
    "path",
    [
        # CM-20-002: the suggested Coordinator the Case Owner approves.
        pytest.param(
            path,
            id=path,
            marks=(
                pytest.mark.spec("CM-20-002")
                if path == "approved-suggestion"
                else ()
            ),
        )
        for path in ADMISSION_PATHS
    ],
)
def test_a_coordinator_admitted_as_a_participant_is_a_coordinator_only(
    path: str,
) -> None:
    """The Coordinator's record holds ``COORDINATOR`` and neither authority
    role; the CASE_MANAGER stays the only holder of ``CASE_MANAGER``.

    On the approved-suggestion path this is CM-20-002: the Coordinator
    suggested by ``Offer(Actor)`` and approved by the Case Owner's
    ``Accept`` is seated with ``COORDINATOR``.
    """
    record = _admitted_coordinator(path)

    assert CVDRole.COORDINATOR in record.case_roles
    assert CVDRole.CASE_MANAGER not in record.case_roles
    assert CVDRole.CASE_OWNER not in record.case_roles


@pytest.mark.spec("CM-20-005")
@pytest.mark.parametrize("path", ADMISSION_PATHS)
def test_an_invitation_never_seats_a_second_case_manager(path: str) -> None:
    """A request to admit a facilitator *as* CASE_MANAGER seats nobody.

    Asked on either admission path, the CASE_MANAGER refuses the request
    whole: the facilitator gets no record, and the CASE_MANAGER stays the
    only roster actor holding the role (CM-02-011).
    """
    admission = Admission()
    roles = ["coordinator", "case_manager"]
    if path == "owner-invite":
        result = admission.owner_invites(NEW_COORDINATOR_ID, roles)
    else:
        result = admission.run(
            OfferActorToCaseReceivedUseCase,
            admission.recommendation(NEW_COORDINATOR_ID, roles),
        )

    assert result.disposition is HandlerDisposition.REFUSED, result
    assert NEW_COORDINATOR_ID not in admission.case().actor_participant_index
    assert _case_manager_holders(admission) == [MANAGER_ID]
    assert not [
        body
        for body in queued_bodies(admission.dl)
        if body["type"] in ("Invite", "Offer")
    ]
