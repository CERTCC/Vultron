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
"""The lookups a product-offer trigger's tree runs first (CM-36-005).

A participant's product offer is refused before anything is built or sent
when the CASE_MANAGER would decline it (CM-36-002, CM-36-006, RSH-09), and
each check reads the store, so each is a lookup node at the front of the
trigger's tree (BT-25-009), after the offerer check
(:class:`~vultron.core.behaviors.case.nodes.content_offer_lookups.RequireActiveOffererNode`):

- a new product: :class:`RequireVendorRecordNode`, then
  :class:`BuildOfferedProductNode`, then
  :class:`RequireCombinableOfferedProductNode`;
- a product update: :class:`BuildProductUpdateOfferNode`, then
  :class:`RequireCombinableProductUpdateNode`.

Each reads the case from ``/case_id``, seeded by the trigger for the node's
tick, and the record or product the request names from ``/participant_id``
or ``/product_id``, seeded from the request.
"""

from datetime import datetime

from py_trees.common import Status
from pydantic import ValidationError

from vultron.core.behaviors.act_key_ports import act_value
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    OFFERED_RECORD,
    PARTICIPANT_ID,
    PRODUCT_ID,
)
from vultron.core.behaviors.case.nodes.content_offer_lookups import (
    BuildOfferedRecordNode,
)
from vultron.core.behaviors.trigger_lookups import TriggerLookupNode
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.product import Product
from vultron.core.services.case_products import (
    held_product,
    product_holder,
    vendor_record,
)
from vultron.core.services.content_offer_admission import combination_refusal
from vultron.core.services.product_update import revised_product
from vultron.errors import VultronValidationError

__all__ = [
    "BuildOfferedProductNode",
    "BuildProductUpdateOfferNode",
    "RequireCombinableOfferedProductNode",
    "RequireCombinableProductUpdateNode",
    "RequireVendorRecordNode",
]


def _product(fields: dict[str, object]) -> Product:
    """A :class:`Product` from *fields*, its path rules a request's to meet.

    Raises:
        VultronValidationError: The fields break a rule of the product's
            CSAF structure, such as a ``vendor`` branch (CM-36-003,
            CM-36-004).
    """
    try:
        return Product.model_validate(fields)
    except ValidationError as exc:
        raise VultronValidationError(
            f"the offered product is not a valid CSAF full product name: {exc}"
        ) from exc


def _held_with_holder(
    node: TriggerLookupNode, case: VulnerabilityCase
) -> tuple[Product, CaseParticipant]:
    """The product *case* holds under *node*'s ``/product_id``, and its holder.

    Raises:
        VultronValidationError: The case holds no such product: there is
            nothing to update, and the CASE_MANAGER would decline the
            update (CM-36-006).
    """
    assert node.datalayer is not None
    product_id = act_value(node, PRODUCT_ID, str)
    holder = product_holder(node.datalayer, case, product_id)
    held = held_product(node.datalayer, case, product_id)
    if holder is None or held is None:
        raise VultronValidationError(
            f"case '{case.id_}' holds no product '{product_id}' to update"
            " (CM-36-006)"
        )
    return held, holder


