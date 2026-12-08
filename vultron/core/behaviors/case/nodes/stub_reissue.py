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

"""The CASE_MANAGER's re-issue of a stub Invite the embargo change staled.

When the active embargo is activated, revised or terminated while a stub
Invite is outstanding, the CASE_MANAGER sends a replacement on the same
participant record, naming the Invite it supersedes in ``inReplyTo``
(CM-11-016).  Split out of ``invite_actor_emit.py`` (BTND-07-004), whose
``build_stub_invite`` every stub Invite shares.
"""

import json
from datetime import datetime
from typing import cast

from py_trees.common import Status

from vultron.config.actor import ActorConfig
from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.case.nodes.invite_actor_emit import (
    INVITE_SEMANTIC_TYPE,
    build_stub_invite,
)
from vultron.core.behaviors.case.stub_invite_lifetime import (
    RecordedStubInvite,
    current_preview_embargo_id,
    outstanding_stale_stubs,
)
from vultron.core.behaviors.delegated_authorship import delegated_authorship
from vultron.core.behaviors.embargo.decided_entries import (
    ComposesEmbargoDecisionCommits,
    EmbargoDecision,
    decide_embargo_act,
)
from vultron.core.behaviors.embargo.rsvp_stamp import invite_rsvp_deadline
from vultron.core.behaviors.embargo_entry_commits import PlannedEmbargoEntry
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.embargo_lifecycle import EmbargoLifecycle

#: Kind label of a replacement stub Invite's id, derived from the Invite it
#: replaces (CM-11-016).
REISSUED_INVITE_ID_KIND = "reissue-invite-actor-to-case"


