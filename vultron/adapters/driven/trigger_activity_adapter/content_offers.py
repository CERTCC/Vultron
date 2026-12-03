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

"""Trigger activity methods for offers of case content and their answers.

Implements
:class:`~vultron.core.ports.trigger_activity.content_offers.TriggerContentOffersPort`
(CM-34-001 to CM-34-004, CM-36-005).
"""

from datetime import datetime

from vultron.adapters.received_archive import read_received_as_received
from vultron.core.models.case_content_offer import OfferedContent
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.errors import VultronValidationError
from vultron.wire.as2.factories import (
    accept_case_content_offer_activity,
    add_product_status_to_participant_activity,
    object_as_received,
    offer_case_reference_to_case_activity,
    offer_product_to_participant_activity,
    offer_product_update_activity,
    offer_vulnerability_item_to_case_activity,
    offer_vulnerability_item_update_activity,
    reject_case_content_offer_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Offer,
)

from ._base import _addressing, _create_and_seal


class _ContentOffersMixin:
    """Trigger activity methods for offers of case content."""

    _dl: CaseOutboxPersistence

    def offer_vulnerability_item_to_case(
        self,
        item: VulnerabilityItem,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist ``Offer(Add(VulnerabilityItem))`` (CM-34-001)."""
        activity = offer_vulnerability_item_to_case_activity(
            item, target=case_id, **_addressing(actor, to, None), at=at
        )
        return _create_and_seal(
            self._dl, activity, "offer_vulnerability_item_to_case"
        )

    def offer_case_reference_to_case(
        self,
        reference: CaseReference,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist ``Offer(Add(CaseReference))`` (CM-34-003)."""
        activity = offer_case_reference_to_case_activity(
            reference, target=case_id, **_addressing(actor, to, None), at=at
        )
        return _create_and_seal(
            self._dl, activity, "offer_case_reference_to_case"
        )

    def offer_vulnerability_item_update(
        self,
        item: VulnerabilityItem,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist ``Offer(Update(VulnerabilityItem))`` (CM-34-002)."""
        activity = offer_vulnerability_item_update_activity(
            item, target=case_id, **_addressing(actor, to, None), at=at
        )
        return _create_and_seal(
            self._dl, activity, "offer_vulnerability_item_update"
        )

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
        """Create and persist ``Offer(Add(Product)[target=CaseParticipant])`` (CM-36-005)."""
        activity = offer_product_to_participant_activity(
            product,
            participant_id,
            target=case_id,
            **_addressing(actor, to, None),
            at=at,
        )
        return _create_and_seal(
            self._dl, activity, "offer_product_to_participant"
        )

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
        """Create and persist ``Add(ProductStatus)[target=CaseParticipant]`` (CM-37-007)."""
        activity = add_product_status_to_participant_activity(
            status,
            participant_id,
            case_id,
            **_addressing(actor, to, None),
            at=at,
        )
        return _create_and_seal(
            self._dl, activity, "add_product_status_to_participant"
        )

    def offer_product_update(
        self,
        product: Product,
        case_id: str,
        actor: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist ``Offer(Update(Product))`` (CM-36-005)."""
        activity = offer_product_update_activity(
            product, target=case_id, **_addressing(actor, to, None), at=at
        )
        return _create_and_seal(self._dl, activity, "offer_product_update")

    def _held_content_offer(self, offer_id: str) -> as_Offer:
        """The content offer *offer_id* as this actor received it.

        The answer embeds the offer as its sender sent it, parsed from the
        body intake recorded on arrival, never a rebuild (DL-06-004).

        Raises:
            VultronNotFoundError: when no activity with *offer_id* was
                received.
            VultronValidationError: when the activity received under
                *offer_id* is not an Offer.
        """
        held = read_received_as_received(self._dl, offer_id, "Offer")
        if not isinstance(held, as_Offer):
            raise VultronValidationError(
                f"content offer '{offer_id}' is held as"
                f" {type(held).__name__}, not as an Offer"
            )
        return held

    def held_offered_content(self, offer_id: str) -> OfferedContent:
        """The record the held content offer *offer_id* proposes, in full.

        The record is the offerer's object, so the CASE_MANAGER's ``Add`` of
        it carries it exactly as it sat in the signed ``Offer``, never a
        re-dump of the parsed copy (SIG-01-004, ADR-0222).
        """
        offer = self._held_content_offer(offer_id)
        record = getattr(getattr(offer, "object_", None), "object_", None)
        if not isinstance(record, (VulnerabilityItem, CaseReference, Product)):
            raise VultronValidationError(
                f"content offer '{offer_id}' carries no vulnerability item,"
                f" case reference or product (got {type(record).__name__})"
            )
        # The Offer's object is the proposed act, whose object is the record.
        return object_as_received(
            record, offer.received_evidence, ("object", "object")
        )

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
        """Create and persist the CASE_MANAGER's ``Accept`` of an offer."""
        activity = accept_case_content_offer_activity(
            self._held_content_offer(offer_id),
            context=case_id,
            **_addressing(actor, to, id_),
            at=at,
        )
        return _create_and_seal(
            self._dl, activity, "emit_accept_case_content_offer"
        )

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
        """Create and persist the CASE_MANAGER's ``Reject`` of an offer."""
        activity = reject_case_content_offer_activity(
            self._held_content_offer(offer_id),
            context=case_id,
            summary=summary,
            **_addressing(actor, to, id_),
            at=at,
        )
        return _create_and_seal(
            self._dl, activity, "emit_reject_case_content_offer"
        )
