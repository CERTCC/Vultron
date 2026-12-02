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

"""The refusal notice that answers a sender-guard refusal (CLP-05-010).

The factory wraps every sender guard it composes in a refusal stage ahead of
intake whose one effect is :func:`standing_refusal_notice` (CLP-10-085).  The
notice goes only to a sender that holds a participant record in the case and
has not left it; every other sender is answered with silence, so the
CASE_MANAGER cannot be used to probe which cases exist (CLP-05-006,
HP-01-006, CM-23-018).

Split from :mod:`~vultron.core.behaviors.case.nodes.refusal_notice`, whose
:class:`~vultron.core.behaviors.case.nodes.refusal_notice.EmitRefusalNoticeNode`
builds and queues the notice (BTND-07-004).
"""

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.case.nodes.refusal_notice import (
    EmitRefusalNoticeNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.events.base import VultronEvent
from vultron.core.participants.recipients import (
    closure_recorded,
    listed_participant_record,
)
from vultron.errors import INTERNAL_FAULTS, VultronError, VultronWiringError

__all__ = ["EmitStandingRefusalNoticeNode", "standing_refusal_notice"]


class EmitStandingRefusalNoticeNode(EmitRefusalNoticeNode):
    """The refusal notice for a sender-guard refusal, to a participant only.

    The sender guard refuses a sender that lacks the standing an activity
    needs.  A sender with a participant record in the case (an inert
    invitee, a removed participant or a former Owner among them) is told
    why, so its pending request does not wait for a timeout (CLP-05-006,
    CLP-06-004, ADR-0141).  The notice reveals nothing to it: it is in the
    case already.  Any other sender is answered with silence: a notice
    would confirm to an outsider that the case exists and that this
    CASE_MANAGER handles it (HP-01-006).  So is a participant whose closure
    the case records: it has left, and is sent nothing further (CM-23-018).

    The case is read from ``/case_id``, which the factory seeds with the
    case the sender guard judged (BTND-01-006).  A case this store does not
    hold lists no participant, so its sender is not answered either.  The
    record is read with
    :func:`~vultron.core.participants.recipients.listed_participant_record`,
    the lookup behind the entitlement checks, so the notice goes to exactly
    the senders whose record the guard could read.

    Subclasses :class:`EmitRefusalNoticeNode`; only ``update`` is
    overridden (BTND-07-005, BTND-07-009).
    """

    def update(self) -> Status:
        """Queue the notice when the sender is owed it; else no answer."""
        event = self._event
        if not isinstance(event, VultronEvent):
            return super().update()
        try:
            owed = self._owed_notice(event.actor_id)
        except INTERNAL_FAULTS:
            raise  # our own fault, never a refusal (BTND-09-004)
        except VultronError as exc:
            # The guard's refusal stands; a notice that cannot be decided is
            # a failed refusal effect, which the stage logs at WARNING and
            # never lets replace the refusal (CLP-10-022).
            self.feedback_message = (
                f"{self.name}: cannot tell whether '{event.actor_id}' is owed"
                f" a refusal notice: {exc}"
            )
            self.logger.exception("%s", self.feedback_message)
            return Status.FAILURE
        if not owed:
            self.logger.debug(
                "Sender '%s' of refused activity '%s' is not a participant"
                " of case '%s' that has not left it; no refusal notice"
                " (CLP-05-006, CM-23-018)",
                event.actor_id,
                event.activity_id,
                self._case_id,
            )
            return Status.SUCCESS
        return super().update()

    def _owed_notice(self, sender_id: str) -> bool:
        """True when *sender_id* holds a record in the case and has not left.

        Raises:
            VultronWiringError: The node has no DataLayer to read the case
                from (ARCH-15-001); a refusal arm raises rather than answer.
        """
        if self.datalayer is None:
            raise VultronWiringError(
                f"{self.name}: no DataLayer to read case"
                f" '{self._case_id}' from (ARCH-15-001)"
            )
        if self._case_id is None:
            return False
        case = self.datalayer.read(self._case_id)
        if not isinstance(case, VulnerabilityCase):
            return False
        listed = listed_participant_record(case, self.datalayer, sender_id)
        return listed is not None and not closure_recorded(
            case, self.datalayer, sender_id
        )


def standing_refusal_notice() -> py_trees.behaviour.Behaviour:
    """The refusal notice the factory puts behind a sender guard.

    The node reads its case from ``/case_id``; the factory seeds it with the
    case the sender guard judged, or leaves it to the run for a tree that
    names its case only at run time (BTND-01-006, BTND-01-008).
    """
    return EmitStandingRefusalNoticeNode(name="EmitStandingRefusalNotice")
