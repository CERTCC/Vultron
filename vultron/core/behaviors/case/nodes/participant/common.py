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

"""Shared helpers for participant BT nodes."""

import logging
from typing import NamedTuple

import py_trees.behaviour
from py_trees.common import Status

from vultron.core.behaviors.node_logger import node_logger
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.participant_status import (
    ParticipantStatus,
    participant_status_d_state,
    participant_status_rm_state,
    participant_status_vf_state,
)
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.participant_transitions import (
    participant_transition_violations,
)
from vultron.core.states.rm import RM, RMRule
from vultron.enums.roles import CVDRole
from vultron.errors import VultronNotFoundError, VultronValidationError


def _create_participant_if_missing(
    dl: CasePersistence,
    participant: CaseParticipant,
    logger: logging.Logger,
) -> None:
    """Store *participant* unless a record with its id is already stored."""
    if dl.read(participant.id_) is None:
        dl.create(participant)
        logger.info(
            "Created CaseParticipant '%s' for actor '%s'",
            participant.id_,
            participant.attributed_to,
        )
    else:
        logger.debug(
            "CaseParticipant %s already exists — skipping creation",
            participant.id_,
        )


def _create_and_attach_participant(
    dl: CasePersistence,
    participant: CaseParticipant,
    case_id: str,
    actor_id_for_index: str,
    logger: logging.Logger,
) -> VulnerabilityCase | None:
    """
    Create participant if needed and attach it to the case (unsaved return).

    Attaching writes the participant's ``UNINVITED`` consent row for every
    embargo register entry (ADR-0122), so the record is attached before it is
    first stored.  The caller is responsible for calling ``dl.save(case)``
    after any further case updates are applied.
    """
    # Regime 1 (ADR-0087): module-level resolver (bare `dl`, not a node) —
    # a missing case is logged at ERROR and returned as None so the calling
    # node fails loudly. Conformance allowlist: module-resolver category.
    stored_case = dl.read_case(case_id)
    if stored_case is None:
        # Nothing is stored: a record never attached to a case would hold no
        # consent rows for its register (ADR-0122).
        logger.error("Case %s not found in DataLayer", case_id)
        return None

    existing_participant_id = stored_case.actor_participant_index.get(
        actor_id_for_index
    )
    if existing_participant_id is not None:
        existing_participant = dl.read(existing_participant_id)
        if isinstance(existing_participant, CaseParticipant):
            # The actor's existing record stays its record; *participant* is
            # not stored beside it, unattached and without rows (ADR-0122).
            if stored_case.add_participant(existing_participant):
                dl.save(existing_participant)
            logger.debug(
                "Participant already registered for actor '%s' in case '%s'",
                actor_id_for_index,
                case_id,
            )
            return stored_case

    stored_case.add_participant(participant)
    _create_participant_if_missing(dl, participant, logger)

    logger.info(
        "CaseParticipant '%s' attached to case '%s'",
        participant.id_,
        stored_case.id_,
    )
    return stored_case


def resolve_participant_state_from_dl(
    dl: CasePersistence,
    participant_id: str,
) -> tuple[RM, CS_vf | None, CS_d | None]:
    """Return (current_rm, current_vf, current_d) from the participant's latest status.

    ``(RM.START, None, None)`` is returned only when the participant genuinely
    has no recorded status — never as a fallback for a status that could not be
    read.  A shape mismatch raises instead (ARCH-15-001, ARCH-15-002).

    ``current_vf`` is ``None`` for non-VENDOR participants; ``current_d`` is
    ``None`` for non-DEPLOYER participants.

    Raises:
        VultronValidationError: when the latest status is not core-shaped.
    """
    participant_obj = dl.read(participant_id)
    statuses = getattr(participant_obj, "participant_statuses", None)
    if statuses:
        latest = statuses[-1]
        return (
            participant_status_rm_state(latest),
            participant_status_vf_state(latest),
            participant_status_d_state(latest),
        )
    return RM.START, None, None


