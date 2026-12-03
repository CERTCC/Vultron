#!/usr/bin/env python
"""Behavior tree factory for committing and fanning out case ledger entries."""

import json
from typing import TYPE_CHECKING, Any

import py_trees

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    OBJECT_ID,
    PAYLOAD_SNAPSHOT,
)
from vultron.core.behaviors.act_transaction import ActTransaction
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case_id_scope import with_case_id

if TYPE_CHECKING:
    from vultron.core.ports.case_outbox import CaseOutboxPersistence
    from vultron.core.ports.sync_activity import SyncActivityPort

from vultron.core.behaviors.sync.nodes import (
    CheckLedgerFreshnessNode,
    CreateLogEntryNode,
    DeclineForeignLedgerCommitNode,
    FanOutLogEntryNode,
    PersistLogEntryNode,
    ReconstructChainTailNode,
    RequireSyncPortNode,
)


class LedgerCommitRefusedError(RuntimeError):
    """The case ledger refused an entry :func:`commit_emitted_activity` made.

    Its nested commit tree ended in a plain ``FAILURE``: a guard in it
    refused the entry, for example a gapped local prefix (SYNC-10-001), and
    nothing was committed.  A node that expects the refusal catches this
    class alone, so a store fault that raises a plain ``RuntimeError`` is
    never read as the refusal (BTND-09-004).

    A plain ``RuntimeError``, not a ``VultronError``, as
    :class:`~vultron.core.behaviors.act_transaction.ActTransactionError` is:
    the ledger is the committing actor's own, so a refusal no node expects
    is that actor's fault.  ``BTBridge`` reports it as internal, and the act
    that raised it runs again on a redelivery, where a refusal would be
    final (ADR-0214).
    """


def create_commit_log_entry_tree(
    case_id: str,
    object_id: str,
    semantic_type: str,
    *,
    payload_snapshot: dict[str, Any] | None = None,
    check_freshness: bool = True,
) -> py_trees.behaviour.Behaviour:
    """Mint a canonical ledger entry for *case_id* and fan it out.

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
    free of entries no replica receives (#4113).  The raise surfaces as
    ``internal_error`` on the bridge running this tree, and
    ``CommitCaseLedgerEntryNode`` carries it to the outer bridge, so a received
    handler raises rather than reporting a refusal (ADR-0095).

    The mint sequence is one
    :class:`~vultron.core.behaviors.act_transaction.ActTransaction`, so the
    entry is stored only together with the announcements its fan-out queues:
    a fan-out that fails or raises takes the entry back.  That is what lets
    ``FanOutLogEntryNode`` skip an entry this commit found already recorded
    (SYNC-09-002, OX-06-002, #5047).  Inside an act's transaction it is a
    savepoint in that transaction (ADR-0146).

    *check_freshness* ``False`` drops
    :class:`~vultron.core.behaviors.sync.nodes.conditions.CheckLedgerFreshnessNode`,
    which fails on a gapped local prefix by design (SYNC-10-001/002).  Only
    the case-closure commits pass it — the RM closure step entries — because a
    gapped prefix must not block case closure (CM-23-002).
    """
    freshness: list[py_trees.behaviour.Behaviour] = (
        [
            with_case_id(
                CheckLedgerFreshnessNode(name="CheckLedgerFreshness"), case_id
            )
        ]
        if check_freshness
        else []
    )
    return py_trees.composites.Sequence(
        name="CommitLogEntryBT",
        memory=False,
        children=[
            DeclineForeignLedgerCommitNode(name="DeclineForeignLedgerCommit"),
            # One transaction (ADR-0146): an entry is recorded only with its
            # announcements queued, so a commit that finds it recorded has
            # nothing left to announce (FanOutLogEntryNode, #5047).  Inside
            # an act's transaction this is a savepoint in it.
            ActTransaction(
                name="MintAndFanOutLogEntry",
                children=[
                    # Refuse before anything is written: a committed entry
                    # that cannot be announced is a silent fork (#4113).
                    RequireSyncPortNode(name="RequireSyncPort"),
                    *freshness,
                    with_case_id(
                        ReconstructChainTailNode(name="ReconstructChainTail"),
                        case_id,
                    ),
                    with_act_keys(
                        CreateLogEntryNode(
                            semantic_type=semantic_type,
                            name="CreateLogEntry",
                        ),
                        {
                            CASE_ID: case_id,
                            OBJECT_ID: object_id,
                            PAYLOAD_SNAPSHOT: payload_snapshot,
                        },
                    ),
                    PersistLogEntryNode(name="PersistLogEntry"),
                    with_case_id(
                        FanOutLogEntryNode(name="FanOutLogEntry"), case_id
                    ),
                ],
            ),
        ],
    )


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
    raises :class:`LedgerCommitRefusedError` when the
    ledger refused the commit, so a caller that is itself a BT node fails
    and its act rolls the queued activity back, and
    :class:`~vultron.errors.VultronBTInternalError` when the nested commit
    failed on an internal error, so no caller absorbs it as a refusal
    (ADR-0095).

    *sync_port* fans the entry out to the case's participants when given; an
    emit node that reads ``/sync_port`` passes it through so a relayed
    emission is announced like any received commit.  *check_freshness* is
    passed to :func:`create_commit_log_entry_tree`.
    """
    snapshot: dict[str, Any] = json.loads(activity_blob)
    # Passed only when given: an explicit ``sync_port=None`` would shadow the
    # outer execution's port on the blackboard and silence the fan-out that a
    # nested commit otherwise inherits.
    context: dict[str, Any] = (
        {"sync_port": sync_port} if sync_port is not None else {}
    )
    result = BTBridge(datalayer=datalayer).execute_with_setup(
        tree=create_commit_log_entry_tree(
            case_id=case_id,
            object_id=activity_id,
            semantic_type=semantic_type,
            payload_snapshot=snapshot,
            check_freshness=check_freshness,
        ),
        actor_id=actor_id,
        **context,
    )
    # Carry the nested bridge's classification across the hop: a missing sync
    # port or a crash in the commit tree is our fault, never a refusal a
    # caller may absorb (ADR-0095, #4113).
    result.raise_if_internal(
        f"nested ledger commit for {semantic_type}/{activity_id}"
    )
    if result.status != py_trees.common.Status.SUCCESS:
        raise LedgerCommitRefusedError(
            f"ledger commit failed for {semantic_type}/{activity_id}:"
            f" {result.feedback_message}"
        )
    return snapshot
