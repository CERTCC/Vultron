"""Case-management trigger registry rows."""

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

from vultron.core.models.use_case_result import (
    ActivityResult,
    CaseResult,
    StatusResult,
)
from vultron.core.use_cases.triggers.case import (
    SvcAcceptCaseContentOfferUseCase,
    SvcAddObjectToCaseUseCase,
    SvcAddProductStatusUseCase,
    SvcAddReportToCaseUseCase,
    SvcCreateCaseUseCase,
    SvcDeferCaseUseCase,
    SvcEngageCaseUseCase,
    SvcLeaveCaseUseCase,
    SvcOfferCaseReferenceToCaseUseCase,
    SvcOfferProductToParticipantUseCase,
    SvcOfferProductUpdateUseCase,
    SvcOfferVulnerabilityItemToCaseUseCase,
    SvcOfferVulnerabilityItemUpdateUseCase,
    SvcReinstateParticipantUseCase,
    SvcRejectCaseContentOfferUseCase,
    SvcRemoveParticipantUseCase,
    SvcSetStubSummaryUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    AddObjectToCaseTriggerRequest,
    AddProductStatusTriggerRequest,
    AddReportToCaseTriggerRequest,
    CreateCaseTriggerRequest,
    DeferCaseTriggerRequest,
    EngageCaseTriggerRequest,
    LeaveCaseTriggerRequest,
    OfferCaseReferenceToCaseTriggerRequest,
    OfferProductToParticipantTriggerRequest,
    OfferProductUpdateTriggerRequest,
    OfferVulnerabilityItemToCaseTriggerRequest,
    OfferVulnerabilityItemUpdateTriggerRequest,
    ReinstateParticipantTriggerRequest,
    RejectCaseContentOfferTriggerRequest,
    RemoveParticipantTriggerRequest,
    SetStubSummaryTriggerRequest,
)
from vultron.trigger_registry._entry import (
    GENERAL_TRIGGER_SPECS,
    TARGETLESS_BODY_TRIGGER_SPECS,
    TriggerEntry,
    TriggerExposure,
)

_COMMON = (*GENERAL_TRIGGER_SPECS, "TRIG-02-004")
_ACTOR_SCOPED = ("TRIG-06-001", "TRIG-06-002")

