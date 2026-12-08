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

"""Change the embargo part of a case by entries: decide, trial, commit, apply.

The CASE_MANAGER never edits its case directly (ADR-0124).  An embargo act
and its consequences reach the case file as ledger entries, one per
activity/object pair: the act's own activity, which carries any register
step, then one CASE_MANAGER ``Create`` or ``Update(EmbargoConsent)`` per
consent row the act changes (ADR-0122, CLP-07-013).  The caller **decides**
(guards, lifecycle logic and policy run before this module is reached) and
hands the result, as a list of :class:`PlannedEmbargoEntry` in commit
order, to a
:class:`~vultron.core.behaviors.embargo_entry_commits.ComposesEmbargoEntryCommits`
node, which trial-applies them, commits each through the work-list loop
over the commit subtree inside the act's one tree (BT-25-002), and only
then saves the case file the trial produced, all in one transaction
(CLP-07-015, ADR-0146).

:func:`consent_row_entry` plans the CASE_MANAGER's entry for one consent
row.  A tree whose later nodes commit more of the act's consequences (the
stub re-issue, a proposal's relay) runs this node and them in one
:class:`~vultron.core.behaviors.act_transaction.ActTransaction`, which the
node's transaction joins.  A received tree's ``ActTransaction`` also holds
the guarded commit of the act's own entry (ADR-0151), so a failure here
removes that entry too.

The trial is the result: a replica applying the same entries through the same
function reaches the same case file (CM-23-016).

A **received** act's trial must also run earlier, as a guard: call
:func:`trial_apply` on :func:`read_embargo_case_file`'s result in the guard
phase, before the guarded commit, so a refused step refuses the act and no
entry is committed for it.  The node then repeats the trial, which passes
unless the case changed in between, and commits the consequence entries.
"""

import json
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

# The case-file read and save, the planned entry and the trial live outside
# this package so the replica copy frame (sync/nodes/embargo_copy_effect.py)
# and the CASE_MANAGER commit base can import them without loading the
# embargo package, whose nodes import them; re-exported here.
from vultron.core.behaviors.embargo_case_file import (
    read_embargo_case_file,
    save_case_file,
)
from vultron.core.behaviors.embargo_entry_commits import (
    PlannedEmbargoEntry,
    trial_apply,
)
from vultron.core.behaviors.sync.commit_work_list import PlannedLedgerEntry
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models.embargo_apply import (
    ConsentRowChange,
    ConsentRowVerb,
)
from vultron.core.models.embargo_consent_semantic_types import (
    CREATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)

if TYPE_CHECKING:
    from vultron.core.ports.trigger_activity import TriggerActivityPort


def consent_row_entry(
    *,
    trigger_activity: TriggerActivityPort,
    actor_id: str,
    case_id: str,
    change: ConsentRowChange,
    cause_id: str,
    in_reply_to: str | None,
    on_commit: Callable[[dict[str, Any]], None] | None = None,
    at: datetime,
) -> PlannedEmbargoEntry:
    """The CASE_MANAGER's own entry for one consent row it creates or changes.

    Its activity is ``Create(EmbargoConsent)`` or ``Update(EmbargoConsent)``
    carrying the row in full, built through *trigger_activity* as *actor_id*
    (the CASE_MANAGER) when the work-list loop reaches the entry, so a row
    planned after another is built once that one has committed.  *cause_id*
    names the act the change follows; an ``Update``'s id derives from it and
    the row, so a re-run commits the entry its first run committed
    (ID-04-004).  *in_reply_to* is the act the change follows in its thread,
    which the activity names in ``inReplyTo``; ``None`` only when the change
    starts the thread (RF-08-005, ADR-0204).  *on_commit*, when given, is
    called with the committed snapshot, so a caller can report the activity
    it committed.  *at* is the act's instant, which the entry's activity is
    authored at.
    """

    def _build() -> LedgerEntryToCommit:
        # Constants, not the verb map: the ledger-commit inventory resolves
        # each committed semantic type from its name (RSH-08-004).
        if change.verb == ConsentRowVerb.CREATE:
            semantic_type = CREATE_EMBARGO_CONSENT_SEMANTIC_TYPE
            activity_id, blob = (
                trigger_activity.record_embargo_consent_created(
                    row=change.row,
                    case_id=case_id,
                    actor=actor_id,
                    in_reply_to=in_reply_to,
                    at=at,
                )
            )
        else:
            semantic_type = UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE
            activity_id, blob = (
                trigger_activity.record_embargo_consent_updated(
                    row=change.row,
                    case_id=case_id,
                    actor=actor_id,
                    cause_id=cause_id,
                    in_reply_to=in_reply_to,
                    at=at,
                )
            )
        # The sealed blob, verbatim: the snapshot is the activity the
        # factory built (VM-08-003).
        return LedgerEntryToCommit(
            case_id=case_id,
            object_id=activity_id,
            semantic_type=semantic_type,
            payload_snapshot=json.loads(blob),
        )

    def _committed(entry: LedgerEntryToCommit) -> None:
        if on_commit is not None and entry.payload_snapshot is not None:
            on_commit(entry.payload_snapshot)

    return PlannedEmbargoEntry(
        change=change,
        commit=PlannedLedgerEntry(build=_build, on_commit=_committed),
    )


__all__ = [
    "PlannedEmbargoEntry",
    "consent_row_entry",
    "read_embargo_case_file",
    "save_case_file",
    "trial_apply",
]
