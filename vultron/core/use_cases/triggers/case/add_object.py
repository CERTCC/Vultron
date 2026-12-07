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

from vultron.core.behaviors.case.add_object_trigger_tree import (
    SEMANTICS_KEY,
    ClassifyAddedObjectNode,
    unless_pending_repeat,
)
from vultron.core.behaviors.sender.send_tree import sender_side_bt
from vultron.core.behaviors.trigger_lookups import RequireStoredObjectNode
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.pending_assertion import ASSERTED_ACTIVITY_KEY
from vultron.core.predicates.addressing import same_actor_id
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase
from vultron.core.use_cases.triggers.requests import (
    AddObjectToCaseTriggerRequest,
)
from vultron.errors import VultronWiringError

logger = logging.getLogger(__name__)


class SvcAddObjectToCaseUseCase(SvcActivityTriggerBase):
    """Add any existing AS2 object to a case (general-purpose).

    Its tree finds the actor, the case and the object by id first
    (:meth:`_input_lookups`, BT-25-009), then sends a generic
    ``Add(object)[target=VulnerabilityCase]`` activity addressed to the case's
    CASE_MANAGER alone (PCR-08-005), and queues it in the actor's outbox.
    The object must already exist; this use case does not create it.

    The last lookup classifies the ``Add`` the way a receiver would.  An
    object type no receive-side pattern routes as an addition to the case,
    or one with its own flow (``EmbargoEvent``, an actor, ``CaseStatus``),
    is refused with ``VultronValidationError`` (422) before anything acts on
    the case, so nothing is committed or queued (TRIG-10-001).  A case with
    no CASE_MANAGER fails before the outbox is written.

    After queueing, the ``Add`` is recorded in the actor's pending-assertion
    store under its semantics, the semantic type the CASE_MANAGER commits; the
    matching ``Add(CaseLedgerEntry)`` clears it (SYNC-11-002,
    SYNC-11-003).  Adding the same object to the same case again while that
    assertion is pending is answered with no activity, ahead of the case
    clock decisions (``AddIsPendingRepeatNode``, :meth:`_with_early_answer`).

    Type-specific wrappers (e.g., ``SvcAddReportToCaseUseCase``) subclass
    this and replace only :meth:`_prepare` and :meth:`_stored_object_lookup`
    (TRIG-10-002).

    Implements: TRIG-10-001.

    BT-15-001 audit: routing, ``Add`` construction and outbox queueing are
    delegated to :func:`sender_side_bt` (PCR-08-001).
    """

    def _prepare(self) -> None:
        request = cast(AddObjectToCaseTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._case_id = request.case_id
        self._object_id: str = request.object_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [
            *self._case_trigger_lookups(),
            self._stored_object_lookup(),
            ClassifyAddedObjectNode(self._result_out),
        ]

    def _stored_object_lookup(self) -> py_trees.behaviour.Behaviour:
        """The lookup that finds the object to add; a wrapper narrows it."""
        return RequireStoredObjectNode(self._result_out)

    def _with_early_answer(
        self, tree: py_trees.behaviour.Behaviour
    ) -> py_trees.behaviour.Behaviour:
        return unless_pending_repeat(tree, self._result_out)

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        def _build_activities(case_manager_id: str) -> list[str]:
            add_id, add_body = self._factory.add_object_to_case(
                actor=self._actor_id,
                object_id=self._object_id,
                case_id=self._case_id,
                to=[case_manager_id],
                at=self._at,
            )
            self._captured["activity"] = json.loads(add_body)
            # The CASE_MANAGER keeps no pending assertion for its own case:
            # its commit is the authoritative write (SYNC-11-004).
            if not same_actor_id(case_manager_id, self._actor_id):
                self._result_out[ASSERTED_ACTIVITY_KEY] = add_id
            return [add_id]

        # The Add goes to the CASE_MANAGER alone, and the tree fails before
        # anything is built or queued when the case has none (PCR-08-005).
        return sender_side_bt(
            case_id=self._case_id, activity_builder=_build_activities
        )

    def _extra_execute_kwargs(self) -> dict[str, Any]:
        return {"case_id": self._case_id}

    def _handle_result(self) -> None:
        semantics = self._result_out.get(SEMANTICS_KEY)
        if not isinstance(semantics, MessageSemantics):
            raise VultronWiringError(
                f"{type(self).__name__}: the tree recorded no classified Add;"
                " ClassifyAddedObjectNode runs among its lookups"
            )
        if self._captured.get("activity") is None:
            # A pending repeat, answered with nothing sent (SYNC-11-002).
            return
        logger.info(
            "Actor '%s' added object '%s' to case '%s'",
            self._actor_id,
            self._object_id,
            self._case_id,
        )
        self._record_asserted_activity(
            self._case_id, semantics.value, subject_id=self._object_id
        )
