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
"""Commit planned embargo entries in a test, as the node planning them would.

:func:`commit_embargo_entries` runs one
:class:`~vultron.core.behaviors.embargo_entry_commits.ComposesEmbargoEntryCommits`
node through a ``BTBridge``: the trial, the work-list loop over the commit
subtree and the save are one act (ADR-0146, BT-25-002).  An exception that
escaped the node is raised again, so a test can assert its type.
"""

from collections.abc import Iterator, Sequence
from typing import Any

import py_trees
from py_trees.common import Status

from test.support.act_runner import run_tree
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.core.behaviors.bridge.bt_bridge import BTBridge
from vultron.core.behaviors.embargo_entry_commits import (
    ComposesEmbargoEntryCommits,
    PlannedEmbargoEntry,
)
from vultron.core.models.embargo_apply import EmbargoCaseFile


class _CommitPlannedEmbargoEntries(ComposesEmbargoEntryCommits):
    """Plans the given entries, and keeps what escaped its own tick."""

    def __init__(
        self, case_id: str, entries: Sequence[PlannedEmbargoEntry]
    ) -> None:
        super().__init__(name="CommitPlannedEmbargoEntries")
        self._case_id = case_id
        self._entries = list(entries)
        self.applied: EmbargoCaseFile | None = None
        self.raised: Exception | None = None

    def update(self) -> Status:
        self.applied = self._plan_embargo_entries(self._case_id, self._entries)
        return Status.SUCCESS

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        try:
            yield from super().tick()
        except Exception as error:
            self.raised = error
            raise


def commit_embargo_entries(
    datalayer: SqliteDataLayer,
    actor_id: str,
    case_id: str,
    entries: Sequence[PlannedEmbargoEntry],
    **bridge_kwargs: Any,
) -> EmbargoCaseFile:
    """Commit and apply *entries* to case *case_id* as *actor_id*'s one act.

    Returns the case file the act saved.

    Raises:
        Exception: what escaped the node, as it was raised.
        AssertionError: the run failed without an exception.
    """
    node = _CommitPlannedEmbargoEntries(case_id, entries)
    result = run_tree(
        BTBridge(datalayer=datalayer),
        node,
        actor_id=actor_id,
        sync_port=SyncActivityAdapter(datalayer),
        **bridge_kwargs,
    )
    if node.raised is not None:
        raise node.raised
    assert result.status == Status.SUCCESS, result.feedback_message
    assert node.applied is not None
    return node.applied


__all__ = ["commit_embargo_entries"]
