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

"""Withdraw-embargo trigger use case (EP-09-013).

A signatory leaves the embargo in force by sending ``Leave(EmbargoEvent)``
to the CASE_MANAGER (MSM-07-010, PCR-08).  Withdrawing is not answering: no
Invite is named or resolved, so a signatory made by seeding or by joining,
which holds no ``Invite(EmbargoEvent)``, can withdraw too.  The accept and
reject triggers never withdraw (EP-09-012).

The trigger reads no store before its tree runs (BT-25-009): the tree's
lookup (``FindEmbargoToWithdrawNode``) finds the embargo in force and
refuses an actor that cannot leave it.
"""

import logging
from typing import ClassVar

import py_trees.behaviour

from vultron.core.behaviors.embargo.trigger_lookups import (
    FindEmbargoToWithdrawNode,
    FoundEmbargoWithdrawal,
    found_embargo_target,
)
from vultron.core.behaviors.embargo.trigger_tree import (
    withdraw_embargo_trigger_bt,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.use_cases.triggers._base import SvcFoundEmbargoTriggerBase

logger = logging.getLogger(__name__)


class SvcWithdrawEmbargoUseCase(SvcFoundEmbargoTriggerBase):
    _assertion_semantic_type: ClassVar[str] = (
        MessageSemantics.WITHDRAW_FROM_EMBARGO_ON_CASE.value
    )

    def _target_lookup(self) -> py_trees.behaviour.Behaviour:
        # The case's active embargo, never an Invite (EP-09-013); refused
        # with the reason when there is none, the actor's row for it is not
        # AGREED, or the actor is the case owner.
        return FindEmbargoToWithdrawNode(self._result_out)

    @property
    def _embargo_id(self) -> str:
        """The embargo in force the lookup found."""
        return found_embargo_target(
            self._result_out, FoundEmbargoWithdrawal
        ).embargo_id

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        def _build_activity(to: list[str] | None) -> tuple[str, str]:
            return self._captured_activity(
                self._factory.withdraw_from_embargo(
                    embargo_id=self._embargo_id,
                    case_id=self._case_id,
                    actor=self._actor_id,
                    to=to,
                    at=self._at,
                )
            )

        return withdraw_embargo_trigger_bt(
            case_id=self._case_id,
            result_out=self._result_out,
            activity_builder=_build_activity,
            actor_config=self._actor_config,
        )

    def _log_lifecycle_result(self) -> None:
        lr = self._lifecycle_result
        logger.info(
            "Actor '%s' withdrew from embargo '%s' on case '%s'"
            " (%d consent row change(s); EM unchanged at %s)",
            self._actor_id,
            self._embargo_id,
            self._case_id,
            len(lr.participant_changes),
            lr.em_after,
        )
