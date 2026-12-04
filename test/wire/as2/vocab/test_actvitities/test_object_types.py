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

"""Regression tests for INLINE-OBJ-A: narrow object_ types in initiating
activity classes (AKM-03-003).

Each initiating activity class must reject a bare string URI or an as_Link
as object_ and accept only the correct inline domain object type.

Spec: specs/actor-knowledge-model.yaml AKM-03-001, AKM-03-003
"""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from test.support.act_clock import ACT_AT
from test.support.case_owner import CASE_OWNER_ID
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.adapters.driving.fastapi import outbox_handler as oh
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    FixDeployedCause,
)
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.errors import VultronOutboxObjectIntegrityError
from vultron.wire.as2.typed_reference import as_TypedReference
from vultron.wire.as2.vocab.base.links import as_Link
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_TransitiveActivity,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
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

_STR_URI = "https://example.org/objects/123"
_LINK = as_Link(href="https://example.org/objects/123")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

ACTOR_ID = "https://example.org/actors/alice"


def _make_activity[A: as_TransitiveActivity](
    cls: type[A], object_: object, **fields: Any
) -> A:
    """Attempt to construct *cls* with the given object_, return the instance.

    *fields* carries any other field the class requires (for example the
    case Invite's invitee ``target``), so a refusal is about ``object_`` alone.
    """
    return make(cls, actor=ACTOR_ID, object_=object_, **fields)


def _assert_rejects_string(
    cls: type[as_TransitiveActivity], **fields: Any
) -> None:
    with pytest.raises(ValidationError):
        _make_activity(cls, _STR_URI, **fields)


def _assert_rejects_link(
    cls: type[as_TransitiveActivity], **fields: Any
) -> None:
    with pytest.raises(ValidationError):
        _make_activity(cls, _LINK, **fields)


def _assert_accepts_inline(
    cls: type[as_TransitiveActivity], obj: object, **fields: Any
) -> None:
    instance = _make_activity(cls, obj, **fields)
    assert instance.object_ is obj or instance.object_ == obj


def _participant_status() -> as_ParticipantStatus:
    return make(as_ParticipantStatus, context="https://example.org/cases/c1")


# ---------------------------------------------------------------------------
# Report activities (report.py)
# ---------------------------------------------------------------------------


class TestRmCreateReportActivity:
    from vultron.wire.as2.vocab.activities.report import (
        _RmCreateReportActivity,
    )

    cls = _RmCreateReportActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_report(self) -> None:
        _assert_accepts_inline(self.cls, make(as_VulnerabilityReport))


class TestRmSubmitReportActivity:
    from vultron.wire.as2.vocab.activities.report import (
        _RmSubmitReportActivity,
    )

    cls = _RmSubmitReportActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_report(self) -> None:
        _assert_accepts_inline(self.cls, make(as_VulnerabilityReport))


class TestRmReadReportActivity:
    from vultron.wire.as2.vocab.activities.report import (
        _RmReadReportActivity,
        _RmSubmitReportActivity,
    )

    cls = _RmReadReportActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_offer(self) -> None:
        offer = make(
            self._RmSubmitReportActivity,
            actor=ACTOR_ID,
            object_=make(as_VulnerabilityReport),
        )
        _assert_accepts_inline(self.cls, offer)

    def test_rejects_inline_bare_report(self) -> None:
        with pytest.raises(ValidationError):
            _make_activity(self.cls, make(as_VulnerabilityReport))


# ---------------------------------------------------------------------------
# Case activities (case.py)
# ---------------------------------------------------------------------------


class TestAddReportToCaseActivity:
    from vultron.wire.as2.vocab.activities.case.content import (
        _AddReportToCaseActivity,
    )

    cls = _AddReportToCaseActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_report(self) -> None:
        _assert_accepts_inline(self.cls, make(as_VulnerabilityReport))


class TestAddStatusToCaseActivity:
    from vultron.wire.as2.vocab.activities.case.content import (
        _AddStatusToCaseActivity,
    )

    cls = _AddStatusToCaseActivity
    # The case's status history and its case (ADR-0204), so a refusal is
    # about ``object_`` alone.
    fields = {"target": f"{_STR_URI}/statuses", "context": _STR_URI}

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls, **self.fields)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls, **self.fields)

    def test_accepts_inline_case_status(self) -> None:
        _assert_accepts_inline(
            self.cls, make(as_CaseStatus, context=_STR_URI), **self.fields
        )


class TestCreateCaseActivity:
    from vultron.wire.as2.vocab.activities.case.content import (
        _CreateCaseActivity,
    )

    cls = _CreateCaseActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_case(self) -> None:
        _assert_accepts_inline(
            self.cls, make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        )


