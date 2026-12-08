#!/usr/bin/env python
"""Behavior tree factory for committing and fanning out case ledger entries."""

import json
from collections.abc import Iterator
from contextlib import AbstractContextManager, nullcontext
from typing import TYPE_CHECKING, Any, ClassVar, cast

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.act_transaction import ActTransaction
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.sync.ledger_entry_input import (
    CheckEntryFreshnessNode,
    CreateEntryLogEntryNode,
    LedgerEntryScope,
    LedgerEntryToCommit,
)
from vultron.core.ports.case_outbox import CaseOutboxPersistence

if TYPE_CHECKING:
    from vultron.core.ports.sync_activity import SyncActivityPort

from vultron.core.behaviors.sync.nodes import (
    DeclineForeignLedgerCommitNode,
    FanOutLogEntryNode,
    PersistLogEntryNode,
    ReconstructChainTailNode,
    RequireSyncPortNode,
)
from vultron.errors import VultronLedgerCommitRefusedError, VultronWiringError


def create_commit_log_entry_tree() -> py_trees.behaviour.Behaviour:
    """The one commit subtree: mint the held ledger entry and fan it out.

    Built with no entry (BT-25-003): it records the
    :class:`~vultron.core.behaviors.sync.ledger_entry_input.LedgerEntryToCommit`
    the node ahead of it wrote to ``/ledger_entry_to_commit``, so one built
    subtree commits whatever entry it is handed, each under its own index.
    :class:`~vultron.core.behaviors.sync.ledger_entry_input.LedgerEntryScope`
    seeds the entry's case, object and payload for the subtree's tick and
    consumes the entry when the tick ends.

    Guarded by :class:`~vultron.core.behaviors.sync.nodes.ledger_authority.DeclineForeignLedgerCommitNode`
    so that only the store holding the canonical log claims an index in it.  The
    guard is the Sequence's first child and raises, having written nothing, when
    the executing actor is not one this container hosts: no sanctioned path runs
    a commit there, so it is a fault, never a decline (CLP-10-014, BT-05-005,
    ADR-0109).

    The mint sequence opens with
    :class:`~vultron.core.behaviors.sync.nodes.port_guard.RequireSyncPortNode`:
    a store that would mint needs ``/sync_port`` to announce the entry
    (SYNC-02-003), and refusing before anything is persisted keeps the ledger
    free of entries no replica receives (#4113).  Composed as a child of the
    act's own tree (:class:`ComposesLedgerCommit`), the raise is the act's
    internal error, with no flag carried across a hop (ADR-0095, BT-25-001).

    The mint sequence is one
    :class:`~vultron.core.behaviors.act_transaction.ActTransaction`, so the
    entry is stored only together with the announcements its fan-out queues:
    a fan-out that fails or raises takes the entry back.  That is what lets
    ``FanOutLogEntryNode`` skip an entry this commit found already recorded
    (SYNC-09-002, OX-06-002, #5047).  Inside an act's transaction it is a
    savepoint in that transaction (ADR-0146).

    :class:`~vultron.core.behaviors.sync.ledger_entry_input.CheckEntryFreshnessNode`
    fails on a gapped local prefix by design (SYNC-10-001/002) unless the
    entry waives it; only the case-closure commits do — the RM closure step
    entries — because a gapped prefix must not block case closure (CM-23-002).
    """
    return LedgerEntryScope(
        name="CommitLogEntryBT",
        child=py_trees.composites.Sequence(
            name="CommitLogEntry",
            memory=False,
            children=[
                DeclineForeignLedgerCommitNode(
                    name="DeclineForeignLedgerCommit"
                ),
                # One transaction (ADR-0146): an entry is recorded only with
                # its announcements queued, so a commit that finds it
                # recorded has nothing left to announce (FanOutLogEntryNode,
                # #5047).  Inside an act's transaction this is a savepoint
                # in it.
                ActTransaction(
                    name="MintAndFanOutLogEntry",
                    children=[
                        # Refuse before anything is written: a committed
                        # entry that cannot be announced is a silent fork
                        # (#4113).
                        RequireSyncPortNode(name="RequireSyncPort"),
                        CheckEntryFreshnessNode(name="CheckLedgerFreshness"),
                        ReconstructChainTailNode(name="ReconstructChainTail"),
                        CreateEntryLogEntryNode(name="CreateLogEntry"),
                        PersistLogEntryNode(name="PersistLogEntry"),
                        FanOutLogEntryNode(name="FanOutLogEntry"),
                    ],
                ),
            ],
        ),
    )


