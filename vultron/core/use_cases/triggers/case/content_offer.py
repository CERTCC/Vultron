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

"""Trigger use cases for a participant's offer of case content (CM-34).

A participant proposes a new vulnerability item or case reference by
offering the act itself, ``Offer(Add(<record>)[target=VulnerabilityCase])``,
and a change to an item the case holds as
``Offer(Update(VulnerabilityItem))[target=VulnerabilityCase]``, to the
case's CASE_MANAGER alone (CM-34-001 to CM-34-003, PCR-08-001):

- ``offer-vulnerability-item-to-case``
  (:class:`SvcOfferVulnerabilityItemToCaseUseCase`);
- ``offer-case-reference-to-case``
  (:class:`SvcOfferCaseReferenceToCaseUseCase`);
- ``offer-vulnerability-item-update``
  (:class:`SvcOfferVulnerabilityItemUpdateUseCase`);
- ``offer-product-to-participant``
  (:class:`SvcOfferProductToParticipantUseCase`), a new product on a
  vendor's participant record (CM-36-005);
- ``offer-product-update`` (:class:`SvcOfferProductUpdateUseCase`).

The sender changes nothing on its own replica: an admitted offer's change
reaches it as the CASE_MANAGER's own ledger entry (CM-34-005).

The CASE_MANAGER decides a held offer with its own triggers (CM-34-004,
CM-34-010), which read the offer from the case ledger, never from the
request (ASK-01-004):

- ``accept-case-content-offer`` (:class:`SvcAcceptCaseContentOfferUseCase`)
  answers ``Accept`` and commits and applies the change (CM-34-005);
- ``reject-case-content-offer`` (:class:`SvcRejectCaseContentOfferUseCase`)
  answers ``Reject`` and changes nothing (CM-34-006).

No HTTP framework imports permitted here.
"""

import json
import logging
from typing import ClassVar, cast

import py_trees.behaviour

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, OFFER_ID
from vultron.core.behaviors.case.content_offer_tree import (
    admit_case_content_offer_bt,
    decline_case_content_offer_bt,
)
from vultron.core.behaviors.sender.send_tree import sender_side_bt
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import (
    PRODUCT_UPDATE_OFFER,
    VULNERABILITY_ITEM_UPDATE_OFFER,
    OfferedContent,
)
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.product import Product
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.participants.recipients import may_act_on_case
from vultron.core.participants.role_predicate import has_role
from vultron.core.services.case_content import listed_item
from vultron.core.services.case_content_offer import (
    RecordedContentOffer,
    recorded_content_offer,
    require_admissible,
)
from vultron.core.services.case_products import (
    held_product,
    vendor_record,
)
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase
from vultron.core.use_cases.triggers._helpers import (
    resolve_actor,
    resolve_case,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    OfferCaseReferenceToCaseTriggerRequest,
    OfferProductToParticipantTriggerRequest,
    OfferProductUpdateTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    OfferVulnerabilityItemUpdateTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
    VultronWiringError,
)

logger = logging.getLogger(__name__)

#: The reason a ``Reject`` carries when the CASE_MANAGER gives none.
DEFAULT_DECLINE_REASON = "the CASE_MANAGER declined the offer (CM-34-006)"


