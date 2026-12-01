#!/usr/bin/env python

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


"""Trigger routes for offers of case content and their decision (CM-34).

A participant offers the CASE_MANAGER a new vulnerability item or case
reference, or a change to an item the case holds; the CASE_MANAGER admits or
declines each offer it holds.
"""

from fastapi import APIRouter, BackgroundTasks, Depends, status

from vultron.adapters.driving.fastapi.deps import (
    get_trigger_dispatcher,
    get_trigger_dl,
)
from vultron.adapters.driving.fastapi.trigger_runner import run_trigger
from vultron.core.models.use_case_result import ActivityResult
from vultron.core.ports.datalayer import DataLayer
from vultron.core.ports.trigger_dispatcher import TriggerDispatcher
from vultron.core.use_cases.triggers.request_bodies import (
    AcceptCaseContentOfferRequest,
    OfferCaseReferenceToCaseRequest,
    OfferVulnerabilityItemToCaseRequest,
    OfferVulnerabilityItemUpdateRequest,
    RejectCaseContentOfferRequest,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    OfferCaseReferenceToCaseTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    OfferVulnerabilityItemUpdateTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
)

router = APIRouter(prefix="/actors", tags=["Triggers"])


@router.post(
    "/{actor_id}/trigger/offer-vulnerability-item-to-case",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Offer the case a new vulnerability item.",
    description=(
        "Queues Offer(Add(VulnerabilityItem)[target=VulnerabilityCase]), the "
        "proposed item in full, addressed to the case's CASE_MANAGER alone "
        "(CM-34-001, PCR-08-001).  The CASE_MANAGER admits or declines it.  "
        "Returns 422 and queues nothing when the actor is not an active "
        "participant of the case (CM-34-009)."
    ),
    operation_id="actors_trigger_offer_vulnerability_item_to_case",
    response_model=ActivityResult,
)
def trigger_offer_vulnerability_item_to_case(
    actor_id: str,
    body: OfferVulnerabilityItemToCaseRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> ActivityResult:
    """Offer the CASE_MANAGER a new vulnerability item.

    Implements:
        CM-34-001, TRIG-01-001, TRIG-01-002, HTTP-03-005, TRIG-02-004,
        TRIG-03-001, TRIG-03-002, TRIG-04-001, TRIG-12-001
    """
    return run_trigger(
        OfferVulnerabilityItemToCaseTriggerRequest(
            actor_id=actor_id,
            case_id=body.case_id,
            name=body.name,
            ids=body.ids,
            vul_notes=body.vul_notes,
        ),
        dispatcher=dispatcher,
        dl=actor_dl,
        background_tasks=background_tasks,
    )


@router.post(
    "/{actor_id}/trigger/offer-vulnerability-item-update",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Offer a change to one of the case's vulnerability items.",
    description=(
        "Queues Offer(Update(VulnerabilityItem))[target=VulnerabilityCase], "
        "the item's id and only the fields the body supplies, addressed to "
        "the case's CASE_MANAGER alone (CM-34-002, PCR-08-001).  An admitted"
        " update replaces the name and appends each id and note the item "
        "lacks (CM-34-007, CM-34-011).  Returns 422 and queues nothing when "
        "the actor is not an active participant of the case (CM-34-009) or "
        "its case holds no such item (CM-34-008)."
    ),
    operation_id="actors_trigger_offer_vulnerability_item_update",
    response_model=ActivityResult,
)
def trigger_offer_vulnerability_item_update(
    actor_id: str,
    body: OfferVulnerabilityItemUpdateRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> ActivityResult:
    """Offer the CASE_MANAGER a change to a vulnerability item.

    Implements:
        CM-34-002, TRIG-01-001, TRIG-01-002, HTTP-03-005, TRIG-02-004,
        TRIG-03-001, TRIG-03-002, TRIG-04-001, TRIG-12-001
    """
    return run_trigger(
        OfferVulnerabilityItemUpdateTriggerRequest(
            actor_id=actor_id,
            case_id=body.case_id,
            item_id=body.item_id,
            name=body.name,
            ids=body.ids,
            vul_notes=body.vul_notes,
        ),
        dispatcher=dispatcher,
        dl=actor_dl,
        background_tasks=background_tasks,
    )


@router.post(
    "/{actor_id}/trigger/offer-case-reference-to-case",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Offer the case a new case reference.",
    description=(
        "Queues Offer(Add(CaseReference)[target=VulnerabilityCase]), the "
        "proposed reference with its id and its url Link, addressed to the "
        "case's CASE_MANAGER alone (CM-34-003, PCR-08-001).  The CASE_MANAGER"
        " admits or declines it.  Returns 422 and queues nothing when the "
        "actor is not an active participant of the case (CM-34-009)."
    ),
    operation_id="actors_trigger_offer_case_reference_to_case",
    response_model=ActivityResult,
)
def trigger_offer_case_reference_to_case(
    actor_id: str,
    body: OfferCaseReferenceToCaseRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> ActivityResult:
    """Offer the CASE_MANAGER a new case reference.

    Implements:
        CM-34-003, TRIG-01-001, TRIG-01-002, HTTP-03-005, TRIG-02-004,
        TRIG-03-001, TRIG-03-002, TRIG-04-001, TRIG-12-001
    """
    return run_trigger(
        OfferCaseReferenceToCaseTriggerRequest(
            actor_id=actor_id,
            case_id=body.case_id,
            url=body.url,
            name=body.name,
        ),
        dispatcher=dispatcher,
        dl=actor_dl,
        background_tasks=background_tasks,
    )


@router.post(
    "/{actor_id}/trigger/accept-case-content-offer",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Admit a content offer as the CASE_MANAGER.",
    description=(
        "The case's CASE_MANAGER admits the item or reference offer "
        "``offer_id`` it holds: it queues an Accept to the offerer, then "
        "commits the offered change as its own ledger entry after the "
        "offer's and applies it to the case (CM-34-004, CM-34-005).  Returns "
        "404 when the case ledger holds no such offer, 409 when the offer is "
        "already answered, and 422 when the actor is not the CASE_MANAGER."
    ),
    operation_id="actors_trigger_accept_case_content_offer",
    response_model=ActivityResult,
)
def trigger_accept_case_content_offer(
    actor_id: str,
    body: AcceptCaseContentOfferRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> ActivityResult:
    """Admit a content offer as the case's CASE_MANAGER.

    Implements:
        CM-34-004, CM-34-005, TRIG-01-001, TRIG-01-002, HTTP-03-005,
        TRIG-02-004, TRIG-03-001, TRIG-03-002, TRIG-04-001, TRIG-12-001
    """
    return run_trigger(
        AcceptCaseContentOfferTriggerRequest(
            actor_id=actor_id,
            case_id=body.case_id,
            offer_id=body.offer_id,
        ),
        dispatcher=dispatcher,
        dl=actor_dl,
        background_tasks=background_tasks,
    )


@router.post(
    "/{actor_id}/trigger/reject-case-content-offer",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Decline a content offer as the CASE_MANAGER.",
    description=(
        "The case's CASE_MANAGER declines the item or reference offer "
        "``offer_id`` it holds: it queues a Reject to the offerer, with the "
        "optional ``reason`` in its summary, and changes nothing in the case"
        " (CM-34-004, CM-34-006).  Returns 404 when the case ledger holds no"
        " such offer, 409 when the offer is already answered, and 422 when "
        "the actor is not the CASE_MANAGER."
    ),
    operation_id="actors_trigger_reject_case_content_offer",
    response_model=ActivityResult,
)
def trigger_reject_case_content_offer(
    actor_id: str,
    body: RejectCaseContentOfferRequest,
    background_tasks: BackgroundTasks,
    dispatcher: TriggerDispatcher = Depends(get_trigger_dispatcher),
    actor_dl: DataLayer = Depends(get_trigger_dl),
) -> ActivityResult:
    """Decline a content offer as the case's CASE_MANAGER.

    Implements:
        CM-34-004, CM-34-006, TRIG-01-001, TRIG-01-002, HTTP-03-005,
        TRIG-02-004, TRIG-03-001, TRIG-03-002, TRIG-04-001, TRIG-12-001
    """
    return run_trigger(
        RejectCaseContentOfferTriggerRequest(
            actor_id=actor_id,
            case_id=body.case_id,
            offer_id=body.offer_id,
            reason=body.reason,
        ),
        dispatcher=dispatcher,
        dl=actor_dl,
        background_tasks=background_tasks,
    )
