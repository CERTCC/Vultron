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

import logging
from typing import Any, cast

import py_trees.behaviour

from vultron.core.behaviors.case.add_participant_status_trigger_tree import (
    add_participant_status_trigger_bt,
)
from vultron.core.models.use_case_result import StatusResult
from vultron.core.use_cases.triggers._base import SvcBTTriggerBase
from vultron.core.use_cases.triggers.requests import (
    AddParticipantStatusTriggerRequest,
)

logger = logging.getLogger(__name__)


class SvcAddParticipantStatusUseCase(SvcBTTriggerBase[StatusResult]):
    """Self-report actor RM/VF/D/PXA state to the Case Manager.

    Delegates validating and storing the ParticipantStatus snapshot to
    :class:`~vultron.core.behaviors.case.nodes.participant\
.CreateParticipantStatusNode` via BTBridge (BT-15-001), then emits an
    ``Add(ParticipantStatus, target=<participant>/statuses)`` activity addressed
    to the Case Manager (DEMOMA-07-001).  The snapshot is not appended to the
    actor's record: the CASE_MANAGER appends it, and the actor's replica
    copies that from the ledger (RSH-08-003, CM-23-016).

    BT-15-001 audit: ``ParticipantStatus`` writes with explicit
    ``rm_state``/``vf_state``/``d_state`` are protocol-significant behavior
    and are performed inside the BT, not directly in ``execute()``.
    """

    def _prepare(self) -> None:
        request = cast(AddParticipantStatusTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._case_id = request.case_id
        self._rm_state = request.rm_state
        self._vf_state = request.vf_state
        self._d_state = request.d_state
        self._pxa_state = request.pxa_state
        self._follows = (
            [request.follows_status_id] if request.follows_status_id else None
        )
        self._tracking_ids = request.tracking_ids

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return self._case_trigger_lookups()

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        def _build_activities(case_manager_id: str) -> list[str]:
            status_id = self._result_out.get("status_id")
            participant_id = self._result_out.get("participant_id")
            if not isinstance(status_id, str) or not isinstance(
                participant_id, str
            ):
                raise RuntimeError(  # noqa: TRY004  # ruff-baseline #3353
                    "CreateParticipantStatusNode did not populate result_out"
                    " before activity_builder was called"
                )
            activity_id = self._factory.add_participant_status_to_participant(
                status_id=status_id,
                participant_id=participant_id,
                actor=self._actor_id,
                to=[case_manager_id],
                at=self._at,
            )
            self._result_out["activity_id"] = activity_id
            return [activity_id]

        return add_participant_status_trigger_bt(
            case_id=self._case_id,
            actor_id=self._actor_id,
            rm_state=self._rm_state,
            vf_state=self._vf_state,
            d_state=self._d_state,
            pxa_state=self._pxa_state,
            result_out=self._result_out,
            activity_builder=_build_activities,
            follows=self._follows,
            tracking_ids=self._tracking_ids,
        )

    def _extra_execute_kwargs(self) -> dict[str, Any]:
        return {"case_id": self._case_id}

    def _handle_result(self) -> None:
        logger.info(
            "Actor '%s' reported status in case '%s'",
            self._actor_id,
            self._case_id,
        )

    def _build_result(self) -> StatusResult:
        """The ids of the ``Add(ParticipantStatus)`` activity and the record."""
        return StatusResult(
            activity_id=self._output_id("activity_id"),
            status_id=self._output_id("status_id"),
        )
