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

The Case Owner sends its early end to the CASE_MANAGER, and the CASE_MANAGER
addresses its own to nobody (EP-09-007), so the type declares the manager
path alone (HP-01-038, ADR-0153): any other receiver is refused at the path
stage, with the reason the stage composes (HP-01-039).  A replica takes the
end from the ledger entry, or, while its stream is paused, from the
CASE_MANAGER's ``Announce(<the Update>)``
(:mod:`~vultron.core.behaviors.embargo.announce_termination_tree`).  The package
docstring draws the tree.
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
    ActKey,
)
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
    ClearActiveEmbargoNode,
    HasEmbargoActiveNode,
    IsActiveEmbargoNode,
    OwnerUpdateKeepsEmbargoTermsNode,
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


def teardown_if_active(
    case_id: str,
    *after_teardown: py_trees.behaviour.Behaviour,
    embargo_id: str | None = None,
    termination: EmbargoTermination | None = None,
    terminated_at: datetime | None = None,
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
    reading the write destroys — the capture of the embargo in force that
    the end's ``Announce`` compares with (``CaptureActiveEmbargoNode``).
    *records_the_entry* is the CASE_MANAGER's arm, which admits the received
    ``Update`` as the ledger entry (``ClearActiveEmbargoNode``).

    The nodes read ``/embargo_id``, ``/termination`` and ``/terminated_at``
    (BTND-01-008).  A factory that still holds them seeds them from
    *embargo_id*, *termination* and *terminated_at*; the paused replica's
    arm of the received ``Announce(<the Update>)`` passes none, since its
    tree declares them seeded from the act (BT-25-006).
    """
    return py_trees.composites.Selector(
        name=f"{prefix}TeardownIfActive",
        memory=False,
        children=[
            py_trees.decorators.Inverter(
                name="EmbargoWasNotActive",
                child=with_act_keys(
                    IsActiveEmbargoNode(),
                    {CASE_ID: case_id, EMBARGO_ID: embargo_id},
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


def termination_guards(
    *, judges_cause: bool = False
) -> list[py_trees.behaviour.Behaviour]:
    """The read-only guards a termination ``Update`` must pass (CLP-10-009).

    The ``Update`` sets the embargo's status and termination and no term of
    an embargo the receiver holds (ADR-0199); a receiver may not hold a
    revision the ``Update`` names yet.  An ``END_TIME_REACHED`` claimed
    before the end time is refused (EMB-13-008).  With *judges_cause*, the
    CASE_MANAGER judging the ``Update`` it is sent, a ``THREAT_SIGNAL``
    cause from anyone but the CASE_MANAGER is refused too (EMB-13-014).
    Shared with a replica's received ``Announce(<the Update>)``, which
    judges the act it carries as a replica copying its entry does: that act
    is already the admitted entry, so its author is not judged again.

    Each guard reads its values from the vocabulary keys (``/case_id``,
    ``/embargo``, ``/embargo_id``, ``/termination``, ``/terminated_at`` and,
    for the cause, ``/sender_id``; BTND-01-008): the caller seeds them or
    declares them seeded (BT-25-006).
    """
    return [
        OwnerUpdateKeepsEmbargoTermsNode(admit_unheld=True),
        *([TerminationCauseIsAdmissibleNode()] if judges_cause else []),
        TerminationIsTimelyNode(),
    ]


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

    Handles the CASE_MANAGER's receipt of an
    ``Update(EmbargoEvent{status: TERMINATED})`` (ADR-0203): the Case
    Owner's early end (ADR-0199).  The ``Update`` may change no term of an embargo the receiver
    holds (ADR-0199).  If the embargo is the active one, its register entry
    is terminated and every open proposal cancelled in one step, so EM
    derives ``EXITED`` (ADR-0122); no participant consent is written, since
    with no embargo in force nobody is bound (ADR-0118).  An ``Update``
    naming an embargo that is not in force changes nothing: the register
    cancels a proposal only with a termination or on a threat signal.
    The received ``Update`` is the ledger entry (the guarded commit).

    The CASE_MANAGER tears the canonical case down, announces the
    ``Update`` to every other participant the embargo may have bound
    (``AnnounceEmbargoChangeNode``, EMB-19-001, CM-31-009) and backfills any
    participant the end of the embargo admits (CM-10-006), re-issuing any
    outstanding stub Invite that carries the old terms (CM-11-016).  It
    skips when there is nothing to tear down, and a failed teardown step
    fails the tree (#2255).

    BT returns SUCCESS when the outer Sequence completes (including when no
    teardown was needed).  BT returns FAILURE when the case is not found or a
    teardown step fails.

    Args:
        case_id: ID of the VulnerabilityCase to update.
        embargo_id: ID of the EmbargoEvent being removed.
        sender_actor_id: Sender of the ``Update``: the Case Owner
            (ADR-0115, EP-09-005).
        termination: The termination the ``Update`` carries.  A
            ``THREAT_SIGNAL`` cause from anyone but the CASE_MANAGER is
            refused before the commit (``TerminationCauseIsAdmissibleNode``).
            The CASE_MANAGER stores it as the ledgered ``Update`` records it,
            naming the ``Update`` as ``causedBy`` (EMB-13-010, ADR-0202).
        terminated_at: The ``Update``'s ``published`` time.  An
            ``END_TIME_REACHED`` claimed before the embargo's end time is
            refused before the commit (``TerminationIsTimelyNode``).
        actor_config: The CASE_MANAGER's configuration; its RSVP windows set
            the deadline of a re-issued stub Invite.  ``None`` applies the
            ``ActorConfig`` defaults.
        sender_rule: The use case's declared sender rule; the factory
            composes the sender guard from it (HP-01-025).
        embargo: The ``EmbargoEvent`` the ``Update`` carries inline.

    Returns:
        Root node of the ``TerminateEmbargoOnCaseBT`` Sequence.
    """
    # The end's Announce carries the received Update, the act the entry
    # records (ADR-0203); it runs only in the CASE_MANAGER arm.
    capture, notices = embargo_ending_notice_nodes(case_id)
    guard_seeds: dict[ActKey, object | None] = {
        CASE_ID: case_id,
        EMBARGO: embargo,
        EMBARGO_ID: embargo_id,
        SENDER_ID: sender_actor_id,
        TERMINATED_AT: terminated_at,
        TERMINATION: termination,
    }
    root = create_receive_activity_tree(
        name="TerminateEmbargoOnCaseBT",
        case_id=case_id,
        # Only the CASE_MANAGER receives a termination Update: the Owner sends
        # its early end there, and the CASE_MANAGER's own is addressed to
        # nobody (HP-01-038, ADR-0153).  A replica takes the end from the
        # ledger, or from the Announce while its stream is paused.
        paths={ReceivedPath.CASE_MANAGER},
        sender_rule=sender_rule,
        sender_context=embargo_sender_context(sender_actor_id, case_id),
        # Every overdue invitation expires first (CM-28-028).
        clock_decisions=embargo_clock_decisions(case_id),
        precondition_guards=[
            ValidateCaseExistsNode(case_id=case_id),
            *(
                with_act_keys(guard, guard_seeds)
                for guard in termination_guards(judges_cause=True)
            ),
        ],
        # The CASE_MANAGER arm captures the embargo in force ahead of the
        # clear, then announces the Update to everyone the embargo may have
        # bound and backfills what its end admits (CM-10-006, CM-11-016).
        manager_effects=[
            teardown_if_active(
                case_id,
                notices,
                *embargo_admission_backfill_nodes(case_id, actor_config),
                embargo_id=embargo_id,
                termination=termination,
                terminated_at=terminated_at,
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
