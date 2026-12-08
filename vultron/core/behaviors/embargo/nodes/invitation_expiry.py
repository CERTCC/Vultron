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

"""The CASE_MANAGER's expiry of several embargo invitations at once.

Two acts expire every invitation of a set, one row at a time:

- the owner-close settle step (CM-23-014) expires every invitation still
  awaiting a reply, deadline or not
  (:class:`~vultron.core.behaviors.case.nodes.leave.settle.ExpirePendingInvitesOnCloseNode`);
- the overdue-invitation sweep (CM-28-015) expires every invitation whose
  RSVP deadline has passed (:class:`ExpireOverdueInvitesNode`), a clock
  decision of every received embargo tree and embargo trigger (CLP-10-025,
  ADR-0135).

Both share :class:`ExpireInvitationsNode`: for each invitation its
work-list loop runs the one expiry node,
:class:`~vultron.core.behaviors.embargo.nodes.expiry_commit.CommitAndApplyInviteExpiryNode`,
in the act's own tree (BT-25-001), so each expiry commits the CASE_MANAGER's
``Update(EmbargoConsent)`` carrying the ``TIMED_OUT`` row (CM-28-009), and
only then writes the row (CM-28-014, ADR-0124).  Replicas copy the row from
that entry, as they copy every consent-row change (CM-23-016).
"""

from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from typing import Any, ClassVar

import py_trees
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
from vultron.core.behaviors.blackboard_scope import (
    SeededKeysDecorator,
    restore_keys,
    snapshot_keys,
)
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.embargo.nodes.expiry_commit import (
    CommitAndApplyInviteExpiryNode,
    InvitationToExpire,
)
from vultron.core.behaviors.held_children import HoldsChildren
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.local_act_keys import LocalActKeys
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.nodes._helpers import _extract_id_from_field
from vultron.core.behaviors.work_list_loop import WorkListLoop
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.base import MessageSemantics
from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
from vultron.core.sync_helpers import recorded_entries_for_case
from vultron.errors import VultronRefusalError, VultronWiringError

_INVITE_EMISSION_SEMANTIC_TYPE = (
    MessageSemantics.INVITE_TO_EMBARGO_ON_CASE.value
)
"""Ledger entries that record an ``Invite(EmbargoEvent)``.

The CASE_MANAGER's relay (EP-09-002), its EMB-17-003 re-invite among them
(ADR-0152), names its one invitee in ``to`` and the embargo as its
``object``.
"""


def _snapshot_value(snapshot: dict[str, Any], key: str) -> object:
    """*key* in *snapshot*, under its wire or its trailing-underscore spelling."""
    value = snapshot.get(key)
    return value if value is not None else snapshot.get(f"{key}_")


def _is_invite_to(
    entry: CaseLedgerEntry, invitee_id: str, embargo_id: str
) -> bool:
    """Whether *entry* records an Invite to *embargo_id* sent to *invitee_id*."""
    if entry.semantic_type != _INVITE_EMISSION_SEMANTIC_TYPE:
        return False
    snapshot = entry.payload_snapshot
    recipients = _snapshot_value(snapshot, "to")
    if not isinstance(recipients, list) or len(recipients) != 1:
        return False
    if _extract_id_from_field(recipients[0]) != invitee_id:
        return False
    return (
        _extract_id_from_field(_snapshot_value(snapshot, "object"))
        == embargo_id
    )


def latest_invite_id(
    entries: list[CaseLedgerEntry], invitee_id: str, embargo_id: str
) -> str | None:
    """The id of the last recorded Invite to *embargo_id* sent to *invitee_id*.

    *entries* is the case's ledger, oldest first.  ``None`` when the ledger
    records no such Invite.
    """
    for entry in reversed(entries):
        if _is_invite_to(entry, invitee_id, embargo_id):
            return entry.log_object_id
    return None


#: The work list of invitations an :class:`ExpireInvitationsNode` expires.
INVITATIONS_TO_EXPIRE_KEY = "invitations_to_expire"

#: The invitation the loop hands its expiry step.
INVITATION_TO_EXPIRE_KEY = "invitation_to_expire"


class _SeedInvitationKeys(SeededKeysDecorator):
    """Seed the expiry step's act keys from the loop's current invitation.

    The step reads its case, invitee, embargo and cause from the act keys
    (BTND-01-008); the scope puts each back when the step's tick ends.
    """

    _KEYS = (CASE_ID, INVITEE_ID, EMBARGO_ID, CAUSE_ID)

    def _seeded_keys(self) -> Iterable[str]:
        return [key.name for key in self._KEYS]

    def published_act_keys(self) -> frozenset[ActKey]:
        """The act keys this scope writes for its child's tick (BT-25-011)."""
        return frozenset(self._KEYS)

    def _seed(self, storage: dict[str, Any]) -> None:
        item = storage.get(f"/{INVITATION_TO_EXPIRE_KEY}")
        if not isinstance(item, InvitationToExpire):
            raise VultronWiringError(
                f"{self.name}: work-list item is a {type(item).__name__},"
                " not an InvitationToExpire"
            )
        for key, value in item.act_keys().items():
            storage[key.path] = value


