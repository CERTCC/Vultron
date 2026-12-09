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

"""
Class-based use case for the add-note-to-case trigger behavior.

No HTTP framework imports permitted here.
"""

import json
import logging
from typing import cast

import py_trees.behaviour

from vultron.core.behaviors.note.add_note_trigger_tree import (
    add_note_to_case_trigger_bt,
    case_manager_add_note_trigger_bt,
)
from vultron.core.behaviors.trigger_role_fork import by_case_manager_role
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.pending_assertion import ASSERTED_ACTIVITY_KEY
from vultron.core.models.use_case_result import NoteResult
from vultron.core.use_cases.triggers._base import SvcBTTriggerBase
from vultron.core.use_cases.triggers.requests import (
    AddNoteToCaseTriggerRequest,
)

logger = logging.getLogger(__name__)


class SvcAddNoteToCaseUseCase(SvcBTTriggerBase[NoteResult]):
    """Add a note to a case (actor-initiated).

    Creates the note in the actor's datalayer with the case as its
    ``context`` and queues one ``Add(Note)`` in the actor's outbox for
    delivery to the CASE_MANAGER.  The ``Add`` names the case as its
    ``target`` and carries the note inline as its ``object`` (VAM-07-002,
    VAM-01-015); no
    ``Create(Note)`` is sent.  The CASE_MANAGER attaches the note and commits
    one ``add_note_to_case`` entry from it, which replicas apply.  The
    actor's own copy of the case is one of them: the trigger leaves it alone,
    and its ``notes`` gains the note only from that entry (PCR-03-002,
    PCR-03-005).

    Routing (CASE_MANAGER resolution), activity construction, and outbox
    queueing are delegated to :func:`sender_side_bt` per PCR-08-001.

    After successful activity queueing, records the ``Add(Note)`` in the
    actor's pending-assertion store under ``add_note_to_case``; the matching
    ``Add(CaseLedgerEntry)`` clears it (SYNC-11-002, SYNC-11-003).
    Unlike the add-object trigger, this one suppresses no repeat: every run
    mints a new note, so a second request is a second note, never a repeat
    of a pending assertion.

    At the case's CASE_MANAGER no ``Add(Note)`` is queued: its own handler
    would refuse a note it already holds (HP-08-006), so the note is committed
    as its own ``add_note_to_case`` entry instead, and the result's activity
    is the sealed ``Add`` that entry records.

    The return value extends the base-class ``{"activity": ...}`` dict with
    a ``"note"`` key for the created Note object.
    """

    def _prepare(self) -> None:
        request = cast(AddNoteToCaseTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._case_id = request.case_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return self._case_trigger_lookups()

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        """One tree whichever actor runs it: the role fork picks the arm.

        The CASE_MANAGER commits the note as its own entry; any other
        participant sends the ``Add(Note)`` (BT-17-001, BT-25-009).
        """
        request = cast(AddNoteToCaseTriggerRequest, self._request)

        def _build_activities(case_manager_id: str) -> list[str]:
            note_id = str(self._result_out["note_id"])
            add_id, add_body = self._factory.add_note_to_case(
                note_id=note_id,
                case_id=self._case_id,
                actor=self._actor_id,
                to=[case_manager_id],
                at=self._at,
            )
            self._captured["activity"] = json.loads(add_body)
            self._result_out[ASSERTED_ACTIVITY_KEY] = add_id
            return [add_id]

        return py_trees.composites.Sequence(
            name="AddNoteToCaseByRoleTriggerBT",
            memory=False,
            children=by_case_manager_role(
                "AddNoteToCase",
                self._case_id,
                as_case_manager=[
                    case_manager_add_note_trigger_bt(
                        case_id=self._case_id,
                        note_name=request.note_name,
                        note_content=request.note_content,
                        in_reply_to=request.in_reply_to,
                        result_out=self._result_out,
                    )
                ],
                otherwise=[
                    add_note_to_case_trigger_bt(
                        case_id=self._case_id,
                        note_name=request.note_name,
                        note_content=request.note_content,
                        in_reply_to=request.in_reply_to,
                        result_out=self._result_out,
                        activity_builder=_build_activities,
                    )
                ],
                otherwise_suffix="SendToCaseManager",
                as_one_act=False,
            ),
        )

    def _handle_result(self) -> None:
        self._captured["note"] = self._result_out.get("note_dict")
        # The CASE_MANAGER arm commits the note's entry and writes its sealed
        # Add here; the other arm sends one and writes none.
        blob = self._result_out.get("activity_blob")
        if blob is not None:
            # The CASE_MANAGER keeps no pending assertion for its own case:
            # its commit is the authoritative write (SYNC-11-004).
            self._captured["activity"] = json.loads(cast(str, blob))
        note_id = self._result_out.get("note_id", "")
        logger.info(
            "Actor '%s' added note '%s' to case '%s'",
            self._actor_id,
            note_id,
            self._case_id,
        )
        self._record_asserted_activity(
            self._case_id, MessageSemantics.ADD_NOTE_TO_CASE.value
        )

    def _build_result(self) -> NoteResult:
        """The activity body plus the note the tree minted."""
        return NoteResult(
            **self._activity_fields(), note=self._captured.get("note")
        )
