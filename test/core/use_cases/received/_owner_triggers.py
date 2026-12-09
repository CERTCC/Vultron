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
"""The Case Owner's case-changing triggers, built over its own store.

Shared by the :class:`LedgerNetwork` tests that run an Owner that is not
the CASE_MANAGER: each builder takes the store the trigger runs on and the
case id, and returns the trigger ready for ``run_in_act``.  A *setup* puts
the network in the state a trigger needs before it runs.  ``case_file`` and
``new_bodies`` read what a trigger left behind: the Owner's copy of the case
and the sealed bodies it queued.  The two ``assert_the_owner_*`` checks are
the outcomes PCR-03-002 allows a trigger: it asks the CASE_MANAGER and
leaves the Owner's copy alone, or it is refused and writes nothing.
"""

import json
from collections.abc import Callable
from typing import Any, Protocol, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.addressing import addressees
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.products import PRODUCT_ID, product
from test.support.use_case_ports import UseCasePorts, use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import (
    read_sealed_body_dict,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_reference import (
    CaseReferenceLink,
    CaseReferenceVisibility,
)
from vultron.core.models.received_activity_record import ReceivedActivityRecord
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.services.case_content import attach_case_content
from vultron.core.services.case_products import attach_product
from vultron.core.states.cs import CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.actor import (
    SvcAcceptActorRecommendationUseCase,
    SvcInviteActorToCaseUseCase,
    SvcOfferCaseOwnershipTransferUseCase,
    SvcOfferCaseParticipantRoleUseCase,
    SvcRejectActorRecommendationUseCase,
    SvcSuggestActorToCaseUseCase,
    SvcWithdrawCaseOwnershipTransferUseCase,
)
from vultron.core.use_cases.triggers.case import (
    SvcAcceptCaseContentOfferUseCase,
    SvcAddObjectToCaseUseCase,
    SvcAddOnBehalfStatusUseCase,
    SvcAddParticipantStatusUseCase,
    SvcAddProductStatusUseCase,
    SvcAddReportToCaseUseCase,
    SvcDeferCaseUseCase,
    SvcEngageCaseUseCase,
    SvcLeaveCaseUseCase,
    SvcOfferCaseReferenceToCaseUseCase,
    SvcOfferProductToParticipantUseCase,
    SvcOfferProductUpdateUseCase,
    SvcOfferVulnerabilityItemToCaseUseCase,
    SvcOfferVulnerabilityItemUpdateUseCase,
    SvcReinstateParticipantUseCase,
    SvcRejectCaseContentOfferUseCase,
    SvcRemoveParticipantUseCase,
    SvcSetStubSummaryUseCase,
)
from vultron.core.use_cases.triggers.embargo import (
    SvcAcceptEmbargoUseCase,
    SvcProposeEmbargoRevisionUseCase,
    SvcProposeEmbargoUseCase,
    SvcRejectEmbargoUseCase,
    SvcTerminateEmbargoUseCase,
    SvcWithdrawEmbargoUseCase,
)
from vultron.core.use_cases.triggers.note import SvcAddNoteToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    AcceptActorRecommendationTriggerRequest,
    AcceptCaseContentOfferTriggerRequest,
    AcceptEmbargoTriggerRequest,
    AddNoteToCaseTriggerRequest,
    AddObjectToCaseTriggerRequest,
    AddOnBehalfStatusTriggerRequest,
    AddParticipantStatusTriggerRequest,
    AddProductStatusTriggerRequest,
    AddReportToCaseTriggerRequest,
    DeferCaseTriggerRequest,
    EngageCaseTriggerRequest,
    InviteActorToCaseTriggerRequest,
    LeaveCaseTriggerRequest,
    OfferCaseOwnershipTransferTriggerRequest,
    OfferCaseParticipantRoleTriggerRequest,
    OfferCaseReferenceToCaseTriggerRequest,
    OfferProductToParticipantTriggerRequest,
    OfferProductUpdateTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    OfferVulnerabilityItemUpdateTriggerRequest,
    ProposeEmbargoRevisionTriggerRequest,
    ProposeEmbargoTriggerRequest,
    ReinstateParticipantTriggerRequest,
    RejectActorRecommendationTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
    RejectEmbargoTriggerRequest,
    RemoveParticipantTriggerRequest,
    SetStubSummaryTriggerRequest,
    SuggestActorToCaseTriggerRequest,
    TerminateEmbargoTriggerRequest,
    WithdrawCaseOwnershipTransferTriggerRequest,
    WithdrawEmbargoTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronRefusalError
from vultron.wire.as2.factories import em_propose_embargo_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
    carries,
    outbound_body,
)


