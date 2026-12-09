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

"""Invite-time inert-participant creation and reply-effect nodes (AC-1, AC-2, AC-3).

Nodes in this module handle the three lifecycle steps that ADR-0213 gives
the stub-Invite workflow:

- :class:`_SeatInertInviteeBase` — at invite-send time, records
  the invitee at RM ``RECEIVED``, VF ``vf`` (VENDOR), and PEC ``INVITED``
  (when an embargo is in force).  Sets ``joined=False`` so the participant is
  inert and does not receive case content until it accepts (CM-11-006).
  Creating the record is the CASE_MANAGER's own act, with no wire message of
  its own, so it commits its own ``add_case_participant_to_case`` entry carrying the
  record as stored; replicas store it as received (ADR-0114, CM-31-012).  The
  status a later node adds (VF ``Vf``, an RM closure) has its own entry; the
  invitee's Accept and Reject messages are the entries for their consent and
  ``joined`` effects.

- :class:`AdvanceInviteeVFToVendorAwareNode` — after ``Accept`` or ``Reject``
  of the stub Invite, records vendor awareness (VF ``Vf``) on a VENDOR
  invitee's participant record (CM-11-009).  A no-op for non-VENDOR roles.

- :mod:`~vultron.core.behaviors.case.nodes.invite_reject_participant`
  — on ``Reject``, the nodes that move the inert participant to RM
  ``CLOSED``, set VF ``Vf`` (VENDOR), and apply PEC ``DECLINED`` when an
  active embargo is in force (CM-11-007, CM-11-009); in its own module
  (BTND-07-004).
"""

import logging
from typing import cast

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, INVITEE_ID
from vultron.core.behaviors.case.nodes.invitee_vf_advance import (
    INVITEE_VF_STATUS_SUBJECTS_KEY,
    _DecideInviteeVFAdvanceNode,
    _PublishInviteeVFStatusNode,
)
from vultron.core.behaviors.case.nodes.participant.common import (
    _create_and_attach_participant,
)
from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.behaviors.case.nodes.participant.status_subjects import (
    STATUS_SUBJECT_KEY,
    for_each_status_subject,
)
from vultron.core.behaviors.case.participant_ledger import (
    FailsOnRefusedCommit,
    case_participant_added_entry,
)
from vultron.core.behaviors.case.stub_invite_lifetime import invitee_record
from vultron.core.behaviors.helpers import LatchedId
from vultron.core.behaviors.named_subtree import NamedSubtree
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.commit_tree import ComposesLedgerCommit
from vultron.core.models._helpers import authored_times
from vultron.core.models.activity_ids import derived_object_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension, VfDimension
from vultron.core.models.participant_status import (
    ParticipantStatus,
    carried_tracking_ids,
)
from vultron.core.models.report_statements import ReportStatements
from vultron.core.states.cs import CS_vf
from vultron.core.states.participant_embargo_consent import PEC_Trigger
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole, validate_roles
from vultron.errors import VultronValidationError

logger = logging.getLogger(__name__)


#: Kind label of a seated invitee's participant-record id: the record's id is
#: ``derived_object_id(INVITEE_PARTICIPANT_KIND, case_id, invitee_id)``.
INVITEE_PARTICIPANT_KIND = "invitee-participant"


def validated_invitee_roles(raw: list | tuple | None) -> list[CVDRole]:
    """*raw* as CVD roles, or empty when it is empty or names no valid role.

    Empty makes the seating refuse (CM-11-049, CM-11-050); it never defaults to VENDOR.
    """
    if not raw:
        return []
    if all(isinstance(r, CVDRole) for r in raw):
        return list(raw)
    try:
        return validate_roles(list(raw))
    except VultronValidationError:
        return []


