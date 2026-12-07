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

"""Reject-effect node for the stub Invite (CM-11-007, CM-11-009, ADR-0114).

Split from :mod:`~vultron.core.behaviors.case.nodes.invite_inert_participant`
to keep each leaf module under the BTND-07-004 line limit.  The Reject closes
the invitee's inert record.  The invitee's Reject message is already the ledger
entry for the ``DECLINED`` consent row, which a replica applies through the
same function (:func:`~vultron.core.participants.stub_reply.apply_stub_reject`);
the closing status (RM ``CLOSED``, a vendor's VF ``Vf``) is a
CASE_MANAGER-written object, so it has its own entry.

The closing write is ``close_rejecting_invitee`` (in
:mod:`~vultron.core.behaviors.case.invite_actor_to_case_received_tree`),
whose writers are
children of the act's tree (BT-25-001); the record and consent effects
follow it in :class:`ApplyInviteRejectToParticipantNode`.
"""

import logging
from datetime import datetime
from typing import cast

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, INVITEE_ID
from vultron.core.behaviors.case.participant_ledger import (
    commit_participant_status_added,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.participants.stub_reply import (
    apply_stub_reject,
    reply_published,
)
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronLedgerCommitRefusedError,
    VultronValidationError,
)

logger = logging.getLogger(__name__)


def _commit_latest_status(
    node: DataLayerActionWithPorts,
    participant: CaseParticipant,
    *,
    case_id: str,
    actor_id: str | None,
    in_reply_to: str,
    at: datetime,
) -> Status | None:
    """Commit the participant's newest status as its own entry; None on success.

    Every state change the CASE_MANAGER makes emits an entry (ADR-0114), so the
    status the writer just appended is ledgered from the very object it stored.
    It names *in_reply_to*, the received Reject that caused it (ADR-0204,
    CM-24-023).
    """
    assert node.datalayer is not None
    assert actor_id is not None
    try:
        commit_participant_status_added(
            datalayer=cast(CaseOutboxPersistence, node.datalayer),
            actor_id=actor_id,
            case_id=case_id,
            participant=participant,
            status=participant.participant_statuses[-1],
            trigger_activity=node._require_trigger_activity_port(),
            in_reply_to=in_reply_to,
            at=at,
        )
    except VultronLedgerCommitRefusedError as exc:
        node.feedback_message = f"{node.name}: {exc}"
        node.logger.exception("%s", node.feedback_message)
        return Status.FAILURE
    return None


class _InviteRejectReader(DataLayerActionWithPorts):
    """Reads the Reject, its case and its invitee from the tree's keys."""

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, INVITEE_ID),
        "activity": PortInformation(data_type=object, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **act_key_remappings(CASE_ID, INVITEE_ID),
            "activity": "/activity",
        }

    def initialise(self) -> None:
        super().initialise()
        self._case_id: str = act_value(self, CASE_ID, str)
        self._invitee_id: str = act_value(self, INVITEE_ID, str)
        self.activity = self.get_input("activity")

    def _invitee_record(self) -> CaseParticipant | None:
        assert self.datalayer is not None
        participant = self.datalayer.read(
            f"{self._case_id}/participants/{self._invitee_id.split('/')[-1]}"
        )
        return (
            participant if isinstance(participant, CaseParticipant) else None
        )


class CheckInviteRejectNode(_InviteRejectReader):
    """Refuse a Reject the closing writes cannot follow, before any write.

    FAILURE when the Reject carries no usable ``published`` (CLP-15-008),
    or when the invitee has no record in the case (CM-11-018).
    """

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        try:
            reply_published(self.activity)
        except VultronValidationError as exc:
            self.feedback_message = f"{self.name}: {exc} (CLP-15-008)"
            self.logger.exception("%s", self.feedback_message)
            return Status.FAILURE
        if self._invitee_record() is None:
            self.feedback_message = (
                f"no invited participant record for '{self._invitee_id}'"
                f" in case '{self._case_id}'"
                f" — Reject refused (CM-11-018)"
            )
            self.logger.warning(
                "%s: no invited participant record for invitee '%s'"
                " in case '%s' — refusing Reject(Invite) (CM-11-018)",
                self.name,
                self._invitee_id,
                self._case_id,
            )
            return Status.FAILURE
        return Status.SUCCESS


class InviteeIsVendorNode(_InviteRejectReader):
    """Condition: the invitee's record holds the VENDOR role (CM-11-009)."""

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        participant = self._invitee_record()
        if participant is not None and CVDRole.VENDOR in participant.roles:
            return Status.SUCCESS
        return Status.FAILURE


class ApplyInviteRejectToParticipantNode(
    DataLayerActionWithPorts, StateWriteCapable
):
    """Record the invitee's closing status and decline its consent on Reject.

    Runs after ``close_rejecting_invitee`` has moved the inert record to
    RM ``CLOSED`` (and VF ``Vf`` for a VENDOR, CM-11-007, CM-11-009), and
    leaves the record in place as history.  It commits that closing status
    as its own entry (ADR-0114) and applies PEC ``DECLINED`` when the case
    has an active embargo.
    """

    def __init__(
        self, case_id: str, invitee_id: str, name: str | None = None
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.case_id = case_id
        self.invitee_id = invitee_id

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"activity": "/activity"}

    def initialise(self) -> None:
        super().initialise()
        self.activity = self.get_input("activity")

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None

        try:
            published = reply_published(self.activity)
        except VultronValidationError as exc:
            self.feedback_message = f"{self.name}: {exc} (CLP-15-008)"
            self.logger.exception("%s", self.feedback_message)
            return Status.FAILURE

        # Re-read the participant the closing write saved, to commit its
        # newest status and apply PEC DECLINED.
        participant_id = (
            f"{self.case_id}/participants/{self.invitee_id.split('/')[-1]}"
        )
        participant = self.datalayer.read(participant_id)
        if not isinstance(participant, CaseParticipant):
            self.logger.error(
                "%s: participant '%s' vanished after RM close write",
                self.name,
                participant_id,
            )
            return Status.FAILURE

        # The closing status (RM CLOSED, a vendor's Vf) is a state change, so
        # it has its own entry.
        if (
            failure := _commit_latest_status(
                self,
                participant,
                case_id=self.case_id,
                actor_id=self.actor_id,
                in_reply_to=self.activity.activity_id,
                at=self._require_act_instant(),
            )
        ) is not None:
            return failure

        # The consent write is the Reject's own effect: the same function a
        # replica runs from the Reject's entry, with the Reject's ``published``
        # as the record's time (ADR-0114).
        case = self.datalayer.read_case(self.case_id)
        declined = (
            apply_stub_reject(case, participant, published)
            if case is not None
            else None
        )
        if declined is not None:
            self.datalayer.save(declined)
            self.logger.info(
                "%s: applied PEC DECLINED for invitee '%s' (active embargo,"
                " CM-11-007)",
                self.name,
                self.invitee_id,
            )

        self.logger.info(
            "%s: reject-invite effects applied for invitee '%s' in case '%s'"
            " (RM.CLOSED, CM-11-007)",
            self.name,
            self.invitee_id,
            self.case_id,
        )
        return Status.SUCCESS


__all__ = [
    "ApplyInviteRejectToParticipantNode",
    "CheckInviteRejectNode",
    "InviteeIsVendorNode",
]
