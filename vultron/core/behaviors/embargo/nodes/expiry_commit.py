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

"""The CASE_MANAGER's expiry decision: commit, then apply.

A decision the CASE_MANAGER takes about one invitee's consent row from the
clock (CLP-07-013, ADR-0124): an RSVP deadline passed with no answer
(CM-28-009), recorded as the change it makes, a factory-built
``Update(EmbargoConsent)`` carrying the ``TIMED_OUT`` row in full; no other
entry records the decision, and nothing is attributed to the invitee, who
sent nothing (ADR-0140, ADR-0152).  An honoured late ``Accept`` is no such
decision: it is recorded as an on-time ``Accept`` is (EMB-17-002).

The node decides the row first, trial-applies it, commits the ``Update`` from its
sealed blob, and only then writes the row through the one apply function.  A
commit the ledger refuses leaves the row as it was, and the node fails (it
does not raise); an internal error, including a missing consent row, raises
(CLP-10-025, ADR-0095).  The commit is the node's child, a work-list loop
over the commit subtree, so it runs in the act's own tree (BT-25-001).  A
replica copies the row from the ``Update`` entry through the consent slot,
as it copies every other consent-row change (CM-23-016).  The trees place
the node behind the CASE_MANAGER role gate (CM-28-016, BT-17-001).
"""

