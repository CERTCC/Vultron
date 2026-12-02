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

"""Received use cases for a participant's offer of case content (CM-34).

At the CASE_MANAGER:

- :class:`OfferVulnerabilityItemToCaseReceivedUseCase` —
  ``Offer(Add(VulnerabilityItem)[target=VulnerabilityCase])`` (CM-34-001).
- :class:`OfferCaseReferenceToCaseReceivedUseCase` —
  ``Offer(Add(CaseReference)[target=VulnerabilityCase])`` (CM-34-003).
- :class:`OfferVulnerabilityItemUpdateReceivedUseCase` —
  ``Offer(Update(VulnerabilityItem))[target=VulnerabilityCase]``
  (CM-34-002).
- :class:`OfferProductToParticipantReceivedUseCase` —
  ``Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase]``
  (CM-36-005).
- :class:`OfferProductUpdateReceivedUseCase` —
  ``Offer(Update(Product))[target=VulnerabilityCase]`` (CM-36-005).

Each records the offer's receipt.  An offer the case cannot take is
declined at once; any other is admitted at once when the deployment's
``call_out`` bundle says so, and otherwise waits for the CASE_MANAGER's
decision (CM-34-010).  An offer from a sender that is not an
active participant is refused by the sender guard and recorded nowhere;
a participant of the case is sent the refusal notice, anyone else nothing
(CM-34-009, CLP-05-010).

At the offering participant, the CASE_MANAGER's answers (CM-34-004):
:class:`AcceptVulnerabilityItemOfferReceivedUseCase`,
:class:`RejectVulnerabilityItemOfferReceivedUseCase`,
:class:`AcceptCaseReferenceOfferReceivedUseCase`,
:class:`RejectCaseReferenceOfferReceivedUseCase`,
:class:`AcceptVulnerabilityItemUpdateOfferReceivedUseCase`,
:class:`RejectVulnerabilityItemUpdateOfferReceivedUseCase`,
:class:`AcceptProductOfferReceivedUseCase`,
:class:`RejectProductOfferReceivedUseCase`,
:class:`AcceptProductUpdateOfferReceivedUseCase` and
:class:`RejectProductUpdateOfferReceivedUseCase`.  Each archives the answer
and changes nothing else: the CASE_MANAGER ledgered it when it sent it, and
an admitted change reaches the participant as its own ledger entry.
"""

import logging
from typing import TYPE_CHECKING, ClassVar

