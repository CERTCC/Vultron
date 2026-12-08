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
AddParticipantStatus behavior tree composition.

Composes the DEMOMA-07-003 workflow as a Sequence BT
(step 3 raw peer re-broadcast removed per DEMOMA-07-005).

StatusAdoptionGate, the one authorization gate (ADR-0046, ADR-0166, RSH-01-001 to RSH-01-004):
after ``AppendParticipantStatusNode`` records the raw peer update, a
``StatusAdoptionGate`` (Selector/Fallback) decides whether the CaseActor
should adopt the status, then ``EmitCaseStatusUpdateNode`` writes the
post-adoption CaseStatus, adding every P, X or A latch the sender reported and
clearing none, directly to the case ledger without routing through the inbox
seam (RSH-01-003, RSH-04-006).  The embargo teardown and the CSB-18 diagnostic follow it
(RSH-01-004).  The adoption is the one authorization: it also authorizes the
teardown an adopted P, X or A value calls for, so the teardown runs in the
same act with no second gate (ADR-0166).  This tree is the only received
path by which a participant's P, X or A report reaches the case status:
``Add(CaseStatus)`` is the CASE_MANAGER's alone (RSH-04-001, RSH-04-005).

    AddParticipantStatusBT (Sequence)
    ├─ [door guards]                          # Addressee, seen-before, path, post-close
    ├─ TargetParticipantInCaseNode            # Door: target held, in this case (HP-08-013/014)
    ├─ SenderRuleGuard                        # Declared sender rule (HP-01-008, RSH-08-007)
    ├─ [IntakeReceivedActivityNode]           # After the doors (CLP-10-010, CLP-10-017)
    ├─ PreconditionGuardStage                 # Refusal-effects stage (CLP-10-022)
    │   ├─ CarriedObjectInTargetCaseNode      # Guard: status of this case (HP-08-007)
    │   ├─ OnBehalfAssertion                  # Another's record: only v→V/d→D (RSH-08-014)
    │   ├─ CheckParticipantStatusAcceptableNode  # Guard: accept whole or refuse whole (RSH-09)
    │   └─ RefusalEffects → IfCaseManager[EmitRMGapNoteNode]  # Note on a wholly refused regression (RSH-06-004)
    └─ AddParticipantStatusBTAct (ActTransaction, only if case_id)  # One act (CLP-07-015)
        ├─ GuardedCommitOrSkip (Selector)  # Record receipt first (CLP-10-006)
        │   ├─ Sequence("SkipIfNotCaseManager")
        │   │   └─ Inverter(CheckIsCaseManagerNode)
        │   └─ CommitCaseLedgerEntryNode
        └─ AdoptParticipantStatusIfCaseManager (CaseManagerGate, from the factory)  # RSH-08-003
            └─ Body (Sequence)                 # CASE_MANAGER only (#3814)
                ├─ AppendParticipantStatusNode # Step 2: append status to participant record
                ├─ AdoptOrWithhold (Selector)  # A withheld adoption keeps the act
                │   ├─ AdoptionWithheld (Inverter)
                │   │   └─ StatusAdoptionGate (Selector)  # Authorization (RSH-01-002)
                │   │       ├─ SenderIsCaseOwner          # Hard bypass: CASE_OWNER gospel
                │   │       └─ CaseOwnerApprovesStatusUpdate  # Call-out: non-owners
                │   └─ AdoptStatus (Sequence)
                │       ├─ EmitCaseStatusUpdateNode  # Adopted P/X/A (RSH-01-003)
                │       ├─ TeardownOrSkip (FailureIsSuccess)
                │       │   └─ ThreatTerminationBranchNode  # RSH-03-001 (ADR-0166)
                │       ├─ PxaEmInvariantDiagnosticNode  # CSB-18-002..004 check (#4829)
                │       └─ EmitRMGapNoteNode  # add_note_to_case on RM anomaly (RSH-06-004)
                └─ LiftBasisEvidence (Selector)  # Evidence → case references (CM-34-012/013)

    A replica holding a copy of the ``Add(ParticipantStatus)`` writes nothing: the whole
    adoption body runs only at the CASE_MANAGER, and the replica takes the move
    from the committed ``add_participant_status_to_participant`` ledger entry
    (RSH-08-003, PCR-03-001).

