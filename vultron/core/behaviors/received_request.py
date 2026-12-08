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

"""The received activity a run carries out or follows, read from the blackboard.

A delegated emit in a received tree names the activity the CASE_MANAGER
received in ``inReplyTo`` (CM-24-020).  That activity is the ``activity`` run
key ``BTBridge`` places on every received run (BT-05-003), so a node reads it
from there instead of taking a per-act constructor parameter (BTND-01-009).
:class:`ReceivedRequestInputMixin` is the one reader.

Every act names its immediate cause in ``inReplyTo``: if B is caused by A,
B names A (RF-08-005, CM-24-023, ADR-0204).  A node that does not build its
cause itself reads it here
(:meth:`ReceivedRequestInputMixin._followed_act_id`): the act an earlier
node of the run declared it committed for the nodes after it
(:mod:`vultron.core.behaviors.run_cause`), else the received activity.
"""

from typing import Any

from py_trees.ports import PortInformation

from vultron.core.behaviors.run_cause import declared_cause
from vultron.errors import VultronWiringError


def require_received_activity_id(
    received: object, node_name: str, what: str
) -> str:
    """The id of the activity the *received* event carries.

    Every received event carries its activity's id, so a missing one is a
    wiring fault, never a sender's doing.  *what* names the activity in the
    message, as in "the Announce of case '<id>'".

    Raises:
        VultronWiringError: *received* names no activity id.
    """
    activity_id = getattr(received, "activity_id", None)
    if not isinstance(activity_id, str) or not activity_id:
        raise VultronWiringError(
            f"{node_name}: {what} names no activity to hold"
        )
    return activity_id


class ReceivedRequestInputMixin:
    """Read the received activity's id and sender from the ``/activity`` run key.

    The id is the request a delegated emit carries out (CM-24-020).  Mix it
    in before the node's ports base.  It adds an optional ``activity`` input
    port remapped to ``/activity`` and reads it in :meth:`initialise`.
    Outside a received run the port is empty and both readers return
    ``None``; the delegated-authorship helper then refuses a distinct asker
    with no request (CM-24-022).

    An act a commit causes names :meth:`_followed_act_id` instead
    (CM-24-023): its immediate cause (RF-08-005).
    """

    # Annotation only: binding a value here would make every class that mixes
    # this in look like it had declared its ports (py_trees' abstract check).
    INPUT_PORTS: dict[str, PortInformation]
    #: The received event, read in ``initialise()``; ``None`` before.
    _received: object | None = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        # As in ``RecordedOfferAnswerInputMixin``: add the port to whatever
        # ``INPUT_PORTS`` the class ends up with, before the ports base
        # validates them.
        cls.INPUT_PORTS = {
            **cls.INPUT_PORTS,
            "activity": PortInformation(data_type=object, required=False),
        }
        super().__init_subclass__(**kwargs)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        remappings = dict(super()._domain_port_remappings())  # type: ignore[misc]
        remappings["activity"] = "/activity"
        return remappings

    def initialise(self) -> None:
        super().initialise()  # type: ignore[misc]
        self._received = self._try_get_input("activity")  # type: ignore[attr-defined]

    def _received_request_id(self) -> str | None:
        """The id of the received activity, or ``None`` outside a received run."""
        value = getattr(self._received, "activity_id", None)
        return value if isinstance(value, str) and value else None

    def _require_received_request_id(self) -> str:
        """The id of the received activity, for a node that answers it.

        A response names the activity it answers (RF-08-001), so a node that
        builds one runs only in a received run.

        Raises:
            VultronWiringError: the run put no received activity on the
                blackboard.
        """
        received_id = self._received_request_id()
        if received_id is None:
            raise VultronWiringError(
                f"{getattr(self, 'name', type(self).__name__)}: no received"
                " activity on the blackboard for the response to name in"
                " inReplyTo (RF-08-001)"
            )
        return received_id

    def _followed_act_id(self) -> str | None:
        """The act that caused this node's act, its immediate cause (RF-08-005).

        The act an earlier node of the run declared it committed for the
        nodes after it (:func:`~vultron.core.behaviors.run_cause.declare_cause`),
        read when called, since the declaration comes during the run; else
        the received activity; else ``None``, and the act starts a thread
        (RF-08-006).
        """
        actor_id = getattr(self, "actor_id", None)
        declared = (
            declared_cause(actor_id) if isinstance(actor_id, str) else None
        )
        return (
            declared if declared is not None else self._received_request_id()
        )

    def _received_sender_id(self) -> str | None:
        """The received activity's sender, or ``None`` outside a received run."""
        value = getattr(self._received, "actor_id", None)
        return value if isinstance(value, str) and value else None


__all__ = ["ReceivedRequestInputMixin", "require_received_activity_id"]
