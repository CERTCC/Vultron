"""Tests for vultron.wire.as2.extractor."""

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest

from test.support.case_owner import CASE_OWNER_ID
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import extract_stamped, stamped
from vultron.core.models._helpers import URN_UUID_PREFIX, _as_id
from vultron.core.models.dimensions import (
    VfDimension,
)
from vultron.core.models.events import AnyReceivedEvent, MessageSemantics
from vultron.semantic_registry import (
    SEMANTIC_REGISTRY,
    extract_event,
    find_matching_semantics,
)
from vultron.wire.as2.extractor import (
    ActivityPattern,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
    as_Offer,
)


@pytest.mark.spec("VAM-01-007")
def test_find_matching_semantics_returns_unknown_for_unmatched_activity() -> (
    None
):
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.base.objects.actors import as_Actor

    # Create + Actor has no matching pattern (conservative string matching
    # means only explicit typed objects trigger pattern skips)
    actor = make(as_Actor, name="test-actor")
    activity = make(
        as_Create,
        actor="https://example.org/alice",
        object_=actor,
    )
    result = find_matching_semantics(activity)
    assert result == MessageSemantics.UNKNOWN


@pytest.mark.spec("SE-02-001")
@pytest.mark.spec("SE-02-002")
@pytest.mark.spec("VAM-02-001")
def test_find_matching_semantics_returns_correct_semantics_for_create_report() -> (
    None
):
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(as_VulnerabilityReport, name="VR-001", content="test report")
    activity = make(
        as_Create,
        actor="https://example.org/finder",
        object_=report,
    )
    result = find_matching_semantics(activity)
    assert result == MessageSemantics.CREATE_REPORT


@pytest.mark.spec("SE-03-001")
def test_all_message_semantics_except_unknown_have_patterns() -> None:
    _no_pattern_sentinels = {
        MessageSemantics.UNKNOWN,
        MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT,
    }
    missing = [
        e.semantics
        for e in SEMANTIC_REGISTRY
        if e.semantics not in _no_pattern_sentinels and e.pattern is None
    ]
    assert not missing, f"Missing patterns for: {missing}"


@pytest.mark.spec("SE-01-001")
def test_activity_pattern_match_returns_false_for_wrong_activity_type() -> (
    None
):
    from vultron.wire.as2.enums import (
        as_ObjectType as AOtype,
        as_TransitiveActivityType as TAtype,
    )
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )

    pattern = ActivityPattern(activity_=TAtype.ADD, object_=AOtype.NOTE)
    activity = make(
        as_Create,
        actor="https://example.org/alice",
        object_="https://example.org/notes/1",
    )
    assert not pattern.match(activity)


# --- wire-to-domain round-trip tests for new fields ---


@pytest.mark.spec("VAM-02-001")
@pytest.mark.spec("SE-01-002")
def test_extract_intent_report_pass_through_fields() -> None:
    """New VulnerabilityReport fields (summary, url, media_type, published, updated)
    survive extraction."""
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    now = datetime.now(UTC)
    report = make(
        as_VulnerabilityReport,
        name="VR-001",
        summary="Brief summary",
        content="Full content",
        url="https://example.org/reports/vr-001",
        media_type="text/plain",
        attributed_to="https://example.org/alice",
        context="https://example.org/cases/1",
        published=now,
        updated=now,
    )
    activity = make(
        as_Create, actor="https://example.org/alice", object_=report
    )
    event = extract_stamped(activity)

    r = cast(Any, event).report
    assert r is not None
    assert r.summary == "Brief summary"
    assert r.url == "https://example.org/reports/vr-001"
    assert r.media_type == "text/plain"
    assert r.published == now
    assert r.updated == now


@pytest.mark.spec("VAM-03-001")
def test_extract_intent_case_pass_through_fields() -> None:
    """New VulnerabilityCase fields (published, updated) survive extraction."""
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    now = datetime.now(UTC)
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        name="CASE-001",
        summary="Case summary",
        published=now,
        updated=now,
    )
    activity = make(as_Create, actor="https://example.org/alice", object_=case)
    event = extract_stamped(activity)

    c = cast(Any, event).case
    assert c is not None
    assert c.published == now
    assert c.updated == now


@pytest.mark.spec("AKM-02-004")
def test_extract_reads_inline_reports_from_their_wire_name() -> None:
    """A delivered case carrying its report inline under
    ``vulnerabilityReports`` names that report (#6046)."""
    from test.support.received import received_event
    from vultron.core.models.report import VulnerabilityReport
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    report = make(
        VulnerabilityReport,
        id_="https://example.org/reports/r-inline",
        name="FDR",
        content="x",
    )
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        vulnerability_reports=[report],
    )
    activity = make(as_Create, actor="https://example.org/alice", object_=case)
    event = received_event(activity)

    body = event.received_body()
    [carried] = body["object"]["vulnerabilityReports"]
    assert carried["id"] == report.id_
    assert "vulnerability_reports" not in body["object"]
    c = cast(Any, event).case
    assert c is not None
    assert [_as_id(r) for r in c.vulnerability_reports] == [report.id_]


