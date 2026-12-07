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

"""The entry the fixed commit subtree records, read from the blackboard.

The commit subtree (:func:`~vultron.core.behaviors.sync.commit_tree
.create_commit_log_entry_tree`) is built once, with no entry baked into it
(BT-25-003).  The node ahead of it writes the entry to
``/ledger_entry_to_commit`` as one :class:`LedgerEntryToCommit`: the case,
the object, the semantic type, the payload snapshot and the freshness
choice.  The subtree reads it there:

- :class:`LedgerEntryScope` seeds ``/case_id``, ``/object_id`` and
  ``/payload_snapshot`` from it for the subtree's tick, puts back what each
  key held when the tick ends, and consumes the entry, so a later commit in
  the same act never records it twice.
- :class:`CheckEntryFreshnessNode` checks the ledger's freshness unless the
  entry waives it.
- :class:`CreateEntryLogEntryNode` labels the entry with its semantic type.
"""

from collections.abc import Iterator
from typing import Any

import py_trees
from py_trees.common import Status
from pydantic import BaseModel, ConfigDict

from vultron.core.behaviors.act_keys import (
    CASE_ID,
    OBJECT_ID,
    PAYLOAD_SNAPSHOT,
)
from vultron.core.behaviors.blackboard_scope import (
    restore_keys,
    snapshot_keys,
)
from vultron.core.behaviors.sync.nodes.chain import CreateLogEntryNode
from vultron.core.behaviors.sync.nodes.conditions import (
    CheckLedgerFreshnessNode,
)
from vultron.errors import VultronWiringError
from vultron.primitives import NonEmptyString

#: The blackboard key the node ahead of the commit subtree writes its entry to.
LEDGER_ENTRY_TO_COMMIT_KEY = "ledger_entry_to_commit"
_LEDGER_ENTRY_TO_COMMIT_PATH = f"/{LEDGER_ENTRY_TO_COMMIT_KEY}"


