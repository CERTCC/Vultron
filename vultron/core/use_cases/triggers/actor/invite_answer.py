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


"""Use cases for an invitee's answer to a case invitation.

No HTTP framework imports permitted here.
"""

import logging
from typing import cast

import py_trees.behaviour

from vultron.core.behaviors.case.actor_trigger_trees import (
    accept_case_invite_trigger_bt,
    reject_case_invite_trigger_bt,
)
from vultron.core.behaviors.trigger_lookups import (
    RequireExecutingActorNode,
    RequireHeldCaseInviteNode,
)
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseInviteTriggerRequest,
    RejectCaseInviteTriggerRequest,
)

logger = logging.getLogger(__name__)


def _invite_answer_lookups(
    result_out: dict[str, object],
) -> list[py_trees.behaviour.Behaviour]:
    """The invitee, then the Invite it answers (BT-25-009)."""
    return [
        RequireExecutingActorNode(result_out),
        RequireHeldCaseInviteNode(result_out),
    ]


class SvcAcceptCaseInviteUseCase(SvcActivityTriggerBase):
    """Accept a case invitation by emitting RmAcceptInviteToCaseActivity.

    The tree finds the invite the invitee holds and queues the
    Accept activity for delivery to the Case Actor.
    """

    def _prepare(self) -> None:
        request = cast(AcceptCaseInviteTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._invite_id = request.invite_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return _invite_answer_lookups(self._result_out)

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return accept_case_invite_trigger_bt(
            invite_id=self._invite_id,
            captured=self._captured,
        )

    def _handle_result(self) -> None:
        logger.info(
            "Actor '%s' accepted case invite '%s'",
            self._actor_id,
            self._invite_id,
        )


class SvcRejectCaseInviteUseCase(SvcActivityTriggerBase):
    """Reject a case invitation by emitting RmRejectInviteToCaseActivity.

    The tree finds the invite the invitee holds and queues the
    Reject activity for delivery to the Case Actor.
    """

    def _prepare(self) -> None:
        request = cast(RejectCaseInviteTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._invite_id = request.invite_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return _invite_answer_lookups(self._result_out)

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return reject_case_invite_trigger_bt(
            invite_id=self._invite_id,
            captured=self._captured,
        )

    def _handle_result(self) -> None:
        logger.info(
            "Actor '%s' rejected case invite '%s'",
            self._actor_id,
            self._invite_id,
        )
