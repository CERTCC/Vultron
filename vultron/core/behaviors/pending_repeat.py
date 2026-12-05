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

"""The in-tree answer to a trigger repeated while its assertion is pending.

A participant's trigger asks the CASE_MANAGER, and the ask is recorded as a
pending assertion until the CASE_MANAGER's commit clears it (SYNC-11-002,
SYNC-11-003).  The same request asked again inside the window is answered
with nothing sent.  What the request is about is often known only once the
tree's lookups have run (BT-25-009), so the check is a node of the tree,
after the lookups and ahead of anything that acts on the case::

    <name> (Selector)
    ├─ <PendingRepeatNode>      # SUCCESS: answered, nothing else runs
    └─ <tree>                   # the clock decisions, then the trigger

A subclass names what the request repeats (:meth:`PendingRepeatNode._repeat_of`).
"""

import py_trees
from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.helpers import DataLayerConditionWithPorts
from vultron.core.models.pending_assertion import suppressed_repeat_reason
from vultron.errors import VultronWiringError

__all__ = ["PENDING_REPEAT_KEY", "PendingRepeatNode", "answer_if_pending"]

#: The ``result_out`` key a :class:`PendingRepeatNode` records its reason
#: under when it answers the request.
PENDING_REPEAT_KEY = "pending_repeat"


class PendingRepeatNode(DataLayerConditionWithPorts):
    """SUCCESS when this actor's same assertion is still pending (SYNC-11-002).

    FAILURE (go on) when the request names nothing to compare, nothing is
    pending, the entry was cleared by the announced commit (SYNC-11-003), or
    it timed out (SYNC-11-005), judged against the act's instant (#5591).
    On SUCCESS the reason is recorded in ``result_out``, when there is one,
    under :data:`PENDING_REPEAT_KEY`.  The case is read from ``/case_id``
    (BTND-01-008).  Raises :class:`VultronWiringError` when the executing
    actor is unknown: a FAILURE there would read as "not pending" and send
    the ask anyway.

    Args:
        result_out: The trigger's output dict, where its lookups recorded
            what the request is about; ``None`` for a tree no use case
            reads back (the cascades' teardown ask).
        name: Node name; defaults to the class name.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID),
    }

    def __init__(
        self,
        result_out: dict[str, object] | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or type(self).__name__)
        self._result_out = result_out

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID)

    def _lookups_out(self) -> dict[str, object]:
        """The ``result_out`` the trigger's lookups wrote, for :meth:`_repeat_of`.

        Raises:
            VultronWiringError: The node was built with none.
        """
        if self._result_out is None:
            raise VultronWiringError(
                f"{self.name}: built with no result_out to read the"
                " trigger's lookups from"
            )
        return self._result_out

    def _repeat_of(self) -> tuple[str, str] | None:
        """The ``(semantic type, subject)`` a repeat would assert again.

        ``None`` when the request names nothing to compare; the tree's own
        guards then answer it.

        Raises:
            VultronWiringError: The lookups that find it did not run first.
        """
        raise NotImplementedError

    def update(self) -> Status:
        if not self.actor_id:
            raise VultronWiringError(
                f"{self.name}: no executing actor to look up a pending"
                " repeat by"
            )
        repeat = self._repeat_of()
        if repeat is None:
            return Status.FAILURE
        semantic_type, subject_id = repeat
        reason = suppressed_repeat_reason(
            self.actor_id,
            act_value(self, CASE_ID, str),
            semantic_type,
            subject_id,
            # The act's instant (ADR-0176): the check reads no clock, so a
            # read whose occurrence depends on the store moves no later
            # timestamp (#5591).
            at=self._require_act_instant(),
        )
        if reason is None:
            return Status.FAILURE
        if self._result_out is not None:
            self._result_out[PENDING_REPEAT_KEY] = reason
        self.feedback_message = reason
        self.logger.info("%s: %s", self.name, reason)
        return Status.SUCCESS


def answer_if_pending(
    name: str,
    check: PendingRepeatNode | py_trees.behaviour.Behaviour,
    tree: py_trees.behaviour.Behaviour,
) -> py_trees.composites.Selector:
    """*tree*, unless *check* answers the request as a pending repeat first.

    Args:
        name: The Selector's name.
        check: A :class:`PendingRepeatNode`, or one seeded with its keys.
        tree: What a request that is no pending repeat runs.
    """
    return py_trees.composites.Selector(
        name=name, memory=True, children=[check, tree]
    )
