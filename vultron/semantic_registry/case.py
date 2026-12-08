"""Case-lifecycle semantic registry entries.

Covers case creation, state transitions, and report attachment.
Case closure is in ``sync`` (follows embargo entries in dispatch order).
Case participant management is in ``case_participant``.
"""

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

from vultron.core.behaviors.sender_entitlement import AddresseeSide
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.case import (
    AddCaseReferenceToCaseReceivedEvent,
    AddProductStatusToParticipantReceivedEvent,
    AddProductToParticipantReceivedEvent,
    AddReportToCaseReceivedEvent,
    AddVulnerabilityItemToCaseReceivedEvent,
    CreateCaseReceivedEvent,
    DeferCaseReceivedEvent,
    EngageCaseReceivedEvent,
    UpdateCaseOwnerReceivedEvent,
    UpdateProductReceivedEvent,
    UpdateVulnerabilityItemReceivedEvent,
)
from vultron.core.models.events.case_proposal import (
    AcceptCaseProposalReceivedEvent,
    CreateCaseProposalReceivedEvent,
    RejectCaseProposalReceivedEvent,
)
from vultron.core.use_cases.received.case import (
    AddProductStatusToParticipantReceivedUseCase,
    AddReportToCaseReceivedUseCase,
    CreateCaseReceivedUseCase,
    DeferCaseReceivedUseCase,
    EngageCaseReceivedUseCase,
)
from vultron.core.use_cases.received.case_proposal import (
    AcceptCaseProposalReceivedUseCase,
    CreateCaseProposalReceivedUseCase,
    RejectCaseProposalReceivedUseCase,
)
from vultron.enums.object_types import VultronObjectType as VOtype
from vultron.enums.roles import CVDRole
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import (
    HowToGuide,
    MessagePage,
    Occasion,
    ProtocolShorthand,
)
from vultron.semantic_registry.case_content_offer import (
    ENTRIES as _CONTENT_OFFER_ENTRIES,
)
from vultron.semantic_registry.product_offer import (
    ENTRIES as _PRODUCT_OFFER_ENTRIES,
)
from vultron.wire.as2.extractor import (
    AcceptCaseProposalPattern,
    AddCaseReferenceToCasePattern,
    AddProductStatusToParticipantPattern,
    AddProductToParticipantPattern,
    AddReportToCaseActivityPattern,
    AddVulnerabilityItemToCasePattern,
    CreateCaseActivityPattern,
    CreateCaseProposalPattern,
    DeferCasePattern,
    EngageCasePattern,
    RejectCaseProposalPattern,
    ReportSubmissionPattern,
    UpdateCaseOwnerPattern,
    UpdateProductPattern,
    UpdateVulnerabilityItemPattern,
)
from vultron.wire.as2.vocab.activities.case.content import (
    _AddCaseReferenceToCaseActivity,
    _AddProductStatusToParticipantActivity,
    _AddProductToParticipantActivity,
    _AddReportToCaseActivity,
    _AddVulnerabilityItemToCaseActivity,
    _CreateCaseActivity,
    _UpdateCaseActivity,
    _UpdateProductActivity,
    _UpdateVulnerabilityItemActivity,
)
from vultron.wire.as2.vocab.activities.case.rm import (
    _RmDeferCaseActivity,
    _RmEngageCaseActivity,
)
from vultron.wire.as2.vocab.activities.case_proposal import (
    _AcceptCaseProposalActivity,
    _RejectCaseProposalActivity,
)

