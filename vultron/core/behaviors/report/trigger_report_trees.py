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

"""Behavior tree factories for report-lifecycle trigger use cases.

Each factory produces a ``py_trees.composites.Sequence`` that implements the
outbound protocol handling for one of the report-lifecycle trigger
operations:

- ``AckReport``        — emit Read(Offer(VulnerabilityReport)) (RK) to the reporter
- ``InvalidateReport`` — emit TentativeReject activity + transition RM → INVALID
- ``RejectReport``     — guard (report in no case) + guard (RM may close) +
                         emit CloseReport activity + transition RM → CLOSED

The ``CloseReport`` emitter fails closed when the report belongs to a case:
an actor closes its part in a case by ``Leave(VulnerabilityCase)``, through the
``leave-case`` trigger (TRIG-13-001), and no actor sends
``Reject(Offer(VulnerabilityReport))`` for a report a case holds (CM-23-052,
CM-23-053).

Trees are run via ``BTBridge.execute_with_setup()`` in the corresponding
trigger use case.  Every node reads the report from ``/report_id``
(BTND-01-008), which the trigger's lookup publishes from the Offer the
request names before the tree runs (``FindOfferedReportNode``, BT-25-009).

Per issue #849 AC-1 through AC-3 and specs/behavior-tree-integration.yaml
BT-15-001, BT-15-002.
"""

import logging

import py_trees

from vultron.core.behaviors.act_transaction import ActTransaction
from vultron.core.behaviors.report.nodes.close_conditions import (
    CheckReportClosable,
    CheckReportHasNoCase,
)
from vultron.core.behaviors.report.nodes.emit import (
    EmitAckReportActivity,
    EmitCloseReportActivity,
    EmitInvalidateReportActivity,
    EmitSubmitReportActivity,
)
from vultron.core.behaviors.report.nodes.rm_transitions import (
    TransitionRMtoClosed,
    TransitionRMtoInvalid,
)
from vultron.core.behaviors.report.nodes.submitted_report import (
    StoreSubmittedReportNode,
)

logger = logging.getLogger(__name__)


def create_ack_report_trigger_tree(
    offer_id: str,
    note: str | None = None,
    captured: dict | None = None,
) -> py_trees.behaviour.Behaviour:
    """Create the BT for the ack-report trigger workflow.

    Emits ``RmReadReportActivity`` (``Read(Offer(VulnerabilityReport))``, RK) to the
    reporter (RMB-08-003).  An acknowledgement moves no RM state, so the tree
    has no transition node.

    Structure::

        AckReportTriggerBT (Sequence)
        └─ EmitAckReportActivity  # emit RK to the Offer's actor + queue

    Args:
        offer_id: ID of the Offer being acknowledged.
        note: Optional free text carried as the RK's ``content``
            (TRIG-03-003).
        captured: Optional dict; ``captured["activity"]`` is set to the
            serialised activity dict on success (DL-06-001).

    Returns:
        Root node of the ``AckReportTriggerBT`` Sequence.
    """
    root = py_trees.composites.Sequence(
        name="AckReportTriggerBT",
        memory=False,
        children=[
            EmitAckReportActivity(
                offer_id=offer_id,
                content=note,
                captured=captured,
            ),
        ],
    )
    logger.debug(
        "Created AckReportTriggerBT for offer=%s",
        offer_id,
    )
    return root


def create_invalidate_report_trigger_tree(
    offer_id: str,
    captured: dict | None = None,
    sender_actor_id: str | None = None,
) -> py_trees.behaviour.Behaviour:
    """Create the BT for the invalidate-report trigger workflow.

    Emits ``RmInvalidateReportActivity`` (TentativeReject) and records the
    actor's RM state as INVALID for the report.

    Structure::

        InvalidateReportTriggerBT (Sequence)
        ├─ EmitInvalidateReportActivity  # emit activity + queue in outbox
        └─ TransitionRMtoInvalid         # persist report-phase RM.INVALID

    Args:
        offer_id: ID of the Offer being invalidated.
        captured: Optional dict; ``captured["activity"]`` is set to the
            serialised activity dict on success (DL-06-001, AC-1).

    Returns:
        Root node of the ``InvalidateReportTriggerBT`` Sequence.
    """
    root = py_trees.composites.Sequence(
        name="InvalidateReportTriggerBT",
        memory=False,
        children=[
            EmitInvalidateReportActivity(
                offer_id=offer_id,
                captured=captured,
            ),
            TransitionRMtoInvalid(
                offer_id=offer_id,
                sender_actor_id=sender_actor_id,
            ),
        ],
    )
    logger.debug(
        "Created InvalidateReportTriggerBT for offer=%s",
        offer_id,
    )
    return root