class _CommitRefused(Exception):
    """Raised inside the act's transaction to roll it back on a refusal."""


class _AfterCommitFailed(Exception):
    """Raised inside the act's transaction to roll it back after a commit."""


class _StepFailed(Exception):
    """Raised inside the act's transaction to roll back a failed step."""


class ComposesLedgerCommit(DataLayerActionWithPorts):
    """A node whose act ends in a commit of the entry it authors (BT-25-001).

    The node holds the commit subtree (:func:`create_commit_log_entry_tree`)
    as its one child, so the commit runs inside the act's own tree: an
    internal error in it is the act's internal error, with nothing carried
    across a hop (ADR-0095, ADR-0207).  A tick runs, in one DataLayer
    transaction (ADR-0146):

    1. :meth:`update`, the node's own step.  It authors the entry with
       :meth:`_publish_entry`, which writes it to ``/ledger_entry_to_commit``
       for the subtree; a step that publishes none commits nothing.
    2. The commit subtree, when the step succeeded and published an entry.
    3. :meth:`_after_commit`, once the entry has committed: the writes that
       follow the ledger record of their cause (CLP-07-013).

    A refused commit, or a failed :meth:`_after_commit`, rolls back
    everything the tick wrote, so a queued activity is not delivered and an
    entry whose effects failed does not stand.  The refusal then goes to
    :meth:`_on_commit_refused`, which raises
    :class:`~vultron.errors.VultronLedgerCommitRefusedError` by default: a
    node that has sent its activity must not fail into an enclosing
    ``Selector``'s next arm (BT-14-001).  A failed step (1) keeps what it
    wrote, as a refused build does (CBT-01-001), unless the node sets
    :attr:`_KEEPS_FAILED_STEP_WRITES` to ``False``.
    """

    #: Whether a step (1) that returns ``FAILURE`` keeps what it wrote.
    #: ``False`` rolls the step back with the rest of the act, for a node
    #: whose step builds and stores activities before a check that can still
    #: refuse the act.
    _KEEPS_FAILED_STEP_WRITES: ClassVar[bool] = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # Cooperative: a node mixes this in ahead of its own base, whose
        # constructor takes the arguments.
        super().__init__(*args, **kwargs)
        commit = self._build_commit_child()
        commit.parent = self
        self.children = [commit]
        self._entry_published = False

    def _build_commit_child(self) -> py_trees.behaviour.Behaviour:
        """The node's one child, built once at construction: the commit subtree.

        :class:`~vultron.core.behaviors.sync.commit_entries.ComposesLedgerCommits`
        overrides it with the work-list loop over that subtree, so no node
        builds a child it then discards.
        """
        return create_commit_log_entry_tree()

    def _publish_entry(self, entry: LedgerEntryToCommit) -> None:
        """Hand *entry* to the commit subtree that follows this step.

        Raises:
            VultronWiringError: the step already published one this tick;
                the node commits one entry
                (:class:`~vultron.core.behaviors.sync.commit_entries.ComposesLedgerCommits`
                commits several).
        """
        if self._entry_published:
            raise VultronWiringError(
                f"{self.name}: a second entry was published in one tick;"
                f" '{entry.object_id}' would replace the first"
            )
        LedgerEntryScope.publish(entry)
        self._entry_published = True

    def _publish_sent_activity(
        self,
        *,
        case_id: str,
        activity_id: str,
        activity_blob: str,
        semantic_type: str,
        check_freshness: bool = True,
    ) -> None:
        """Publish the entry recording an activity this node built and sealed."""
        self._publish_entry(
            self._sent_activity_entry(
                case_id=case_id,
                activity_id=activity_id,
                activity_blob=activity_blob,
                semantic_type=semantic_type,
                check_freshness=check_freshness,
            )
        )

    @staticmethod
    def _sent_activity_entry(
        *,
        case_id: str,
        activity_id: str,
        activity_blob: str,
        semantic_type: str,
        check_freshness: bool = True,
    ) -> LedgerEntryToCommit:
        """The entry recording an activity this node built and sealed.

        The sealed *activity_blob* the factory returned is the snapshot,
        verbatim: the same text the outbox delivers (VM-08-003).
        """
        return LedgerEntryToCommit(
            case_id=case_id,
            object_id=activity_id,
            semantic_type=semantic_type,
            payload_snapshot=json.loads(activity_blob),
            check_freshness=check_freshness,
        )

    def _after_commit(self) -> Status:
        """The node's writes once its entry has committed; default: none."""
        return Status.SUCCESS

    def _on_commit_refused(self, reason: str) -> Status:
        """The node's status when the ledger refused its entry.

        The tick's writes are already rolled back.

        Raises:
            VultronLedgerCommitRefusedError: by default (see the class
                docstring); a node whose refusal is a plain ``FAILURE``, or a
                SHOULD-level one that succeeds anyway, overrides this.
        """
        raise VultronLedgerCommitRefusedError(f"{self.name}: {reason}")

    def _act(self) -> AbstractContextManager[None]:
        if self.datalayer is None:
            # The step reports the missing store (_require_datalayer).
            return nullcontext()
        return cast(CaseOutboxPersistence, self.datalayer).transaction()

    def _roll_back_if_failed(self, status: Status) -> None:
        """Raise inside the act's transaction to roll back a failed step.

        Only for a node that keeps no failed step's writes
        (:attr:`_KEEPS_FAILED_STEP_WRITES`).
        """
        if status == Status.FAILURE and not self._KEEPS_FAILED_STEP_WRITES:
            raise _StepFailed

    def _commit_then_finish(self) -> Iterator[py_trees.behaviour.Behaviour]:
        """Tick the commit child, then :meth:`_after_commit`.

        Raises inside the act's transaction to roll it back: a refused
        commit raises :class:`_CommitRefused` carrying its reason, a failed
        :meth:`_after_commit` raises :class:`_AfterCommitFailed`.
        """
        for commit in self.children:
            yield from commit.tick()
            if commit.status != Status.SUCCESS:
                # The failing leaf's reason (BT-13-001): the subtree's
                # composites carry none of their own.
                raise _CommitRefused(
                    BTBridge.get_failure_reason(commit)
                    or "the ledger refused the entry"
                )
        if self._after_commit() != Status.SUCCESS:
            raise _AfterCommitFailed

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        if self.status != Status.RUNNING:
            self.initialise()
        self._entry_published = False
        status = Status.FAILURE
        try:
            with self._act():
                status = self.update()
                if status == Status.SUCCESS and self._entry_published:
                    yield from self._commit_then_finish()
                else:
                    self._roll_back_if_failed(status)
        except _StepFailed:
            self.logger.debug(
                "%s: the step failed, so nothing the act wrote is kept",
                self.name,
            )
        except _CommitRefused as refused:
            reason = str(refused)
            self.logger.info(
                "%s: the ledger refused the entry, so nothing the act wrote"
                " is kept: %s",
                self.name,
                reason,
            )
            status = self._on_commit_refused(reason)
            self._report_refusal_as_own(reason, status)
        except _AfterCommitFailed:
            status = Status.FAILURE
            self.logger.info(
                "%s: a step after the commit failed, so nothing the act"
                " wrote is kept",
                self.name,
            )
        if status != Status.RUNNING:
            self.stop(status)
        self.status = status
        yield self

    def _report_refusal_as_own(self, reason: str, status: Status) -> None:
        """Make this node the end of the failure-reason walk (BT-13-001).

        The refused commit child would otherwise keep its FAILURE, so
        :meth:`BTBridge.get_failure_reason` would walk past the node and
        report the inner leaf, hiding a message an
        :meth:`_on_commit_refused` override wrote.
        """
        if status == Status.FAILURE and not self.feedback_message:
            self.feedback_message = reason
        for commit in self.children:
            commit.stop(Status.INVALID)

    def stop(self, new_status: Status) -> None:
        if new_status == Status.INVALID:
            for commit in self.children:
                if commit.status != Status.INVALID:
                    commit.stop(Status.INVALID)
        super().stop(new_status)


