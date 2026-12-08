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

"""The work-list loop: one fixed subtree, ticked once per item (BT-25-002).

A step whose count is known only at run time (the entries a node commits,
the invitations that expire) is one subtree under a :class:`WorkListLoop`
(ADR-0207).  A node upstream writes the work list to the blackboard; the
loop writes each item in turn to its item key and ticks the subtree, which
reads the item from there (BT-25-003).  The tree keeps one shape whatever the
count, so no node builds or runs a tree while a tree runs (BT-25-001).

The item key is a handoff from the loop to its subtree.  The loop puts it
back to the state it found it in when its tick ends, on every outcome, as
``BTBridge.execute_with_setup`` does for the keys it writes (BT-17-007): a
loop nested in another loop's subtree, or in a nested run, leaves the outer
item in place, and a run leaves no item behind for a later one to read.

Like every node, the loop answers within one tick (BT-18-011, ADR-0080): a
subtree that returns ``RUNNING`` on an item is a composition fault, raised as
:class:`~vultron.errors.VultronWiringError`, never a state to resume from.
"""

import logging
from collections.abc import Iterator, Sequence
from typing import Any

import py_trees
from py_trees.common import Access, Status

from vultron.core.behaviors.blackboard_read import value_if_set
from vultron.core.behaviors.blackboard_scope import (
    restore_keys,
    snapshot_keys,
)
from vultron.core.behaviors.node_logger import node_logger
from vultron.errors import VultronWiringError

__all__ = ["WorkListLoop"]


def _require_bare_key(key: str, role: str, where: str) -> str:
    """*key*, when it is a non-empty bare blackboard key name.

    Raises:
        ValueError: *key* is empty, or carries the ``/`` namespace prefix the
            loop adds itself.
    """
    if not key or not key.strip() or key.startswith("/"):
        raise ValueError(
            f"{where}: the {role} key must be a non-empty bare key name,"
            f" got {key!r}"
        )
    return key