def create_reject_report_trigger_tree(
    offer_id: str,
    captured: dict | None = None,
    sender_actor_id: str | None = None,
    result_out: dict | None = None,
) -> py_trees.behaviour.Behaviour:
    """Create the BT for the reject-report trigger workflow.

    Emits ``RmCloseReportActivity`` (hard-close/Reject) and records the
    actor's RM state as CLOSED for the report.  It does NOT refuse a prior
    CLOSED state — a repeat hard-reject is a status confirmation.

    A report that belongs to a case is refused first, before anything is
    emitted: its Case Owner closes the case by ``Leave(VulnerabilityCase)``
    (CM-23-053).

    The hard-reject writes ``CLOSED`` only through a transition the RM table
    permits: from *Received* it is the ``R → C`` transition (RMB-14-004), and
    from *Valid*, which has no close edge (VP-02-004), it is refused before
    anything is emitted.

    Structure::

        RejectReportTriggerBT (Sequence)
        ├─ CheckReportHasNoCase     # guard: FAILURE if a case holds the report
        ├─ CheckReportClosable      # guard: FAILURE if RM has no close edge
        ├─ EmitCloseReportActivity  # emit activity + queue in outbox
        └─ TransitionRMtoClosed     # persist report-phase RM.CLOSED

    Args:
        offer_id: ID of the Offer being rejected.
        captured: Optional dict; ``captured["activity"]`` is set to the
            serialised activity dict on success (DL-06-001, AC-1).
        sender_actor_id: The rejecting actor.
        result_out: Optional mutable dict; ``result_out["error"]`` is set to a
            ``VultronInvalidStateTransitionError`` when a case holds the
            report or the report's RM state has no close edge.

    Returns:
        Root node of the ``RejectReportTriggerBT`` Sequence.
    """
    root = py_trees.composites.Sequence(
        name="RejectReportTriggerBT",
        memory=False,
        children=[
            CheckReportHasNoCase(result_out=result_out),
            CheckReportClosable(result_out=result_out),
            EmitCloseReportActivity(
                offer_id=offer_id,
                captured=captured,
            ),
            TransitionRMtoClosed(
                offer_id=offer_id,
                sender_actor_id=sender_actor_id,
            ),
        ],
    )
    logger.debug(
        "Created RejectReportTriggerBT for offer=%s",
        offer_id,
    )
    return root


def submit_report_trigger_bt(
    report_id: str,
    recipient_id: str,
    captured: dict | None = None,
    proposed_embargo_id: str | None = None,
) -> py_trees.behaviour.Behaviour:
    """Create the BT for the submit-report trigger workflow.

    Stores the report the trigger authored, its ``VultronReportCaseLink`` and
    any embargo terms it proposes, then emits ``Offer(VulnerabilityReport)``
    addressed to *recipient_id* and queues the offer ID in the actor's
    outbox, all in one transaction: when the Offer cannot be queued, the
    report is not kept either (ADR-0146).  When *proposed_embargo_id* names
    the Reporter's proposed ``EmbargoEvent`` for the report, the Offer
    carries it as ``proposedEmbargo`` (EP-04-004).

    The store node reads the report, the recipient and the terms from the
    act's keys, which the trigger seeds for the tree
    (:class:`~vultron.core.behaviors.report.nodes.submitted_report.StoreSubmittedReportNode`).

    Structure::

        SubmitReportTriggerBT (ActTransaction)
        ├─ StoreSubmittedReportNode   # report, case link, proposed terms
        └─ EmitSubmitReportActivity   # emit offer + queue in outbox

    Args:
        report_id: ID of the VulnerabilityReport the tree stores.
        recipient_id: Actor URI to send the offer to.
        captured: Optional dict; ``captured["offer"]`` is set to the
            serialised offer dict on success.
        proposed_embargo_id: ID of the Reporter's ``EmbargoEvent`` proposing
            terms for the report, or ``None`` for no proposal.

    Returns:
        Root node of the ``SubmitReportTriggerBT`` transaction.
    """
    root = ActTransaction(
        name="SubmitReportTriggerBT",
        children=[
            StoreSubmittedReportNode(),
            EmitSubmitReportActivity(
                report_id=report_id,
                recipient_id=recipient_id,
                captured=captured,
                proposed_embargo_id=proposed_embargo_id,
            ),
        ],
    )
    logger.debug(
        "Created SubmitReportTriggerBT for report=%s recipient=%s",
        report_id,
        recipient_id,
    )
    return root
