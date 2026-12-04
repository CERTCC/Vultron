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
"""Registry entries for a participant's offer of a product (CM-36-005).

A participant offers the CASE_MANAGER the act it proposes: an ``Add`` of a
new product with the vendor's participant record as its target, or an
``Update`` of a product the case holds, with the case as the Offer's target.
The CASE_MANAGER answers each with an ``Accept`` or a ``Reject``
(CM-34-004).  The entries join the case group through
:data:`vultron.semantic_registry.case.ENTRIES`.
"""

from vultron.core.behaviors.sender_entitlement import AddresseeSide
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.case_content_offer import (
    AcceptProductOfferReceivedEvent,
    AcceptProductUpdateOfferReceivedEvent,
    OfferProductToParticipantReceivedEvent,
    OfferProductUpdateReceivedEvent,
    RejectProductOfferReceivedEvent,
    RejectProductUpdateOfferReceivedEvent,
)
from vultron.core.use_cases.received.case import (
    AcceptProductOfferReceivedUseCase,
    AcceptProductUpdateOfferReceivedUseCase,
    OfferProductToParticipantReceivedUseCase,
    OfferProductUpdateReceivedUseCase,
    RejectProductOfferReceivedUseCase,
    RejectProductUpdateOfferReceivedUseCase,
)
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import MessagePage, Occasion
from vultron.semantic_registry.case_content_offer import HELD_OFFER_NOTES
from vultron.wire.as2.extractor import (
    AcceptProductOfferPattern,
    AcceptProductUpdateOfferPattern,
    OfferProductToParticipantPattern,
    OfferProductUpdatePattern,
    RejectProductOfferPattern,
    RejectProductUpdateOfferPattern,
)
from vultron.wire.as2.vocab.activities.case.content_offer import (
    _AcceptProductOfferActivity,
    _AcceptProductUpdateOfferActivity,
    _OfferProductToParticipantActivity,
    _OfferProductUpdateActivity,
    _RejectProductOfferActivity,
    _RejectProductUpdateOfferActivity,
)

ENTRIES: list[SemanticEntry] = [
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
                    HELD_OFFER_NOTES
                    + " A product offered for a record that is not a"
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
                    HELD_OFFER_NOTES
                    + " An update of a product the case does not hold"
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
