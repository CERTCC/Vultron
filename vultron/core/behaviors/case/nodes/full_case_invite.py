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

"""Leaf nodes for the full-case Invite and its three replies (ADR-0121).

After a participant joins, the CASE_MANAGER asks it to judge the case with
``Invite(whole VulnerabilityCase)[target=Actor]`` carrying the CASE_MANAGER's ledger
tail (CM-11-031).  The participant answers ``Accept`` (RV, ``RECEIVED →
VALID``), ``TentativeReject`` (RI, ``RECEIVED → INVALID``) or ``Reject`` (RC,
``RECEIVED → CLOSED``), each carrying its own ledger position (CM-11-034).

Composed by ``full_case_invite_trees`` (BTND-07-003).
"""

import logging
from typing import cast

from py_trees.common import Status

from vultron.core.behaviors.helpers import (
    DataLayerAction,
    DataLayerCondition,
)
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.node_logger import (
    fail_with_fault,
    fail_with_reason,
)
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.sync.commit_tree import commit_emitted_activity
from vultron.core.models._helpers import _as_id
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_preview import previewed_case_id
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.sync_helpers import (
    ledger_position_refusal,
    ledger_tail_position,
    recorded_entries_for_case,
)

logger = logging.getLogger(__name__)

#: Kind label of the full-case Invite's derived id (see ``derived_activity_id``).
FULL_CASE_INVITE_ID_KIND = "invite-actor-to-full-case"

#: Ledger ``semantic_type`` of the full-case Invite's entry.
FULL_CASE_INVITE_SEMANTIC_TYPE = (
    MessageSemantics.INVITE_ACTOR_TO_FULL_CASE.value
)


def stored_invite_floor(invite: object) -> LedgerPosition | None:
    """The ledger position a stored full-case Invite states as its floor.

    The Invite's ``ledgerPosition`` (SYNC-18-001, VAM-04-011), read from the
    received activity as the loader rebuilt it.  ``None`` when the stored
    Invite states none (the wire layer refused such an Invite at the edge,
    so a stored one only lacks it if it is not a full-case Invite), or when
    it is a stub Invite: that one states the CASE_MANAGER's tail too, as
    every case activity does, but its object is the case's previewed
    reference and it sets no floor (CM-11-003, ADR-0205).
    """
    if previewed_case_id(getattr(invite, "object_", None)) is not None:
        return None
    position = getattr(invite, "ledger_position", None)
    if position is None:
        return None
    # A received activity is read through a read-only view, so the position
    # arrives as a view of the model; its two fields rebuild the value.
    return LedgerPosition(
        log_index=position.log_index, entry_hash=position.entry_hash
    )


