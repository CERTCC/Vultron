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
"""Factories for the EM negotiation messages: propose, accept, reject, withdraw.

Spec: ``specs/activity-factories.yaml`` AF-01-001 through AF-04-003.
"""

from datetime import datetime, timedelta
from typing import Any

from vultron.core.models._helpers import _as_id, as_utc
from vultron.core.models.rsvp_deadline import (
    DEFAULT_MIN_RSVP_WINDOW,
    RsvpDeadlineClamp,
    resolve_rsvp_deadline,
)
from vultron.primitives import normalise_actor_id
from vultron.wire.as2.factories._construct import build_activity
from vultron.wire.as2.factories._held import as_answered
from vultron.wire.as2.factories._inline import require_inline
from vultron.wire.as2.factories.errors import VultronActivityConstructionError
from vultron.wire.as2.vocab.activities.embargo import (
    _EmAcceptEmbargoActivity,
    _EmProposeEmbargoActivity,
    _EmRejectEmbargoActivity,
    _EmUndoEmbargoInviteActivity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Invite,
    as_Reject,
    as_Undo,
)
from vultron.wire.as2.vocab.objects.embargo_event import (
    as_EmbargoEvent,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCaseRef,
)


def _invitee_of(to: object) -> str | None:
    """The one invitee an embargo Invite's *to* names, or ``None``.

    An embargo Invite names its invitee in ``target`` (ADR-0205), and the
    invitee is the one actor it is addressed to (EP-09-010).  Two spellings
    of one actor (a trailing slash) are one recipient.  No recipient gives no
    invitee; the receiver refuses such an Invite as a misrouting
    (EP-09-026).

    Raises:
        VultronActivityConstructionError: *to* names several actors, so the
            Invite has no one invitee to name.
    """
    if to is None:
        return None
    recipients = list(to) if isinstance(to, (list, tuple)) else [to]
    named = [rid for rid in map(_as_id, recipients) if rid]
    distinct = list(dict.fromkeys(normalise_actor_id(rid) for rid in named))
    if len(distinct) > 1:
        raise VultronActivityConstructionError(
            "em_propose_embargo_activity: an embargo Invite names one invitee,"
            f" its sole recipient, but 'to' names {len(distinct)}"
            " (EP-09-010, ADR-0205)"
        )
    return named[0] if named else None


def em_propose_embargo_activity(
    embargo: as_EmbargoEvent,
    context: as_VulnerabilityCaseRef | None = None,
    rsvp_deadline: datetime | None = None,
    min_rsvp_window: timedelta = DEFAULT_MIN_RSVP_WINDOW,
    *,
    at: datetime,
    invitee: str | None = None,
    **kwargs: Any,
) -> as_Invite:
    """Build an Invite(EmbargoEvent) — the EP/EV message.

    Proposes a new embargo for the case.

    Args:
        embargo: The ``as_EmbargoEvent`` being proposed.
        context: The ``VulnerabilityCase`` (or its URI) for which the
            embargo is being proposed.
        rsvp_deadline: Optional RSVP-by deadline set on the activity-level
            ``end_time`` (CM-27-001, ADR-0065). MUST be timezone-aware, no
            earlier than the applicable minimum — ``min_rsvp_window`` after
            ``published``, or the embargo's ``end_time`` if that is
            sooner (EP-07-002) — and no later than the embargo's
            ``end_time`` (EP-07-006).  The window is measured from *at*.
        min_rsvp_window: Configured minimum RSVP window; defaults to 72 hours
            (EP-07-002). Pass ``ActorConfig.min_rsvp_window`` from the caller
            to apply the configured floor.
        at: The authoring act's instant: the Invite's ``published``, which
            the RSVP window is measured from (ADR-0176).
        invitee: The actor an Invite addressed to nobody invites: the
            CASE_MANAGER's own proposal, which it ledgers and does not send
            (EP-09-001), names the CASE_MANAGER.  An addressed Invite's
            invitee is its one recipient, so a given *invitee* must be it.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).  ``target`` is not one of them: it is
            derived from ``to``.

    Returns:
        An ``as_Invite`` whose ``object_`` is the embargo event and whose
        ``target`` is the invitee, the one actor ``to`` names (ADR-0205,
        EP-09-010), or *invitee* for an Invite addressed to nobody, with
        ``end_time`` set to *rsvp_deadline* when provided.  An Invite with
        neither has no ``target``.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails, or
            if *rsvp_deadline* is naive, below the applicable minimum, or
            after the embargo's end, or if *embargo* is not an
            ``as_EmbargoEvent``, or if ``to`` names several actors or an
            actor other than *invitee*, or if the caller passes a
            ``target``.
    """
    if "target" in kwargs:
        raise VultronActivityConstructionError(
            "em_propose_embargo_activity: the Invite's target is its invitee,"
            " derived from 'to'; pass the invitee in 'to', or in 'invitee'"
            " for an Invite addressed to nobody (ADR-0205)"
        )
    recipient = _invitee_of(kwargs.get("to"))
    if (
        invitee is not None
        and recipient is not None
        and normalise_actor_id(invitee) != normalise_actor_id(recipient)
    ):
        raise VultronActivityConstructionError(
            f"em_propose_embargo_activity: invitee '{invitee}' is not the"
            f" Invite's recipient '{recipient}' (EP-09-010, ADR-0205)"
        )
    target = recipient if recipient is not None else invitee
    if target is not None:
        kwargs["target"] = target
    # The wire class takes the terms by URI for a received Invite (ADR-0123);
    # this codebase always sends them inline (VAM-01-016).
    embargo = require_inline(
        embargo, as_EmbargoEvent, factory="em_propose_embargo_activity"
    )
    if rsvp_deadline is not None:
        if rsvp_deadline.tzinfo is None:
            raise VultronActivityConstructionError(
                "em_propose_embargo_activity: rsvp_deadline must be"
                " timezone-aware (naive datetime rejected per EP-07-002)"
            )
        # Measure from *at*, the Invite's ``published``, so the window the
        # sender checks is the one the receiver measures (EP-07-002).  A
        # naive *at* is read as UTC (CS-13-001, #3784).
        deadline = resolve_rsvp_deadline(
            requested=rsvp_deadline,
            published=as_utc(at),
            embargo_end=embargo.end_time,
            min_window=min_rsvp_window,
        )
        if deadline.clamp is RsvpDeadlineClamp.RAISED_TO_MINIMUM:
            raise VultronActivityConstructionError(
                f"em_propose_embargo_activity: rsvp_deadline"
                f" {rsvp_deadline.isoformat()} is below the minimum"
                f" window floor {deadline.minimum.isoformat()} (EP-07-002)"
            )
        if deadline.clamp is RsvpDeadlineClamp.LOWERED_TO_EMBARGO_END:
            raise VultronActivityConstructionError(
                f"em_propose_embargo_activity: rsvp_deadline"
                f" {rsvp_deadline.isoformat()} is after the embargo end"
                f" {deadline.effective.isoformat()} (EP-07-006)"
            )
        kwargs["end_time"] = rsvp_deadline
    return build_activity(
        "em_propose_embargo_activity",
        _EmProposeEmbargoActivity,
        at,
        lambda: {"object_": embargo, "context": context, **kwargs},
    )


