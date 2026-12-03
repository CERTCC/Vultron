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
"""Received events for a participant's offer of case content (CM-34).

A participant offers the act it proposes,
``Offer(Add(VulnerabilityItem, target=<case>))``,
``Offer(Add(CaseReference, target=<case>))`` or
``Offer(Update(VulnerabilityItem), target=<case>)`` (CM-34-001 to
CM-34-003), and ``Offer(Add(Product, target=<participant>), target=<case>)``
or ``Offer(Update(Product), target=<case>)`` (CM-36-005); the CASE_MANAGER
answers each with an ``Accept`` or a ``Reject`` (CM-34-004).
"""

from typing import ClassVar, Literal

from vultron.core.models.activity import VultronActivity
from vultron.core.models.events.base import (
    LedgerPositionedEvent,
    MessageSemantics,
)


class _CaseContentOfferReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER received a participant's offer of case content.

    The offer's ``object`` is the act the participant proposes, so the
    offered record is the inner object.  For an ``Add`` the case is the
    ``Add``'s target; a subclass whose act has no target reads the case
    from elsewhere (:class:`OfferVulnerabilityItemUpdateReceivedEvent`).
    """

    activity: VultronActivity  # pyright: ignore[reportGeneralTypeIssues]
    required_slots: ClassVar[tuple[str, ...]] = ("record_id", "case_id")

    @property
    def record_id(self) -> str:
        """The id of the offered item or reference."""
        return self._required("record_id", self.inner_object_id)

    @property
    def case_id(self) -> str:
        """The case the offered ``Add`` targets."""
        return self._required("case_id", self.inner_target_id)


class OfferVulnerabilityItemToCaseReceivedEvent(
    _CaseContentOfferReceivedEvent
):
    """``Offer(Add(VulnerabilityItem)[target=VulnerabilityCase])`` (CM-34-001)."""

    semantic_type: Literal[
        MessageSemantics.OFFER_VULNERABILITY_ITEM_TO_CASE
    ] = MessageSemantics.OFFER_VULNERABILITY_ITEM_TO_CASE


class OfferCaseReferenceToCaseReceivedEvent(_CaseContentOfferReceivedEvent):
    """``Offer(Add(CaseReference)[target=VulnerabilityCase])`` (CM-34-003)."""

    semantic_type: Literal[MessageSemantics.OFFER_CASE_REFERENCE_TO_CASE] = (
        MessageSemantics.OFFER_CASE_REFERENCE_TO_CASE
    )


class OfferVulnerabilityItemUpdateReceivedEvent(
    _CaseContentOfferReceivedEvent
):
    """``Offer(Update(VulnerabilityItem))[target=VulnerabilityCase]`` (CM-34-002).

    An ``Update`` has no target of its own, so the case is the Offer's
    ``target``; the offered item is the ``Update``'s object.
    """

    semantic_type: Literal[
        MessageSemantics.OFFER_VULNERABILITY_ITEM_UPDATE
    ] = MessageSemantics.OFFER_VULNERABILITY_ITEM_UPDATE

    @property
    def case_id(self) -> str:
        """The case the Offer targets."""
        return self._required("case_id", self.target_id)


class OfferProductToParticipantReceivedEvent(_CaseContentOfferReceivedEvent):
    """``Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase]``.

    The ``Add`` targets the vendor's participant record, which holds the
    product (CM-36-001, CM-36-005), so the case is the Offer's ``target``.
    """

    semantic_type: Literal[MessageSemantics.OFFER_PRODUCT_TO_PARTICIPANT] = (
        MessageSemantics.OFFER_PRODUCT_TO_PARTICIPANT
    )
    required_slots: ClassVar[tuple[str, ...]] = (
        "record_id",
        "case_id",
        "participant_id",
    )

    @property
    def case_id(self) -> str:
        """The case the Offer targets."""
        return self._required("case_id", self.target_id)

    @property
    def participant_id(self) -> str:
        """The participant record the offered ``Add`` targets."""
        return self._required("participant_id", self.inner_target_id)


class OfferProductUpdateReceivedEvent(_CaseContentOfferReceivedEvent):
    """``Offer(Update(Product))[target=VulnerabilityCase]`` (CM-36-005).

    An ``Update`` has no target of its own, so the case is the Offer's
    ``target``; the offered product is the ``Update``'s object.
    """

    semantic_type: Literal[MessageSemantics.OFFER_PRODUCT_UPDATE] = (
        MessageSemantics.OFFER_PRODUCT_UPDATE
    )

    @property
    def case_id(self) -> str:
        """The case the Offer targets."""
        return self._required("case_id", self.target_id)


class _CaseContentOfferAnswerReceivedEvent(LedgerPositionedEvent):
    """A participant received the CASE_MANAGER's answer to its content offer.

    ``in_reply_to`` names the offer, and ``context`` the case (CM-34-004).
    """

    activity: VultronActivity  # pyright: ignore[reportGeneralTypeIssues]

    @property
    def case_id(self) -> str | None:
        """The case the answer is about, as its ``context`` names it."""
        return self.context_id


class AcceptVulnerabilityItemOfferReceivedEvent(
    _CaseContentOfferAnswerReceivedEvent
):
    """The CASE_MANAGER admitted this participant's item offer (CM-34-004)."""

    semantic_type: Literal[
        MessageSemantics.ACCEPT_VULNERABILITY_ITEM_OFFER
    ] = MessageSemantics.ACCEPT_VULNERABILITY_ITEM_OFFER


