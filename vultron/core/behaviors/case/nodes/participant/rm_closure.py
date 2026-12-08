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

"""Write an RM closure as ordinary RM transitions (RMB-14-005, CM-23-038).

A ``Leave(VulnerabilityCase)`` closes the leaving actor's RM state from
whatever rung it holds.  The RM transition function has a close edge from
*Received*, *Invalid*, *Accepted* and *Deferred*, but not from *Valid*
(VP-02-004), so a closure from *Valid* is two transitions, ``V → D → C``.
:func:`~vultron.core.states.rm.rm_closure_path` names the transitions;
:class:`RMClosureWriter` writes them, one ``ParticipantStatus`` per step,
through the sole status writer with RM adjacency validation in force.  No
closure path overrides the transition table (ADR-0114).

The walk is part of the act's tree (BT-25-001): a node deriving from
:class:`RMClosurePathNode` reads the closing actor's current rung and
publishes the path as a work list, and :class:`RMClosureWriter` — a
:class:`~vultron.core.behaviors.work_list_loop.WorkListLoop` — writes one
step per item.  Both read the case and the closing actor from ``/case_id``
and ``/participant_actor_id`` (BT-25-003).
"""

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, PARTICIPANT_ACTOR_ID
from vultron.core.behaviors.case.nodes.participant.common import (
    report_unshaped_status,
    resolve_participant_state_from_dl,
)
from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.node_logger import fail_with_fault
from vultron.core.behaviors.work_list_loop import WorkListLoop
from vultron.core.states.rm import RM, RM_CLOSURE_RUNGS, rm_closure_path
from vultron.errors import VultronValidationError

__all__ = [
    "RM_CLOSURE_PATH_KEY",
    "RM_CLOSURE_RUNG_KEY",
    "RMClosurePathNode",
    "RMClosureWriter",
]

#: The bare key a :class:`RMClosurePathNode` publishes the path to.
RM_CLOSURE_PATH_KEY = "rm_closure_path"
#: The bare key :class:`RMClosureWriter` writes each step's rung to.
RM_CLOSURE_RUNG_KEY = "rm_closure_rung"


class RMClosurePathNode(DataLayerActionWithPorts):
    """Publish the closure path from the closing actor's current RM state.

    A subclass decides, in :meth:`update`, whether the closing actor is to
    be closed at all, and publishes the path with :meth:`_publish_path` or
    ``[]`` with :meth:`_publish_nothing`.  The case and the closing actor
    are ``/case_id`` and ``/participant_actor_id``.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, PARTICIPANT_ACTOR_ID),
    }
    OUTPUT_PORTS: dict[str, PortInformation] = {
        RM_CLOSURE_PATH_KEY: PortInformation(data_type=list, required=False),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **act_key_remappings(CASE_ID, PARTICIPANT_ACTOR_ID),
            RM_CLOSURE_PATH_KEY: f"/{RM_CLOSURE_PATH_KEY}",
        }

    def initialise(self) -> None:
        super().initialise()
        self._case_id: str = act_value(self, CASE_ID, str)
        self._closing_actor_id: str = act_value(
            self, PARTICIPANT_ACTOR_ID, str
        )

    def _publish_nothing(self) -> Status:
        """Close nothing: publish an empty path, and succeed."""
        self._set_output(RM_CLOSURE_PATH_KEY, [])
        return Status.SUCCESS

    def _publish_path(self, participant_id: str) -> Status:
        """Publish the path from *participant_id*'s current RM state.

        A participant whose latest status is not core-shaped has no readable
        RM state (ARCH-15-001): that is ``FAILURE``, reported the way
        :func:`~vultron.core.behaviors.case.nodes.participant.common\
.resolve_transition_context_or_report` reports it.
        """
        assert self.datalayer is not None
        try:
            current_rm, _, _ = resolve_participant_state_from_dl(
                self.datalayer, participant_id
            )
        except VultronValidationError as exc:
            return report_unshaped_status(self, participant_id, exc)
        path = list(rm_closure_path(current_rm))
        self.logger.debug(
            "%s: closing '%s' in case '%s' from %s via %s",
            self.name,
            self._closing_actor_id,
            self._case_id,
            current_rm.name,
            [str(rung) for rung in path],
        )
        self._set_output(RM_CLOSURE_PATH_KEY, path)
        return Status.SUCCESS


class _ClosureRungIsNode(DataLayerConditionWithPorts):
    """Condition: the step the closure loop is on writes *rung*."""

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        RM_CLOSURE_RUNG_KEY: PortInformation(data_type=object, required=False),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {RM_CLOSURE_RUNG_KEY: f"/{RM_CLOSURE_RUNG_KEY}"}

    def __init__(self, rung: RM, name: str) -> None:
        super().__init__(name=name)
        self._rung = rung

    def update(self) -> Status:
        if self._try_get_input(RM_CLOSURE_RUNG_KEY) is self._rung:
            return Status.SUCCESS
        return Status.FAILURE


class _RecordClosureStepNode(py_trees.behaviour.Behaviour):
    """Report the status its writer just wrote in *steps_out*.

    A write the caller cannot name is a step no ledger entry will record
    (CM-23-022): it fails, never drops the step silently.
    """

    def __init__(
        self, rung: RM, written: list[str], steps_out: list[str], name: str
    ) -> None:
        super().__init__(name=name)
        self._rung = rung
        self._written = written
        self._steps_out = steps_out

    def update(self) -> Status:
        if not self._written:
            return fail_with_fault(
                self,
                f"RM closure step to {self._rung.name} reported no status id",
            )
        self._steps_out.append(self._written[-1])
        return Status.SUCCESS


class _RequireClosureRungNode(DataLayerActionWithPorts):
    """Fail when the step the closure loop is on names no closure rung.

    Every arm below skips a rung it does not write, so without this an
    item no arm writes would pass the step having written nothing.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        RM_CLOSURE_RUNG_KEY: PortInformation(data_type=object, required=False),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {RM_CLOSURE_RUNG_KEY: f"/{RM_CLOSURE_RUNG_KEY}"}

    def update(self) -> Status:
        rung = self._try_get_input(RM_CLOSURE_RUNG_KEY)
        # An RM member, as the arms match by identity: a bare string equal
        # to a rung would pass a membership test and then match no arm.
        if isinstance(rung, RM) and rung in RM_CLOSURE_RUNGS:
            return Status.SUCCESS
        return fail_with_fault(
            self, f"RM closure step {rung!r} names no closure rung"
        )


