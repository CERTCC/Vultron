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

"""Turn the CASE_MANAGER's embargo decision into the entries that record it.

The CASE_MANAGER makes every lifecycle decision before it commits (ADR-0124,
CLP-07-013).  The decision is still the ``EmbargoLifecycle`` operation it
always ran, but it runs against a :class:`StagedCasePersistence`, so its
writes are held back and never reach the store.  :func:`decide_on_stage`
reads what the operation would have written and turns it into an
:class:`EmbargoDecision`:

- the **act's own change**, carried by the act's own entry: the register
  step its activity is (a :class:`~vultron.core.models.embargo_apply
  .RegisterStep`, named by the caller and kept only when the operation moved
  the register), or, for a participant's answer, the row its activity states
  (:meth:`~vultron.core.models.embargo_apply.ConsentRowChange.answer`): the
  answer's entry is that row's entry, and no second one records it
  (ADR-0122); and
- one **consent-row change** per other row the operation brought into
  existence (``Create(EmbargoConsent)``) or changed
  (``Update(EmbargoConsent)``), in roster order, each the CASE_MANAGER's own
  entry carrying the row in full.

It then checks that the decision is the whole of what the operation wrote:
the entries, trial-applied through the one apply function, must reach the
case file the operation staged, and the operation must have staged nothing
but the case and its participant records.  A mismatch is a fault in the
caller (an operation whose effect no entry carries), never a refusal, so it
raises :class:`~vultron.errors.VultronBTInternalError`.  An answer whose
stated row the operation did not write, and that is not already in place,
is refused (:class:`~vultron.errors.VultronEntryRefusedError`): committed, it
would carry a change no node could apply.

:class:`ComposesEmbargoDecisionCommits` then plans the act's entry (none for
a received act, whose entry intake committed, ADR-0111), then each
consent-row entry, for its work-list loop to commit and the node to apply
by copying, all in one transaction
(:mod:`~vultron.core.behaviors.embargo_entry_commits`).  Call both from a
BT node's ``update()``, never from a use case's ``execute()``
(CLP-10-020).

:func:`commit_and_apply_decision` and :func:`decide_commit_and_apply`
commit the same entries as nested commits; only the embargo relays still
call them, until they compose the loop as well (#6552).
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, cast

from vultron.core.behaviors.embargo.copy_commit import (
    PlannedEmbargoEntry,
    consent_row_entry,
    trial_apply,
)
from vultron.core.behaviors.embargo_case_file import (
    read_embargo_case_file,
    save_case_file,
)
from vultron.core.behaviors.embargo_entry_commits import (
    ComposesEmbargoEntryCommits,
)
from vultron.core.behaviors.sync.commit_tree import commit_emitted_activity
from vultron.core.behaviors.sync.commit_work_list import PlannedLedgerEntry
from vultron.core.models.embargo_apply import (
    ConsentRowChange,
    ConsentRowVerb,
    EmbargoCaseFile,
    EmbargoChange,
    RegisterStep,
    change_is_in_place,
)
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.embargo_lifecycle.staged_persistence import (
    StagedCasePersistence,
)
from vultron.errors import VultronBTInternalError, VultronEntryRefusedError

if TYPE_CHECKING:
    from vultron.core.ports.trigger_activity import TriggerActivityPort

logger = logging.getLogger(__name__)

#: ``result_out`` key a deciding lifecycle node leaves its
#: :class:`EmbargoDecision` under, for the commit node that records it.
EMBARGO_DECISION_KEY = "embargo_decision"


@dataclass(frozen=True)
class EmbargoDecision:
    """What one embargo act changes, decided and not yet written.

    *act* is the change the act's own entry carries: its register step, the
    row a participant's answer states, or ``None`` when the act's own
    activity changes nothing (an answer already in place).  *rows* are the
    other consent rows it changes, one CASE_MANAGER entry each, in commit
    order.
    """

    case_id: str
    act: EmbargoChange | None
    rows: tuple[ConsentRowChange, ...]


def consent_row_changes(
    before: EmbargoCaseFile, after: EmbargoCaseFile
) -> list[ConsentRowChange]:
    """One change per consent row *after* holds that *before* does not.

    A row *before* lacks is a ``Create``; a row that differs is an
    ``Update``.  Participants come in the order the case's roster indexes
    them, and each participant's rows in the order the record holds them.

    Raises:
        VultronBTInternalError: *after* holds a participant record *before*
            does not; an embargo act creates no participant.
    """
    changes: list[ConsentRowChange] = []
    # ``participants`` holds the indexed records in roster order.
    for actor_id, record in after.participants.items():
        prior = before.participants.get(actor_id)
        if prior is None:
            raise VultronBTInternalError(
                f"the decision created a participant record for '{actor_id}'"
                f" on case '{after.case.id_}'; an embargo act creates none"
            )
        for row in record.embargo_consents:
            held = prior.held_row(row.embargo_id)
            if held == row:
                continue
            changes.append(
                ConsentRowChange(
                    verb=(
                        ConsentRowVerb.CREATE
                        if held is None
                        else ConsentRowVerb.UPDATE
                    ),
                    row=row.for_actor(actor_id),
                )
            )
    return changes


def _dumped(case_file: EmbargoCaseFile) -> tuple[Any, dict[str, Any]]:
    """*case_file* as comparable data.

    Each registered embargo is compared by its id and the state the register
    gives it (ADR-0202), not its terms: the lifecycle reads the embargo from
    the store, and a ``PROPOSE`` entry carries it inline.
    """
    dumped = case_file.case.model_dump(mode="json")
    dumped["embargo_register"] = [
        (embargo.id_, embargo.status, embargo.replaces, embargo.termination)
        for embargo in case_file.case.embargo_register
    ]
    return (
        dumped,
        {
            actor_id: record.model_dump(mode="json")
            for actor_id, record in case_file.participants.items()
        },
    )


def _require_only_case_file_staged(
    staged: StagedCasePersistence, case_file: EmbargoCaseFile
) -> None:
    """Refuse a decision that wrote an object no embargo entry can carry.

    The case and the participant records its roster indexes are the case
    file the entries carry.  A participant record the case lists but does
    not index by its actor is outside it: no entry can name it, and no
    replica can copy a row onto it, so a row the lifecycle wrote there is
    left unwritten, and logged, rather than refusing the act.
    """
    allowed = {case_file.case.id_} | {
        record.id_ for record in case_file.participants.values()
    }
    unindexed = {str(p) for p in case_file.case.case_participants} - allowed
    stray: list[str] = []
    for obj in staged.staged:
        if obj.id_ in allowed:
            continue
        if obj.id_ in unindexed:
            logger.warning(
                "Embargo decision on case '%s' wrote participant record '%s',"
                " which the roster does not index by actor; no entry can"
                " carry it, so the write is dropped",
                case_file.case.id_,
                obj.id_,
            )
            continue
        stray.append(obj.id_)
    if stray:
        raise VultronBTInternalError(
            f"the embargo decision on case '{case_file.case.id_}' wrote"
            f" {stray}, which no embargo entry carries"
        )


def _answer_out_of(
    rows: list[ConsentRowChange],
    answer: ConsentRowChange,
    before: EmbargoCaseFile,
    case_id: str,
) -> ConsentRowChange | None:
    """Take the row *answer* states out of *rows*; ``None`` when in place.

    Raises:
        VultronBTInternalError: the operation wrote the answerer's row, but
            not as the answer states it.
        VultronEntryRefusedError: the operation left the row alone and the
            answer's change is not in place, so no node could apply it.
    """
    for index, row in enumerate(rows):
        if (row.actor_id, row.row.embargo_id) == (
            answer.actor_id,
            answer.row.embargo_id,
        ):
            if row.row != answer.row:
                raise VultronBTInternalError(
                    f"the decision on case '{case_id}' wrote"
                    f" '{answer.actor_id}''s row as {row.row.state}, not as"
                    f" its answer states ({answer.row.state})"
                )
            del rows[index]
            return answer
    if change_is_in_place(before, answer):
        return None
    raise VultronEntryRefusedError(
        f"'{answer.actor_id}''s answer ({answer.row.state}) to embargo"
        f" '{answer.row.embargo_id}' records no consent on case '{case_id}'"
    )


def decide_on_stage(
    datalayer: CasePersistence,
    staged: StagedCasePersistence,
    case_id: str,
    step: RegisterStep | None = None,
    answer: ConsentRowChange | None = None,
) -> EmbargoDecision:
    """The decision an operation already run against *staged* made.

    *staged* wraps *datalayer* and holds the operation's writes; nothing
    reaches *datalayer*.  *step* is the register step the act's activity
    carries, kept only when the operation moved the register; *answer* is
    the row a participant's answer states, for an act that is one.

    Raises:
        VultronBTInternalError: the entries do not carry what the operation
            wrote.
        VultronEntryRefusedError: *answer* records nothing the case can
            take.
    """
    if step is not None and answer is not None:
        raise VultronBTInternalError(
            "an act's own entry carries a register step or an answer, not both"
        )
    before = read_embargo_case_file(datalayer, case_id)
    decided = read_embargo_case_file(staged, case_id)
    _require_only_case_file_staged(staged, decided)
    rows = consent_row_changes(before, decided)
    act: EmbargoChange | None = (
        step
        if step is not None
        and decided.case.embargo_register != before.case.embargo_register
        else None
    )
    if answer is not None:
        act = _answer_out_of(rows, answer, before, case_id)
    try:
        states = trial_apply(before, [act, *rows])
    except VultronEntryRefusedError as exc:
        raise VultronBTInternalError(
            f"the entries recording the embargo decision on case '{case_id}'"
            f" do not apply to it: {exc}"
        ) from exc
    if _dumped(states[-1]) != _dumped(decided):
        raise VultronBTInternalError(
            f"the embargo decision on case '{case_id}' changed the case file"
            " in a way its entries do not carry"
        )
    return EmbargoDecision(case_id=case_id, act=act, rows=tuple(rows))


def decide_embargo_act(
    datalayer: CasePersistence,
    case_id: str,
    decide: Callable[[CasePersistence], object],
    step: RegisterStep | None = None,
    answer: ConsentRowChange | None = None,
) -> EmbargoDecision:
    """Run *decide* against a staged copy of *datalayer*; return the decision.

    *decide* is the lifecycle operation, given the store to run against.
    Whatever it raises propagates, and nothing is written.

    Raises:
        VultronBTInternalError: the entries do not carry what *decide* wrote.
        VultronEntryRefusedError: *answer* records nothing the case can take.
    """
    staged = StagedCasePersistence(datalayer)
    decide(staged)
    return decide_on_stage(datalayer, staged, case_id, step, answer)


def decision_entries(
    decision: EmbargoDecision,
    row_entry: Callable[[ConsentRowChange], PlannedEmbargoEntry],
    act_commit: PlannedLedgerEntry | None = None,
) -> list[PlannedEmbargoEntry]:
    """The entries that record *decision*, in commit order.

    The act's own entry comes first, carrying :attr:`EmbargoDecision.act`
    and committed by *act_commit*: left out when the act changes nothing
    and has no commit here (a received act's entry is committed by its
    guarded commit, ADR-0151).  One *row_entry* follows per consent row the
    decision changes.
    """
    entries: list[PlannedEmbargoEntry] = []
    if decision.act is not None or act_commit is not None:
        entries.append(
            PlannedEmbargoEntry(change=decision.act, commit=act_commit)
        )
    entries.extend(row_entry(row) for row in decision.rows)
    return entries


class ComposesEmbargoDecisionCommits(ComposesEmbargoEntryCommits):
    """A node that records an :class:`EmbargoDecision` as entries in its tree.

    :meth:`_decision_entries` plans the decision's entries, the act's own
    and then each consent row's, the CASE_MANAGER (the executing actor)
    authoring every row; :meth:`_plan_decision` hands them to the
    work-list commit (:class:`~vultron.core.behaviors.embargo_entry_commits
    .ComposesEmbargoEntryCommits`).
    """

    def _decision_entries(
        self,
        decision: EmbargoDecision,
        *,
        cause_id: str,
        in_reply_to: str | None,
        act_commit: PlannedLedgerEntry | None = None,
    ) -> list[PlannedEmbargoEntry]:
        """The entries that record *decision*, in commit order.

        *act_commit* commits the act's own entry; ``None`` when the guarded
        commit already committed it in the act's transaction (a received
        act, ADR-0151) or when the act has no entry of its own.  *cause_id*
        names the act each consent-row ``Update`` follows; its id is derived
        from it and the row (ID-04-004).  *in_reply_to* is the act the rows
        follow in their thread, which each names, or ``None`` when they
        start it (RF-08-005, ADR-0204).
        """
        trigger_activity = self._require_trigger_activity_port()
        actor_id = cast(str, self.actor_id)
        at = self._require_act_instant()
        return decision_entries(
            decision,
            lambda row: consent_row_entry(
                trigger_activity=trigger_activity,
                actor_id=actor_id,
                case_id=decision.case_id,
                change=row,
                cause_id=cause_id,
                in_reply_to=in_reply_to,
                at=at,
            ),
            act_commit,
        )

    def _plan_decision(
        self,
        decision: EmbargoDecision,
        *,
        cause_id: str,
        in_reply_to: str | None,
        act_commit: PlannedLedgerEntry | None = None,
    ) -> EmbargoCaseFile:
        """Plan :meth:`_decision_entries` for the loop; return the case file.

        Raises:
            VultronEntryRefusedError: the case changed since the decision,
                and the trial refused an entry; nothing is planned.
        """
        return self._plan_embargo_entries(
            decision.case_id,
            self._decision_entries(
                decision,
                cause_id=cause_id,
                in_reply_to=in_reply_to,
                act_commit=act_commit,
            ),
        )


def commit_and_apply_decision(
    *,
    datalayer: CaseOutboxPersistence,
    decision: EmbargoDecision,
    trigger_activity: TriggerActivityPort,
    actor_id: str,
    cause_id: str,
    in_reply_to: str | None,
    act_commit: Callable[[], Any] | None = None,
    on_row_commit: Callable[[dict[str, Any]], None] | None = None,
    at: datetime,
) -> EmbargoCaseFile:
    """Commit the act's entry, then each consent-row entry, nested; apply.

    The nested form of :meth:`ComposesEmbargoDecisionCommits._plan_decision`,
    kept for the embargo relays until they compose the work-list loop
    (#6552); every other node plans its entries instead.  *act_commit*
    commits the act's own entry (``None``: already committed, or none of
    its own), and *on_row_commit*, when given, is called with each
    consent-row entry's committed snapshot.  The other arguments are
    :meth:`~ComposesEmbargoDecisionCommits._decision_entries`'.

    Raises:
        VultronEntryRefusedError: the case changed since the decision, and
            the trial refused an entry; nothing was committed or saved.
        Exception: whatever a commit raised; nothing the act wrote is kept
            (the act is one transaction, ADR-0146).
    """
    # The act's entry, when listed, has no commit of its own here: the
    # caller's *act_commit* commits it first.
    entries = decision_entries(
        decision,
        lambda row: consent_row_entry(
            trigger_activity=trigger_activity,
            actor_id=actor_id,
            case_id=decision.case_id,
            change=row,
            cause_id=cause_id,
            in_reply_to=in_reply_to,
            on_commit=on_row_commit,
            at=at,
        ),
    )
    with datalayer.transaction():
        before = read_embargo_case_file(datalayer, decision.case_id)
        states = trial_apply(before, [planned.change for planned in entries])
        if act_commit is not None:
            act_commit()
        for planned in entries:
            if planned.commit is None:
                continue
            entry = planned.commit.build()
            commit_emitted_activity(
                datalayer=datalayer,
                actor_id=actor_id,
                case_id=entry.case_id,
                activity_id=entry.object_id,
                activity_blob=json.dumps(entry.payload_snapshot),
                semantic_type=entry.semantic_type,
                check_freshness=entry.check_freshness,
            )
            if planned.commit.on_commit is not None:
                planned.commit.on_commit(entry)
        applied = states[-1] if states else before
        save_case_file(datalayer, before, applied)
    return applied


def decide_commit_and_apply(
    *,
    datalayer: CaseOutboxPersistence,
    case_id: str,
    decide: Callable[[CasePersistence], object],
    trigger_activity: TriggerActivityPort,
    actor_id: str,
    cause_id: str,
    in_reply_to: str | None,
    step: RegisterStep | None = None,
    answer: ConsentRowChange | None = None,
    act_commit: Callable[[], Any] | None = None,
    at: datetime,
) -> EmbargoDecision:
    """Decide on a staged copy, then commit and apply; return the decision.

    :func:`decide_embargo_act` followed by
    :func:`commit_and_apply_decision`, for a relay whose decision and record
    happen in one tick (#6552 converts them; every other node plans with
    :class:`ComposesEmbargoDecisionCommits`).  Whatever *decide* raises
    propagates, and nothing is committed or written.
    """
    decision = decide_embargo_act(datalayer, case_id, decide, step, answer)
    commit_and_apply_decision(
        datalayer=datalayer,
        decision=decision,
        trigger_activity=trigger_activity,
        actor_id=actor_id,
        cause_id=cause_id,
        in_reply_to=in_reply_to,
        act_commit=act_commit,
        at=at,
    )
    return decision


__all__ = [
    "EMBARGO_DECISION_KEY",
    "ComposesEmbargoDecisionCommits",
    "EmbargoDecision",
    "commit_and_apply_decision",
    "consent_row_changes",
    "decide_commit_and_apply",
    "decision_entries",
    "decide_embargo_act",
    "decide_on_stage",
]
