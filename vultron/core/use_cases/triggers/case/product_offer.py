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
"""Trigger use cases for a participant's offer of a product (CM-36-005).

- ``offer-product-to-participant``
  (:class:`SvcOfferProductToParticipantUseCase`), a new product on a
  vendor's participant record;
- ``offer-product-update`` (:class:`SvcOfferProductUpdateUseCase`), a change
  to a product the case holds.

Each sends its ``Offer`` to the case's CASE_MANAGER alone, through the
shared frame of :mod:`vultron.core.use_cases.triggers.case.content_offer`,
and refuses before anything is built an offer the CASE_MANAGER would
decline (RSH-09).  The CASE_MANAGER decides it with the shared
``accept-case-content-offer`` and ``reject-case-content-offer`` triggers.

No HTTP framework imports permitted here.
"""

from typing import cast

from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import PRODUCT_UPDATE_OFFER
from vultron.core.models.product import Product
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.case_products import (
    held_product,
    product_holder,
    vendor_record,
)
from vultron.core.services.content_offer_admission import combination_refusal
from vultron.core.services.product_update import revised_product
from vultron.core.use_cases.triggers.case.content_offer import (
    _SvcOfferCaseContentBase,
)
from vultron.core.use_cases.triggers.requests import (
    OfferProductToParticipantTriggerRequest,
    OfferProductUpdateTriggerRequest,
)
from vultron.errors import VultronValidationError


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


def _require_combinable(
    dl: CasePersistence,
    case: VulnerabilityCase,
    product: Product,
    holder_id: str,
) -> None:
    """Refuse a combined product the CASE_MANAGER would decline (CM-36-006).

    *product*, held on the record *holder_id*, meets the same rules of a
    combined product's path the CASE_MANAGER's admission checks ask
    (:func:`combination_refusal`, CM-36-004, RSH-09).

    Raises:
        VultronValidationError: The product breaks one of them.
    """
    reason = combination_refusal(dl, case, product, holder_id)
    if reason is not None:
        raise VultronValidationError(
            f"the CASE_MANAGER of case '{case.id_}' would decline product"
            f" '{product.id_}': {reason}"
        )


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
        offered = _product(
            name=request.name,
            context=self._case_id,
            attributed_to=self._actor_id,
            published=self._at,
            updated=self._at,
            **_product_content(request),
        )
        _require_combinable(self._dl, case, offered, request.participant_id)
        return offered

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
    replica (AKM-02-006).  A product the replica's case does not hold, and
    an update that would leave it an invalid product or a combination the
    CASE_MANAGER would decline, are refused before anything is sent
    (CM-36-003, CM-36-004, CM-36-006, RSH-09).
    """

    _LABEL = PRODUCT_UPDATE_OFFER.label

    def _build_record(self, case: VulnerabilityCase) -> Product:
        request = cast(OfferProductUpdateTriggerRequest, self._request)
        holder = product_holder(self._dl, case, request.product_id)
        held = held_product(self._dl, case, request.product_id)
        if holder is None or held is None:
            raise VultronValidationError(
                f"case '{self._case_id}' holds no product"
                f" '{request.product_id}' to update (CM-36-006)"
            )
        content = _product_content(request)
        if held.is_combined and ("subpaths" in content) != (
            "beginning_product_reference" in content
        ):
            # A combined product's path is one statement: a change to its
            # steps or its beginning restates the other half as held.
            content.setdefault(
                "beginning_product_reference", held.beginning_product_reference
            )
            content.setdefault("subpaths", held.subpaths)
        update = _product(
            id_=held.id_,
            published=held.published,
            updated=held.updated,
            name=request.name or held.name,
            **content,
        )
        try:
            revised = revised_product(held, update)
        except ValueError as exc:
            raise VultronValidationError(
                f"product '{held.id_}' with this update would not be a valid"
                f" CSAF full product name: {exc} (CM-36-003, CM-36-004)"
            ) from exc
        _require_combinable(self._dl, case, revised, holder.id_)
        return update

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        return self._factory.offer_product_update(
            product=cast(Product, self._record),
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


__all__ = [
    "SvcOfferProductToParticipantUseCase",
    "SvcOfferProductUpdateUseCase",
]
