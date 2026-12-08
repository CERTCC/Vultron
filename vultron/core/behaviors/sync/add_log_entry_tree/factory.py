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

"""The Add(CaseLedgerEntry) received-tree factory."""

import py_trees

from vultron.core.behaviors.case.nodes.path_branch import OnPaths
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.sender_entitlement import SenderRule
from vultron.core.behaviors.sender_guard import LedgerActivityContext
from vultron.core.behaviors.sync.add_log_entry_tree.effect_slots import (
    create_log_entry_event_effects,
)
from vultron.core.behaviors.sync.nodes import (
    BufferPreGenesisEntryNode,
    CheckEntryAgreesWithCasePositionNode,
    CheckEntryHashIntactNode,
    CheckHashOrRejectOnMismatchNode,
    CheckLedgerEntryAlreadyStoredNode,
    EntryNotAheadOfHeldCaseCopyNode,
    EntryReflectedByCaseCopyNode,
    HoldEntryAheadOfHeldCaseCopyNode,
    LogDeliveryConfirmationNode,
    PersistReceivedLogEntryNode,
    ReconstructChainTailNode,
    ReplayHeldCaseCopyNode,
    ReplayHeldSuccessorNode,
    SendGenesisRejectOnMissingCaseNode,
)
from vultron.core.behaviors.sync.nodes.case_copy_effect import (
    StoreRecordsReflectedEntryCarriesNode,
)
from vultron.core.behaviors.sync.nodes.ledger_entry_fault import (
    EmitLedgerEntryFaultNode,
)
from vultron.core.behaviors.sync.nodes.own_add import (
    AddedEntryIsNotOwnEchoNode,
)
from vultron.core.models.fault_classes import (
    VULTRON_FAILURE_LEDGER_ENTRY_REFUSED_HASH_MISMATCH,
)

#: The branch the tree runs at the case's CASE_MANAGER: past the sender
#: guard, an announcement it admits is the CASE_MANAGER's own, echoed back.
AT_CASE_MANAGER = "ConfirmOwnEchoedAdd"

#: The branch the tree runs at every other receiver it declares.
OFF_CASE_MANAGER = "ProcessAddedEntry"


