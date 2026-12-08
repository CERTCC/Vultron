"""Per-semantic inbound domain event types for embargo activities."""

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, ClassVar, Literal, cast

from pydantic import field_validator

from vultron.core.models._helpers import timestamp_serializer
from vultron.core.models.activity import VultronActivity
from vultron.core.models.base import CoreObject
from vultron.core.models.events.base import (
    LedgerPositionedEvent,
    MessageSemantics,
)
from vultron.primitives import normalise_actor_id

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from vultron.core.models.case import VulnerabilityCase
    from vultron.core.models.embargo_event import EmbargoEvent
    from vultron.core.models.embargo_termination import EmbargoTermination
else:
    VulnerabilityCase = object
    EmbargoEvent = object
    EmbargoTermination = object


class _EmbargoStatusUpdateEvent(LedgerPositionedEvent):
    """An ``Update`` of an embargo's status (ADR-0199, ADR-0203).

    ``Update(EmbargoEvent)[context=VulnerabilityCase]`` setting the
    embargo's ``status``: the case owner's decision on a proposal — not an
    answer to the ``Invite`` that proposed it, which is each sender's own
    consent, and which ``inReplyTo`` names — or the embargo's end.  The
    embargo is carried inline (VAM-05-010), so the ``Update`` states the
    terms it decides on; a receiver refuses one that changes them.
    """

    required_slots: ClassVar[tuple[str, ...]] = (
        "embargo_id",
        "embargo",
        "case_id",
    )

    @property
    def embargo_id(self) -> str:
        return self._required("embargo_id", self.object_id)

    @property
    def embargo(self) -> EmbargoEvent:
        """The embargo the decision carries inline, its ``status`` set.

        A bare id is no inline copy: the decision must state the terms it
        decides (VAM-05-010).
        """
        value = None if isinstance(self.object_, str) else self.object_
        return self._required("embargo", cast("EmbargoEvent | None", value))

    @property
    def case_id(self) -> str:
        return self._required("case_id", self.context_id)

    @property
    def case(self) -> VulnerabilityCase | None:
        return cast("VulnerabilityCase | None", self.context)


class ActivateEmbargoOnCaseReceivedEvent(_EmbargoStatusUpdateEvent):
    """The case owner activated a proposed embargo on the case.

    ``Update(EmbargoEvent{status: ACTIVE})`` (EA, EC; ADR-0199).
    """

    semantic_type: Literal[MessageSemantics.ACTIVATE_EMBARGO_ON_CASE] = (
        MessageSemantics.ACTIVATE_EMBARGO_ON_CASE
    )


class RejectEmbargoProposalOnCaseReceivedEvent(_EmbargoStatusUpdateEvent):
    """The case owner rejected a proposed embargo on the case.

    ``Update(EmbargoEvent{status: REJECTED})`` (ER, EJ; ADR-0199).
    """

    semantic_type: Literal[
        MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE
    ] = MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE


class WithdrawFromEmbargoOnCaseReceivedEvent(LedgerPositionedEvent):
    """A participant withdrew from the embargo in force on the case.

    ``Leave(EmbargoEvent)[context=VulnerabilityCase]`` (MSM-07-010,
    ADR-0122): the sender ends its own consent to the active embargo.  It is
    not an answer to an Invite, and it ends nothing for the case.
    """

    semantic_type: Literal[MessageSemantics.WITHDRAW_FROM_EMBARGO_ON_CASE] = (
        MessageSemantics.WITHDRAW_FROM_EMBARGO_ON_CASE
    )
    required_slots: ClassVar[tuple[str, ...]] = ("embargo_id", "case_id")

    @property
    def embargo_id(self) -> str:
        return self._required("embargo_id", self.object_id)

    @property
    def embargo(self) -> EmbargoEvent | None:
        return cast("EmbargoEvent | None", self.object_)

    @property
    def case_id(self) -> str:
        return self._required("case_id", self.context_id)

    @property
    def case(self) -> VulnerabilityCase | None:
        return cast("VulnerabilityCase | None", self.context)