from vultron.core.behaviors.call_out.bundles.case_content_offer import (
    CASE_CONTENT_OFFER_DETERMINISTIC,
    CaseContentOfferCallOutBundle,
)
from vultron.core.behaviors.case.case_manager_answer_tree import (
    create_case_manager_answer_received_tree,
)
from vultron.core.behaviors.case.content_offer_tree import (
    create_case_content_offer_received_tree,
)
from vultron.core.behaviors.case.received_run import run_received_tree
from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderRule,
    any_of,
)
from vultron.core.models.case_content_offer import (
    CASE_REFERENCE_OFFER,
    PRODUCT_OFFER,
    PRODUCT_UPDATE_OFFER,
    VULNERABILITY_ITEM_OFFER,
    VULNERABILITY_ITEM_UPDATE_OFFER,
    CaseContentOfferKind,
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
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.ports.case_persistence import CasePersistence

if TYPE_CHECKING:
    from vultron.core.ports.sync_activity import SyncActivityPort
    from vultron.core.ports.trigger_activity import TriggerActivityPort
    from vultron.core.ports.wire_render import WireRenderPort

logger = logging.getLogger(__name__)

type CaseContentOfferEvent = (
    OfferVulnerabilityItemToCaseReceivedEvent
    | OfferCaseReferenceToCaseReceivedEvent
    | OfferVulnerabilityItemUpdateReceivedEvent
    | OfferProductToParticipantReceivedEvent
    | OfferProductUpdateReceivedEvent
)

type CaseContentOfferAnswerEvent = (
    AcceptVulnerabilityItemOfferReceivedEvent
    | RejectVulnerabilityItemOfferReceivedEvent
    | AcceptCaseReferenceOfferReceivedEvent
    | RejectCaseReferenceOfferReceivedEvent
    | AcceptVulnerabilityItemUpdateOfferReceivedEvent
    | RejectVulnerabilityItemUpdateOfferReceivedEvent
    | AcceptProductOfferReceivedEvent
    | RejectProductOfferReceivedEvent
    | AcceptProductUpdateOfferReceivedEvent
    | RejectProductUpdateOfferReceivedEvent
)


class _CaseContentOfferReceivedUseCase:
    """The CASE_MANAGER received a participant's offer of case content.

    Only an active participant of the case may offer it content (ADR-0187,
    CM-34-009): the sender guard refuses anyone else before anything is
    written, as it refuses their ``Add(Note)``; a participant of the case is
    sent the refusal notice, anyone else nothing (CLP-05-006, CLP-05-010).

    ``call_out`` is the deployment's admission policy (CM-34-010): the
    default holds every offer for the CASE_MANAGER to decide, and
    :data:`~vultron.core.behaviors.call_out.bundles.case_content_offer.CASE_CONTENT_OFFER_AUTO_ADMIT`
    admits every admissible offer at once.
    """

    sender_entitlement: ClassVar[SenderRule] = SenderRule.at_case_manager_only(
        SenderEntitlementKind.ACTIVE_PARTICIPANT
    )

    #: What the offer offers; each subclass sets it.
    _KIND: ClassVar[CaseContentOfferKind]

    def __init__(
        self,
        dl: CasePersistence,
        request: CaseContentOfferEvent,
        trigger_activity: TriggerActivityPort | None = None,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        call_out: CaseContentOfferCallOutBundle = (
            CASE_CONTENT_OFFER_DETERMINISTIC
        ),
    ) -> None:
        self._dl = dl
        self._request = request
        self._trigger_activity = trigger_activity
        self._sync_port = sync_port
        self._wire_render_port = wire_render_port
        self._call_out = call_out

    def execute(self) -> HandlerResult:
        request = self._request
        label = f"{type(self).__name__.removesuffix('UseCase')}BT"
        tree = create_case_content_offer_received_tree(
            kind=self._KIND,
            case_id=request.case_id,
            sender_id=request.actor_id,
            sender_rule=self.sender_entitlement,
            call_out=self._call_out,
        )
        return run_received_tree(
            tree,
            dl=self._dl,
            request=request,
            label=label,
            trigger_activity=self._trigger_activity,
            sync_port=self._sync_port,
            wire_render_port=self._wire_render_port,
        )


class OfferVulnerabilityItemToCaseReceivedUseCase(
    _CaseContentOfferReceivedUseCase
):
    """``Offer(Add(VulnerabilityItem)[target=VulnerabilityCase])`` (CM-34-001)."""

    _KIND = VULNERABILITY_ITEM_OFFER

    def __init__(
        self,
        dl: CasePersistence,
        request: OfferVulnerabilityItemToCaseReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        call_out: CaseContentOfferCallOutBundle = (
            CASE_CONTENT_OFFER_DETERMINISTIC
        ),
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            trigger_activity,
            sync_port,
            wire_render_port,
            call_out,
        )


class OfferCaseReferenceToCaseReceivedUseCase(
    _CaseContentOfferReceivedUseCase
):
    """``Offer(Add(CaseReference)[target=VulnerabilityCase])`` (CM-34-003)."""

    _KIND = CASE_REFERENCE_OFFER

    def __init__(
        self,
        dl: CasePersistence,
        request: OfferCaseReferenceToCaseReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        call_out: CaseContentOfferCallOutBundle = (
            CASE_CONTENT_OFFER_DETERMINISTIC
        ),
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            trigger_activity,
            sync_port,
            wire_render_port,
            call_out,
        )


class OfferVulnerabilityItemUpdateReceivedUseCase(
    _CaseContentOfferReceivedUseCase
):
    """``Offer(Update(VulnerabilityItem))[target=VulnerabilityCase]`` (CM-34-002)."""

    _KIND = VULNERABILITY_ITEM_UPDATE_OFFER

    def __init__(
        self,
        dl: CasePersistence,
        request: OfferVulnerabilityItemUpdateReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        call_out: CaseContentOfferCallOutBundle = (
            CASE_CONTENT_OFFER_DETERMINISTIC
        ),
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            trigger_activity,
            sync_port,
            wire_render_port,
            call_out,
        )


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
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        call_out: CaseContentOfferCallOutBundle = (
            CASE_CONTENT_OFFER_DETERMINISTIC
        ),
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            trigger_activity,
            sync_port,
            wire_render_port,
            call_out,
        )


class OfferProductUpdateReceivedUseCase(_CaseContentOfferReceivedUseCase):
    """``Offer(Update(Product))[target=VulnerabilityCase]`` (CM-36-005)."""

    _KIND = PRODUCT_UPDATE_OFFER

    def __init__(
        self,
        dl: CasePersistence,
        request: OfferProductUpdateReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        call_out: CaseContentOfferCallOutBundle = (
            CASE_CONTENT_OFFER_DETERMINISTIC
        ),
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl,
            request,
            trigger_activity,
            sync_port,
            wire_render_port,
            call_out,
        )