class LogFullCaseInviteReceivedNode(DataLayerAction):
    """Log the participant's receipt of the full-case Invite at INFO (SL-04-006)."""

    def __init__(
        self,
        invitee_id: str,
        case_id: str,
        sender_id: str,
        floor: LedgerPosition,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.invitee_id = invitee_id
        self.case_id = case_id
        self.sender_id = sender_id
        self.floor = floor

    def update(self) -> Status:
        self.logger.info(
            "Actor '%s' received the full-case Invite for '%s' from '%s'"
            " (ledger floor %d)",
            self.invitee_id,
            self.case_id,
            self.sender_id,
            self.floor.log_index,
        )
        return Status.SUCCESS


class CheckFullCaseReplyNode(DataLayerCondition):
    """Refuse a full-case Invite reply the CASE_MANAGER cannot accept.

    Runs before the receipt is committed, so a refused reply writes nothing
    (CM-11-012).  Only the case's CASE_MANAGER judges a reply, and the reply
    tree declares the manager path alone, so the path stage refuses any
    other receiver before this guard runs and the guard asks no role
    question of its own (HP-01-038, HP-01-039, ADR-0153).  The case is
    therefore the manager's own replica; its absence is an ADR-0087 Regime 1
    anomaly, not a receiver on another path.  The reply is refused when:

    - the Invite it answers is not one this CASE_MANAGER issued, or carries
      no ledger position;
    - its sender holds no participant record (CM-11-001), or has not joined
      the case (an inert participant may answer only the Invites addressed
      to it before it joins);
    - its ledger position is behind the Invite's floor, or names an
      entry the CASE_MANAGER's ledger does not hold at that index.

    RM adjudication — forward moves (including non-adjacent ones) accepted,
    regressions refused — is the responsibility of the
    ``AdjudicateRMDeclarationNode`` that follows this guard (RSH-06-006).

    The floor is read from the CASE_MANAGER's own stored Invite, never from
    the copy the reply embeds.
    That the sender is the Invite's invitee is the sender-entitlement guard's
    to establish, ahead of this node (``SenderIsInviteeNode``, HP-01-007).
    """

    def __init__(
        self,
        case_id: str,
        invite_id: str,
        replier_id: str,
        position: LedgerPosition,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.case_id = case_id
        self.invite_id = invite_id
        self.replier_id = replier_id
        self.position = position

    def _refuse(self, reason: str) -> Status:
        return fail_with_reason(self, reason)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        invite = self.datalayer.read(self.invite_id)
        if invite is None or _as_id(getattr(invite, "actor", None)) != (
            self.actor_id
        ):
            return self._refuse(
                f"'{self.invite_id}' is not a full-case Invite this"
                " CASE_MANAGER issued"
            )
        floor = stored_invite_floor(invite)
        if floor is None:
            # Our own stored Invite lacks the position it must carry: a
            # fault, which keeps its WARNING (SL-03-001).
            return fail_with_fault(
                self, f"Invite '{self.invite_id}' carries no ledger position"
            )
        participant_id = case.actor_participant_index.get(self.replier_id)
        participant = (
            self.datalayer.read(participant_id) if participant_id else None
        )
        if not isinstance(participant, CaseParticipant):
            return self._refuse(
                f"'{self.replier_id}' is not a participant of case"
                f" '{self.case_id}'"
            )
        if not participant.joined:
            return self._refuse(
                f"'{self.replier_id}' has not joined case '{self.case_id}';"
                " only a joined participant judges the case (CM-11-010)"
            )
        reason = ledger_position_refusal(
            self.case_id,
            self.datalayer,
            position=self.position,
            floor=floor,
        )
        if reason is not None:
            return self._refuse(reason)
        return Status.SUCCESS


class EmitInviteActorToFullCaseNode(
    ReceivedRequestInputMixin, _EmitSingleActivityBase
):
    """Create the full-case Invite, queue it in the outbox, and commit it.

    Runs in the CASE_MANAGER-gated accept tree after ``Announce(VulnerabilityCase)``
    and the ledger replay, so it is queued after the last replayed entry and
    delivery to the invitee is ordered behind them (CM-11-010, ADR-0112).  The
    Invite carries the CASE_MANAGER's ledger tail *before* the Invite's own
    entry is committed: the floor the invitee's reply must reach.  Build →
    outbox append → commit, as the stub Invite emit does
    (ADR-0119).

    The participant is asked once per case, so the Invite's id is derived
    from the CASE_MANAGER, the case and the invitee, and a join whose Invite
    is already in the ledger sends nothing.  The Invite, its commit and the
    join are one act (CLP-07-015): an attempt whose commit failed keeps
    neither the queued Invite nor the join, so its redelivery runs afresh.
    """

    def __init__(
        self,
        case_id: str,
        invitee_id: str,
        captured: dict | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(captured=captured, name=name)
        self.case_id = case_id
        self.invitee_id = invitee_id

    def _invite_id(self) -> str:
        """The Invite's id: one per CASE_MANAGER, case and invitee."""
        assert self.actor_id is not None
        return derived_activity_id(
            FULL_CASE_INVITE_ID_KIND,
            self.actor_id,
            self.case_id,
            self.invitee_id,
        )

    def _already_invited(self) -> bool:
        """Whether the ledger records this CASE_MANAGER's Invite to *invitee_id*.

        The participant is asked once.  The ledger, not the store, answers:
        an Invite is sent once it is recorded (ADR-0119).
        """
        assert self.datalayer is not None
        invite_id = self._invite_id()
        return any(
            entry.log_object_id == invite_id
            for entry in recorded_entries_for_case(
                case_id=self.case_id, dl=self.datalayer
            )
        )

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        if self.trigger_activity_factory is None:
            # As the sibling Announce and Add(CaseParticipant) emit nodes in
            # the accept tree: a join without an outbound factory is logged.
            self.logger.warning(
                "%s: trigger_activity_factory not available; cannot emit the"
                " full-case Invite for case '%s' (CM-11-010)",
                self.name,
                self.case_id,
            )
            return Status.SUCCESS
        if self._already_invited():
            self.logger.info(
                "%s: '%s' was already sent the full-case Invite for case"
                " '%s' — not sending another",
                self.name,
                self.invitee_id,
                self.case_id,
            )
            return Status.SUCCESS
        return super().update()

    def _call_factory(self) -> tuple[str, str]:
        assert self.datalayer is not None
        assert self.actor_id is not None
        assert self.trigger_activity_factory is not None
        tail = ledger_tail_position(self.case_id, self.datalayer)
        return self.trigger_activity_factory.invite_actor_to_full_case(
            invitee_id=self.invitee_id,
            case_id=self.case_id,
            actor=self.actor_id,
            to=[self.invitee_id],
            ledger_log_index=tail.log_index,
            ledger_entry_hash=tail.entry_hash,
            id_=self._invite_id(),
            # The invitee's received Accept it follows from (ADR-0204).
            in_reply_to=self._followed_act_id(),
            at=self._require_act_instant(),
        )

    def _record_sent(self, activity_id: str, activity_blob: str) -> None:
        assert self.datalayer is not None
        assert self.actor_id is not None
        commit_emitted_activity(
            datalayer=cast(CaseOutboxPersistence, self.datalayer),
            actor_id=self.actor_id,
            case_id=self.case_id,
            activity_id=activity_id,
            activity_blob=activity_blob,
            semantic_type=FULL_CASE_INVITE_SEMANTIC_TYPE,
        )

    def _on_success(self, activity_id: str, activity_blob: str) -> None:
        self.logger.info(
            "Actor '%s' emitted the full-case Invite '%s' to '%s' for case"
            " '%s' (CM-11-010)",
            self.actor_id,
            activity_id,
            self.invitee_id,
            self.case_id,
        )
