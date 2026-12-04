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
"""Regression tests for INLINE-OBJ-B.

All Accept/Reject/TentativeReject activity classes must reject bare string IDs
in their ``object_`` field.  Passing a string where a typed activity object is
required must raise ``pydantic.ValidationError`` at construction time.
"""

import unittest
from typing import Any, cast

import pytest
from pydantic import BaseModel, ValidationError

from test.support.act_clock import ACT_AT
from test.support.case_owner import CASE_OWNER_ID
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.wire.as2.typed_reference import as_TypedReference
from vultron.wire.as2.vocab.activities.actor import (
    _AcceptActorRecommendationActivity,
    _RecommendActorActivity,
    _RejectActorRecommendationActivity,
)
from vultron.wire.as2.vocab.activities.case.content import (
    _AddNoteToCaseActivity,
    _AddReportToCaseActivity,
    _AddStatusToCaseActivity,
    _CreateCaseActivity,
    _UpdateCaseActivity,
)
from vultron.wire.as2.vocab.activities.case.invite import (
    _RmAcceptInviteToCaseActivity,
    _RmInviteToCaseActivity,
    _RmRejectInviteToCaseActivity,
)
from vultron.wire.as2.vocab.activities.case.ownership import (
    _AcceptCaseOwnershipTransferActivity,
    _OfferCaseOwnershipTransferActivity,
    _RejectCaseOwnershipTransferActivity,
    _UndoCaseOwnershipTransferActivity,
)
from vultron.wire.as2.vocab.activities.case.rm import (
    _RmCloseCaseActivity,
    _RmDeferCaseActivity,
    _RmEngageCaseActivity,
)
from vultron.wire.as2.vocab.activities.case_participant import (
    _AddParticipantToCaseActivity,
    _AddStatusToParticipantActivity,
    _AnnounceAdmittedActActivity,
    _ReinstateParticipantActivity,
    _RemoveParticipantActivity,
)
from vultron.wire.as2.vocab.activities.embargo import (
    _ActivateEmbargoActivity,
    _AnnounceEmbargoActivationActivity,
    _AnnounceEmbargoTerminationActivity,
    _EmAcceptEmbargoActivity,
    _EmProposeEmbargoActivity,
    _EmRejectEmbargoActivity,
    _EmUndoEmbargoInviteActivity,
    _RejectEmbargoProposalActivity,
    _TerminateEmbargoActivity,
)
from vultron.wire.as2.vocab.activities.report import (
    _RmCloseReportActivity,
    _RmCreateReportActivity,
    _RmInvalidateReportActivity,
    _RmReadReportActivity,
    _RmSubmitReportActivity,
    _RmValidateReportActivity,
)
from vultron.wire.as2.vocab.activities.sync import (
    _AddLogEntryActivity,
    _RejectLogEntryActivity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Add,
    as_Announce,
    as_Block,
    as_Create,
    as_Delete,
    as_Dislike,
    as_Flag,
    as_Follow,
    as_Ignore,
    as_Invite,
    as_Join,
    as_Leave,
    as_Like,
    as_Listen,
    as_Move,
    as_Offer,
    as_Read,
    as_Reject,
    as_Remove,
    as_TentativeAccept,
    as_TentativeReject,
    as_TransitiveActivity,
    as_Undo,
    as_Update,
    as_View,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Person
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.case_ledger_entry import as_CaseLedgerEntry
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_preview import as_CasePreview
from vultron.wire.as2.vocab.objects.case_status import (
    as_CaseStatus,
    as_ParticipantStatus,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_ACTOR = make(as_Person, name="Alice")
_CASE = make(
    as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="Test Case"
)
_REPORT = make(as_VulnerabilityReport, name="CVE-TEST-001")
_NOTE = make(as_Note, name="Test Note")
# ``context`` is required: it names the case the status belongs to, and a status
# with no case is not a thing the protocol can carry.  The deleted wire class
# admitted it as absent, because the wire branch was deliberately lenient
# (ARCH-12-002); the core class is fail-fast (ARCH-10-001) and is now the only
# class.
_STATUS = make(as_CaseStatus, context=_CASE.id_)
#: The case a participant move or an announcement names (ADR-0199).
_MOVE_CASE = "https://example.org/cases/c1"
_PARTICIPANT_STATUS = make(as_ParticipantStatus, context=_CASE.id_)
#: A status Add's history and case (ADR-0204), so a refusal is about
#: ``object_`` alone.
_CASE_STATUS_ADD = {"target": f"{_CASE.id_}/statuses", "context": _CASE.id_}
# The case whose participant list the record joins (VAM-06-004).
_PARTICIPANT_ADD = {"target": _CASE.id_, "context": _CASE.id_}
_PARTICIPANT_STATUS_ADD = {
    "target": f"{_CASE.id_}/participants/p1/statuses",
    "context": _CASE.id_,
}
_EMBARGO = make(
    as_EmbargoEvent,
    name="Embargo Event",
    context="urn:uuid:case-123",
    end_time=days_from_now(45),
)
_PARTICIPANT = make(as_CaseParticipant, attributed_to=_ACTOR.id_)
_LOG_ENTRY = make(
    as_CaseLedgerEntry,
    context=_CASE.id_,
    log_object_id=_REPORT.id_,
    semantic_type="CREATE_REPORT",
    payload_snapshot={"id": "https://example.org/activities/create-report"},
    received_at=ACT_AT,
    published=ACT_AT,
)

_SUBMIT = make(_RmSubmitReportActivity, actor=_ACTOR, object_=_REPORT)
#: The stub Invite's object: the case's typed reference carrying its
#: preview, the stub (ADR-0205).
_PREVIEWED_CASE = as_TypedReference(
    type_=_CASE.type_,
    id_=_CASE.id_,
    preview=as_CasePreview(summary="A case to join"),
)
_INVITE = make(
    _RmInviteToCaseActivity,
    actor=_ACTOR,
    object_=_PREVIEWED_CASE,
    target=_ACTOR,
)
_PROPOSE = make(
    _EmProposeEmbargoActivity,
    actor=_ACTOR,
    object_=make(
        as_EmbargoEvent,
        name="Embargo Event",
        context=_CASE.id_,
        end_time=days_from_now(45),
    ),
    context=_CASE.id_,
)
_RECOMMEND = make(
    _RecommendActorActivity, actor=_ACTOR, object_=_ACTOR, target=_CASE
)
_OFFER_TRANSFER = make(
    _OfferCaseOwnershipTransferActivity, actor=_ACTOR, object_=_CASE
)
_GENERIC_TRANSITIVE_CLASSES = (
    as_TransitiveActivity,
    as_Like,
    as_Ignore,
    as_Block,
    as_Offer,
    as_Invite,
    as_Flag,
    as_Remove,
    as_Undo,
    as_Create,
    as_Delete,
    as_Move,
    as_Add,
    as_Join,
    as_Update,
    as_Listen,
    as_Leave,
    as_Announce,
    as_Follow,
    as_Accept,
    as_TentativeAccept,
    as_View,
    as_Dislike,
    as_Reject,
    as_TentativeReject,
    as_Read,
)


#: The owner decisions also require ``inReplyTo`` (ADR-0180); supply it so
#: the error is the missing object alone.
_OWNER_DECISION_FIELDS = {
    "in_reply_to": "urn:uuid:case-123/embargo_proposals/1"
}


@pytest.mark.spec("MV-09-001")
@pytest.mark.spec("RF-02-008")
@pytest.mark.spec("RF-02-009")
@pytest.mark.spec("RF-03-004")
@pytest.mark.spec("RF-04-004")
class TestBareStringObjectRejected(unittest.TestCase):
    """Bare string IDs must be rejected at construction time (INLINE-OBJ-B)."""

    def _assert_string_rejected(
        self, cls: type[BaseModel], fake_id: str = "urn:uuid:fake-id-1234"
    ) -> None:
        with pytest.raises(ValidationError):
            make(cls, actor=_ACTOR.id_, object_=fake_id)

    def test_accept_actor_recommendation_rejects_string(self) -> None:
        self._assert_string_rejected(_AcceptActorRecommendationActivity)

    def test_reject_actor_recommendation_rejects_string(self) -> None:
        self._assert_string_rejected(_RejectActorRecommendationActivity)

    def test_accept_case_ownership_transfer_rejects_string(self) -> None:
        self._assert_string_rejected(_AcceptCaseOwnershipTransferActivity)

    def test_reject_case_ownership_transfer_rejects_string(self) -> None:
        self._assert_string_rejected(_RejectCaseOwnershipTransferActivity)

    def test_undo_case_ownership_transfer_rejects_string(self) -> None:
        self._assert_string_rejected(_UndoCaseOwnershipTransferActivity)

    def test_rm_accept_invite_rejects_string(self) -> None:
        self._assert_string_rejected(_RmAcceptInviteToCaseActivity)

    def test_rm_reject_invite_rejects_string(self) -> None:
        self._assert_string_rejected(_RmRejectInviteToCaseActivity)

    def test_em_accept_embargo_rejects_string(self) -> None:
        self._assert_string_rejected(_EmAcceptEmbargoActivity)

    def test_em_reject_embargo_rejects_string(self) -> None:
        self._assert_string_rejected(_EmRejectEmbargoActivity)

    def test_em_undo_embargo_invite_rejects_string(self) -> None:
        self._assert_string_rejected(_EmUndoEmbargoInviteActivity)

    def test_rm_validate_report_rejects_string(self) -> None:
        self._assert_string_rejected(_RmValidateReportActivity)

    def test_rm_invalidate_report_rejects_string(self) -> None:
        self._assert_string_rejected(_RmInvalidateReportActivity)

    def test_rm_close_report_rejects_string(self) -> None:
        self._assert_string_rejected(_RmCloseReportActivity)

    def test_reject_log_entry_rejects_string(self) -> None:
        self._assert_string_rejected(_RejectLogEntryActivity)


@pytest.mark.spec("RF-02-006")
@pytest.mark.spec("RF-02-007")
class TestInlineTypedObjectAccepted(unittest.TestCase):
    """Inline typed objects must be accepted at construction time (INLINE-OBJ-B)."""

    def test_accept_actor_recommendation_accepts_typed(self) -> None:
        obj = make(
            _AcceptActorRecommendationActivity,
            actor=_ACTOR.id_,
            object_=_RECOMMEND,
        )
        assert isinstance(obj.object_, _RecommendActorActivity)

    def test_reject_actor_recommendation_accepts_typed(self) -> None:
        obj = make(
            _RejectActorRecommendationActivity,
            actor=_ACTOR.id_,
            object_=_RECOMMEND,
        )
        assert isinstance(obj.object_, _RecommendActorActivity)

    @pytest.mark.spec("RF-02-004")
    def test_accept_case_ownership_transfer_accepts_typed(self) -> None:
        obj = make(
            _AcceptCaseOwnershipTransferActivity,
            actor=_ACTOR.id_,
            object_=_OFFER_TRANSFER,
        )
        assert isinstance(obj.object_, _OfferCaseOwnershipTransferActivity)

    @pytest.mark.spec("RF-03-003")
    def test_reject_case_ownership_transfer_accepts_typed(self) -> None:
        obj = make(
            _RejectCaseOwnershipTransferActivity,
            actor=_ACTOR.id_,
            object_=_OFFER_TRANSFER,
        )
        assert isinstance(obj.object_, _OfferCaseOwnershipTransferActivity)

    def test_undo_case_ownership_transfer_accepts_typed(self) -> None:
        obj = make(
            _UndoCaseOwnershipTransferActivity,
            actor=_ACTOR.id_,
            object_=_OFFER_TRANSFER,
        )
        assert isinstance(obj.object_, _OfferCaseOwnershipTransferActivity)

    def test_rm_accept_invite_accepts_typed(self) -> None:
        obj = make(
            _RmAcceptInviteToCaseActivity, actor=_ACTOR.id_, object_=_INVITE
        )
        assert isinstance(obj.object_, _RmInviteToCaseActivity)

    def test_rm_reject_invite_accepts_typed(self) -> None:
        obj = make(
            _RmRejectInviteToCaseActivity, actor=_ACTOR.id_, object_=_INVITE
        )
        assert isinstance(obj.object_, _RmInviteToCaseActivity)

    def test_em_accept_embargo_accepts_typed(self) -> None:
        obj = make(
            _EmAcceptEmbargoActivity, actor=_ACTOR.id_, object_=_PROPOSE
        )
        assert isinstance(obj.object_, _EmProposeEmbargoActivity)

    def test_em_reject_embargo_accepts_typed(self) -> None:
        obj = make(
            _EmRejectEmbargoActivity, actor=_ACTOR.id_, object_=_PROPOSE
        )
        assert isinstance(obj.object_, _EmProposeEmbargoActivity)

    def test_em_undo_embargo_invite_accepts_typed(self) -> None:
        obj = make(
            _EmUndoEmbargoInviteActivity, actor=_ACTOR.id_, object_=_PROPOSE
        )
        assert isinstance(obj.object_, _EmProposeEmbargoActivity)

    @pytest.mark.spec("RF-02-004")
    def test_rm_validate_report_accepts_typed(self) -> None:
        obj = make(
            _RmValidateReportActivity, actor=_ACTOR.id_, object_=_SUBMIT
        )
        assert isinstance(obj.object_, _RmSubmitReportActivity)

    @pytest.mark.spec("RF-04-003")
    def test_rm_invalidate_report_accepts_typed(self) -> None:
        obj = make(
            _RmInvalidateReportActivity, actor=_ACTOR.id_, object_=_SUBMIT
        )
        assert isinstance(obj.object_, _RmSubmitReportActivity)

    @pytest.mark.spec("RF-03-003")
    def test_rm_close_report_accepts_typed(self) -> None:
        obj = make(_RmCloseReportActivity, actor=_ACTOR.id_, object_=_SUBMIT)
        assert isinstance(obj.object_, _RmSubmitReportActivity)

    def test_reject_log_entry_accepts_typed(self) -> None:
        obj = make(
            _RejectLogEntryActivity,
            actor=_ACTOR.id_,
            object_=_LOG_ENTRY,
            in_reply_to="https://example.org/activities/prompting-announce",
        )
        assert isinstance(obj.object_, as_CaseLedgerEntry)

    def test_add_log_entry_still_accepts_typed(self) -> None:
        """_AddLogEntryActivity should still accept a as_CaseLedgerEntry."""
        obj = make(
            _AddLogEntryActivity,
            actor=_ACTOR.id_,
            object_=_LOG_ENTRY,
            target=f"{_CASE.id_}/ledger",
            context=_CASE.id_,
            in_reply_to="https://example.org/activities/create-report",
        )
        assert isinstance(obj.object_, as_CaseLedgerEntry)


class TestNoneObjectRejected(unittest.TestCase):
    """None and missing object_ must be rejected for all 37 INLINE-OBJ-C classes.

    These classes require ``object_`` at construction time (no ``None`` default)
    so that ``ActivityPattern._match_field`` can always inspect ``object_.type``
    for semantic dispatch (MV-09-003).
    """

    def _assert_none_rejected(
        self, cls: type[BaseModel], **kwargs: Any
    ) -> None:
        with pytest.raises(ValidationError):
            make(cls, actor=_ACTOR.id_, object_=None, **kwargs)

    def _assert_missing_rejected(
        self, cls: type[BaseModel], **kwargs: Any
    ) -> None:
        with pytest.raises(ValidationError):
            make(cls, actor=_ACTOR.id_, **kwargs)

    # --- report.py (6 classes) ---

    def test_rm_create_report_rejects_none(self) -> None:
        self._assert_none_rejected(_RmCreateReportActivity)

    def test_rm_create_report_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmCreateReportActivity)

    def test_rm_submit_report_rejects_none(self) -> None:
        self._assert_none_rejected(_RmSubmitReportActivity)

    def test_rm_submit_report_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmSubmitReportActivity)

    def test_rm_read_report_rejects_none(self) -> None:
        self._assert_none_rejected(_RmReadReportActivity)

    def test_rm_read_report_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmReadReportActivity)

    def test_rm_validate_report_rejects_none(self) -> None:
        self._assert_none_rejected(_RmValidateReportActivity)

    def test_rm_validate_report_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmValidateReportActivity)

    def test_rm_invalidate_report_rejects_none(self) -> None:
        self._assert_none_rejected(_RmInvalidateReportActivity)

    def test_rm_invalidate_report_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmInvalidateReportActivity)

    def test_rm_close_report_rejects_none(self) -> None:
        self._assert_none_rejected(_RmCloseReportActivity)

    def test_rm_close_report_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmCloseReportActivity)

    # --- case.py (14 classes, not _RmInviteToCaseActivity) ---

    def test_add_report_to_case_rejects_none(self) -> None:
        self._assert_none_rejected(_AddReportToCaseActivity)

    def test_add_report_to_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(_AddReportToCaseActivity)

    def test_add_status_to_case_rejects_none(self) -> None:
        self._assert_none_rejected(
            _AddStatusToCaseActivity, **_CASE_STATUS_ADD
        )

    def test_add_status_to_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(
            _AddStatusToCaseActivity, **_CASE_STATUS_ADD
        )

    def test_create_case_rejects_none(self) -> None:
        self._assert_none_rejected(_CreateCaseActivity)

    def test_create_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(_CreateCaseActivity)

    def test_add_note_to_case_rejects_none(self) -> None:
        self._assert_none_rejected(_AddNoteToCaseActivity)

    def test_add_note_to_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(_AddNoteToCaseActivity)

    def test_update_case_rejects_none(self) -> None:
        self._assert_none_rejected(_UpdateCaseActivity)

    def test_update_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(_UpdateCaseActivity)

    def test_rm_engage_case_rejects_none(self) -> None:
        self._assert_none_rejected(_RmEngageCaseActivity)

    def test_rm_engage_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmEngageCaseActivity)

    def test_rm_defer_case_rejects_none(self) -> None:
        self._assert_none_rejected(_RmDeferCaseActivity)

    def test_rm_defer_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmDeferCaseActivity)

    def test_rm_close_case_rejects_none(self) -> None:
        self._assert_none_rejected(_RmCloseCaseActivity)

    def test_rm_close_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmCloseCaseActivity)

    def test_offer_case_ownership_transfer_rejects_none(self) -> None:
        self._assert_none_rejected(_OfferCaseOwnershipTransferActivity)

    def test_offer_case_ownership_transfer_rejects_missing(self) -> None:
        self._assert_missing_rejected(_OfferCaseOwnershipTransferActivity)

    def test_accept_case_ownership_transfer_rejects_none(self) -> None:
        self._assert_none_rejected(_AcceptCaseOwnershipTransferActivity)

    def test_accept_case_ownership_transfer_rejects_missing(self) -> None:
        self._assert_missing_rejected(_AcceptCaseOwnershipTransferActivity)

    def test_reject_case_ownership_transfer_rejects_none(self) -> None:
        self._assert_none_rejected(_RejectCaseOwnershipTransferActivity)

    def test_reject_case_ownership_transfer_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RejectCaseOwnershipTransferActivity)

    def test_undo_case_ownership_transfer_rejects_none(self) -> None:
        self._assert_none_rejected(_UndoCaseOwnershipTransferActivity)

    def test_undo_case_ownership_transfer_rejects_missing(self) -> None:
        self._assert_missing_rejected(_UndoCaseOwnershipTransferActivity)

    def test_rm_accept_invite_rejects_none(self) -> None:
        self._assert_none_rejected(_RmAcceptInviteToCaseActivity)

    def test_rm_accept_invite_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmAcceptInviteToCaseActivity)

    def test_rm_reject_invite_rejects_none(self) -> None:
        self._assert_none_rejected(_RmRejectInviteToCaseActivity)

    def test_rm_reject_invite_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmRejectInviteToCaseActivity)

    # --- actor.py (3 classes) ---

    def test_recommend_actor_rejects_none(self) -> None:
        self._assert_none_rejected(_RecommendActorActivity)

    def test_recommend_actor_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RecommendActorActivity)

    def test_accept_actor_recommendation_rejects_none(self) -> None:
        self._assert_none_rejected(_AcceptActorRecommendationActivity)

    def test_accept_actor_recommendation_rejects_missing(self) -> None:
        self._assert_missing_rejected(_AcceptActorRecommendationActivity)

    def test_reject_actor_recommendation_rejects_none(self) -> None:
        self._assert_none_rejected(_RejectActorRecommendationActivity)

    def test_reject_actor_recommendation_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RejectActorRecommendationActivity)

    # --- embargo.py (7 classes) ---

    def test_em_propose_embargo_rejects_none(self) -> None:
        self._assert_none_rejected(_EmProposeEmbargoActivity)

    def test_em_propose_embargo_rejects_missing(self) -> None:
        self._assert_missing_rejected(_EmProposeEmbargoActivity)

    def test_em_accept_embargo_rejects_none(self) -> None:
        self._assert_none_rejected(_EmAcceptEmbargoActivity)

    def test_em_accept_embargo_rejects_missing(self) -> None:
        self._assert_missing_rejected(_EmAcceptEmbargoActivity)

    def test_em_reject_embargo_rejects_none(self) -> None:
        self._assert_none_rejected(_EmRejectEmbargoActivity)

    def test_em_reject_embargo_rejects_missing(self) -> None:
        self._assert_missing_rejected(_EmRejectEmbargoActivity)

    def test_activate_embargo_rejects_none(self) -> None:
        self._assert_none_rejected(
            _ActivateEmbargoActivity, **_OWNER_DECISION_FIELDS
        )

    def test_activate_embargo_rejects_missing(self) -> None:
        self._assert_missing_rejected(
            _ActivateEmbargoActivity, **_OWNER_DECISION_FIELDS
        )

    def test_reject_embargo_proposal_rejects_none(self) -> None:
        self._assert_none_rejected(
            _RejectEmbargoProposalActivity, **_OWNER_DECISION_FIELDS
        )

    def test_reject_embargo_proposal_rejects_missing(self) -> None:
        self._assert_missing_rejected(
            _RejectEmbargoProposalActivity, **_OWNER_DECISION_FIELDS
        )

    def test_announce_embargo_termination_rejects_none(self) -> None:
        self._assert_none_rejected(
            _AnnounceEmbargoTerminationActivity,
            context=_MOVE_CASE,
            in_reply_to="https://example.org/activities/act",
        )

    def test_announce_embargo_activation_rejects_none(self) -> None:
        self._assert_none_rejected(
            _AnnounceEmbargoActivationActivity,
            context=_MOVE_CASE,
            in_reply_to="https://example.org/activities/act",
        )

    def test_terminate_embargo_rejects_none(self) -> None:
        self._assert_none_rejected(_TerminateEmbargoActivity)

    def test_terminate_embargo_rejects_missing(self) -> None:
        self._assert_missing_rejected(_TerminateEmbargoActivity)

    # --- case_participant.py (4 classes) ---

    def test_add_participant_to_case_rejects_none(self) -> None:
        self._assert_none_rejected(
            _AddParticipantToCaseActivity, **_PARTICIPANT_ADD
        )

    def test_add_participant_to_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(
            _AddParticipantToCaseActivity, **_PARTICIPANT_ADD
        )

    def test_add_status_to_participant_rejects_none(self) -> None:
        self._assert_none_rejected(
            _AddStatusToParticipantActivity, **_PARTICIPANT_STATUS_ADD
        )

    def test_add_status_to_participant_rejects_missing(self) -> None:
        self._assert_missing_rejected(
            _AddStatusToParticipantActivity, **_PARTICIPANT_STATUS_ADD
        )

    def test_reinstate_participant_rejects_none(self) -> None:
        self._assert_none_rejected(
            _ReinstateParticipantActivity, target=_MOVE_CASE
        )

    def test_reinstate_participant_rejects_missing(self) -> None:
        self._assert_missing_rejected(
            _ReinstateParticipantActivity, target=_MOVE_CASE
        )

    def test_remove_participant_rejects_none(self) -> None:
        self._assert_none_rejected(
            _RemoveParticipantActivity, origin=_MOVE_CASE
        )

    def test_remove_participant_rejects_missing(self) -> None:
        self._assert_missing_rejected(
            _RemoveParticipantActivity, origin=_MOVE_CASE
        )

    def test_announce_admitted_act_rejects_none(self) -> None:
        self._assert_none_rejected(
            _AnnounceAdmittedActActivity,
            context=_MOVE_CASE,
            in_reply_to="https://example.org/activities/act",
        )

    # --- sync.py (2 classes) ---

    def test_add_log_entry_rejects_none(self) -> None:
        self._assert_none_rejected(_AddLogEntryActivity)

    def test_add_log_entry_rejects_missing(self) -> None:
        self._assert_missing_rejected(_AddLogEntryActivity)

    def test_reject_log_entry_rejects_none(self) -> None:
        self._assert_none_rejected(_RejectLogEntryActivity)

    def test_reject_log_entry_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RejectLogEntryActivity)