class WorkListLoop(py_trees.decorators.Decorator):
    """Tick *child* once for each item of a work list on the blackboard.

    On a fresh tick the loop reads the work list at *work_list_key* and
    fixes it for the run: a list the subtree rewrites mid-run does not
    change which items the loop visits.  For each item, in order, it writes
    the item to *item_key* and ticks *child*.  It returns:

    - ``SUCCESS`` once *child* has succeeded for every item, and at once for
      an empty work list, without ticking *child*.
    - ``FAILURE`` at the first item whose *child* fails; later items are not
      visited.  *child* keeps its ``FAILURE``, so the run's failure reason
      is the failed item's (``BTBridge.get_failure_reason`` follows it).

    It never returns ``RUNNING`` (BT-18-011): a *child* that does raises
    :class:`~vultron.errors.VultronWiringError`, and later items are not
    visited.

    *item_key* is put back to its state before the tick (absent, ``None`` or
    another value) when each tick ends: on success, on failure, when *child*
    returns ``RUNNING`` or raises, and when a parent stops the tick at the
    loop.  It holds an item only while *child* ticks on it.

    Args:
        child: The one fixed subtree; it reads each item from *item_key*.
        work_list_key: The bare key an upstream node writes the work list
            to.
        item_key: The bare key the loop writes each item to, read by
            *child*.  Name it per BTND-03-004 when the same key could carry
            another tree's item.
        name: Node name; defaults to ``WorkListLoop(<item_key>)``.

    Raises:
        ValueError: A key is empty or ``/``-prefixed, or the two keys are the
            same key.
        VultronWiringError: On a tick, the work list is missing or not a
            list, the loop was not set up, or *child* returned ``RUNNING``.
    """

    # py_trees types ``Behaviour.logger`` as its own logger class; nodes
    # rebind it to a stdlib logger (``node_logger``).
    logger: logging.Logger

    def __init__(
        self,
        child: py_trees.behaviour.Behaviour,
        *,
        work_list_key: str,
        item_key: str,
        name: str | None = None,
    ) -> None:
        where = name or f"WorkListLoop({item_key})"
        self._work_list_key = _require_bare_key(
            work_list_key, "work list", where
        )
        self._item_key = _require_bare_key(item_key, "item", where)
        if work_list_key == item_key:
            raise ValueError(
                f"{where}: the work list and the item share the key"
                f" {item_key!r}; the first item would replace the list"
            )
        super().__init__(name=where, child=child)
        self.logger = node_logger(self)
        self._blackboard: py_trees.blackboard.Client | None = None
        self._items: tuple[Any, ...] = ()
        self._index = 0

    @property
    def work_list_key(self) -> str:
        """The bare key the loop reads its work list from."""
        return self._work_list_key

    @property
    def item_key(self) -> str:
        """The bare key the loop writes each item to."""
        return self._item_key

    @property
    def stopped_at(self) -> int | None:
        """The index of the item the last tick stopped at, ``None`` if none.

        ``None`` once *child* has succeeded for every item.  After a tick
        that ended in ``FAILURE``, the index of the item *child* failed on,
        so the node holding the loop can name that item in its own reason.
        """
        if self._index >= len(self._items):
            return None
        return self._index

    def setup(self, **kwargs: Any) -> None:
        """Declare the work-list read and the item write (BTND-03-001)."""
        super().setup(**kwargs)
        self._blackboard = self.attach_blackboard_client(name=self.name)
        self._blackboard.register_key(
            key=self._work_list_key, access=Access.READ
        )
        self._blackboard.register_key(key=self._item_key, access=Access.WRITE)

    def initialise(self) -> None:
        """Fix the run's work list and start at its first item."""
        self._items = self._read_work_list()
        self._index = 0
        self.logger.debug(
            "%s: %d item(s) on '%s'",
            self.name,
            len(self._items),
            self._work_list_key,
        )

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        self.initialise()
        storage = py_trees.blackboard.Blackboard.storage
        saved = snapshot_keys(storage, [self._item_key])
        try:
            yield from self._tick_items()
        finally:
            restore_keys(storage, saved)
        new_status = self.update()
        self.stop(new_status)
        self.status = new_status
        yield self

    def _tick_items(self) -> Iterator[py_trees.behaviour.Behaviour]:
        """Tick *child* on each item in turn until one fails.

        Raises:
            VultronWiringError: *child* returned ``RUNNING`` (BT-18-011).
        """
        client = self._client()
        while self._index < len(self._items):
            client.set(self._item_key, self._items[self._index])
            yield from self.decorated.tick()
            if self.decorated.status == Status.RUNNING:
                raise VultronWiringError(
                    f"{self.name}: '{self.decorated.name}' returned RUNNING"
                    f" on item {self._index + 1} of {len(self._items)}; a"
                    " node answers SUCCESS or FAILURE within one tick"
                    " (BT-18-011, ADR-0080)"
                )
            if self.decorated.status != Status.SUCCESS:
                return
            self._index += 1

    def update(self) -> Status:
        """The loop's status from where :meth:`_tick_items` stopped."""
        if self._index >= len(self._items):
            self.feedback_message = ""
            return Status.SUCCESS
        self.feedback_message = (
            f"item {self._index + 1} of {len(self._items)}:"
            f" {self.decorated.feedback_message or self.decorated.name}"
        )
        self.logger.debug(
            "%s: stopped at %s", self.name, self.feedback_message
        )
        return Status.FAILURE

    def _client(self) -> py_trees.blackboard.Client:
        if self._blackboard is None:
            raise VultronWiringError(
                f"{self.name}: ticked before setup(), so its blackboard keys"
                " are not declared (BTND-03-001)"
            )
        return self._blackboard

    def _read_work_list(self) -> tuple[Any, ...]:
        """The work list as a tuple.

        Raises:
            VultronWiringError: The key holds no list: absent, ``None``, a
                string, or not a sequence.  An upstream node that should
                have written it did not, which is a composition fault, never
                a protocol outcome; an empty list is written as ``[]``.
        """
        work_list = value_if_set(self._client(), self._work_list_key)
        if not isinstance(work_list, Sequence) or isinstance(
            work_list, (str, bytes)
        ):
            raise VultronWiringError(
                f"{self.name}: '{self._work_list_key}' holds no work list"
                f" ({type(work_list).__name__}); the node ahead of the loop"
                " must write one, [] when there is nothing to do"
                " (BT-25-002)"
            )
        return tuple(work_list)
