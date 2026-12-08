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

A work-list item is a ready :class:`LedgerEntryToCommit`, or a
:class:`PlannedLedgerEntry` whose ``build`` runs just before that item's
commit, after every earlier entry has committed, so an entry can depend on
what the commits before it wrote; its ``on_commit`` runs once its entry has
committed.  Both run inside the node's one transaction.  A plan may mark
its build's refusal as the entry's (``refused_build_fails``): the loop then
stops there as at a refused commit.
"""

from collections.abc import Callable, Iterator, Sequence
from typing import Any

import py_trees
from py_trees.common import Access, Status
from pydantic import BaseModel, ConfigDict

from vultron.core.behaviors.blackboard_read import value_if_set
from vultron.core.behaviors.blackboard_scope import (
    restore_keys,
    snapshot_keys,
)
from vultron.core.behaviors.sync.commit_tree import (
    ComposesLedgerCommit,
    create_commit_log_entry_tree,
)
from vultron.core.behaviors.sync.ledger_entry_input import (
    LedgerEntryScope,
    LedgerEntryToCommit,
)
from vultron.core.behaviors.work_list_loop import WorkListLoop
from vultron.errors import (
    VultronBTInternalError,
    VultronRefusalError,
    VultronWiringError,
)

#: The work list of entries a :class:`ComposesLedgerCommits` node commits.
LEDGER_ENTRIES_TO_COMMIT_KEY = "ledger_entries_to_commit"

#: The work-list item the loop hands its step: an entry, or its plan.
PLANNED_LEDGER_ENTRY_KEY = "planned_ledger_entry"


class PlannedLedgerEntry(BaseModel):
    """A work-list entry built only when its turn to commit comes.

    Attributes:
        build: Returns the entry.  Called just before the entry's commit,
            after every earlier entry in the list has committed; a raise is
            the act's internal error, unless *refused_build_fails*.
        on_commit: Called with the built entry once it has committed;
            ``None`` for nothing to do.
        refused_build_fails: Whether a ``VultronRefusalError`` from *build*
            stops the loop at this entry as a refused commit does, its
            message the reason, rather than being the act's internal error.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    build: Callable[[], LedgerEntryToCommit]
    on_commit: Callable[[LedgerEntryToCommit], None] | None = None
    refused_build_fails: bool = False


class _PlaceLedgerEntryNode(py_trees.behaviour.Behaviour):
    """Hand the current item's entry to the commit subtree after it.

    A ready entry is handed over as it is; a :class:`PlannedLedgerEntry` is
    built first.  Each entry handed over is appended to :attr:`built`.  A
    plan whose build is refused, when it says so, fails here
    (``refused_build_fails``).

    Raises:
        VultronWiringError: the item is neither.
    """

    def __init__(self) -> None:
        super().__init__(name="PlaceLedgerEntry")
        self.built: list[LedgerEntryToCommit] = []
        self.current: PlannedLedgerEntry | None = None
        self._blackboard: py_trees.blackboard.Client | None = None

    def setup(self, **kwargs: Any) -> None:
        self._blackboard = self.attach_blackboard_client(name=self.name)
        self._blackboard.register_key(
            key=PLANNED_LEDGER_ENTRY_KEY, access=Access.READ
        )

    def update(self) -> Status:
        if self._blackboard is None:
            raise VultronWiringError(
                f"{self.name}: ticked before setup() (BTND-03-001)"
            )
        item = value_if_set(self._blackboard, PLANNED_LEDGER_ENTRY_KEY)
        self.current = item if isinstance(item, PlannedLedgerEntry) else None
        self.feedback_message = ""
        if self.current is not None:
            try:
                item = self.current.build()
            except VultronRefusalError as exc:
                if not self.current.refused_build_fails:
                    raise
                self.feedback_message = str(exc)
                return Status.FAILURE
        if not isinstance(item, LedgerEntryToCommit):
            raise VultronWiringError(
                f"{self.name}: work-list item is a {type(item).__name__},"
                " not a LedgerEntryToCommit or PlannedLedgerEntry"
            )
        LedgerEntryScope.publish(item)
        self.built.append(item)
        return Status.SUCCESS


