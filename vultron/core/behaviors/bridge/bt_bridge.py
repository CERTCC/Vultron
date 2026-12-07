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

"""BT Bridge Layer - Handler-to-BehaviorTree execution interface.

This package implements the bridge layer between handler functions and py_trees
behavior tree execution. It provides:

1. Setup of py_trees execution context with DataLayer access
2. Blackboard initialization with activity and actor state
3. Single-shot BT execution to completion
4. Result capture and error handling
5. Leadership guard port (SYNC-09-003): single-node always returns True;
   seam for future multi-node Raft leader check.

Per specs/behavior-tree-integration.yaml:
- BT-05-001: Provides BT execution bridge for handler-to-BT invocation
- BT-05-002: Sets up py_trees context with DataLayer access
- BT-05-003: Populates blackboard with activity and actor state
- BT-05-004: Executes tree and returns execution result

Per specs/sync-ledger-replication.yaml:
- SYNC-09-003: Leadership role-check port; always True in single-node.
"""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.blackboard_scope import (
    release_tree_clients,
    restore_keys,
    snapshot_keys,
)
from vultron.core.behaviors.call_out.guard import call_out_written_keys
from vultron.core.behaviors.run_cause import (
    RUN_CAUSE_KEY,
    place_run_cause,
)
from vultron.core.ports.case_persistence import CasePersistence
from vultron.errors import (
    VultronConflictingActInstantError,
    VultronRefusalError,
)

if TYPE_CHECKING:
    from vultron.core.ports.case_projection import CaseProjectionPort
    from vultron.core.ports.sync_activity import SyncActivityPort
    from vultron.core.ports.trigger_activity import TriggerActivityPort
    from vultron.core.ports.wire_render import WireRenderPort

from vultron.core.behaviors.bridge.act_instant import (
    ACT_INSTANT_KEY,
    inherited_act_instant,
    place_act_instant,
)
from vultron.core.behaviors.bridge.leadership import _default_is_leader
from vultron.core.behaviors.bridge.lock import _BT_GLOBAL_LOCK
from vultron.core.behaviors.bridge.result import BTExecutionResult
from vultron.core.behaviors.bridge.tree_execution import _BridgeExecution
from vultron.core.behaviors.bridge.tree_setup import _BridgeSetup

# The package name, so the bridge logger keeps the name it had before the split.
_LOGGER_PREFIX = __name__.rpartition(".")[0]


