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

"""Commit a run-time number of ledger entries inside the act's own tree.

A node whose act ends in several ledger entries, as many as its data holds,
writes them as a work list on ``/ledger_entries_to_commit``.  A
:class:`~vultron.core.behaviors.work_list_loop.WorkListLoop` then hands each
entry in turn to the one fixed commit subtree
(:func:`~vultron.core.behaviors.sync.commit_tree.create_commit_log_entry_tree`)
on ``/ledger_entry_to_commit`` (BT-25-002, BT-25-003).  The tree keeps one
shape whatever the count, and no node runs a tree of its own (BT-25-001,
ADR-0207).

:class:`ComposesLedgerCommits` is the node shape: the
:class:`~vultron.core.behaviors.sync.commit_tree.ComposesLedgerCommit` tick
(the node's step, the commit, then :meth:`_after_commit`, in one DataLayer
transaction, ADR-0146), with the loop as its one child.
"""

from collections.abc import Iterator, Sequence
from typing import Any

import py_trees

from vultron.core.behaviors.blackboard_scope import (
    restore_keys,
    snapshot_keys,
)
from vultron.core.behaviors.sync.commit_tree import (
    ComposesLedgerCommit,
    create_commit_log_entry_tree,
)
from vultron.core.behaviors.sync.ledger_entry_input import (
    LEDGER_ENTRY_TO_COMMIT_KEY,
    LedgerEntryToCommit,
)
from vultron.core.behaviors.work_list_loop import WorkListLoop
from vultron.errors import VultronWiringError

#: The work list of entries a :class:`ComposesLedgerCommits` node commits.
LEDGER_ENTRIES_TO_COMMIT_KEY = "ledger_entries_to_commit"


def create_commit_log_entries_loop() -> WorkListLoop:
    """The commit subtree under a loop over ``/ledger_entries_to_commit``.

    Each entry is committed in list order under its own index; the first
    entry the subtree does not commit stops the loop, and no later entry is
    tried (:class:`~vultron.core.behaviors.work_list_loop.WorkListLoop`).
    """
    return WorkListLoop(
        create_commit_log_entry_tree(),
        work_list_key=LEDGER_ENTRIES_TO_COMMIT_KEY,
        item_key=LEDGER_ENTRY_TO_COMMIT_KEY,
        name="CommitLogEntries",
    )


class ComposesLedgerCommits(ComposesLedgerCommit):
    """A node whose act ends in a commit of each entry it authors.

    :meth:`update` authors the entries and hands them over, in commit order,
    with :meth:`_publish_entries`; the loop then commits each through the
    one commit subtree, in the act's own tree (BT-25-001).  As for
    :class:`~vultron.core.behaviors.sync.commit_tree.ComposesLedgerCommit`:

    - an internal error on any entry raises out of the tick, so it is the
      act's internal error (ADR-0095);
    - the first entry the ledger refuses stops the loop, rolls back
      everything the tick wrote, the entries committed before it included,
      and goes to :meth:`_on_commit_refused`, which can name it through
      :meth:`_refused_entry` and :meth:`_refused_index`;
    - :meth:`_after_commit` runs once every entry has committed, and also
      when the step published an empty list.

    A step that publishes no list commits nothing.  The work list is put
    back as the tick found it when the tick ends, so no list outlives the
    node that wrote it.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        loop = create_commit_log_entries_loop()
        loop.parent = self
        self.children = [loop]
        self._published: tuple[LedgerEntryToCommit, ...] = ()

    def _publish_entries(self, entries: Sequence[LedgerEntryToCommit]) -> None:
        """Hand *entries* to the loop, to commit in this order.

        Raises:
            VultronWiringError: the step already published in this tick.
        """
        if self._entry_published:
            raise VultronWiringError(
                f"{self.name}: a second work list was published in one tick;"
                " it would replace the first"
            )
        self._published = tuple(entries)
        py_trees.blackboard.Blackboard.storage[
            f"/{LEDGER_ENTRIES_TO_COMMIT_KEY}"
        ] = list(self._published)
        self._entry_published = True

    def _publish_entry(self, entry: LedgerEntryToCommit) -> None:
        """Hand one entry to the loop, as a work list of one."""
        self._publish_entries([entry])

    def _refused_index(self) -> int | None:
        """The index of the entry the loop stopped at, ``None`` if none.

        Read from :meth:`_on_commit_refused`, which runs before the loop is
        reset.
        """
        loop = self.children[0]
        index = loop.stopped_at if isinstance(loop, WorkListLoop) else None
        if index is None or index >= len(self._published):
            return None
        return index

    def _refused_entry(self) -> LedgerEntryToCommit | None:
        """The entry the loop stopped at, ``None`` when it stopped at none."""
        index = self._refused_index()
        return None if index is None else self._published[index]

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        storage = py_trees.blackboard.Blackboard.storage
        saved = snapshot_keys(storage, [LEDGER_ENTRIES_TO_COMMIT_KEY])
        self._published = ()
        try:
            yield from super().tick()
        finally:
            restore_keys(storage, saved)


__all__ = [
    "LEDGER_ENTRIES_TO_COMMIT_KEY",
    "ComposesLedgerCommits",
    "create_commit_log_entries_loop",
]
