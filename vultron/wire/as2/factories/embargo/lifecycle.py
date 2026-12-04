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

Activate, refuse a proposal, withdraw, announce and terminate an embargo.

Spec: ``specs/activity-factories.yaml`` AF-01-001 through AF-04-003.
"""

from datetime import datetime
from typing import Any

from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.wire.as2.factories._construct import build_activity
from vultron.wire.as2.factories._context import (
    case_target_ref,
)
from vultron.wire.as2.vocab.activities.embargo import (
    _ActivateEmbargoActivity,
    _AnnounceEmbargoActivity,
    _RejectEmbargoProposalActivity,
    _TerminateEmbargoActivity,
    _WithdrawFromEmbargoActivity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Announce,
    as_Leave,
    as_Update,
)
from vultron.wire.as2.vocab.base.utils import generate_new_id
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


def terminate_embargo_activity(
    embargo: as_EmbargoEvent,
    termination: EmbargoTermination,
    context: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Update:
    """Build an Update(EmbargoEvent{status: TERMINATED})[context=VulnerabilityCase].

    Ends the embargo in force on a case (ET, ADR-0203): the receiver
    terminates the embargo the ``Update`` carries, when it is the one in
    force, and cancels every open proposal with it (MSM-07-006, ADR-0122).
    The CASE_MANAGER sends it for an end it makes, and the Case Owner sends
    it to the CASE_MANAGER for its own early end (ADR-0199).

    The embargo is carried with its terms as given, its ``status`` set to
    ``TERMINATED`` and *termination* as this ``Update`` states it
    (:meth:`~vultron.core.models.embargo_termination.EmbargoTermination.stated`):
    its cause, ``END_TIME_REACHED`` included, ``causedBy`` naming this
    ``Update`` unless *termination* names another act, and ``summary``
    giving the cause kind's default reason unless *termination* gives one
    (EMB-13-010).  The ``Update``'s id is minted here, or taken from an
    ``id_`` argument, so the termination can name it.

    Args:
        embargo: The ``as_EmbargoEvent`` that ends, carried inline.
        termination: How it ends: its cause, and the act and reason when
            the caller knows them.
        context: The ``VulnerabilityCase`` (or its URI) the embargo is on.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``, ``in_reply_to``).

    Returns:
        An ``as_Update`` whose ``object_`` is the terminated embargo.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    activity_id = kwargs.pop("id_", None) or generate_new_id()
    return build_activity(
        "terminate_embargo_activity",
        _TerminateEmbargoActivity,
        at,
        lambda: {
            "id_": activity_id,
            # Validated first, so an argument that is no embargo is
            # reported as a construction failure (AF-04-001).
            "object_": as_EmbargoEvent.model_validate(
                embargo
            ).with_register_state(
                EmbargoRegisterStatus.TERMINATED,
                replaces=embargo.replaces,
                termination=termination.stated(activity_id),
            ),
            "context": case_target_ref(context),
            **kwargs,
        },
    )