class TestAddNoteToCaseActivity:
    from vultron.wire.as2.vocab.activities.case.content import (
        _AddNoteToCaseActivity,
    )

    cls = _AddNoteToCaseActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_note(self) -> None:
        _assert_accepts_inline(self.cls, make(as_Note, content="hello"))


class TestUpdateCaseActivity:
    from vultron.wire.as2.vocab.activities.case.content import (
        _UpdateCaseActivity,
    )

    cls = _UpdateCaseActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_case(self) -> None:
        _assert_accepts_inline(
            self.cls, make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        )


class TestRmEngageCaseActivity:
    from vultron.wire.as2.vocab.activities.case.rm import _RmEngageCaseActivity

    cls = _RmEngageCaseActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_case(self) -> None:
        _assert_accepts_inline(
            self.cls, make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        )


class TestRmDeferCaseActivity:
    from vultron.wire.as2.vocab.activities.case.rm import _RmDeferCaseActivity

    cls = _RmDeferCaseActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_case(self) -> None:
        _assert_accepts_inline(
            self.cls, make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        )


class TestRmCloseCaseActivity:
    from vultron.wire.as2.vocab.activities.case.rm import _RmCloseCaseActivity

    cls = _RmCloseCaseActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_case(self) -> None:
        _assert_accepts_inline(
            self.cls, make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID)
        )


class TestRmInviteToCaseActivity:
    from vultron.wire.as2.vocab.activities.case.invite import (
        _RmInviteToCaseActivity,
    )

    cls = _RmInviteToCaseActivity
    invitee = {"target": make(as_Actor)}

    @staticmethod
    def _previewed_case() -> as_TypedReference:
        return as_TypedReference(
            type_="VulnerabilityCase",
            id_="urn:uuid:case-1",
            preview=as_CasePreview(summary="A case to join"),
        )

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls, **self.invitee)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls, **self.invitee)

    @pytest.mark.spec("VAM-04-004")
    def test_accepts_a_previewed_case_reference(self) -> None:
        _assert_accepts_inline(
            self.cls, self._previewed_case(), **self.invitee
        )

    @pytest.mark.spec("VAM-04-004")
    @pytest.mark.parametrize(
        "case_object",
        [
            as_TypedReference(
                type_="VulnerabilityCase", id_="urn:uuid:case-1"
            ),
            make(as_VulnerabilityCase, attributed_to=CASE_OWNER_ID),
        ],
        ids=["case-reference", "whole-case"],
    )
    def test_requires_the_previewed_case_reference(
        self, case_object: as_TypedReference | as_VulnerabilityCase
    ) -> None:
        """The preview is what makes the Invite a stub Invite (ADR-0205)."""
        with pytest.raises(ValidationError):
            _make_activity(self.cls, case_object, **self.invitee)

    @pytest.mark.spec("SE-08-002")
    @pytest.mark.parametrize(
        "target",
        [None, "urn:uuid:case-1"],
        ids=["no-target", "uri-target"],
    )
    def test_requires_an_invitee_target(self, target: str | None) -> None:
        """The invitee is the Invite's ``target``, an inline actor."""
        fields = {} if target is None else {"target": target}
        with pytest.raises(ValidationError):
            _make_activity(self.cls, self._previewed_case(), **fields)


# ---------------------------------------------------------------------------
# Embargo activities (embargo.py)
# ---------------------------------------------------------------------------


class TestEmProposeEmbargoActivity:
    from vultron.wire.as2.vocab.activities.embargo import (
        _EmProposeEmbargoActivity,
    )

    cls = _EmProposeEmbargoActivity

    def test_accepts_the_terms_by_uri(self) -> None:
        """An Invite may name its terms by URI, and is still answerable (ADR-0123)."""
        assert _make_activity(self.cls, _STR_URI).object_ == _STR_URI

    def test_the_uri_form_survives_serialize_and_parse(self) -> None:
        sent = _make_activity(self.cls, _STR_URI)
        received = self.cls.model_validate_json(
            sent.model_dump_json(by_alias=True)
        )
        assert received.object_ == _STR_URI

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_embargo_event(self) -> None:
        _assert_accepts_inline(
            self.cls,
            make(
                as_EmbargoEvent,
                context="urn:uuid:case-123",
                end_time=days_from_now(45),
            ),
        )


#: An owner decision names the proposal's Invite (RF-08-003, ADR-0180), so
#: each object-type check supplies one and refuses only on the object.
_OWNER_DECISION_FIELDS = {
    "in_reply_to": "urn:uuid:case-123/embargo_proposals/1"
}