ENTRIES: list[SemanticEntry] = [
    # CaseProposal entries (CP-03-001 through CP-03-004): must appear before
    # any more-general Create/Accept/Reject patterns that share the same
    # activity_ type (SE-03-002).
    SemanticEntry(
        semantics=MessageSemantics.CREATE_CASE_PROPOSAL,
        pattern=CreateCaseProposalPattern,
        event_class=CreateCaseProposalReceivedEvent,
        use_case_class=CreateCaseProposalReceivedUseCase,
        phrase="{actor} proposed a new case",
        wire_activity_class=None,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a report receiver asks a Case Actor Service to open a "
                    "case for a report"
                ),
                anchor="create-case-proposal",
                addressee=AddresseeSide.OUTSIDE_CASE,
                heading="Create case proposal",
                description=(
                    "Submits a case proposal for the attached report to the "
                    "service's inbox. No case exists yet."
                ),
                example="create_case_proposal",
                usual_senders=(
                    CVDRole.VENDOR,
                    CVDRole.COORDINATOR,
                ),
            ),
        ),
        page=MessagePage.CASE_PROPOSAL,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ACCEPT_CASE_PROPOSAL,
        pattern=AcceptCaseProposalPattern,
        event_class=AcceptCaseProposalReceivedEvent,
        use_case_class=AcceptCaseProposalReceivedUseCase,
        phrase="{actor} accepted the case proposal",
        wire_activity_class=_AcceptCaseProposalActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="a Case Actor Service agrees to open the proposed case",
                anchor="accept-case-proposal",
                addressee=AddresseeSide.OUTSIDE_CASE,
                heading="Accept case proposal",
                description=(
                    "Accepts the case proposal and tells the proposing actor "
                    "that a case will be opened for its report."
                ),
                example="accept_case_proposal",
            ),
        ),
        page=MessagePage.CASE_PROPOSAL,
    ),
    SemanticEntry(
        semantics=MessageSemantics.REJECT_CASE_PROPOSAL,
        pattern=RejectCaseProposalPattern,
        event_class=RejectCaseProposalReceivedEvent,
        use_case_class=RejectCaseProposalReceivedUseCase,
        phrase="{actor} declined the case proposal",
        wire_activity_class=_RejectCaseProposalActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="a Case Actor Service declines to open the proposed case",
                anchor="reject-case-proposal",
                addressee=AddresseeSide.OUTSIDE_CASE,
                heading="Reject case proposal",
                description="Rejects the case proposal. No case is opened.",
                example="reject_case_proposal",
            ),
        ),
        page=MessagePage.CASE_PROPOSAL,
    ),
    SemanticEntry(
        semantics=MessageSemantics.CREATE_CASE,
        pattern=CreateCaseActivityPattern,
        event_class=CreateCaseReceivedEvent,
        use_case_class=CreateCaseReceivedUseCase,
        phrase="{actor} created the case",
        wire_activity_class=_CreateCaseActivity,
        include_activity=True,
        # The bootstrap answers the request that asked for the case: a
        # vendor's CaseProposal, or a reporter's report Offer (CBT-01-005).
        answers=(
            VOtype.CASE_PROPOSAL,
            ReportSubmissionPattern,
        ),
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER has opened a case for a submitted report"
                ),
                anchor="create-case",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Create case",
                description=(
                    "Mints the vulnerability case, seats its initial "
                    "participants and links the report."
                ),
                example="create_case",
                howto=HowToGuide.INITIALIZE_CASE,
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ENGAGE_CASE,
        pattern=EngageCasePattern,
        event_class=EngageCaseReceivedEvent,
        use_case_class=EngageCaseReceivedUseCase,
        phrase="{actor} engaged the case",
        wire_activity_class=_RmEngageCaseActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when="a Participant accepts the case for further action",
                anchor="report-accepted",
                addressee=AddresseeSide.CASE_MANAGER,
                description=(
                    "Joins the case, moving the sender's RM state to Accepted."
                    " Engaging is a case-participation decision, so the verb "
                    "names the case rather than the report."
                ),
                example="engage_case",
                howto=HowToGuide.MANAGE_CASE,
                shorthand=ProtocolShorthand.RA,
            ),
        ),
        page=MessagePage.RM,
    ),
    SemanticEntry(
        semantics=MessageSemantics.DEFER_CASE,
        pattern=DeferCasePattern,
        event_class=DeferCaseReceivedEvent,
        use_case_class=DeferCaseReceivedUseCase,
        phrase="{actor} deferred the case",
        wire_activity_class=_RmDeferCaseActivity,
        # Matches its ENGAGE_CASE sibling above.  Without it the event carries
        # no activity, so the ledger snapshot is dumped from the VultronEvent —
        # which has neither `type` nor `published` — and the commit aborts at
        # the canonical-signature check.  A received Ignore(VulnerabilityCase)
        # therefore never reached the ledger, and when the receiving actor held
        # CASE_MANAGER the abort also skipped the RM→DEFERRED transition.
        include_activity=True,
        occasions=(
            Occasion(
                when="a Participant defers further action on the case",
                anchor="report-deferred",
                addressee=AddresseeSide.CASE_MANAGER,
                description=(
                    "Ignores the case, moving the sender's RM state to "
                    "Deferred. Deferring is a case-participation decision, so "
                    "the verb names the case rather than the report."
                ),
                example="defer_case",
                howto=HowToGuide.MANAGE_CASE,
                shorthand=ProtocolShorthand.RD,
            ),
        ),
        page=MessagePage.RM,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ADD_REPORT_TO_CASE,
        pattern=AddReportToCaseActivityPattern,
        event_class=AddReportToCaseReceivedEvent,
        use_case_class=AddReportToCaseReceivedUseCase,
        phrase="{actor} added the report to the case",
        wire_activity_class=_AddReportToCaseActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the Case Owner links a further report to an existing case"
                ),
                anchor="add-report-to-case",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Add report to case",
                description=(
                    "Adds a vulnerability report to the case named by the "
                    "target."
                ),
                example="add_report_to_case",
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    # The CASE_MANAGER's own act on an ownership transfer (CM-21-024): the
    # case with its new attributedTo, committed as its own entry
    # (CLP-07-013).  Only the CASE_MANAGER sends it, and a participant
    # learns it from the ledger, so no received use case handles it
    # (ADR-0140 item 5).
    SemanticEntry(
        semantics=MessageSemantics.UPDATE_CASE_OWNER,
        pattern=UpdateCaseOwnerPattern,
        event_class=UpdateCaseOwnerReceivedEvent,
        use_case_class=None,
        phrase="{actor} named a new Case Owner",
        wire_activity_class=_UpdateCaseActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER records the new Case Owner once a case "
                    "ownership transfer is accepted"
                ),
                anchor="update-case-owner",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Update Case Owner",
                description=(
                    "Carries the case with its new owner in attributedTo. The "
                    "CASE_MANAGER commits it after the Accept of the transfer "
                    "and after each participant record whose CASE_OWNER role "
                    "moved."
                ),
                example="update_case",
                notes=(
                    "Each participant learns of it from the case ledger, so "
                    "it is addressed to nobody."
                ),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    # The CASE_MANAGER's own records of a vulnerability item or case
    # reference it brought into the case, each one Add that both carries the
    # record in full and attaches it to the case's list (CLP-07-021).  A
    # participant learns of them from the ledger, so no received use case
    # handles them (ADR-0140 item 5).
    SemanticEntry(
        semantics=MessageSemantics.ADD_VULNERABILITY_ITEM_TO_CASE,
        pattern=AddVulnerabilityItemToCasePattern,
        event_class=AddVulnerabilityItemToCaseReceivedEvent,
        use_case_class=None,
        phrase="{actor} added a vulnerability item to the case",
        wire_activity_class=_AddVulnerabilityItemToCaseActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER brings a vulnerability item into a "
                    "case, such as one a new case takes from its CSAF report"
                ),
                anchor="add-vulnerability-item-to-case",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Add vulnerability item to case",
                description=(
                    "Carries the item in full, with the case as its target. "
                    "At a case's creation it follows the genesis entry."
                ),
                example="add_vulnerability_item_to_case",
                notes=(
                    "Each participant learns of it from the case ledger, so "
                    "it is addressed to nobody."
                ),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.UPDATE_VULNERABILITY_ITEM,
        pattern=UpdateVulnerabilityItemPattern,
        event_class=UpdateVulnerabilityItemReceivedEvent,
        use_case_class=None,
        phrase="{actor} changed a vulnerability item",
        wire_activity_class=_UpdateVulnerabilityItemActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER admits a participant's update of one of "
                    "the case's vulnerability items"
                ),
                anchor="update-vulnerability-item",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Update vulnerability item",
                description=(
                    "Carries the revised item in full, with the case as its "
                    "context. It follows the update offer's entry and its "
                    "`Accept`."
                ),
                example="update_vulnerability_item",
                notes=(
                    "Each participant learns of it from the case ledger, so "
                    "it is addressed to nobody."
                ),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.ADD_CASE_REFERENCE_TO_CASE,
        pattern=AddCaseReferenceToCasePattern,
        event_class=AddCaseReferenceToCaseReceivedEvent,
        use_case_class=None,
        phrase="{actor} added a reference to the case",
        wire_activity_class=_AddCaseReferenceToCaseActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER brings a case reference into a case, "
                    "such as one a new case takes from its CSAF report"
                ),
                anchor="add-case-reference-to-case",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Add case reference to case",
                description=(
                    "Carries the reference in full, with the case as its "
                    "target. At a case's creation it follows the genesis "
                    "entry."
                ),
                example="add_case_reference_to_case",
                notes=(
                    "Each participant learns of it from the case ledger, so "
                    "it is addressed to nobody."
                ),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    # The CASE_MANAGER's own records of a product it admitted to a vendor's
    # participant record, and of a change to one it admitted (CM-36-001,
    # CM-36-007).  A participant learns of them from the ledger, so no
    # received use case handles them (ADR-0140 item 5).
    SemanticEntry(
        semantics=MessageSemantics.ADD_PRODUCT_TO_PARTICIPANT,
        pattern=AddProductToParticipantPattern,
        event_class=AddProductToParticipantReceivedEvent,
        use_case_class=None,
        phrase="{actor} added a product to a vendor's participant record",
        wire_activity_class=_AddProductToParticipantActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER admits a participant's offer of a new "
                    "product for a vendor"
                ),
                anchor="add-product-to-participant",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Add product to participant",
                description=(
                    "Carries the product in full, with the vendor's "
                    "participant record as its target and the case as its "
                    "context. It follows the product offer's entry and its "
                    "`Accept`."
                ),
                example="add_product_to_participant",
                notes=(
                    "Each participant learns of it from the case ledger, so "
                    "it is addressed to nobody."
                ),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    # An author's status of a vendor's product, declared to the CASE_MANAGER,
    # which admits it whole or refuses it whole (CM-37-003).
    SemanticEntry(
        semantics=MessageSemantics.ADD_PRODUCT_STATUS_TO_PARTICIPANT,
        pattern=AddProductStatusToParticipantPattern,
        event_class=AddProductStatusToParticipantReceivedEvent,
        use_case_class=AddProductStatusToParticipantReceivedUseCase,
        phrase="{actor} stated the status of a vendor's product",
        wire_activity_class=_AddProductStatusToParticipantActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "a participant states the status of a vendor's product "
                    "for one of the case's vulnerability items"
                ),
                anchor="add-product-status-to-participant",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Add product status to participant",
                description=(
                    "Carries the author's product status in full, in CSAF's "
                    "product status lists, remediations and flags, with the "
                    "vendor's participant record as its target and the case "
                    "as its context. The CASE_MANAGER admits it whole or "
                    "refuses it whole; every author's statuses stay side by "
                    "side."
                ),
                example="add_product_status_to_participant",
                usual_senders=(CVDRole.VENDOR, CVDRole.COORDINATOR),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
    SemanticEntry(
        semantics=MessageSemantics.UPDATE_PRODUCT,
        pattern=UpdateProductPattern,
        event_class=UpdateProductReceivedEvent,
        use_case_class=None,
        phrase="{actor} changed a product",
        wire_activity_class=_UpdateProductActivity,
        include_activity=True,
        occasions=(
            Occasion(
                when=(
                    "the CASE_MANAGER admits a participant's update of a "
                    "product a vendor's participant record holds"
                ),
                anchor="update-product",
                addressee=AddresseeSide.PARTICIPANT,
                heading="Update product",
                description=(
                    "Carries the revised product in full, with the case as "
                    "its context. It follows the update offer's entry and its "
                    "`Accept`."
                ),
                example="update_product",
                notes=(
                    "Each participant learns of it from the case ledger, so "
                    "it is addressed to nobody."
                ),
            ),
        ),
        page=MessagePage.CASE_MANAGEMENT,
    ),
]

# A participant's offers of case content and the CASE_MANAGER's answers
# (CM-34) follow the CASE_MANAGER's own records of the content they add.
ENTRIES += _CONTENT_OFFER_ENTRIES
ENTRIES += _PRODUCT_OFFER_ENTRIES