class _RefusedExpiryFails(py_trees.decorators.Decorator):
    """Fail one expiry whose step raised a refusal, so the loop goes on.

    The CASE_MANAGER expires its own invitations: a ``VultronRefusalError``
    raised while it does so refuses no sender's message, and left to escape
    it would refuse the whole act.  The expiry's transaction has already
    rolled back when the raise reaches here, so the failure writes nothing
    (best-effort, CM-28-015).  Any other raise is ours and leaves the tree.
    """

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        try:
            yield from super().tick()
        except VultronRefusalError as exc:
            self.decorated.stop(Status.INVALID)
            self.feedback_message = f"{type(exc).__name__}: {exc}"
            self.stop(Status.FAILURE)
            self.status = Status.FAILURE
            yield self

    def update(self) -> Status:
        self.feedback_message = self.decorated.feedback_message
        return self.decorated.status


class _ExpiryNotCommittedNode(py_trees.behaviour.Behaviour):
    """Log a refused expiry and let the loop go on (best-effort)."""

    def __init__(
        self,
        owner: ExpireInvitationsNode,
        expiry: py_trees.behaviour.Behaviour,
    ) -> None:
        super().__init__(name="ExpiryNotCommitted")
        self._owner = owner
        self._expiry = expiry

    def update(self) -> Status:
        # A refused expiry always names why: its ``_fail``, or the refusal.
        self._owner._note_not_expired(
            BTBridge.get_failure_reason(self._expiry)
        )
        return Status.SUCCESS


