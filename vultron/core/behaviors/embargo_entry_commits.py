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

"""Trial-apply embargo entries, commit them in the act's tree, then save.

The CASE_MANAGER never edits its case directly (ADR-0124).  An embargo act
and its consequences reach the case file as ledger entries: the act's own,
which carries any register step, then one CASE_MANAGER ``Create`` or
``Update(EmbargoConsent)`` per consent row the act changes (ADR-0122,
CLP-07-013).  A node that records such an act is a
:class:`ComposesEmbargoEntryCommits`.  Its step decides and hands the
entries, in commit order, to :meth:`~ComposesEmbargoEntryCommits._plan_embargo_entries`,
which:

1. **Trial-applies** every entry's change to a copy of the case file through
   the one apply function
   (:func:`~vultron.core.models.embargo_apply.apply_embargo_change`).  A
   refusal raises :class:`~vultron.errors.VultronEntryRefusedError` in the
   step, before anything is committed or saved.
2. Publishes the entries that commit as the work list the node's
   :class:`~vultron.core.behaviors.work_list_loop.WorkListLoop` commits,
   one commit subtree tick per entry, after the step (BT-25-002).  An entry
   already committed (a received act's own entry, committed by the guarded
   commit) changes the case file but has no commit step.
3. **Saves** the case file the trial produced, once every entry has
   committed.

The read, the trial, every commit and the save run in the node's one
DataLayer transaction, so no other writer changes the case between the
trial and the commit, and a failure anywhere keeps nothing the act wrote
(CLP-07-015, ADR-0146).  Inside an
:class:`~vultron.core.behaviors.act_transaction.ActTransaction` it is part
of the enclosing act.

It sits outside the ``embargo`` package, as
:mod:`~vultron.core.behaviors.embargo_case_file` does, so that
:mod:`~vultron.core.behaviors.case_manager_commit` can build on it without
loading that package, whose nodes import it.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, cast

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.embargo_case_file import (
    read_embargo_case_file,
    save_case_file,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.commit_entries import (
    ComposesLedgerCommits,
    PlannedLedgerEntry,
)
from vultron.core.models.embargo_apply import (
    EmbargoCaseFile,
    EmbargoChange,
    apply_embargo_change,
)
from vultron.core.ports.case_persistence import CasePersistence


@dataclass(frozen=True)
class PlannedEmbargoEntry:
    """One entry the CASE_MANAGER has decided to commit, and what it changes.

    *change* is what applying the entry writes; ``None`` for an act whose own
    activity changes no embargo object, such as an ``Accept`` of an embargo
    Invite, whose consent row follows as its own entry.  *commit* builds the
    entry when the work-list loop reaches it; ``None`` when the entry is
    already committed, as a received act's own entry is.
    """

    change: EmbargoChange | None
    commit: PlannedLedgerEntry | None = None


def trial_apply(
    case_file: EmbargoCaseFile, changes: Sequence[EmbargoChange | None]
) -> list[EmbargoCaseFile]:
    """The case file after each of *changes*, applied in order to a copy.

    A ``None`` change (an entry that changes no embargo object) leaves the
    case file as the change before it left it.

    Raises:
        VultronEntryRefusedError: a change does not apply; nothing is
            written, and *case_file* is left as it was.
    """
    states: list[EmbargoCaseFile] = []
    current = case_file
    for change in changes:
        if change is not None:
            current = apply_embargo_change(current, change)
        states.append(current)
    return states


class ComposesEmbargoEntryCommits(ComposesLedgerCommits, StateWriteCapable):
    """A node whose act commits embargo entries and applies them by copying.

    The step calls :meth:`_plan_embargo_entries` once; the loop commits the
    entries after it, and :meth:`_after_commit` saves the trial's case file
    and then runs :meth:`_after_embargo_entries`, the node's own writes once
    its entries stand; a message the step gave
    :meth:`_report_once_committed` is reported only once that succeeds.  A
    step that plans nothing commits and saves nothing.  It saves case and
    participant state, so it carries the
    :class:`~vultron.core.behaviors.state_write_capable.StateWriteCapable`
    marker (RSH-08-003).
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._case_file_change: (
            tuple[EmbargoCaseFile, EmbargoCaseFile] | None
        ) = None
        self._committed_report: str | None = None

    def _plan_embargo_entries(
        self, case_id: str, entries: Sequence[PlannedEmbargoEntry]
    ) -> EmbargoCaseFile:
        """Trial-apply *entries* to case *case_id*; commit and save them next.

        *entries* are one act and its consequences, in commit order.
        Returns the case file the save will write.

        Raises:
            VultronEntryRefusedError: the trial refused an entry; nothing is
                planned.
            VultronOwnRecordMissingError: the store holds no case *case_id*
                (:func:`read_embargo_case_file`).
            VultronWiringError: the step already planned its entries.
        """
        datalayer = cast(CasePersistence, self.datalayer)
        before = read_embargo_case_file(datalayer, case_id)
        states = trial_apply(before, [entry.change for entry in entries])
        applied = states[-1] if states else before
        self._publish_entries(
            [entry.commit for entry in entries if entry.commit is not None]
        )
        self._case_file_change = (before, applied)
        return applied

    def _report_once_committed(self, message: str) -> None:
        """Report *message* as the node's feedback, at INFO, once its
        entries have committed, the case file is saved and
        :meth:`_after_embargo_entries` succeeded.

        A refused or failed commit rolls the act back, so the node never
        reports a change the ledger did not keep.
        """
        self._committed_report = message

    def _after_embargo_entries(self) -> Status:
        """The node's writes once its entries are committed and applied."""
        return Status.SUCCESS

    def _after_commit(self) -> Status:
        change, self._case_file_change = self._case_file_change, None
        if change is not None:
            save_case_file(cast(CasePersistence, self.datalayer), *change)
        status = self._after_embargo_entries()
        report, self._committed_report = self._committed_report, None
        if status == Status.SUCCESS and report is not None:
            self.feedback_message = report
            self.logger.info("%s: %s", self.name, report)
        return status

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        self._case_file_change = None
        self._committed_report = None
        yield from super().tick()


__all__ = [
    "ComposesEmbargoEntryCommits",
    "PlannedEmbargoEntry",
    "trial_apply",
]
