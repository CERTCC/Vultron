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

"""The base of the embargo triggers whose target only the store knows.

:class:`SvcFoundEmbargoTriggerBase` is the frame of the accept, reject,
withdraw and terminate triggers: what each acts on, and which act it is, is
found by a lookup node at the front of its one tree (BT-25-009), never read
before the run.
"""

import json
from abc import abstractmethod

import py_trees

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import PROPOSAL_ID
from vultron.core.behaviors.embargo.trigger_lookups import (
    EmbargoTriggerRepeatIsPendingNode,
    FoundEmbargoTarget,
    found_embargo_target,
)
from vultron.core.behaviors.pending_repeat import (
    PENDING_REPEAT_KEY,
    answer_if_pending,
)
from vultron.core.models.use_case_result import ActivityResult
from vultron.core.use_cases.triggers._base.embargo import (
    SvcEmbargoTriggerBase,
)
from vultron.core.use_cases.triggers.request_bodies import (
    AcceptEmbargoRequest,
    CaseTriggerRequest,
    RejectEmbargoRequest,
)
from vultron.core.use_cases.triggers.requests import TriggerRequest
from vultron.errors import VultronWiringError


class SvcFoundEmbargoTriggerBase(SvcEmbargoTriggerBase):
    """An embargo trigger whose tree finds what it acts on (BT-25-009).

    :meth:`_prepare` takes the actor and the case from the request alone,
    which the driving adapter has promoted to full ids (ADR-0032).  The
    tree's lookups find the actor, the case, and then the trigger's own
    target (:meth:`_target_lookup`), which records a
    :class:`~vultron.core.behaviors.embargo.trigger_lookups.FoundEmbargoTarget`
    in ``result_out``.  Everything that depends on the store reads it from
    there once the tree has run: the semantic type the act asserts, the
    subject a repeat would be about, and the embargo.

    A repeat of an ask still pending is answered in the tree, right after
    the lookups and ahead of the case clock decisions
    (:meth:`_with_early_answer`, SYNC-11-002), with no activity.
    """

    def _prepare(self) -> None:
        request = self._request
        if not (
            isinstance(request, TriggerRequest)
            and isinstance(request, CaseTriggerRequest)
        ):
            raise VultronWiringError(
                f"{type(self).__name__} needs a case-scoped trigger request,"
                f" not a {type(request).__name__}"
            )
        self._actor_id = request.actor_id
        self._case_id = request.case_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [
            *self._case_trigger_lookups(),
            self._seeded_with_case(self._target_lookup()),
        ]

    @abstractmethod
    def _target_lookup(self) -> py_trees.behaviour.Behaviour:
        """The lookup that finds this trigger's target, after the case."""

    def _answering_requested_proposal(
        self, node: py_trees.behaviour.Behaviour
    ) -> py_trees.behaviour.Behaviour:
        """*node* with the proposal the request names seeded for its tick.

        An accept or reject request may name the Invite it answers
        (``proposal_id``); with none, ``/proposal_id`` is left unseeded and
        the lookup answers the earliest-expiring open proposal (EP-08-002).
        The node is seeded either way with ``/case_id`` too
        (:meth:`_input_lookups`), so the tree has the same shape whether
        the request names one or not.

        Raises:
            VultronWiringError: The request is not an accept or reject.
        """
        request = self._request
        if not isinstance(
            request, (AcceptEmbargoRequest, RejectEmbargoRequest)
        ):
            raise VultronWiringError(
                f"{type(self).__name__}: only an accept or reject request"
                " names the proposal it answers"
            )
        return with_act_keys(node, {PROPOSAL_ID: request.proposal_id})

    def _with_early_answer(
        self, tree: py_trees.behaviour.Behaviour
    ) -> py_trees.behaviour.Behaviour:
        return answer_if_pending(
            "AskUnlessPendingRepeat",
            self._seeded_with_case(
                EmbargoTriggerRepeatIsPendingNode(self._result_out)
            ),
            tree,
        )

    def _suppressed_duplicate(self) -> ActivityResult | None:
        # The subject is found in the tree, which answers a repeat itself.
        return None

    @property
    def _found(self) -> FoundEmbargoTarget:
        """What the trigger's lookup found, once the tree has run it."""
        return found_embargo_target(self._result_out, FoundEmbargoTarget)

    def _asserted_semantic_type(self) -> str:
        return self._found.asserted_type

    def _assertion_subject(self) -> str | None:
        return self._found.subject_id

    def _captured_activity(self, built: tuple[str, str]) -> tuple[str, str]:
        """*built*, an ``(id, body)`` pair, with its body captured.

        For each activity builder the tree calls: the response reports the
        activity it built (TRIG-04-001).
        """
        self._captured["activity"] = json.loads(built[1])
        return built

    def _handle_result(self) -> None:
        if self._result_out.get(PENDING_REPEAT_KEY) is not None:
            # Answered as a repeat still pending: nothing sent or committed.
            return
        super()._handle_result()
