"""Tests that each event class's named property aliases resolve to the correct
underlying base field on VultronEvent.

Each parametrized case populates the relevant source field(s) on an event
instance and asserts that every named alias returns the same value as its
backing base property.  Multi-alias classes are checked as a unit so a
copy/paste mistake in any property on the same class cannot pass undetected.
"""

from typing import Any

import pytest
from pydantic import ValidationError

from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import register
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import (
    TEST_SENDER_POSITION,
    named_case,
    named_note,
    received_event,
)
from vultron.core.models.activity import VultronActivity
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_preview import (
    CasePreview,
    PreviewedCaseReference,
    preview_em_state,
    preview_embargo_id,
)
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import EmDimension
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.events.actor import (
    AcceptCaseOwnershipTransferReceivedEvent,
    AcceptInviteActorToCaseReceivedEvent,
    InviteActorToCaseReceivedEvent,
    OfferCaseOwnershipTransferReceivedEvent,
    RejectCaseOwnershipTransferReceivedEvent,
    RejectInviteActorToCaseReceivedEvent,
    UndoCaseOwnershipTransferReceivedEvent,
)
from vultron.core.models.events.base import (
    MessageSemantics,
    VultronEvent,
)
from vultron.core.models.events.case import (
    AddReportToCaseReceivedEvent,
    CloseCaseReceivedEvent,
    CreateCaseReceivedEvent,
    DeferCaseReceivedEvent,
    EngageCaseReceivedEvent,
)
from vultron.core.models.events.case_participant import (
    AddCaseParticipantToCaseReceivedEvent,
    AnnounceAdmittedActReceivedEvent,
    ReinstateParticipantInCaseReceivedEvent,
    RemoveParticipantFromCaseReceivedEvent,
)
from vultron.core.models.events.embargo import (
    AcceptInviteToEmbargoOnCaseReceivedEvent,
    ActivateEmbargoOnCaseReceivedEvent,
    AnnounceEmbargoActivationReceivedEvent,
    AnnounceEmbargoTerminationReceivedEvent,
    RejectEmbargoProposalOnCaseReceivedEvent,
    RejectInviteToEmbargoOnCaseReceivedEvent,
    TerminateEmbargoOnCaseReceivedEvent,
)
from vultron.core.models.events.note import (
    AddNoteToCaseReceivedEvent,
    RemoveNoteFromCaseReceivedEvent,
)
from vultron.core.models.events.report import (
    AckReportReceivedEvent,
    CloseReportReceivedEvent,
    CreateReportReceivedEvent,
    InvalidateReportReceivedEvent,
    SubmitReportReceivedEvent,
    ValidateReportReceivedEvent,
)
from vultron.core.models.events.status import (
    AddCaseStatusToCaseReceivedEvent,
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.models.note import VultronNote
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.preview_object import is_loose_form_of
from vultron.core.models.report import VulnerabilityReport
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.wire.as2.factories import rm_invite_to_case_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Organization

# Shared required fields for all VultronEvent instances.
_ACT_ID = "https://example.org/activities/act-1"
_ACTOR_ID = "https://example.org/actors/alice"

# Fixed domain objects reused across test cases so identity checks are reliable.
_CASE_URI = "https://example.org/cases/c1"
_ACTOR_URI = "https://example.org/actors/alice"
_INVITEE_URI = "https://example.org/actors/bob"

_report = make(VulnerabilityReport, id_="https://example.org/reports/r1")
_case = make(VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=_CASE_URI)
_note = make(
    VultronNote,
    id_="https://example.org/notes/n1",
    content="test note",
)
_participant = make(
    CaseParticipant,
    id_="https://example.org/participants/p1",
    context=_CASE_URI,
    attributed_to=_ACTOR_URI,
)
_case_status = make(
    CaseStatus,
    id_="https://example.org/statuses/cs1",
    context=_CASE_URI,
    attributed_to=_ACTOR_URI,
)
_participant_status = make(
    ParticipantStatus,
    id_="https://example.org/statuses/ps1",
    context=_CASE_URI,
)
_embargo = make(
    EmbargoEvent,
    id_="https://example.org/embargoes/e1",
    context=_CASE_URI,
    end_time=days_from_now(45),
)
#: The embargo an ending ``Update`` carries: terminated, with its
#: termination (ADR-0203).
_terminated_embargo = _embargo.with_register_state(
    EmbargoRegisterStatus.TERMINATED,
    termination=EmbargoTermination.other(),
)
_activity = make(
    VultronActivity,
    id_="https://example.org/activities/offer-1",
    type_="Offer",
    actor=_ACTOR_URI,
)
_obj = make(CoreObject, id_="https://example.org/objects/o1")
#: The act an embargo Announce carries, as the extractor reaches core with it.
_announced_act = make(
    CoreObject, id_="https://example.org/activities/update-1", type_="Update"
)
#: The actor a Case Owner's removal or reinstatement names (ADR-0199).
_actor = make(CoreObject, id_="https://example.org/actors/carol")


#: The stub Invite's object as core receives it: the case's reference
#: carrying its preview (ADR-0205).
_previewed = make(
    PreviewedCaseReference,
    id_=_CASE_URI,
    type_="VulnerabilityCase",
    preview=make(
        CasePreview,
        id_="urn:uuid:case-preview",
        type_="CasePreview",
        summary="A case to join",
    ),
)


def _mk[E: VultronEvent](
    cls: type[E], semantic: MessageSemantics, **fields: Any
) -> E:
    """Construct an event with the required base fields and extra field overrides."""
    if "ledger_position" in cls.model_fields:
        fields.setdefault("ledger_position", TEST_SENDER_POSITION)
    return cls(
        semantic_type=semantic,
        activity_id=_ACT_ID,
        actor_id=_ACTOR_ID,
        **fields,
    )


# Each row: (event_class, semantic, field_kwargs, list of (alias, base_attr) pairs)
# All named aliases on multi-alias classes are verified in a single event
# instance to catch any cross-wiring bugs.
_CASES = [
    # ── report.py ────────────────────────────────────────────────────────────
    (
        CreateReportReceivedEvent,
        MessageSemantics.CREATE_REPORT,
        {"object_": _report},
        [("report_id", "object_id"), ("report", "object_")],
    ),
    (
        SubmitReportReceivedEvent,
        MessageSemantics.SUBMIT_REPORT,
        {"object_": _report},
        [("report_id", "object_id"), ("report", "object_")],
    ),
    (
        ValidateReportReceivedEvent,
        MessageSemantics.VALIDATE_REPORT,
        {"object_": _activity, "inner_object": _report},
        [
            ("offer_id", "object_id"),
            ("offer", "object_"),
            ("report_id", "inner_object_id"),
            ("report", "inner_object"),
        ],
    ),
    (
        InvalidateReportReceivedEvent,
        MessageSemantics.INVALIDATE_REPORT,
        {"object_": _activity, "inner_object": _report},
        [
            ("offer_id", "object_id"),
            ("offer", "object_"),
            ("report_id", "inner_object_id"),
            ("report", "inner_object"),
        ],
    ),
    (
        AckReportReceivedEvent,
        MessageSemantics.ACK_REPORT,
        {"object_": _activity, "inner_object": _report},
        [
            ("offer_id", "object_id"),
            ("offer", "object_"),
            ("report_id", "inner_object_id"),
            ("report", "inner_object"),
        ],
    ),
    (
        CloseReportReceivedEvent,
        MessageSemantics.CLOSE_REPORT,
        {"object_": _activity, "inner_object": _report},
        [
            ("offer_id", "object_id"),
            ("offer", "object_"),
            ("report_id", "inner_object_id"),
            ("report", "inner_object"),
        ],
    ),
    # ── case.py ───────────────────────────────────────────────────────────────
    (
        CreateCaseReceivedEvent,
        MessageSemantics.CREATE_CASE,
        {"object_": _case, "activity": _activity},
        [("case_id", "object_id"), ("case", "object_")],
    ),
    (
        EngageCaseReceivedEvent,
        MessageSemantics.ENGAGE_CASE,
        {"object_": _case},
        # Named by reference, so no case property (ADR-0165).
        [("case_id", "object_id")],
    ),
    (
        DeferCaseReceivedEvent,
        MessageSemantics.DEFER_CASE,
        {"object_": _case},
        # Named by reference, so no case property (ADR-0165).
        [("case_id", "object_id")],
    ),
    (
        AddReportToCaseReceivedEvent,
        MessageSemantics.ADD_REPORT_TO_CASE,
        {"object_": _report, "target": _case},
        [
            ("report_id", "object_id"),
            ("report", "object_"),
            ("case_id", "target_id"),
            ("case", "target"),
        ],
    ),
    (
        CloseCaseReceivedEvent,
        MessageSemantics.CLOSE_CASE,
        {"object_": _case},
        # Named by reference, so no case property (ADR-0165).
        [("case_id", "object_id")],
    ),
    # ── actor.py ──────────────────────────────────────────────────────────────
    (
        AcceptCaseOwnershipTransferReceivedEvent,
        MessageSemantics.ACCEPT_CASE_OWNERSHIP_TRANSFER,
        {"inner_object": _case},
        [("case_id", "inner_object_id")],
    ),
    (
        RejectCaseOwnershipTransferReceivedEvent,
        MessageSemantics.REJECT_CASE_OWNERSHIP_TRANSFER,
        {"object_": _activity, "inner_object": _case},
        [
            ("offer_id", "object_id"),
            ("offer", "object_"),
            ("case_id", "inner_object_id"),
        ],
    ),
    (
        UndoCaseOwnershipTransferReceivedEvent,
        MessageSemantics.UNDO_CASE_OWNERSHIP_TRANSFER,
        {"object_": _activity, "inner_object": _case},
        [
            ("proposal_id", "object_id"),
            ("proposal", "object_"),
            ("case_id", "inner_object_id"),
        ],
    ),
    (
        OfferCaseOwnershipTransferReceivedEvent,
        MessageSemantics.OFFER_CASE_OWNERSHIP_TRANSFER,
        {
            "activity": _activity,
            "object_": _case,
            "target": _obj,
        },
        [
            ("case_id", "object_id"),
            ("transferee_id", "target_id"),
        ],
    ),
    (
        AcceptInviteActorToCaseReceivedEvent,
        MessageSemantics.ACCEPT_INVITE_ACTOR_TO_CASE,
        {
            "object_": _activity,
            "inner_object": _previewed,
            "inner_target": _obj,
        },
        [
            ("invitee_id", "inner_target_id"),
            ("invitee", "inner_target"),
        ],
    ),
    (
        RejectInviteActorToCaseReceivedEvent,
        MessageSemantics.REJECT_INVITE_ACTOR_TO_CASE,
        {
            "object_": _activity,
            "activity": _activity,
            "inner_object": _previewed,
        },
        [
            ("invite_id", "object_id"),
            ("invite", "object_"),
        ],
    ),
    # ── case_participant.py ───────────────────────────────────────────────────
    # The record joins the list of the case its target names (CM-11-025).
    (
        AddCaseParticipantToCaseReceivedEvent,
        MessageSemantics.ADD_CASE_PARTICIPANT_TO_CASE,
        {"object_": _participant, "target": _case, "context": _obj},
        [
            ("participant_id", "object_id"),
            ("case_id", "target_id"),
        ],
    ),
    (
        ReinstateParticipantInCaseReceivedEvent,
        MessageSemantics.REINSTATE_PARTICIPANT_IN_CASE,
        {"object_": _actor, "target": _case},
        [
            ("participant_actor_id", "object_id"),
            ("case_id", "target_id"),
            ("case", "target"),
        ],
    ),
    (
        RemoveParticipantFromCaseReceivedEvent,
        MessageSemantics.REMOVE_PARTICIPANT_FROM_CASE,
        {"object_": _actor, "origin": _case},
        [
            ("participant_actor_id", "object_id"),
            ("case_id", "origin_id"),
            ("case", "origin"),
        ],
    ),
    (
        AnnounceAdmittedActReceivedEvent,
        MessageSemantics.ANNOUNCE_ADMITTED_ACT,
        {"object_": _activity, "context": _case},
        [
            ("admitted_act_id", "object_id"),
            ("case_id", "context_id"),
        ],
    ),
    # ── embargo.py ────────────────────────────────────────────────────────────
    (
        ActivateEmbargoOnCaseReceivedEvent,
        MessageSemantics.ACTIVATE_EMBARGO_ON_CASE,
        {"object_": _embargo, "context": _case},
        [
            ("embargo_id", "object_id"),
            ("embargo", "object_"),
            ("case_id", "context_id"),
            ("case", "context"),
        ],
    ),
    (
        RejectEmbargoProposalOnCaseReceivedEvent,
        MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE,
        {"object_": _embargo, "context": _case},
        [
            ("embargo_id", "object_id"),
            ("embargo", "object_"),
            ("case_id", "context_id"),
            ("case", "context"),
        ],
    ),
    (
        TerminateEmbargoOnCaseReceivedEvent,
        MessageSemantics.TERMINATE_EMBARGO_ON_CASE,
        {"object_": _terminated_embargo, "context": _case},
        [
            ("embargo_id", "object_id"),
            ("embargo", "object_"),
            ("case_id", "context_id"),
            ("case", "context"),
        ],
    ),
    (
        AnnounceEmbargoActivationReceivedEvent,
        MessageSemantics.ANNOUNCE_EMBARGO_ACTIVATION,
        {
            "object_": _announced_act,
            "inner_object": _embargo,
            "context": _case,
        },
        [
            ("announced_act_id", "object_id"),
            ("embargo_id", "inner_object_id"),
            ("embargo", "inner_object"),
            ("case_id", "context_id"),
            ("case", "context"),
        ],
    ),
    (
        AnnounceEmbargoTerminationReceivedEvent,
        MessageSemantics.ANNOUNCE_EMBARGO_TERMINATION,
        {
            "object_": _announced_act,
            "inner_object": _terminated_embargo,
            "context": _case,
        },
        [
            ("announced_act_id", "object_id"),
            ("embargo_id", "inner_object_id"),
            ("embargo", "inner_object"),
            ("case_id", "context_id"),
        ],
    ),
    (
        AcceptInviteToEmbargoOnCaseReceivedEvent,
        MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE,
        {
            "object_": _activity,
            "inner_object": _embargo,
            "inner_context": _case,
        },
        [
            ("invite_id", "object_id"),
            ("invite", "object_"),
            ("embargo_id", "inner_object_id"),
            ("embargo", "inner_object"),
            ("case_id", "inner_context_id"),
            ("case", "inner_context"),
        ],
    ),
    (
        RejectInviteToEmbargoOnCaseReceivedEvent,
        MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE,
        {
            "object_": _activity,
            "inner_object": _embargo,
            "inner_context": _case,
        },
        [("invite_id", "object_id"), ("invite", "object_")],
    ),
    # ── note.py ───────────────────────────────────────────────────────────────
    (
        AddNoteToCaseReceivedEvent,
        MessageSemantics.ADD_NOTE_TO_CASE,
        {"object_": _note, "target": _case},
        [
            ("note_id", "object_id"),
            ("note", "object_"),
            ("case_id", "target_id"),
            ("case", "target"),
        ],
    ),
    (
        RemoveNoteFromCaseReceivedEvent,
        MessageSemantics.REMOVE_NOTE_FROM_CASE,
        {"object_": _note, "origin": _case},
        [
            ("note_id", "object_id"),
            ("note", "object_"),
            ("case_id", "origin_id"),
            ("case", "origin"),
        ],
    ),
    # ── status.py ─────────────────────────────────────────────────────────────
    # A status Add names its case in context and its history in target
    # (ADR-0204); the history's owner is tested below.
    (
        AddCaseStatusToCaseReceivedEvent,
        MessageSemantics.ADD_CASE_STATUS_TO_CASE,
        {"object_": _case_status, "context": _case},
        [
            ("status_id", "object_id"),
            ("status", "object_"),
            ("case_id", "context_id"),
        ],
    ),
    (
        AddParticipantStatusToParticipantReceivedEvent,
        MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        {"object_": _participant_status, "context": _case},
        [
            ("status_id", "object_id"),
            ("status", "object_"),
            ("case_id", "context_id"),
        ],
    ),
]


@pytest.mark.spec("VAM-08-004")
def test_a_participant_status_names_the_owner_of_its_history() -> None:
    """ADR-0204: the participant is the owner of the target history."""
    history = make(CoreObject, id_=f"{_participant.id_}/statuses")
    event = _mk(
        AddParticipantStatusToParticipantReceivedEvent,
        MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        object_=_participant_status,
        target=history,
        context=_case,
    )
    assert event.participant_id == _participant.id_
    record = _mk(
        AddParticipantStatusToParticipantReceivedEvent,
        MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        object_=_participant_status,
        target=_participant,
        context=_case,
    )
    assert record.participant_id is None


@pytest.mark.spec("VAM-08-002")
def test_a_case_status_names_the_owner_of_its_history() -> None:
    history = make(CoreObject, id_=f"{_case.id_}/statuses")
    event = _mk(
        AddCaseStatusToCaseReceivedEvent,
        MessageSemantics.ADD_CASE_STATUS_TO_CASE,
        object_=_case_status,
        target=history,
        context=_case,
    )
    assert event.history_owner_id == event.case_id == _case.id_
    assert event.extends_its_case_history
    other = _mk(
        AddCaseStatusToCaseReceivedEvent,
        MessageSemantics.ADD_CASE_STATUS_TO_CASE,
        object_=_case_status,
        target=make(CoreObject, id_="https://example.org/cases/x/statuses"),
        context=_case,
    )
    assert not other.extends_its_case_history


@pytest.mark.parametrize(
    ("cls", "semantic", "fields", "alias_pairs"),
    _CASES,
    ids=[c[0].__name__ for c in _CASES],
)
def test_named_aliases_resolve_to_correct_base_fields(
    cls: type[VultronEvent],
    semantic: MessageSemantics,
    fields: dict,
    alias_pairs: list[tuple[str, str]],
) -> None:
    """Each named alias must return the same value as its backing base field."""
    event = _mk(cls, semantic, **fields)
    for alias, base in alias_pairs:
        alias_val = getattr(event, alias)
        base_val = getattr(event, base)
        assert alias_val == base_val, (
            f"{cls.__name__}.{alias} should equal .{base}, "
            f"but got {alias_val!r} vs {base_val!r}"
        )


@pytest.mark.parametrize(
    ("cls", "semantic", "alias_names"),
    [
        (
            CreateReportReceivedEvent,
            MessageSemantics.CREATE_REPORT,
            ["report_id", "report"],
        ),
        (
            SubmitReportReceivedEvent,
            MessageSemantics.SUBMIT_REPORT,
            ["report_id", "report"],
        ),
    ],
    ids=lambda x: x.__name__ if hasattr(x, "__name__") else str(x),
)
def test_aliases_return_none_when_backing_field_is_absent(
    cls: type[VultronEvent], semantic: MessageSemantics, alias_names: list[str]
) -> None:
    """Named aliases must return None when the backing VultronEvent field is not set."""
    event = _mk(cls, semantic)
    for alias in alias_names:
        assert getattr(event, alias) is None, (
            f"{cls.__name__}.{alias} should be None when backing field is absent"
        )


type _StubInviteEvent = type[
    InviteActorToCaseReceivedEvent
    | AcceptInviteActorToCaseReceivedEvent
    | RejectInviteActorToCaseReceivedEvent
]

_STUB_CASES = [
    (
        InviteActorToCaseReceivedEvent,
        MessageSemantics.INVITE_ACTOR_TO_CASE,
        {"activity": _activity, "object_": _previewed, "target": _obj},
        "object_",
    ),
    (
        AcceptInviteActorToCaseReceivedEvent,
        MessageSemantics.ACCEPT_INVITE_ACTOR_TO_CASE,
        {
            "object_": _activity,
            "inner_object": _previewed,
            "inner_target": _obj,
        },
        "inner_object",
    ),
    (
        RejectInviteActorToCaseReceivedEvent,
        MessageSemantics.REJECT_INVITE_ACTOR_TO_CASE,
        {
            "object_": _activity,
            "activity": _activity,
            "inner_object": _previewed,
        },
        "inner_object",
    ),
]


@pytest.mark.spec("CM-11-003")
@pytest.mark.parametrize(
    ("cls", "semantic", "fields", "slot"),
    _STUB_CASES,
    ids=[c[0].__name__ for c in _STUB_CASES],
)
def test_stub_invite_case_id_is_the_id_its_object_names(
    cls: _StubInviteEvent,
    semantic: MessageSemantics,
    fields: dict[str, CoreObject | PreviewedCaseReference | VultronActivity]
    | dict[str, PreviewedCaseReference | VultronActivity],
    slot: str,
) -> None:
    """``case_id`` is the id of the (nested) Invite's ``object``, the case's
    previewed reference (ADR-0205)."""
    event = _mk(cls, semantic, **fields)
    assert event.case_id == _CASE_URI
    assert getattr(event, f"{slot.rstrip('_')}_id") == _CASE_URI


@pytest.mark.spec("CM-11-003")
@pytest.mark.parametrize(
    ("cls", "semantic", "fields", "slot"),
    _STUB_CASES,
    ids=[c[0].__name__ for c in _STUB_CASES],
)
def test_an_invite_naming_no_case_is_refused(
    cls: _StubInviteEvent,
    semantic: MessageSemantics,
    fields: dict[str, CoreObject | PreviewedCaseReference | VultronActivity]
    | dict[str, PreviewedCaseReference | VultronActivity],
    slot: str,
) -> None:
    """An event whose Invite names no case in its ``object`` refuses it, as
    it requires its case (ARCH-10-001)."""
    with pytest.raises(ValidationError, match="missing its required case_id"):
        _mk(cls, semantic, **{k: v for k, v in fields.items() if k != slot})


def _received_stub_invite(
    case: VulnerabilityCase,
) -> InviteActorToCaseReceivedEvent:
    """The event a receiver extracts from the stub Invite for *case*."""
    invite = rm_invite_to_case_activity(
        make(as_Organization, id_=_INVITEE_URI),
        case=case,
        embargo_obj=case.active_embargo,
        actor=_ACTOR_URI,
        to=[_INVITEE_URI],
        at=authored_at(),
    )
    event = received_event(invite)
    assert isinstance(event, InviteActorToCaseReceivedEvent)
    return event


@pytest.mark.spec("CM-17-010")
@pytest.mark.spec("CM-17-002")
@pytest.mark.spec("CM-17-013")
def test_the_stub_invite_event_carries_the_case_preview() -> None:
    """The preview's content reaches core with the case its reference names
    (ADR-0205): no embargo, then an embargo in force."""
    bare = make(
        VulnerabilityCase,
        id_=_CASE_URI,
        name="A case",
        attributed_to=_ACTOR_URI,
        stub_summary="A case to join",
    )
    event = _received_stub_invite(bare)
    assert event.case_id == _CASE_URI
    assert event.invitee_id == _INVITEE_URI
    assert event.preview is not None
    assert event.preview.summary == "A case to join"
    assert event.preview.attributed_to == _ACTOR_URI
    assert event.preview.embargo_register is None
    assert preview_em_state(event.preview) is EM.NONE

    embargo = make(EmbargoEvent, context=_CASE_URI, end_time=days_from_now(30))
    embargoed = make(
        VulnerabilityCase,
        id_=_CASE_URI,
        name="A case",
        attributed_to=_ACTOR_URI,
        stub_summary="A case to join",
        case_statuses=[
            make(
                CaseStatus,
                context=_CASE_URI,
                attributed_to=_ACTOR_URI,
                em=EmDimension(state=EM.ACTIVE),
            )
        ],
        embargo_register=register(active=embargo),
    )
    preview = _received_stub_invite(embargoed).preview
    assert preview is not None
    # A preview holds what it shows in loose forms (ADR-0217).
    shown_register = preview.embargo_register
    assert isinstance(shown_register, list)
    (entry,) = shown_register
    assert is_loose_form_of(entry, EmbargoEvent)
    assert preview_embargo_id(preview) == embargo.id_
    assert preview_em_state(preview) is EM.ACTIVE


@pytest.mark.spec("SYNC-18-007")
@pytest.mark.parametrize(
    ("log_index", "expected"),
    [(-1, ""), (3, "b" * 64)],
    ids=["empty-ledger", "an-entry"],
)
def test_a_stamped_events_accepted_hash(log_index: int, expected: str) -> None:
    """Every stamped event names the last entry its sender accepted, ``""``
    when the sender holds none, as a ``Read`` of the ledger at -1 does
    (SYNC-16-027)."""
    from vultron.core.models.events.note import AddNoteToCaseReceivedEvent
    from vultron.core.models.ledger_position import LedgerPosition

    event = AddNoteToCaseReceivedEvent(
        activity_id="https://example.org/activities/add-note",
        actor_id="https://example.org/actors/sender",
        ledger_position=LedgerPosition(
            log_index=log_index, entry_hash="b" * 64
        ),
        object_=named_note("https://example.org/notes/n"),
        target=named_case("https://example.org/cases/c"),
    )

    assert event.last_accepted_hash == expected