class RequireVendorRecordNode(TriggerLookupNode):
    """Refuse a product for a record that is not a VENDOR's (CM-36-002).

    Reads ``/participant_id``, seeded from the request, and refuses with
    ``VultronValidationError`` (HTTP 422) a record the replica's case does
    not hold, or one whose participant is not a vendor: the CASE_MANAGER
    would decline the offer (CM-36-006, RSH-09).
    """

    READS = (CASE_ID, PARTICIPANT_ID)
    SEEDED = (PARTICIPANT_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case, failure = self._found_case()
        if failure is not None:
            return failure
        participant_id = act_value(self, PARTICIPANT_ID, str)
        if vendor_record(self.datalayer, case, participant_id) is not None:
            return Status.SUCCESS
        return self._refuse(
            VultronValidationError(
                f"case '{case.id_}' holds no VENDOR participant record"
                f" '{participant_id}' to hold the product (CM-36-002)"
            )
        )


class BuildOfferedProductNode(BuildOfferedRecordNode):
    """Build the new product a participant offers for a vendor (CM-36-005)."""

    def _build(
        self,
        case: VulnerabilityCase,
        fields: dict[str, object],
        at: datetime,
    ) -> Product:
        return _product({**fields, **self._authored(case, at)})


class BuildProductUpdateOfferNode(BuildOfferedRecordNode):
    """Build the update a participant offers to a product the case holds.

    The ``Update`` carries the product's id, its name (CSAF requires one,
    so the held name stands when the request gives none) and only the other
    fields the request supplies, so an admitted update changes those alone
    (CM-36-007).  Its ``published`` and ``updated`` come from this actor's
    replica (AKM-02-006).  A combined product's path is one statement, so a
    change to its steps or its beginning restates the other half as held.
    A product ``/product_id`` names that the replica's case does not hold
    is refused (CM-36-006, RSH-09).
    """

    READS = (*BuildOfferedRecordNode.READS, PRODUCT_ID)
    SEEDED = (*BuildOfferedRecordNode.SEEDED, PRODUCT_ID)

    def _build(
        self,
        case: VulnerabilityCase,
        fields: dict[str, object],
        at: datetime,
    ) -> Product:
        held, _holder = _held_with_holder(self, case)
        content = dict(fields)
        if held.is_combined and ("subpaths" in content) != (
            "beginning_product_reference" in content
        ):
            content.setdefault(
                "beginning_product_reference", held.beginning_product_reference
            )
            content.setdefault("subpaths", held.subpaths)
        return _product(
            {
                **content,
                "id_": held.id_,
                "published": held.published,
                "updated": held.updated,
                "name": fields.get("name") or held.name,
            }
        )


class _RequireCombinableProductNode(TriggerLookupNode):
    """Refuse a combined product the CASE_MANAGER would decline (CM-36-006).

    Reads ``/offered_record``, published by the build node ahead of it, and
    judges the product as the case would hold it, on its holder's record
    (:meth:`_as_held`), by the same rules of a combined product's path the
    CASE_MANAGER's admission checks ask (``combination_refusal``,
    CM-36-004, RSH-09).  A product that breaks one is refused with
    ``VultronValidationError`` (HTTP 422).
    """

    READS = (CASE_ID, OFFERED_RECORD)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case, failure = self._found_case()
        if failure is not None:
            return failure
        offered = act_value(self, OFFERED_RECORD, Product)
        try:
            product, holder_id = self._as_held(case, offered)
        except VultronValidationError as exc:
            return self._refuse(exc)
        reason = combination_refusal(self.datalayer, case, product, holder_id)
        if reason is None:
            return Status.SUCCESS
        return self._refuse(
            VultronValidationError(
                f"the CASE_MANAGER of case '{case.id_}' would decline"
                f" product '{product.id_}': {reason}"
            )
        )

    def _as_held(
        self, case: VulnerabilityCase, offered: Product
    ) -> tuple[Product, str]:
        """The product the case would hold once admitted, and its holder."""
        raise NotImplementedError


class RequireCombinableOfferedProductNode(_RequireCombinableProductNode):
    """Judge a new product as offered, on the record ``/participant_id`` names."""

    READS = (*_RequireCombinableProductNode.READS, PARTICIPANT_ID)
    SEEDED = (PARTICIPANT_ID,)

    def _as_held(
        self, case: VulnerabilityCase, offered: Product
    ) -> tuple[Product, str]:
        return offered, act_value(self, PARTICIPANT_ID, str)


class RequireCombinableProductUpdateNode(_RequireCombinableProductNode):
    """Judge an update as the held product it would make, on its holder.

    An update that would leave the held product an invalid CSAF full
    product name is refused here too (CM-36-003, CM-36-004).
    """

    READS = (*_RequireCombinableProductNode.READS, PRODUCT_ID)
    SEEDED = (PRODUCT_ID,)

    def _as_held(
        self, case: VulnerabilityCase, offered: Product
    ) -> tuple[Product, str]:
        held, holder = _held_with_holder(self, case)
        try:
            return revised_product(held, offered), holder.id_
        except ValidationError as exc:
            raise VultronValidationError(
                f"product '{held.id_}' with this update would not be a valid"
                f" CSAF full product name: {exc} (CM-36-003, CM-36-004)"
            ) from exc