class TerminateEmbargoOnCaseReceivedEvent(_EmbargoStatusUpdateEvent):
    """The embargo in force on the case ended.

    ``Update(EmbargoEvent{status: TERMINATED})`` (ET; ADR-0203): the
    CASE_MANAGER's own end, or the Case Owner's early end, which the
    CASE_MANAGER admits or refuses (ADR-0199).  The embargo is carried inline
    with its termination, whose cause the parse edge has checked
    (EMB-13-012), so core receives one: a ``TERMINATED`` embargo without a
    termination is no embargo (ADR-0202).
    """

    semantic_type: Literal[MessageSemantics.TERMINATE_EMBARGO_ON_CASE] = (
        MessageSemantics.TERMINATE_EMBARGO_ON_CASE
    )
    required_slots: ClassVar[tuple[str, ...]] = (
        *_EmbargoStatusUpdateEvent.required_slots,
        "stated_termination",
    )

    @property
    def stated_termination(self) -> EmbargoTermination:
        """The termination the ended embargo carries, as its sender stated it.

        The node that records the ledgered ``Update`` stores it as every node
        does
        (:meth:`~vultron.core.models.embargo_termination.EmbargoTermination.stated`,
        EMB-13-010).
        """
        return self._required("stated_termination", self.embargo.termination)


class _AnnouncedEmbargoUpdateEvent(LedgerPositionedEvent):
    """The CASE_MANAGER's ``Announce`` of an ``Update`` of an embargo (ADR-0203).

    ``Announce(Update(EmbargoEvent))[context=VulnerabilityCase]``: the act
    that changed the embargo's status, inline as it was ledgered, with its
    own author and id.  The embargo it carries is the inner object.
    """

    required_slots: ClassVar[tuple[str, ...]] = (
        "announced_act",
        "embargo_id",
        "embargo",
        "case_id",
    )

    @property
    def announced_act(self) -> CoreObject:
        """The announced ``Update``: its id, type and ``published`` time."""
        value = None if isinstance(self.object_, str) else self.object_
        return self._required("announced_act", value)

    @property
    def announced_act_id(self) -> str:
        return self.announced_act.id_

    @property
    def embargo_id(self) -> str:
        return self._required("embargo_id", self.inner_object_id)

    @property
    def embargo(self) -> EmbargoEvent:
        """The embargo the announced ``Update`` carries inline."""
        value = (
            None if isinstance(self.inner_object, str) else self.inner_object
        )
        return self._required("embargo", cast("EmbargoEvent | None", value))

    @property
    def case_id(self) -> str:
        return self._required("case_id", self.context_id)

    @property
    def case(self) -> VulnerabilityCase | None:
        return cast("VulnerabilityCase | None", self.context)


class AnnounceEmbargoTerminationReceivedEvent(_AnnouncedEmbargoUpdateEvent):
    """The CASE_MANAGER announced the end of an embargo (ADR-0203).

    ``Announce(Update(EmbargoEvent{status: TERMINATED}))``: the ledgered
    termination ``Update``, sent to every participant the embargo may have
    bound (EMB-19-003, CM-31-009).
    """

    semantic_type: Literal[MessageSemantics.ANNOUNCE_EMBARGO_TERMINATION] = (
        MessageSemantics.ANNOUNCE_EMBARGO_TERMINATION
    )
    required_slots: ClassVar[tuple[str, ...]] = (
        *_AnnouncedEmbargoUpdateEvent.required_slots,
        "stated_termination",
        "terminated_at",
    )

    @property
    def stated_termination(self) -> EmbargoTermination:
        """The termination the ended embargo carries, as the ``Update`` states it."""
        return self._required("stated_termination", self.embargo.termination)

    @property
    def termination(self) -> EmbargoTermination:
        """The termination as the ledger entry carrying the ``Update`` records it.

        A paused replica so stores what a replica copying the entry stores,
        and a later replay changes nothing (EMB-13-016, CM-31-033).  Seeds
        ``/termination``.
        """
        return self.stated_termination.stated()

    @property
    def terminated_at(self) -> datetime:
        """The announced ``Update``'s ``published`` time, as received.

        Required: the ledgered act states its own instant, and a receiver
        never substitutes its clock for a missing one (CLP-15-008).
        """
        return self._required("terminated_at", self.announced_act.published)


class AnnounceEmbargoActivationReceivedEvent(_AnnouncedEmbargoUpdateEvent):
    """The CASE_MANAGER announced a shorter revision now in force (CM-31-030).

    ``Announce(Update(EmbargoEvent{status: ACTIVE}))``: the ledgered act that
    activated the revision, sent to the signatories the ledger fan-out no
    longer reaches (ADR-0203).
    """

    semantic_type: Literal[MessageSemantics.ANNOUNCE_EMBARGO_ACTIVATION] = (
        MessageSemantics.ANNOUNCE_EMBARGO_ACTIVATION
    )
    required_slots: ClassVar[tuple[str, ...]] = (
        *_AnnouncedEmbargoUpdateEvent.required_slots,
        "accepted_at",
    )

    @property
    def accepted_at(self) -> datetime:
        """The announced activation's ``published``: when it was accepted.

        Required: the ledgered act states its own instant, which every node
        stores as the revision's start (VP-05-003), and a receiver never
        substitutes its clock for a missing one (CLP-15-008).
        """
        return self._required("accepted_at", self.announced_act.published)