class _OnEntryCommittedNode(py_trees.behaviour.Behaviour):
    """Run the committed item's ``on_commit``, when it has one."""

    def __init__(self, place: _PlaceLedgerEntryNode) -> None:
        super().__init__(name="OnLedgerEntryCommitted")
        self._place = place

    def update(self) -> Status:
        planned = self._place.current
        if planned is not None and planned.on_commit is not None:
            planned.on_commit(self._place.built[-1])
        return Status.SUCCESS


def create_commit_log_entries_loop() -> WorkListLoop:
    """The commit subtree under a loop over ``/ledger_entries_to_commit``.

    Per item: place (or build) the entry, commit it, then run its
    ``on_commit``.  Each entry is committed in list order under its own
    index; the first entry the subtree does not commit stops the loop, and
    no later item is built or tried
    (:class:`~vultron.core.behaviors.work_list_loop.WorkListLoop`).
    """
    place = _PlaceLedgerEntryNode()
    return WorkListLoop(
        py_trees.composites.Sequence(
            name="CommitPlannedLogEntry",
            memory=False,
            children=[
                place,
                create_commit_log_entry_tree(),
                _OnEntryCommittedNode(place),
            ],
        ),
        work_list_key=LEDGER_ENTRIES_TO_COMMIT_KEY,
        item_key=PLANNED_LEDGER_ENTRY_KEY,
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
      :meth:`_refused_entry` and :meth:`_refused_index`; so does a plan's
      refused build that says it fails (``refused_build_fails``), with
      :meth:`_refused_entry` ``None``, as nothing was built;
    - :meth:`_after_commit` runs once every entry has committed, and also
      when the step published an empty list.

    A step that publishes no list commits nothing.  The work list is put
    back as the tick found it when the tick ends, so no list outlives the
    node that wrote it.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._published: tuple[
            LedgerEntryToCommit | PlannedLedgerEntry, ...
        ] = ()

    def _build_commit_child(self) -> py_trees.behaviour.Behaviour:
        """The loop over the commit subtree, the node's one child."""
        return create_commit_log_entries_loop()

    def _publish_entries(
        self, entries: Sequence[LedgerEntryToCommit | PlannedLedgerEntry]
    ) -> None:
        """Hand *entries* to the loop, to commit in this order.

        An item may be a :class:`PlannedLedgerEntry`, built when its turn
        comes.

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

    @staticmethod
    def _sent_at_its_turn(
        activity_id: str, send: Callable[[], LedgerEntryToCommit]
    ) -> PlannedLedgerEntry:
        """The entry recording activity *activity_id*, sent at its turn.

        *send* builds the activity under *activity_id*, queues it and
        returns the entry recording it.  The loop calls it when it reaches
        the entry: after every earlier entry committed and right before this
        one does (ADR-0119), in the node's transaction, so the activity
        states the ledger tail its sender holds then (SYNC-18-002), and a
        refused commit takes the stored and queued activity back with it
        (OX-03-002, ADR-0146).

        Raises (from the loop):
            VultronBTInternalError: *send* built the activity under another
                id; the entries planned to follow it name *activity_id*.
        """

        def _build() -> LedgerEntryToCommit:
            entry = send()
            if entry.object_id != activity_id:
                raise VultronBTInternalError(
                    f"the activity planned as '{activity_id}' was built as"
                    f" '{entry.object_id}'"
                )
            return entry

        return PlannedLedgerEntry(build=_build)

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
        """The entry the loop stopped at, ``None`` when it stopped at none.

        A planned entry is the one its ``build`` returned.
        """
        index = self._refused_index()
        built = self._place().built
        return (
            built[index] if index is not None and index < len(built) else None
        )

    def _place(self) -> _PlaceLedgerEntryNode:
        for node in self.children[0].iterate():
            if isinstance(node, _PlaceLedgerEntryNode):
                return node
        raise VultronWiringError(f"{self.name}: its loop has no place step")

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        storage = py_trees.blackboard.Blackboard.storage
        saved = snapshot_keys(storage, [LEDGER_ENTRIES_TO_COMMIT_KEY])
        self._published = ()
        self._place().built.clear()
        try:
            yield from super().tick()
        finally:
            restore_keys(storage, saved)


__all__ = [
    "LEDGER_ENTRIES_TO_COMMIT_KEY",
    "PLANNED_LEDGER_ENTRY_KEY",
    "ComposesLedgerCommits",
    "PlannedLedgerEntry",
    "create_commit_log_entries_loop",
]
