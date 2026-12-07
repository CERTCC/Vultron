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

"""Store-local ``RM.CLOSED`` advances for a received Leave(VulnerabilityCase).

Both nodes here write a ``ParticipantStatus`` to the *local* DataLayer and
nothing else.  Recording each transition on the ledger is a separate concern
— see :mod:`.record`.  Each node reports the statuses it wrote through its
``closure_steps`` list, which the tree shares with the record node that
commits them, one entry per step (CM-23-022, CM-23-033).

Each node is a composite: a deciding node publishes the closure path, ``[]``
when there is nothing to close, and :class:`RMClosureWriter` writes its
steps as children of the act's tree (BT-25-001)::

    Advance...ToRMClosedNode (Sequence)
    └── ActKeyScope(case_id, participant_actor_id)
        └── <name>.Walk (Sequence)
            ├── <decide>              # [] or rm_closure_path(current RM)
            └── RMClosureWriter       # one status per step

Per ADR-0050, ADR-0051, and specs/case-management.yaml CM-23-002/CM-23-003.
"""

import logging

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, PARTICIPANT_ACTOR_ID
from vultron.core.behaviors.case.nodes.participant.rm_closure import (
    RMClosurePathNode,
    RMClosureWriter,
)
from vultron.core.behaviors.node_logger import fail_with_fault
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.participant_status import (
    participant_status_rm_state,
)
from vultron.core.states.rm import RM

logger = logging.getLogger(__name__)


class _ClosurePathNode(RMClosurePathNode):
    """Publish the closing actor's closure path, or ``[]`` once it is closed.

    Empties *closure_steps* first, so the record node never reads a step an
    earlier tick wrote.  Idempotent: an actor with a status at
    ``RM.CLOSED`` gets ``[]``, so no duplicate entry is written.
    """

    #: Whether a closing actor with no participant record is a no-op
    #: (``True``) or a failure.
    _ABSENT_IS_NOOP: bool = True

    def __init__(self, closure_steps: list[str], name: str) -> None:
        super().__init__(name=name)
        self._closure_steps = closure_steps

    def update(self) -> Status:
        self._closure_steps.clear()
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        case, failure = self._require_case(self._case_id)
        if failure is not None:
            return failure  # Regime 1: case must exist (ADR-0087)

        participant_id = case.actor_participant_index.get(
            self._closing_actor_id
        )
        if participant_id is None:
            if self._ABSENT_IS_NOOP:
                self.logger.debug(
                    "%s: closing actor '%s' not in actor_participant_index"
                    " for case '%s' — skipping (non-fatal)",
                    self.name,
                    self._closing_actor_id,
                    self._case_id,
                )
                return self._publish_nothing()
            return fail_with_fault(
                self,
                f"case actor '{self._closing_actor_id}' not in"
                f" actor_participant_index for case '{self._case_id}'",
            )

        participant = self.datalayer.read(participant_id)
        if not isinstance(participant, CaseParticipant):
            return fail_with_fault(
                self,
                f"participant '{participant_id}' not found or wrong type",
            )

        # Idempotency: skip if already at RM.CLOSED
        for ps in participant.participant_statuses:
            if participant_status_rm_state(ps) == RM.CLOSED:
                self.logger.debug(
                    "%s: participant '%s' already at RM.CLOSED — no-op",
                    self.name,
                    participant_id,
                )
                return self._publish_nothing()

        self.logger.info(
            "%s: advancing actor '%s' to RM.CLOSED in case '%s'"
            " (CM-23-002/CM-23-003)",
            self.name,
            self._closing_actor_id,
            self._case_id,
        )
        return self._publish_path(participant_id)


class _CaseActorClosurePathNode(_ClosurePathNode):
    """As :class:`_ClosurePathNode`; a CASE_MANAGER with no record fails."""

    _ABSENT_IS_NOOP = False