class OwnerTriggerUseCase(Protocol):
    """A trigger an Owner runs: anything with a no-argument ``execute()``.

    Most are :class:`SvcBTTriggerBase` subclasses; the role offer is not.
    """

    def execute(self) -> object: ...


#: The trigger an Owner runs against its own store, built from that store.
type OwnerTrigger = Callable[[SqliteDataLayer, str], OwnerTriggerUseCase]

#: What the network needs before the Owner's trigger runs.
type Setup = Callable[[LedgerNetwork], None]

#: An actor the Owner invites, on no roster yet.
NEWCOMER = "https://example.org/users/newcomer"


def owner_network(case_id: str, em_state: EM = EM.ACTIVE) -> LedgerNetwork:
    """A network whose Owner store holds the Owner's own actor record.

    A trigger reads its executing actor from its own store; the network
    seeds only the replicated case file there.
    """
    net = LedgerNetwork(case_id, em_state=em_state)
    net.stores[OWNER].save(make(as_Service, id_=OWNER, name="Case Owner"))
    return net


class TriggerPorts(UseCasePorts):
    """The port keywords a BT-backed trigger is built with."""

    trigger_activity: TriggerActivityAdapter
    clock: SystemClock


def trigger_ports(dl: SqliteDataLayer) -> TriggerPorts:
    """The ports a BT-backed trigger is built with, over *dl*."""
    return TriggerPorts(
        trigger_activity=TriggerActivityAdapter(dl),
        clock=SystemClock(),
        **use_case_ports(dl),
    )


def add_note(
    dl: SqliteDataLayer,
    case_id: str,
    *,
    actor: str = OWNER,
    name: str = "Workaround",
    content: str = "Is a workaround available?",
) -> SvcAddNoteToCaseUseCase:
    return SvcAddNoteToCaseUseCase(
        dl,
        AddNoteToCaseTriggerRequest(
            actor_id=actor,
            case_id=case_id,
            note_name=name,
            note_content=content,
        ),
        **trigger_ports(dl),
    )


def add_status(
    dl: SqliteDataLayer,
    case_id: str,
    *,
    actor: str = OWNER,
    rm_state: RM = RM.RECEIVED,
) -> SvcAddParticipantStatusUseCase:
    return SvcAddParticipantStatusUseCase(
        dl,
        AddParticipantStatusTriggerRequest(
            actor_id=actor, case_id=case_id, rm_state=rm_state
        ),
        **trigger_ports(dl),
    )


def add_report(
    dl: SqliteDataLayer,
    case_id: str,
    *,
    report: as_VulnerabilityReport | None = None,
) -> SvcAddReportToCaseUseCase:
    """The Owner's add-report trigger for *report*, which it saves first; a
    second report of the same flaw by default."""
    if report is None:
        report = make(
            as_VulnerabilityReport,
            name="Second report",
            content="Another path to the same flaw",
            attributed_to=OWNER,
        )
    dl.save(report)
    return SvcAddReportToCaseUseCase(
        dl,
        AddReportToCaseTriggerRequest(
            actor_id=OWNER, case_id=case_id, report_id=report.id_
        ),
        **trigger_ports(dl),
    )


