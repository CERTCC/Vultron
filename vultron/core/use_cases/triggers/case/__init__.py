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

"""Case trigger use-case package.

This package replaces the former ``triggers/case.py`` flat module with
one-module-per-use-case while preserving existing imports such as:

``from vultron.core.use_cases.triggers.case import SvcEngageCaseUseCase``.
"""

from vultron.core.use_cases.triggers.requests import (
    AddObjectToCaseTriggerRequest,
    AddOnBehalfStatusTriggerRequest,
    AddParticipantStatusTriggerRequest,
    AddReportToCaseTriggerRequest,
    CreateCaseTriggerRequest,
    DeferCaseTriggerRequest,
    EngageCaseTriggerRequest,
    LeaveCaseTriggerRequest,
    ReinstateParticipantTriggerRequest,
    RemoveParticipantTriggerRequest,
    SetStubSummaryTriggerRequest,
)

from .add_object import SvcAddObjectToCaseUseCase
from .add_on_behalf_status import SvcAddOnBehalfStatusUseCase
from .add_participant_status import SvcAddParticipantStatusUseCase
from .add_report import SvcAddReportToCaseUseCase
from .content_offer import (
    SvcAcceptCaseContentOfferUseCase,
    SvcOfferCaseReferenceToCaseUseCase,
    SvcOfferVulnerabilityItemToCaseUseCase,
    SvcOfferVulnerabilityItemUpdateUseCase,
    SvcRejectCaseContentOfferUseCase,
)
from .create import SvcCreateCaseUseCase
from .defer import SvcDeferCaseUseCase
from .engage import SvcEngageCaseUseCase
from .leave import SvcLeaveCaseUseCase
from .participant_move import (
    SvcReinstateParticipantUseCase,
    SvcRemoveParticipantUseCase,
)
from .product_offer import (
    SvcOfferProductToParticipantUseCase,
    SvcOfferProductUpdateUseCase,
)
from .product_status import SvcAddProductStatusUseCase
from .set_stub_summary import SvcSetStubSummaryUseCase

__all__ = [
    "SvcAcceptCaseContentOfferUseCase",
    "SvcOfferCaseReferenceToCaseUseCase",
    "SvcOfferVulnerabilityItemToCaseUseCase",
    "SvcOfferVulnerabilityItemUpdateUseCase",
    "SvcOfferProductToParticipantUseCase",
    "SvcOfferProductUpdateUseCase",
    "SvcAddProductStatusUseCase",
    "SvcRejectCaseContentOfferUseCase",
    "AddObjectToCaseTriggerRequest",
    "AddOnBehalfStatusTriggerRequest",
    "AddParticipantStatusTriggerRequest",
    "AddReportToCaseTriggerRequest",
    "CreateCaseTriggerRequest",
    "DeferCaseTriggerRequest",
    "EngageCaseTriggerRequest",
    "LeaveCaseTriggerRequest",
    "ReinstateParticipantTriggerRequest",
    "RemoveParticipantTriggerRequest",
    "SetStubSummaryTriggerRequest",
    "SvcAddObjectToCaseUseCase",
    "SvcAddOnBehalfStatusUseCase",
    "SvcAddParticipantStatusUseCase",
    "SvcAddReportToCaseUseCase",
    "SvcCreateCaseUseCase",
    "SvcDeferCaseUseCase",
    "SvcEngageCaseUseCase",
    "SvcLeaveCaseUseCase",
    "SvcReinstateParticipantUseCase",
    "SvcRemoveParticipantUseCase",
    "SvcSetStubSummaryUseCase",
]
