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

"""
Report validation behavior tree composition.

:func:`create_validate_report_subtree` is the **single** definition of the
validate-report workflow.  Both the trigger-side tree
(:func:`create_validate_report_tree`) and the received-side tree
(``received_report_trees.create_validate_report_received_tree``) are built from
it; there is no hand-mirrored copy to keep in sync (ARCH-15-004, ISSUE-2548).

Structure:

    ValidateReportBT (Selector, memory=False)
    ├─ CheckRMStateValid                     # early exit on a latched link
    │                                        # (received side only: the
    │                                        # trigger latches nothing)
    └─ ValidationFlow (Sequence, memory=False)
       ├─ CheckRMStateReceivedOrInvalid      # RM precondition
       ├─ EvaluateReportCredibility          # call-out point
       ├─ EvaluateReportValidity             # call-out point
       ├─ RequireCaseForReport               # case must be in *this* store
       ├─ EnsureEmbargoExists                # embargo present, unless the
       │                                     # case is not embargo-eligible
       │                                     # (DUR-07-004, EP-04-008)
       └─ ValidationActions (Sequence, memory=False)
          ├─ TransitionRMtoValid             # write + RM latch (received) or
          │                                  # check only (trigger)
          └─ EmitValidateReportActivity      # only when emit=True

Why the guards precede the actions
----------------------------------
``RM.VALID`` is case-scoped: DUR-07-004 requires an established embargo for
an embargo-eligible case, and engage-case reads the participant's case-scoped
RM state.  Both live on the
``VulnerabilityCase``, which reaches a non-CaseActor participant only as a
``Create(VulnerabilityCase)`` replica (ADR-0041, ADR-0073, PCR-01-003).  Every
precondition that depends on that replica is therefore checked *before* the
first write, so a tick that runs ahead of the replica does nothing at all rather
than half of the transition (ID-04-005, ISSUE-2548).

Previously the root had two branches — ``EmitAndValidate`` and a structurally
duplicated ``ValidationOrShortcutFallback`` — and ``TransitionRMtoValid`` ran
before ``EnsureEmbargoExists``.  When the case was absent, the first branch
wrote the report-phase ``RM.VALID`` latch and then failed on the embargo check;
the root Selector fell through to the duplicate branch, whose
``CheckRMStateValid`` read the latch the failed branch had just written and
returned SUCCESS.  The tree reported success, the participant stayed at
``RECEIVED``, and the latch made every subsequent ``validate-report`` short-
circuit — so the two halves could never reconverge.

Per ADR-0015, case and participant creation occurs at RM.RECEIVED (in
``SubmitReportReceivedUseCase`` via ``create_receive_report_case_tree``).
``ValidationActions`` only transitions state and emits; it never creates a case.

``validate-report`` advances RM to VALID only.  The engage/defer decision
(RM → ACCEPTED or RM → DEFERRED) is a distinct, explicit protocol step driven by
a separate ``engage-case`` or ``defer-case`` trigger.  These are intentionally
separate: a receiver may validate a report and still choose to defer it without
ever engaging.

Phase 1 simplifications:
- No invalidation fallback (validation always succeeds)
- No information gathering loop (no data collection)
- Deterministic call-out points (always SUCCESS)

Future enhancements (Phase 2+):
- Add InvalidateReport fallback sequence
- Implement real policy evaluation logic
- Wire ``call_out.gather_info_factory`` into an EnoughInfoOrGather Selector

Per specs/behavior-tree-integration.yaml BT-06 requirements.
"""

import logging
from typing import TYPE_CHECKING

import py_trees

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import REPORT_ID
from vultron.core.behaviors.call_out.bundles.validation import (
    VALIDATION_DETERMINISTIC,
)
from vultron.core.behaviors.case.nodes.case_lookup import (
    CaseFoundForReport,
    RequireCaseForReport,
)
from vultron.core.behaviors.report.nodes import (
    CheckRMStateReceivedOrInvalid,
    CheckRMStateValid,
    EnsureEmbargoExists,
    TransitionRMtoValid,
)
from vultron.core.behaviors.report.nodes.emit import EmitValidateReportActivity
from vultron.core.states.rm import RMRule