class InviteToEmbargoOnCaseReceivedEvent(LedgerPositionedEvent):
    """Actor invited another actor to join an embargo on a VulnerabilityCase."""

    semantic_type: Literal[MessageSemantics.INVITE_TO_EMBARGO_ON_CASE] = (
        MessageSemantics.INVITE_TO_EMBARGO_ON_CASE
    )
    activity: VultronActivity  # pyright: ignore[reportGeneralTypeIssues]
    required_slots: ClassVar[tuple[str, ...]] = ("case_id",)
    # Measured from the Invite's ``published`` (EP-07-001), so required
    # (ARCH-10-001); judged against the act's instant (ADR-0176).
    rsvp_deadline: datetime
    _serialize_rsvp_deadline = timestamp_serializer("rsvp_deadline")

    @field_validator("rsvp_deadline", mode="before")
    @classmethod
    def _validate_rsvp_deadline(cls, v: object) -> datetime:
        if not isinstance(v, datetime):
            raise ValueError(  # noqa: TRY004  # ruff-baseline #3353
                f"rsvp_deadline must be a datetime, got {type(v).__name__}"
            )
        if v.tzinfo is None:
            raise ValueError(
                "rsvp_deadline must be timezone-aware"
                " (naive datetime rejected per EP-07-002)"
            )
        return v.astimezone(UTC)

    @property
    def case_id(self) -> str:  # every embargo is a case's
        return self._required("case_id", self.context_id)

    @property
    def case(self) -> VulnerabilityCase | None:
        return cast("VulnerabilityCase | None", self.context)

    @property
    def to_recipients(self) -> list[str]:
        """The activity's distinct ``to:`` addressees, in declaration order.

        Each is given in its canonical spelling (no trailing slash, #2667),
        and two entries naming the same actor count once, so ``[X, X + "/"]``
        is one recipient, not two.  Falsy entries are dropped.  An empty list
        means the activity carries no recipient at all, which is an OX-08-001
        violation upstream.
        """
        canonical = (
            normalise_actor_id(recipient)
            for recipient in self.activity.to or []
            if recipient
        )
        return list(dict.fromkeys(canonical))

    @property
    def target_invitee_id(self) -> str | None:
        """The actor the Invite's ``target`` names, canonically spelled.

        An embargo Invite names its invitee in ``target`` (ADR-0205).
        ``None`` when the Invite has no ``target``.
        """
        target_id = self.target_id
        return normalise_actor_id(target_id) if target_id else None

    @property
    def invitee_id(self) -> str | None:
        """The Invite's ``target``, when it is its sole ``to`` recipient.

        An ``Invite(EmbargoEvent)[target=Actor]`` names its invitee in
        ``target`` (ADR-0205), and the invitee is the one actor it is
        addressed to (EP-09-010).  This is a *different* question from
        ``receiving_actor_id``, the actor whose replica the message is being
        applied to: per ADR-0022 the invitee is leaf-node data read from the
        message, never inferred from which store the message landed in.

        ``None`` means the Invite is a misrouting: no ``target``, no
        recipient (an OX-08-001 violation upstream) or several, or a
        ``target`` that is not its recipient (EP-09-026).  Callers MUST NOT
        substitute another identity.  Received-side callers use
        ``vultron.core.use_cases.received.embargo.resolve_invitee_id()``,
        which refuses such an Invite and says which.

        Note this is *not* the same derivation as
        ``AcceptInviteActorToCaseReceivedEvent.invitee_id``: a case Invite
        and an embargo Invite carry different objects, and the embargo
        Invite's case is its ``context``.
        """
        recipients = self.to_recipients
        target = self.target_invitee_id
        if len(recipients) == 1 and target == recipients[0]:
            return target
        return None


