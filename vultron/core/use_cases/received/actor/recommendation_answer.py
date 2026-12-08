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
"""Use cases for the CASE_MANAGER's answer to a recommender (ADR-0026).

- :class:`AcceptActorRecommendationReceivedUseCase` — the recommender received
  ``Accept(Offer(Actor)[target=VulnerabilityCase])`` (CM-16-006, CM-16-009).
- :class:`RejectActorRecommendationReceivedUseCase` — the recommender received
  ``Reject(Offer(Actor)[target=VulnerabilityCase])`` (CM-16-007).

Both archive the answer and change nothing else: the CASE_MANAGER ledgered the
answer when it sent it (CM-16-010), and the recommender takes the change from
that entry.  Only the CASE_MANAGER sends either answer (PCR-03-001), so the
tree's sender guard refuses one from any other actor.
"""

import logging
from typing import TYPE_CHECKING, ClassVar

from vultron.core.behaviors.case.received_run import run_received_tree
from vultron.core.behaviors.case.suggest_actor_tree import (
    create_recommendation_answer_received_tree,
)
from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderRule,
    any_of,
)
from vultron.core.models.events.actor import (
    AcceptActorRecommendationReceivedEvent,
    RejectActorRecommendationReceivedEvent,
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

type RecommendationAnswerEvent = (
    AcceptActorRecommendationReceivedEvent
    | RejectActorRecommendationReceivedEvent
)


class _RecommendationAnswerReceivedUseCase:
    """Archive the CASE_MANAGER's answer to this actor's recommendation.

    The answer is addressed to the recommender, a participant, so the tree
    declares the participant-replica path alone and the rule states only the
    participant side: the CASE_MANAGER never receives its own answer, and one
    addressed to it is refused at the path stage (HP-01-038, HP-01-039).
    """

    sender_entitlement: ClassVar[SenderRule] = SenderRule(
        at_participant=any_of(SenderEntitlementKind.CASE_MANAGER)
    )

    #: Name of the received tree, and the verdict label.
    _TREE_NAME: ClassVar[str]
    #: What the answer says, for the log line.
    _ANSWER: ClassVar[str]

    def __init__(
        self,
        dl: CasePersistence,
        request: RecommendationAnswerEvent,
        trigger_activity: TriggerActivityPort | None = None,
        *,
        sync_port: SyncActivityPort,
        wire_render_port: WireRenderPort,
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
        case_id = request.target_id
        tree = create_recommendation_answer_received_tree(
            name=self._TREE_NAME,
            case_id=case_id,
            sender_id=request.actor_id,
            sender_rule=self.sender_entitlement,
        )
        verdict = run_received_tree(
            tree,
            dl=self._dl,
            request=request,
            label=self._TREE_NAME,
            trigger_activity=self._trigger_activity,
            sync_port=self._sync_port,
            wire_render_port=self._wire_render_port,
        )
        if verdict.disposition is HandlerDisposition.APPLIED:
            logger.info(
                "%s: the case manager '%s' %s recommendation '%s' for case"
                " '%s' (activity '%s')",
                self._TREE_NAME,
                request.actor_id,
                self._ANSWER,
                request.object_id,
                case_id,
                request.activity_id,
            )
        return verdict


class AcceptActorRecommendationReceivedUseCase(
    _RecommendationAnswerReceivedUseCase
):
    """The recommender received ``AcceptActorRecommendation``.

    Sent once the Case Owner accepted the suggestion (CM-16-006 step 3) or
    when the suggested actor was already invited or joined (CM-16-009).
    """

    _TREE_NAME = "AcceptActorRecommendationReceivedBT"
    _ANSWER = "accepted"

    def __init__(
        self,
        dl: CasePersistence,
        request: AcceptActorRecommendationReceivedEvent,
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


class RejectActorRecommendationReceivedUseCase(
    _RecommendationAnswerReceivedUseCase
):
    """The recommender received ``RejectActorRecommendation`` (CM-16-007)."""

    _TREE_NAME = "RejectActorRecommendationReceivedBT"
    _ANSWER = "declined"

    def __init__(
        self,
        dl: CasePersistence,
        request: RejectActorRecommendationReceivedEvent,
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
