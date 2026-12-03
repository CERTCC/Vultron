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
"""Factories for the CASE_MANAGER's embargo lifecycle acts and a participant's exit.

Activate, refuse a proposal, withdraw, announce and remove an embargo.

Spec: ``specs/activity-factories.yaml`` AF-01-001 through AF-04-003.
"""

from datetime import datetime
from typing import Any

from vultron.core.models.embargo_termination import (
    TerminationCause,
    TerminationCauseKind,
)
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.wire.as2.factories._construct import build_activity
from vultron.wire.as2.factories._context import (
    case_target_ref,
)
from vultron.wire.as2.vocab.activities.embargo import (
    _ActivateEmbargoActivity,
    _AnnounceEmbargoActivity,
    _RejectEmbargoProposalActivity,
    _RemoveEmbargoFromCaseActivity,
    _WithdrawFromEmbargoActivity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Announce,
    as_Leave,
    as_Remove,
    as_Update,
)
from vultron.wire.as2.vocab.objects.embargo_event import (
    as_EmbargoEvent,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCaseRef,
)


def _owner_embargo_decision(
    factory_name: str,
    cls: type[_ActivateEmbargoActivity | _RejectEmbargoProposalActivity],
    status: EmbargoRegisterStatus,
    embargo: as_EmbargoEvent,
    in_reply_to: str,
    context: as_VulnerabilityCaseRef | None,
    at: datetime,
    kwargs: dict[str, Any],
) -> as_Update:
    """Build the owner's ``Update(EmbargoEvent)`` setting *status* (ADR-0199).

    The embargo is carried with its terms as given and *status* set, and no
    other register state: an ``Update`` of an embargo changes only its
    status (ADR-0199).
    """
    return build_activity(
        factory_name,
        cls,
        at,
        lambda: {
            # Validated first, so an argument that is no embargo is
            # reported as a construction failure (AF-04-001).
            "object_": as_EmbargoEvent.model_validate(
                embargo
            ).with_register_state(status),
            "context": case_target_ref(context),
            "in_reply_to": in_reply_to,
            **kwargs,
        },
    )


