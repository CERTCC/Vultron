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

"""The act a run's later nodes follow, declared by the node that commits it.

Every act names its immediate cause in ``inReplyTo`` (RF-08-005, ADR-0204):
if B is caused by A, B names A.  A node that builds B and its follow-ons
itself names them explicitly.  When B's follow-ons are built by later
nodes of the same tree, the node that commits B *declares* it here
(:func:`declare_cause`), and those nodes read it through
``ReceivedRequestInputMixin._cause_id``: the declared act, else the received
activity, else nothing (the act starts a thread, RF-08-006).

Nothing is declared by default: no commit becomes a cause just by being
first or last.  A cause is declared only by a node whose act the nodes after
it follow, such as the CASE_MANAGER's own decision
(``_CommitCaseManagerActivityBase``), a content offer's ``Accept`` or the
CASE_MANAGER's own stub Invite.

The run's outermost ``BTBridge.execute_with_setup`` places one
:class:`RunCause` on the ``run_cause`` key; every nested run inherits the
same object, so a declaration in a nested run reaches the outer run's later
nodes.  A clock decision runs with a cause record of its own
(:func:`own_run_cause`).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import py_trees

from vultron.core.behaviors.blackboard_scope import (
    key_aliases,
    restore_keys,
    snapshot_keys,
)

#: The run key holding the run's :class:`RunCause`.
RUN_CAUSE_KEY = "run_cause"


@dataclass
class RunCause:
    """The act each actor's later nodes in one run follow.

    Keyed by actor, because a nested run may act as another actor
    (``OwnerLeaveSeq``), and that actor's acts have causes of their own.
    """

    causes: dict[str, str] = field(default_factory=dict)

    def declare(self, actor_id: str, act_id: str) -> None:
        """Record *act_id* as the act *actor_id*'s later nodes follow."""
        self.causes[actor_id] = act_id

    def cause(self, actor_id: str) -> str | None:
        """The act *actor_id*'s later nodes follow, or ``None``."""
        return self.causes.get(actor_id)


def current_run_cause() -> RunCause | None:
    """The run's :class:`RunCause`, or ``None`` outside a bridged run."""
    storage = py_trees.blackboard.Blackboard.storage
    for alias in key_aliases(RUN_CAUSE_KEY):
        value = storage.get(alias)
        if isinstance(value, RunCause):
            return value
    return None


def place_run_cause() -> None:
    """Place a new :class:`RunCause` unless the run inherits one.

    For ``BTBridge.execute_with_setup``, which snapshots and restores the key
    with its other run-scoped keys, so the record ends with the outermost run.
    """
    if current_run_cause() is None:
        _place(RunCause())


def _place(record: RunCause) -> None:
    storage = py_trees.blackboard.Blackboard.storage
    for alias in key_aliases(RUN_CAUSE_KEY):
        storage[alias] = record


@contextmanager
def own_run_cause() -> Iterator[None]:
    """Run the block with a cause record of its own, then put the run's back.

    A clock decision acts from the deadline, not from the act in progress, so
    nothing the run declared is its cause (CLP-10-025).
    """
    storage = py_trees.blackboard.Blackboard.storage
    saved = snapshot_keys(storage, [RUN_CAUSE_KEY])
    try:
        _place(RunCause())
        yield
    finally:
        restore_keys(storage, saved)


def declare_cause(author: str, act: str) -> None:
    """Declare that *author*'s later nodes in this run follow the act *act*.

    A no-op outside a bridged run.  Run-scoped, not per-act: the act is the
    one the declaring node just committed, never passed into a tree.
    """
    record = current_run_cause()
    if record is not None:
        record.declare(author, act)


def declared_cause(author: str) -> str | None:
    """The act *author*'s later nodes in this run follow, or ``None``."""
    record = current_run_cause()
    return None if record is None else record.cause(author)


__all__ = [
    "RUN_CAUSE_KEY",
    "RunCause",
    "current_run_cause",
    "declare_cause",
    "declared_cause",
    "own_run_cause",
    "place_run_cause",
]
