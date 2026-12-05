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

"""Embargo rejection trigger use case.

A participant's rejection is ``Reject(Invite(EmbargoEvent))``, its own
consent.  The case owner's rejection is its decision for the case,
``Update(EmbargoEvent{status: REJECTED})``, which rejects the proposal and writes
no consent (ADR-0122).  A CASE_MANAGER that is not the owner builds no
``Reject``: a CASE_MANAGER-sent ``Reject(Invite(EmbargoEvent))`` is its
abandonment of the proposal (EMB-16-001), so it records its own consent as
its ``Update(EmbargoConsent)`` of the row, and the response reports that
``Update`` as its activity (MSM-07-017, TRIG-04-001).

The trigger reads no store before its tree runs (BT-25-009).  The tree's
lookup (``FindEmbargoRejectTargetNode``) finds the Invite the rejection
answers and whether the actor is the case owner, and the tree forks on that
act when it ticks (``fork_on_embargo_act``).
"""

import logging
from typing import ClassVar

import py_trees.behaviour

from vultron.core.behaviors.embargo.nodes import (
    EMBARGO_PROPOSAL_REJECTION_SEMANTIC_TYPE,
)
from vultron.core.behaviors.embargo.trigger_lookups import (
    FindEmbargoRejectTargetNode,
    FoundEmbargoAnswer,
    fork_on_embargo_act,
    found_embargo_target,
)
from vultron.core.behaviors.embargo.trigger_tree import (
    reject_embargo_proposal_trigger_bt,
    reject_embargo_trigger_bt,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.use_cases.triggers._base import SvcFoundEmbargoTriggerBase

logger = logging.getLogger(__name__)


class SvcRejectEmbargoUseCase(SvcFoundEmbargoTriggerBase):
    _assertion_semantic_type: ClassVar[str] = (
        MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE.value
    )

    def _target_lookup(self) -> py_trees.behaviour.Behaviour:
        # An open proposal, or — when named — the actor's received Invite
        # for the embargo in force (EP-09-012).
        return self._answering_requested_proposal(
            FindEmbargoRejectTargetNode(self._result_out)
        )

    @property
    def _answer(self) -> FoundEmbargoAnswer:
        return found_embargo_target(self._result_out, FoundEmbargoAnswer)

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        def _build_rejection(to: list[str] | None) -> tuple[str, str]:
            answer = self._answer
            return self._captured_activity(
                self._factory.reject_embargo_proposal(
                    embargo_id=answer.embargo_id,
                    proposal_id=answer.invite_id,
                    case_id=self._case_id,
                    actor=self._actor_id,
                    to=to,
                    at=self._at,
                )
            )

        def _build_reject(to: list[str] | None) -> tuple[str, str]:
            # A participant's deliberate answer uses a fresh id so a second
            # Reject after a changed-answer Accept reaches the CASE_MANAGER
            # as a new activity (CM-18-003, IE-10-001).
            return self._captured_activity(
                self._factory.reject_embargo(
                    proposal_id=self._answer.invite_id,
                    case_id=self._case_id,
                    actor=self._actor_id,
                    to=to,
                    derived_id=False,
                    at=self._at,
                )
            )

        # The owner's rejection of the proposal, or a participant's Reject:
        # one tree, forked on the act the lookup found.
        return fork_on_embargo_act(
            "RejectEmbargoOrProposal",
            self._result_out,
            EMBARGO_PROPOSAL_REJECTION_SEMANTIC_TYPE,
            when_asserted=reject_embargo_proposal_trigger_bt(
                case_id=self._case_id,
                result_out=self._result_out,
                activity_builder=_build_rejection,
                actor_config=self._actor_config,
            ),
            # A participant sends its Reject(Invite); a non-owner
            # CASE_MANAGER instead commits its Update(EmbargoConsent) of the
            # row, which the tree writes to the response (MSM-07-017,
            # TRIG-04-001).
            otherwise=reject_embargo_trigger_bt(
                case_id=self._case_id,
                result_out=self._result_out,
                activity_builder=_build_reject,
                own_consent_out=self._captured,
                actor_config=self._actor_config,
            ),
        )

    def _log_lifecycle_result(self) -> None:
        lr = self._lifecycle_result
        answer = self._answer
        owner_rejects = (
            answer.asserted_type == EMBARGO_PROPOSAL_REJECTION_SEMANTIC_TYPE
        )
        if owner_rejects and lr.em_after != lr.em_before:
            logger.info(
                "Actor '%s' rejected embargo proposal '%s' on case '%s'"
                " (EM %s → %s)",
                self._actor_id,
                answer.invite_id,
                self._case_id,
                lr.em_before,
                lr.em_after,
            )
        else:
            logger.info(
                "Actor '%s' rejected embargo proposal '%s'; recorded"
                " participant consent for embargo '%s' on case '%s'"
                " (EM unchanged at %s)",
                self._actor_id,
                answer.invite_id,
                answer.embargo_id,
                self._case_id,
                lr.em_after,
            )