class EmitsWithComposedCommit(ComposesLedgerCommit, _EmitSingleActivityBase):
    """An emit whose ledger commit is its own child (BT-25-001).

    ``_record_sent()`` publishes the entry (:meth:`_publish_sent_activity`)
    and the commit runs after :meth:`update`, in the same act, so the queued
    activity is not delivered before its entry commits and a refused commit
    leaves nothing queued (OX-03-002, ADR-0146).  :meth:`_on_success` runs
    only once the entry has committed, so a node never reports a send whose
    act was then rolled back; a send that publishes no entry reports at
    once, as an emit without a commit does.

    The default :meth:`_record_sent` publishes the sent activity as an entry
    of the node's ``case_id`` under the class's ``_SENT_SEMANTIC_TYPE``; a
    node whose type is chosen per act overrides it instead.
    """

    #: The ledger ``semantic_type`` of the activity the node sends.
    _SENT_SEMANTIC_TYPE: ClassVar[str]
    #: The case the sent activity's entry is committed to.
    case_id: str

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._unreported: list[tuple[str, str]] = []

    def _record_sent(self, activity_id: str, activity_blob: str) -> None:
        # The commit is this node's child, run once the activity is queued;
        # the sealed blob is the snapshot (VM-08-003).
        self._publish_sent_activity(
            case_id=self.case_id,
            activity_id=activity_id,
            activity_blob=activity_blob,
            semantic_type=self._SENT_SEMANTIC_TYPE,
        )

    def initialise(self) -> None:
        super().initialise()
        self._unreported = []

    def _report_sent(self, built: list[tuple[str, str]]) -> None:
        if self._entry_published:
            self._unreported = list(built)
        else:
            super()._report_sent(built)

    def _after_commit(self) -> Status:
        status = super()._after_commit()
        if status == Status.SUCCESS:
            unreported, self._unreported = self._unreported, []
            super()._report_sent(unreported)
        return status


