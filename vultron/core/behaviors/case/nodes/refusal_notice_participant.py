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

"""The participant's side of a CASE_MANAGER's refusal notice (ADR-0141).

:mod:`~vultron.core.behaviors.case.nodes.refusal_notice` sends the notice.
At the participant whose assertion it refuses,
:class:`ClearRefusedAssertionNode` closes the pending assertion the notice
answers (CLP-06-006), and :class:`ResumeOutboundSequenceNode` moves its
sender sequence up to the number a notice names (SYNC-21-007).  Both run in
``refusal_notice_received_tree``; neither writes case state.
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    EXPECTED_SENDER_SEQUENCE,
    REFUSAL_REASON,
    REFUSED_ACTIVITY_ID,
    SENDER_ID,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.models.pending_assertion import (
    PendingAssertion,
    get_pending_assertion_store,
)
from vultron.core.models.refusal_wording import without_refusal_group
from vultron.core.sync_helpers import resume_sender_sequence_at

__all__ = ["ClearRefusedAssertionNode", "ResumeOutboundSequenceNode"]


class ClearRefusedAssertionNode(DataLayerActionWithPorts):
    """Close the pending assertion a refusal notice answers (CLP-06-006).

    Runs at the participant that sent the refused activity, after the sender
    guard established that the notice came from the case's CASE_MANAGER
    (HP-01-006).  The assertion had no effect, so the participant marks its
    pending entry cleared and logs the refusal at WARNING with the refused
    activity, this actor and the reason.  It writes no case state and sends
    nothing: what to do next is for later behavior to decide (CLP-05-008,
    CLP-06-005).  A notice for an activity this actor holds no pending entry
    for clears nothing and still succeeds.

    Pending-assertion state is this actor's own in-memory record, not case
    state (CLP-06-002), so the node is not a state writer.

    The case, the refused activity and the notice's sender are read from
    ``/case_id``, ``/refused_activity_id`` and ``/sender_id``, and the
    notice's reason from ``/refusal_reason``, which a notice that gives none
    leaves unset (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(
            CASE_ID, REFUSED_ACTIVITY_ID, SENDER_ID, REFUSAL_REASON
        ),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(
            CASE_ID, REFUSED_ACTIVITY_ID, SENDER_ID, REFUSAL_REASON
        )

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.reason: str | None = None
        self.cleared: list[PendingAssertion] = []
        """The pending entries the last run cleared."""

    def initialise(self) -> None:
        super().initialise()
        self.case_id: str = act_value(self, CASE_ID, str)
        self.refused_activity_id: str = act_value(
            self, REFUSED_ACTIVITY_ID, str
        )
        self.sender_id: str = act_value(self, SENDER_ID, str)
        self.reason = optional_act_value(self, REFUSAL_REASON, str)

    def update(self) -> Status:
        self.cleared = []
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.actor_id is not None
        # The store's lookups read no clock (#5591); the clear is stamped
        # with the act's instant (ADR-0176).
        self.cleared = get_pending_assertion_store(
            self.actor_id
        ).clear_activity(
            self.case_id,
            self.refused_activity_id,
            at=self._require_act_instant(),
        )
        self.logger.warning(
            "CASE_MANAGER '%s' refused activity '%s' from actor '%s' on case"
            " '%s': %s; %d pending assertion(s) cleared, nothing re-sent"
            " (CLP-05-001, CLP-06-006)",
            self.sender_id,
            self.refused_activity_id,
            self.actor_id,
            self.case_id,
            # The refusal is the CASE_MANAGER's, logged by its runner; here
            # it is a fact the notice carried (SL-03-004).
            without_refusal_group(self.reason or "no reason given"),
            len(self.cleared),
        )
        return Status.SUCCESS


class ResumeOutboundSequenceNode(DataLayerActionWithPorts):
    """Resume the sender sequence at the number a refusal notice names.

    A CASE_MANAGER that refuses an activity for its ``senderSequence`` names
    the number it expects next as ``expectedSenderSequence`` (SYNC-21-015).
    Runs at the participant, after the sender guard established that the
    notice came from the case's CASE_MANAGER (HP-01-006), and moves this
    actor's counter for the case so its next activity is numbered no lower
    (SYNC-21-007).  It never moves the counter down, re-sends nothing and
    writes no case state (CLP-05-008): asserting the refused content again
    is the participant's own later act (SYNC-21-019).

    The counter is this actor's own bookkeeping (SYNC-21-020), not case
    state, so the node is not a state writer.

    The case, the notice's sender and the number it names are read from
    ``/case_id``, ``/sender_id`` and ``/expected_sender_sequence``
    (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, SENDER_ID, EXPECTED_SENDER_SEQUENCE),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, SENDER_ID, EXPECTED_SENDER_SEQUENCE)

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.moved = False
        """Whether the last run moved the counter."""

    def initialise(self) -> None:
        super().initialise()
        self.case_id: str = act_value(self, CASE_ID, str)
        self.sender_id: str = act_value(self, SENDER_ID, str)
        self.expected: int = act_value(self, EXPECTED_SENDER_SEQUENCE, int)

    def update(self) -> Status:
        self.moved = False
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.actor_id is not None
        assert self.datalayer is not None
        self.moved = resume_sender_sequence_at(
            self.datalayer, self.case_id, self.actor_id, self.expected
        )
        if self.moved:
            self.logger.info(
                "Actor '%s' resumes its sender sequence for case '%s' at %d,"
                " as CASE_MANAGER '%s' expects (SYNC-21-007)",
                self.actor_id,
                self.case_id,
                self.expected,
                self.sender_id,
            )
        else:
            self.logger.debug(
                "Actor '%s' is already at or past sender sequence %d for"
                " case '%s' (SYNC-21-007)",
                self.actor_id,
                self.expected,
                self.case_id,
            )
        return Status.SUCCESS
