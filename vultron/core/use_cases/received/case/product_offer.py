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
"""Received use cases for a participant's offer of a product (CM-36-005).

At the CASE_MANAGER, :class:`OfferProductToParticipantReceivedUseCase`
(``Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase]``)
and :class:`OfferProductUpdateReceivedUseCase`
(``Offer(Update(Product))[target=VulnerabilityCase]``); at the offerer, the
CASE_MANAGER's answers.  Each runs the shared content-offer frame of
:mod:`vultron.core.use_cases.received.case.content_offer`, restated only to
name its event (HP-02-002).
"""

from typing import TYPE_CHECKING

from vultron.core.behaviors.call_out.bundles.case_content_offer import (
    CASE_CONTENT_OFFER_DETERMINISTIC,
    CaseContentOfferCallOutBundle,
)
from vultron.core.models.case_content_offer import (
    PRODUCT_OFFER,
    PRODUCT_UPDATE_OFFER,
)
from vultron.core.models.events.case_content_offer import (
    AcceptProductOfferReceivedEvent,
    AcceptProductUpdateOfferReceivedEvent,
    OfferProductToParticipantReceivedEvent,
    OfferProductUpdateReceivedEvent,
    RejectProductOfferReceivedEvent,
    RejectProductUpdateOfferReceivedEvent,
)
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.use_cases.received.case.content_offer import (
    _CaseContentOfferAnswerReceivedUseCase,
    _CaseContentOfferReceivedUseCase,
)

if TYPE_CHECKING:
    from vultron.core.ports.sync_activity import SyncActivityPort
    from vultron.core.ports.trigger_activity import TriggerActivityPort
    from vultron.core.ports.wire_render import WireRenderPort


class OfferProductToParticipantReceivedUseCase(
    _CaseContentOfferReceivedUseCase
):
    """``Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase]`` (CM-36-005)."""

    _KIND = PRODUCT_OFFER

    def __init__(
        self,
        dl: CasePersistence,
        request: OfferProductToParticipantReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        call_out: CaseContentOfferCallOutBundle = (
            CASE_CONTENT_OFFER_DETERMINISTIC
        ),
        *,
        sync_port: SyncActivityPort,
        wire_render_port: WireRenderPort,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            trigger_activity=trigger_activity,
            sync_port=sync_port,
            wire_render_port=wire_render_port,
            call_out=call_out,
        )


class OfferProductUpdateReceivedUseCase(_CaseContentOfferReceivedUseCase):
    """``Offer(Update(Product))[target=VulnerabilityCase]`` (CM-36-005)."""

    _KIND = PRODUCT_UPDATE_OFFER

    def __init__(
        self,
        dl: CasePersistence,
        request: OfferProductUpdateReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        call_out: CaseContentOfferCallOutBundle = (
            CASE_CONTENT_OFFER_DETERMINISTIC
        ),
        *,
        sync_port: SyncActivityPort,
        wire_render_port: WireRenderPort,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            trigger_activity=trigger_activity,
            sync_port=sync_port,
            wire_render_port=wire_render_port,
            call_out=call_out,
        )


class AcceptProductOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Accept`` of its product offer."""

    _ANSWER = "admitted"

    def __init__(
        self,
        dl: CasePersistence,
        request: AcceptProductOfferReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        *,
        sync_port: SyncActivityPort,
        wire_render_port: WireRenderPort,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            sync_port=sync_port,
            wire_render_port=wire_render_port,
            trigger_activity=trigger_activity,
        )


class RejectProductOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Reject`` of its product offer."""

    _ANSWER = "declined"

    def __init__(
        self,
        dl: CasePersistence,
        request: RejectProductOfferReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        *,
        sync_port: SyncActivityPort,
        wire_render_port: WireRenderPort,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            sync_port=sync_port,
            wire_render_port=wire_render_port,
            trigger_activity=trigger_activity,
        )


class AcceptProductUpdateOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Accept`` of its product update."""

    _ANSWER = "admitted"

    def __init__(
        self,
        dl: CasePersistence,
        request: AcceptProductUpdateOfferReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        *,
        sync_port: SyncActivityPort,
        wire_render_port: WireRenderPort,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            sync_port=sync_port,
            wire_render_port=wire_render_port,
            trigger_activity=trigger_activity,
        )


class RejectProductUpdateOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Reject`` of its product update."""

    _ANSWER = "declined"

    def __init__(
        self,
        dl: CasePersistence,
        request: RejectProductUpdateOfferReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        *,
        sync_port: SyncActivityPort,
        wire_render_port: WireRenderPort,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            sync_port=sync_port,
            wire_render_port=wire_render_port,
            trigger_activity=trigger_activity,
        )


__all__ = [
    "AcceptProductOfferReceivedUseCase",
    "AcceptProductUpdateOfferReceivedUseCase",
    "OfferProductToParticipantReceivedUseCase",
    "OfferProductUpdateReceivedUseCase",
    "RejectProductOfferReceivedUseCase",
    "RejectProductUpdateOfferReceivedUseCase",
]