def remove_participant(
    dl: SqliteDataLayer, case_id: str, *, participant: str = BYSTANDER
) -> SvcRemoveParticipantUseCase:
    return SvcRemoveParticipantUseCase(
        dl,
        RemoveParticipantTriggerRequest(
            actor_id=OWNER, case_id=case_id, participant_actor_id=participant
        ),
        **trigger_ports(dl),
    )


def revise_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcProposeEmbargoRevisionUseCase:
    return SvcProposeEmbargoRevisionUseCase(
        dl,
        ProposeEmbargoRevisionTriggerRequest(
            actor_id=OWNER, case_id=case_id, end_time=days_from_now(30)
        ),
        **trigger_ports(dl),
    )


def terminate_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcTerminateEmbargoUseCase:
    return SvcTerminateEmbargoUseCase(
        dl,
        TerminateEmbargoTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def set_stub_summary(
    dl: SqliteDataLayer, case_id: str
) -> SvcSetStubSummaryUseCase:
    return SvcSetStubSummaryUseCase(
        dl,
        SetStubSummaryTriggerRequest(
            actor_id=OWNER, case_id=case_id, stub_summary="A flaw in a widget"
        ),
        **trigger_ports(dl),
    )


def propose_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcProposeEmbargoUseCase:
    return SvcProposeEmbargoUseCase(
        dl,
        ProposeEmbargoTriggerRequest(
            actor_id=OWNER, case_id=case_id, end_time=days_from_now(45)
        ),
        **trigger_ports(dl),
    )


def accept_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcAcceptEmbargoUseCase:
    return SvcAcceptEmbargoUseCase(
        dl,
        AcceptEmbargoTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def reject_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcRejectEmbargoUseCase:
    return SvcRejectEmbargoUseCase(
        dl,
        RejectEmbargoTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def invite_actor(
    dl: SqliteDataLayer, case_id: str
) -> SvcInviteActorToCaseUseCase:
    return SvcInviteActorToCaseUseCase(
        dl,
        InviteActorToCaseTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            invitee_id=NEWCOMER,
            roles=[CVDRole.VENDOR],
        ),
        **trigger_ports(dl),
    )


def reinstate_participant(
    dl: SqliteDataLayer, case_id: str
) -> SvcReinstateParticipantUseCase:
    return SvcReinstateParticipantUseCase(
        dl,
        ReinstateParticipantTriggerRequest(
            actor_id=OWNER, case_id=case_id, participant_actor_id=BYSTANDER
        ),
        **trigger_ports(dl),
    )


def add_object(dl: SqliteDataLayer, case_id: str) -> SvcAddObjectToCaseUseCase:
    note = make(
        as_Note,
        id_="https://example.org/notes/owner-add-object",
        content="Written by the Owner",
        attributed_to=OWNER,
        # A note belongs to the case it is added to (HP-08-007).
        context=case_id,
    )
    dl.create(note)
    return SvcAddObjectToCaseUseCase(
        dl,
        AddObjectToCaseTriggerRequest(
            actor_id=OWNER, case_id=case_id, object_id=note.id_
        ),
        **trigger_ports(dl),
    )


def offer_participant_role(
    dl: SqliteDataLayer, case_id: str
) -> SvcOfferCaseParticipantRoleUseCase:
    return SvcOfferCaseParticipantRoleUseCase(
        dl,
        OfferCaseParticipantRoleTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            target_actor_id=BYSTANDER,
            role=CVDRole.COORDINATOR,
        ),
        trigger_activity=TriggerActivityAdapter(dl),
        clock=SystemClock(),
    )


def engage(dl: SqliteDataLayer, case_id: str) -> SvcEngageCaseUseCase:
    return SvcEngageCaseUseCase(
        dl,
        EngageCaseTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def defer(dl: SqliteDataLayer, case_id: str) -> SvcDeferCaseUseCase:
    return SvcDeferCaseUseCase(
        dl,
        DeferCaseTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def withdraw_embargo(
    dl: SqliteDataLayer, case_id: str
) -> SvcWithdrawEmbargoUseCase:
    return SvcWithdrawEmbargoUseCase(
        dl,
        WithdrawEmbargoTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def suggest_actor(
    dl: SqliteDataLayer, case_id: str
) -> SvcSuggestActorToCaseUseCase:
    return SvcSuggestActorToCaseUseCase(
        dl,
        SuggestActorToCaseTriggerRequest(
            actor_id=OWNER, case_id=case_id, suggested_actor_id=NEWCOMER
        ),
        **trigger_ports(dl),
    )


def received_activity_id(
    dl: SqliteDataLayer, activity_type: str, object_type: str
) -> str:
    """The id of the one *activity_type* of an *object_type* that *dl*'s
    actor received and applied, such as the recommendation or the Invite
    the CASE_MANAGER sent it to answer."""
    found = []
    for record in dl.list_objects("ReceivedActivityRecord"):
        body = json.loads(
            cast(ReceivedActivityRecord, record).received_body or "{}"
        )
        if carries(body, activity_type, object_type):
            found.append(str(body["id"]))
    (activity_id,) = found
    return activity_id


def _forwarded_recommendation(dl: SqliteDataLayer) -> str:
    """The recommendation the CASE_MANAGER forwarded for the Owner to
    answer (CM-16-005)."""
    return received_activity_id(dl, "Offer", "CaseParticipant")


def accept_recommendation(
    dl: SqliteDataLayer, case_id: str
) -> SvcAcceptActorRecommendationUseCase:
    return SvcAcceptActorRecommendationUseCase(
        dl,
        AcceptActorRecommendationTriggerRequest(
            actor_id=OWNER,
            cp_offer_id=_forwarded_recommendation(dl),
            case_actor_id=MANAGER,
        ),
        **trigger_ports(dl),
    )


def reject_recommendation(
    dl: SqliteDataLayer, case_id: str
) -> SvcRejectActorRecommendationUseCase:
    return SvcRejectActorRecommendationUseCase(
        dl,
        RejectActorRecommendationTriggerRequest(
            actor_id=OWNER,
            cp_offer_id=_forwarded_recommendation(dl),
            case_actor_id=MANAGER,
        ),
        **trigger_ports(dl),
    )


def offer_ownership_transfer(
    dl: SqliteDataLayer, case_id: str
) -> SvcOfferCaseOwnershipTransferUseCase:
    return SvcOfferCaseOwnershipTransferUseCase(
        dl,
        OfferCaseOwnershipTransferTriggerRequest(
            actor_id=OWNER, case_id=case_id, transferee_id=BYSTANDER
        ),
        **trigger_ports(dl),
    )


def leave_case(dl: SqliteDataLayer, case_id: str) -> SvcLeaveCaseUseCase:
    return SvcLeaveCaseUseCase(
        dl,
        LeaveCaseTriggerRequest(actor_id=OWNER, case_id=case_id),
        **trigger_ports(dl),
    )


def add_on_behalf_status(
    dl: SqliteDataLayer, case_id: str
) -> SvcAddOnBehalfStatusUseCase:
    """The Owner states that the bystander, a vendor, is aware (v→V)."""
    return SvcAddOnBehalfStatusUseCase(
        dl,
        AddOnBehalfStatusTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            target_actor_id=BYSTANDER,
            vf_state=CS_vf.Vf,
        ),
        **trigger_ports(dl),
    )


def _held_item_id(case_id: str) -> str:
    return f"{case_id}/items/held"


def add_product_status(
    dl: SqliteDataLayer, case_id: str
) -> SvcAddProductStatusUseCase:
    """The Owner, a vendor, states its product's status for the case's
    vulnerability item."""
    case = cast(VulnerabilityCase, dl.read(case_id))
    return SvcAddProductStatusUseCase(
        dl,
        AddProductStatusTriggerRequest.model_validate(
            {
                "actor_id": OWNER,
                "case_id": case_id,
                "participant_id": str(case.actor_participant_index[OWNER]),
                "product_id": PRODUCT_ID,
                "vulnerability_item_id": _held_item_id(case_id),
                "product_status": ["known_affected"],
            }
        ),
        **trigger_ports(dl),
    )


def offer_vulnerability_item(
    dl: SqliteDataLayer, case_id: str
) -> SvcOfferVulnerabilityItemToCaseUseCase:
    return SvcOfferVulnerabilityItemToCaseUseCase(
        dl,
        OfferVulnerabilityItemToCaseTriggerRequest(
            actor_id=OWNER, case_id=case_id, name="A second flaw"
        ),
        **trigger_ports(dl),
    )


def offer_case_reference(
    dl: SqliteDataLayer, case_id: str
) -> SvcOfferCaseReferenceToCaseUseCase:
    return SvcOfferCaseReferenceToCaseUseCase(
        dl,
        OfferCaseReferenceToCaseTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            url=CaseReferenceLink(href="https://example.org/advisories/1"),
            visibility=CaseReferenceVisibility.PUBLIC_NOT_DISCLOSING,
            name="Advisory",
        ),
        **trigger_ports(dl),
    )


def offer_item_update(
    dl: SqliteDataLayer, case_id: str
) -> SvcOfferVulnerabilityItemUpdateUseCase:
    """The Owner offers a new name for the case's vulnerability item."""
    return SvcOfferVulnerabilityItemUpdateUseCase(
        dl,
        OfferVulnerabilityItemUpdateTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            item_id=_held_item_id(case_id),
            name="Overflow in the widget parser, renamed",
        ),
        **trigger_ports(dl),
    )


def offer_product(
    dl: SqliteDataLayer, case_id: str
) -> SvcOfferProductToParticipantUseCase:
    """The Owner, a vendor, offers a second product of its own."""
    case = cast(VulnerabilityCase, dl.read(case_id))
    return SvcOfferProductToParticipantUseCase(
        dl,
        OfferProductToParticipantTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            participant_id=str(case.actor_participant_index[OWNER]),
            name="Gadget 1.0",
        ),
        **trigger_ports(dl),
    )


