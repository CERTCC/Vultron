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

"""Registry entries for a participant's offer of case content (CM-34).

A participant offers the CASE_MANAGER the act it proposes: an ``Add`` of a
new vulnerability item or case reference with the case as its target
(CM-34-001, CM-34-003), or an ``Update`` of an item the case holds, with the
case as the Offer's target (CM-34-002).  It offers a vendor's new product
as an ``Add`` with the vendor's participant record as its target, or a
change to a held product as an ``Update``, with the case as the Offer's
target (CM-36-005).  The CASE_MANAGER answers each with an ``Accept`` or a
``Reject`` (CM-34-004).  The entries join the case group through
:data:`vultron.semantic_registry.case.ENTRIES`.
"""

from vultron.core.behaviors.sender_entitlement import AddresseeSide
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.case_content_offer import (
    AcceptCaseReferenceOfferReceivedEvent,
    AcceptProductOfferReceivedEvent,
    AcceptProductUpdateOfferReceivedEvent,
    AcceptVulnerabilityItemOfferReceivedEvent,
    AcceptVulnerabilityItemUpdateOfferReceivedEvent,
    OfferCaseReferenceToCaseReceivedEvent,
    OfferProductToParticipantReceivedEvent,
    OfferProductUpdateReceivedEvent,
    OfferVulnerabilityItemToCaseReceivedEvent,
    OfferVulnerabilityItemUpdateReceivedEvent,
    RejectCaseReferenceOfferReceivedEvent,
    RejectProductOfferReceivedEvent,
    RejectProductUpdateOfferReceivedEvent,
    RejectVulnerabilityItemOfferReceivedEvent,
    RejectVulnerabilityItemUpdateOfferReceivedEvent,
)
from vultron.core.use_cases.received.case import (
    AcceptCaseReferenceOfferReceivedUseCase,
    AcceptProductOfferReceivedUseCase,
    AcceptProductUpdateOfferReceivedUseCase,
    AcceptVulnerabilityItemOfferReceivedUseCase,
    AcceptVulnerabilityItemUpdateOfferReceivedUseCase,
    OfferCaseReferenceToCaseReceivedUseCase,
    OfferProductToParticipantReceivedUseCase,
    OfferProductUpdateReceivedUseCase,
    OfferVulnerabilityItemToCaseReceivedUseCase,
    OfferVulnerabilityItemUpdateReceivedUseCase,
    RejectCaseReferenceOfferReceivedUseCase,
    RejectProductOfferReceivedUseCase,
    RejectProductUpdateOfferReceivedUseCase,
    RejectVulnerabilityItemOfferReceivedUseCase,
    RejectVulnerabilityItemUpdateOfferReceivedUseCase,
)
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import MessagePage, Occasion
from vultron.wire.as2.extractor import (
    AcceptCaseReferenceOfferPattern,
    AcceptProductOfferPattern,
    AcceptProductUpdateOfferPattern,
    AcceptVulnerabilityItemOfferPattern,
    AcceptVulnerabilityItemUpdateOfferPattern,
    OfferCaseReferenceToCasePattern,
    OfferProductToParticipantPattern,
    OfferProductUpdatePattern,
    OfferVulnerabilityItemToCasePattern,
    OfferVulnerabilityItemUpdatePattern,
    RejectCaseReferenceOfferPattern,
    RejectProductOfferPattern,
    RejectProductUpdateOfferPattern,
    RejectVulnerabilityItemOfferPattern,
    RejectVulnerabilityItemUpdateOfferPattern,
)
from vultron.wire.as2.vocab.activities.case.content_offer import (
    _AcceptCaseReferenceOfferActivity,
    _AcceptProductOfferActivity,
    _AcceptProductUpdateOfferActivity,
    _AcceptVulnerabilityItemOfferActivity,
    _AcceptVulnerabilityItemUpdateOfferActivity,
    _OfferCaseReferenceToCaseActivity,
    _OfferProductToParticipantActivity,
    _OfferProductUpdateActivity,
    _OfferVulnerabilityItemToCaseActivity,
    _OfferVulnerabilityItemUpdateActivity,
    _RejectCaseReferenceOfferActivity,
    _RejectProductOfferActivity,
    _RejectProductUpdateOfferActivity,
    _RejectVulnerabilityItemOfferActivity,
    _RejectVulnerabilityItemUpdateOfferActivity,
)