def create_add_log_entry_tree(
    *, sender_rule: SenderRule
) -> py_trees.behaviour.Behaviour:
    """Create the BT for an inbound ``Add(CaseLedgerEntry)``.

    The sender must be the CASE_MANAGER of the case the announced entry
    names (SYNC-13-006, HP-01-006).  The factory composes that guard from the
    use case's declared rule, ahead of the branches; its node reads the case
    from the entry when the tree runs
    (:class:`~vultron.core.behaviors.sender_guard.LedgerActivityContext`).
    At the CASE_MANAGER an admitted announcement is therefore its own, echoed
    back, and only confirms delivery; off that path it is processed against
    the local chain.

    Which receiver this is comes from the tree's path declaration, asked once
    at the path door stage (HP-01-036, HP-01-038): the tree declares all three
    paths, because the pre-genesis window is a receiver that holds no replica
    of the case yet, and the two branches are the stage's answer read back,
    never a second role question (ADR-0153).

    Args:
        sender_rule: The use case's declared sender rule (HP-01-008).
    """
    log_entry_event_effects = create_log_entry_event_effects()
    # When the VulnerabilityCase is not yet seeded on this replica, chain tail
    # reconstruction fails and no tail_hash is available for the mismatch check.
    # Wrap reconstruct in a Selector so that on failure we (1) hold the received
    # Add so the case-seed path can replay it once the genesis anchor is
    # known (SYNC-15-004, SYNC-15-005, #2186), and (2) ask for the case with a
    # genesis Reject (stating no ledger position, read as "replay from
    # genesis") as the loss backstop, at most once per case per interval,
    # exiting the Sequence without persisting the entry (SYNC-15-001,
    # SYNC-15-016, CLP-08-005).  FailureIsSuccess lets the Reject limit run
    # whether or not the entry was buffered, mirroring
    # CheckHashOrRejectOnMismatchNode's forward-gap buffer-and-reject
    # structure.
    reconstruct_or_reject = py_trees.composites.Selector(
        name="ReconstructOrRejectOnMissingCase",
        memory=False,
        children=[
            ReconstructChainTailNode(name="ReconstructChainTail"),
            py_trees.composites.Sequence(
                name="BufferAndRejectOnMissingCase",
                memory=False,
                children=[
                    py_trees.decorators.FailureIsSuccess(
                        name="BufferIfPreGenesis",
                        child=BufferPreGenesisEntryNode(
                            name="BufferPreGenesisEntry"
                        ),
                    ),
                    # Fallback: send the genesis Reject, with the sentinel
                    # tail_hash="" ReconstructChainTailNode wrote before
                    # failing keying its id; it states no ledger position
                    # (SYNC-18-017).  At most one per case per interval, the
                    # held entries draining once the case arrives
                    # (SYNC-15-016, SYNC-15-017).
                    SendGenesisRejectOnMissingCaseNode(
                        name="RejectOnMissingCase"
                    ),
                ],
            ),
        ],
    )
    process_and_store = py_trees.composites.Sequence(
        name="ProcessAndStore",
        memory=False,
        children=[
            reconstruct_or_reject,
            CheckHashOrRejectOnMismatchNode(
                name="CheckHashOrRejectOnMismatch"
            ),
            # An entry at the case's position, or at the position of the
            # copy held for the chain, with another hash is from a different
            # chain: refused at ERROR, never stored (SYNC-16-025).
            CheckEntryAgreesWithCasePositionNode(
                name="CheckEntryAgreesWithCasePosition"
            ),
            # An entry past a held copy the chain has already reached waits
            # for that copy's adoption: the case does not reflect the entries
            # before it yet (SYNC-16-005).  Its Add is held and the
            # adoption's drain replays it.
            py_trees.composites.Selector(
                name="WaitBehindHeldCaseCopy",
                memory=False,
                children=[
                    EntryNotAheadOfHeldCaseCopyNode(
                        name="EntryNotAheadOfHeldCaseCopy"
                    ),
                    py_trees.composites.Sequence(
                        name="HoldUntilCaseCopyAdopted",
                        memory=False,
                        children=[
                            HoldEntryAheadOfHeldCaseCopyNode(
                                name="HoldEntryAheadOfHeldCaseCopy"
                            ),
                            py_trees.behaviours.Failure(
                                name="NotAppliedUntilCaseCopyAdopted"
                            ),
                        ],
                    ),
                ],
            ),
            # An entry the case copy held for the chain already reflects is
            # stored without its effects: the copy holds them and becomes the
            # case once the chain reaches it, so the case never reflects an
            # entry the chain does not store (SYNC-16-005).  Only the records
            # it carries that the copy names by id are copied (SYNC-16-023,
            # CM-23-016).
            py_trees.composites.Selector(
                name="ApplyEffectsUnlessReflected",
                memory=False,
                children=[
                    py_trees.composites.Sequence(
                        name="StoreReflectedEntry",
                        memory=False,
                        children=[
                            EntryReflectedByCaseCopyNode(
                                name="EntryReflectedByCaseCopy"
                            ),
                            StoreRecordsReflectedEntryCarriesNode(
                                name="StoreRecordsReflectedEntryCarries"
                            ),
                        ],
                    ),
                    # A reflected entry whose records fail to store must not
                    # fall through to its effects: the guard is repeated so
                    # that branch admits only an entry the copy lacks.
                    py_trees.composites.Sequence(
                        name="ApplyUnreflectedEntry",
                        memory=False,
                        children=[
                            py_trees.decorators.Inverter(
                                name="EntryNotReflectedByCaseCopy",
                                child=EntryReflectedByCaseCopyNode(
                                    name="CheckEntryReflectedByCaseCopy"
                                ),
                            ),
                            log_entry_event_effects,
                        ],
                    ),
                ],
            ),
            PersistReceivedLogEntryNode(name="PersistReceivedLogEntry"),
        ],
    )
    entry_processing = py_trees.composites.Selector(
        name="EntryProcessing",
        memory=False,
        children=[
            CheckLedgerEntryAlreadyStoredNode(
                name="CheckLogEntryAlreadyStored"
            ),
            process_and_store,
        ],
    )
    # Off the manager path the entry is processed against the local chain.
    off_case_manager = OnPaths.off_case_manager(
        OFF_CASE_MANAGER,
        # An Add this store sent, at a store holding no replica of the
        # case, is an anomaly rather than the pre-genesis window
        # (SYNC-15-001, ADR-0087).
        AddedEntryIsNotOwnEchoNode(name="AddedEntryIsNotOwnEcho"),
        # An entry that fails its own hash is refused before it can be
        # buffered, applied or stored, and before the already-stored
        # shortcut could skip it unlogged (SYNC-03-006).  The refusal is
        # reported to the CASE_MANAGER with its own fault, and the
        # Selector still fails (SYNC-03-007).
        py_trees.composites.Selector(
            name="HashIntactOrFault",
            memory=False,
            children=[
                CheckEntryHashIntactNode(name="CheckEntryHashIntact"),
                EmitLedgerEntryFaultNode(
                    VULTRON_FAILURE_LEDGER_ENTRY_REFUSED_HASH_MISMATCH,
                    name="EmitHashMismatchFault",
                ),
            ],
        ),
        entry_processing,
        # The entry this delivery stored (or found stored) may bring the
        # chain to a held copy's position: that Announce, as it was
        # received, is replayed through this actor's inbox and adopts the
        # copy (SYNC-16-007, SYNC-14-009).
        ReplayHeldCaseCopyNode(name="ReplayHeldCaseCopy"),
        # It may also be the predecessor a held Add waits on.  That Add, as it was
        # received, is replayed through this actor's inbox as its own
        # delivery; its tree replays the next one (SYNC-14-009, ADR-0135).
        ReplayHeldSuccessorNode(name="ReplayHeldSuccessor"),
        body_name="ProcessAddedEntryBody",
    )
    # The replication envelope is never itself a canonical entry (CLP-10-004),
    # so there is no commit stage (``case_id=None``); intake records the
    # received Add only and leaves the inlined entry to the chain check.
    return create_receive_activity_tree(
        name="AddLogEntryReceivedBT",
        case_id=None,
        precondition_guards=[],
        # Three receivers, three branches (HP-01-038): the CASE_MANAGER gets
        # its own announcement echoed back, a participant replica processes
        # it against the local chain, and a store that holds no replica of
        # the case is in the pre-genesis window and holds the entry until the
        # genesis anchor arrives, which is why the no-case path is declared
        # too (SYNC-15-001, SYNC-15-004, HP-01-041).
        paths={
            ReceivedPath.CASE_MANAGER,
            ReceivedPath.PARTICIPANT_REPLICA,
            ReceivedPath.NO_CASE,
        },
        sender_rule=sender_rule,
        sender_context=LedgerActivityContext(),
        replica_effects=[
            OnPaths.at_case_manager(
                AT_CASE_MANAGER,
                LogDeliveryConfirmationNode(name="LogDeliveryConfirmation"),
            ),
            off_case_manager,
        ],
    )