def offer_product_update(
    dl: SqliteDataLayer, case_id: str
) -> SvcOfferProductUpdateUseCase:
    """The Owner, a vendor, offers a new name for the product it holds."""
    return SvcOfferProductUpdateUseCase(
        dl,
        OfferProductUpdateTriggerRequest(
            actor_id=OWNER,
            case_id=case_id,
            product_id=PRODUCT_ID,
            name="Widget 2.1.1",
        ),
        **trigger_ports(dl),
    )


#: A content offer the case ledger does not record; the CASE_MANAGER-only
#: check refuses the Owner before the offer is looked up (CM-34-004).
_SOME_CONTENT_OFFER = "https://example.org/activities/some-content-offer"


def accept_content_offer(
    dl: SqliteDataLayer, case_id: str
) -> SvcAcceptCaseContentOfferUseCase:
    return SvcAcceptCaseContentOfferUseCase(
        dl,
        AcceptCaseContentOfferTriggerRequest(
            actor_id=OWNER, case_id=case_id, offer_id=_SOME_CONTENT_OFFER
        ),
        **trigger_ports(dl),
    )


def reject_content_offer(
    dl: SqliteDataLayer, case_id: str
) -> SvcRejectCaseContentOfferUseCase:
    return SvcRejectCaseContentOfferUseCase(
        dl,
        RejectCaseContentOfferTriggerRequest(
            actor_id=OWNER, case_id=case_id, offer_id=_SOME_CONTENT_OFFER
        ),
        **trigger_ports(dl),
    )


