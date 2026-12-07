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


"""Use case for the CASE_MANAGER's offer of a participant role.

No HTTP framework imports permitted here.
"""

import json
import logging
from datetime import datetime

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.bridge.act_instant import open_act
from vultron.core.behaviors.sender.send_tree import sender_side_bt
from vultron.core.behaviors.trigger_lookups import (
    RequireCaseManagerNode,
    RequireTriggerCaseNode,
    with_trigger_lookups,
)
from vultron.core.models.use_case_result import RoleOfferResult
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.clock import ClockPort
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.core.use_cases.triggers._base.bt import (
    raise_for_failed_trigger_run,
)
from vultron.core.use_cases.triggers.requests import (
    OfferCaseParticipantRoleTriggerRequest,
)

logger = logging.getLogger(__name__)


class SvcOfferCaseParticipantRoleUseCase:
    """The Case Owner offers a CVDRole to a target Actor (ADR-0039, CM-33-001).

    Builds ``Offer(CaseParticipantRole)[context=VulnerabilityCase]``
    from the requesting actor, addressed to the case's CASE_MANAGER only, and
    queues it in the requesting actor's outbox through the SenderSideBT
    (PCR-08-001).  The CASE_MANAGER checks the Offer, records it and forwards
    it to the target (CM-33-002, CM-33-003); the target never receives the
    Case Owner's own Offer (CM-33-001).  The ``trigger_activity`` adapter's
    ``offer_case_participant_role`` method handles wire construction and
    persistence.  It is not a ``SvcBTTriggerBase`` subclass, so its result
    carries no ``emitting_actor_id`` (ADR-0110).

    Raises ``VultronNotFoundError`` before anything is built when the case is
    not held.  A held case that names no CASE_MANAGER (PCR-08-011) fails as
    an internal error: a case always has one (CM-02-014), so its absence is
    this actor's own fault, never a direct send to the target (CM-24-014).
    Both are found by lookup nodes at the front of its one tree, ahead of
    the send (BT-25-009).

    See SE-08-003, ADR-0039.
    """

    def __init__(
        self,
        dl: CaseOutboxPersistence,
        request: OfferCaseParticipantRoleTriggerRequest,
        trigger_activity: TriggerActivityPort | None = None,
        *,
        clock: ClockPort,
    ) -> None:
        self._dl = dl
        self._request = request
        self._trigger_activity = trigger_activity
        # The act clock, read once by execute() after it takes the tree lock
        # (ADR-0176).
        self._clock = clock

    def execute(self) -> RoleOfferResult:
        """Run the trigger as one act: lock, read the clock once, then run."""
        with open_act(self._clock) as at:
            return self._execute_act(at)

    def _execute_act(self, at: datetime) -> RoleOfferResult:
        if self._trigger_activity is None:
            raise RuntimeError(
                "SvcOfferCaseParticipantRoleUseCase requires a TriggerActivityPort"
            )
        # Kept on the use case, not in a local: only the builder the tree
        # runs calls the port, and the trigger store scan follows it there
        # (BT-25-009).
        self._factory: TriggerActivityPort = self._trigger_activity
        req = self._request
        case_id = req.case_id
        built: dict[str, str] = {}
        result_out: dict[str, object] = {}

        def _build_offer(case_manager_id: str) -> list[str]:
            activity_id, activity_dict = (
                self._factory.offer_case_participant_role(
                    case_id=case_id,
                    role=req.role,
                    target_actor_id=req.target_actor_id,
                    actor=req.actor_id,
                    to=[case_manager_id],
                    at=at,
                )
            )
            built.update(
                activity_id=activity_id,
                activity=activity_dict,
                case_manager_id=case_manager_id,
            )
            return [activity_id]

        # The case, then its CASE_MANAGER, found in the tree (BT-25-009):
        # the Offer goes to the CASE_MANAGER or nowhere (CM-33-001,
        # PCR-08-011).  The driving adapter promoted the case reference to
        # the case's full id (ADR-0032).
        tree = with_trigger_lookups(
            sender_side_bt(case_id=case_id, activity_builder=_build_offer),
            [
                with_act_keys(lookup, {CASE_ID: case_id})
                for lookup in (
                    RequireTriggerCaseNode(result_out),
                    RequireCaseManagerNode(result_out),
                )
            ],
        )
        result = BTBridge(
            datalayer=self._dl, trigger_activity=self._factory
        ).execute_with_setup(tree, actor_id=req.actor_id, at=at)
        raise_for_failed_trigger_run(
            "SvcOfferCaseParticipantRoleUseCase", tree, result, result_out
        )
        activity_id, activity_dict = built["activity_id"], built["activity"]
        logger.info(
            "SvcOfferCaseParticipantRoleUseCase: queued Offer(CaseParticipantRole)"
            " '%s' for case '%s' role '%s' → actor '%s', sent to the"
            " CASE_MANAGER '%s'",
            activity_id,
            case_id,
            req.role,
            req.target_actor_id,
            built["case_manager_id"],
        )
        return RoleOfferResult(
            activity_id=activity_id,
            activity=json.loads(activity_dict),
        )
