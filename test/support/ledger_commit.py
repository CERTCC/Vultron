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
"""Drive the one commit subtree in a test (BT-25-003).

- :func:`seeded_commit_tree`: the fixed subtree behind a node that publishes
  one entry, as the node ahead of it does in production.
- :class:`StubCommit` and :func:`stub_commit_of`: stand in for a
  :class:`~vultron.core.behaviors.sync.commit_tree.ComposesLedgerCommit`
  node's commit child, recording each entry the node handed it.
"""

from typing import Any

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.sync.commit_tree import (
    ComposesLedgerCommit,
    create_commit_log_entry_tree,
)
from vultron.core.behaviors.sync.ledger_entry_input import (
    LedgerEntryScope,
    LedgerEntryToCommit,
    held_ledger_entry,
)


class PublishEntry(py_trees.behaviour.Behaviour):
    """Write one fixed entry to ``/ledger_entry_to_commit`` and succeed."""

    def __init__(self, entry: LedgerEntryToCommit) -> None:
        super().__init__(name="PublishEntry")
        self.entry = entry

    def update(self) -> Status:
        LedgerEntryScope.publish(self.entry)
        return Status.SUCCESS


def seeded_commit_tree(**entry: Any) -> py_trees.behaviour.Behaviour:
    """The commit subtree, run after a node that publishes *entry*.

    *entry* is :class:`LedgerEntryToCommit`'s fields.
    """
    return py_trees.composites.Sequence(
        name="SeededCommit",
        memory=False,
        children=[
            PublishEntry(LedgerEntryToCommit(**entry)),
            create_commit_log_entry_tree(),
        ],
    )


class StubCommit(py_trees.behaviour.Behaviour):
    """A commit child that records the held entry and returns *status*."""

    def __init__(
        self, status: Status = Status.SUCCESS, feedback: str = ""
    ) -> None:
        super().__init__(name="StubCommit")
        self._result = status
        self._feedback = feedback
        self.entries: list[LedgerEntryToCommit] = []

    def update(self) -> Status:
        entry = held_ledger_entry()
        assert entry is not None, "the node published no entry"
        self.entries.append(entry)
        self.feedback_message = self._feedback
        return self._result


def stub_commit_of(
    node: ComposesLedgerCommit,
    status: Status = Status.SUCCESS,
    feedback: str = "",
) -> StubCommit:
    """Replace *node*'s commit child with a :class:`StubCommit`; return it."""
    stub = StubCommit(status, feedback)
    stub.parent = node
    node.children = [stub]
    return stub


__all__ = [
    "PublishEntry",
    "StubCommit",
    "seeded_commit_tree",
    "stub_commit_of",
]