def withdraw_ownership_transfer(
    dl: SqliteDataLayer, case_id: str
) -> SvcWithdrawCaseOwnershipTransferUseCase:
    """The Owner withdraws the ownership-transfer Offer it sent."""
    (offer,) = [
        body
        for body in new_bodies(dl, set())
        if carries(body, "Offer", "VulnerabilityCase")
    ]
    offer_id = str(offer["id"])
    return SvcWithdrawCaseOwnershipTransferUseCase(
        dl,
        WithdrawCaseOwnershipTransferTriggerRequest(
            actor_id=OWNER, offer_id=offer_id
        ),
        **trigger_ports(dl),
    )


def nothing(net: LedgerNetwork) -> None:
    """The seeded network is all the trigger needs."""


def proposer_revises(net: LedgerNetwork) -> None:
    """The proposer asks the CASE_MANAGER for shorter terms (EP-09-001), and
    the Owner's replica gets the ledger entry and its relayed Invite, so it
    holds the open revision it is the one to decide (EP-09-006)."""
    revision = make(
        as_EmbargoEvent,
        id_=f"{net.case_id}/embargo_events/revision",
        content="Shorter terms",
        context=net.case_id,
        end_time=days_from_now(30),
    )
    proposal = em_propose_embargo_activity(
        revision,
        context=net.case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{net.case_id}/embargo_proposals/revision",
        at=authored_at(),
    )
    verdict = net.receive(MANAGER, outbound_body(proposal))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    net.deliver_applied(MANAGER, to=OWNER)
    assert net.case(OWNER).proposed_embargo_ids == [revision.id_]


