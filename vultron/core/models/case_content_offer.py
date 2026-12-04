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
"""The kinds of case content a participant may offer a case (CM-34, CM-36).

A participant offers the act it proposes, and the CASE_MANAGER admits or
declines it (ADR-0187).  Each kind names its offer's semantic type, the two
answers that close it (ASK-03-001), the ledger semantic type of the change
an admitted offer makes, the record the offered act carries, the case list
that holds it and whether the offer brings a new record or changes one the
case holds.  One table serves every tree and trigger that handles an offer,
so a new kind is one more row.

A product is case content held on a participant record, its vendor's, not
on a list of the case's own (CM-36-001): its ``Add`` targets that record.
"""

from dataclasses import dataclass
from typing import Literal

from vultron.core.models.case_reference import CaseReference
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.product import Product
from vultron.core.models.vulnerability_item import VulnerabilityItem

#: The list an admitted offer's record joins: one of the case's own, or
#: ``products``, a vendor participant record's (CM-36-001).
type ContentListField = Literal[
    "vulnerability_items", "case_references", "products"
]

#: A record a participant may offer.
type OfferedContent = VulnerabilityItem | CaseReference | Product

#: What an admitted offer does to its record: ``"add"`` lists a record new
#: to the case (CM-34-001, CM-34-003), ``"update"`` changes one the case
#: already holds (CM-34-002, CM-34-007).
type ContentOfferAction = Literal["add", "update"]


@dataclass(frozen=True, slots=True)
class CaseContentOfferKind:
    """One kind of case content offer, and what its admission changes.

    Attributes:
        offer: The offer's semantic type, its ledger entry's label.
        accept: The CASE_MANAGER's ``Accept`` of it (CM-34-004).
        reject: The CASE_MANAGER's ``Reject`` of it (CM-34-004).
        change: The ledger label of the change an admitted offer makes, the
            CASE_MANAGER's own entry after the offer's (CM-34-005).
        record_class: The record the offered act carries.
        list_field: The list that holds the record: the case's, or the
            target participant record's ``products``.
        label: The kind in words, for log lines and reasons.
        action: Whether the offer adds a new record or updates a held one.
    """

    offer: MessageSemantics
    accept: MessageSemantics
    reject: MessageSemantics
    change: MessageSemantics
    record_class: type[OfferedContent]
    list_field: ContentListField
    label: str
    action: ContentOfferAction = "add"

    @property
    def updates(self) -> bool:
        """Whether an admitted offer changes a record the case holds."""
        return self.action == "update"

    @property
    def on_participant(self) -> bool:
        """Whether the record sits on a participant record, not the case."""
        return self.list_field == "products"

    @property
    def answers(self) -> frozenset[str]:
        """The semantic types of the two answers that close this kind."""
        return frozenset({self.accept.value, self.reject.value})


#: ``Offer(Add(VulnerabilityItem, target=<case>))`` (CM-34-001).
VULNERABILITY_ITEM_OFFER = CaseContentOfferKind(
    offer=MessageSemantics.OFFER_VULNERABILITY_ITEM_TO_CASE,
    accept=MessageSemantics.ACCEPT_VULNERABILITY_ITEM_OFFER,
    reject=MessageSemantics.REJECT_VULNERABILITY_ITEM_OFFER,
    change=MessageSemantics.ADD_VULNERABILITY_ITEM_TO_CASE,
    record_class=VulnerabilityItem,
    list_field="vulnerability_items",
    label="vulnerability item",
)

#: ``Offer(Add(CaseReference, target=<case>))`` (CM-34-003).
CASE_REFERENCE_OFFER = CaseContentOfferKind(
    offer=MessageSemantics.OFFER_CASE_REFERENCE_TO_CASE,
    accept=MessageSemantics.ACCEPT_CASE_REFERENCE_OFFER,
    reject=MessageSemantics.REJECT_CASE_REFERENCE_OFFER,
    change=MessageSemantics.ADD_CASE_REFERENCE_TO_CASE,
    record_class=CaseReference,
    list_field="case_references",
    label="case reference",
)

#: ``Offer(Update(VulnerabilityItem))[target=<case>]`` (CM-34-002).
VULNERABILITY_ITEM_UPDATE_OFFER = CaseContentOfferKind(
    offer=MessageSemantics.OFFER_VULNERABILITY_ITEM_UPDATE,
    accept=MessageSemantics.ACCEPT_VULNERABILITY_ITEM_UPDATE_OFFER,
    reject=MessageSemantics.REJECT_VULNERABILITY_ITEM_UPDATE_OFFER,
    change=MessageSemantics.UPDATE_VULNERABILITY_ITEM,
    record_class=VulnerabilityItem,
    list_field="vulnerability_items",
    label="vulnerability item update",
    action="update",
)

#: ``Offer(Add(Product, target=<participant>))[target=<case>]`` (CM-36-005).
PRODUCT_OFFER = CaseContentOfferKind(
    offer=MessageSemantics.OFFER_PRODUCT_TO_PARTICIPANT,
    accept=MessageSemantics.ACCEPT_PRODUCT_OFFER,
    reject=MessageSemantics.REJECT_PRODUCT_OFFER,
    change=MessageSemantics.ADD_PRODUCT_TO_PARTICIPANT,
    record_class=Product,
    list_field="products",
    label="product",
)

#: ``Offer(Update(Product))[target=<case>]`` (CM-36-005).
PRODUCT_UPDATE_OFFER = CaseContentOfferKind(
    offer=MessageSemantics.OFFER_PRODUCT_UPDATE,
    accept=MessageSemantics.ACCEPT_PRODUCT_UPDATE_OFFER,
    reject=MessageSemantics.REJECT_PRODUCT_UPDATE_OFFER,
    change=MessageSemantics.UPDATE_PRODUCT,
    record_class=Product,
    list_field="products",
    label="product update",
    action="update",
)

#: Every kind, keyed by its offer's semantic type.
CASE_CONTENT_OFFER_KINDS: dict[str, CaseContentOfferKind] = {
    kind.offer.value: kind
    for kind in (
        VULNERABILITY_ITEM_OFFER,
        CASE_REFERENCE_OFFER,
        VULNERABILITY_ITEM_UPDATE_OFFER,
        PRODUCT_OFFER,
        PRODUCT_UPDATE_OFFER,
    )
}


__all__ = [
    "CASE_CONTENT_OFFER_KINDS",
    "CASE_REFERENCE_OFFER",
    "CaseContentOfferKind",
    "ContentListField",
    "ContentOfferAction",
    "OfferedContent",
    "PRODUCT_OFFER",
    "PRODUCT_UPDATE_OFFER",
    "VULNERABILITY_ITEM_OFFER",
    "VULNERABILITY_ITEM_UPDATE_OFFER",
]