class _SvcOfferCaseContentBase(SvcActivityTriggerBase):
    """Shared frame: offer the CASE_MANAGER a new record for the case.

    Subclasses build the record (:meth:`_build_record`) and the Offer
    (:meth:`_build_offer`).  An actor that may not act on the case is
    refused before anything is built: the CASE_MANAGER would refuse its
    offer (CM-34-009, RSH-09).
    """

    #: The record's kind, for the log line.
    _LABEL: ClassVar[str]

    def _prepare(self) -> None:
        request = cast(
            OfferVulnerabilityItemToCaseTriggerRequest
            | OfferCaseReferenceToCaseTriggerRequest
            | OfferVulnerabilityItemUpdateTriggerRequest
            | OfferProductToParticipantTriggerRequest
            | OfferProductUpdateTriggerRequest,
            self._request,
        )
        self._actor_id = resolve_actor(request.actor_id, self._dl).id_
        case = resolve_case(request.case_id, self._dl)
        self._case_id = case.id_
        if not may_act_on_case(case, self._dl, self._actor_id):
            raise VultronValidationError(
                f"'{self._actor_id}' is not an active participant of case"
                f" '{self._case_id}', whose CASE_MANAGER refuses its offers"
                " (CM-34-009)"
            )
        self._record = self._build_record(case)

    def _build_record(self, case: VulnerabilityCase) -> OfferedContent:
        """The record the participant proposes, authored at this act."""
        raise NotImplementedError

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        """Build and persist the Offer through the port."""
        raise NotImplementedError

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        def _build_activities(case_manager_id: str) -> list[str]:
            activity_id, activity_blob = self._build_offer(case_manager_id)
            self._captured["activity"] = json.loads(activity_blob)
            return [activity_id]

        # The Offer goes to the CASE_MANAGER or nowhere (PCR-08-011): the
        # tree fails before anything is built when the case names none.
        return sender_side_bt(
            case_id=self._case_id, activity_builder=_build_activities
        )

    def _handle_result(self) -> None:
        logger.info(
            "Actor '%s' offered the CASE_MANAGER %s '%s' for case '%s'"
            " (CM-34)",
            self._actor_id,
            self._LABEL,
            self._record.id_,
            self._case_id,
        )


