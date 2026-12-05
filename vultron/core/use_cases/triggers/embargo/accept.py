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

"""Embargo accept trigger use case.

A participant's accept is ``Accept(Invite(EmbargoEvent))``, its own consent.
The case owner's accept is its decision for the case,
``Update(EmbargoEvent{status: ACTIVE})``, which activates the proposal
(ADR-0180).  An owner whose row for the proposal reads ``DECLINED`` sends
the ``Accept(Invite(EmbargoEvent))`` instead: the CASE_MANAGER refuses its
activation until it has accepted (MSM-07-037), so its first accept changes
its answer and a later one activates.  The owner's own store decides which:
an owner that is the CASE_MANAGER holds the Accept at once, and any other
owner holds it once its replica copies the CASE_MANAGER's entry.  An accept
before then sends the Accept again, a repeat that changes nothing
(CM-13-005).

The trigger reads no store before its tree runs (BT-25-009).  The tree's
lookup (``FindEmbargoAcceptTargetNode``) finds the Invite the accept answers
and which act it is, and the tree forks on that act when it ticks
(``fork_on_embargo_act``).
"""

import logging
from typing import ClassVar

import py_trees.behaviour

from vultron.core.behaviors.embargo.nodes import (
    EMBARGO_ACTIVATION_SEMANTIC_TYPE,
)
from vultron.core.behaviors.embargo.trigger_lookups import (
    FindEmbargoAcceptTargetNode,
    FoundEmbargoAnswer,
    fork_on_embargo_act,
    found_embargo_target,
)
from vultron.core.behaviors.embargo.trigger_tree import (
    accept_embargo_trigger_bt,
    activate_embargo_trigger_bt,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.use_cases.triggers._base import SvcFoundEmbargoTriggerBase

logger = logging.getLogger(__name__)


class SvcAcceptEmbargoUseCase(SvcFoundEmbargoTriggerBase):
    _assertion_semantic_type: ClassVar[str] = (
        MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE.value
    )

    def _target_lookup(self) -> py_trees.behaviour.Behaviour:
        # An open proposal, or — when named — the actor's received Invite
        # for the embargo in force (EP-09-012).
        return self._answering_requested_proposal(
            FindEmbargoAcceptTargetNode(self._result_out)
        )

    @property
    def _answer(self) -> FoundEmbargoAnswer:
        return found_embargo_target(self._result_out, FoundEmbargoAnswer)

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        def _build_accept(to: list[str] | None) -> tuple[str, str]:
            answer = self._answer
            return self._captured_activity(
                self._factory.accept_embargo(
                    proposal_id=answer.invite_id,
                    case_id=self._case_id,
                    actor=self._actor_id,
                    to=to,
                    at=self._at,
                )
            )

        def _build_activation(to: list[str] | None) -> tuple[str, str]:
            answer = self._answer
            return self._captured_activity(
                self._factory.activate_embargo(
                    embargo_id=answer.embargo_id,
                    proposal_id=answer.invite_id,
                    case_id=self._case_id,
                    actor=self._actor_id,
                    to=to,
                    at=self._at,
                )
            )

        # The owner's activation, or any other accept (a declined owner's
        # included): one tree, forked on the act the lookup found.
        return fork_on_embargo_act(
            "AcceptOrActivateEmbargo",
            self._result_out,
            EMBARGO_ACTIVATION_SEMANTIC_TYPE,
            when_asserted=activate_embargo_trigger_bt(
                case_id=self._case_id,
                result_out=self._result_out,
                activity_builder=_build_activation,
                actor_config=self._actor_config,
            ),
            otherwise=accept_embargo_trigger_bt(
                case_id=self._case_id,
                result_out=self._result_out,
                activity_builder=_build_accept,
                actor_config=self._actor_config,
            ),
        )

    def _log_lifecycle_result(self) -> None:
        lr = self._lifecycle_result
        answer = self._answer
        activates = answer.asserted_type == EMBARGO_ACTIVATION_SEMANTIC_TYPE
        if activates and lr.em_after != lr.em_before:
            logger.info(
                "Actor '%s' accepted embargo proposal '%s'; activated embargo"
                " '%s' on case '%s' (EM %s → %s)",
                self._actor_id,
                answer.invite_id,
                answer.embargo_id,
                self._case_id,
                lr.em_before,
                lr.em_after,
            )
        else:
            logger.info(
                "Actor '%s' accepted embargo proposal '%s'; recorded"
                " participant consent for embargo '%s' on case '%s'"
                " (EM unchanged at %s)",
                self._actor_id,
                answer.invite_id,
                answer.embargo_id,
                self._case_id,
                lr.em_after,
            )
