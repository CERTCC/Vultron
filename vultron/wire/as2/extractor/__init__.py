"""AS2 wire layer semantic extractor for the Vultron Protocol.

Maps AS2 activity structures to domain MessageSemantics. This is the sole
location where AS2 vocabulary is translated to domain concepts (ARCH-03-001).
This is stage 3 of the inbound pipeline: typed AS2 activity → MessageSemantics.

This package replaces the former single-file ``extractor.py``.  It is split
into focused submodules:

- ``_pattern`` — ``ActivityPattern`` class and ``_match_activity_field``
  helper
- ``_instances`` — all ``*Pattern`` module-level constants
- ``_builders`` — private field-extraction helpers and domain-object builders
- ``_extract`` — ``extract_intent`` (the sole AS2 → domain translation point)

Public re-exports below preserve the original import paths so all existing
callers continue to work without change (CS-18-003, AC-4).
"""

# Pattern class
# Domain-event extractor
from vultron.wire.as2.extractor._extract import extract_intent

# Pattern instances — all exported so semantic_registry sub-modules and tests
# can continue to import directly from vultron.wire.as2.extractor.
from vultron.wire.as2.extractor._instances import (
    AcceptActorRecommendationPattern,
    AcceptCaseOwnershipTransferActivityPattern,
    AcceptCaseParticipantRolePattern,
    AcceptCaseProposalPattern,
    AcceptCaseReferenceOfferPattern,
    AcceptInviteActorToCasePattern,
    AcceptInviteActorToFullCasePattern,
    AcceptInviteToEmbargoOnCasePattern,
    AcceptVulnerabilityItemOfferPattern,
    AckReportPattern,
    ActivateEmbargoOnCasePattern,
    AddCaseParticipantToCasePattern,
    AddCaseReferenceToCasePattern,
    AddCaseStatusToCasePattern,
    AddLogEntryToLedgerPattern,
    AddNoteToCaseActivityPattern,
    AddParticipantStatusToParticipantPattern,
    AddReportToCaseActivityPattern,
    AddVulnerabilityItemToCasePattern,
    AnnounceAdmittedActPattern,
    AnnounceEmbargoEventToCasePattern,
    AnnounceVulnerabilityCasePattern,
    CloseCasePattern,
    CloseReportPattern,
    CreateCaseActivityPattern,
    CreateCaseProposalPattern,
    CreateEmbargoConsentPattern,
    CreateEmbargoEventPattern,
    CreateProcessingFaultPattern,
    CreateReportPattern,
    DeferCasePattern,
    EngageCasePattern,
    InvalidateReportPattern,
    InviteActorToCasePattern,
    InviteActorToFullCasePattern,
    InviteToEmbargoOnCasePattern,
    OfferActorToCasePattern,
    OfferCaseOwnershipTransferActivityPattern,
    OfferCaseParticipantRolePattern,
    OfferCaseReferenceToCasePattern,
    OfferVulnerabilityItemToCasePattern,
    ReadLedgerPattern,
    ReinstateParticipantInCasePattern,
    RejectActorRecommendationPattern,
    RejectCaseOwnershipTransferActivityPattern,
    RejectCaseParticipantRolePattern,
    RejectCaseProposalPattern,
    RejectCaseReferenceOfferPattern,
    RejectEmbargoProposalOnCasePattern,
    RejectInviteActorToCasePattern,
    RejectInviteActorToFullCasePattern,
    RejectInviteToEmbargoOnCasePattern,
    RejectLogEntryPattern,
    RejectVulnerabilityItemOfferPattern,
    RemoveEmbargoEventFromCasePattern,
    RemoveNoteFromCasePattern,
    RemoveParticipantFromCasePattern,
    ReportSubmissionPattern,
    TentativeRejectInviteActorToFullCasePattern,
    UndoCaseOwnershipTransferActivityPattern,
    UndoInviteToEmbargoOnCasePattern,
    UpdateCaseOwnerPattern,
    UpdateCaseParticipantPattern,
    UpdateEmbargoConsentPattern,
    ValidateReportPattern,
    WithdrawFromEmbargoOnCasePattern,
)
from vultron.wire.as2.extractor._pattern import ActivityPattern, ObjectForm

__all__ = [
    # Pattern class
    "ActivityPattern",
    "ObjectForm",
    # Extractor
    "extract_intent",
    # Pattern instances
    "AcceptCaseOwnershipTransferActivityPattern",
    "AcceptCaseParticipantRolePattern",
    "AcceptCaseProposalPattern",
    "AcceptInviteActorToCasePattern",
    "AcceptInviteActorToFullCasePattern",
    "AcceptInviteToEmbargoOnCasePattern",
    "AcceptActorRecommendationPattern",
    "AckReportPattern",
    "AnnounceAdmittedActPattern",
    "AddCaseReferenceToCasePattern",
    "AcceptCaseReferenceOfferPattern",
    "AcceptVulnerabilityItemOfferPattern",
    "OfferCaseReferenceToCasePattern",
    "OfferVulnerabilityItemToCasePattern",
    "RejectCaseReferenceOfferPattern",
    "RejectVulnerabilityItemOfferPattern",
    "AddCaseStatusToCasePattern",
    "ActivateEmbargoOnCasePattern",
    "AddNoteToCaseActivityPattern",
    "AddParticipantStatusToParticipantPattern",
    "AddReportToCaseActivityPattern",
    "AddVulnerabilityItemToCasePattern",
    "AnnounceEmbargoEventToCasePattern",
    "AddLogEntryToLedgerPattern",
    "AnnounceVulnerabilityCasePattern",
    "CloseCasePattern",
    "CloseReportPattern",
    "CreateCaseActivityPattern",
    "CreateCaseProposalPattern",
    "CreateProcessingFaultPattern",
    "CreateReportPattern",
    "DeferCasePattern",
    "EngageCasePattern",
    "InviteActorToCasePattern",
    "InviteActorToFullCasePattern",
    "InviteToEmbargoOnCasePattern",
    "InvalidateReportPattern",
    "OfferActorToCasePattern",
    "OfferCaseOwnershipTransferActivityPattern",
    "OfferCaseParticipantRolePattern",
    "RejectCaseOwnershipTransferActivityPattern",
    "UndoCaseOwnershipTransferActivityPattern",
    "RejectCaseParticipantRolePattern",
    "RejectCaseProposalPattern",
    "RejectInviteActorToCasePattern",
    "RejectInviteActorToFullCasePattern",
    "TentativeRejectInviteActorToFullCasePattern",
    "RejectEmbargoProposalOnCasePattern",
    "RejectInviteToEmbargoOnCasePattern",
    "UndoInviteToEmbargoOnCasePattern",
    "UpdateCaseOwnerPattern",
    "UpdateCaseParticipantPattern",
    "UpdateEmbargoConsentPattern",
    "AddCaseParticipantToCasePattern",
    "CreateEmbargoConsentPattern",
    "CreateEmbargoEventPattern",
    "ReadLedgerPattern",
    "RejectLogEntryPattern",
    "RejectActorRecommendationPattern",
    "ReinstateParticipantInCasePattern",
    "RemoveParticipantFromCasePattern",
    "RemoveEmbargoEventFromCasePattern",
    "RemoveNoteFromCasePattern",
    "ReportSubmissionPattern",
    "ValidateReportPattern",
    "WithdrawFromEmbargoOnCasePattern",
]
