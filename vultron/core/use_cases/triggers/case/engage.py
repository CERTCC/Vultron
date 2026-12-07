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

import json
import logging
from typing import Any, cast

import py_trees.behaviour

from vultron.core.behaviors.case.engage_defer_trigger_tree import (
    engage_case_trigger_bt,
)
from vultron.core.behaviors.narrative_log import log_case_engagement
from vultron.core.behaviors.trigger_lookups import (
    RecordExecutingActorRMStateNode,
)
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase
from vultron.core.use_cases.triggers.requests import EngageCaseTriggerRequest
from vultron.errors import VultronWiringError

logger = logging.getLogger(__name__)


class SvcEngageCaseUseCase(SvcActivityTriggerBase):
    """Engage a case (RM → ACCEPTED).

    Checks that the actor may move to ACCEPTED, then sends a
    Join(VulnerabilityCase) activity to the CASE_MANAGER via SenderSideBT
    (PCR-08-001).  The actor's replica takes the recorded move from the ledger
    (RSH-08-003, CLP-07-013).
    """

    def _prepare(self) -> None:
        request = cast(EngageCaseTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._case_id = request.case_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        # The RM state the actor starts from, read before the tree moves it,
        # so the narrative log reports the actual transition rather than only
        # the target state (SL-04-006).
        return [
            *self._case_trigger_lookups(),
            self._seeded_with_case(
                RecordExecutingActorRMStateNode(self._result_out)
            ),
        ]

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        def _build_activities(case_manager_id: str) -> list[str]:
            activity_id, activity_dict = self._factory.engage_case(
                case_id=self._case_id,
                actor=self._actor_id,
                to=[case_manager_id],
                at=self._at,
            )
            self._captured["activity"] = json.loads(activity_dict)
            return [activity_id]

        return engage_case_trigger_bt(
            case_id=self._case_id,
            actor_id=self._actor_id,
            activity_builder=_build_activities,
            result_out=self._result_out,
        )

    def _extra_execute_kwargs(self) -> dict[str, Any]:
        return {"case_id": self._case_id}

    def _rm_before(self) -> RM:
        """The RM state the lookup recorded before the move.

        Raises:
            VultronWiringError: The run succeeded without the lookup
                recording one; the tree is miswired.
        """
        state = self._result_out.get(
            RecordExecutingActorRMStateNode.RESULT_KEY
        )
        if not isinstance(state, RM):
            raise VultronWiringError(
                f"{type(self).__name__}: the tree recorded no RM state"
                " before the move"
            )
        return state

    def _handle_result(self) -> None:
        # The engagement the actor sent; an actor already at ACCEPTED sends a
        # confirmation, and the narrative line claims no transition for it
        # (SL-04-006, SL-04-007).
        log_case_engagement(
            logger,
            self._actor_id,
            self._case_id,
            self._rm_before(),
            RM.ACCEPTED,
        )