def test_extract_refuses_a_case_object_naming_no_owner() -> None:
    """A case that reaches extraction without an owner is refused, not promoted.

    The parse edge already refuses one (ADR-0032); extraction names the fault
    rather than handing core an ownerless case (ARCH-10-001).
    """
    from vultron.wire.as2.errors import VultronParseValidationError
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    ownerless = as_VulnerabilityCase.model_construct(
        id_="https://example.org/cases/ownerless",
        type_="VulnerabilityCase",
        attributed_to=None,
    )
    activity = make(
        as_Create, actor="https://example.org/alice", object_=ownerless
    )

    with pytest.raises(VultronParseValidationError, match="names no owner"):
        extract_stamped(activity)


@pytest.mark.spec("SYNC-16-019")
def test_extract_refuses_a_case_object_naming_no_ledger_position() -> None:
    """A case that reaches extraction without a ledger position is refused.

    The parse edge already refuses one (SYNC-16-019); extraction names the
    fault rather than handing core a case it would start at its empty ledger.
    """
    from vultron.wire.as2.errors import VultronParseValidationError
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    unpositioned = as_VulnerabilityCase.model_construct(
        id_="https://example.org/cases/unpositioned",
        type_="VulnerabilityCase",
        attributed_to=CASE_OWNER_ID,
        ledger_position=None,
    )
    activity = make(
        as_Create, actor="https://example.org/alice", object_=unpositioned
    )

    with pytest.raises(
        VultronParseValidationError, match="names no ledger position"
    ):
        extract_stamped(activity)


@pytest.mark.spec("VAM-05-005")
def test_extract_intent_embargo_pass_through_fields() -> None:
    """New EmbargoEvent fields (published, updated) survive extraction."""
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Invite,
    )
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

    now = datetime.now(UTC)
    embargo = make(
        as_EmbargoEvent,
        context="https://example.org/cases/1",
        published=now,
        updated=now,
        end_time=days_from_now(45),
    )
    # InviteToEmbargoOnCase pattern: Invite + EVENT + target=ACTOR
    # + context=VULNERABILITY_CASE (ADR-0205)
    activity = make(
        as_Invite,
        actor="https://example.org/alice",
        object_=embargo,
        to=["https://example.org/bob"],
        target="https://example.org/bob",
        context="https://example.org/cases/1",
    )
    event = extract_stamped(activity)

    assert event.semantic_type is MessageSemantics.INVITE_TO_EMBARGO_ON_CASE
    e = cast(Any, event.object_)
    assert e is not None
    assert e.published == now
    assert e.updated == now


@pytest.mark.spec("CM-23-016")
def test_extract_intent_embargo_keeps_its_descriptive_fields() -> None:
    """An embargo's content and summary survive extraction (#4782).

    The CASE_MANAGER stores the embargo it extracts, while replicas copy
    the one its committed entry carries; dropping a field here made the two
    differ.
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Invite,
    )
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

    embargo = make(
        as_EmbargoEvent,
        context="https://example.org/cases/1",
        content="Terms",
        summary="Thirty days",
        end_time=days_from_now(30),
    )
    activity = make(
        as_Invite,
        actor="https://example.org/alice",
        object_=embargo,
        context="https://example.org/cases/1",
    )
    event = extract_stamped(activity)

    e = cast(Any, event.object_)
    assert e is not None
    assert (e.content, e.summary) == ("Terms", "Thirty days")
    assert e.model_dump() == embargo.model_dump()


@pytest.mark.spec("VAM-07-002")
def test_extract_intent_note_pass_through_fields() -> None:
    """New VultronNote fields (summary, url) survive extraction."""
    from vultron.wire.as2.factories import add_note_to_case_activity
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    note = make(
        as_Note,
        name="Note title",
        summary="Note summary",
        content="Note body",
        url="https://example.org/notes/1",
        attributed_to="https://example.org/alice",
        context="https://example.org/cases/1",
    )
    activity = add_note_to_case_activity(
        note,
        actor="https://example.org/alice",
        target="https://example.org/cases/1",
        at=authored_at(),
    )
    event = extract_stamped(activity)

    n = cast(Any, event).note
    assert n is not None
    assert n.summary == "Note summary"
    assert n.url == "https://example.org/notes/1"


@pytest.mark.spec("SE-01-002")
def test_extract_intent_activity_origin_field() -> None:
    """New VultronActivity.origin field is populated from the wire activity."""
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(as_VulnerabilityReport, name="VR-001", content="test")
    activity = make(
        as_Create,
        actor="https://example.org/alice",
        object_=report,
        origin="https://example.org/cases/original",
    )
    event = extract_stamped(activity)

    assert event.activity is not None
    assert event.activity.origin == "https://example.org/cases/original"


@pytest.mark.spec("CLP-15-004")
def test_extract_intent_preserves_sender_published_timestamp() -> None:
    """The sender's claimed ``published`` survives the wire→core boundary.

    ``_build_activity_snapshot`` used to omit ``published``, so
    ``VultronActivity.published`` fell back to ``default_factory=now_utc`` — the
    *receiver's* clock.  That silently destroyed the only evidence of when the
    sender says the event happened, and left the CLP-14-007/008
    commit-boundary guards comparing the receiver's clock against itself, so
    neither could ever fire (ISSUE-3149).
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    claimed = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)
    report = make(as_VulnerabilityReport, name="VR-001", content="test")
    activity = make(
        as_Create,
        actor="https://example.org/alice",
        object_=report,
        published=claimed,
    )
    event = extract_stamped(activity)

    assert event.activity is not None
    assert event.activity.published == claimed