class ReissueStubInvitesNode(
    ReceivedRequestInputMixin,
    ComposesEmbargoDecisionCommits,
    _EmitSingleActivityBase,
):
    """Re-issue every outstanding stub Invite the active embargo's change staled.

    Accepting a stub consents to the terms it carried, so when the active
    embargo is activated, revised or terminated while a stub is outstanding
    the CASE_MANAGER sends the invitee a replacement carrying the current terms
    and a new deadline, on the same participant record, naming in
    ``inReplyTo`` the Invite it supersedes (CM-11-044).  No ``Undo`` retracts
    the old one: an ``Accept`` of it is refused, naming the replacement, and a
    ``Reject`` of it is honoured.

    *Outstanding* means the invitee has not replied and its newest Invite has
    not expired; an expired stub is not re-issued (CM-11-015).  The node is
    level-triggered, comparing each stub's carried embargo with the one a stub
    sent now would carry, so it is safe after any step that may have changed the
    embargo and is a no-op after one that did not (a revision *proposal* changes
    no active embargo).  CASE_MANAGER only: place it inside the role gate.

    A replacement is an invitation to the embargo in force, as the first
    stub is: after its entry, the inert invitee's row for that embargo moves
    by PEC ``INVITE`` with the replacement's RSVP deadline, committed as the
    CASE_MANAGER's own ``Update(EmbargoConsent)`` entry and written by
    copying it (ADR-0124); with no embargo in force no row changes.

    Each replacement is built in the step, under an id derived from the
    stub it replaces; the node's work-list loop then queues and commits it
    (ADR-0119) and commits its invitee's row after it, in the act's own
    tree (BT-25-002), all in one transaction.  The tree runs this node in the same
    ``ActTransaction`` as the act that staled the stub (CLP-07-015,
    ADR-0146): a failure at any step keeps neither the act nor any
    replacement, queued Invite or row change, so nothing is left for a later
    run.

    Succeeds with nothing emitted when no stub is stale.  The case is read
    from ``/case_id`` (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(CASE_ID),
        }

    def __init__(
        self,
        actor_config: ActorConfig | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name)
        self.case_id = ""
        self._actor_config = actor_config
        self._reissued: list[tuple[RecordedStubInvite, str]] = []

    def initialise(self) -> None:
        super().initialise()
        self.case_id = act_value(self, CASE_ID, str)
        self._reissued = []

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        dl = cast(CaseOutboxPersistence, self.datalayer)
        stale_stubs = outstanding_stale_stubs(
            dl, case, self.actor_id, self._require_act_instant()
        )
        if not stale_stubs:
            return Status.SUCCESS
        # Only a re-issue needs the emit port: a change that leaves no stub
        # stale must not fail a tree that was composed without one.
        if (f := self._require_factory()) is not None:
            self.logger.error("%s", self.feedback_message)
            return f
        # A re-issued stub invites to the embargo it carries, the one in
        # force (CM-11-016); with none in force it invites to nothing.
        in_force = current_preview_embargo_id(case)
        self._plan_embargo_entries(
            self.case_id,
            [
                entry
                for stale in stale_stubs
                for entry in self._reissue(dl, stale, in_force)
            ],
        )
        return Status.SUCCESS

    def _replacement_id(self, stale: RecordedStubInvite) -> str:
        """The id of the replacement for *stale*, derived from it."""
        assert self.actor_id is not None
        return derived_activity_id(
            REISSUED_INVITE_ID_KIND,
            self.actor_id,
            self.case_id,
            stale.invite_id,
        )

    def _reissue(
        self,
        dl: CaseOutboxPersistence,
        stale: RecordedStubInvite,
        embargo_in_force: str | None,
    ) -> list[PlannedEmbargoEntry]:
        """Build the replacement for *stale*; the entries that send it.

        The replacement's id is derived from the Invite it replaces, so the
        same staled stub always gets the same replacement id (ID-04-004).
        The build stores it, inside the node's transaction: a refused commit
        must not leave a stored replacement that makes the stub look
        answered for (ADR-0146).  The loop queues it just before its entry
        commits (ADR-0119), then commits the invitee's row
        (:meth:`_invitee_row_decision`).
        """
        assert self.actor_id is not None
        assert self.trigger_activity_factory is not None
        activity_id, activity_blob = build_stub_invite(
            datalayer=dl,
            factory=self.trigger_activity_factory,
            actor_id=self.actor_id,
            case_id=self.case_id,
            invitee_id=stale.invitee_id,
            offered_roles=list(stale.roles) or None,
            # The replacement is made for whoever asked for the Invite it
            # replaces, and carries out what that Invite carried out: the
            # request, or the Invite before it in the thread.  On the wire it
            # names the Invite it supersedes (CM-11-044), so the request
            # stays reachable along the thread (CM-24-020).
            authorship=(
                delegated_authorship(
                    doing_actor_id=self.actor_id,
                    requesting_actor_id=stale.attributed_to,
                    request_id=stale.in_reply_to,
                )
                if stale.attributed_to is not None
                else None
            ),
            in_reply_to=stale.invite_id,
            actor_config=self._actor_config,
            activity_id=self._replacement_id(stale),
            at=self._require_act_instant(),
        )
        decision = self._invitee_row_decision(
            dl,
            stale.invitee_id,
            embargo_in_force,
            invite_rsvp_deadline(json.loads(activity_blob)),
        )
        self._reissued.append((stale, activity_id))
        return self._decision_entries(
            decision,
            cause_id=activity_id,
            # The row follows the replacement Invite (RF-08-005).
            in_reply_to=activity_id,
            act_commit=self._sent_just_before(
                self._sent_activity_entry(
                    case_id=self.case_id,
                    activity_id=activity_id,
                    activity_blob=activity_blob,
                    semantic_type=INVITE_SEMANTIC_TYPE,
                ),
                send=lambda: self._emit_through_seam(
                    activity_id, activity_blob
                ),
            ),
        )

    def _invitee_row_decision(
        self,
        dl: CaseOutboxPersistence,
        invitee_id: str,
        embargo_id: str | None,
        rsvp_deadline: datetime | None,
    ) -> EmbargoDecision:
        """The invitee's row change for the embargo in force, decided staged.

        A re-issued stub is an invitation to the embargo in force, as the
        first stub is: PEC ``INVITE`` on the inert invitee's row for that
        embargo, with the replacement's RSVP deadline (CM-11-016,
        CM-28-013).  An ``UNINVITED`` row (the invitee joined after the
        embargo was proposed) becomes ``INVITED``; an ``INVITED`` row keeps
        its state and takes the new deadline.  The row is committed as the
        CASE_MANAGER's own ``Update(EmbargoConsent)`` entry after the
        replacement's, naming it, its immediate cause (RF-08-005,
        CM-24-023), and written by copying (ADR-0124, CLP-07-013).  With no
        embargo in force (*embargo_id* ``None``, the re-issue after a
        termination) no row changes and none is committed.
        """
        case_id = self.case_id

        def _decide(staged: CasePersistence) -> None:
            if embargo_id is None:
                return
            EmbargoLifecycle(persistence=staged).record_embargo_invite(
                case_id=case_id,
                invitee_id=invitee_id,
                embargo_id=embargo_id,
                rsvp_deadline=rsvp_deadline,
            )

        return decide_embargo_act(dl, case_id, _decide)

    def _after_embargo_entries(self) -> Status:
        for stale, activity_id in self._reissued:
            self.logger.info(
                "Actor '%s' re-issued stub Invite '%s' to '%s' as '%s' after"
                " an embargo change on case '%s' (CM-11-016)",
                self.actor_id,
                stale.invite_id,
                stale.invitee_id,
                activity_id,
                self.case_id,
            )
        return Status.SUCCESS


__all__ = ["REISSUED_INVITE_ID_KIND", "ReissueStubInvitesNode"]
