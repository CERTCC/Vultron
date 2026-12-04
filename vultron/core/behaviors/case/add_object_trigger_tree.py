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

"""Trigger-side behavior tree for add-object-to-case workflows.

The trigger classifies the ``Add`` the way a receiver would among its
lookups, answers a repeat still pending at the CASE_MANAGER without
re-emitting it (SYNC-11-002) ahead of anything that acts on the case, and
otherwise sends the ``Add`` to the CASE_MANAGER alone (PCR-08-005)::

    LookupsThen… (Sequence)
    ├─ … the actor, case and object lookups
    ├─ ClassifyAddedObjectNode       # refuse a type no receiver adds (422)
    └─ SendUnlessPendingRepeat (Selector)
       ├─ AddIsPendingRepeatNode     # SUCCESS: answered, nothing sent
       └─ … the case clock decisions, then
          add_object_trigger_bt      # Add(object) to the CASE_MANAGER

Both nodes read the case and the object from ``/case_id`` and ``/object_id``
(BTND-01-008), which the trigger runner seeds from the request (BT-25-007).
"""

from collections.abc import Callable
from typing import ClassVar

import py_trees
from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.act_inputs import declare_inputs
from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, OBJECT_ID
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
)
from vultron.core.behaviors.node_logger import (
    fail_with_fault,
    fail_with_reason,
)
from vultron.core.behaviors.sender.send_tree import sender_side_bt
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.pending_assertion import suppressed_repeat_reason
from vultron.errors import (
    VultronActivityConstructionError,
    VultronNotFoundError,
    VultronValidationError,
    VultronWiringError,
)

#: The ``result_out`` key the classified semantics is recorded under.
SEMANTICS_KEY = "semantics"


class ClassifyAddedObjectNode(DataLayerActionWithPorts):
    """Classify the ``Add`` as a receiver would, or refuse the request.

    Asks the trigger port what a receiver would read
    ``Add(object)[target=VulnerabilityCase]`` as, and records the semantics
    in ``result_out["semantics"]``: it is also the semantic type the
    CASE_MANAGER's commit carries, which keys the pending assertion
    (SYNC-11-002).  An object type no receive-side pattern routes as an
    addition to the case, or one with its own flow, is refused with
    ``VultronValidationError`` (HTTP 422) in ``result_out["error"]``, and so
    is a stored object with no wire form: a bad request, not a server fault
    (TRIG-10-001).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, OBJECT_ID),
    }

    def __init__(
        self, result_out: dict[str, object], name: str | None = None
    ) -> None:
        super().__init__(name=name or type(self).__name__)
        self._result_out = result_out
        declare_inputs(self, seeded=(OBJECT_ID,))

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, OBJECT_ID)

    def update(self) -> Status:
        if self.trigger_activity_factory is None:
            return fail_with_fault(
                self, "no TriggerActivityPort to classify the Add through"
            )
        case_id = act_value(self, CASE_ID, str)
        object_id = act_value(self, OBJECT_ID, str)
        try:
            semantics = (
                self.trigger_activity_factory.add_object_to_case_semantics(
                    object_id=object_id,
                    case_id=case_id,
                    at=self._require_act_instant(),
                )
            )
        except VultronActivityConstructionError as exc:
            error: VultronValidationError | VultronNotFoundError = (
                VultronValidationError(str(exc))
            )
        except (VultronValidationError, VultronNotFoundError) as exc:
            error = exc
        else:
            self._result_out[SEMANTICS_KEY] = semantics
            return Status.SUCCESS
        # The client's request refused: its facts log at DEBUG (SL-03-003).
        self._result_out["error"] = error
        return fail_with_reason(self, str(error))


class AddIsPendingRepeatNode(DataLayerConditionWithPorts):
    """SUCCESS when this actor's same ``Add`` is still pending (SYNC-11-002).

    Adding the same object to the same case again while the CASE_MANAGER has
    not announced the first is answered with no activity: the Selector above
    stops here, so nothing is sent.  FAILURE (send) when nothing is pending,
    the entry was cleared by the announced commit (SYNC-11-003), or it timed
    out (SYNC-11-005), judged against the act's instant (#5591).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, OBJECT_ID),
    }

    #: Where the semantics this node keys the check by is read from.
    SEMANTICS_KEY: ClassVar[str] = SEMANTICS_KEY

    def __init__(
        self, result_out: dict[str, object], name: str | None = None
    ) -> None:
        super().__init__(name=name or type(self).__name__)
        self._result_out = result_out

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, OBJECT_ID)

    def update(self) -> Status:
        semantics = self._result_out.get(self.SEMANTICS_KEY)
        if not self.actor_id or not isinstance(semantics, MessageSemantics):
            raise VultronWiringError(
                f"{self.name}: no executing actor or classified Add to look"
                " up a pending repeat by; ClassifyAddedObjectNode runs first"
            )
        reason = suppressed_repeat_reason(
            self.actor_id,
            act_value(self, CASE_ID, str),
            semantics.value,
            act_value(self, OBJECT_ID, str),
            at=self._require_act_instant(),
        )
        if reason is None:
            return Status.FAILURE
        self.feedback_message = reason
        self.logger.info("%s: %s", self.name, reason)
        return Status.SUCCESS


def unless_pending_repeat(
    tree: py_trees.behaviour.Behaviour, result_out: dict[str, object]
) -> py_trees.behaviour.Behaviour:
    """*tree*, unless :class:`AddIsPendingRepeatNode` answers first.

    A pending repeat is answered with nothing run, so *tree* — the case
    clock decisions and the send — acts on the case only for a new ``Add``
    (SYNC-11-002).

    Args:
        tree: What a new ``Add`` runs.
        result_out: The trigger's output dict, holding the semantics
            :class:`ClassifyAddedObjectNode` recorded.

    Returns:
        The ``SendUnlessPendingRepeat`` Selector.
    """
    return py_trees.composites.Selector(
        name="SendUnlessPendingRepeat",
        memory=True,
        children=[AddIsPendingRepeatNode(result_out), tree],
    )


def add_object_trigger_bt(
    case_id: str,
    activity_builder: Callable[[str], list[str]],
) -> py_trees.behaviour.Behaviour:
    """Return the trigger-side BT for ``Add(object)[target=VulnerabilityCase]``.

    Routes the ``Add`` to the CASE_MANAGER alone through
    :func:`~vultron.core.behaviors.sender.send_tree.sender_side_bt`
    (PCR-08-001, PCR-08-005).  The tree fails before anything is built or
    queued when the case has no CASE_MANAGER.

    Args:
        case_id: ID of the VulnerabilityCase.
        activity_builder: Closure called with the resolved CASE_MANAGER ID;
            returns the list of outbound activity IDs.

    Returns:
        The sender-side tree.
    """
    return sender_side_bt(case_id=case_id, activity_builder=activity_builder)
