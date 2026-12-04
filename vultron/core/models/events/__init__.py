"""Domain event vocabulary for the Vultron Protocol.

Defines the authoritative vocabulary of semantic intents that can occur
in the system, as understood by the domain layer.

Public surface:
- MessageSemantics — enum of all recognised semantic types
- VultronEvent — base class for all per-semantic inbound domain events
- AnyReceivedEvent — Union of all concrete VultronEvent subclasses (discriminated
  by ``semantic_type``); use as the return annotation for extract_intent /
  extract_event so callers can narrow to a concrete type via isinstance.
- Per-semantic *ReceivedEvent classes imported from category submodules
- Case-context resolution helpers used by the inbox deferral/replay path
"""

from vultron.core.models.events.actor import (
    AcceptActorRecommendationReceivedEvent,
    AcceptCaseOwnershipTransferReceivedEvent,
    AcceptCaseParticipantRoleReceivedEvent,
    AcceptInviteActorToCaseReceivedEvent,
    AcceptInviteActorToFullCaseReceivedEvent,
    AcceptOfferCaseParticipantReceivedEvent,
    AnnounceVulnerabilityCaseReceivedEvent,
    InviteActorToCaseReceivedEvent,
    InviteActorToFullCaseReceivedEvent,
    OfferActorToCaseReceivedEvent,
    OfferCaseOwnershipTransferReceivedEvent,
    OfferCaseParticipantReceivedEvent,
    OfferCaseParticipantRoleReceivedEvent,
    RejectActorRecommendationReceivedEvent,
    RejectCaseOwnershipTransferReceivedEvent,
    RejectCaseParticipantRoleReceivedEvent,
    RejectInviteActorToCaseReceivedEvent,
    RejectInviteActorToFullCaseReceivedEvent,
    RejectOfferCaseParticipantReceivedEvent,
    TentativeRejectInviteActorToFullCaseReceivedEvent,
    UndoCaseOwnershipTransferReceivedEvent,
)
from vultron.core.models.events.base import (
    LedgerPositionedEvent,
    MessageSemantics,
    VultronEvent,
)
from vultron.core.models.events.case import (
    AddCaseReferenceToCaseReceivedEvent,
    AddProductStatusToParticipantReceivedEvent,
    AddProductToParticipantReceivedEvent,
    AddReportToCaseReceivedEvent,
    AddVulnerabilityItemToCaseReceivedEvent,
    CloseCaseReceivedEvent,
    CreateCaseReceivedEvent,
    DeferCaseReceivedEvent,
    EngageCaseReceivedEvent,
    UpdateCaseOwnerReceivedEvent,
    UpdateProductReceivedEvent,
    UpdateVulnerabilityItemReceivedEvent,
)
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
from vultron.core.models.events.case_context import (
    CASE_BOOTSTRAP_SEMANTICS,
    CASE_PRECEDING_SEMANTICS,
    SELF_HOLDING_SEMANTICS,
    is_case_bootstrap,
    is_deferral_exempt,
    resolve_case_context_id,
)
from vultron.core.models.events.case_participant import (
    AddCaseParticipantToCaseReceivedEvent,
    AnnounceAdmittedActReceivedEvent,
    ReinstateParticipantInCaseReceivedEvent,
    RemoveParticipantFromCaseReceivedEvent,
    UpdateCaseParticipantReceivedEvent,
)
from vultron.core.models.events.case_proposal import (
    AcceptCaseProposalReceivedEvent,
    CreateCaseProposalReceivedEvent,
    RejectCaseProposalReceivedEvent,
)
from vultron.core.models.events.embargo import (
    AcceptInviteToEmbargoOnCaseReceivedEvent,
    ActivateEmbargoOnCaseReceivedEvent,
    AnnounceEmbargoActivationReceivedEvent,
    AnnounceEmbargoTerminationReceivedEvent,
    CreateEmbargoConsentReceivedEvent,
    CreateEmbargoEventReceivedEvent,
    InviteToEmbargoOnCaseReceivedEvent,
    RejectEmbargoProposalOnCaseReceivedEvent,
    RejectInviteToEmbargoOnCaseReceivedEvent,
    TerminateEmbargoOnCaseReceivedEvent,
    UndoInviteToEmbargoOnCaseReceivedEvent,
    UpdateEmbargoConsentReceivedEvent,
    WithdrawFromEmbargoOnCaseReceivedEvent,
)
from vultron.core.models.events.fault import (
    CreateProcessingFaultReceivedEvent,
    RefusalNoticeReceivedEvent,
)
from vultron.core.models.events.note import (
    AddNoteToCaseReceivedEvent,
    RemoveNoteFromCaseReceivedEvent,
)
from vultron.core.models.events.report import (
    AckReportReceivedEvent,
    CloseReportReceivedEvent,
    CreateReportReceivedEvent,
    InvalidateReportReceivedEvent,
    SubmitReportReceivedEvent,
    ValidateReportReceivedEvent,
)
from vultron.core.models.events.status import (
    AddCaseStatusToCaseReceivedEvent,
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.models.events.sync import (
    AddLogEntryReceivedEvent,
    ReadLedgerReceivedEvent,
    RejectLogEntryReceivedEvent,
)
from vultron.core.models.events.unknown import (
    UnknownReceivedEvent,
    UnresolvableObjectReceivedEvent,
)

AnyReceivedEvent = (
    # report
    CreateReportReceivedEvent
    | SubmitReportReceivedEvent
    | ValidateReportReceivedEvent
    | InvalidateReportReceivedEvent
    | AckReportReceivedEvent
    | CloseReportReceivedEvent
    |
    # case
    CreateCaseReceivedEvent
    | EngageCaseReceivedEvent
    | DeferCaseReceivedEvent
    | AddReportToCaseReceivedEvent
    | UpdateCaseOwnerReceivedEvent
    | AddVulnerabilityItemToCaseReceivedEvent
    | AddCaseReferenceToCaseReceivedEvent
    | AcceptCaseReferenceOfferReceivedEvent
    | AcceptVulnerabilityItemOfferReceivedEvent
    | OfferCaseReferenceToCaseReceivedEvent
    | OfferVulnerabilityItemToCaseReceivedEvent
    | RejectCaseReferenceOfferReceivedEvent
    | RejectVulnerabilityItemOfferReceivedEvent
    | UpdateVulnerabilityItemReceivedEvent
    | OfferVulnerabilityItemUpdateReceivedEvent
    | AcceptVulnerabilityItemUpdateOfferReceivedEvent
    | RejectVulnerabilityItemUpdateOfferReceivedEvent
    | AddProductStatusToParticipantReceivedEvent
    | AddProductToParticipantReceivedEvent
    | UpdateProductReceivedEvent
    | OfferProductToParticipantReceivedEvent
    | AcceptProductOfferReceivedEvent
    | RejectProductOfferReceivedEvent
    | OfferProductUpdateReceivedEvent
    | AcceptProductUpdateOfferReceivedEvent
    | RejectProductUpdateOfferReceivedEvent
    | CloseCaseReceivedEvent
    |
    # actor
    OfferActorToCaseReceivedEvent
    | OfferCaseParticipantReceivedEvent
    | AcceptOfferCaseParticipantReceivedEvent
    | RejectOfferCaseParticipantReceivedEvent
    | AcceptActorRecommendationReceivedEvent
    | RejectActorRecommendationReceivedEvent
    | OfferCaseParticipantRoleReceivedEvent
    | AcceptCaseParticipantRoleReceivedEvent
    | RejectCaseParticipantRoleReceivedEvent
    | AnnounceVulnerabilityCaseReceivedEvent
    | OfferCaseOwnershipTransferReceivedEvent
    | AcceptCaseOwnershipTransferReceivedEvent
    | RejectCaseOwnershipTransferReceivedEvent
    | UndoCaseOwnershipTransferReceivedEvent
    | InviteActorToCaseReceivedEvent
    | AcceptInviteActorToCaseReceivedEvent
    | RejectInviteActorToCaseReceivedEvent
    | InviteActorToFullCaseReceivedEvent
    | AcceptInviteActorToFullCaseReceivedEvent
    | TentativeRejectInviteActorToFullCaseReceivedEvent
    | RejectInviteActorToFullCaseReceivedEvent
    |
    # case_proposal
    CreateCaseProposalReceivedEvent
    | AcceptCaseProposalReceivedEvent
    | RejectCaseProposalReceivedEvent
    |
    # case_participant
    RemoveParticipantFromCaseReceivedEvent
    | ReinstateParticipantInCaseReceivedEvent
    | AnnounceAdmittedActReceivedEvent
    | AddCaseParticipantToCaseReceivedEvent
    | UpdateCaseParticipantReceivedEvent
    |
    # embargo
    ActivateEmbargoOnCaseReceivedEvent
    | RejectEmbargoProposalOnCaseReceivedEvent
    | WithdrawFromEmbargoOnCaseReceivedEvent
    | TerminateEmbargoOnCaseReceivedEvent
    | AnnounceEmbargoActivationReceivedEvent
    | AnnounceEmbargoTerminationReceivedEvent
    | InviteToEmbargoOnCaseReceivedEvent
    | AcceptInviteToEmbargoOnCaseReceivedEvent
    | RejectInviteToEmbargoOnCaseReceivedEvent
    | UndoInviteToEmbargoOnCaseReceivedEvent
    | CreateEmbargoEventReceivedEvent
    | CreateEmbargoConsentReceivedEvent
    | UpdateEmbargoConsentReceivedEvent
    |
    # note
    AddNoteToCaseReceivedEvent
    | RemoveNoteFromCaseReceivedEvent
    |
    # status
    AddCaseStatusToCaseReceivedEvent
    | AddParticipantStatusToParticipantReceivedEvent
    |
    # sync
    AddLogEntryReceivedEvent
    | ReadLedgerReceivedEvent
    | RejectLogEntryReceivedEvent
    |
    # fault
    CreateProcessingFaultReceivedEvent
    | RefusalNoticeReceivedEvent
    |
    # unknown
    UnknownReceivedEvent
    | UnresolvableObjectReceivedEvent
)

__all__ = [
    "LedgerPositionedEvent",
    "MessageSemantics",
    "VultronEvent",
    "AnyReceivedEvent",
    # case-context resolution
    "CASE_BOOTSTRAP_SEMANTICS",
    "CASE_PRECEDING_SEMANTICS",
    "SELF_HOLDING_SEMANTICS",
    "is_case_bootstrap",
    "is_deferral_exempt",
    "resolve_case_context_id",
    # report
    "CreateReportReceivedEvent",
    "SubmitReportReceivedEvent",
    "ValidateReportReceivedEvent",
    "InvalidateReportReceivedEvent",
    "AckReportReceivedEvent",
    "CloseReportReceivedEvent",
    # case
    "CreateCaseReceivedEvent",
    "EngageCaseReceivedEvent",
    "DeferCaseReceivedEvent",
    "AddReportToCaseReceivedEvent",
    "UpdateCaseOwnerReceivedEvent",
    "AddVulnerabilityItemToCaseReceivedEvent",
    "AddCaseReferenceToCaseReceivedEvent",
    "AcceptCaseReferenceOfferReceivedEvent",
    "AcceptVulnerabilityItemOfferReceivedEvent",
    "OfferCaseReferenceToCaseReceivedEvent",
    "OfferVulnerabilityItemToCaseReceivedEvent",
    "RejectCaseReferenceOfferReceivedEvent",
    "RejectVulnerabilityItemOfferReceivedEvent",
    "UpdateVulnerabilityItemReceivedEvent",
    "OfferVulnerabilityItemUpdateReceivedEvent",
    "AcceptProductOfferReceivedEvent",
    "AcceptProductUpdateOfferReceivedEvent",
    "AddProductStatusToParticipantReceivedEvent",
    "AddProductToParticipantReceivedEvent",
    "OfferProductToParticipantReceivedEvent",
    "OfferProductUpdateReceivedEvent",
    "RejectProductOfferReceivedEvent",
    "RejectProductUpdateOfferReceivedEvent",
    "UpdateProductReceivedEvent",
    "AcceptVulnerabilityItemUpdateOfferReceivedEvent",
    "RejectVulnerabilityItemUpdateOfferReceivedEvent",
    "CloseCaseReceivedEvent",
    # actor
    "OfferActorToCaseReceivedEvent",
    "OfferCaseParticipantReceivedEvent",
    "AcceptOfferCaseParticipantReceivedEvent",
    "RejectOfferCaseParticipantReceivedEvent",
    "AcceptActorRecommendationReceivedEvent",
    "RejectActorRecommendationReceivedEvent",
    "OfferCaseParticipantRoleReceivedEvent",
    "AcceptCaseParticipantRoleReceivedEvent",
    "RejectCaseParticipantRoleReceivedEvent",
    "AnnounceVulnerabilityCaseReceivedEvent",
    "OfferCaseOwnershipTransferReceivedEvent",
    "AcceptCaseOwnershipTransferReceivedEvent",
    "RejectCaseOwnershipTransferReceivedEvent",
    "UndoCaseOwnershipTransferReceivedEvent",
    "InviteActorToCaseReceivedEvent",
    "AcceptInviteActorToCaseReceivedEvent",
    "RejectInviteActorToCaseReceivedEvent",
    "InviteActorToFullCaseReceivedEvent",
    "AcceptInviteActorToFullCaseReceivedEvent",
    "TentativeRejectInviteActorToFullCaseReceivedEvent",
    "RejectInviteActorToFullCaseReceivedEvent",
    # case_proposal
    "CreateCaseProposalReceivedEvent",
    "AcceptCaseProposalReceivedEvent",
    "RejectCaseProposalReceivedEvent",
    # case_participant
    "AnnounceAdmittedActReceivedEvent",
    "ReinstateParticipantInCaseReceivedEvent",
    "RemoveParticipantFromCaseReceivedEvent",
    "AddCaseParticipantToCaseReceivedEvent",
    "UpdateCaseParticipantReceivedEvent",
    # embargo
    "ActivateEmbargoOnCaseReceivedEvent",
    "RejectEmbargoProposalOnCaseReceivedEvent",
    "WithdrawFromEmbargoOnCaseReceivedEvent",
    "TerminateEmbargoOnCaseReceivedEvent",
    "AnnounceEmbargoActivationReceivedEvent",
    "AnnounceEmbargoTerminationReceivedEvent",
    "InviteToEmbargoOnCaseReceivedEvent",
    "AcceptInviteToEmbargoOnCaseReceivedEvent",
    "RejectInviteToEmbargoOnCaseReceivedEvent",
    "UndoInviteToEmbargoOnCaseReceivedEvent",
    "CreateEmbargoEventReceivedEvent",
    "CreateEmbargoConsentReceivedEvent",
    "UpdateEmbargoConsentReceivedEvent",
    # note
    "AddNoteToCaseReceivedEvent",
    "RemoveNoteFromCaseReceivedEvent",
    # status
    "AddCaseStatusToCaseReceivedEvent",
    "AddParticipantStatusToParticipantReceivedEvent",
    # unknown
    "UnknownReceivedEvent",
    "UnresolvableObjectReceivedEvent",
    # sync
    "AddLogEntryReceivedEvent",
    "ReadLedgerReceivedEvent",
    "RejectLogEntryReceivedEvent",
    # fault
    "CreateProcessingFaultReceivedEvent",
    "RefusalNoticeReceivedEvent",
]
