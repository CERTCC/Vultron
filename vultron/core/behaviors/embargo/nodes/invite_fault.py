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

"""The ``Create(ProcessingFault)`` that answers an embargo activity not understood.

A well-formed activity that breaks a protocol rule is received but not
understood, and is answered with ``Create(ProcessingFault)`` (MSM-05-001):
an ``Invite(EmbargoEvent)`` that names no embargo, or not exactly one ``to``
recipient (EP-09-026, :class:`EmitEmbargoInviteFaultNode`), and an
``Accept(Invite(EmbargoEvent))`` naming an embargo the case's register never
held (MSM-07-039, :class:`EmitEmbargoAcceptFaultNode`).  The fault id
derives from the received activity and the failure class, so a redelivery
emits nothing new (ID-04-004).  A fault is never ledgered (ASK-07-008).
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.emit_capable import EmitCapable
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)

__all__ = [
    "EmitEmbargoAcceptFaultNode",
    "EmitEmbargoInviteFaultNode",
    "EmitReceivedEmbargoFaultNode",
]


class EmitReceivedEmbargoFaultNode(DataLayerActionWithPorts, EmitCapable):
    """Answer the received activity's sender with ``Create(ProcessingFault)``.

    Reads the received activity from ``/activity``; the fault goes to its
    ``actor``, as the executing actor's own act.  Without a trigger-activity
    port nothing can be built: the WARNING says so and the node succeeds, so
    the refusal stands without its fault.  An event naming no id or sender
    has no one to answer and is logged the same way.  Subclasses name what
    they answer in :attr:`_ANSWERS`, for the log.  The case the fault names
    as its context is read from ``/case_id`` when one is seeded
    (BTND-01-008); a malformed activity may name none.
    """

    _ANSWERS = "activity"

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID),
        "activity": PortInformation(data_type=object, required=False),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {**act_key_remappings(CASE_ID), "activity": "/activity"}

    def __init__(
        self,
        failure_class: str,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._failure_class = failure_class
        self._case_id: str | None = None
        self._activity: object | None = None

    def initialise(self) -> None:
        super().initialise()
        self._case_id = optional_act_value(self, CASE_ID, str)
        self._activity = self._try_get_input("activity")

    def update(self) -> Status:
        failed_id = getattr(self._activity, "activity_id", None)
        sender_id = getattr(self._activity, "actor_id", None)
        if self.trigger_activity_factory is None or self.actor_id is None:
            self.feedback_message = (
                f"trigger_activity unavailable — ProcessingFault not emitted"
                f" for {self._ANSWERS} '{failed_id}'"
            )
        elif not failed_id or not sender_id:
            self.feedback_message = (
                f"the received {self._ANSWERS} names no id or sender —"
                " ProcessingFault not emitted"
            )
        else:
            self.trigger_activity_factory.emit_processing_fault(
                actor=self.actor_id,
                failed_activity_id=failed_id,
                failure_class=self._failure_class,
                to=[sender_id],
                case_id=self._case_id,
                at=self._require_act_instant(),
            )
            self.logger.info(
                "%s: emitted ProcessingFault/%s to '%s' for %s '%s'",
                self.name,
                self._failure_class.rsplit("/", 1)[-1],
                sender_id,
                self._ANSWERS,
                failed_id,
            )
            return Status.SUCCESS
        self.logger.warning("%s: %s", self.name, self.feedback_message)
        return Status.SUCCESS


class EmitEmbargoInviteFaultNode(EmitReceivedEmbargoFaultNode):
    """Answer a malformed ``Invite(EmbargoEvent)`` with a fault (EP-09-026)."""

    _ANSWERS = "Invite"


class EmitEmbargoAcceptFaultNode(EmitReceivedEmbargoFaultNode):
    """Answer an ``Accept`` of an embargo never held with a fault (MSM-07-039).

    The Accept names terms the case's register never held, so it is not
    understood rather than declined: the sender's view of the case is wrong
    (MSM-05-001).  No refusal notice goes with it, and nothing is ledgered
    (ASK-07-008).
    """

    _ANSWERS = "Accept"