_HELD = (
    "The CASE_MANAGER records the offer and decides it: it answers with an"
    " `Accept` when it admits the offer and a `Reject` when it declines it."
    " An offer from a sender that is not an active participant is refused:"
    " an inert or removed participant is told why, and anyone else gets no"
    " answer."
)

ENTRIES: list[SemanticEntry] = [
    SemanticEntry(
        semantics=MessageSemantics.OFFER_VULNERABILITY_ITEM_TO_CASE,
        pattern=OfferVulnerabilityItemToCasePattern,
        event_class=OfferVulnerabilityItemToCaseReceivedEvent,
        use_case_class=OfferVulnerabilityItemToCaseReceivedUseCase,
        phrase="{actor} offered a vulnerability item for the case",
        wire_activity_class=_OfferVulnerabilityItemToCaseActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a Participant proposes a new vulnerability item for a "
                    "case"
                ),
                anchor="offer-vulnerability-item-to-case",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Offer vulnerability item to case",
                description=(
                    "Offers the act itself: an `Add` carrying the new item in"
                    " full, with the case as the `Add`'s target."
                ),
                example="offer_vulnerability_item_to_case",
                notes=_HELD,
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.OFFER_CASE_REFERENCE_TO_CASE,
        pattern=OfferCaseReferenceToCasePattern,
        event_class=OfferCaseReferenceToCaseReceivedEvent,
        use_case_class=OfferCaseReferenceToCaseReceivedUseCase,
        phrase="{actor} offered a reference for the case",
        wire_activity_class=_OfferCaseReferenceToCaseActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="a Participant proposes a new case reference",
                anchor="offer-case-reference-to-case",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Offer case reference to case",
                description=(
                    "Offers the act itself: an `Add` carrying the reference "
                    "object, with its id and its `url` Link, and the case as "
                    "the `Add`'s target."
                ),
                example="offer_case_reference_to_case",
                notes=_HELD,
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ACCEPT_VULNERABILITY_ITEM_OFFER,
        pattern=AcceptVulnerabilityItemOfferPattern,
        event_class=AcceptVulnerabilityItemOfferReceivedEvent,
        use_case_class=AcceptVulnerabilityItemOfferReceivedUseCase,
        phrase="{actor} admitted the vulnerability item offer",
        wire_activity_class=_AcceptVulnerabilityItemOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER admits a participant's vulnerability "
                    "item offer"
                ),
                anchor="accept-vulnerability-item-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Accept vulnerability item offer",
                description=(
                    "Admits the offer, with `inReplyTo` naming it. The item "
                    "joins the case as the CASE_MANAGER's own `Add` entry, "
                    "after the offer's entry."
                ),
                example="accept_vulnerability_item_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.REJECT_VULNERABILITY_ITEM_OFFER,
        pattern=RejectVulnerabilityItemOfferPattern,
        event_class=RejectVulnerabilityItemOfferReceivedEvent,
        use_case_class=RejectVulnerabilityItemOfferReceivedUseCase,
        phrase="{actor} declined the vulnerability item offer",
        wire_activity_class=_RejectVulnerabilityItemOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER declines a participant's vulnerability "
                    "item offer"
                ),
                anchor="reject-vulnerability-item-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Reject vulnerability item offer",
                description=(
                    "Declines the offer, with `inReplyTo` naming it and the "
                    "reason in `summary`. The case is not changed."
                ),
                example="reject_vulnerability_item_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ACCEPT_CASE_REFERENCE_OFFER,
        pattern=AcceptCaseReferenceOfferPattern,
        event_class=AcceptCaseReferenceOfferReceivedEvent,
        use_case_class=AcceptCaseReferenceOfferReceivedUseCase,
        phrase="{actor} admitted the case reference offer",
        wire_activity_class=_AcceptCaseReferenceOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER admits a participant's case reference "
                    "offer"
                ),
                anchor="accept-case-reference-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Accept case reference offer",
                description=(
                    "Admits the offer, with `inReplyTo` naming it. The "
                    "reference joins the case as the CASE_MANAGER's own `Add` "
                    "entry, after the offer's entry."
                ),
                example="accept_case_reference_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.REJECT_CASE_REFERENCE_OFFER,
        pattern=RejectCaseReferenceOfferPattern,
        event_class=RejectCaseReferenceOfferReceivedEvent,
        use_case_class=RejectCaseReferenceOfferReceivedUseCase,
        phrase="{actor} declined the case reference offer",
        wire_activity_class=_RejectCaseReferenceOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER declines a participant's case reference"
                    " offer"
                ),
                anchor="reject-case-reference-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Reject case reference offer",
                description=(
                    "Declines the offer, with `inReplyTo` naming it and the "
                    "reason in `summary`. The case is not changed."
                ),
                example="reject_case_reference_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.OFFER_VULNERABILITY_ITEM_UPDATE,
        pattern=OfferVulnerabilityItemUpdatePattern,
        event_class=OfferVulnerabilityItemUpdateReceivedEvent,
        use_case_class=OfferVulnerabilityItemUpdateReceivedUseCase,
        phrase="{actor} offered a change to a vulnerability item",
        wire_activity_class=_OfferVulnerabilityItemUpdateActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a Participant proposes a change to one of a case's "
                    "vulnerability items, such as a newly assigned CVE ID"
                ),
                anchor="offer-vulnerability-item-update",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Offer vulnerability item update",
                description=(
                    "Offers the act itself: an `Update` carrying the item's "
                    "id and only the fields it changes, with the case as the "
                    "`Offer`'s target. An admitted update replaces each "
                    "single-valued field it supplies and appends each list "
                    "entry the item lacks; it removes nothing."
                ),
                example="offer_vulnerability_item_update",
                notes=(
                    _HELD + " An update of an item the case does not hold,"
                    " or one that changes nothing the item holds, is declined."
                ),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ACCEPT_VULNERABILITY_ITEM_UPDATE_OFFER,
        pattern=AcceptVulnerabilityItemUpdateOfferPattern,
        event_class=AcceptVulnerabilityItemUpdateOfferReceivedEvent,
        use_case_class=AcceptVulnerabilityItemUpdateOfferReceivedUseCase,
        phrase="{actor} admitted the vulnerability item update",
        wire_activity_class=_AcceptVulnerabilityItemUpdateOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER admits a participant's vulnerability "
                    "item update"
                ),
                anchor="accept-vulnerability-item-update-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Accept vulnerability item update offer",
                description=(
                    "Admits the update, with `inReplyTo` naming the offer. "
                    "The revised item reaches the case as the CASE_MANAGER's "
                    "own `Update` entry, carrying the item in full, after the "
                    "offer's entry."
                ),
                example="accept_vulnerability_item_update_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.REJECT_VULNERABILITY_ITEM_UPDATE_OFFER,
        pattern=RejectVulnerabilityItemUpdateOfferPattern,
        event_class=RejectVulnerabilityItemUpdateOfferReceivedEvent,
        use_case_class=RejectVulnerabilityItemUpdateOfferReceivedUseCase,
        phrase="{actor} declined the vulnerability item update",
        wire_activity_class=_RejectVulnerabilityItemUpdateOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER declines a participant's vulnerability "
                    "item update"
                ),
                anchor="reject-vulnerability-item-update-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Reject vulnerability item update offer",
                description=(
                    "Declines the update, with `inReplyTo` naming the offer "
                    "and the reason in `summary`. The item is not changed."
                ),
                example="reject_vulnerability_item_update_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.OFFER_PRODUCT_TO_PARTICIPANT,
        pattern=OfferProductToParticipantPattern,
        event_class=OfferProductToParticipantReceivedEvent,
        use_case_class=OfferProductToParticipantReceivedUseCase,
        phrase="{actor} offered a product for a vendor",
        wire_activity_class=_OfferProductToParticipantActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a Participant proposes a new product for a vendor in a "
                    "case, such as an affected product version"
                ),
                anchor="offer-product-to-participant",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Offer product to participant",
                description=(
                    "Offers the act itself: an `Add` carrying the new product "
                    "in full, a CSAF full product name, with the vendor's "
                    "participant record as the `Add`'s target and the case as"
                    " the `Offer`'s target."
                ),
                example="offer_product_to_participant",
                notes=(
                    _HELD + " A product offered for a record that is not a"
                    " vendor's, or a combined product that names a product"
                    " the case does not hold, is declined."
                ),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ACCEPT_PRODUCT_OFFER,
        pattern=AcceptProductOfferPattern,
        event_class=AcceptProductOfferReceivedEvent,
        use_case_class=AcceptProductOfferReceivedUseCase,
        phrase="{actor} admitted the product offer",
        wire_activity_class=_AcceptProductOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="the CASE_MANAGER admits a participant's product offer",
                anchor="accept-product-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Accept product offer",
                description=(
                    "Admits the offer, with `inReplyTo` naming it. The "
                    "product joins the vendor's participant record as the "
                    "CASE_MANAGER's own `Add` entry, after the offer's entry."
                ),
                example="accept_product_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.REJECT_PRODUCT_OFFER,
        pattern=RejectProductOfferPattern,
        event_class=RejectProductOfferReceivedEvent,
        use_case_class=RejectProductOfferReceivedUseCase,
        phrase="{actor} declined the product offer",
        wire_activity_class=_RejectProductOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="the CASE_MANAGER declines a participant's product offer",
                anchor="reject-product-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Reject product offer",
                description=(
                    "Declines the offer, with `inReplyTo` naming it and the "
                    "reason in `summary`. The case is not changed."
                ),
                example="reject_product_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.OFFER_PRODUCT_UPDATE,
        pattern=OfferProductUpdatePattern,
        event_class=OfferProductUpdateReceivedEvent,
        use_case_class=OfferProductUpdateReceivedUseCase,
        phrase="{actor} offered a change to a product",
        wire_activity_class=_OfferProductUpdateActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a Participant proposes a change to a product a vendor's "
                    "participant record holds, such as a new package URL"
                ),
                anchor="offer-product-update",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Offer product update",
                description=(
                    "Offers the act itself: an `Update` carrying the "
                    "product's id, its name and only the other fields it "
                    "changes, with the case as the `Offer`'s target. An "
                    "admitted update replaces each single-valued field it "
                    "supplies and keeps each held entry of an identification "
                    "helper list."
                ),
                example="offer_product_update",
                notes=(
                    _HELD + " An update of a product the case does not hold"
                    " is declined."
                ),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ACCEPT_PRODUCT_UPDATE_OFFER,
        pattern=AcceptProductUpdateOfferPattern,
        event_class=AcceptProductUpdateOfferReceivedEvent,
        use_case_class=AcceptProductUpdateOfferReceivedUseCase,
        phrase="{actor} admitted the product update",
        wire_activity_class=_AcceptProductUpdateOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="the CASE_MANAGER admits a participant's product update",
                anchor="accept-product-update-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Accept product update offer",
                description=(
                    "Admits the update, with `inReplyTo` naming the offer. "
                    "The revised product reaches the case as the "
                    "CASE_MANAGER's own `Update` entry, carrying the product "
                    "in full, after the offer's entry."
                ),
                example="accept_product_update_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.REJECT_PRODUCT_UPDATE_OFFER,
        pattern=RejectProductUpdateOfferPattern,
        event_class=RejectProductUpdateOfferReceivedEvent,
        use_case_class=RejectProductUpdateOfferReceivedUseCase,
        phrase="{actor} declined the product update",
        wire_activity_class=_RejectProductUpdateOfferActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="the CASE_MANAGER declines a participant's product update",
                anchor="reject-product-update-offer",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Reject product update offer",
                description=(
                    "Declines the update, with `inReplyTo` naming the offer "
                    "and the reason in `summary`. The product is not changed."
                ),
                example="reject_product_update_offer",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
]