def case_has_a_summary(net: LedgerNetwork) -> None:
    """Every copy of the case carries the summary an invitation preview
    must show (MV-10-001, CM-17-020)."""
    for dl in net.stores.values():
        case = cast(VulnerabilityCase, dl.read(net.case_id))
        case.stub_summary = "A flaw in a widget"
        dl.save(case)


def owner_validated(net: LedgerNetwork) -> None:
    """The Owner reports itself RECEIVED, then VALID, through the
    CASE_MANAGER, and every replica applies both entries, so engage and
    defer are both open to it."""
    for rm_state in (RM.RECEIVED, RM.VALID):
        run_in_act(
            add_status(net.stores[OWNER], net.case_id, rm_state=rm_state)
        )
        net.deliver_applied(OWNER, to=MANAGER)
        for replica in (OWNER, BYSTANDER):
            net.deliver_applied(MANAGER, to=replica)
    assert net.rm(OWNER, OWNER) is RM.VALID


def bystander_removed(net: LedgerNetwork) -> None:
    """The Owner removed the bystander, and every replica applied the
    removal, so the bystander is one the Owner may reinstate (CM-31-036)."""
    run_in_act(remove_participant(net.stores[OWNER], net.case_id))
    net.deliver_applied(OWNER, to=MANAGER)
    for replica in (OWNER, BYSTANDER):
        net.deliver_applied(MANAGER, to=replica)


def bystander_recommends(net: LedgerNetwork) -> None:
    """The bystander suggests an actor; the CASE_MANAGER forwards the
    recommendation to the Owner, who decides it (CM-16-005).  The case
    carries a summary, which the Invite an accepted recommendation leads
    to must show."""
    case_has_a_summary(net)
    dl = net.stores[BYSTANDER]
    dl.save(make(as_Service, id_=BYSTANDER, name="Bystander"))
    run_in_act(
        SvcSuggestActorToCaseUseCase(
            dl,
            SuggestActorToCaseTriggerRequest(
                actor_id=BYSTANDER,
                case_id=net.case_id,
                suggested_actor_id=NEWCOMER,
            ),
            **trigger_ports(dl),
        )
    )
    net.deliver_applied(BYSTANDER, to=MANAGER)
    net.deliver_applied(MANAGER, to=OWNER)
    _forwarded_recommendation(net.stores[OWNER])


def _give_vendor_role(net: LedgerNetwork, actor_id: str) -> None:
    """Every copy of the case holds *actor_id* as a VENDOR as well."""
    for holder, dl in net.stores.items():
        record = net.record(holder, actor_id)
        record.case_roles = [*record.case_roles, CVDRole.VENDOR]
        dl.save(record)


def bystander_is_a_vendor(net: LedgerNetwork) -> None:
    """Every copy holds the bystander as a VENDOR, a participant the Owner
    may state awareness for (PRM-06-003)."""
    _give_vendor_role(net, BYSTANDER)