@pytest.mark.spec("VAM-06-005")
def test_extract_intent_participant_case_roles() -> None:
    """CaseParticipant.case_roles is populated from the wire as_CaseParticipant."""
    from vultron.enums.roles import CVDRole
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Update,
    )
    from vultron.wire.as2.vocab.objects.case_participant import (
        as_CaseParticipant,
    )

    participant = make(
        as_CaseParticipant,
        attributed_to="https://example.org/alice",
        context="https://example.org/cases/1",
    )
    object.__setattr__(participant, "case_roles", [CVDRole.VENDOR])
    # UpdateCaseParticipant pattern: Update + CASE_PARTICIPANT
    activity = make(
        as_Update,
        actor="https://example.org/alice",
        object_=participant,
        context="https://example.org/cases/1",
    )
    event = extract_stamped(activity)

    p = cast(Any, event).object_
    assert p is not None
    assert CVDRole.VENDOR in p.case_roles


@pytest.mark.spec("VAM-08-002")
def test_extract_intent_case_status_name() -> None:
    """as_CaseStatus.name is populated from the wire as_CaseStatus."""
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Add,
    )
    from vultron.wire.as2.vocab.objects.case_status import as_CaseStatus

    cs = make(as_CaseStatus, context="https://example.org/cases/1")
    # AddCaseStatusToCase pattern: Add(CaseStatus, target=<case>/statuses),
    # context the case (ADR-0204)
    activity = make(
        as_Add,
        actor="https://example.org/alice",
        object_=cs,
        target="https://example.org/cases/1/statuses",
        context="https://example.org/cases/1",
    )
    event = extract_stamped(activity)

    s = cast(Any, event).status
    assert s is not None
    assert s.name == cs.name


@pytest.mark.spec("VAM-08-004")
def test_extract_intent_participant_status_vf_state() -> None:
    """The vf dimension is extracted onto the core ParticipantStatus (ADR-0075)."""
    from vultron.core.states.cs import CS_vf
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Add,
    )
    from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus

    ps = make(
        as_ParticipantStatus,
        context="https://example.org/cases/1",
        vf=VfDimension(state=CS_vf.Vf),
    )
    activity = make(
        as_Add,
        actor="https://example.org/alice",
        object_=ps,
        target="https://example.org/cases/1/participants/alice/statuses",
        context="https://example.org/cases/1",
    )
    event = extract_stamped(activity)

    s = cast(Any, event).status
    assert s is not None
    assert s.vf.state == CS_vf.Vf


@pytest.mark.spec("VAM-08-004")
def test_extract_intent_participant_status_rm_and_d() -> None:
    """The rm and d dimensions are extracted onto the core ParticipantStatus."""
    from vultron.core.models.dimensions import DDimension, RmDimension
    from vultron.core.states.cs import CS_d
    from vultron.core.states.rm import RM
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Add,
    )
    from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus

    ps = make(
        as_ParticipantStatus,
        context="https://example.org/cases/1",
        rm=RmDimension(state=RM.RECEIVED),
        d=DDimension(state=CS_d.D),
    )
    activity = make(
        as_Add,
        actor="https://example.org/alice",
        object_=ps,
        target="https://example.org/cases/1/participants/alice/statuses",
        context="https://example.org/cases/1",
    )
    event = extract_stamped(activity)

    s = cast(Any, event).status
    assert s is not None
    assert s.rm.state == RM.RECEIVED
    assert s.d.state == CS_d.D


# ---------------------------------------------------------------------------
# RSVP deadline extraction for InviteToEmbargoOnCase (issue #2211)
# ---------------------------------------------------------------------------