def commit_emitted_activity(
    *,
    datalayer: CaseOutboxPersistence,
    actor_id: str,
    case_id: str,
    activity_id: str,
    activity_blob: str,
    semantic_type: str,
    sync_port: SyncActivityPort | None = None,
    check_freshness: bool = True,
) -> dict[str, Any]:
    """Commit an activity this actor just emitted as a canonical entry.

    The one shape every emit node that commits in-tree shares (ADR-0109): the
    sealed *activity_blob* the factory returned is the snapshot, verbatim —
    the same text the outbox delivers (VM-08-003) — and the commit runs as a
    nested tree.  The caller queues the activity first: the entry records a
    completed act, and a send is complete once it is in the outbox
    (SYNC-09-002, ADR-0119).  The caller runs the queue write and this
    commit in one transaction, so the activity is not delivered before the
    entry commits (OX-03-002, ADR-0146).  Returns the decoded snapshot;
    raises :class:`~vultron.errors.VultronLedgerCommitRefusedError` when the
    ledger refused the commit, so a caller that is itself a BT node fails
    and its act rolls the queued activity back, and
    :class:`~vultron.errors.VultronBTInternalError` when the nested commit
    failed on an internal error, so no caller absorbs it as a refusal
    (ADR-0095).

    *sync_port* fans the entry out to the case's participants when given; an
    emit node that reads ``/sync_port`` passes it through so a relayed
    emission is announced like any received commit.  *check_freshness* is
    is the entry's (:class:`LedgerEntryToCommit`).
    """
    entry = LedgerEntryToCommit(
        case_id=case_id,
        object_id=activity_id,
        semantic_type=semantic_type,
        payload_snapshot=json.loads(activity_blob),
        check_freshness=check_freshness,
    )
    # Passed only when given: an explicit ``sync_port=None`` would shadow the
    # outer execution's port on the blackboard and silence the fan-out that a
    # nested commit otherwise inherits.
    context: dict[str, Any] = (
        {"sync_port": sync_port} if sync_port is not None else {}
    )
    result = BTBridge(datalayer=datalayer).execute_with_setup(
        tree=create_commit_log_entry_tree(),
        actor_id=actor_id,
        ledger_entry_to_commit=entry,
        **context,
    )
    # Carry the nested bridge's classification across the hop: a missing sync
    # port or a crash in the commit tree is our fault, never a refusal a
    # caller may absorb (ADR-0095, #4113).
    result.raise_if_internal(
        f"nested ledger commit for {semantic_type}/{activity_id}"
    )
    if result.status != py_trees.common.Status.SUCCESS:
        raise VultronLedgerCommitRefusedError(
            f"ledger commit failed for {semantic_type}/{activity_id}:"
            f" {result.feedback_message}"
        )
    return cast(dict[str, Any], entry.payload_snapshot)
