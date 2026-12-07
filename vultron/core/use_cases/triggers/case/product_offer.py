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
and its tree refuses, before anything is sent, an offer the CASE_MANAGER
would decline (RSH-09), with the lookups of
:mod:`vultron.core.behaviors.case.nodes.product_offer_lookups`.  The
CASE_MANAGER decides it with the shared
``accept-case-content-offer`` and ``reject-case-content-offer`` triggers.

No HTTP framework imports permitted here.
"""

from typing import cast

import py_trees.behaviour

from vultron.core.behaviors.case.nodes.product_offer_lookups import (
    BuildOfferedProductNode,
    BuildProductUpdateOfferNode,
    RequireCombinableOfferedProductNode,
    RequireCombinableProductUpdateNode,
    RequireVendorRecordNode,
)
from vultron.core.models.case_content_offer import PRODUCT_UPDATE_OFFER
from vultron.core.models.product import Product
from vultron.core.use_cases.triggers.case.content_offer import (
    _SvcOfferCaseContentBase,
)
from vultron.core.use_cases.triggers.requests import (
    OfferProductToParticipantTriggerRequest,
)


class SvcOfferProductToParticipantUseCase(_SvcOfferCaseContentBase):
    """Offer the CASE_MANAGER a new product for a vendor (CM-36-005).

    Sends ``Offer(Add(Product)[target=CaseParticipant])``, the product in
    full with the vendor's participant record as the ``Add``'s target, to
    the case's CASE_MANAGER only; the Offer targets the case.  A record
    the replica's case does not hold, or that is not a VENDOR's, and a
    combined product the CASE_MANAGER would decline, are refused before
    anything is sent (CM-36-002, CM-36-006, RSH-09).
    """

    _LABEL = "product"

    def _record_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [
            RequireVendorRecordNode(self._result_out),
            BuildOfferedProductNode(self._result_out),
            RequireCombinableOfferedProductNode(self._result_out),
        ]

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        request = cast(OfferProductToParticipantTriggerRequest, self._request)
        return self._factory.offer_product_to_participant(
            product=cast(Product, self._offered_record()),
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
    and only the other fields the request supplies (CM-36-007), with the
    product's own times from this actor's replica (AKM-02-006)
    (:class:`BuildProductUpdateOfferNode`).  A product the replica's case
    does not hold, and an update that would leave it an invalid product or a
    combination the CASE_MANAGER would decline, are refused before anything
    is sent (CM-36-003, CM-36-004, CM-36-006, RSH-09).
    """

    _LABEL = PRODUCT_UPDATE_OFFER.label

    def _record_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [
            BuildProductUpdateOfferNode(self._result_out),
            RequireCombinableProductUpdateNode(self._result_out),
        ]

    def _build_offer(self, case_manager_id: str) -> tuple[str, str]:
        return self._factory.offer_product_update(
            product=cast(Product, self._offered_record()),
            case_id=self._case_id,
            actor=self._actor_id,
            to=[case_manager_id],
            at=self._at,
        )


__all__ = [
    "SvcOfferProductToParticipantUseCase",
    "SvcOfferProductUpdateUseCase",
]