ENTRIES: list[TriggerEntry] = [
    TriggerEntry(
        verb="engage-case",
        request_model=EngageCaseTriggerRequest,
        use_case_class=SvcEngageCaseUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=_COMMON + _ACTOR_SCOPED + ("TRIG-07-001",),
    ),
    TriggerEntry(
        verb="defer-case",
        request_model=DeferCaseTriggerRequest,
        use_case_class=SvcDeferCaseUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=_COMMON + _ACTOR_SCOPED + ("TRIG-07-001",),
    ),
    # Any participant leaves a case by sending Leave(VulnerabilityCase); its
    # pre-close call-out runs first (TRIG-13-001..003, ADR-0145).
    TriggerEntry(
        verb="leave-case",
        request_model=LeaveCaseTriggerRequest,
        use_case_class=SvcLeaveCaseUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=_COMMON
        + _ACTOR_SCOPED
        + ("TRIG-07-001", "TRIG-13-001", "TRIG-13-002", "TRIG-13-003"),
    ),
    # The Case Owner removes or reinstates an actor with its own act naming
    # the actor, sent to the CASE_MANAGER only (CM-31-004, CM-31-011,
    # ADR-0199).
    TriggerEntry(
        verb="remove-participant",
        request_model=RemoveParticipantTriggerRequest,
        use_case_class=SvcRemoveParticipantUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=_COMMON + _ACTOR_SCOPED + ("TRIG-07-001", "CM-31-004"),
    ),
    TriggerEntry(
        verb="reinstate-participant",
        request_model=ReinstateParticipantTriggerRequest,
        use_case_class=SvcReinstateParticipantUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=_COMMON + _ACTOR_SCOPED + ("TRIG-07-001", "CM-31-011"),
    ),
    TriggerEntry(
        verb="add-object-to-case",
        request_model=AddObjectToCaseTriggerRequest,
        use_case_class=SvcAddObjectToCaseUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=_COMMON + _ACTOR_SCOPED + ("TRIG-10-001",),
    ),
    TriggerEntry(
        verb="create-case",
        request_model=CreateCaseTriggerRequest,
        use_case_class=SvcCreateCaseUseCase,
        result_type=CaseResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        # Its body names an optional ``report_id``, not a case or an offer.
        spec_ids=(*TARGETLESS_BODY_TRIGGER_SPECS, "TRIG-02-004"),
    ),
    TriggerEntry(
        verb="add-report-to-case",
        request_model=AddReportToCaseTriggerRequest,
        use_case_class=SvcAddReportToCaseUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=(*_COMMON, "TRIG-10-002"),
    ),
    # The demo ``set-stub-summary`` verb writes stub_summary on the
    # CASE_MANAGER's copy of the case, which the stub Invite is built from
    # (CM-17-010, MV-10-001, #4165); any other actor is refused (PCR-03-002).
    TriggerEntry(
        verb="set-stub-summary",
        request_model=SetStubSummaryTriggerRequest,
        use_case_class=SvcSetStubSummaryUseCase,
        result_type=StatusResult,
        exposure=TriggerExposure.DEMO_ONLY,
        bt_backed=True,
        spec_ids=(
            "CM-17-010",
            "MV-10-001",
            "PCR-03-002",
            "TRIG-03-001",
            "TRIG-09-001",
            "TRIG-09-004",
        ),
    ),
    # A participant offers the case new content, and the CASE_MANAGER
    # decides each offer it holds (CM-34, ADR-0187).
    TriggerEntry(
        verb="offer-vulnerability-item-to-case",
        request_model=OfferVulnerabilityItemToCaseTriggerRequest,
        use_case_class=SvcOfferVulnerabilityItemToCaseUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=(*_COMMON, "CM-34-001"),
    ),
    TriggerEntry(
        verb="offer-case-reference-to-case",
        request_model=OfferCaseReferenceToCaseTriggerRequest,
        use_case_class=SvcOfferCaseReferenceToCaseUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=(*_COMMON, "CM-34-003"),
    ),
    TriggerEntry(
        verb="offer-vulnerability-item-update",
        request_model=OfferVulnerabilityItemUpdateTriggerRequest,
        use_case_class=SvcOfferVulnerabilityItemUpdateUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=(*_COMMON, "CM-34-002"),
    ),
    TriggerEntry(
        verb="offer-product-to-participant",
        request_model=OfferProductToParticipantTriggerRequest,
        use_case_class=SvcOfferProductToParticipantUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=(*_COMMON, "CM-36-005"),
    ),
    TriggerEntry(
        verb="offer-product-update",
        request_model=OfferProductUpdateTriggerRequest,
        use_case_class=SvcOfferProductUpdateUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=(*_COMMON, "CM-36-005"),
    ),
    TriggerEntry(
        verb="add-product-status",
        request_model=AddProductStatusTriggerRequest,
        use_case_class=SvcAddProductStatusUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=(*_COMMON, "CM-37-007"),
    ),
    TriggerEntry(
        verb="accept-case-content-offer",
        request_model=AcceptCaseContentOfferTriggerRequest,
        use_case_class=SvcAcceptCaseContentOfferUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=(*_COMMON, "CM-34-004", "CM-34-005"),
    ),
    TriggerEntry(
        verb="reject-case-content-offer",
        request_model=RejectCaseContentOfferTriggerRequest,
        use_case_class=SvcRejectCaseContentOfferUseCase,
        result_type=ActivityResult,
        exposure=TriggerExposure.GENERAL_PURPOSE,
        bt_backed=True,
        spec_ids=(*_COMMON, "CM-34-004", "CM-34-006"),
    ),
]