def activate_embargo_activity(
    embargo: as_EmbargoEvent,
    in_reply_to: str,
    context: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Update:
    """Build an Update(EmbargoEvent{status: ACTIVE})[context=VulnerabilityCase].

    The case owner's activation of a proposed embargo (EA, EC; ADR-0199):
    the receiver activates the embargo's register entry, superseding any
    entry in force, and records the owner's agreement.  Distinct from
    :func:`em_accept_embargo_activity`, the sender's own consent to an
    Invite.  Only the case owner sends it.

    Args:
        embargo: The ``as_EmbargoEvent`` being activated, carried inline
            with its terms unchanged and its ``status`` set to ``ACTIVE``.
        in_reply_to: The id of the proposer's own ``Invite(EmbargoEvent)``
            (RF-08-001, ADR-0199).
        context: The ``VulnerabilityCase`` (or its URI) the embargo was
            proposed for.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Update`` whose ``object_`` is the embargo event.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return _owner_embargo_decision(
        "activate_embargo_activity",
        _ActivateEmbargoActivity,
        EmbargoRegisterStatus.ACTIVE,
        embargo,
        in_reply_to,
        context,
        at,
        kwargs,
    )


def reject_embargo_proposal_activity(
    embargo: as_EmbargoEvent,
    in_reply_to: str,
    context: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Update:
    """Build an Update(EmbargoEvent{status: REJECTED})[context=VulnerabilityCase].

    The case owner's rejection of a proposed embargo (ER, EJ; ADR-0199):
    the receiver rejects the embargo's register entry and writes no
    consent.  Distinct from :func:`em_reject_embargo_activity`, the
    sender's own refusal of an Invite.  Only the case owner sends it.

    Args:
        embargo: The ``as_EmbargoEvent`` being rejected, carried inline
            with its terms unchanged and its ``status`` set to ``REJECTED``.
        in_reply_to: The id of the proposer's own ``Invite(EmbargoEvent)``
            (RF-08-001, ADR-0199).
        context: The ``VulnerabilityCase`` (or its URI) the embargo was
            proposed for.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Update`` whose ``object_`` is the embargo event.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return _owner_embargo_decision(
        "reject_embargo_proposal_activity",
        _RejectEmbargoProposalActivity,
        EmbargoRegisterStatus.REJECTED,
        embargo,
        in_reply_to,
        context,
        at,
        kwargs,
    )


def withdraw_from_embargo_activity(
    embargo: as_EmbargoEvent,
    context: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Leave:
    """Build a Leave(EmbargoEvent)[context=VulnerabilityCase].

    A signatory's withdrawal from the embargo in force (MSM-07-010,
    ADR-0122): the receiver declines the sender's ``AGREED`` row for the
    active embargo, and every open proposal's row it had agreed to, and
    changes no register entry.  Distinct from
    :func:`em_reject_embargo_activity`, which answers an Invite and never
    withdraws, and from ``Leave(VulnerabilityCase)``, which leaves the case.
    The case owner does not send it.

    Args:
        embargo: The ``as_EmbargoEvent`` in force, carried inline.
        context: The ``VulnerabilityCase`` (or its URI) the embargo is on.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Leave`` whose ``object_`` is the embargo event.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "withdraw_from_embargo_activity",
        _WithdrawFromEmbargoActivity,
        at,
        lambda: {"object_": embargo, "context": context, **kwargs},
    )


def announce_embargo_activity(
    embargo: as_EmbargoEvent,
    context: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Announce:
    """Build an Announce(EmbargoEvent) — announces an active embargo.

    Args:
        embargo: The ``as_EmbargoEvent`` being announced.
        context: The ``VulnerabilityCase`` (or its URI) for which the
            embargo is active.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Announce`` whose ``object_`` is the embargo event.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "announce_embargo_activity",
        _AnnounceEmbargoActivity,
        at,
        lambda: {"object_": embargo, "context": context, **kwargs},
    )


#: The human-readable ``summary`` of a termination ``Remove``, by cause
#: kind.  The protocol reads ``terminationCause``, never this (EMB-13-004).
_TERMINATION_SUMMARY: dict[TerminationCauseKind, str] = {
    TerminationCauseKind.END_TIME_REACHED: "The embargo reached its end time.",
    TerminationCauseKind.THREAT_SIGNAL: (
        "The embargo ended early: the vulnerability is public, an exploit is"
        " public, or attacks have been observed."
    ),
    TerminationCauseKind.FIX_READY: (
        "The embargo ended early: enough vendors have a fix ready."
    ),
    TerminationCauseKind.FIX_DEPLOYED: (
        "The embargo ended early: the fix is deployed."
    ),
    TerminationCauseKind.OTHER: "The embargo ended before its end time.",
}


def remove_embargo_from_case_activity(
    embargo: as_EmbargoEvent,
    origin: as_VulnerabilityCaseRef | None = None,
    *,
    cause: TerminationCause | None = None,
    at: datetime,
    **kwargs: Any,
) -> as_Remove:
    """Build a Remove(EmbargoEvent), the case in ``origin``.

    Ends the embargo in force on a case (ET): the receiver terminates the
    case's ``ACTIVE`` embargo register entry and cancels every open proposal
    with it (MSM-07-006, ADR-0122).  This MUST only be performed by the case
    owner, or by the CASE_MANAGER.

    *cause* is why the embargo ended, ``END_TIME_REACHED`` included,
    carried as ``terminationCause`` (EMB-13-005, ADR-0203), or ``None`` for
    an early end whose sender names no cause.  ``summary``
    defaults to a human-readable account of the cause the protocol does not
    read; pass ``summary`` to override it, as an ``OTHER`` cause does to give
    its account.

    Note: this activity uses ``origin`` (not ``target``) for the case
    reference, following the ActivityStreams convention for Remove.

    Args:
        embargo: The ``as_EmbargoEvent`` to remove.
        origin: The ``VulnerabilityCase`` (or its URI) from which
            the embargo is removed.
        cause: Why the embargo ended, or ``None`` when the sender names no
            cause.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``).

    Returns:
        An ``as_Remove`` whose ``object_`` is the embargo event and
        ``origin`` is the case reference.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    kwargs.setdefault(
        "summary",
        _TERMINATION_SUMMARY[
            cause.kind if cause is not None else TerminationCauseKind.OTHER
        ],
    )
    return build_activity(
        "remove_embargo_from_case_activity",
        _RemoveEmbargoFromCaseActivity,
        at,
        lambda: {
            "object_": embargo,
            "origin": origin,
            "termination_cause": cause,
            **kwargs,
        },
    )