class TestGenericTransitiveActivitiesRequireObject(unittest.TestCase):
    """All transitive AS2 activities must require object_ at construction."""

    def _assert_none_rejected(
        self, cls: type[BaseModel], **kwargs: Any
    ) -> None:
        with pytest.raises(ValidationError):
            make(cls, actor=_ACTOR.id_, object_=None, **kwargs)

    def _assert_missing_rejected(
        self, cls: type[BaseModel], **kwargs: Any
    ) -> None:
        with pytest.raises(ValidationError):
            make(cls, actor=_ACTOR.id_, **kwargs)

    def test_generic_transitive_classes_reject_none(self) -> None:
        for cls in _GENERIC_TRANSITIVE_CLASSES:
            with self.subTest(cls=cls.__name__):
                self._assert_none_rejected(cls)

    @pytest.mark.spec("RF-02-002")
    def test_generic_transitive_classes_reject_missing(self) -> None:
        for cls in _GENERIC_TRANSITIVE_CLASSES:
            with self.subTest(cls=cls.__name__):
                self._assert_missing_rejected(cls)

    def test_rm_invite_to_case_rejects_none(self) -> None:
        self._assert_none_rejected(_RmInviteToCaseActivity, target=_ACTOR)

    def test_rm_invite_to_case_rejects_missing(self) -> None:
        self._assert_missing_rejected(_RmInviteToCaseActivity, target=_ACTOR)


