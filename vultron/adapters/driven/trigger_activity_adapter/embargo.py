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

"""Embargo-domain trigger activity construction for TriggerActivityAdapter."""

import logging
from datetime import datetime, timedelta
from typing import Any, cast

from vultron.adapters.outbox_sealed_body import is_sealed, requeue_if_sealed
from vultron.adapters.received_archive import read_held_as_received
from vultron.core.models._helpers import _as_id
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.errors import VultronNotFoundError, VultronValidationError
from vultron.primitives import same_actor_id
from vultron.wire.as2.factories import (
    activate_embargo_activity,
    em_accept_embargo_activity,
    em_propose_embargo_activity,
    em_reject_embargo_activity,
    em_undo_embargo_invite_activity,
    reject_embargo_proposal_activity,
    terminate_embargo_activity,
    withdraw_from_embargo_activity,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

from ._base import (
    _create_and_seal,
    _delegation,
    _to_wire,
)

logger = logging.getLogger(__name__)


def _accept_id(actor: str, proposal_id: str) -> str:
    """The id of *actor*'s automatic ``Accept`` of the Invite *proposal_id*."""
    return derived_activity_id("embargo-accept", actor, proposal_id)


def _reject_id(actor: str, proposal_id: str) -> str:
    """The id of *actor*'s ``Reject`` of the Invite *proposal_id*."""
    return derived_activity_id("embargo-reject", actor, proposal_id)


def _undo_id(actor: str, invite_id: str) -> str:
    """The id of *actor*'s ``Undo`` of the Invite *invite_id* it sent."""
    return derived_activity_id("embargo-invite-undo", actor, invite_id)


class _EmbargoMixin:
    """Trigger activity methods for embargo negotiation and lifecycle."""

    _dl: CaseOutboxPersistence

    def propose_embargo(
        self,
        embargo_id: str,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        attributed_to: str | None = None,
        activity_id: str | None = None,
        rsvp_deadline: datetime | None = None,
        min_rsvp_window: timedelta | None = None,
        *,
        at: datetime,
        invitee: str | None = None,
        in_reply_to: str | None = None,
    ) -> tuple[str, str]:
        """Create and persist an
        ``Invite(EmbargoEvent)[target=Actor, context=VulnerabilityCase]``.

        Its ``target`` is the invitee: the one actor ``to`` names, or
        *invitee* for an Invite addressed to nobody, which is the
        CASE_MANAGER's own ledgered proposal (EP-09-010, ADR-0205).

        ``attributed_to`` names the proposer of a relayed proposal (CM-24-002)
        and ``in_reply_to`` the request the relay carries out (CM-24-020);
        each is forwarded only when given so a participant's own proposal keeps
        the factory's default of no attribution.  ``activity_id`` likewise:
        given, it is the Invite's id (EP-04-011); absent, the factory mints one.
        So are ``rsvp_deadline`` (the Invite's ``endTime``, CM-28-012) and the
        ``min_rsvp_window`` floor the factory validates it against, measured
        from *at*, the Invite's ``published`` (EP-07-002, EP-07-006).
        """
        embargo = _to_wire(self._dl.read(embargo_id), as_EmbargoEvent)
        optional: dict[str, Any] = _delegation(attributed_to, in_reply_to)
        optional.update(
            (key, value)
            for key, value in (
                ("id_", activity_id),
                ("rsvp_deadline", rsvp_deadline),
                ("min_rsvp_window", min_rsvp_window),
                ("invitee", invitee),
            )
            if value is not None
        )
        activity = em_propose_embargo_activity(
            embargo=embargo,
            context=case_id,
            actor=actor,
            to=to,
            **optional,
            at=at,
        )
        return _create_and_seal(self._dl, activity, "propose_embargo")

    def accept_embargo(
        self,
        proposal_id: str,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        derived_id: bool = False,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist an ``Accept(Invite)`` embargo-accept activity.

        The Invite is read as this actor holds it
        (:func:`read_held_as_received`): parsed from the body intake recorded
        when it was received, never re-read under the id its sender chose
        (DL-06-006), and embedded verbatim (DL-06-004).

        With *derived_id* the id is derived from *actor* and the Invite, as
        a ``Reject``'s is, so the automatic answer to one received Invite is
        one activity (ID-04-004) and :meth:`answered_embargo_invite` can tell
        it was sent.  A second build under that id returns the first one's
        sealed body (:func:`_create_and_seal`).  Without it the factory mints
        an id: a deliberate answer is a new activity, so an ``Accept`` after
        the actor's own ``Reject`` reaches the CASE_MANAGER as a changed
        answer rather than as a redelivery of an earlier ``Accept``
        (CM-18-003, IE-10-001).
        """
        proposal = cast(
            Any,
            read_held_as_received(
                self._dl, proposal_id, "Invite(EmbargoEvent)"
            ),
        )
        optional = (
            {"id_": _accept_id(actor, proposal_id)} if derived_id else {}
        )
        activity = em_accept_embargo_activity(
            proposal=proposal,
            context=case_id,
            actor=actor,
            to=to,
            **optional,
            at=at,
        )
        return _create_and_seal(self._dl, activity, "accept_embargo")

    def reject_embargo(
        self,
        proposal_id: str,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        derived_id: bool = False,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist a ``Reject(Invite)`` embargo-reject activity.

        With *derived_id* the id is derived from *actor* and the Invite, so
        the automatic rejection of one received Invite is one activity
        (ID-04-004) and :meth:`requeue_embargo_refusal` can tell it was sent.
        A second build under that id returns the first one's sealed body
        (:func:`_create_and_seal`).  Without it the factory mints an id: a
        deliberate answer is a new activity, so a ``Reject`` after the
        actor's own ``Accept`` (or a second ``Reject`` after a first one)
        reaches the CASE_MANAGER as a changed answer rather than as a
        redelivery of an earlier ``Reject`` (CM-18-003, IE-10-001).

        The automatic answer
        (:class:`~vultron.core.behaviors.embargo.nodes.invite_answer\
.SendEmbargoInviteAnswerNode`) and the P/X/A refusal pass
        ``derived_id=True``.  The deliberate trigger Reject
        (:class:`~vultron.core.use_cases.triggers.embargo.reject\
.SvcRejectEmbargoUseCase`) passes ``derived_id=False`` (or omits it).
        The CASE_MANAGER abandon path passes ``derived_id=True`` because it
        abandons the single received proposal, not a deliberate answer.

        The Invite is read as :meth:`accept_embargo` reads it.  The
        CASE_MANAGER abandoning a proposal it received rejects it here; one
        it sent itself it withdraws with :meth:`undo_embargo_invite`
        (ADR-0152).
        """
        proposal = cast(
            Any,
            read_held_as_received(
                self._dl, proposal_id, "Invite(EmbargoEvent)"
            ),
        )
        optional = (
            {"id_": _reject_id(actor, proposal_id)} if derived_id else {}
        )
        activity = em_reject_embargo_activity(
            proposal=proposal,
            context=case_id,
            actor=actor,
            to=to,
            **optional,
            at=at,
        )
        return _create_and_seal(self._dl, activity, "reject_embargo")

    def undo_embargo_invite(
        self,
        invite_id: str,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist an ``Undo(Invite)`` of an embargo Invite *actor* sent.

        The Invite is read as this actor holds it, the one it sent
        (:func:`read_held_as_received`), and embedded verbatim (DL-06-004).
        The id is derived from *actor* and the Invite (ID-04-004).
        """
        invite = cast(
            Any,
            read_held_as_received(self._dl, invite_id, "Invite(EmbargoEvent)"),
        )
        activity = em_undo_embargo_invite_activity(
            invite=invite,
            context=case_id,
            actor=actor,
            to=to,
            id_=_undo_id(actor, invite_id),
            at=at,
        )
        return _create_and_seal(self._dl, activity, "undo_embargo_invite")

    def _with_registered_start(
        self, case_id: str, embargo_id: str
    ) -> as_EmbargoEvent:
        """The stored *embargo_id*, starting as *case_id*'s register says.

        The stored record keeps the terms as proposed; the register's entry
        starts at the moment the embargo was accepted (VP-05-003), so an
        ``Update`` carrying the embargo after its activation states that
        start.

        Raises:
            VultronOwnRecordMissingError: this actor holds no such embargo
                or case, or the case's register holds no such embargo
                (#6922).
        """
        stored = _to_wire(self._dl.read(embargo_id), as_EmbargoEvent)
        case = _to_wire(self._dl.read(case_id), as_VulnerabilityCase)
        registered = _to_wire(
            case.registered_embargo(embargo_id), as_EmbargoEvent
        )
        return stored.with_register_state(start_time=registered.start_time)

    def _proposers_invite_id(self, proposal_id: str) -> str:
        """The proposer's own Invite behind the Invite *proposal_id* (#6626).

        The Case Owner's decision names, in ``inReplyTo``, the proposal it
        decides: the proposer's own ``Invite(EmbargoEvent)``, never an
        Invite the CASE_MANAGER relayed from it (ADR-0199).  A relayed Invite
        this actor received names its proposer in ``attributedTo`` and the
        proposer's Invite in ``inReplyTo`` (CM-24-002, CM-24-020), so that is
        the id.  An Invite with no other author is the proposer's own, as is
        an id this actor holds no activity for: the owner's open-proposal
        record then names the proposal entry it copied, whose activity is the
        proposer's Invite (EP-09-001).  The ledger readers name the proposal
        from committed snapshots (``embargo_proposal``); this reads the one
        Invite the owner holds.

        Raises:
            VultronValidationError: a relayed Invite names no request.
        """
        try:
            invite = read_held_as_received(
                self._dl, proposal_id, "Invite(EmbargoEvent)"
            )
        except VultronNotFoundError:
            return proposal_id
        actor = _as_id(getattr(invite, "actor", None))
        attributed = _as_id(getattr(invite, "attributed_to", None))
        request = _as_id(getattr(invite, "in_reply_to", None))
        if not (attributed and actor) or same_actor_id(attributed, actor):
            return proposal_id
        if not request:
            # A relay names the request it carries out (CM-24-020), so one
            # that names none cannot say which proposal is decided.
            raise VultronValidationError(
                f"relayed Invite '{proposal_id}' names its proposer"
                f" '{attributed}' but no request in inReplyTo (CM-24-020):"
                " the proposal the decision answers is unknown"
            )
        return request

    def activate_embargo(
        self,
        embargo_id: str,
        proposal_id: str,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist the owner's ``Update(EmbargoEvent{status: ACTIVE})``.

        ``inReplyTo`` names the proposer's own Invite behind *proposal_id*
        (:meth:`_proposers_invite_id`, ADR-0199).  ``context`` names the
        case, so the snapshot the CASE_MANAGER commits carries the case URI
        there (VM-08-003, #4085).
        """
        embargo = _to_wire(self._dl.read(embargo_id), as_EmbargoEvent)
        activity = activate_embargo_activity(
            embargo=embargo,
            in_reply_to=self._proposers_invite_id(proposal_id),
            context=case_id,
            actor=actor,
            to=to,
            at=at,
        )
        return _create_and_seal(self._dl, activity, "activate_embargo")

    def reject_embargo_proposal(
        self,
        embargo_id: str,
        proposal_id: str,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist the owner's ``Update(EmbargoEvent{status: REJECTED})``.

        ``inReplyTo`` and ``context`` as for :meth:`activate_embargo`
        (ADR-0199).
        """
        embargo = _to_wire(self._dl.read(embargo_id), as_EmbargoEvent)
        activity = reject_embargo_proposal_activity(
            embargo=embargo,
            in_reply_to=self._proposers_invite_id(proposal_id),
            context=case_id,
            actor=actor,
            to=to,
            at=at,
        )
        return _create_and_seal(self._dl, activity, "reject_embargo_proposal")

    def withdraw_from_embargo(
        self,
        embargo_id: str,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist a ``Leave(EmbargoEvent)[context=VulnerabilityCase]``.

        A signatory's withdrawal from the embargo in force (MSM-07-010).  The
        case is the activity's ``context``, which is also where the snapshot
        the CASE_MANAGER commits carries the case URI (VM-08-003).
        """
        embargo = _to_wire(self._dl.read(embargo_id), as_EmbargoEvent)
        activity = withdraw_from_embargo_activity(
            embargo=embargo,
            context=case_id,
            actor=actor,
            to=to,
            at=at,
        )
        return _create_and_seal(self._dl, activity, "withdraw_from_embargo")

    def requeue_embargo_refusal(self, actor: str, proposal_id: str) -> bool:
        """Whether *actor* already rejected the Invite *proposal_id*.

        The sealed body is written before the caller queues the ``Reject``, so
        a sealed ``Reject`` that is no longer pending may have been delivered
        or may never have been queued; the queue cannot say which.  It is
        queued again under the same id and body, which the receiver
        deduplicates, so a failure between the two writes never loses the
        refusal (ID-04-005).  A ``Reject`` still pending is left alone.
        """
        return requeue_if_sealed(self._dl, _reject_id(actor, proposal_id))

    def answered_embargo_invite(self, actor: str, proposal_id: str) -> bool:
        """Whether *actor* already sent its automatic answer to *proposal_id*.

        Read-only: true when this store holds the sealed body of *actor*'s
        derived ``Accept`` (``accept_embargo(..., derived_id=True)``) or
        derived ``Reject`` (``reject_embargo(..., derived_id=True)``) of the
        Invite.  Both use known derived ids, so the guard can check without
        scanning the whole outbox.  A deliberate (fresh-id) answer is not
        detected here; the idempotency guard is for the automatic path only
        (ID-04-004).  The received tree seals and queues its answer in one
        act (ADR-0146), so a sealed derived answer there is a queued one;
        nothing is requeued here.
        """
        return is_sealed(self._dl, _accept_id(actor, proposal_id)) or (
            is_sealed(self._dl, _reject_id(actor, proposal_id))
        )

    def terminate_embargo(
        self,
        embargo_id: str,
        case_id: str,
        actor: str,
        *,
        termination: EmbargoTermination,
        to: list[str] | None = None,
        at: datetime,
        in_reply_to: str | None,
    ) -> tuple[str, str]:
        """Create and persist an ``Update(EmbargoEvent{status: TERMINATED})`` ET activity.

        ``context`` names the case, so the snapshot the CASE_MANAGER commits
        carries the case URI there (VM-08-003, #4085).  The embargo is
        carried with its terms as stored and the start its register entry
        holds, the moment it was accepted (VP-05-003), so a paused replica
        that adopts it from this ``Update`` stores that start (CM-31-042).
        """
        embargo = self._with_registered_start(case_id, embargo_id)
        activity = terminate_embargo_activity(
            embargo=embargo,
            termination=termination,
            context=case_id,
            actor=actor,
            to=to,
            in_reply_to=in_reply_to,
            at=at,
        )
        return _create_and_seal(self._dl, activity, "terminate_embargo")