class _SeatInertInviteeBase(
    FailsOnRefusedCommit,
    ReceivedRequestInputMixin,
    ComposesLedgerCommit,
    StateWriteCapable,
):
    """Create the invitee's inert participant record at invite-send time.

    ADR-0213 / CM-11-006: the CASE_MANAGER records the invitee the moment it
    sends the stub Invite, before the invitee has had a chance to reply.  The
    record is *inert* (``joined=False``) so it does not receive case content
    through the active-participant filter (CM-10-004).

    The initial status is RM ``RECEIVED``, VF ``vf`` (vendor not yet aware)
    for VENDOR invitees, an ``UNINVITED`` consent row for every embargo
    register entry, and ``INVITED`` on the row for the active embargo when the
    case carries one (ADR-0122).  These are the exact values the
    CASE_MANAGER's acceptance of the future stub-Invite reply will start from
    (CM-11-009, CM-11-007).

    PRM-06-001: only a single status is written (the birth status at
    RM ``RECEIVED``).

    The record is built and attached through the shared
    ``_create_and_attach_participant`` helper (BTND-05-003); this node
    supplies only the seating policy (roles, birth status, consent row).
    Its ``Add(CaseParticipant)`` names the act the seating follows in
    ``inReplyTo`` (RF-08-005, CM-24-023): the received act (the Owner's
    Invite, or the Owner's Accept of a recorded Offer), or on the
    CASE_MANAGER's own direct-invite trigger the act that started the run.
    The commit is the node's child (:class:`ComposesLedgerCommit`,
    BT-25-001): a refused commit takes the seated record back and is the
    node's ``FAILURE``, and an internal error in it is the act's.
    An invitee that already has a record is decided before anything is
    built (:meth:`_existing_record_outcome`): a re-invite keeps the same
    record (CM-11-015), so the node never resets or re-seats it.

    A subclass names the invitee (:meth:`_invitee`) and its roles
    (:meth:`_resolve_roles`): the roles the Case Owner's Invite named
    (:class:`~vultron.core.behaviors.case.nodes.owner_invite_stub.SeatOwnerInvitedInviteeNode`),
    or those of the recorded Offer the Case Owner accepted.
    """

    case_id: LatchedId = LatchedId()
    """The case the invitee is seated in; raises when read before latched."""

    def __init__(self, case_id: str | None, name: str | None = None) -> None:
        """Build the seating node.

        Args:
            case_id: The case the invitee is seated in.  ``None`` when a
                subclass reads it from the act in ``initialise()``
                (BTND-01-008).  Never blank.
            name: Optional node name.

        Raises:
            VultronWiringError: *case_id* is blank.
        """
        super().__init__(name=name or self.__class__.__name__)
        self.case_id = case_id
        self._seated: CaseParticipant | None = None

    def _invitee(self) -> str:
        """The actor whose inert record the node seats."""
        raise NotImplementedError

    def _participant_id(self) -> str:
        """The id of the inert record the node seats for its invitee.

        Derived from the case and the whole invitee id, which stay opaque
        (MV-05-002): two invitees whose ids share a last path segment get two
        records, and a re-run of the seat names the record its first run
        wrote (ID-04-004).  Readers find the record through
        ``actor_participant_index``, never by rebuilding this id (CM-19-003).
        """
        return derived_object_id(
            INVITEE_PARTICIPANT_KIND, self.case_id, self._invitee()
        )

    def _resolve_roles(self) -> list[CVDRole]:
        """The roles the record is seated with; empty refuses (CM-11-049)."""
        raise NotImplementedError

    def _report_statements(self) -> ReportStatements | None:
        """What the original report states about the invitee, if carried.

        The record is seated with its products and the reporter's statuses
        of them (ADR-0220).  ``None`` by default: only the Case Owner's own
        Invite carries them.
        """
        return None

    def _build_initial_status(
        self, roles: list[CVDRole], case_id: str
    ) -> ParticipantStatus:
        """Return a single birth status at RM.RECEIVED (PRM-06-001)."""
        vf: VfDimension | None = None
        if CVDRole.VENDOR in roles:
            vf = VfDimension(state=CS_vf.vf)
        return ParticipantStatus(
            context=case_id,
            attributed_to=self._invitee(),
            rm=RmDimension(state=RM.RECEIVED),
            vf=vf,
            cvd_role=roles,
            # A birth status follows none, so it starts with no tracking IDs;
            # the one rule says so for every writer (CM-35-004).
            tracking_ids=carried_tracking_ids(None),
            **authored_times(self._require_act_instant()),
        )

    def _existing_record_outcome(
        self, case: VulnerabilityCase
    ) -> Status | None:
        """Decide the outcome when the invitee already has a record.

        Runs before the role check, so a re-run without roles still succeeds
        on a record that is already there.  Returns ``None`` when the invitee
        has no record and must be seated.

        A record at ``RM.CLOSED`` is terminal, joined or not, and refused
        (FAILURE, CM-11-015, ADR-0085), as the CASE_MANAGER's admission
        guards refuse it (``not_invitable_refusal``).  Any other record is
        kept: a joined one is never
        re-seated, and a re-invite keeps the same inert record (CM-11-015).
        Both are left unchanged.
        """
        assert self.datalayer is not None
        existing = invitee_record(self.datalayer, case, self._invitee())
        if existing is None:
            return None
        if existing.rm_closed:
            self.feedback_message = (
                f"{self.name}: invitee '{self._invitee()}' is at RM.CLOSED in"
                f" case '{self.case_id}' — no rejoin (CM-11-015)"
            )
            self.logger.warning("%s", self.feedback_message)
            return Status.FAILURE
        self.logger.info(
            "%s: invitee '%s' already has %s record '%s' in case '%s'"
            " — kept unchanged",
            self.name,
            self._invitee(),
            "a joined" if existing.joined else "an inert",
            existing.id_,
            self.case_id,
        )
        return Status.SUCCESS

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure

        if (done := self._existing_record_outcome(case)) is not None:
            return done

        invitee_id = self._invitee()

        roles = self._resolve_roles()
        if not roles:
            self.feedback_message = (
                f"{self.name}: no roles resolved for invitee '{invitee_id}'"
                f" — inviter must specify the invitee's roles (CM-11-019)"
            )
            self.logger.error(
                "%s: no roles resolved for invitee '%s' in case '%s'"
                " — refusing inert-participant creation (CM-11-049)",
                self.name,
                invitee_id,
                self.case_id,
            )
            return Status.FAILURE
        status = self._build_initial_status(roles, self.case_id)
        participant_id = self._participant_id()
        statements = self._report_statements()
        participant = CaseParticipant(
            id_=participant_id,
            attributed_to=invitee_id,
            context=self.case_id,
            case_roles=roles,
            participant_statuses=[status],
            joined=False,
            # ADR-0220: born with the report's statements about it, so the
            # entry that carries the record carries them (CLP-07-021).
            products=(list(statements.invitee_products) if statements else []),
            product_statuses=(
                list(statements.reporter_statuses) if statements else []
            ),
            **authored_times(self._require_act_instant()),
        )

        # The record gets an UNINVITED row for every register entry (ADR-0122)
        # before it is first stored, then INVITE on the embargo in force
        # (CM-11-006).
        participant.write_uninvited_rows(case.register_embargo_ids)
        active_embargo_id = case.active_embargo_id
        if active_embargo_id and participant.apply_pec_transition_if_legal(
            active_embargo_id,
            PEC_Trigger.INVITE,
            entry_status=case.embargo_register_status(active_embargo_id),
        ):
            self.logger.info(
                "%s: set PEC INVITED for invitee '%s' (active embargo '%s',"
                " CM-11-006)",
                self.name,
                invitee_id,
                active_embargo_id,
            )

        updated_case = _create_and_attach_participant(
            self.datalayer,
            participant,
            case_id=self.case_id,
            actor_id_for_index=invitee_id,
            logger=self.logger,
        )
        if updated_case is None:
            self.feedback_message = (
                f"{self.name}: case '{self.case_id}' vanished"
            )
            return Status.FAILURE
        self.datalayer.save(updated_case)

        # Creating the record is the CASE_MANAGER's own act, with no wire
        # message of its own, so it has its own entry (ADR-0114): the record as
        # stored, ids and times as minted here.
        stored = self.datalayer.read(participant_id)
        if not isinstance(stored, CaseParticipant):
            self.feedback_message = (
                f"{self.name}: record '{participant_id}' not stored"
            )
            return Status.FAILURE
        self._publish_entry(
            case_participant_added_entry(
                actor_id=cast(str, self.actor_id),
                case_id=self.case_id,
                participant=stored,
                trigger_activity=self._require_trigger_activity_port(),
                in_reply_to=self._followed_act_id(),
                at=self._require_act_instant(),
            )
        )
        self._seated = stored
        return Status.SUCCESS

    def _after_commit(self) -> Status:
        seated = self._seated
        assert seated is not None
        self.logger.info(
            "%s: seated inert participant '%s' for invitee '%s' in case '%s'"
            " (RM.RECEIVED, joined=False, CM-11-026), with %d product(s) and"
            " %d reporter status(es) from the original report (ADR-0220)",
            self.name,
            seated.id_,
            self._invitee(),
            self.case_id,
            len(seated.products),
            len(seated.product_statuses),
        )
        return Status.SUCCESS