def em_accept_embargo_activity(
    proposal: as_Invite,
    context: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Accept:
    """Build an Accept(_EmProposeEmbargoActivity) — a Participant's consent.

    The Accept is the sender's own consent to the proposed terms and carries
    no protocol shorthand; EA and EC are the Case Owner's decision, built by
    :func:`activate_embargo_activity` (MSM-02-010).

    Per ActivityStreams convention the actor accepts the proposal
    activity itself, not the ``as_EmbargoEvent`` being proposed.
    The ``proposal`` MUST be the value returned by
    :func:`em_propose_embargo_activity`, or the Invite a receiver parsed
    from its archived body, which the answer embeds verbatim
    (:func:`as_answered`); a plain ``as_Invite`` will fail validation.

    Args:
        proposal: The ``_EmProposeEmbargoActivity`` being accepted.
        context: The ``VulnerabilityCase`` (or its URI) for which the
            embargo was proposed.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Accept`` whose ``object_`` is the proposal.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "em_accept_embargo_activity",
        _EmAcceptEmbargoActivity,
        at,
        lambda: {
            "object_": as_answered(_EmProposeEmbargoActivity, proposal),
            "context": context,
            **kwargs,
        },
    )


def em_reject_embargo_activity(
    proposal: as_Invite,
    context: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Reject:
    """Build a Reject(_EmProposeEmbargoActivity) — a refusal of the terms.

    A Participant's Reject is its own consent, declining the terms, and
    carries no protocol shorthand; ER and EJ are the Case Owner's decision,
    built by :func:`reject_embargo_proposal_activity` (MSM-02-010).  The
    CASE_MANAGER's own Reject abandons the proposal, and is ER (MSM-02-006,
    EMB-16-001).

    Per ActivityStreams convention the actor rejects the proposal
    activity itself, not the ``as_EmbargoEvent`` being proposed.
    The ``proposal`` MUST be the value returned by
    :func:`em_propose_embargo_activity`, or the Invite a receiver parsed
    from its archived body, which the answer embeds verbatim
    (:func:`as_answered`); a plain ``as_Invite`` will fail validation.

    Args:
        proposal: The ``_EmProposeEmbargoActivity`` being rejected.
        context: The ``VulnerabilityCase`` (or its URI) for which the
            embargo was proposed.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Reject`` whose ``object_`` is the proposal.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "em_reject_embargo_activity",
        _EmRejectEmbargoActivity,
        at,
        lambda: {
            "object_": as_answered(_EmProposeEmbargoActivity, proposal),
            "context": context,
            **kwargs,
        },
    )


def em_undo_embargo_invite_activity(
    invite: as_Invite,
    context: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Undo:
    """Build an Undo(_EmProposeEmbargoActivity): withdraw an Invite one sent.

    The CASE_MANAGER's withdrawal of an embargo Invite it sent, when it
    abandons an open proposal (EMB-16-001, ADR-0152).  An actor undoes only
    an activity it performed; declining an Invite one received is
    :func:`em_reject_embargo_activity`.  The ``invite`` is embedded verbatim
    (:func:`as_answered`), as the Invite the sender holds; a plain
    ``as_Invite`` will fail validation.

    Args:
        invite: The ``_EmProposeEmbargoActivity`` being withdrawn.
        context: The ``VulnerabilityCase`` (or its URI) the embargo was
            proposed for.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``, ``id_``).

    Returns:
        An ``as_Undo`` whose ``object_`` is the Invite.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "em_undo_embargo_invite_activity",
        _EmUndoEmbargoInviteActivity,
        at,
        lambda: {
            "object_": as_answered(_EmProposeEmbargoActivity, invite),
            "context": context,
            **kwargs,
        },
    )
