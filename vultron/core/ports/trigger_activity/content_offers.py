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


"""TriggerContentOffersPort: the case-content-offer part of
:class:`~vultron.core.ports.trigger_activity.TriggerActivityPort`.

A participant offers the act it proposes, ``Offer(Add(VulnerabilityItem,
target=<case>))``, ``Offer(Add(CaseReference, target=<case>))`` or
``Offer(Update(VulnerabilityItem), target=<case>)`` (CM-34-001 to
CM-34-003), or ``Offer(Add(Product, target=<participant>), target=<case>)``
or ``Offer(Update(Product), target=<case>)`` (CM-36-005), and the
CASE_MANAGER answers with an ``Accept`` or a ``Reject`` (CM-34-004).  An
author declares a product status of a held product, not offering it, as
``Add(ProductStatus, target=<participant>)`` (CM-37-007).
"""

from datetime import datetime
from typing import Protocol

from vultron.core.models.case_content_offer import OfferedContent
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.vulnerability_item import VulnerabilityItem


class TriggerContentOffersPort(Protocol):
    """Offers of case content, and the CASE_MANAGER's answers to them.

    Each builds, persists and seals one activity and returns
    ``(activity_id, activity_blob)``; the caller queues it.
    """

    def offer_vulnerability_item_to_case(
        self,
        item: VulnerabilityItem,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """``Offer(Add(VulnerabilityItem)[target=VulnerabilityCase])`` (CM-34-001).

        The ``Add`` carries *item* in full, with the case as its target.
        """
        ...

    def offer_case_reference_to_case(
        self,
        reference: CaseReference,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """``Offer(Add(CaseReference)[target=VulnerabilityCase])`` (CM-34-003).

        The ``Add`` carries *reference* in full, its id and its ``url`` Link.
        """
        ...

    def offer_vulnerability_item_update(
        self,
        item: VulnerabilityItem,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """``Offer(Update(VulnerabilityItem))[target=VulnerabilityCase]`` (CM-34-002).

        The ``Update`` carries *item*: the id of an item the case holds and
        only the fields the participant changes (CM-34-007).
        """
        ...

    def offer_product_to_participant(
        self,
        product: Product,
        participant_id: str,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """``Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase]``.

        The ``Add`` carries *product* in full, with the vendor's participant
        record *participant_id* as its target; the Offer targets the case
        (CM-36-005).
        """
        ...

    def offer_product_update(
        self,
        product: Product,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """``Offer(Update(Product))[target=VulnerabilityCase]`` (CM-36-005).

        The ``Update`` carries *product*: the id of a product the case holds
        and only the fields the participant changes (CM-36-007).
        """
        ...

    def add_product_status_to_participant(
        self,
        status: ProductStatus,
        participant_id: str,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """``Add(ProductStatus)[target=CaseParticipant]`` (CM-37-007).

        The ``Add`` carries *status* in full, with the vendor's participant
        record *participant_id* as its target and the case as its
        ``context``; the CASE_MANAGER admits it whole or refuses it whole.
        """
        ...

    def held_offered_content(self, offer_id: str) -> OfferedContent:
        """The record the held content offer *offer_id* proposes, in full.

        Read from the offer as this actor received it: the parse edge set
        aside every key the record does not define (MV-11), so the record
        is the one the offer states (ASK-01-004, DL-06-007).

        Raises:
            VultronNotFoundError: no offer is held under *offer_id*.
            VultronValidationError: the offer held under *offer_id* carries
                no vulnerability item, case reference or product.
        """
        ...

    def emit_accept_case_content_offer(
        self,
        offer_id: str,
        case_id: str,
        actor: str,
        to: list[str],
        id_: str,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """The CASE_MANAGER's ``Accept`` of the content offer *offer_id* (CM-34-004).

        Embeds the offer as this actor received it, with ``inReplyTo``
        naming it; the record the offered ``Add`` carries picks the answer's
        type.

        Raises:
            VultronNotFoundError: no offer is held under *offer_id*.
        """
        ...

    def emit_reject_case_content_offer(
        self,
        offer_id: str,
        case_id: str,
        actor: str,
        to: list[str],
        id_: str,
        summary: str,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """The CASE_MANAGER's ``Reject`` of the content offer *offer_id* (CM-34-004).

        As :meth:`emit_accept_case_content_offer`; *summary* carries the
        reason for the decline.

        Raises:
            VultronNotFoundError: no offer is held under *offer_id*.
        """
        ...