class LedgerEntryToCommit(BaseModel):
    """One ledger entry for the commit subtree to record.

    Attributes:
        case_id: The case whose ledger records the entry.
        object_id: The entry's ``log_object_id``.
        semantic_type: The semantic the entry records the object as.
        payload_snapshot: The activity the entry records, verbatim
            (CLP-07-011); ``None`` when the commit has none to record.
        check_freshness: ``False`` skips the gapped-prefix check
            (SYNC-10-001/002), which only the case-closure commits do, so a
            gapped prefix does not block closure (CM-23-002).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: NonEmptyString
    object_id: NonEmptyString
    semantic_type: NonEmptyString
    payload_snapshot: dict[str, Any] | None = None
    check_freshness: bool = True


def _aliases(key: str) -> tuple[str, str]:
    return key, f"/{key}"


def held_ledger_entry() -> LedgerEntryToCommit | None:
    """The entry on ``/ledger_entry_to_commit``, or ``None`` when none is."""
    storage = py_trees.blackboard.Blackboard.storage
    for alias in reversed(_aliases(LEDGER_ENTRY_TO_COMMIT_KEY)):
        if alias in storage:
            value = storage[alias]
            if value is None:
                return None
            if not isinstance(value, LedgerEntryToCommit):
                raise VultronWiringError(
                    f"'{_LEDGER_ENTRY_TO_COMMIT_PATH}' holds a"
                    f" {type(value).__name__}, not a LedgerEntryToCommit"
                )
            return value
    return None


def consume_ledger_entry() -> None:
    """Take the held entry off ``/ledger_entry_to_commit``."""
    storage = py_trees.blackboard.Blackboard.storage
    for alias in _aliases(LEDGER_ENTRY_TO_COMMIT_KEY):
        storage.pop(alias, None)


def require_held_ledger_entry(where: str) -> LedgerEntryToCommit:
    """The entry on ``/ledger_entry_to_commit``.

    Raises:
        VultronWiringError: no node ahead of the commit wrote one.  A commit
            with nothing to record is a composition fault, never a refusal
            (BT-25-008).
    """
    entry = held_ledger_entry()
    if entry is None:
        raise VultronWiringError(
            f"{where}: nothing wrote '{_LEDGER_ENTRY_TO_COMMIT_PATH}', so the"
            " commit has no entry to record (BT-25-003)"
        )
    return entry


class LedgerEntryScope(py_trees.decorators.Decorator):
    """Decorator: tick *child* with the held entry's keys seeded from it.

    Reads the :class:`LedgerEntryToCommit` on ``/ledger_entry_to_commit``,
    seeds ``/case_id``, ``/object_id`` and ``/payload_snapshot`` from it (the
    last left unset when the entry has no payload), and ticks *child*.  When
    the tick ends, on every outcome, each seeded key is put back as it was
    and the entry is consumed, so the act's own values reach the nodes after
    the commit and no later commit can record the same entry again.

    Raises:
        VultronWiringError: no entry is held (:func:`require_held_ledger_entry`).
    """

    def __init__(self, child: py_trees.behaviour.Behaviour, name: str) -> None:
        super().__init__(name=name, child=child)

    @staticmethod
    def publish(to_commit: LedgerEntryToCommit) -> None:
        """Write *to_commit* to ``/ledger_entry_to_commit``, for a scope to read.

        The node ahead of the commit subtree calls this at tick time.
        """
        py_trees.blackboard.Blackboard.storage[
            _LEDGER_ENTRY_TO_COMMIT_PATH
        ] = to_commit

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        entry = require_held_ledger_entry(self.name)
        storage = py_trees.blackboard.Blackboard.storage
        saved = snapshot_keys(
            storage, [CASE_ID.name, OBJECT_ID.name, PAYLOAD_SNAPSHOT.name]
        )
        storage[CASE_ID.path] = entry.case_id
        storage[OBJECT_ID.path] = entry.object_id
        for alias in _aliases(PAYLOAD_SNAPSHOT.name):
            storage.pop(alias, None)
        if entry.payload_snapshot is not None:
            storage[PAYLOAD_SNAPSHOT.path] = entry.payload_snapshot
        try:
            yield from super().tick()
        finally:
            restore_keys(storage, saved)
            consume_ledger_entry()

    def update(self) -> Status:
        self.feedback_message = self.decorated.feedback_message
        return self.decorated.status


class _ReadsHeldEntry:
    """The read both entry-reading nodes share."""

    name: str

    def _entry(self) -> LedgerEntryToCommit:
        return require_held_ledger_entry(self.name)


class CheckEntryFreshnessNode(_ReadsHeldEntry, CheckLedgerFreshnessNode):
    """:class:`CheckLedgerFreshnessNode`, unless the held entry waives it.

    An entry whose ``check_freshness`` is ``False`` passes without the check
    (CM-23-002); every other entry is checked as the base class checks it.
    """

    def update(self) -> Status:
        entry = self._entry()
        if not entry.check_freshness:
            self.logger.debug(
                "%s: the '%s' entry for case '%s' waives the freshness check"
                " (CM-23-002)",
                self.name,
                entry.semantic_type,
                entry.case_id,
            )
            return Status.SUCCESS
        return super().update()


class CreateEntryLogEntryNode(_ReadsHeldEntry, CreateLogEntryNode):
    """:class:`CreateLogEntryNode` labelled with the held entry's semantic type."""

    def __init__(self, name: str | None = None) -> None:
        # No semantic type of its own: each tick reads the held entry's.
        super().__init__("", name=name)

    def update(self) -> Status:
        self.semantic_type = self._entry().semantic_type
        return super().update()


__all__ = [
    "LEDGER_ENTRY_TO_COMMIT_KEY",
    "CheckEntryFreshnessNode",
    "CreateEntryLogEntryNode",
    "LedgerEntryScope",
    "LedgerEntryToCommit",
    "consume_ledger_entry",
    "held_ledger_entry",
    "require_held_ledger_entry",
]