def resolve_participant_pxa_state(
    case: VulnerabilityCase,
    participant: object,
) -> CS_pxa:
    """Return the PXA state in force for *participant* before a new write.

    The participant's own latest ``ParticipantStatus.case_status.pxa`` is
    authoritative: the participant-status write path records PXA on the
    *participant* snapshot and does not append to ``case.case_statuses``, so
    ``case.current_status`` reports a stale ``pxa`` and makes every repeat write
    look like a fresh public-disclosure event (#2264).

    Falls back to the case-level PXA, then to ``CS_pxa.pxa``, when the
    participant has no PXA-bearing snapshot yet.  This is the single canonical
    copy of that baseline (ARCH-15-004): the trigger guard and the write node
    MUST agree on it or they validate against different current states.
    """
    statuses = getattr(participant, "participant_statuses", None) or []
    for status in reversed(statuses):
        pxa_state = getattr(
            getattr(getattr(status, "case_status", None), "pxa", None),
            "state",
            None,
        )
        if isinstance(pxa_state, CS_pxa):
            return pxa_state
    try:
        current_status = case.current_status
    except AttributeError, ValueError:
        return CS_pxa.pxa
    case_pxa = getattr(getattr(current_status, "pxa", None), "state", None)
    return case_pxa if isinstance(case_pxa, CS_pxa) else CS_pxa.pxa


class ParticipantTransitionContext(NamedTuple):
    """The participant state a ``ParticipantStatus`` write is measured against.

    Resolved once per node tick by
    :func:`resolve_participant_transition_context` so that the trigger guard
    and the write node validate against identical inputs.
    """

    participant: object | None
    current_rm: RM
    current_vf: CS_vf | None
    current_d: CS_d | None
    current_pxa: CS_pxa
    actor_roles: list[CVDRole]
    #: The status the write follows: the participant's latest, or the last
    #: status the trigger already stored for it (``context_after_followed``).
    #: A write that supplies no tracking IDs keeps this status's set
    #: (CM-35-004).  ``None`` when the participant has no status yet.
    previous_status: ParticipantStatus | None = None


def resolve_participant_transition_context(
    dl: CasePersistence,
    case: VulnerabilityCase,
    participant_id: str,
) -> ParticipantTransitionContext:
    """Return the current state and roles for a participant-status write.

    ``current_vf`` / ``current_d`` are ``None`` when the participant has no
    vendor / deployer path at all (ADR-0075) — absence, not an initial state.

    Raises:
        VultronValidationError: when the latest status is not core-shaped
            (propagated from :func:`resolve_participant_state_from_dl`).
    """
    current_rm, current_vf, current_d = resolve_participant_state_from_dl(
        dl, participant_id
    )
    participant = dl.read(participant_id)
    return ParticipantTransitionContext(
        participant=participant,
        current_rm=current_rm,
        current_vf=current_vf,
        current_d=current_d,
        current_pxa=resolve_participant_pxa_state(case, participant),
        actor_roles=(
            list(participant.roles)
            if isinstance(participant, CaseParticipant)
            else []
        ),
        previous_status=(
            participant.participant_status
            if isinstance(participant, CaseParticipant)
            else None
        ),
    )


def context_after_followed(
    dl: CasePersistence,
    context: ParticipantTransitionContext,
    follows: list[str] | None,
) -> ParticipantTransitionContext:
    """*context* as the last status in *follows* leaves it.

    *follows* names statuses a trigger already stored for this actor but did
    not append to its record, because the CASE_MANAGER records them
    (RSH-08-003).  A step sent after them is validated as following the last
    one, so a request that sends two steps in order is checked the way the
    CASE_MANAGER will check them (CSB-16-001).

    Raises:
        VultronNotFoundError: the followed status is not stored.
        VultronValidationError: the followed status is another actor's or
            another case's, so it is no step of this participant's.
    """
    if not follows:
        return context
    last = dl.read(follows[-1])
    if not isinstance(last, ParticipantStatus):
        raise VultronNotFoundError("ParticipantStatus", follows[-1])
    record = context.participant
    if not isinstance(record, CaseParticipant) or (
        _as_id(last.attributed_to),
        _as_id(last.context),
    ) != (_as_id(record.attributed_to), _as_id(record.context)):
        raise VultronValidationError(
            f"followed status '{last.id_}' is not a step of participant"
            f" '{getattr(record, 'id_', record)}'"
        )
    return context._replace(
        current_rm=last.rm.state,
        current_vf=last.vf.state if last.vf is not None else None,
        current_d=last.d.state if last.d is not None else None,
        previous_status=last,
    )