if __name__ == "__main__":
    unittest.main()


@pytest.mark.spec("RF-02-004")
@pytest.mark.spec("RF-02-005")
@pytest.mark.parametrize(
    ("accept_cls", "offered_object"),
    [
        (_AcceptActorRecommendationActivity, _ACTOR),
        (_AcceptCaseOwnershipTransferActivity, _CASE),
        (_RmAcceptInviteToCaseActivity, _CASE),
        (_EmAcceptEmbargoActivity, _EMBARGO),
        (_RmValidateReportActivity, _REPORT),
    ],
)
def test_accept_refuses_the_offered_object_in_place_of_the_offer(
    accept_cls: type[BaseModel], offered_object: BaseModel
) -> None:
    """An Accept carries the Offer or Invite itself, not what it offered."""
    with pytest.raises(ValidationError):
        make(accept_cls, actor=_ACTOR.id_, object_=offered_object)


@pytest.mark.spec("RF-03-003")
@pytest.mark.parametrize(
    ("reject_cls", "offered_object"),
    [
        (_RejectCaseOwnershipTransferActivity, _CASE),
        (_RmRejectInviteToCaseActivity, _CASE),
        (_EmRejectEmbargoActivity, _EMBARGO),
        (_RmCloseReportActivity, _REPORT),
    ],
)
def test_reject_refuses_the_offered_object_in_place_of_the_offer(
    reject_cls: type[BaseModel],
    offered_object: as_EmbargoEvent
    | as_VulnerabilityCase
    | as_VulnerabilityReport,
) -> None:
    """A Reject carries the Offer or Invite itself, not what it offered."""
    with pytest.raises(ValidationError):
        make(reject_cls, actor=_ACTOR.id_, object_=offered_object)


@pytest.mark.spec("RF-04-003")
def test_tentative_reject_refuses_the_offered_object_in_place_of_the_offer() -> (
    None
):
    """A TentativeReject carries the Offer itself, not the offered report."""
    with pytest.raises(ValidationError):
        make(
            _RmInvalidateReportActivity,
            actor=_ACTOR.id_,
            object_=cast(Any, _REPORT),
        )