def _make_embargo_invite(
    end_time: datetime | None = None,
    embargo_end: datetime | None = None,
    published: datetime | None = None,
) -> as_Invite:
    """Build an Invite(EmbargoEvent) with optional activity-level end_time.

    The invited embargo ends *embargo_end* (default: 90 days out).
    """
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Invite,
    )
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    embargo = make(
        as_EmbargoEvent,
        context="https://example.org/cases/1",
        end_time=embargo_end or datetime.now(tz=UTC) + timedelta(days=90),
    )
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/1",
    )
    kwargs = {
        "object_": embargo,
        "context": case,
        "actor": "https://example.org/alice",
        # The invitee, named in target (ADR-0205).
        "to": [CASE_OWNER_ID],
        "target": CASE_OWNER_ID,
    }
    if end_time is not None:
        kwargs["end_time"] = end_time
    if published is not None:
        kwargs["published"] = published
    return make(as_Invite, **kwargs)


@pytest.mark.spec("CM-28-001")
def test_invite_rsvp_deadline_extracted_when_present() -> None:
    """AC-2: activity-level end_time is extracted as rsvp_deadline on the event."""
    deadline = datetime.now(tz=UTC) + timedelta(days=5)
    invite = _make_embargo_invite(end_time=deadline)
    event = extract_stamped(invite)

    assert hasattr(event, "rsvp_deadline")
    ev = cast(Any, event)
    assert ev.rsvp_deadline is not None
    # rsvp_deadline carries the invite end_time, NOT the nested embargo end_time
    assert ev.rsvp_deadline == deadline.astimezone(UTC)


@pytest.mark.spec("EP-07-001")
def test_invite_rsvp_deadline_defaults_to_policy_window_when_no_end_time() -> (
    None
):
    """No Invite.end_time → the 7-day policy window from ``published``."""
    published = datetime.now(tz=UTC)
    invite = _make_embargo_invite(end_time=None, published=published)
    event = extract_stamped(invite)

    assert cast(Any, event).rsvp_deadline == published + timedelta(days=7)


@pytest.mark.spec("CM-28-002")
@pytest.mark.spec("EP-07-001")
def test_extract_event_honours_custom_default_rsvp_window() -> None:
    published = datetime.now(tz=UTC)
    invite = _make_embargo_invite(end_time=None, published=published)
    event = extract_stamped(invite, default_rsvp_window=timedelta(days=10))

    assert cast(Any, event).rsvp_deadline == published + timedelta(days=10)


@pytest.mark.spec("CM-28-001")
@pytest.mark.spec("CM-28-018")
def test_invite_rsvp_deadline_distinct_from_embargo_end_time() -> None:
    """AC-2: invite.end_time and invite.object_.end_time are distinct fields."""
    rsvp = datetime.now(tz=UTC) + timedelta(days=5)
    invite = _make_embargo_invite(end_time=rsvp)
    event = extract_stamped(invite)

    # The nested embargo's end_time is on the activity's object_, not rsvp_deadline
    ev = cast(Any, event)
    assert ev.rsvp_deadline == rsvp.astimezone(UTC)
    # The embargo expiry is on event.activity.object_.end_time (90 days out)
    embargo_end_time = getattr(
        getattr(ev.activity, "object_", None), "end_time", None
    )
    assert embargo_end_time is not None
    assert embargo_end_time != ev.rsvp_deadline


@pytest.mark.spec("EP-07-003")
def test_invite_rsvp_deadline_clamped_when_below_floor() -> None:
    """AC-5: sub-floor rsvp_deadline is clamped up (not rejected)."""
    # end_time is in the past / far below the 72h floor
    past_deadline = datetime.now(tz=UTC) - timedelta(hours=1)
    invite = _make_embargo_invite(end_time=past_deadline)
    event = extract_stamped(invite)

    ev = cast(Any, event)
    assert ev.rsvp_deadline is not None
    # Clamped up: deadline is >= now (was in the past)
    assert ev.rsvp_deadline > datetime.now(tz=UTC)


@pytest.mark.spec("CM-28-021")
def test_invite_rsvp_deadline_normalized_when_naive_end_time() -> None:
    """CM-28-021: naive end_time is normalised to UTC at the wire edge (ADR-0032).

    Previously the extractor rejected naive end_time as malformed (→ rsvp_deadline=None).
    ADR-0032's validate_datetime now normalises naive datetimes to UTC before
    they reach the extractor, so a naive input produces a valid UTC rsvp_deadline.
    """

    naive_deadline = datetime.now() + timedelta(days=5)  # noqa: DTZ005 — deliberately naive
    assert naive_deadline.tzinfo is None
    invite = _make_embargo_invite(end_time=naive_deadline)
    # validate_datetime normalises naive → UTC; invite.end_time is now UTC-aware
    assert invite.end_time is not None
    assert invite.end_time.tzinfo is not None

    event = extract_stamped(invite)

    assert hasattr(event, "rsvp_deadline")
    rsvp = cast(Any, event).rsvp_deadline
    assert rsvp is not None
    assert rsvp.tzinfo == UTC