def resolve_transition_context_or_report(
    node: py_trees.behaviour.Behaviour,
    dl: CasePersistence,
    case: VulnerabilityCase,
    participant_id: str,
) -> ParticipantTransitionContext | Status:
    """Resolve the transition context, or report a shape mismatch as FAILURE.

    ``resolve_participant_state_from_dl`` raises when the participant's latest
    status is not core-shaped (ARCH-15-001/002): that is a corrupt row, not an
    absence, and must not be degraded into an initial state (#2232, #2264).  A
    BT node cannot let the exception escape ``update()``, so this converts it to
    ``Status.FAILURE`` with a descriptive ``feedback_message`` once, for every
    node that validates such a write.
    """
    try:
        return resolve_participant_transition_context(dl, case, participant_id)
    except VultronValidationError as exc:
        return report_unshaped_status(node, participant_id, exc)


def report_unshaped_status(
    node: py_trees.behaviour.Behaviour,
    participant_id: str,
    exc: VultronValidationError,
) -> Status:
    """Report a participant status that is not core-shaped as ``FAILURE``.

    The single wording for ARCH-15-001 shape faults raised by
    ``resolve_participant_state_from_dl``, shared by every node that reads a
    participant's state before writing it (CS-22-001).
    """
    node.feedback_message = (
        f"Participant '{participant_id}' status is not core-shaped:"
        f" {exc} (ARCH-15-001)"
    )
    log = node_logger(node)
    log.warning("%s: %s", node.name, node.feedback_message)
    return Status.FAILURE


def validate_participant_status_write(
    node: py_trees.behaviour.Behaviour,
    context: ParticipantTransitionContext,
    *,
    case_id: str,
    actor_id: str,
    rm_state: RM | None,
    vf_state: CS_vf | None,
    d_state: CS_d | None,
    pxa_state: CS_pxa | None,
    result_out: dict | None,
    validate_rm_transition: bool = True,
    rm_rule: RMRule = RMRule.TRANSITION,
) -> Status | None:
    """Validate a proposed ``ParticipantStatus`` write and report every failure.

    The single entry point every node that validates such a write goes through
    (BTND-10-002).  Delegates the rules to
    :func:`~vultron.core.states.participant_transitions\
    .participant_transition_violations` and, when any are violated, refuses the
    write as a unit while reporting the whole set (EH-07-001):

    * ``node.feedback_message`` renders every violation, so
      ``BTBridge.get_failure_reason`` carries them all (BT-13-001);
    * ``result_out["error"]`` carries them as structured data, which
      ``SvcBTTriggerBase.execute()`` re-raises and the FastAPI layer projects
      into the 422 ``details`` array (EH-05-002, EH-07-003).

    Args:
        validate_rm_transition: Passed through to the evaluator.  ``False`` only
            for the enumerated bootstrap writes (``force_rm_state``); every
            other caller, closure included (RMB-14-005), leaves the full rule
            set in force.
        rm_rule: Passed through to the evaluator.  ``DECLARATION`` only for a
            received-side write recording the state the sender declared about
            itself (RSH-06-006); see :class:`~vultron.core.states.rm.RMRule`.

    Returns:
        ``Status.FAILURE`` when the write is refused, ``None`` when it is legal
        and the caller should proceed.
    """
    violations = participant_transition_violations(
        current_rm=context.current_rm,
        current_vf=context.current_vf,
        current_d=context.current_d,
        current_pxa=context.current_pxa,
        requested_rm=rm_state,
        requested_vf=vf_state,
        requested_d=d_state,
        requested_pxa=pxa_state,
        actor_roles=context.actor_roles,
        validate_rm_transition=validate_rm_transition,
        rm_rule=rm_rule,
    )
    if not violations:
        return None

    error = VultronValidationError(
        f"Refused ParticipantStatus write for actor '{actor_id}'"
        f" in case '{case_id}'",
        violations=violations,
    )
    node.feedback_message = str(error)
    log = node_logger(node)
    log.warning("%s: %s", node.name, node.feedback_message)
    if result_out is not None:
        result_out["error"] = error
    return Status.FAILURE