class _CaseContentOfferAnswerReceivedUseCase:
    """Archive the CASE_MANAGER's answer to this participant's content offer.

    Only the CASE_MANAGER answers (PCR-03-001), and the answer is the
    offerer's to receive, so the tree declares the participant-replica path
    alone (HP-01-038).
    """

    sender_entitlement: ClassVar[SenderRule] = SenderRule(
        at_participant=any_of(SenderEntitlementKind.CASE_MANAGER)
    )

    #: What the answer says, for the log line.
    _ANSWER: ClassVar[str]

    def __init__(
        self,
        dl: CasePersistence,
        request: CaseContentOfferAnswerEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        self._dl = dl
        # The tree's answer to the sender's stamped ledger position may
        # re-seed it with a case copy, which this port builds (SYNC-18-012).
        self._trigger_activity = trigger_activity
        self._wire_render_port = wire_render_port
        self._sync_port = sync_port
        self._request = request

    def execute(self) -> HandlerResult:
        request = self._request
        name = f"{type(self).__name__.removesuffix('UseCase')}BT"
        tree = create_case_manager_answer_received_tree(
            name=name,
            case_id=request.case_id,
            sender_id=request.actor_id,
            sender_rule=self.sender_entitlement,
        )
        verdict = run_received_tree(
            tree,
            dl=self._dl,
            request=request,
            label=name,
            trigger_activity=self._trigger_activity,
            sync_port=self._sync_port,
            wire_render_port=self._wire_render_port,
        )
        if verdict.disposition is HandlerDisposition.APPLIED:
            logger.info(
                "%s: the CASE_MANAGER '%s' %s offer '%s' in case '%s'"
                " (activity '%s')",
                name,
                request.actor_id,
                self._ANSWER,
                request.in_reply_to,
                request.case_id,
                request.activity_id,
            )
        return verdict


class AcceptVulnerabilityItemOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Accept`` of its item offer."""

    _ANSWER = "admitted"

    def __init__(
        self,
        dl: CasePersistence,
        request: AcceptVulnerabilityItemOfferReceivedEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
        )


class RejectVulnerabilityItemOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Reject`` of its item offer."""

    _ANSWER = "declined"

    def __init__(
        self,
        dl: CasePersistence,
        request: RejectVulnerabilityItemOfferReceivedEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
        )


class AcceptCaseReferenceOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Accept`` of its reference offer."""

    _ANSWER = "admitted"

    def __init__(
        self,
        dl: CasePersistence,
        request: AcceptCaseReferenceOfferReceivedEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
        )


class RejectCaseReferenceOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Reject`` of its reference offer."""

    _ANSWER = "declined"

    def __init__(
        self,
        dl: CasePersistence,
        request: RejectCaseReferenceOfferReceivedEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
        )


class AcceptVulnerabilityItemUpdateOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Accept`` of its item update."""

    _ANSWER = "admitted"

    def __init__(
        self,
        dl: CasePersistence,
        request: AcceptVulnerabilityItemUpdateOfferReceivedEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
        )


class RejectVulnerabilityItemUpdateOfferReceivedUseCase(
    _CaseContentOfferAnswerReceivedUseCase
):
    """The offerer received the CASE_MANAGER's ``Reject`` of its item update."""

    _ANSWER = "declined"

    def __init__(
        self,
        dl: CasePersistence,
        request: RejectVulnerabilityItemUpdateOfferReceivedEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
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
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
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
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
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
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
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
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        # Restated so ``request`` names the event this handler's row routes
        # (HP-02-002); the base class does the work.
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
        )


__all__ = [
    "AcceptProductOfferReceivedUseCase",
    "AcceptProductUpdateOfferReceivedUseCase",
    "OfferProductToParticipantReceivedUseCase",
    "OfferProductUpdateReceivedUseCase",
    "RejectProductOfferReceivedUseCase",
    "RejectProductUpdateOfferReceivedUseCase",
    "AcceptCaseReferenceOfferReceivedUseCase",
    "AcceptVulnerabilityItemOfferReceivedUseCase",
    "AcceptVulnerabilityItemUpdateOfferReceivedUseCase",
    "OfferCaseReferenceToCaseReceivedUseCase",
    "OfferVulnerabilityItemToCaseReceivedUseCase",
    "OfferVulnerabilityItemUpdateReceivedUseCase",
    "RejectCaseReferenceOfferReceivedUseCase",
    "RejectVulnerabilityItemOfferReceivedUseCase",
    "RejectVulnerabilityItemUpdateOfferReceivedUseCase",
]
