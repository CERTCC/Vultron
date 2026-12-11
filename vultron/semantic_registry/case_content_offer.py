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
    AcceptVulnerabilityItemOfferReceivedEvent,
    AcceptVulnerabilityItemUpdateOfferReceivedEvent,
    OfferCaseReferenceToCaseReceivedEvent,
    OfferVulnerabilityItemToCaseReceivedEvent,
    OfferVulnerabilityItemUpdateReceivedEvent,
    RejectCaseReferenceOfferReceivedEvent,
    RejectVulnerabilityItemOfferReceivedEvent,
    RejectVulnerabilityItemUpdateOfferReceivedEvent,
)
from vultron.core.use_cases.received.case import (
    AcceptCaseReferenceOfferReceivedUseCase,
    AcceptVulnerabilityItemOfferReceivedUseCase,
    AcceptVulnerabilityItemUpdateOfferReceivedUseCase,
    OfferCaseReferenceToCaseReceivedUseCase,
    OfferVulnerabilityItemToCaseReceivedUseCase,
    OfferVulnerabilityItemUpdateReceivedUseCase,
    RejectCaseReferenceOfferReceivedUseCase,
    RejectVulnerabilityItemOfferReceivedUseCase,
    RejectVulnerabilityItemUpdateOfferReceivedUseCase,
)
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import MessagePage, Occasion
from vultron.wire.as2.extractor import (
    AcceptCaseReferenceOfferPattern,
    AcceptVulnerabilityItemOfferPattern,
    AcceptVulnerabilityItemUpdateOfferPattern,
    OfferCaseReferenceToCasePattern,
    OfferVulnerabilityItemToCasePattern,
    OfferVulnerabilityItemUpdatePattern,
    RejectCaseReferenceOfferPattern,
    RejectVulnerabilityItemOfferPattern,
    RejectVulnerabilityItemUpdateOfferPattern,
)
from vultron.wire.as2.vocab.activities.case.content_offer import (
    _AcceptCaseReferenceOfferActivity,
    _AcceptVulnerabilityItemOfferActivity,
    _AcceptVulnerabilityItemUpdateOfferActivity,
    _OfferCaseReferenceToCaseActivity,
    _OfferVulnerabilityItemToCaseActivity,
    _OfferVulnerabilityItemUpdateActivity,
    _RejectCaseReferenceOfferActivity,
    _RejectVulnerabilityItemOfferActivity,
    _RejectVulnerabilityItemUpdateOfferActivity,
)

HELD_OFFER_NOTES = (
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
                notes=HELD_OFFER_NOTES,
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
                    "object, with its id, its `url` Link, its resource's "
                    "`visibility` and, in `attributedTo`, the actor that "
                    "published the resource, and the case as the `Add`'s "
                    "target."
                ),
                example="offer_case_reference_to_case",
                notes=(
                    HELD_OFFER_NOTES
                    + " An admitted reference keeps its visibility as offered."
                    " Its Link may name a Note of the case."
                    " A `public_not_disclosing` reference tagged `exploit`"
                    " is invalid and fails to parse, as does a public one"
                    " tagged `mitigation` or `signature` that states no"
                    " publisher. One that implies"
                    " public awareness or a public exploit its sender's own"
                    " status does not report is refused whole, with a"
                    " refusal notice naming each missing state, and an"
                    " admitted one changes no case state."
                ),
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
                    HELD_OFFER_NOTES
                    + " An update of an item the case does not hold,"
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
]