class ExpireInvitationsNode(
    HoldsChildren, DataLayerActionWithPorts, StateWriteCapable, ABC
):
    """Expire every embargo invitation a subclass selects, one row at a time.

    For each ``(participant, embargo_id)`` pair :meth:`_invitations` returns,
    the node's child, a work-list loop (BT-25-002), runs the one commit →
    effect node the late-Accept path runs
    (:class:`~vultron.core.behaviors.embargo.nodes.expiry_commit.CommitAndApplyInviteExpiryNode`),
    so the transition logic is one copy, in the act's own tree (BT-25-001).
    A set with no invitation commits nothing.  Not gated: the caller places
    the node behind the CASE_MANAGER role gate (CM-28-016, BT-17-001).

    The CASE_MANAGER's ``Update(EmbargoConsent)`` carrying the ``TIMED_OUT``
    row derives its id from the Invite the ledger last recorded for that
    invitee and embargo (CM-28-009).

    **An expiry is best-effort.**  Each expiry commits before it writes the
    consent row, in its own transaction (a savepoint in the act's,
    ADR-0146), so a refused commit writes nothing and the case file holds
    no change the ledger lacks (CLP-07-013).  A refusal is logged as a
    WARNING and the next invitation is tried, and the node still succeeds;
    so is a ``VultronRefusalError`` one expiry raises (``_RefusedExpiryFails``).
    An internal error is not a refusal and is raised (ADR-0095, #4113).

    The case is read from ``/case_id`` (BTND-01-008).
    """

    #: The requirement whose expiries the subclass commits, for the log.
    _SPEC: ClassVar[str]

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        expiry = CommitAndApplyInviteExpiryNode(name="CommitAndApplyExpiry")
        loop = WorkListLoop(
            LocalActKeys(
                py_trees.composites.Selector(
                    name="ExpireOneInvitation",
                    memory=False,
                    children=[
                        attempt := _RefusedExpiryFails(
                            name="RefusedExpiryFails",
                            child=_SeedInvitationKeys(
                                name="ExpiryKeys", child=expiry
                            ),
                        ),
                        _ExpiryNotCommittedNode(self, attempt),
                    ],
                )
            ),
            work_list_key=INVITATIONS_TO_EXPIRE_KEY,
            item_key=INVITATION_TO_EXPIRE_KEY,
            name="ExpireEachInvitation",
        )
        loop.parent = self
        self.children = [loop]
        self._planned = 0
        self._not_expired = 0

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID)

    def initialise(self) -> None:
        super().initialise()
        self._case_id: str = act_value(self, CASE_ID, str)
        self._planned = 0
        self._not_expired = 0

    @abstractmethod
    def _invitations(
        self, lifecycle: EmbargoLifecycle
    ) -> list[tuple[CaseParticipant, str]]:
        """The ``(participant, embargo_id)`` pairs to expire, in order."""

    @abstractmethod
    def _what(self) -> str:
        """What the selected invitations are, for the log ("pending", …)."""

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        _, failure = self._require_case(self._case_id)
        if failure is not None:
            return failure  # Regime 1: case must exist (ADR-0087)

        selected = self._invitations(
            EmbargoLifecycle(persistence=self.datalayer)
        )
        entries = (
            recorded_entries_for_case(case_id=self._case_id, dl=self.datalayer)
            if selected
            else []
        )
        work_list = [
            item
            for participant, embargo_id in selected
            if (item := self._to_expire(entries, participant, embargo_id))
        ]
        self._planned = len(selected)
        py_trees.blackboard.Blackboard.storage[
            f"/{INVITATIONS_TO_EXPIRE_KEY}"
        ] = work_list
        return Status.SUCCESS

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        storage = py_trees.blackboard.Blackboard.storage
        saved = snapshot_keys(storage, [INVITATIONS_TO_EXPIRE_KEY])
        try:
            if self.status != Status.RUNNING:
                self.initialise()
            status = self.update()
            if status == Status.SUCCESS:
                for loop in self.children:
                    yield from loop.tick()
                    status = loop.status
                self._report(len(storage[f"/{INVITATIONS_TO_EXPIRE_KEY}"]))
        finally:
            restore_keys(storage, saved)
        self.stop(status)
        self.status = status
        yield self

    def _report(self, tried: int) -> None:
        if not self._planned:
            self.feedback_message = (
                f"no {self._what()} embargo Invite on case '{self._case_id}'"
            )
            self.logger.debug("%s: %s", self.name, self.feedback_message)
            return
        self.feedback_message = (
            f"expired {tried - self._not_expired} of {self._planned}"
            f" {self._what()} embargo Invite(s) on case '{self._case_id}'"
            f" ({self._SPEC})"
        )
        self.logger.info("%s: %s", self.name, self.feedback_message)

    def _note_not_expired(self, reason: str | None) -> None:
        """Count and log an expiry the ledger did not commit (best-effort)."""
        self._not_expired += 1
        item = py_trees.blackboard.Blackboard.storage.get(
            f"/{INVITATION_TO_EXPIRE_KEY}"
        )
        assert isinstance(item, InvitationToExpire)
        self.logger.warning(
            "%s: could not expire the Invite to embargo '%s' for '%s' on"
            " case '%s' (best-effort): %s",
            self.name,
            item.embargo_id,
            item.invitee_id,
            self._case_id,
            reason,
        )

    def _to_expire(
        self,
        entries: list[CaseLedgerEntry],
        participant: CaseParticipant,
        embargo_id: str,
    ) -> InvitationToExpire | None:
        """The invitation to expire; ``None`` when it cannot be expired."""
        invitee_id = participant.attributed_to
        if invitee_id is None:
            self.logger.warning(
                "%s: participant '%s' on case '%s' names no actor, so its"
                " Invite to embargo '%s' cannot be expired (%s)",
                self.name,
                participant.id_,
                self._case_id,
                embargo_id,
                self._SPEC,
            )
            return None
        invite_id = latest_invite_id(entries, invitee_id, embargo_id)
        if invite_id is None:
            self.logger.warning(
                "%s: the ledger of case '%s' records no Invite to embargo"
                " '%s' for '%s'; expiring the INVITED row without naming"
                " the Invite (%s)",
                self.name,
                self._case_id,
                embargo_id,
                invitee_id,
                self._SPEC,
            )
        return InvitationToExpire(
            case_id=self._case_id,
            invitee_id=invitee_id,
            invite_id=invite_id,
            embargo_id=embargo_id,
        )


class ExpireOverdueInvitesNode(ExpireInvitationsNode):
    """Expire every invitation on the case whose RSVP deadline has passed.

    The CM-28-015 sweep, a clock decision (CLP-10-025): the CASE_MANAGER runs
    it after the door guards of every received embargo activity, before the
    activity's precondition guards, and ahead of every embargo trigger's own
    tree, so the case owner learns of each timeout through the expiry
    entry's fan-out before it decides on an embargo (MSM-07-026).  It
    decides from the act's instant, read from the tree run when it ticks
    (ADR-0176), and the case file; the activity only prompts it.

    The invitations are
    :meth:`~vultron.core.services.embargo_lifecycle.EmbargoLifecycle.overdue_invitations`:
    ``INVITED`` rows on an open proposal or the embargo in force whose
    deadline is at or before that instant.  A row on a replaced, rejected,
    cancelled or ended embargo is frozen and is not swept (ADR-0122); a row
    already ``TIMED_OUT`` is not ``INVITED``, so a repeat sweep commits
    nothing.
    """

    _SPEC: ClassVar[str] = "CM-28-015"

    def _invitations(
        self, lifecycle: EmbargoLifecycle
    ) -> list[tuple[CaseParticipant, str]]:
        return lifecycle.overdue_invitations(
            self._case_id, self._require_act_instant()
        )

    def _what(self) -> str:
        return "overdue"


__all__ = [
    "INVITATIONS_TO_EXPIRE_KEY",
    "INVITATION_TO_EXPIRE_KEY",
    "ExpireInvitationsNode",
    "InvitationToExpire",
    "ExpireOverdueInvitesNode",
    "latest_invite_id",
]