class BTBridge(_BridgeSetup, _BridgeExecution):
    """
    Bridge layer for executing behavior trees from handler functions.

    Provides single-shot BT execution with DataLayer integration and
    blackboard management. Handlers invoke BTs through this bridge to
    orchestrate complex workflows while preserving handler protocol.

    The ``is_leader`` attribute is a leadership guard port (SYNC-09-003).
    In single-node deployments it always returns ``True``; replace it with
    a real Raft leader check when multi-node CaseActor cluster support is
    introduced.
    """

    def __init__(
        self,
        datalayer: CasePersistence,
        is_leader: Callable[[], bool] = _default_is_leader,
        trigger_activity: TriggerActivityPort | None = None,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        case_projection_port: CaseProjectionPort | None = None,
    ) -> None:
        """
        Initialize BT bridge with DataLayer access and optional leadership guard.

        Args:
            datalayer: CasePersistence implementation for persistent state access.
            is_leader: Callable returning True iff this node is the
                replication leader.  Defaults to a function that always
                returns True (single-node behaviour).  Per SYNC-09-003.
            trigger_activity: Optional port for constructing outbound wire
                activities from BT nodes (ARCH-01-004).  When provided it is
                placed on the py_trees blackboard under the key
                ``trigger_activity_factory`` so that BT nodes can call it
                without importing from the wire layer.
            sync_port: Optional port for LedgerFanout replication fan-out
                (SYNC-02-003).  When provided it is placed on the py_trees
                blackboard under the key ``sync_port`` so that
                ``CommitCaseLedgerEntryNode`` can fan out
                ``Add(CaseLedgerEntry)`` activities to participants.
                Without this, ledger entries committed inside BTs are
                persisted locally but not replicated.
            wire_render_port: Optional port for rendering core domain objects
                to wire-shaped (camelCase) JSON (ARCH-20-001).  When provided
                it is placed on the py_trees blackboard under the key
                ``wire_render_port`` so that BT nodes can call it without
                importing from the wire layer (ARCH-01-001, ARCH-01-004).
            case_projection_port: Optional port for rendering a cut case as
                a document (ADR-0219).  When provided it is placed on the
                blackboard under the key ``case_projection_port`` for the
                publication pipeline's draft step.
        """
        self.datalayer = datalayer
        self.is_leader = is_leader
        # Tracks whether the caller provided an explicit guard (not _default_is_leader).
        # Used to distinguish "caller opted in to a specific policy" from "caller
        # accepted the default" so that inheritance from an outer BTBridge execution
        # can be applied only to the latter case (CLP-08-005).
        self._is_leader_explicit: bool = is_leader is not _default_is_leader
        self.trigger_activity = trigger_activity
        self.sync_port = sync_port
        self.wire_render_port = wire_render_port
        self.case_projection_port = case_projection_port
        self.logger = logging.getLogger(
            f"{_LOGGER_PREFIX}.{self.__class__.__name__}"
        )

    @staticmethod
    def _place_act_instant(at: datetime | None) -> None:
        """Carry *at* as this run's ``/at``, or inherit the one in force.

        The act's instant is placed by the act's outermost run and inherited
        by every nested one, never minted below the act's edge (ADR-0176).
        Called inside the lock and inside the managed-key snapshot, whose
        restore removes the key again when the run ends.

        Raises:
            VultronConflictingActInstantError: *at* differs from the instant
                already in force.
        """
        if at is None:
            return
        inherited = inherited_act_instant()
        if inherited is None:
            place_act_instant(at)
            return
        if at != inherited:
            raise VultronConflictingActInstantError(
                f"a nested BT run was handed the instant {at.isoformat()}"
                f" inside an act whose instant is {inherited.isoformat()}"
                " (ADR-0176)"
            )

    def execute_with_setup(
        self,
        tree: py_trees.behaviour.Behaviour,
        actor_id: str,
        activity: object = None,
        max_iterations: int = 100,
        *,
        at: datetime | None = None,
        **context_data: Any,
    ) -> BTExecutionResult:
        """
        Convenience method combining setup and execution.

        **The act's instant (ADR-0176).**  An act's outermost run passes its
        instant as *at*: for a trigger or sweep the clock reading it took
        after the tree lock, for a received message its arrival stamp.  The run
        carries it as ``/at`` for its nodes to read
        (:func:`~vultron.core.behaviors.bridge.act_instant.read_act_instant`).
        A nested run omits *at* and inherits the enclosing run's instant, as
        it inherits ``/is_leader``, so every run of one act sees one instant.
        Omitting it is never a request to read the clock: a run with no
        instant to inherit carries none, and a node that reads one fails.
        Passing an *at* that differs from the one already in force fails the
        run with ``VultronConflictingActInstantError``, an internal error,
        because only an act's entry point reads the clock.

        Checks the leadership guard before executing.  If the effective
        ``is_leader()`` returns ``False``, execution is skipped and a FAILURE
        result is returned immediately with a descriptive feedback message
        (SYNC-09-003).  The check runs inside ``_BT_GLOBAL_LOCK`` to prevent
        cross-thread contamination from a concurrent outer execution's
        blackboard state.

        When this bridge was constructed without an explicit ``is_leader``
        callable (``_is_leader_explicit`` is False), the method inherits the
        guard from the current outer BTBridge execution's blackboard key
        ``/is_leader``.  This ensures that an inner ``BTBridge(datalayer=...)``
        constructed inside a BT node (e.g. ``EmitCaseStatusUpdateNode``)
        respects the same leadership constraint as the outer execution rather
        than silently defaulting to always-True (CLP-08-005).  Non-callable
        values on the blackboard are ignored to guard against test pollution.

        ``activity`` and every ``context_data`` key are **execution-scoped**:
        they are restored to their pre-execution values when this call returns,
        on every outcome.  A nested ``execute_with_setup`` that reuses one of
        these keys therefore hands the outer execution's value back when it
        finishes, instead of leaving its own behind for the outer tree's
        remaining ticks to read (#3161).  Consequently a caller must not use one
        of these keys as an *output* channel — pass a mutable ``result_out``
        dict, which is shared by reference and unaffected by the restore.

        Typical usage from handler:
            result = bridge.execute_with_setup(
                tree=ValidateReportBT(...),
                actor_id=actor_id,
                activity=request,
            )

        Args:
            tree: Root behavior node to execute
            actor_id: ID of actor executing this tree
            activity: Optional ActivityStreams activity being processed
            max_iterations: Safety limit on tick count
            at: The act's instant, from the act's outermost run only; a
                nested run omits it and inherits ``/at``.
            **context_data: Additional context for blackboard

        Returns:
            BTExecutionResult with execution status and feedback.  Never raises:
            a failure in ``setup_tree`` is classified the same way
            ``execute_tree`` classifies a failure during the ticks, and each is
            labelled with the phase it came from — see
            ``BTExecutionResult.internal_error``.  The leadership skip is a
            protocol outcome, not an internal error.

        Implements:
            - BT-05-001: BT execution bridge for handler-to-BT invocation
            - SYNC-09-003: Leadership guard check before BT execution
        """
        with _BT_GLOBAL_LOCK:
            # Resolve the effective leadership guard.
            #
            # This check is inside _BT_GLOBAL_LOCK for two reasons:
            #
            # 1. Thread safety: the blackboard is process-global.  Reading
            #    /is_leader outside the lock risks reading a value written by a
            #    concurrent outer execution that has not yet cleaned up, making
            #    this bridge's leadership decision depend on another request's
            #    raft state.  The lock serialises all BT executions, so by the
            #    time we read the blackboard here the previous execution's
            #    cleanup has already run (CLP-08-005, SYNC-09-003).
            #
            # 2. Accurate inheritance: an outer setup_tree() wrote is_leader
            #    to the blackboard before calling execute_tree(), which ticked
            #    the node that spawned this inner bridge.  Reading the
            #    blackboard here (still inside the same re-entrant lock
            #    acquisition) sees the outer value rather than a stale residue.
            #
            # The callable() guard rejects any non-callable that test pollution
            # or a future node might write under the /is_leader key, preventing
            # a TypeError from escaping the error net.
            inherited_raw = (
                self._inherited_port("is_leader")
                if not self._is_leader_explicit
                else None
            )
            inherited = inherited_raw if callable(inherited_raw) else None
            effective_is_leader = (
                inherited if inherited is not None else self.is_leader
            )
            if not effective_is_leader():
                msg = (
                    "BT execution skipped: this node is not the replication"
                    " leader"
                )
                self.logger.warning("%s", msg)
                # Nothing ticks, but a node may have registered its client
                # when the tree was built (a call-out seam does); the tree
                # ends here all the same (#6727).
                release_tree_clients(tree)
                return BTExecutionResult(
                    status=Status.FAILURE,
                    feedback_message=msg,
                    leader_skipped=True,
                )
            # Execution-scoped blackboard keys: each lives for exactly one BT
            # execution and is reset to its pre-execution state in the finally
            # block below, on EVERY outcome (SUCCESS, FAILURE, Sequence
            # short-circuit, or exception).  The finally block is the single
            # DRY teardown for anything that must not leak across executions —
            # see the comment there for why it covers both resource release and
            # cross-execution state hygiene (#3101).
            managed_keys = [
                "datalayer",
                "trigger_activity_factory",
                "sync_port",
                "is_leader",
                "wire_render_port",
                "case_projection_port",
                # The act's instant (ADR-0176).  Placed by the act's outermost
                # run and inherited by its nested ones; restoring it here is
                # what keeps one act's instant from reaching the next act.
                ACT_INSTANT_KEY,
                # Published by ResolveCreationTimeRevisionNode, read by
                # InitializeCreationEmbargoNode and RelayCreationTimeRevisionNode
                # (EP-04-011).  The writer ticks only on the creation arm, so a
                # redelivery that skips that arm would otherwise hand the
                # readers the previous execution's value, and the relay would
                # send an Invite no registration in this act asked for.
                "creation_time_revision_candidate",
                # Published by the node that builds a case's
                # Create(VulnerabilityCase), read by
                # CommitNativeLedgerEntriesNode as the genesis entry
                # (CLP-07-011).  The writer ticks only when this act builds
                # the Create, so a creation that built none must see no id,
                # not the previous execution's, or it would commit another
                # case's Create as its genesis.
                "create_case_activity_id",
                # Published by PublishEmbargoProposerNode, read by the embargo
                # adjudication nodes (CM-24-002).  A run that published none
                # must find none, not the previous execution's proposer, or
                # it would record another proposal's proposer's consent.
                "embargo_proposer_id",
                # Published by the RM adjudication guards
                # (CheckParticipantStatusAcceptableNode,
                # AdjudicateRMDeclarationNode), read by EmitRMGapNoteNode.
                # The note runs as a refusal effect (CLP-10-022) whenever any
                # precondition guard refuses, including one ahead of the
                # adjudication that never ticked it, so a previous
                # execution's anomaly must not survive to be noted again.
                "rm_transition_anomaly",
                # The executing actor's identity is execution-scoped too, and for
                # a sharper reason than the ports above.  Every node base in
                # `helpers/` re-reads `/actor_id` into `self.actor_id` in
                # `initialise()` — NOT in `setup()` — and py_trees calls
                # `initialise()` on every tick in which the node was not RUNNING.
                # So without this entry a later sibling of a node that made a
                # nested call read the *inner* execution's actor, not the actor
                # its own tree was executing as (#3516).
                #
                # Reconciliation makes `self.datalayer.actor_id` and `/actor_id`
                # the same actor, and the sites that pass the store's own actor
                # to a nested call (`case/nodes/participant/rm_closure.py`,
                # reached from `case/nodes/leave/advance.py` twice) usually pass
                # the value already on the blackboard.  Where a nested call runs
                # as another actor, `OwnerLeaveSeq`
                # (`case/receive_close_case_tree/closure_effects.py`) ticks the ledger-committing
                # sibling downstream of `AdvanceParticipantToRMClosedNode`, and a
                # leaked actor would reach `payloadSnapshot.actor`: a CLP-07-003
                # identity fault in a canonical entry.
                #
                # Restoring is safe, not merely safer: the restore runs in the
                # *inner* call's own `finally`, after its tree has finished, and
                # puts back exactly the value that same call snapshotted.  It
                # cannot overwrite a live execution.
                "actor_id",
                # The case a delivery is about.  A use case that knows its
                # case passes it as ``context_data``, which the line below
                # scopes; but six nodes publish ``/case_id`` as an *output
                # port* instead (``CaseLookupNode``,
                # ``LoadExistingCaseNode``, the replay and case-creation
                # nodes), and an output port is not ``context_data``, so
                # without this entry their value outlives the execution that
                # wrote it.  A later delivery whose own tree names no case —
                # ``create_ack_report_received_tree`` is one — then resolves
                # that stale id: ``ReceivedPathNode`` and
                # ``CheckIsCaseManagerNode`` read ``/case_id`` before the
                # activity's case (``activity_case_id``), so the path stage
                # refused an RK as a replica of a case the RK never named.
                # A tree that names its case seeds the port per node with
                # ``with_case_id``, which restores the key itself.  In a
                # single-process run the writer can even be a different
                # actor's execution (BT-09).
                "case_id",
                # Published, with ``/case_id``, by ``FindRefusedLedgerEntry``
                # as an output port (BT-25-009).  A later fault that names no
                # entry must find none, or the miss guard would admit it and
                # its refusal would lose its BT-25-010 reason.
                "refused_entry",
                # Published by ``FindOfferedReportNode`` as an output port:
                # the report a report trigger's Offer carries (BT-25-009).  A
                # later run whose lookup refuses before it publishes must find
                # no earlier run's report, or its report nodes would act on it.
                "report_id",
                # Published by ``FindReplyLedgerPositionNode`` as an output
                # port: the replier's own position a full-case Invite reply
                # carries (BT-25-009).  A later run whose lookup refuses
                # before it publishes must find no earlier run's position.
                "replier_ledger_position",
                # Published, with ``/case_id``, by
                # ``FindHeldFullCaseInviteNode`` as an output port: the floor
                # of the full-case Invite a reply answers (BT-25-009).  A
                # later run whose lookup refuses before it publishes must find
                # no earlier run's floor.
                "invite_floor",
                # Published by ``ChooseTriggerTerminationNode`` as an output
                # port: how a terminate-embargo trigger ends the embargo,
                # chosen at the act's instant (BT-25-009).  A later run whose
                # lookup refuses before it publishes must find no earlier
                # run's termination, or its commit would end another case's
                # embargo with it.
                "termination",
                # Published by ``FindInviteeReportStatementsNode`` as an
                # output port: what the original report states about a
                # direct invitee (ADR-0220).  A later Invite that carries no
                # statements must find none, or the CASE_MANAGER would seat
                # its invitee with another invitee's products.
                "report_statements",
                "announce_id",
                # The CASE_MANAGER's actor id, the one key for it
                # (BTND-03-022).  Published by ``FindCaseActorNode`` (replay),
                # ``ReceivedPathNode`` (path stage), ``CheckIsCaseManagerNode``
                # (manager-role guard) and ``ResolveCaseManagerNode`` (a
                # trigger's routing guard, ``None`` on each of its failure
                # arms, BT-17-003).  Read by ``AnnounceCaseOnGenesisRejectNode``,
                # ``SendMissingEntriesNode``, ``ConstructActivitiesNode`` and
                # ``SendTerminateEmbargoActivityNode`` strictly, and by
                # ``EmitCloseCaseNode`` if present.  Strict does not help
                # against a stale value, which is present: a previous
                # execution's value, possibly another actor's, would address a
                # genesis Announce, a replay or a trigger's activities to
                # another case's manager (BT-09, BTND-03-009).
                "case_actor_id",
                # The Reporter's proposed embargo terms, read by
                # InitializeCreationEmbargoNode and
                # ResolveCreationTimeRevisionNode (EP-04-003).  A use case
                # passes them as ``context_data`` when the Offer carries a
                # ``proposedEmbargo``, but ResolveReportCaseInputsNode
                # publishes them as output ports when a CSAF disclosure date
                # is the proposal instead (CSAF-03-001).  Without these
                # entries that CSAF value outlives its execution, and a later
                # proposal that states no terms creates its case under
                # another report's embargo (BT-09).
                "sender_proposed_embargo_duration",
                "sender_proposed_embargo",
                # Published by ResolveReportCaseInputsNode, read by
                # CreateCaseFromProposalNode and
                # LogCaseInputClaimOutcomesNode on the new-case arm: one
                # proposal's inputs must never fill another's case.
                "report_case_inputs",
                # Published by ConvertReportToCaseProposalNode, read by
                # ProposeReportCaseToActorNode: one report's proposal must
                # never be sent for another (CP-01-026).
                "case_proposal",
                # Intra-tree handoffs: each is published by one node for a
                # later sibling in the same tree (BTND-03-004).  A run whose
                # writer does not tick (a short-circuited Sequence, a skipped
                # arm, a guard that refuses first) must find no earlier run's
                # value, and a nested run that writes one must put back the
                # outer run's (BT-17-013).
                "abandoned_proposals",
                "accept_activity_id",
                "actor_default_embargo_duration",
                "append_status_participant",
                "append_status_status_obj",
                "case_actor_status_subjects",
                "case_copy_replaces",
                "default_embargo",
                "default_embargo_initialized",
                "embargo_id",
                "embargo_invite_recipients",
                "excluded_actor_ids",
                "fanout_recipients",
                "fanout_withheld",
                "initial_embargo_duration",
                "invitee_vf_status_id",
                "invitee_vf_status_subjects",
                "ledger_position_standing",
                "new_invite_participant",
                "offered_record",
                "owner_status_subjects",
                "protocol_default_embargo_duration",
                "replay_case_id",
                "replay_case_ledger_entries",
                "replay_from_index",
                "replay_peer_id",
                "reporter_status_subjects",
                "rm_closure_path",
                # A key a node publishes and this list leaves out is listed,
                # with the reason no later run can read its value, in the
                # architecture test that fails on a published key in neither
                # list (BT-17-020): test/architecture/
                # test_bridge_managed_keys_cover_published_keys.py.
            ]
            # setup_tree() also writes /activity (when one is supplied) and one
            # key per **context_data entry, so those are execution-scoped for
            # exactly the same reason as the fixed keys above — with the same
            # sharpness that a *nested* execute_with_setup passing the same key
            # overwrites the outer execution's value and, without this, never
            # puts it back.  The outer tree then resumes ticking against the
            # inner call's activity or case_id (#3161).
            #
            # Every key a call-out seam in the tree may write (BT-17-020).  A
            # seam writes its answer through its own blackboard client, not
            # an output port, and a later sibling reads it, so the seam leaves
            # it in place when its tick ends and only the run's end can
            # restore it.  The keys come from each seam's contract, so a new
            # contract needs no entry here.
            managed_keys += [
                "activity",
                # The run's thread (RF-08-005): placed by the outermost run,
                # inherited by every nested one, so it ends with the act.
                RUN_CAUSE_KEY,
                *context_data.keys(),
                *call_out_written_keys(tree),
            ]
            storage = py_trees.blackboard.Blackboard.storage
            # Both spellings of every key, and "absent" kept distinct from
            # "None" — see blackboard_scope for why each matters.  Shared with
            # the inbox pipeline, which needs the identical guarantee (#3534).
            previous_values = snapshot_keys(storage, managed_keys)
            try:
                # Two try blocks, not one, so the label always names the phase
                # that actually failed.  A single combined block reported an
                # error raised during the ticks as "BT setup failed", which
                # sends a reader to the wiring when the bug is in a node (#3085).
                #
                # Each is inside a try for the same reason execute_tree() moved
                # bt.setup() inside its own: setup_tree() does fallible work
                # (store cloning, port construction, register_key/setattr over
                # arbitrary context_data), and a programming error there used to
                # escape BTBridge entirely — unclassified, and into a FastAPI
                # background task.  Classify it like any other internal error
                # rather than letting the one call outside the net through
                # (CONCERN-3019).
                try:
                    self._place_act_instant(at)
                    place_run_cause()
                    bt = self.setup_tree(
                        tree, actor_id, activity, **context_data
                    )
                except VultronRefusalError as e:
                    return self._exception_result(e, prefix="BT setup failed")
                # BTBridge setup boundary (CS-23-001): any other error setting
                # the tree up is classified as internal, never raised into the
                # caller's background task.
                except Exception as e:  # noqa: BLE001  # BTBridge setup boundary
                    return self._exception_result(
                        e, prefix="BT setup failed", internal_error=True
                    )

                # execute_tree() has its own catch-all, so in the current code
                # nothing reaches these two handlers.  They are the guarantee
                # rather than the mechanism: "a BT execution never escapes the
                # bridge" stays true if that catch-all is ever narrowed, and if
                # something does escape it is labelled as execution, not setup.
                try:
                    return self.execute_tree(bt, max_iterations)
                except VultronRefusalError as e:
                    return self._exception_result(
                        e, prefix="BT execution failed"
                    )
                except Exception as e:  # noqa: BLE001  # BTBridge execution boundary
                    return self._exception_result(
                        e, prefix="BT execution failed", internal_error=True
                    )
            finally:
                # Restore managed blackboard keys to their pre-execution state.
                # Blackboard.storage is process-global, so anything setup_tree()
                # or the ticked nodes write there outlives the execution unless
                # reset here.  This single finally is the DRY teardown for two
                # otherwise-separate hazards:
                #
                #  1. Resource release.  setup_tree() writes SqliteDataLayer and
                #     TriggerActivityAdapter objects (both hold sqlite3
                #     connections); leaving them keeps the connections alive
                #     until the next execution overwrites the key.  That delayed
                #     release causes ResourceWarning: unclosed database when GC
                #     runs at an unpredictable moment — typically during the
                #     next test's SQL activity, which pytest promotes to a test
                #     failure via PytestUnraisableExceptionWarning (pytest
                #     9.1.0+).
                #
                #  2. Cross-execution state hygiene.  A node-written key such as
                #     rm_transition_anomaly can be left stranded when a
                #     Sequence FAILURE-short-circuits before its owning node
                #     ticks (#3101).  Resetting it here guarantees no stale
                #     hand-off state bleeds into the next execution, no matter
                #     which node aborted or why.
                #
                # ``trigger_activity_factory`` is included here even though
                # each setup_tree() call re-writes it: restoring the previous
                # value (or removing it when it was absent) ensures that the
                # previous TriggerActivityAdapter reference is released
                # promptly rather than being held until the next execution.
                # Nested execute_with_setup calls are safe because the RLock
                # is reentrant and previous_values captures the outer call's
                # state, so the inner call restores exactly what the outer
                # call wrote.
                restore_keys(storage, previous_values)
                #  3. Registry release.  Every node's setup() registers a
                #     blackboard client in py_trees' process-global registry,
                #     which keeps it until it is unregistered, collected or
                #     not.  The tree was built for this run, so its clients
                #     end here; left registered, each run grew the registry by
                #     one client per node for the life of the process (#6727).
                #     A nested run releases only its own tree.
                release_tree_clients(tree)
