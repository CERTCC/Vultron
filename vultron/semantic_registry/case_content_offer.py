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

A participant offers the CASE_MANAGER the act it proposes, an ``Add`` of a
new vulnerability item or case reference with the case as its target
(CM-34-001, CM-34-003), and the CASE_MANAGER answers each with an ``Accept``
or a ``Reject`` (CM-34-004).  The entries join the case group through
:data:`vultron.semantic_registry.case.ENTRIES`.
"""

from vultron.core.behaviors.sender_entitlement import AddresseeSide
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.case_content_offer import (
    AcceptCaseReferenceOfferReceivedEvent,
    AcceptVulnerabilityItemOfferReceivedEvent,
    OfferCaseReferenceToCaseReceivedEvent,
    OfferVulnerabilityItemToCaseReceivedEvent,
    RejectCaseReferenceOfferReceivedEvent,
    RejectVulnerabilityItemOfferReceivedEvent,
)
from vultron.core.use_cases.received.case import (
    AcceptCaseReferenceOfferReceivedUseCase,
    AcceptVulnerabilityItemOfferReceivedUseCase,
    OfferCaseReferenceToCaseReceivedUseCase,
    OfferVulnerabilityItemToCaseReceivedUseCase,
    RejectCaseReferenceOfferReceivedUseCase,
    RejectVulnerabilityItemOfferReceivedUseCase,
)
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import MessagePage, Occasion
from vultron.wire.as2.extractor import (
    AcceptCaseReferenceOfferPattern,
    AcceptVulnerabilityItemOfferPattern,
    OfferCaseReferenceToCasePattern,
    OfferVulnerabilityItemToCasePattern,
    RejectCaseReferenceOfferPattern,
    RejectVulnerabilityItemOfferPattern,
)
from vultron.wire.as2.vocab.activities.case.content_offer import (
    _AcceptCaseReferenceOfferActivity,
    _AcceptVulnerabilityItemOfferActivity,
    _OfferCaseReferenceToCaseActivity,
    _OfferVulnerabilityItemToCaseActivity,
    _RejectCaseReferenceOfferActivity,
    _RejectVulnerabilityItemOfferActivity,
)

_HELD = (
    "The CASE_MANAGER records the offer and decides it: it answers with an"
    " `Accept` when it admits the offer and a `Reject` when it declines it."
    " An offer from a sender that is not an active participant is refused,"
    " with no answer."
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
]