@pytest.mark.spec("EP-07-003")
def test_invite_rsvp_deadline_clamped_uses_custom_min_rsvp_window() -> None:
    """EP-07-003: extract_intent uses the caller-supplied min_rsvp_window for clamping."""
    from vultron.semantic_registry import find_matching_semantics, lookup_entry
    from vultron.wire.as2.extractor._extract import extract_intent

    # deadline 5 days out: above 72 h default floor, but below 10-day custom floor
    deadline = datetime.now(tz=UTC) + timedelta(days=5)
    invite = stamped(_make_embargo_invite(end_time=deadline))

    semantics = find_matching_semantics(invite)
    entry = lookup_entry(semantics)
    event = extract_intent(
        invite,
        semantics=semantics,
        event_class=entry.event_class,
        include_activity=entry.include_activity,
        min_rsvp_window=timedelta(days=10),
    )

    ev = cast(Any, event)
    assert ev.rsvp_deadline is not None
    # Clamped to 10-day floor — must be strictly greater than 5-day deadline
    assert ev.rsvp_deadline > deadline.astimezone(UTC)


@pytest.mark.spec("EP-07-003")
def test_extract_event_honours_custom_min_rsvp_window() -> None:
    """AC-2 (#3045): extract_stamped() forwards min_rsvp_window to extract_intent.

    Before the fix extract_stamped() had no min_rsvp_window parameter and always
    applied the 72 h default floor, regardless of actor configuration.
    """
    # deadline 5 days out: above 72 h default, but below the 10-day custom floor
    deadline = datetime.now(tz=UTC) + timedelta(days=5)
    invite = _make_embargo_invite(end_time=deadline)

    event = extract_stamped(invite, min_rsvp_window=timedelta(days=10))

    ev = cast(Any, event)
    assert ev.rsvp_deadline is not None
    # Clamped to 10-day floor — must be strictly greater than 5-day deadline
    assert ev.rsvp_deadline > deadline.astimezone(UTC), (
        "extract_stamped() must apply the caller-supplied min_rsvp_window,"
        " not always use the 72 h default (#3045)"
    )


# --- RSVP deadline bounded by the embargo's end (issue #3391) ---