class _ReportClosureStepFailedNode(DataLayerActionWithPorts):
    """Name the step and the closing actor when a closure write fails.

    Ticked only after *writer* failed; it fails too, carrying the writer's
    own reason, so a failed closure says which step it stopped at and whose
    closure it was.  An internal error in the writer escapes the tree before
    this node ticks, so it stays the act's internal error.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, PARTICIPANT_ACTOR_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, PARTICIPANT_ACTOR_ID)

    def __init__(
        self, rung: RM, writer: CreateParticipantStatusNode, name: str
    ) -> None:
        super().__init__(name=name)
        self._rung = rung
        self._writer = writer

    def update(self) -> Status:
        return fail_with_fault(
            self,
            f"failed to close RM for actor"
            f" '{act_value(self, PARTICIPANT_ACTOR_ID, str)}' in case"
            f" '{act_value(self, CASE_ID, str)}' at the step to"
            f" {self._rung.name}: {self._writer.feedback_message}",
        )


class RMClosureWriter(WorkListLoop):
    """Advance one actor's RM state to ``RM.CLOSED`` by ordinary transitions.

    Composed by a closure node after its :class:`RMClosurePathNode`: for
    each rung on the published path, in order, it ticks the pre-built status
    writer for that rung, a child of the act's tree (ADR-0089, BT-25-001).
    Every write keeps the full rule set of the shared evaluator, RM
    adjacency included (BTND-10-002, RMB-15-001), and is attributed to the
    closing actor on ``/participant_actor_id``.

    A failed step stops the walk and fails the act, which keeps none of the
    steps already written, so the store never holds a step the ledger lacks
    (CLP-07-013, CLP-07-015).  The id of each status written goes into
    *steps_out*, in path order, and the caller's record node commits one
    ledger entry per step (CM-23-022).  The caller empties *steps_out*
    before the walk.

    Only the CASE_MANAGER walks a closure path (CM-23-023, CM-23-044).  A
    replica never builds one of these: the path starts from the writer's own
    stored RM state, so a replica holding an older status for the actor would
    write a step no ledger entry backs (#4091).  A replica applies the
    CASE_MANAGER's entries instead (``CommitRMClosureEntriesNode``).

    Args:
        name: The loop's name, and the prefix of its writers' names.
        steps_out: Receives the id of each status written, in path order.
            A step written before a refused one stays in it.
    """

    def __init__(self, name: str, steps_out: list[str]) -> None:
        written: dict[RM, list[str]] = {rung: [] for rung in RM_CLOSURE_RUNGS}
        self._writers: dict[RM, CreateParticipantStatusNode] = {
            rung: CreateParticipantStatusNode(
                actor_id=None,
                rm_state=rung,
                vf_state=None,
                d_state=None,
                pxa_state=None,
                written_ids=written[rung],
                subject_key=PARTICIPANT_ACTOR_ID.name,
                name=f"{name}.CreateParticipantStatus.{rung.name}",
            )
            for rung in RM_CLOSURE_RUNGS
        }
        # One arm per rung; only the arm whose rung the item names writes.
        # A writer that fails fails its arm, so no other arm can answer for
        # it (the fork shape of ``condition_fork.fork_on``).
        arms = [
            py_trees.composites.Selector(
                name=f"{name}.{rung.name}",
                memory=False,
                children=[
                    py_trees.decorators.Inverter(
                        name=f"{name}.Not{rung.name}",
                        child=_ClosureRungIsNode(
                            rung, name=f"{name}.Is{rung.name}"
                        ),
                    ),
                    py_trees.composites.Sequence(
                        name=f"{name}.Write{rung.name}",
                        memory=False,
                        children=[
                            py_trees.composites.Selector(
                                name=f"{name}.Try{rung.name}",
                                memory=False,
                                children=[
                                    self._writers[rung],
                                    _ReportClosureStepFailedNode(
                                        rung,
                                        self._writers[rung],
                                        name=f"{name}.Failed{rung.name}",
                                    ),
                                ],
                            ),
                            _RecordClosureStepNode(
                                rung,
                                written[rung],
                                steps_out,
                                name=f"{name}.Record{rung.name}",
                            ),
                        ],
                    ),
                ],
            )
            for rung in RM_CLOSURE_RUNGS
        ]
        super().__init__(
            py_trees.composites.Sequence(
                name=f"{name}.Step",
                memory=False,
                children=[
                    _RequireClosureRungNode(name=f"{name}.RequireRung"),
                    *arms,
                ],
            ),
            work_list_key=RM_CLOSURE_PATH_KEY,
            item_key=RM_CLOSURE_RUNG_KEY,
            name=name,
        )