``CheckParticipantStatusAcceptableNode`` judges the received status as a whole
before the commit: it is accepted as sent, or refused whole, with every refused
dimension and its reason reported to the sender in the refusal notice
(RSH-09-001, RSH-09-002, CLP-05-001).  A refused status is never rewritten into
one the sender did not send (ADR-0107), so a refusal returns FAILURE here,
before any canonical ledger entry is committed.  When the refused status
carried an RM anomaly, the factory's refusal-effects stage posts the RSH-06-004
note before the tree fails (CLP-10-022).

Per specs/multi-actor-demo.yaml DEMOMA-07-003, DEMOMA-07-005.
Per specs/received-status-handling.yaml RSH-01-001 to RSH-01-004, RSH-09.
Per ADR-0050: canonical RM closure is routed through Leave(VulnerabilityCase)
receive path in receive_close_case_tree, not here.
"""

import logging

import py_trees

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, OBJECT_ID
from vultron.core.behaviors.call_out.bundles.public_state_evidence import (
    PUBLIC_STATE_EVIDENCE_DETERMINISTIC,
    PublicStateEvidenceCallOutBundle,
)
from vultron.core.behaviors.call_out.bundles.status_authorization import (
    STATUS_AUTHORIZATION_DETERMINISTIC,
    StatusAuthorizationCallOutBundle,
)
from vultron.core.behaviors.case.intake_only_received_tree import (
    create_incomplete_activity_received_tree,
)
from vultron.core.behaviors.case.nodes.carried_object_case import (
    CarriedObjectInTargetCaseNode,
)
from vultron.core.behaviors.case.nodes.received_path import (
    ReceivedPath,
)
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.case_status_snapshot import (
    EmitCaseStatusUpdateNode,
)
from vultron.core.behaviors.node_logger import node_logger
from vultron.core.behaviors.role_condition import ActorHoldsRoleInCaseNode
from vultron.core.behaviors.sender_entitlement import SenderRule
from vultron.core.behaviors.sender_guard import (
    AuthoredParticipantRecord,
    SenderCheckContext,
)
from vultron.core.behaviors.status.append_participant_status_tree import (
    append_participant_status_tree,
)
from vultron.core.behaviors.status.nodes import (
    CheckParticipantStatusAcceptableNode,
    rm_gap_note,
)
from vultron.core.behaviors.status.nodes.basis_evidence import (
    lift_basis_evidence,
)
from vultron.core.behaviors.status.nodes.cs_invariant_diagnostic import (
    PxaEmInvariantDiagnosticNode,
)
from vultron.core.behaviors.status.nodes.status_subject import (
    on_behalf_status_guard,
)
from vultron.core.behaviors.status.nodes.target_participant import (
    TargetParticipantInCaseNode,
)
from vultron.core.behaviors.status.nodes.threat_termination import (
    ThreatTerminationBranchNode,
)
from vultron.core.models.events.status import (
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.enums.roles import CVDRole

logger = logging.getLogger(__name__)


class TeardownOrSkip(py_trees.decorators.FailureIsSuccess):
    """Keep the adopting act when the P, X or A teardown fails, and say so.

    The adoption authorizes the teardown, so a ``FAILURE`` here is never a
    refusal: it is a teardown that failed for a reason of its own (ADR-0166).
    The act still commits its adoption, and ``PxaEmInvariantDiagnosticNode``
    reports an embargo left in force beside the adopted value (CSB-18-002 to
    CSB-18-004).  Not every failure leaves that gap (a failed proposal
    abandonment while EM is ``PROPOSED`` does not), so the decorator logs
    every absorbed failure at WARNING, rather than leaving it silent.
    """

    def __init__(
        self,
        child: py_trees.behaviour.Behaviour,
        case_id: str | None,
        name: str = "TeardownOrSkip",
    ) -> None:
        super().__init__(name=name, child=child)
        self._case_id = case_id

    def update(self) -> py_trees.common.Status:
        if self.decorated.status == py_trees.common.Status.FAILURE:
            node_logger(self).warning(
                "%s: P/X/A embargo teardown failed for case '%s' (%s);"
                " the adoption is kept (ADR-0166)",
                self.name,
                self._case_id,
                self.decorated.feedback_message or "no feedback",
            )
        return super().update()


def _adopt_or_withhold(
    adoption_gate: py_trees.behaviour.Behaviour,
    adoption: list[py_trees.behaviour.Behaviour],
) -> py_trees.behaviour.Behaviour:
    """Adopt the status when *adoption_gate* passes; else withhold, and succeed.

    A withheld adoption is not a failure of the act: the raw claim is on the
    participant record and its entry is committed (RSH-01-001, RSH-09-008).
    So the act keeps them, and only a failure of *adoption* itself fails the
    act and rolls it back (CLP-07-015).  The shape is the CASE_MANAGER
    gate's: the ``Inverter`` makes a withheld adoption the Selector's
    success, and a failed adoption its failure::

        AdoptOrWithhold (Selector)
        ├── AdoptionWithheld (Inverter(adoption_gate))
        └── AdoptStatus (Sequence[*adoption])
    """
    return py_trees.composites.Selector(
        name="AdoptOrWithhold",
        memory=False,
        children=[
            py_trees.decorators.Inverter(
                name="AdoptionWithheld", child=adoption_gate
            ),
            py_trees.composites.Sequence(
                name="AdoptStatus", memory=False, children=adoption
            ),
        ],
    )


def add_participant_status_tree(
    request: AddParticipantStatusToParticipantReceivedEvent,
    case_id: str | None = None,
    call_out: StatusAuthorizationCallOutBundle = STATUS_AUTHORIZATION_DETERMINISTIC,
    *,
    sender_rule: SenderRule,
    evidence_call_out: PublicStateEvidenceCallOutBundle = PUBLIC_STATE_EVIDENCE_DETERMINISTIC,
) -> py_trees.behaviour.Behaviour:
    """Create the behavior tree for the AddParticipantStatus workflow.

    Handles receipt of an ``Add(ParticipantStatus,
    target=<participant>/statuses)`` activity (ADR-0204).  Implements the
    DEMOMA-07-003 workflow with StatusAdoptionGate
    authorization (ADR-0046, RSH-01-001 to RSH-01-004).

    When ``case_id`` is provided, a guarded-commit subtree is inserted
    after precondition guards so the canonical ledger records receipt of the
    triggering activity before any protocol effects run (CLP-10-006).
    Running the tree with ``actor_id=receiving_actor_id`` (ADR-0022
    single-BT shape) means ``CheckIsCaseManagerNode`` in that subtree
    correctly fires only when the receiving actor holds
    ``CVDRole.CASE_MANAGER``.

    The *case_id* for the commit and all children is the case the ``Add``
    names in ``context`` (ADR-0204), which the parse edge holds to the case
    the carried status names (HP-08-015).  The ``TargetParticipantInCaseNode``
    door admits the delivery only when the receiver's record of the
    participant whose status history the target names records that same
    case (HP-08-008).  A target the receiver
    holds no record of (HP-08-014), or one recorded in another case
    (HP-08-013), is refused there, before the sender guard, so the status
    only ever joins its target's own case, and no use case reads the record
    before the tree runs.  The carried status names the tree's case by
    construction, so ``CarriedObjectInTargetCaseNode`` refuses, before the
    commit, only a status the receiver already stores under that id with
    another case or none (HP-08-007).  Whose record the target is, for the
    on-behalf guard, is read from the record when the tree runs (RSH-08-014).

    After ``AppendParticipantStatusNode`` records the raw peer update, a
    ``StatusAdoptionGate`` (Selector/Fallback) decides whether the CaseActor
    should adopt the status:

    - ``SenderIsCaseOwner`` (``ActorHoldsRoleInCaseNode``) — hard bypass for
      CASE_OWNER gospel (RSH-01-002)
    - ``CaseOwnerApprovesStatusUpdate`` — call-out backed by
      ``call_out.status_adoption_gate_factory``; default is
      ``RequireCaseOwnerApprovalNode`` (ADR-0076)

    When the gate passes, ``EmitCaseStatusUpdateNode`` writes the post-adoption
    CaseStatus, adding every P, X or A latch the report sets and clearing
    none, directly to the case ledger and fans it out to participants
    (RSH-01-003, RSH-04-006).  ``ThreatTerminationBranchNode`` then runs
    directly, in the same act, and ends the embargo when the case's
    CaseStatus has P=True, X=True, or A=True (RSH-03-001 to RSH-03-003,
    RSH-03-007): the adoption is also the authorization of that teardown, so
    no second gate asks again (ADR-0166).  A ``FailureIsSuccess`` wrapper
    keeps the act when the teardown itself fails, so ``PxaEmInvariantDiagnosticNode`` still
    reads the post-teardown EM and commits a CSB-18 note when an adopted P, X
    or A sits beside an embargo that is still in force (CSB-18-002..004,
    #4829).  Both read the case's status, the CASE_MANAGER's own conclusion
    in the forced form, never the sender's claim (SM-09-003, #6080).

    An ``Add`` missing its status id, or whose target names no participant
    status history, gets the
    incomplete-activity tree instead: its guard refuses the activity after
    the doors admit it and intake records it (CLP-10-018).

    Args:
        request: The parsed inbound domain event.
        case_id: The case the ``Add`` names in ``context``.  When
            provided, a guarded-commit subtree is inserted after
            precondition guards so the receiving CaseActor writes a
            canonical ledger entry (CLP-10-005), and the target door
            refuses a target not recorded in it (HP-08-013, HP-08-014);
            ``None`` when the ``Add`` names none, which the path stage
            refuses.  An activity whose status names another case never
            reaches the tree: the parser refuses it (HP-08-015).
        call_out: Call-out backend bundle for ``StatusAdoptionGate``.
            Defaults to :data:`STATUS_AUTHORIZATION_DETERMINISTIC`, which
            withholds every non-CASE_OWNER update until the Case Owner
            approves (ADR-0076, RSH-07-001).
        sender_rule: The use case's declared sender rule; the factory
            composes the sender guard from it (HP-01-025).
        evidence_call_out: Call-out backend bundle for the Case Owner's
            choice to lift the status's public-state evidence into the
            case's references (CM-34-012).  Defaults to
            :data:`PUBLIC_STATE_EVIDENCE_DETERMINISTIC`, which lifts every
            reference the case does not hold (CM-34-013).

    Returns:
        Root node of the ``AddParticipantStatusBT`` Sequence.
    """
    status_id = request.status_id
    participant_id = request.participant_id
    if not status_id or not participant_id:
        return create_incomplete_activity_received_tree(
            "AddParticipantStatusBT",
            "Add(ParticipantStatus) is missing its status id or a"
            " participant status history target (ADR-0204)",
        )
    actor_id = request.actor_id
    status_obj = request.status

    # The case the status names; the target door refuses a target the
    # receiver does not record in it, before the sender guard (HP-08-008,
    # HP-08-013, HP-08-014).
    tree_case_id: str | None = case_id

    # StatusAdoptionGate (RSH-01-002): CASE_OWNER gospel bypass first; all
    # others route through the CaseOwnerApprovesStatusUpdate call-out.
    status_adoption_gate = py_trees.composites.Selector(
        name="StatusAdoptionGate",
        memory=False,
        children=[
            with_case_id(
                ActorHoldsRoleInCaseNode(
                    actor_id=actor_id,
                    role=CVDRole.CASE_OWNER,
                    name="SenderIsCaseOwner",
                ),
                tree_case_id,
            ),
            call_out.status_adoption_gate_factory(
                "CaseOwnerApprovesStatusUpdate"
            ),
        ],
    )

    root = create_receive_activity_tree(
        name="AddParticipantStatusBT",
        case_id=tree_case_id,
        # The participant declares its status to the CASE_MANAGER alone,
        # which adjudicates and commits it.  A replica takes participant
        # status from the ledger the CASE_MANAGER fans out, never from an
        # Add, so a replica is refused at the path stage (RSH-08-003,
        # PCR-03-001, HP-01-038).
        paths={ReceivedPath.CASE_MANAGER},
        sender_rule=sender_rule,
        # The sender is the participant whose status history the target
        # names, or the CASE_MANAGER or Case Owner (RSH-08-007).
        sender_context=SenderCheckContext(
            sender_id=actor_id,
            case_id=tree_case_id,
            case_manager_required=True,
            authored_object=AuthoredParticipantRecord(
                participant_id=participant_id
            ),
        ),
        # HP-08-014: a target participant this receiver holds no record of
        # leaves no case to act on; HP-08-013: one of another case is not
        # the status's case.  The door refuses both before the sender guard.
        # With no case at all there is nothing to check it against, and the
        # path stage refuses the no-case path.
        case_resolution=(
            [
                TargetParticipantInCaseNode(
                    participant_id=participant_id, case_id=tree_case_id
                )
            ]
            if tree_case_id
            else None
        ),
        precondition_guards=[
            # HP-08-007: a status of another case never joins this one.
            # RSH-08-007: only the participant asserts its own status, save
            # the on-behalf v→V and d→D of PRM-06-003/004.
            *(
                [
                    CarriedObjectInTargetCaseNode(
                        object_id=status_id,
                        carried=status_obj,
                        case_id=tree_case_id,
                    ),
                ]
                if tree_case_id
                else []
            ),
            # A status onto another participant's record is an on-behalf
            # assertion; the guard reads whose record it is when it runs and
            # passes the sender's own (RSH-08-014, PRM-06-003/004).
            *(
                [
                    on_behalf_status_guard(
                        case_id=tree_case_id,
                        participant_id=participant_id,
                        sender_id=actor_id,
                        status_id=status_id,
                        status_obj=status_obj,
                    )
                ]
                if tree_case_id
                else []
            ),
            CheckParticipantStatusAcceptableNode(
                participant_id=participant_id,
                status_id=status_id,
                status_obj_fallback=status_obj,
            ),
        ],
        # RSH-08-003: the adoption pipeline — append the raw peer
        # status, decide adoption, write the canonical ``CaseStatus``, run the
        # teardown side-effects, and post the RSH-06-004 gap note — is all the
        # CASE_MANAGER's work.  ``add_participant_status_to_participant`` is
        # committed and replayed (ParticipantStatus slot), so a replica holding a
        # copy of the ``Add(ParticipantStatus)`` writes nothing and takes the move from
        # the ledger fan-out (#3814).  The pipeline is ordered (adoption gates
        # the emit, teardown reads the emitted status), so it moves under the
        # gate as one unit.
        manager_effects=[
            append_participant_status_tree(
                status_id=status_id,
                participant_id=participant_id,
                status_obj_fallback=status_obj,
                validate_rm=False,
            ),
            _adopt_or_withhold(
                status_adoption_gate,
                [
                    # The canonical CaseStatus adds every P, X or A latch the sender
                    # reported in its embedded case status, clearing none
                    # (RSH-01-003, #4956).
                    with_act_keys(
                        EmitCaseStatusUpdateNode(
                            name="EmitCaseStatusUpdate",
                            # The case adopts the report's P/X/A here, read at
                            # tick after the append, so a status received by
                            # reference is adopted too (RSH-01-003).
                            adopts_reported_status=True,
                        ),
                        {CASE_ID: tree_case_id, OBJECT_ID: status_id},
                    ),
                    # The adoption authorizes the teardown the adopted P, X or A
                    # calls for, so it runs here with no second gate (ADR-0166).
                    # A failed teardown keeps the act, so the diagnostic below
                    # still reports the gap it leaves (CSB-18-002..004).
                    TeardownOrSkip(
                        case_id=tree_case_id,
                        child=ThreatTerminationBranchNode(
                            # The teardown and its cause are the
                            # CASE_MANAGER's conclusion, so they read the
                            # case's current status, which the emit above
                            # wrote in the forced form, never the sender's
                            # claim (SM-09-003, EMB-13-005, #6080).
                            status_obj=None,
                            case_id=tree_case_id,
                            name="ThreatTerminationBranch",
                            use_datalayer_fallback=True,
                        ),
                    ),
                    # The CSB-18 note is the CASE_MANAGER's own act, committed and
                    # replicated (#4829); it reads the post-teardown EM, so a
                    # teardown that failed is reported (CSB-18-002..004).
                    with_case_id(
                        PxaEmInvariantDiagnosticNode(
                            name="PxaEmInvariantDiagnostic",
                        ),
                        tree_case_id,
                    ),
                    rm_gap_note(actor_id, tree_case_id),
                ],
            ),
            # The evidence the status's bases link becomes case references
            # at the Case Owner's choice, by default at once (CM-34-012,
            # CM-34-013): each new one is its own entry after the status's,
            # and one the case holds is not added again (CM-34-014).  The
            # evidence is an observation recorded as received, so the lift
            # does not wait on adopting the status (RSH-09-016).
            with_act_keys(
                lift_basis_evidence(evidence_call_out),
                {CASE_ID: tree_case_id, OBJECT_ID: status_id},
            ),
        ]
        if tree_case_id
        else None,
        manager_case_id=tree_case_id if tree_case_id else None,
        manager_gate_name=(
            "AdoptParticipantStatusIfCaseManager" if tree_case_id else None
        ),
        # A refused regression owes the sender the same note
        # (RSH-06-004); the factory runs it only on the refusal, at the
        # CASE_MANAGER, once per received activity (CLP-10-043).
        refusal_effects=[rm_gap_note(actor_id, tree_case_id)],
    )
    logger.debug(
        "Created AddParticipantStatusBT for status=%s participant=%s"
        " actor=%s case=%s (StatusAdoptionGate: %s)",
        status_id,
        participant_id,
        actor_id,
        tree_case_id,
        call_out.__class__.__name__,
    )
    return root