if TYPE_CHECKING:
    from vultron.core.behaviors.call_out.bundles.validation import (
        ValidationCallOutBundle,
    )

logger = logging.getLogger(__name__)


def create_validate_report_subtree(
    report_id: str | None,
    offer_id: str,
    *,
    sender_actor_id: str | None = None,
    call_out: ValidationCallOutBundle | None = None,
    captured: dict | None = None,
    emit: bool = True,
    name: str = "ValidateReportBT",
    rm_rule: RMRule = RMRule.TRANSITION,
    written_ids: list[str] | None = None,
    record_participant: bool = True,
    case_published: bool = False,
) -> py_trees.behaviour.Behaviour:
    """Build the canonical validate-report subtree.

    This is the one definition of the workflow; callers differ only in the
    keyword arguments below.  Because a py_trees node may not have two parents,
    call this factory once per tree — each call yields independent instances.

    Args:
        report_id: ID of the VulnerabilityReport to validate, seeded for
            each node that reads ``/report_id``; ``None`` when the enclosing
            tree's lookup publishes the key instead (the trigger side,
            BT-25-009).
        offer_id: ID of the Offer activity that carried the report.
        sender_actor_id: Actor whose RM state advances, when it is not the
            blackboard ``actor_id``.  Pass the message sender on the received
            side, where the tree runs under ``receiving_actor_id`` (ADR-0022).
        call_out: Bundle supplying the credibility / validity call-out points.
            Defaults to ``VALIDATION_DETERMINISTIC``.  The produced nodes must
            honour the blackboard contract of ``EvaluateReportCredibility`` /
            ``EvaluateReportValidity``.
        captured: Optional dict; ``captured["activity"]`` is set to the
            serialised emitted activity on success (DL-06-001, AC-1).
        emit: When ``True``, ``ValidationActions`` ends with a
            ``Read(Offer(VulnerabilityReport))``-style emit to the Case Actor so
            its inbox can write the canonical ledger entry (ADR-0021 CLP-10-027).
            Pass ``False`` on the received side: the activity being handled *is*
            that message, and re-emitting it would loop.
        name: Root node name.
        rm_rule: The RM rule the participant write is held to.  The trigger
            side keeps ``TRANSITION``; the received side passes
            ``DECLARATION``, because the write records the state the sender
            declared, which the received-side acceptance rule adjudicates
            (RSH-06-006).
        written_ids: Given to the participant write, which reports in it the
            id of the status it writes.  The received side passes it so the
            CASE_MANAGER can commit that status as its own entry
            (CLP-07-013).
        record_participant: ``False`` checks the move and writes nothing,
            leaving the link and the sender's participant to the
            CASE_MANAGER.  The trigger side passes it (RSH-08-006, CM-23-016).
        case_published: ``True`` when the enclosing tree's lookup already
            published the report's case on ``/case_id`` (the received side,
            BT-25-009): the subtree then only checks that it did, so the
            lookup stays the key's one source (BT-25-011).  ``False`` looks
            the case up here (the trigger side).

    Returns:
        Root node of the validation subtree (a Selector).
    """
    bundle = call_out if call_out is not None else VALIDATION_DETERMINISTIC
    report = {REPORT_ID: report_id}

    # The transition comes first: on the trigger side it is the check that
    # refuses a move before anything is sent and writes nothing (RSH-08-006);
    # on the received side it is the CASE_MANAGER's write and link latch.
    action_children: list[py_trees.behaviour.Behaviour] = [
        with_act_keys(
            TransitionRMtoValid(
                offer_id=offer_id,
                sender_actor_id=sender_actor_id,
                rm_rule=rm_rule,
                written_ids=written_ids,
                record_participant=record_participant,
            ),
            report,
        )
    ]
    if emit:
        # Not masked: the trigger writes nothing of its own (RSH-08-006), so
        # the send is the whole effect, and a send that fails fails the
        # trigger rather than reporting a validation nobody received.
        action_children.append(
            with_act_keys(
                EmitValidateReportActivity(
                    offer_id=offer_id, captured=captured
                ),
                report,
            )
        )

    validation_actions = py_trees.composites.Sequence(
        name="ValidationActions",
        memory=False,
        children=action_children,
    )

    validation_flow = py_trees.composites.Sequence(
        name="ValidationFlow",
        memory=False,
        children=[
            with_act_keys(
                CheckRMStateReceivedOrInvalid(sender_actor_id=sender_actor_id),
                report,
            ),
            bundle.credibility_factory("EvaluateReportCredibility"),
            bundle.validity_factory("EvaluateReportValidity"),
            with_act_keys(
                CaseFoundForReport()
                if case_published
                else RequireCaseForReport(),
                report,
            ),
            with_act_keys(EnsureEmbargoExists(), report),
            validation_actions,
        ],
    )

    root = py_trees.composites.Selector(
        name=name,
        memory=False,
        children=[
            with_act_keys(
                CheckRMStateValid(sender_actor_id=sender_actor_id), report
            ),
            validation_flow,
        ],
    )
    logger.debug(
        "Created %s for report=%s offer=%s sender=%s emit=%s",
        name,
        report_id,
        offer_id,
        sender_actor_id,
        emit,
    )
    return root