def owner_is_a_vendor_of_the_item(net: LedgerNetwork) -> None:
    """Every copy holds the Owner as a VENDOR with a product, and the case
    with a vulnerability item, so the Owner may state its product's status
    for that item (CM-37-003)."""
    _give_vendor_role(net, OWNER)
    held = product()
    item = make(
        VulnerabilityItem,
        id_=_held_item_id(net.case_id),
        name="Overflow in the widget parser",
        context=net.case_id,
    )
    for dl in net.stores.values():
        case = cast(VulnerabilityCase, dl.read(net.case_id))
        record_id = str(case.actor_participant_index[OWNER])
        assert attach_product(dl, case, record_id, held)
        assert attach_case_content(dl, case, "vulnerability_items", item)


def ownership_transfer_offered(net: LedgerNetwork) -> None:
    """The Owner offered the bystander the case, and the CASE_MANAGER
    recorded the Offer and sent every replica its entry (CM-21-006)."""
    run_in_act(offer_ownership_transfer(net.stores[OWNER], net.case_id))
    net.deliver_applied(OWNER, to=MANAGER)
    for replica in (OWNER, BYSTANDER):
        net.deliver_applied(MANAGER, to=replica)


def case_file(dl: SqliteDataLayer, case_id: str) -> dict[str, Any]:
    """The case and every record it names in *dl*, as stored."""
    case = cast(VulnerabilityCase, dl.read(case_id))
    named = [
        case_id,
        *(str(p) for p in case.actor_participant_index.values()),
        *(entry.id_ for entry in case.embargo_register),
        *(str(_as_id(n)) for n in case.notes),
        *(str(_as_id(r)) for r in case.vulnerability_reports),
    ]
    records = {record_id: dl.read(record_id) for record_id in named}
    return {
        record_id: record.model_dump(mode="json")
        for record_id, record in records.items()
        if record is not None
    }


def new_bodies(dl: SqliteDataLayer, before: set[str]) -> list[dict[str, Any]]:
    """The sealed bodies of the outbox items *dl* queued since *before*."""
    bodies = []
    for activity_id in dl.outbox_list():
        if activity_id in before:
            continue
        body = read_sealed_body_dict(dl, activity_id)
        assert body is not None, f"'{activity_id}' was never sealed"
        bodies.append(body)
    return bodies


def assert_the_owner_asks_the_case_manager(
    net: LedgerNetwork, trigger: OwnerTrigger
) -> list[dict[str, Any]]:
    """Run the Owner's *trigger*; require that its case file is unchanged
    and that it sent something, all of it addressed to the CASE_MANAGER
    alone (PCR-03-002, PCR-08-001).  Returns what it sent."""
    dl = net.stores[OWNER]
    before = case_file(dl, net.case_id)
    queued_before = set(dl.outbox_list())

    run_in_act(trigger(dl, net.case_id))

    assert case_file(dl, net.case_id) == before
    sent = new_bodies(dl, queued_before)
    assert sent, "the trigger sent the CASE_MANAGER nothing to record"
    assert all(set(addressees(body)) == {MANAGER} for body in sent), [
        (body["type"], set(addressees(body))) for body in sent
    ]
    return sent


def assert_the_owner_is_refused(
    net: LedgerNetwork,
    trigger: OwnerTrigger,
    match: str,
    error: type[VultronRefusalError] = VultronRefusalError,
) -> None:
    """Run the Owner's *trigger*; require that it is refused, raising
    *error* with a reason matching *match*, and that its case file and
    outbox are unchanged.  A refusal is the Owner's fault, so an internal
    error does not count, whatever its text."""
    dl = net.stores[OWNER]
    before = case_file(dl, net.case_id)
    queued_before = set(dl.outbox_list())

    with pytest.raises(error, match=match):
        run_in_act(trigger(dl, net.case_id))

    assert case_file(dl, net.case_id) == before
    assert set(dl.outbox_list()) == queued_before