class TestActivateEmbargoActivity:
    from vultron.wire.as2.vocab.activities.embargo import (
        _ActivateEmbargoActivity,
    )

    cls = _ActivateEmbargoActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls, **_OWNER_DECISION_FIELDS)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls, **_OWNER_DECISION_FIELDS)

    def test_accepts_inline_embargo_event(self) -> None:
        _assert_accepts_inline(
            self.cls,
            make(
                as_EmbargoEvent,
                context="urn:uuid:case-123",
                end_time=days_from_now(45),
            ),
            **_OWNER_DECISION_FIELDS,
        )


class TestRejectEmbargoProposalActivity:
    from vultron.wire.as2.vocab.activities.embargo import (
        _RejectEmbargoProposalActivity,
    )

    cls = _RejectEmbargoProposalActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls, **_OWNER_DECISION_FIELDS)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls, **_OWNER_DECISION_FIELDS)

    def test_accepts_inline_embargo_event(self) -> None:
        _assert_accepts_inline(
            self.cls,
            make(
                as_EmbargoEvent,
                context="urn:uuid:case-123",
                end_time=days_from_now(45),
            ),
            **_OWNER_DECISION_FIELDS,
        )


class TestAnnounceEmbargoActivity:
    from vultron.wire.as2.vocab.activities.embargo import (
        _AnnounceEmbargoActivity,
    )

    cls = _AnnounceEmbargoActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_embargo_event(self) -> None:
        _assert_accepts_inline(
            self.cls,
            make(
                as_EmbargoEvent,
                context="urn:uuid:case-123",
                end_time=days_from_now(45),
            ),
        )


class TestTerminateEmbargoActivity:
    from vultron.wire.as2.vocab.activities.embargo import (
        _TerminateEmbargoActivity,
    )

    cls = _TerminateEmbargoActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_embargo_event(self) -> None:
        _assert_accepts_inline(
            self.cls,
            make(
                as_EmbargoEvent,
                context="urn:uuid:case-123",
                end_time=days_from_now(45),
            ),
        )

    @pytest.mark.parametrize(
        "termination",
        [
            EmbargoTermination.end_time_reached(),
            EmbargoTermination(cause=FixDeployedCause()),
            EmbargoTermination.other(),
        ],
        ids=["end-time", "fix-deployed", "other"],
    )
    def test_carries_the_termination_on_the_terminated_embargo(
        self, termination: EmbargoTermination
    ) -> None:
        """ADR-0203: the termination, its cause included, travels on the
        ``TERMINATED`` embargo the ``Update`` carries (EMB-13-005)."""
        embargo = make(
            as_EmbargoEvent,
            context="urn:uuid:case-123",
            end_time=days_from_now(45),
            status=EmbargoRegisterStatus.TERMINATED,
            termination=termination,
        )
        activity = _make_activity(self.cls, embargo)
        assert activity.object_.status == EmbargoRegisterStatus.TERMINATED
        assert activity.object_.termination == termination

    def test_a_terminated_embargo_without_a_termination_is_refused(
        self,
    ) -> None:
        """A ``TERMINATED`` embargo must hold its termination (EMB-13-012)."""
        with pytest.raises(ValidationError, match="termination is required"):
            make(
                as_EmbargoEvent,
                context="urn:uuid:case-123",
                end_time=days_from_now(45),
                status=EmbargoRegisterStatus.TERMINATED,
            )


# ---------------------------------------------------------------------------
# Actor activities (actor.py)
# ---------------------------------------------------------------------------


class TestRecommendActorActivity:
    from vultron.wire.as2.vocab.activities.actor import _RecommendActorActivity

    cls = _RecommendActorActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_actor(self) -> None:
        _assert_accepts_inline(self.cls, make(as_Actor))


# ---------------------------------------------------------------------------
# as_CaseParticipant activities (case_participant.py)
# ---------------------------------------------------------------------------


class TestAddParticipantToCaseActivity:
    from vultron.wire.as2.vocab.activities.case_participant import (
        _AddParticipantToCaseActivity,
    )

    cls = _AddParticipantToCaseActivity
    # The case whose participant list the record joins (VAM-06-004), so a
    # refusal is about ``object_`` alone.
    fields = {
        "target": "https://example.org/cases/c1",
        "context": "https://example.org/cases/c1",
    }

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls, **self.fields)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls, **self.fields)

    def test_accepts_inline_participant(self) -> None:
        _assert_accepts_inline(
            self.cls, make(as_CaseParticipant), **self.fields
        )

    @pytest.mark.spec("VAM-06-004")
    @pytest.mark.parametrize("missing", ["target", "context"])
    def test_requires_the_case(self, missing: str) -> None:
        fields = {k: v for k, v in self.fields.items() if k != missing}
        with pytest.raises(ValidationError):
            _make_activity(self.cls, make(as_CaseParticipant), **fields)

    @pytest.mark.spec("VAM-06-004")
    @pytest.mark.parametrize("slot", ["target", "context"])
    def test_refuses_an_explicit_none_case(self, slot: str) -> None:
        fields = {**self.fields, slot: None}
        with pytest.raises(ValidationError, match=f"names its case in {slot}"):
            _make_activity(self.cls, make(as_CaseParticipant), **fields)