def _closure_walk(
    decide: RMClosurePathNode,
    closure_steps: list[str],
    name: str,
) -> py_trees.composites.Sequence:
    """*decide*, then the closure writer for the path it published."""
    return py_trees.composites.Sequence(
        name=f"{name}.Walk",
        memory=False,
        children=[decide, RMClosureWriter(name=name, steps_out=closure_steps)],
    )


class AdvanceParticipantToRMClosedNode(py_trees.composites.Sequence):
    """Advance the leaving actor's RM state to ``RM.CLOSED`` in the DataLayer.

    Reads the leaving actor's :class:`~vultron.core.models.case_participant
    .CaseParticipant` record from the DataLayer and appends a new
    :class:`~vultron.core.models.participant_status.ParticipantStatus` entry
    for each ordinary RM transition from its current rung to ``RM.CLOSED``
    (:class:`RMClosureWriter`): one entry from Received, Invalid, Accepted or
    Deferred, and ``DEFERRED`` then ``CLOSED`` from Valid (CM-23-012,
    RMB-14-005).  Idempotent: if the participant is already at
    ``RM.CLOSED``, the node returns ``SUCCESS`` without creating a duplicate
    entry.  A leaving actor with no participant record is skipped.

    Used on both the owner and non-owner Leave receive paths (the participant
    departure effect is identical; only the downstream case-closure steps differ).

    Per CM-23-002 (owner path step 1), CM-23-003 (non-owner path step 1).
    """

    def __init__(
        self,
        leaving_actor_id: str,
        case_id: str,
        closure_steps: list[str],
        name: str | None = None,
    ) -> None:
        """Create the node.

        Args:
            leaving_actor_id: The actor whose ``Leave`` is being applied.
            case_id: The case it leaves.
            closure_steps: Emptied on each tick, then filled with the id of
                each status written, in order, for the
                :class:`~.record.CommitRMClosureEntriesNode` that commits them
                (CM-23-022).  Required, so no closure write can be built
                without a list for its record to read (ISSUE-2505).
            name: Node name.
        """
        _name = name or self.__class__.__name__
        walk = _closure_walk(
            _ClosurePathNode(closure_steps, name=f"{_name}.Decide"),
            closure_steps,
            _name,
        )
        super().__init__(
            name=_name,
            memory=False,
            children=[
                with_act_keys(
                    walk,
                    {CASE_ID: case_id, PARTICIPANT_ACTOR_ID: leaving_actor_id},
                )
            ],
        )


class AdvanceCaseActorToRMClosedNode(py_trees.composites.Sequence):
    """Advance the Case Actor's own RM state to ``RM.CLOSED``.

    Reads the Case Actor's :class:`~vultron.core.models.case_participant
    .CaseParticipant` record from the DataLayer and appends a new
    :class:`~vultron.core.models.participant_status.ParticipantStatus` entry
    for each ordinary RM transition to ``RM.CLOSED`` (:class:`RMClosureWriter`,
    RMB-14-005).  Only executed on the owner Leave path, as its last step:
    the status entry recording its ``RM.CLOSED`` is the owner-close write
    boundary (CM-23-002 step 2, CM-23-013; ADR-0051, ADR-0085).

    Idempotent: returns ``SUCCESS`` without modification if the Case Actor is
    already at ``RM.CLOSED``.  A Case Actor with no participant record fails.
    """

    def __init__(
        self,
        case_actor_id: str,
        case_id: str,
        closure_steps: list[str],
        name: str | None = None,
    ) -> None:
        """Create the node.

        Args:
            case_actor_id: The CASE_MANAGER closing its own lifecycle.
            case_id: The case being closed.
            closure_steps: As for :class:`AdvanceParticipantToRMClosedNode`.
            name: Node name.
        """
        _name = name or self.__class__.__name__
        walk = _closure_walk(
            _CaseActorClosurePathNode(closure_steps, name=f"{_name}.Decide"),
            closure_steps,
            _name,
        )
        super().__init__(
            name=_name,
            memory=False,
            children=[
                with_act_keys(
                    walk,
                    {CASE_ID: case_id, PARTICIPANT_ACTOR_ID: case_actor_id},
                )
            ],
        )