@pytest.mark.spec("EP-07-006")
@pytest.mark.spec("EP-07-011")
def test_invite_on_day_28_of_30_day_embargo_gets_two_day_window(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The 7-day policy window and the 72 h minimum both yield to the end."""
    published = datetime.now(tz=UTC)
    embargo_end = published + timedelta(days=2)
    invite = _make_embargo_invite(
        end_time=None, embargo_end=embargo_end, published=published
    )

    with caplog.at_level(logging.INFO):
        event = extract_stamped(invite)

    assert cast(Any, event).rsvp_deadline == embargo_end
    assert any("EP-07-006" in r.getMessage() for r in caplog.records)


@pytest.mark.spec("CM-28-002")
@pytest.mark.spec("EP-07-006")
def test_explicit_deadline_after_embargo_end_is_clamped_down(
    caplog: pytest.LogCaptureFixture,
) -> None:
    published = datetime.now(tz=UTC)
    embargo_end = published + timedelta(days=10)
    invite = _make_embargo_invite(
        end_time=published + timedelta(days=20),
        embargo_end=embargo_end,
        published=published,
    )

    with caplog.at_level(logging.INFO):
        event = extract_stamped(invite)

    assert cast(Any, event).rsvp_deadline == embargo_end
    messages = [r.getMessage() for r in caplog.records]
    assert any(
        "EP-07-006" in m
        and "Invite.end_time" in m
        and "https://example.org/alice" in m
        for m in messages
    )


@pytest.mark.spec("EP-07-002")
@pytest.mark.spec("EP-07-003")
def test_minimum_is_the_remaining_embargo_when_shorter_than_72_hours(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A 12-hour embargo gets a 12-hour window, not a raise to 72 h."""
    published = datetime.now(tz=UTC)
    embargo_end = published + timedelta(hours=12)
    invite = _make_embargo_invite(
        end_time=published + timedelta(hours=1),
        embargo_end=embargo_end,
        published=published,
    )

    with caplog.at_level(logging.INFO):
        event = extract_stamped(invite)

    assert cast(Any, event).rsvp_deadline == embargo_end
    assert any("EP-07-003" in r.getMessage() for r in caplog.records)


@pytest.mark.spec("EP-07-003")
@pytest.mark.spec("EP-07-005")
def test_clamp_up_is_logged_with_both_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    published = datetime.now(tz=UTC)
    requested = published + timedelta(hours=1)
    invite = _make_embargo_invite(end_time=requested, published=published)

    with caplog.at_level(logging.INFO):
        event = extract_stamped(invite)

    effective = cast(Any, event).rsvp_deadline
    assert effective == published + timedelta(hours=72)
    assert any(
        "EP-07-003" in r.getMessage()
        and requested.isoformat() in r.getMessage()
        and effective.isoformat() in r.getMessage()
        for r in caplog.records
    )


@pytest.mark.spec("EP-07-005")
def test_unclamped_deadline_logs_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    published = datetime.now(tz=UTC)
    invite = _make_embargo_invite(
        end_time=published + timedelta(days=5), published=published
    )

    with caplog.at_level(logging.INFO):
        extract_stamped(invite)

    assert not any("rsvp_deadline" in r.getMessage() for r in caplog.records)


@pytest.mark.spec("EP-07-004")
def test_sub_minimum_deadline_is_not_rejected() -> None:
    """A deadline already past is clamped, and the invite still extracts."""
    published = datetime.now(tz=UTC)
    invite = _make_embargo_invite(
        end_time=published - timedelta(days=1), published=published
    )

    event = extract_stamped(invite)

    assert event.semantic_type == MessageSemantics.INVITE_TO_EMBARGO_ON_CASE
    assert cast(Any, event).rsvp_deadline == published + timedelta(hours=72)


@pytest.mark.spec("EP-07-004")
@pytest.mark.spec("EP-07-006")
def test_naive_embargo_end_is_read_as_utc_not_rejected() -> None:
    """A nested embargo end without an offset is taken as UTC.

    The wire edge normalises the activity's own datetimes but not the nested
    embargo's, so a naive value reaches the clamp and must not raise there.
    """
    published = datetime.now(tz=UTC).replace(microsecond=0)
    naive_end = (published + timedelta(days=2)).replace(tzinfo=None)
    invite = _make_embargo_invite(embargo_end=naive_end, published=published)

    event = extract_stamped(invite)

    assert cast(Any, event).rsvp_deadline == published + timedelta(days=2)


@pytest.mark.spec("CS-13-002")
def test_extracting_an_embargo_invite_reads_no_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Extraction carries the sender's times and reads no clock (ADR-0176).

    A seeded clock steps on every read, so a read during extraction would
    move it; the next read after extraction must still be its first step.
    Even a backdated invite, whose deadline is already past, is judged later
    by the handler at the act's instant, not here.
    """
    from vultron.core.models._helpers import clock

    published = datetime.now(tz=UTC) - timedelta(days=30)
    invite = stamped(
        _make_embargo_invite(
            end_time=published + timedelta(days=5), published=published
        )
    )
    start = datetime(2030, 1, 1, tzinfo=UTC)
    seeded = clock.SteppingClock(start)
    monkeypatch.setattr(clock, "datetime", seeded)

    extract_event(invite)

    assert seeded.now() == start + timedelta(seconds=1)


@pytest.mark.spec("CLP-15-008")
def test_embargo_invite_without_published_is_refused_at_extraction() -> None:
    """No deadline is measured from a clock in place of ``published``."""
    from vultron.wire.as2.errors import VultronParseMissingPublishedError

    invite = stamped(_make_embargo_invite()).model_copy(
        update={"published": None}
    )

    with pytest.raises(VultronParseMissingPublishedError):
        extract_event(invite)


# --- discriminated-union return-type narrowing tests (issue #2491) ---


@pytest.mark.spec("CS-10-001")
def test_extract_event_return_type_narrows_via_isinstance() -> None:
    """extract_stamped() returns a discriminated union; isinstance narrows to the
    concrete subclass without any cast(Any, ...) workaround."""
    from vultron.core.models.events.report import CreateReportReceivedEvent
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(
        as_VulnerabilityReport, name="VR-001", content="test content"
    )
    activity = make(
        as_Create,
        actor="https://example.org/finder",
        object_=report,
    )
    event = extract_stamped(activity)

    assert isinstance(event, CreateReportReceivedEvent)
    # After narrowing: access the concrete property directly — no cast needed.
    assert event.report_id == report.id_


@pytest.mark.spec("CS-10-001")
def test_extract_intent_return_type_narrows_via_isinstance() -> None:
    """extract_intent() return annotation is AnyReceivedEvent; isinstance
    dispatch on the concrete subclass works after the call."""
    from vultron.core.models.events.report import SubmitReportReceivedEvent
    from vultron.semantic_registry import find_matching_semantics, lookup_entry
    from vultron.wire.as2.extractor._extract import extract_intent
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Offer,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_report import (
        as_VulnerabilityReport,
    )

    report = make(as_VulnerabilityReport, name="VR-002", content="submission")
    activity = make(
        as_Offer,
        actor="https://example.org/reporter",
        object_=report,
    )
    semantics = find_matching_semantics(activity)
    entry = lookup_entry(semantics)
    event = extract_intent(
        activity,
        semantics=semantics,
        event_class=entry.event_class,
        include_activity=entry.include_activity,
    )

    assert isinstance(event, SubmitReportReceivedEvent)
    # Concrete-class property accessible without cast.
    assert event.report_id == report.id_


@pytest.mark.spec("CS-10-001")
def test_any_received_event_covers_all_registry_event_classes() -> None:
    """AnyReceivedEvent must include every event_class registered in SEMANTIC_REGISTRY.

    This locks in exhaustiveness: adding a new ReceivedEvent subclass without
    updating AnyReceivedEvent will fail here at test time, not only at static
    analysis time.
    """
    from typing import get_args

    from vultron.core.models.events import AnyReceivedEvent
    from vultron.semantic_registry import SEMANTIC_REGISTRY

    union_types = set(get_args(AnyReceivedEvent))
    for entry in SEMANTIC_REGISTRY:
        assert entry.event_class in union_types, (
            f"{entry.event_class.__name__} (semantics={entry.semantics.name}) "
            f"is in SEMANTIC_REGISTRY but not in AnyReceivedEvent"
        )


# ---------------------------------------------------------------------------
# `attributed_to` on the activity snapshot (CM-24-002, issue #3012)
# ---------------------------------------------------------------------------


def _ownership_offer(attributed_to: object) -> as_Offer:
    """Build a delegated ownership-transfer Offer carrying *attributed_to*.

    Goes through the factory (ARCH: tests must not reach into
    ``vultron.wire.as2.vocab.activities`` directly — see
    ``test_activity_factory_imports.py``).  ``as_Object.attributed_to`` takes AS2's
    ``Object | Link`` range, one or many, so the factory accepts the
    inline-object and array shapes AS2 permits, which is what lets this
    exercise a non-URI value.
    """
    from vultron.wire.as2.factories import (
        offer_case_ownership_transfer_activity,
    )
    from vultron.wire.as2.vocab.base.objects.actors import as_Service
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    return offer_case_ownership_transfer_activity(
        make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="https://example.org/cases/c1",
            name="C1",
        ),
        target=make(
            as_Service,
            id_="https://example.org/actors/coordinator",
            name="Coordinator",
        ),
        actor="https://example.org/actors/case-actor",
        attributed_to=attributed_to,
        at=authored_at(),
    )


@pytest.mark.spec("CM-24-002")
def test_activity_snapshot_carries_attributed_to() -> None:
    """The delegated author must survive extraction into `event.activity`.

    CM-24-002 puts the requesting participant in `attributed_to` "so that
    receivers can recover the originating identity".  `_build_activity_snapshot`
    dropped the field, so no received-side use case could recover it and the
    CaseActor forwarded Offers attributing a participant's intent to itself
    (#3012).
    """
    vendor = "https://example.org/users/vendor"
    event = extract_stamped(_ownership_offer(vendor))

    assert event.activity is not None
    assert event.activity.attributed_to == vendor


@pytest.mark.spec("CLP-07-011")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param(
            {
                "id": "https://example.org/users/vendor",
                "type": "Person",
                "published": "2026-01-01T00:00:00Z",
                "updated": "2026-01-01T00:00:00Z",
            },
            "https://example.org/users/vendor",
            id="inline-object-resolves-to-its-id",
        ),
        pytest.param(
            [
                "https://example.org/users/vendor",
                "https://example.org/users/other",
            ],
            "https://example.org/users/vendor",
            id="array-resolves-to-first-id",
        ),
        pytest.param([], None, id="empty-array-resolves-to-absent"),
    ],
)
def test_activity_snapshot_never_reprs_a_non_uri_attributed_to(
    raw: dict[str, str] | list[str], expected: str | None
) -> None:
    """A non-URI `attributedTo` resolves to its id or to ``None`` — never a repr.

    AS2 permits `attributedTo` to be an object or an array.  `_get_id` used to
    fall back to ``str(field)``, which put a Python repr such as
    ``"{'id': ..., 'type': 'Person'}"`` into the snapshot.  That value is hashed
    into `entry_hash` and replicated to every participant, where an absent field
    is recoverable and a garbage string is not (CLP-07-011, ARCH-15-001).
    """
    event = extract_stamped(_ownership_offer(raw))

    assert event.activity is not None
    assert event.activity.attributed_to == expected
    if event.activity.attributed_to is not None:
        assert not event.activity.attributed_to.startswith(("{", "["))


def test_activity_snapshot_carries_the_id_an_id_less_attributed_to_was_given() -> (
    None
):
    """An inline ``attributedTo`` with no id is built as an object, so it has one.

    ``attributedTo`` is typed AS2's ``Object | Link`` range (#3894), so an
    id-less inline object validates into an ``as_Object`` and takes the id the
    shared minter gives every object built without one.  The snapshot carries
    that id, never a repr of the mapping (CLP-07-011).
    """
    event = extract_stamped(
        _ownership_offer(
            {
                "type": "Person",
                "published": "2026-01-01T00:00:00Z",
                "updated": "2026-01-01T00:00:00Z",
            }
        )
    )

    assert event.activity is not None
    attributed_to = event.activity.attributed_to
    assert attributed_to is not None
    assert attributed_to.startswith(URN_UUID_PREFIX)


def test_consent_coercion_helpers_are_retired() -> None:
    """The scalar-consent coercion helpers are gone with the scalar (ADR-0122, #4178).

    Consent is per-embargo rows on the core participant; neither the extractor
    nor the wire vocab base coerces a PEC string any more.
    """
    from vultron.wire.as2.extractor._builders import statuses
    from vultron.wire.as2.vocab.objects import base

    assert not hasattr(statuses, "_coerce_pec_or_none")
    assert not hasattr(base, "_coerce_pec_or_none")


# ---------------------------------------------------------------------------
# Ownership-transfer Offer deadline (CM-21-016, CM-21-042, #4491)
# ---------------------------------------------------------------------------


def _deadline_offer(end_time: datetime | None = None) -> as_Offer:
    from vultron.wire.as2.factories import (
        offer_case_ownership_transfer_activity,
    )
    from vultron.wire.as2.vocab.objects.vulnerability_case import (
        as_VulnerabilityCase,
    )

    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/ot-deadline",
    )
    kwargs: dict[str, Any] = {"actor": "https://example.org/vendor"}
    if end_time is not None:
        kwargs["end_time"] = end_time
    return offer_case_ownership_transfer_activity(
        case,
        target="https://example.org/coordinator",
        **kwargs,
        at=authored_at(),
    )


@pytest.mark.spec("CM-21-016")
@pytest.mark.parametrize(
    "end_time",
    [
        "2026-12-01T17:00:00+05:00",
        # A naive deadline is read as UTC (CS-13-001).
        "2026-12-01T12:00:00",
    ],
)
@pytest.mark.spec("CM-21-042")
def test_ownership_offer_deadline_is_normalised_to_utc_at_the_edge(
    end_time: str,
) -> None:
    """The event carries the Offer's end_time in UTC; the activity keeps the
    offset it arrived with (CS-13-005), since the entry records it."""
    from vultron.wire.as2.parser import parse_activity

    wire_dict = json.loads(_deadline_offer().to_json())
    wire_dict["endTime"] = end_time

    event = cast(Any, extract_stamped(parse_activity(wire_dict)))

    expected = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert (
        event.semantic_type is MessageSemantics.OFFER_CASE_OWNERSHIP_TRANSFER
    )
    assert event.answer_deadline == expected
    assert event.answer_deadline.utcoffset() == timedelta(0)
    assert event.activity.end_time == expected
    sent_offset = datetime.fromisoformat(end_time).utcoffset()
    assert event.activity.end_time.utcoffset() == (sent_offset or timedelta(0))


@pytest.mark.spec("CM-21-016")
def test_ownership_offer_without_end_time_has_no_deadline() -> None:
    event = cast(Any, extract_stamped(_deadline_offer()))

    assert event.answer_deadline is None
    assert event.activity.end_time is None


@pytest.mark.spec("OID-01-006")
@pytest.mark.spec("OID-01-007")
def test_extract_intent_normalises_slash_spelled_sender_id() -> None:
    """The event's sender id loses its trailing slash; the snapshot keeps it.

    File the activity as received, normalise what is extracted from it: the
    stored activity and the ledger postmark are built from the snapshot, so
    they keep the sender's spelling, while core acts on one spelling (#4775).
    """
    from vultron.wire.as2.factories import add_note_to_case_activity
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    canonical = "https://example.org/alice"
    case_id = "https://example.org/cases/1"
    note = make(
        as_Note,
        content="Note body",
        attributed_to=canonical + "/",
        context=case_id,
    )
    activity = add_note_to_case_activity(
        note, target=case_id, actor=canonical + "/", at=authored_at()
    )
    event = extract_stamped(activity)

    assert event.actor_id == canonical
    assert event.activity is not None
    assert event.activity.actor == canonical + "/"


@pytest.mark.spec("OID-01-010")
def test_extract_intent_attributes_both_actor_spellings_to_one_actor() -> None:
    """Two messages whose ``actor`` differs only by a trailing slash share a sender.

    Normalised as OID-01-006 normalises an extracted actor id, the two
    ``actor`` URIs are equal, so the receiver attributes both messages to
    the same actor.  The rule is identity, not trust: whether a message
    really comes from that actor is the signing work (ADR-0164).
    """
    from vultron.wire.as2.factories import add_note_to_case_activity
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    canonical = "https://example.org/alice"
    case_id = "https://example.org/cases/1"

    def _event_from(actor: str) -> AnyReceivedEvent:
        note = make(
            as_Note, content="Note body", attributed_to=actor, context=case_id
        )
        return extract_stamped(
            add_note_to_case_activity(
                note, target=case_id, actor=actor, at=authored_at()
            )
        )

    plain = _event_from(canonical)
    slashed = _event_from(canonical + "/")

    assert plain.activity_id != slashed.activity_id
    assert plain.actor_id == slashed.actor_id == canonical