class RejectVulnerabilityItemOfferReceivedEvent(
    _CaseContentOfferAnswerReceivedEvent
):
    """The CASE_MANAGER declined this participant's item offer (CM-34-004)."""

    semantic_type: Literal[
        MessageSemantics.REJECT_VULNERABILITY_ITEM_OFFER
    ] = MessageSemantics.REJECT_VULNERABILITY_ITEM_OFFER


class AcceptCaseReferenceOfferReceivedEvent(
    _CaseContentOfferAnswerReceivedEvent
):
    """The CASE_MANAGER admitted this participant's reference offer (CM-34-004)."""

    semantic_type: Literal[MessageSemantics.ACCEPT_CASE_REFERENCE_OFFER] = (
        MessageSemantics.ACCEPT_CASE_REFERENCE_OFFER
    )


class RejectCaseReferenceOfferReceivedEvent(
    _CaseContentOfferAnswerReceivedEvent
):
    """The CASE_MANAGER declined this participant's reference offer (CM-34-004)."""

    semantic_type: Literal[MessageSemantics.REJECT_CASE_REFERENCE_OFFER] = (
        MessageSemantics.REJECT_CASE_REFERENCE_OFFER
    )


class AcceptVulnerabilityItemUpdateOfferReceivedEvent(
    _CaseContentOfferAnswerReceivedEvent
):
    """The CASE_MANAGER admitted this participant's item update (CM-34-004)."""

    semantic_type: Literal[
        MessageSemantics.ACCEPT_VULNERABILITY_ITEM_UPDATE_OFFER
    ] = MessageSemantics.ACCEPT_VULNERABILITY_ITEM_UPDATE_OFFER


class RejectVulnerabilityItemUpdateOfferReceivedEvent(
    _CaseContentOfferAnswerReceivedEvent
):
    """The CASE_MANAGER declined this participant's item update (CM-34-004)."""

    semantic_type: Literal[
        MessageSemantics.REJECT_VULNERABILITY_ITEM_UPDATE_OFFER
    ] = MessageSemantics.REJECT_VULNERABILITY_ITEM_UPDATE_OFFER


class AcceptProductOfferReceivedEvent(_CaseContentOfferAnswerReceivedEvent):
    """The CASE_MANAGER admitted this participant's product offer (CM-34-004)."""

    semantic_type: Literal[MessageSemantics.ACCEPT_PRODUCT_OFFER] = (
        MessageSemantics.ACCEPT_PRODUCT_OFFER
    )


class RejectProductOfferReceivedEvent(_CaseContentOfferAnswerReceivedEvent):
    """The CASE_MANAGER declined this participant's product offer (CM-34-004)."""

    semantic_type: Literal[MessageSemantics.REJECT_PRODUCT_OFFER] = (
        MessageSemantics.REJECT_PRODUCT_OFFER
    )


class AcceptProductUpdateOfferReceivedEvent(
    _CaseContentOfferAnswerReceivedEvent
):
    """The CASE_MANAGER admitted this participant's product update (CM-34-004)."""

    semantic_type: Literal[MessageSemantics.ACCEPT_PRODUCT_UPDATE_OFFER] = (
        MessageSemantics.ACCEPT_PRODUCT_UPDATE_OFFER
    )


class RejectProductUpdateOfferReceivedEvent(
    _CaseContentOfferAnswerReceivedEvent
):
    """The CASE_MANAGER declined this participant's product update (CM-34-004)."""

    semantic_type: Literal[MessageSemantics.REJECT_PRODUCT_UPDATE_OFFER] = (
        MessageSemantics.REJECT_PRODUCT_UPDATE_OFFER
    )


__all__ = [
    "AcceptProductOfferReceivedEvent",
    "AcceptProductUpdateOfferReceivedEvent",
    "OfferProductToParticipantReceivedEvent",
    "OfferProductUpdateReceivedEvent",
    "RejectProductOfferReceivedEvent",
    "RejectProductUpdateOfferReceivedEvent",
    "AcceptVulnerabilityItemUpdateOfferReceivedEvent",
    "OfferVulnerabilityItemUpdateReceivedEvent",
    "RejectVulnerabilityItemUpdateOfferReceivedEvent",
    "AcceptCaseReferenceOfferReceivedEvent",
    "AcceptVulnerabilityItemOfferReceivedEvent",
    "OfferCaseReferenceToCaseReceivedEvent",
    "OfferVulnerabilityItemToCaseReceivedEvent",
    "RejectCaseReferenceOfferReceivedEvent",
    "RejectVulnerabilityItemOfferReceivedEvent",
]