class AdvanceInviteeVFToVendorAwareNode(NamedSubtree):
    """Record VF ``Vf`` (vendor aware) on a VENDOR invitee after a stub reply.

    CM-11-009: any reply to the stub Invite — Accept or Reject — is evidence
    the vendor knows of the case, so VF advances to ``Vf``.  For non-VENDOR
    roles, a missing record, or a vendor already aware, nothing is written
    (SUCCESS).  On a write, the new status's id is published on
    ``/invitee_vf_status_id`` for ``CommitInviteeAcceptEntriesNode``; it is
    ``""`` otherwise.

    The write is
    :class:`~vultron.core.behaviors.case.nodes.participant.status.CreateParticipantStatusNode`,
    the sole writer (BTND-10-001), composed as a child (BT-25-001)::

        AdvanceInviteeVFToVendorAwareNode (NamedSubtree)
        └── ActKeyScope(case_id, invitee_id)
            └── <name>Step (Sequence)
                ├── _DecideInviteeVFAdvanceNode   # [] or [invitee]
                └── EachSubject (WorkListLoop)
                    └── Sequence
                        ├── CreateParticipantStatus.Vf
                        └── _PublishInviteeVFStatusNode

    The writer runs in the receiving actor's store (the CASE_MANAGER's) and
    reads its subject from the loop's item (BT-25-003).
    """

    def __init__(
        self, case_id: str, invitee_id: str, name: str | None = None
    ) -> None:
        _name = name or self.__class__.__name__
        self.case_id = case_id
        self.invitee_id = invitee_id
        written: list[str] = []
        step = for_each_status_subject(
            _DecideInviteeVFAdvanceNode(name=f"{_name}.Decide"),
            py_trees.composites.Sequence(
                name=f"{_name}.Write",
                memory=False,
                children=[
                    CreateParticipantStatusNode(
                        actor_id=None,
                        rm_state=None,
                        vf_state=CS_vf.Vf,
                        d_state=None,
                        pxa_state=None,
                        subject_key=STATUS_SUBJECT_KEY,
                        written_ids=written,
                        name=f"{_name}.CreateParticipantStatus.Vf",
                    ),
                    _PublishInviteeVFStatusNode(
                        written, name=f"{_name}.Published"
                    ),
                ],
            ),
            work_list_key=INVITEE_VF_STATUS_SUBJECTS_KEY,
            name=f"{_name}Step",
        )
        super().__init__(
            with_act_keys(step, {CASE_ID: case_id, INVITEE_ID: invitee_id}),
            name=_name,
        )


__all__ = [
    "AdvanceInviteeVFToVendorAwareNode",
    "validated_invitee_roles",
]
