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

"""The CASE_MANAGER's ``Announce`` of an act it admitted (ADR-0199).

An admitted act reaches the participants by the ledger fan-out.  An actor the
act concerns that the fan-out does not reach receives
``Announce(<the admitted act>)`` from the CASE_MANAGER instead: a removed or
reinstated participant (CM-31-044).  :class:`EmitAnnounceAdmittedActNode` is
the one emit every such notice uses; a use names its recipients by overriding
:meth:`~EmitAnnounceAdmittedActNode._recipients`.  The ADR-0203 notice of an
embargo's end to every signatory it may have bound reuses it
(``AnnounceEmbargoChangeNode``).

The ``Announce`` informs and asks nothing.  Its ``actor`` is the CASE_MANAGER,
so the receiver's trust check reads the CASE_MANAGER, and the announced act
travels inline as it was received, keeping its own author and id.  It names
the act in ``inReplyTo`` too, because the act's commit caused it (ADR-0204).
Every message is point to point, with the CASE_MANAGER as the hub: each
recipient gets its own ``Announce``, addressed to it alone in ``to``, so no
recipient learns who else was told.  Each id is derived from the act and its
recipient, so a re-run of the act rebuilds the same ``Announce`` for each and
the outbox sends each once (ID-04-004, OX-06-002, HP-01-014).  It is
delivery, not a record: every ``Announce`` is queued in the act's
transaction and never committed to the ledger (CLP-07-015, CM-31-026).
"""

from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.models.activity_ids import derived_activity_id
from vultron.errors import (
    VultronRefusalError,
    VultronValidationError,
    VultronWiringError,
)

#: The kind label of the derived ``Announce`` id (ID-04-004).
ANNOUNCE_ADMITTED_ACT_KIND = "announce-admitted-act"


class EmitAnnounceAdmittedActNode(
    ReceivedRequestInputMixin, _EmitSingleActivityBase
):
    """Send ``Announce(<the admitted act>)`` to the actors it concerns.

    The shared emit of ADR-0199's announcement: the CASE_MANAGER is the
    ``actor``, the admitted act is the ``object`` and the ``inReplyTo``,
    the case is the ``context``, and the id is derived from the act
    (:meth:`announce_id`).  Subclasses name the recipients in
    :meth:`_recipients`.  The admitted act is the received activity on the
    blackboard by default; a use whose act is not the one received
    overrides :meth:`_admitted_act_id`.  The case is read from ``/case_id``
    (BTND-01-008).

    Runs after the guarded commit, as a manager effect.  The handler treats
    a ``FAILURE`` here as an internal fault, never a refusal: the act is
    already admitted.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **_EmitSingleActivityBase.INPUT_PORTS,
        **act_key_ports(CASE_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(CASE_ID),
        }

    @staticmethod
    def announce_id(act_id: str, recipient: str) -> str:
        """The id of the CASE_MANAGER's ``Announce`` of *act_id* to *recipient*.

        One ``Announce`` per admitted act and recipient, so the id is derived
        from both (ID-04-004): a redelivery of the act names the same
        ``Announce`` for each recipient, and two recipients never share one.
        """
        return derived_activity_id(
            ANNOUNCE_ADMITTED_ACT_KIND, act_id, recipient
        )

    def _recipients(self) -> list[str]:
        """The actors the announcement goes to; subclasses implement it."""
        raise NotImplementedError

    def _admitted_act_id(self) -> str:
        """The id of the act announced: by default, the act received.

        Raises:
            VultronWiringError: The run carries no received act.
        """
        act_id = self._received_request_id()
        if act_id is None:
            raise VultronWiringError(
                f"{self.name}: no admitted act to announce: the run carries"
                " no received activity (ADR-0199)"
            )
        return act_id

    def _announce_to(self, act_id: str, recipient: str) -> tuple[str, str]:
        """Build and store the ``Announce`` of *act_id* to *recipient* alone."""
        assert self.actor_id is not None
        assert self.trigger_activity_factory is not None
        return self.trigger_activity_factory.announce_admitted_act(
            admitted_act_id=act_id,
            case_id=act_value(self, CASE_ID, str),
            actor=self.actor_id,
            to=[recipient],
            id_=self.announce_id(act_id, recipient),
            at=self._require_act_instant(),
        )

    def update(self) -> Status:
        """Send one ``Announce`` to each recipient, in one act.

        Every ``Announce`` is built before any is queued, so a build the
        factory refuses queues none of them (FAILURE); any other error
        leaves the tree (BTND-09-004).  A recipient named twice is told once.
        """
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        if (f := self._require_factory()) is not None:
            self.logger.error("%s", self.feedback_message)
            return f
        act_id = self._admitted_act_id()
        recipients = list(dict.fromkeys(self._recipients()))
        built: list[tuple[str, str]] = []
        failure: Exception | None = None
        with self._one_act():
            try:
                if not recipients:
                    raise VultronValidationError(
                        f"{self.name}: the announcement of '{act_id}' names"
                        " no recipient"
                    )
                built = [self._announce_to(act_id, r) for r in recipients]
            except (VultronRefusalError, *self._EXPECTED_BUILD_ERRORS) as e:
                # Nothing was queued; any other error leaves the tree
                # (BTND-09-004).
                failure = e
            else:
                for activity_id, blob in built:
                    self._emit_through_seam(activity_id, blob)
        if failure is not None:
            self.feedback_message = (
                f"{self.__class__.__name__} failed: {failure}"
            )
            self.logger.error("%s", self.feedback_message)
            return Status.FAILURE
        for activity_id, blob in built:
            self._on_success(activity_id, blob)
        return Status.SUCCESS

    def _on_success(self, activity_id: str, activity_blob: str) -> None:
        self.logger.info(
            "%s: announced admitted act '%s' as '%s' (ADR-0199)",
            self.name,
            self._admitted_act_id(),
            activity_id,
        )


__all__ = [
    "ANNOUNCE_ADMITTED_ACT_KIND",
    "EmitAnnounceAdmittedActNode",
]