def create_validate_report_tree(
    offer_id: str,
    captured: dict | None = None,
    call_out: ValidationCallOutBundle | None = None,
    sender_actor_id: str | None = None,
) -> py_trees.behaviour.Behaviour:
    """Create the trigger-side behavior tree for the report validation workflow.

    Thin wrapper over :func:`create_validate_report_subtree` with ``emit=True``:
    the operator triggered this, so the ``validate-report`` activity must be
    sent to the Case Actor (CASE_MANAGER participant) whose inbox executes the
    guarded commit (ADR-0021 CLP-10-027, CLP-09-001, CLP-10-003).

    Checks the move and sends; it writes nothing of its own.  The
    CASE_MANAGER records the move when it accepts the validation and commits
    that status as its own entry, and the actor's replica copies it from the
    ledger (RSH-08-006, CLP-07-013, CM-23-016).
    The engage/defer decision is a separate, explicit protocol step the
    operator must trigger via ``engage-case`` or ``defer-case``.

    Every node reads the report from ``/report_id``, which the trigger's
    lookup publishes from the Offer before the tree runs (BT-25-009).

    Args:
        offer_id: ID of Offer activity containing the report.
        captured: Optional dict; ``captured["activity"]`` is set to the
            serialised activity dict on success (DL-06-001, AC-1).
        call_out: Bundle supplying the credibility / validity call-out points.

    Returns:
        Root node of the validation behavior tree (Selector).

    Example:
        >>> tree = create_validate_report_tree(
        ...     offer_id="https://example.org/activities/offer-123"
        ... )
        >>> from vultron.core.behaviors.bridge import BTBridge
        >>> bridge = BTBridge()
        >>> result = bridge.execute_with_setup(
        ...     tree,
        ...     actor_id="https://example.org/actors/vendor",
        ...     datalayer=get_datalayer("https://example.org/actors/vendor"),
        ...     report_id="https://example.org/reports/report-123",
        ... )
        >>> print(result.status)
        Status.SUCCESS
    """
    tree = create_validate_report_subtree(
        report_id=None,
        offer_id=offer_id,
        call_out=call_out,
        captured=captured,
        emit=True,
        sender_actor_id=sender_actor_id,
        record_participant=False,
    )
    logger.info("Created ValidateReportBT for offer=%s", offer_id)
    return tree