from dataclasses import dataclass
from typing import ClassVar, cast

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    CAUSE_ID,
    EMBARGO_ID,
    INVITEE_ID,
    ActKey,
)
from vultron.core.behaviors.embargo.copy_commit import (
    consent_row_entry,
    read_embargo_case_file,
)
from vultron.core.behaviors.embargo_entry_commits import (
    ComposesEmbargoEntryCommits,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models.embargo_apply import ConsentRowChange
from vultron.core.models.embargo_consent_move import consent_row_move
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.states.participant_embargo_consent import PEC_Trigger
from vultron.errors import VultronEntryRefusedError


@dataclass(frozen=True)
class InvitationToExpire:
    """One invitation whose expiry :class:`CommitAndApplyInviteExpiryNode` commits.

    *invite_id* is the expired Invite, ``None`` when the ledger records none.
    """

    case_id: str
    invitee_id: str
    invite_id: str | None
    embargo_id: str

    def act_keys(self) -> dict[ActKey, str]:
        """The act keys the expiry node reads, each with its value.

        The cause is the expired Invite, or the case when the ledger names
        none; it seeds the ``Update``'s derived id (ID-04-004).
        """
        return {
            CASE_ID: self.case_id,
            INVITEE_ID: self.invitee_id,
            EMBARGO_ID: self.embargo_id,
            CAUSE_ID: self.invite_id or self.case_id,
        }


class _CommitConsentRowDecisionNode(
    ComposesEmbargoEntryCommits, StateWriteCapable
):
    """Commit the CASE_MANAGER's ``Update(EmbargoConsent)`` for a decision, then apply.

    1. **Decide** the row :attr:`_TRIGGER` leaves
       (:func:`~vultron.core.models.embargo_consent_move.consent_row_move`);
       a row the trigger does not move changes nothing and commits nothing.
    2. **Trial, commit, apply** through
       :class:`~vultron.core.behaviors.embargo_entry_commits.ComposesEmbargoEntryCommits`:
       the CASE_MANAGER's ``Update(EmbargoConsent)`` carrying the row in full,
       built through the trigger-activity port and committed from its sealed
       blob by the node's child (BT-25-002), and only then is the row
       written.

    The case, the invitee and the embargo are read from ``/case_id``,
    ``/invitee_id`` and ``/embargo_id``, and what the decision is about (the
    Invite answered, or the case when it cannot be named) from
    ``/cause_id`` (BTND-01-008); with :attr:`_CAUSE` the last seeds the
    ``Update``'s derived id, so a re-run after a failure commits the same
    entry (ID-04-004).  When the cause is the expired Invite, the ``Update``
    names it in ``inReplyTo``: the row continues that invitation's thread
    (RF-08-005).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, INVITEE_ID, EMBARGO_ID, CAUSE_ID),
    }

    #: Names the occasion in the ``Update``'s derived id.
    _CAUSE: ClassVar[str]
    #: The consent trigger the decision applies to the invitee's row.
    _TRIGGER: ClassVar[PEC_Trigger]
    #: True when an actor with no participant record is a failure, not a
    #: no-op.
    _REQUIRES_PARTICIPANT: ClassVar[bool] = False

    def __init__(self, *, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._change: ConsentRowChange | None = None

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, INVITEE_ID, EMBARGO_ID, CAUSE_ID)

    def initialise(self) -> None:
        super().initialise()
        self._case_id: str = act_value(self, CASE_ID, str)
        self._invitee_id: str = act_value(self, INVITEE_ID, str)
        self._embargo_id: str = act_value(self, EMBARGO_ID, str)
        self._cause_object_id: str = act_value(self, CAUSE_ID, str)
        # The cause is the expired Invite, or the case when the ledger names
        # none; only an Invite is an act the row can follow.
        self._expired_invite_id: str | None = (
            None
            if self._cause_object_id == self._case_id
            else self._cause_object_id
        )

    def _fail(self, message: str) -> Status:
        self.feedback_message = message
        self.logger.warning("%s: %s", self.name, self.feedback_message)
        return Status.FAILURE

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        dl = cast(CaseOutboxPersistence, self.datalayer)
        # Every caller read this case first (the path door, or the expiry
        # step's own case read): a miss is our own fault and leaves the tree
        # as an internal error (#6922).
        before = read_embargo_case_file(dl, self._case_id)
        if self._REQUIRES_PARTICIPANT and (
            self._invitee_id not in before.participants
        ):
            return self._fail(
                f"case '{self._case_id}' holds no participant record for"
                f" '{self._invitee_id}'"
            )
        # A participant missing the row for a register entry is a broken
        # invariant (ADR-0122): ``consent_row_move`` raises, and the raise
        # ends the tree as an internal error, never a refusal (CLP-10-060).
        change = consent_row_move(
            before, self._invitee_id, self._embargo_id, self._TRIGGER
        )
        if change is None:
            self.feedback_message = (
                f"'{self._invitee_id}''s row for embargo '{self._embargo_id}'"
                f" on case '{self._case_id}' does not move by"
                f" {self._TRIGGER}; nothing to commit"
            )
            self.logger.debug("%s: %s", self.name, self.feedback_message)
            return Status.SUCCESS
        planned = consent_row_entry(
            trigger_activity=self._require_trigger_activity_port(),
            actor_id=cast(str, self.actor_id),
            case_id=self._case_id,
            change=change,
            cause_id=f"{self._CAUSE}:{self._cause_object_id}",
            # The row continues the expired invitation's thread, so it names
            # that Invite; none when the caller cannot name it (RF-08-005).
            in_reply_to=self._expired_invite_id,
            at=self._require_act_instant(),
        )
        try:
            self._plan_embargo_entries(self._case_id, [planned])
        except VultronEntryRefusedError as exc:
            return self._fail(str(exc))
        self._change = change
        return Status.SUCCESS

    def _on_commit_refused(self, reason: str) -> Status:
        # The ledger refused the entry: the row is unwritten, and the
        # decision fails as a guard would, so a clock-decision stage logs it
        # and goes on (CLP-10-025).
        return self._fail(f"the entry did not commit: {reason}")

    def _after_embargo_entries(self) -> Status:
        change = cast(ConsentRowChange, self._change)
        self.feedback_message = (
            f"committed the {change.row.state} row of '{self._invitee_id}'"
            f" for embargo '{self._embargo_id}' on case '{self._case_id}'"
            f" ({self._CAUSE}), then applied it (ADR-0124)"
        )
        self.logger.info("%s: %s", self.name, self.feedback_message)
        return Status.SUCCESS


class CommitAndApplyInviteExpiryNode(_CommitConsentRowDecisionNode):
    """Commit an expired invitation's ``TIMED_OUT`` row, then apply it.

    The commit → effect half of the CM-28-009 expiry: the CASE_MANAGER's
    ``Update(EmbargoConsent)`` carrying the invitee's ``TIMED_OUT`` row
    (CM-28-014), distinct from the invitee's own ``Reject``, and only then
    ``INVITED → TIMED_OUT`` is written.  Only the row for *embargo_id*
    moves: the deadline belongs to that invitation (CM-28-001).  A row no
    longer ``INVITED`` commits nothing.
    """

    _CAUSE = "invite-expired"
    _TRIGGER = PEC_Trigger.TIME_OUT


__all__ = [
    "CommitAndApplyInviteExpiryNode",
    "InvitationToExpire",
]