class AcceptInviteToEmbargoOnCaseReceivedEvent(LedgerPositionedEvent):
    """Actor accepted an invitation to join an embargo on a VulnerabilityCase."""

    semantic_type: Literal[
        MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE
    ] = MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE
    required_slots: ClassVar[tuple[str, ...]] = ("invite_id", "embargo_id")

    @property
    def invite_id(self) -> str:
        return self._required("invite_id", self.object_id)

    @property
    def invite(self) -> VultronActivity | None:
        return cast("VultronActivity | None", self.object_)

    @property
    def embargo_id(self) -> str:
        return self._required("embargo_id", self.inner_object_id)

    @property
    def embargo(self) -> EmbargoEvent | None:
        return cast("EmbargoEvent | None", self.inner_object)

    @property
    def case_id(self) -> str | None:
        return self.inner_context_id

    @property
    def case(self) -> VulnerabilityCase | None:
        return cast("VulnerabilityCase | None", self.inner_context)


class RejectInviteToEmbargoOnCaseReceivedEvent(LedgerPositionedEvent):
    """Actor rejected an invitation to join an embargo on a VulnerabilityCase."""

    semantic_type: Literal[
        MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE
    ] = MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE
    required_slots: ClassVar[tuple[str, ...]] = (
        "invite_id",
        "embargo_id",
        "case_id",
    )

    @property
    def invite_id(self) -> str:
        return self._required("invite_id", self.object_id)

    @property
    def invite(self) -> VultronActivity | None:
        return cast("VultronActivity | None", self.object_)

    @property
    def embargo_id(self) -> str:
        return self._required("embargo_id", self.inner_object_id)

    @property
    def embargo(self) -> EmbargoEvent | None:
        return cast("EmbargoEvent | None", self.inner_object)

    @property
    def case_id(self) -> str:
        return self._required("case_id", self.inner_context_id)

    @property
    def case(self) -> VulnerabilityCase | None:
        return cast("VulnerabilityCase | None", self.inner_context)


class UndoInviteToEmbargoOnCaseReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER withdrew an embargo invitation it had sent (EMB-16-001).

    ``Undo(Invite(EmbargoEvent))``: an actor undoes only an activity it
    performed (ADR-0152), so the sender is the CASE_MANAGER that sent the
    Invite.  No received use case handles it: a participant learns the
    withdrawal from the committed entry (EP-09-007).
    """

    semantic_type: Literal[MessageSemantics.UNDO_INVITE_TO_EMBARGO_ON_CASE] = (
        MessageSemantics.UNDO_INVITE_TO_EMBARGO_ON_CASE
    )

    @property
    def invite_id(self) -> str | None:
        return self.object_id

    @property
    def embargo_id(self) -> str | None:
        return self.inner_object_id

    @property
    def case_id(self) -> str | None:
        return self.inner_context_id


class CreateEmbargoEventReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER recorded an embargo its case's creation wrote.

    ``Create(EmbargoEvent)``: committed as the ``create_embargo_event``
    ledger entry right after the genesis entry, carrying the embargo in full
    (CLP-07-013).  No received use case handles it: a participant takes the
    embargo from the committed entry (ADR-0140 item 5).
    """

    semantic_type: Literal[MessageSemantics.CREATE_EMBARGO_EVENT] = (
        MessageSemantics.CREATE_EMBARGO_EVENT
    )

    @property
    def embargo_id(self) -> str | None:
        return self.object_id

    @property
    def case_id(self) -> str | None:
        return self.context_id


class CreateEmbargoConsentReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER created a participant's consent row (ADR-0122).

    ``Create(EmbargoConsent)``: the CASE_MANAGER's own act, such as the
    ``UNINVITED`` row a proposal writes, committed as its
    ``create_embargo_consent`` ledger entry.  No received use case handles
    it: a participant takes the row from the committed entry (ADR-0140
    item 5).
    """

    semantic_type: Literal[MessageSemantics.CREATE_EMBARGO_CONSENT] = (
        MessageSemantics.CREATE_EMBARGO_CONSENT
    )

    @property
    def consent_id(self) -> str | None:
        return self.object_id

    @property
    def case_id(self) -> str | None:
        return self.context_id


class UpdateEmbargoConsentReceivedEvent(LedgerPositionedEvent):
    """The CASE_MANAGER changed a participant's consent row (ADR-0122).

    ``Update(EmbargoConsent)``: the CASE_MANAGER's own act, such as a
    ``CARRY_OVER`` at activation, an invitation's time-out or a change of its
    own consent (MSM-07-017), committed as its ``update_embargo_consent``
    ledger entry.  No received use case handles it (ADR-0140 item 5).
    """

    semantic_type: Literal[MessageSemantics.UPDATE_EMBARGO_CONSENT] = (
        MessageSemantics.UPDATE_EMBARGO_CONSENT
    )

    @property
    def consent_id(self) -> str | None:
        return self.object_id

    @property
    def case_id(self) -> str | None:
        return self.context_id
