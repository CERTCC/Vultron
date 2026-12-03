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

"""Received-side termination ``Update(EmbargoEvent)`` tree (protocol ET).

The type declares the manager and the participant-replica path, and the
factory branches each arm on the one answer the path stage gave (HP-01-038,
ADR-0153); a receiver that holds no replica of the case is refused there,
with the reason the stage composes (HP-01-039).  Each arm tears its own copy
down only when the embargo is in force, and only the CASE_MANAGER announces
(BT-17-008).  The package docstring draws the tree.
"""

import logging
from datetime import datetime

import py_trees

from vultron.config.actor import ActorConfig
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    EMBARGO,
    EMBARGO_ID,
    SENDER_ID,
    TERMINATED_AT,
    TERMINATION,
)
from vultron.core.behaviors.case.nodes.path_branch import OnPaths
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.case.receive_activity_tree import (
    create_receive_activity_tree,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.embargo.admission_backfill_tree import (
    embargo_admission_backfill_nodes,
)
from vultron.core.behaviors.embargo.embargo_clock_decisions import (
    embargo_clock_decisions,
)
from vultron.core.behaviors.embargo.nodes import (
    AdoptEndedEmbargoRevisionNode,
    AwaitsEmbargoEndingNoticeNode,
    ClearActiveEmbargoNode,
    HasEmbargoActiveNode,
    IsActiveEmbargoNode,
    OwnerUpdateKeepsEmbargoTermsNode,
    SendAnnounceEmbargoEventNode,
    TerminationCauseIsAdmissibleNode,
    TerminationIsTimelyNode,
    ValidateCaseExistsNode,
    embargo_ending_notice_nodes,
)
from vultron.core.behaviors.sender_entitlement import (
    SenderRule,
)
from vultron.core.behaviors.sender_guard import embargo_sender_context
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import EmbargoTermination

logger = logging.getLogger(__name__)


def _teardown_if_active(
    case_id: str,
    embargo_id: str,
    termination: EmbargoTermination,
    terminated_at: datetime | None,
    *after_teardown: py_trees.behaviour.Behaviour,
    prefix: str = "",
    before_teardown: tuple[py_trees.behaviour.Behaviour, ...] = (),
    records_the_entry: bool = False,
) -> py_trees.composites.Selector:
    """Tear the active embargo down, then run *after_teardown*; skip if not active.

    Only the two "nothing to tear down" guards fall back: the embargo is not
    the active one, or the EM state is already EXITED.  A teardown step that
    fails fails the Selector, so the handler can report it instead of
    mistaking it for "was not active" (#2255).  The guards cannot be repeated
    after the teardown, which is why each role's arm builds the whole branch.

    *before_teardown* runs inside the active branch ahead of the clear, for a
    reading the write destroys — the CM-31-009 capture of the embargo in
    force (``CaptureActiveEmbargoNode``).  *records_the_entry* is the
    CASE_MANAGER's arm, which admits the received ``Update`` as the ledger
    entry (``ClearActiveEmbargoNode``).
    """
    return py_trees.composites.Selector(
        name=f"{prefix}TeardownIfActive",
        memory=False,
        children=[
            py_trees.decorators.Inverter(
                name="EmbargoWasNotActive",
                child=IsActiveEmbargoNode(
                    case_id=case_id, embargo_id=embargo_id
                ),
            ),
            py_trees.decorators.Inverter(
                name="EmbargoAlreadyExited",
                child=with_case_id(HasEmbargoActiveNode(), case_id),
            ),
            py_trees.composites.Sequence(
                name=f"{prefix}ActiveTeardown",
                memory=False,
                children=[
                    *before_teardown,
                    with_act_keys(
                        ClearActiveEmbargoNode(
                            records_the_entry=records_the_entry
                        ),
                        {
                            CASE_ID: case_id,
                            EMBARGO_ID: embargo_id,
                            TERMINATED_AT: terminated_at,
                            TERMINATION: termination,
                        },
                    ),
                    *after_teardown,
                ],
            ),
        ],
    )


def terminate_embargo_on_case_tree(
    case_id: str,
    embargo_id: str,
    sender_actor_id: str,
    terminated_at: datetime | None,
    actor_config: ActorConfig | None = None,
    *,
    sender_rule: SenderRule,
    termination: EmbargoTermination,
    embargo: EmbargoEvent,
) -> py_trees.behaviour.Behaviour:
    """Create the BT for a received embargo termination (protocol ET).

    Handles receipt of an ``Update(EmbargoEvent{status: TERMINATED})``
    (ADR-0203).  The ``Update`` may change no term of an embargo the
    receiver holds (ADR-0199).  If the embargo
    is the active one, its register entry is terminated and every open
    proposal cancelled in one step, so EM derives ``EXITED`` (ADR-0122); no
    participant consent is written, since with no embargo in force nobody is
    bound (ADR-0118).  An ``Update`` naming an embargo that is not in force
    changes nothing: the register cancels a proposal only with a
    termination or on a threat signal.  The one exception is a paused
    signatory's replica, where an ``Update`` naming a revision it has not
    activated means that revision replaced the replica's embargo (its
    ``Announce`` notice is late, or none was owed for a longer revision):
    the replica activates the revision, then tears it down (SYNC-19-001,
    CM-31-042).
    Always commits a canonical ledger entry when the executing actor holds
    the ``CASE_MANAGER`` role (via the guarded commit subtree).

    The teardown runs in one of two mutually exclusive declared path
    branches (HP-01-038).  The
    CASE_MANAGER's arm, in ``manager_effects``, tears down the canonical
    case, announces the teardown to every other active participant and
    backfills any participant the end of the embargo admits (CM-10-006),
    re-issuing any outstanding stub Invite that carries the old terms
    (CM-11-016).
    A participant replica's arm is an ``OnPaths.off_case_manager``
    declaration among ``replica_effects``; it tears down
    its own copy and sends nothing: the teardown is the CASE_MANAGER's act, so
    re-announcing it would speak for another actor (BT-17-008).  Each arm
    skips when there is nothing to tear down, and a failed teardown step
    fails the tree (#2255).

    BT returns SUCCESS when the outer Sequence completes (including when no
    teardown was needed).  BT returns FAILURE when the case is not found or a
    teardown step fails.

    Args:
        case_id: ID of the VulnerabilityCase to update.
        embargo_id: ID of the EmbargoEvent being removed.
        sender_actor_id: Sender of the ``Update``; the Case Owner at the
            CASE_MANAGER, the CASE_MANAGER elsewhere (ADR-0115, EP-09-005,
            PCR-03-001).
        termination: The termination the ``Update`` carries.  A
            ``THREAT_SIGNAL`` cause from anyone but the CASE_MANAGER is
            refused before the commit (``TerminationCauseIsAdmissibleNode``).
            The CASE_MANAGER stores it as the ledgered ``Update`` records it,
            naming the ``Update`` as ``causedBy``; a paused replica stores it
            as the notice states it, naming the ledgered act the
            CASE_MANAGER stored (EMB-13-010, ADR-0202, ADR-0203).
        terminated_at: The ``Update``'s ``published`` time.  An
            ``END_TIME_REACHED`` claimed before the embargo's end time is
            refused before the commit (``TerminationIsTimelyNode``).
        actor_config: The CASE_MANAGER's configuration; its RSVP windows set
            the deadline of a re-issued stub Invite.  ``None`` applies the
            ``ActorConfig`` defaults.
        sender_rule: The use case's declared sender rule; the factory
            composes the sender guard from it (HP-01-025).
        embargo: The ``EmbargoEvent`` the ``Update`` carries inline; a
            paused replica stores it when it activates a revision it has not
            seen (EMB-18-003).

    Returns:
        Root node of the ``TerminateEmbargoOnCaseBT`` Sequence.
    """
    # The termination notices credit no other actor: each carries the
    # termination, whose causedBy names the act that ended the embargo
    # (EMB-13-010).  Both run only in the CASE_MANAGER arm: a replica sends
    # no notice.
    capture, notices = embargo_ending_notice_nodes(case_id)
    root = create_receive_activity_tree(
        name="TerminateEmbargoOnCaseBT",
        case_id=case_id,
        # The teardown does protocol work on both paths, so the type declares
        # a branch for each (HP-01-038, ADR-0153): the CASE_MANAGER tears the
        # canonical case down and announces it, a participant replica tears
        # its own copy down when the ledger no longer reaches it.  A store
        # that holds no replica of the case is refused at the path stage.
        paths={ReceivedPath.CASE_MANAGER, ReceivedPath.PARTICIPANT_REPLICA},
        sender_rule=sender_rule,
        sender_context=embargo_sender_context(sender_actor_id, case_id),
        # Every overdue invitation expires first (CM-28-028).
        clock_decisions=embargo_clock_decisions(case_id),
        precondition_guards=[
            ValidateCaseExistsNode(case_id=case_id),
            # The Update sets the embargo's status and termination, and no
            # term of an embargo the receiver holds (ADR-0199).  A paused
            # replica may not hold a revision the Update names yet.
            with_act_keys(
                OwnerUpdateKeepsEmbargoTermsNode(admit_unheld=True),
                {CASE_ID: case_id, EMBARGO: embargo},
            ),
            # A threat signal arrives as a case status update, never on a
            # case owner's Update (EMB-13-014).
            with_act_keys(
                TerminationCauseIsAdmissibleNode(),
                {
                    CASE_ID: case_id,
                    SENDER_ID: sender_actor_id,
                    TERMINATION: termination,
                },
            ),
            with_act_keys(
                TerminationIsTimelyNode(),
                {
                    CASE_ID: case_id,
                    TERMINATION: termination,
                    TERMINATED_AT: terminated_at,
                    EMBARGO_ID: embargo_id,
                    EMBARGO: embargo,
                },
            ),
        ],
        # RSH-08-003/CM-31-010: an active replica takes the teardown from the
        # ledger (EmbargoTeardown slot), so it writes nothing here (#3814).
        # The one exception is a signatory the ledger no longer reaches — a
        # replica removed, withheld, or at RM ``CLOSED`` — for which the
        # CASE_MANAGER's direct termination ``Update`` is the only channel;
        # that paused replica, and only it, applies its own teardown through
        # the one apply function (CM-31-010, ADR-0124), gated by
        # ``AwaitsEmbargoEndingNoticeNode``.  It tears down only and sends
        # nothing, so it carries no capture/notice.
        replica_effects=[
            OnPaths.off_case_manager(
                "TeardownOnReplica",
                py_trees.composites.Selector(
                    name="ReplicaTeardownIfEndingNoticeAwaited",
                    memory=False,
                    children=[
                        py_trees.decorators.Inverter(
                            name="SkipUnlessEndingNoticeAwaited",
                            child=with_case_id(
                                AwaitsEmbargoEndingNoticeNode(), case_id
                            ),
                        ),
                        py_trees.composites.Sequence(
                            name="ReplicaApplyEndingNotice",
                            memory=False,
                            children=[
                                # The CASE_MANAGER terminates only the
                                # embargo in force, so a named revision this
                                # replica has not activated replaced its
                                # embargo (a late Announce, or none owed for
                                # a longer revision): activate it first, so
                                # either order ends the same (SYNC-19-001,
                                # SYNC-19-003, CM-31-042).
                                with_act_keys(
                                    AdoptEndedEmbargoRevisionNode(),
                                    {
                                        CASE_ID: case_id,
                                        EMBARGO_ID: embargo_id,
                                        EMBARGO: embargo,
                                    },
                                ),
                                _teardown_if_active(
                                    case_id,
                                    embargo_id,
                                    termination,
                                    terminated_at,
                                    prefix="Replica",
                                ),
                            ],
                        ),
                    ],
                ),
            ),
        ],
        # The CASE_MANAGER arm captures the embargo in force ahead of the
        # clear, then announces the teardown, sends the CM-31-009 ending
        # notices to the signatories the ledger no longer reaches, and
        # backfills what the end of the embargo admits (CM-10-006, CM-11-016).
        manager_effects=[
            _teardown_if_active(
                case_id,
                embargo_id,
                termination,
                terminated_at,
                with_act_keys(
                    SendAnnounceEmbargoEventNode(),
                    {CASE_ID: case_id, EMBARGO_ID: embargo_id},
                ),
                notices,
                *embargo_admission_backfill_nodes(case_id, actor_config),
                before_teardown=(capture,),
                records_the_entry=True,
            ),
        ],
        manager_case_id=case_id,
        manager_gate_name="TeardownAndAnnounceIfCaseManager",
    )
    logger.info(
        "Created TerminateEmbargoOnCaseBT for case=%s embargo=%s",
        case_id,
        embargo_id,
    )
    return root