class SvcOfferVulnerabilityItemToCaseUseCase(_SvcOfferCaseContentBase):
    """Offer the CASE_MANAGER a new vulnerability item (CM-34-001).

    Sends ``Offer(Add(VulnerabilityItem)[target=VulnerabilityCase])``, the
    item in full, to the case's CASE_MANAGER only.
    """

    _LABEL = "vulnerability item"

    def _build_record(self, case: VulnerabilityCase) -> VulnerabilityItem:
        request = cast(
            OfferVulnerabilityItemToCaseTriggerRequest, self._request
        )
        return VulnerabilityItem(
            name=request.name,
            ids=list(request.ids),
            vul_notes=list(request.vul_notes),
            context=self._case_id,
            attributed_to=self._actor_id,
            published=self._at,
            updated=self._at,
        )

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        return self._factory.offer_vulnerability_item_to_case(
            item=cast(VulnerabilityItem, self._record),
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


class SvcOfferCaseReferenceToCaseUseCase(_SvcOfferCaseContentBase):
    """Offer the CASE_MANAGER a new case reference (CM-34-003).

    Sends ``Offer(Add(CaseReference)[target=VulnerabilityCase])``, the
    reference object with its id and its ``url`` Link, to the case's
    CASE_MANAGER only.
    """

    _LABEL = "case reference"

    def _build_record(self, case: VulnerabilityCase) -> CaseReference:
        request = cast(OfferCaseReferenceToCaseTriggerRequest, self._request)
        return CaseReference(
            url=request.url,
            name=request.name,
            context=self._case_id,
            attributed_to=self._actor_id,
            published=self._at,
            updated=self._at,
        )

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        return self._factory.offer_case_reference_to_case(
            reference=cast(CaseReference, self._record),
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


class SvcOfferVulnerabilityItemUpdateUseCase(_SvcOfferCaseContentBase):
    """Offer the CASE_MANAGER a change to an item the case holds (CM-34-002).

    Sends ``Offer(Update(VulnerabilityItem))[target=VulnerabilityCase]`` to
    the case's CASE_MANAGER only.  The ``Update`` carries the item's id and
    only the fields the request supplies, so an admitted update changes
    those alone (CM-34-007).  The item's own ``published`` and ``updated``
    come from this actor's replica: every item states ``published``, and
    this actor is not the item's author, so it reads no time of its own
    into it (AKM-02-006).  An item the replica's
    case does not hold is refused before anything is built: there is no
    item to name, and the CASE_MANAGER would decline the update
    (CM-34-008, RSH-09).
    """

    _LABEL = VULNERABILITY_ITEM_UPDATE_OFFER.label

    def _build_record(self, case: VulnerabilityCase) -> VulnerabilityItem:
        request = cast(
            OfferVulnerabilityItemUpdateTriggerRequest, self._request
        )
        held = listed_item(self._dl, case, request.item_id)
        if held is None:
            raise VultronValidationError(
                f"case '{self._case_id}' holds no vulnerability item"
                f" '{request.item_id}' to update (CM-34-008)"
            )
        # A field the request leaves out stays absent or empty, which
        # supplies nothing, so the update states only what it changes
        # (CM-34-007).
        return VulnerabilityItem(
            id_=held.id_,
            published=held.published,
            updated=held.updated,
            name=request.name,
            ids=list(request.ids),
            vul_notes=list(request.vul_notes),
        )

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        return self._factory.offer_vulnerability_item_update(
            item=cast(VulnerabilityItem, self._record),
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


def _product(**fields: object) -> Product:
    """A :class:`Product` from *fields*, its path rules a request's to meet.

    Raises:
        VultronValidationError: The fields break a rule of the product's
            CSAF structure, such as a ``vendor`` branch (CM-36-003,
            CM-36-004).
    """
    try:
        return Product.model_validate(fields)
    except ValueError as exc:
        raise VultronValidationError(
            f"the offered product is not a valid CSAF full product name: {exc}"
        ) from exc


def _product_content(
    request: OfferProductToParticipantTriggerRequest
    | OfferProductUpdateTriggerRequest,
) -> dict[str, object]:
    """The CSAF fields *request* supplies, none it leaves out."""
    return {
        name: getattr(request, name)
        for name in (
            "branches",
            "product_identification_helper",
            "beginning_product_reference",
            "subpaths",
        )
        if name in request.model_fields_set
    }


class SvcOfferProductToParticipantUseCase(_SvcOfferCaseContentBase):
    """Offer the CASE_MANAGER a new product for a vendor (CM-36-005).

    Sends ``Offer(Add(Product)[target=CaseParticipant])``, the product in
    full with the vendor's participant record as the ``Add``'s target, to
    the case's CASE_MANAGER only; the Offer targets the case.  A record
    the replica's case does not hold, or that is not a VENDOR's, is refused
    before anything is built: the CASE_MANAGER would decline the offer
    (CM-36-002, RSH-09).
    """

    _LABEL = "product"

    def _build_record(self, case: VulnerabilityCase) -> Product:
        request = cast(OfferProductToParticipantTriggerRequest, self._request)
        if vendor_record(self._dl, case, request.participant_id) is None:
            raise VultronValidationError(
                f"case '{self._case_id}' holds no VENDOR participant record"
                f" '{request.participant_id}' to hold the product (CM-36-002)"
            )
        return _product(
            name=request.name,
            context=self._case_id,
            attributed_to=self._actor_id,
            published=self._at,
            updated=self._at,
            **_product_content(request),
        )

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        request = cast(OfferProductToParticipantTriggerRequest, self._request)
        return self._factory.offer_product_to_participant(
            product=cast(Product, self._record),
            participant_id=request.participant_id,
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


class SvcOfferProductUpdateUseCase(_SvcOfferCaseContentBase):
    """Offer the CASE_MANAGER a change to a product the case holds (CM-36-005).

    Sends ``Offer(Update(Product))[target=VulnerabilityCase]`` to the case's
    CASE_MANAGER only.  The ``Update`` carries the product's id, its name
    (CSAF requires one, so the held name stands when the request gives
    none, and an equal name changes nothing) and only the other fields the
    request supplies, so an admitted update changes those alone
    (CM-36-007).  Its ``published`` and ``updated`` come from this actor's
    replica (AKM-02-006).  A product the replica's case does not hold is
    refused before anything is built (CM-36-006, RSH-09).
    """

    _LABEL = PRODUCT_UPDATE_OFFER.label

    def _build_record(self, case: VulnerabilityCase) -> Product:
        request = cast(OfferProductUpdateTriggerRequest, self._request)
        held = held_product(self._dl, case, request.product_id)
        if held is None:
            raise VultronValidationError(
                f"case '{self._case_id}' holds no product"
                f" '{request.product_id}' to update (CM-36-006)"
            )
        return _product(
            id_=held.id_,
            published=held.published,
            updated=held.updated,
            name=request.name or held.name,
            **_product_content(request),
        )

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        return self._factory.offer_product_update(
            product=cast(Product, self._record),
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


class _SvcCaseContentOfferDecisionBase(SvcActivityTriggerBase):
    """Shared frame: the CASE_MANAGER decides a content offer it holds.

    Refused before anything is sent (TRIG-03, RSH-09) when the actor is not
    the case's CASE_MANAGER, when the case ledger records no such offer, and
    when the offer is already answered: an offer is decided once
    (ASK-02-002).
    """

    #: The decision in words, for the log line.
    _VERB: ClassVar[str]

    def _prepare(self) -> None:
        request = cast(
            AcceptCaseContentOfferTriggerRequest
            | RejectCaseContentOfferTriggerRequest,
            self._request,
        )
        self._actor_id = resolve_actor(request.actor_id, self._dl).id_
        case = resolve_case(request.case_id, self._dl)
        self._case_id = case.id_
        if not has_role(
            self._actor_id, self._case_id, CVDRole.CASE_MANAGER, self._dl
        ):
            raise VultronValidationError(
                f"'{self._actor_id}' is not the CASE_MANAGER of case"
                f" '{self._case_id}': only the CASE_MANAGER decides a content"
                " offer (CM-34-004)"
            )
        self._offer = recorded_content_offer(
            self._dl, self._case_id, request.offer_id
        )
        if not self._offer.is_open:
            answer = cast(RecordedContentOffer, self._offer).answer
            raise VultronInvalidStateTransitionError(
                f"content offer '{request.offer_id}' in case"
                f" '{self._case_id}' is already answered by"
                f" '{answer.log_object_id if answer else ''}'; an offer is"
                " decided once (ASK-02-002)"
            )
        self._check_decidable(case)

    def _check_decidable(self, case: VulnerabilityCase) -> None:
        """Refuse a decision the case cannot take; the default refuses none."""

    def _seeded(
        self, tree: py_trees.behaviour.Behaviour
    ) -> py_trees.behaviour.Behaviour:
        """*tree* with the case and the offer it decides seeded (BTND-01-008)."""
        return with_act_keys(
            tree, {CASE_ID: self._case_id, OFFER_ID: self._offer.offer_id}
        )

    def _handle_result(self) -> None:
        logger.info(
            "CASE_MANAGER '%s' %s %s offer '%s' from '%s' in case '%s'"
            " (CM-34-004)",
            self._actor_id,
            self._VERB,
            self._offer.kind.label,
            self._offer.offer_id,
            self._offer.offerer_id,
            self._case_id,
        )


class SvcAcceptCaseContentOfferUseCase(_SvcCaseContentOfferDecisionBase):
    """The CASE_MANAGER admits a content offer (CM-34-004, CM-34-005).

    Sends the offerer ``Accept``, then commits the change the offered act
    states as its own entry after the offer's and applies it to the case.
    An offer whose record the case already lists is refused: the case would
    gain nothing, and the answer would claim a change it did not make.  So is
    one whose record id already names an object this store holds.
    """

    _VERB = "admitted"

    def _check_decidable(self, case: VulnerabilityCase) -> None:
        # Asked here so the caller hears a refusal before any act runs; the
        # admit subtree asks it again, for an automatic admission too.
        # Read through the port given to the use case: ``_factory`` is set
        # only once ``_prepare()`` returns.
        if self._trigger_activity is None:
            raise VultronWiringError(
                f"{type(self).__name__} requires a TriggerActivityPort to"
                f" read offer '{self._offer.offer_id}' as received"
            )
        require_admissible(
            self._dl,
            case,
            self._offer,
            self._trigger_activity.held_offered_content(self._offer.offer_id),
        )

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return self._seeded(
            admit_case_content_offer_bt(captured=self._captured)
        )


class SvcRejectCaseContentOfferUseCase(_SvcCaseContentOfferDecisionBase):
    """The CASE_MANAGER declines a content offer (CM-34-004, CM-34-006).

    Sends the offerer ``Reject``, with the request's ``reason`` (or a
    default) in its ``summary``, and changes nothing in the case.
    """

    _VERB = "declined"

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        request = cast(RejectCaseContentOfferTriggerRequest, self._request)
        return self._seeded(
            decline_case_content_offer_bt(
                reason=request.reason or DEFAULT_DECLINE_REASON,
                captured=self._captured,
            )
        )


__all__ = [
    "DEFAULT_DECLINE_REASON",
    "SvcAcceptCaseContentOfferUseCase",
    "SvcOfferCaseReferenceToCaseUseCase",
    "SvcOfferProductToParticipantUseCase",
    "SvcOfferProductUpdateUseCase",
    "SvcOfferVulnerabilityItemToCaseUseCase",
    "SvcOfferVulnerabilityItemUpdateUseCase",
    "SvcRejectCaseContentOfferUseCase",
]
