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

"""The act that starts a run's thread, for the steps that follow it.

An act reads like a message in an email thread (RF-08-005, ADR-0204).  An
actor acting of its own volition starts a new thread, so its act carries no
``inReplyTo``.  Every later step of the same process replies in the thread:
it names the act it follows.  On a received run that act is the received
activity (``/activity``).  On a run with none, such as a trigger or a clock
decision, it is the first act the executing actor commits in the run.

The run's outermost ``BTBridge.execute_with_setup`` places one
:class:`RunThread` on the ``run_thread`` key; every nested run inherits the
same object, so a commit in a nested run is seen by the outer run's later
nodes.  The one ledger write, ``PersistLogEntryNode``, is the one writer
(:func:`note_committed_act`, BT-25-011), and
``ReceivedRequestInputMixin._thread_parent_id`` is the one reader.  A clock
decision starts its own thread (:func:`own_run_thread`).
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

#: The run key holding the run's :class:`RunThread`.
RUN_THREAD_KEY = "run_thread"


@dataclass
class RunThread:
    """The act that started each actor's thread in one run.

    Keyed by actor, because a nested run may act as another actor
    (``OwnerLeaveSeq``), and that actor's thread is its own.
    """

    starters: dict[str, str] = field(default_factory=dict)

    def note(self, actor_id: str, act_id: str) -> None:
        """Record *act_id* as *actor_id*'s thread starter, if it has none."""
        self.starters.setdefault(actor_id, act_id)

    def starter(self, actor_id: str) -> str | None:
        """The act that started *actor_id*'s thread, or ``None``."""
        return self.starters.get(actor_id)


def current_run_thread() -> RunThread | None:
    """The run's :class:`RunThread`, or ``None`` outside a bridged run."""
    storage = py_trees.blackboard.Blackboard.storage
    for alias in key_aliases(RUN_THREAD_KEY):
        value = storage.get(alias)
        if isinstance(value, RunThread):
            return value
    return None


def place_run_thread() -> None:
    """Place a new :class:`RunThread` unless the run inherits one.

    For ``BTBridge.execute_with_setup``, which snapshots and restores the key
    with its other run-scoped keys, so the thread ends with the outermost run.
    """
    if current_run_thread() is not None:
        return
    _place(RunThread())


def _place(thread: RunThread) -> None:
    storage = py_trees.blackboard.Blackboard.storage
    for alias in key_aliases(RUN_THREAD_KEY):
        storage[alias] = thread


@contextmanager
def own_run_thread() -> Iterator[None]:
    """Run the block in a thread of its own, then put the run's back.

    A clock decision acts from the deadline, not from the act in progress, so
    it starts its own thread (CLP-10-025).
    """
    storage = py_trees.blackboard.Blackboard.storage
    saved = snapshot_keys(storage, [RUN_THREAD_KEY])
    try:
        _place(RunThread())
        yield
    finally:
        restore_keys(storage, saved)


def note_committed_act(author: str, act: str) -> None:
    """Record that *author* committed the act *act*; its first starts its thread.

    A no-op outside a bridged run.  Run-scoped, not per-act: the act is read
    from the entry the commit just wrote, never passed into a tree.
    """
    thread = current_run_thread()
    if thread is not None:
        thread.note(author, act)


def thread_starter(author: str) -> str | None:
    """The act that started *author*'s thread in this run, or ``None``."""
    thread = current_run_thread()
    return None if thread is None else thread.starter(author)


__all__ = [
    "RUN_THREAD_KEY",
    "RunThread",
    "current_run_thread",
    "note_committed_act",
    "own_run_thread",
    "place_run_thread",
    "thread_starter",
]