class TestAddStatusToParticipantActivity:
    from vultron.wire.as2.vocab.activities.case_participant import (
        _AddStatusToParticipantActivity,
    )

    cls = _AddStatusToParticipantActivity
    # A participant's status history and its case (ADR-0204), so a refusal
    # is about ``object_`` alone.
    fields = {
        "target": "https://example.org/cases/c1/participants/p1/statuses",
        "context": "https://example.org/cases/c1",
    }

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls, **self.fields)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls, **self.fields)

    def test_accepts_inline_participant_status(self) -> None:
        _assert_accepts_inline(self.cls, _participant_status(), **self.fields)


_MOVE_CASE = "https://example.org/cases/c1"


class TestReinstateParticipantActivity:
    """The Case Owner's ``Add(<Actor>, target=<case>)`` (ADR-0199)."""

    from vultron.wire.as2.vocab.activities.case_participant import (
        _ReinstateParticipantActivity,
    )

    cls = _ReinstateParticipantActivity
    fields = {"target": _MOVE_CASE}

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls, **self.fields)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls, **self.fields)

    def test_accepts_an_actor_reference(self) -> None:
        _assert_accepts_inline(self.cls, make(as_Actor), **self.fields)


class TestRemoveParticipantActivity:
    """The Case Owner's ``Remove(<Actor>, origin=<case>)`` (ADR-0199)."""

    from vultron.wire.as2.vocab.activities.case_participant import (
        _RemoveParticipantActivity,
    )

    cls = _RemoveParticipantActivity
    fields = {"origin": _MOVE_CASE}

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls, **self.fields)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls, **self.fields)

    def test_accepts_an_actor_reference(self) -> None:
        _assert_accepts_inline(self.cls, make(as_Actor), **self.fields)


# ---------------------------------------------------------------------------
# Sync activities (sync.py)
# ---------------------------------------------------------------------------


class TestAddLogEntryActivity:
    from vultron.wire.as2.vocab.activities.sync import (
        _AddLogEntryActivity,
    )
    from vultron.wire.as2.vocab.objects.case_ledger_entry import (
        as_CaseLedgerEntry,
    )

    cls = _AddLogEntryActivity

    def test_rejects_string(self) -> None:
        _assert_rejects_string(self.cls)

    def test_rejects_link(self) -> None:
        _assert_rejects_link(self.cls)

    def test_accepts_inline_log_entry(self) -> None:
        from vultron.wire.as2.vocab.objects.case_ledger_entry import (
            as_CaseLedgerEntry,
        )

        _assert_accepts_inline(
            self.cls,
            make(
                as_CaseLedgerEntry,
                context="https://example.org/cases/c1",
                log_object_id="https://example.org/cases/c1/events/e1",
                semantic_type="test_event",
                payload_snapshot={"id": "https://example.org/activities/a1"},
                received_at=ACT_AT,
                published=ACT_AT,
            ),
            target="https://example.org/cases/c1/ledger",
            context="https://example.org/cases/c1",
            in_reply_to="https://example.org/activities/a1",
        )


# ---------------------------------------------------------------------------
# Outbox handler integrity check (MV-09-002)
# ---------------------------------------------------------------------------


def _make_outbox_dl(activity: object) -> MagicMock:
    """Return a MagicMock DataLayer that returns *activity* for any read."""
    dl = MagicMock()
    dl.read.return_value = activity
    return dl


def test_handle_outbox_item_raises_on_bare_string_object(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """handle_outbox_item MUST raise VultronOutboxObjectIntegrityError when the
    sealed body's ``object`` is a bare string.  Nothing is expanded from the
    DataLayer: the handler relays the sealed body or refuses it (VM-08-003).

    Spec: MV-09-002
    """
    import json

    from vultron.adapters.outbox_sealed_body import (
        SealedOutboundBody,
        sealed_body_id,
    )

    activity_id = "urn:uuid:create-bare-object"
    sealed = SealedOutboundBody(
        id_=sealed_body_id(activity_id),
        activity_id=activity_id,
        body=json.dumps(
            {
                "id": activity_id,
                "type": "Create",
                "actor": ACTOR_ID,
                "to": [ACTOR_ID],
                "object": _STR_URI,
            }
        ),
    )

    dl = MagicMock()
    dl.read.side_effect = lambda id_: sealed if id_ == sealed.id_ else None

    emitter = AsyncMock()

    with pytest.raises(VultronOutboxObjectIntegrityError):
        asyncio.run(oh.handle_outbox_item(ACTOR_ID, activity_id, dl, emitter))
