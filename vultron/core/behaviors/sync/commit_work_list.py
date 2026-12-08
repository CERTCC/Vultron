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

"""Commit a run-time number of ledger entries inside the act's one tree.

A node whose act commits several entries (an act's own entry and the
consent rows it changes, an abandonment's cancel and each ``Undo``) does
not run a commit tree per entry (BT-25-001).  It holds one child: a
:class:`~vultron.core.behaviors.work_list_loop.WorkListLoop` over
:class:`CommitPlannedEntryNode`, whose own child is the fixed commit subtree
(:func:`~vultron.core.behaviors.sync.commit_tree.create_commit_log_entry_tree`).
The node's step writes the entries, in commit order, as the work list
(:meth:`ComposesLedgerEntryCommits._publish_entries`); the loop then commits
them one by one, in the same tick and the same transaction (BT-25-002,
ADR-0146, ADR-0207).

Each item is a :class:`PlannedLedgerEntry`: a builder the item node calls
when the item's turn comes, so an entry built from an earlier entry's id (a
consent row that names the row committed before it) is built after that
entry commits, as it was when each entry ran its own commit tree.

The loop stops at the first entry that does not commit; the entries after
it are not built.  A refusal rolls back everything the act wrote and goes to
the owning node's
:meth:`~vultron.core.behaviors.sync.commit_tree.ComposesLedgerCommit._on_commit_refused`,
which raises :class:`~vultron.errors.VultronLedgerCommitRefusedError` by
default.  An exception in any entry's build or commit is the act's own: it
leaves the tree with nothing carried across a hop (ADR-0095).
"""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.blackboard_scope import (
    restore_keys,
    snapshot_keys,
)
from vultron.core.behaviors.sync.commit_tree import ComposesLedgerCommit
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.behaviors.work_list_loop import WorkListLoop
from vultron.errors import VultronWiringError

#: The work list a :class:`ComposesLedgerEntryCommits` step writes.
PLANNED_LEDGER_ENTRIES_KEY = "planned_ledger_entries"
#: The item the loop hands :class:`CommitPlannedEntryNode`.
PLANNED_LEDGER_ENTRY_KEY = "planned_ledger_entry"


@dataclass(frozen=True)
class PlannedLedgerEntry:
    """One entry of a work list, built when the loop reaches it.

    *build* returns the entry to commit; it raises when the entry cannot be
    built, which is the act's internal error.  *on_commit*, when given, is
    called with the entry once it has committed, so a caller can report it
    or build a later entry from it.
    """

    build: Callable[[], LedgerEntryToCommit]
    on_commit: Callable[[LedgerEntryToCommit], None] | None = None

    @classmethod
    def of(cls, entry: LedgerEntryToCommit) -> PlannedLedgerEntry:
        """The planned commit of an entry already built."""
        return cls(build=lambda: entry)


def _held_planned_entry(where: str) -> PlannedLedgerEntry:
    """The item on ``/planned_ledger_entry``.

    Raises:
        VultronWiringError: the loop put no :class:`PlannedLedgerEntry`
            there, so the node runs outside its loop (BT-25-003).
    """
    held = py_trees.blackboard.Blackboard.storage.get(
        f"/{PLANNED_LEDGER_ENTRY_KEY}"
    )
    if not isinstance(held, PlannedLedgerEntry):
        raise VultronWiringError(
            f"{where}: '/{PLANNED_LEDGER_ENTRY_KEY}' holds a"
            f" {type(held).__name__}, not a PlannedLedgerEntry; the node"
            " runs only under its work-list loop (BT-25-003)"
        )
    return held


class CommitPlannedEntryNode(ComposesLedgerCommit):
    """The loop's subtree: build the held entry, commit it, report it.

    Reads the :class:`PlannedLedgerEntry` the loop wrote to
    ``/planned_ledger_entry`` (BT-25-003), builds it and publishes it to
    its own commit subtree.  Once the entry has committed it calls the
    item's ``on_commit``.  A refusal is a ``FAILURE`` carrying the ledger's
    reason, never a raise, so the loop stops there and the node that owns
    the work list decides what the refusal is.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._planned: PlannedLedgerEntry | None = None
        self._entry: LedgerEntryToCommit | None = None

    def update(self) -> Status:
        planned = _held_planned_entry(self.name)
        entry = planned.build()
        self._planned, self._entry = planned, entry
        self._publish_entry(entry)
        return Status.SUCCESS

    def _after_commit(self) -> Status:
        planned, entry = self._planned, self._entry
        self._planned = self._entry = None
        if (
            planned is not None
            and entry is not None
            and planned.on_commit is not None
        ):
            planned.on_commit(entry)
        return Status.SUCCESS

    def _on_commit_refused(self, reason: str) -> Status:
        self._planned = self._entry = None
        return Status.FAILURE


class ComposesLedgerEntryCommits(ComposesLedgerCommit):
    """A node whose act commits a run-time number of entries (BT-25-002).

    :class:`~vultron.core.behaviors.sync.commit_tree.ComposesLedgerCommit`
    with a :class:`~vultron.core.behaviors.work_list_loop.WorkListLoop` over
    :class:`CommitPlannedEntryNode` as its child.  The step publishes the
    work list with :meth:`_publish_entries`, in commit order; the loop
    commits each entry, and :meth:`_after_commit` runs once every one has
    committed, all in the act's one transaction.  A step that publishes an
    empty work list still reaches :meth:`_after_commit`.

    The work list is put back to its state before the tick when the tick
    ends, on every outcome, so no later run reads it.
    """

    def _create_commit_child(self) -> py_trees.behaviour.Behaviour:
        return WorkListLoop(
            CommitPlannedEntryNode(name="CommitPlannedEntry"),
            work_list_key=PLANNED_LEDGER_ENTRIES_KEY,
            item_key=PLANNED_LEDGER_ENTRY_KEY,
            name="CommitEachPlannedEntry",
        )

    def _publish_entries(self, entries: Sequence[PlannedLedgerEntry]) -> None:
        """Hand *entries*, in commit order, to the loop that follows the step.

        Raises:
            VultronWiringError: the step already published its work list
                this tick; a second would replace the first.
        """
        if self._entry_published:
            raise VultronWiringError(
                f"{self.name}: a second work list was published in one tick;"
                " it would replace the first"
            )
        py_trees.blackboard.Blackboard.storage[
            f"/{PLANNED_LEDGER_ENTRIES_KEY}"
        ] = list(entries)
        self._entry_published = True

    def _publish_entry(self, entry: LedgerEntryToCommit) -> None:
        """Publish *entry* as a work list of one."""
        self._publish_entries([PlannedLedgerEntry.of(entry)])

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        storage = py_trees.blackboard.Blackboard.storage
        saved = snapshot_keys(storage, [PLANNED_LEDGER_ENTRIES_KEY])
        try:
            yield from super().tick()
        finally:
            restore_keys(storage, saved)


__all__ = [
    "PLANNED_LEDGER_ENTRIES_KEY",
    "PLANNED_LEDGER_ENTRY_KEY",
    "CommitPlannedEntryNode",
    "ComposesLedgerEntryCommits",
    "PlannedLedgerEntry",
]
