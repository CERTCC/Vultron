"""Tests for vultron.wire.as2.parser."""

from datetime import UTC
from typing import Never

import pytest

from test.support.blank_strings import BLANKS
from vultron.core.models.events import MessageSemantics
from vultron.semantic_registry import extract_event
from vultron.wire.as2.errors import (
    VultronParseMissingPublishedError,
    VultronParseMissingTypeError,
    VultronParseUnknownTypeError,
    VultronParseValidationError,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.typed_reference import as_TypedReference
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_TransitiveActivity,
)
from vultron.wire.as2.vocab.base.objects.collections import (
    as_OrderedCollection,
)
from vultron.wire.as2.vocab.objects.vultron_actor import as_VultronOrganization

#: Every inbound activity must carry a sender-supplied ``published``, so each
#: body below sets one.  Absence is a validity failure, not a field the parser
#: fills in — see ``test_parse_activity_raises_missing_published_when_absent``.
PUBLISHED = "2026-03-04T05:06:07+00:00"


@pytest.mark.spec("MV-01-001")
def test_parse_activity_raises_missing_type_when_type_absent() -> None:
    with pytest.raises(VultronParseMissingTypeError):
        parse_activity({})


@pytest.mark.spec("MV-01-001")
@pytest.mark.spec("MV-04-001")
def test_parse_activity_raises_unknown_type_for_unrecognized_type() -> None:
    with pytest.raises(VultronParseUnknownTypeError):
        parse_activity({"type": "NoSuchActivityType"})


@pytest.mark.spec("MV-04-001")
def test_parse_activity_refuses_a_known_type_that_is_not_an_activity() -> None:
    """A vocabulary type that is not an activity cannot be one at top level."""
    with pytest.raises(VultronParseUnknownTypeError, match="not an activity"):
        parse_activity(
            {
                "type": "Note",
                "actor": "https://example.org/alice",
                "published": PUBLISHED,
            }
        )


@pytest.mark.spec("MV-04-001")
@pytest.mark.spec("MV-04-004")
@pytest.mark.spec("VAM-01-007")
def test_parse_activity_keeps_an_inline_object_of_unknown_type() -> None:
    """Only the activity's own ``type`` is refused at parse (MV-04-001).

    An inline object whose ``type`` names no wire class is left to its parent
    field, which reads it as a plain ``as_Object`` (MV-04-004); the activity
    then matches no pattern and is ``UNKNOWN`` (VAM-01-007), not refused.
    """
    from vultron.semantic_registry import find_matching_semantics
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )
    from vultron.wire.as2.vocab.base.objects.base import as_Object

    result = parse_activity(
        {
            "type": "Create",
            "id": "https://example.org/activities/parser-5",
            "actor": "https://example.org/alice",
            "published": PUBLISHED,
            "object": {
                "type": "FooWidget",
                "id": "https://example.org/widgets/1",
            },
        }
    )

    assert isinstance(result, as_Create)
    assert type(result.object_) is as_Object
    assert result.object_.type_ == "FooWidget"
    assert find_matching_semantics(result) == MessageSemantics.UNKNOWN


@pytest.mark.spec("MV-01-001")
@pytest.mark.spec("MV-03-002")
@pytest.mark.spec("CS-08-001")
@pytest.mark.parametrize("blank", BLANKS)
def test_parse_activity_reads_blank_type_as_missing_not_unknown(
    blank: str,
) -> None:
    """A blank ``type`` names no type, so it is absence, not an unknown type.

    The distinction is observable: the inbox adapter maps
    ``VultronParseMissingTypeError`` to HTTP 400 and every other parse error to
    422, so routing a blank ``type`` through ``find_in_vocabulary`` answered a
    sender who omitted the field with two different status codes depending on
    how they spelled the omission (ISSUE-3217).
    """
    with pytest.raises(VultronParseMissingTypeError):
        parse_activity(
            {
                "type": blank,
                "actor": "https://example.org/alice",
                "published": PUBLISHED,
                "object": "https://example.org/notes/1",
            }
        )


@pytest.mark.spec("MV-01-001")
@pytest.mark.spec("CLP-15-004")
@pytest.mark.spec("CLP-15-008")
def test_parse_activity_raises_missing_published_when_absent() -> None:
    """An inbound activity without ``published`` is malformed, not correctable.

    ``as_Base`` declares ``published`` with ``default_factory=now_utc`` so the
    same classes can *author* outbound activities.  On the inbound path that
    default is the receiver's own clock, and once ``model_validate`` has run it
    is indistinguishable from a value the sender actually sent — which is what
    left CLP-14-007 and CLP-14-008 comparing the receiver's clock against
    itself (ISSUE-3149).  The check therefore reads the raw body.
    """
    with pytest.raises(VultronParseMissingPublishedError):
        parse_activity(
            {
                "type": "Create",
                "actor": "https://example.org/alice",
                "object": "https://example.org/notes/1",
            }
        )


@pytest.mark.spec("CLP-15-004")
@pytest.mark.spec("CLP-15-008")
def test_parse_activity_rejects_explicit_null_published() -> None:
    """``"published": null`` is absence spelled out, and refused the same way."""
    with pytest.raises(VultronParseMissingPublishedError):
        parse_activity(
            {
                "type": "Create",
                "actor": "https://example.org/alice",
                "published": None,
                "object": "https://example.org/notes/1",
            }
        )


@pytest.mark.spec("MV-03-002")
@pytest.mark.spec("CS-08-001")
@pytest.mark.parametrize("blank", BLANKS)
@pytest.mark.spec("CLP-15-008")
def test_parse_activity_rejects_blank_published(blank: str) -> None:
    """A blank ``published`` carries no claimed time, so it is absence.

    CLP-15-008 refuses an inbound activity that "carries no ``published``", and
    a field present but empty carries none — CS-08-001's "if present, then
    non-empty".  Asking only whether the *key* was absent let this reach
    ``model_validate``, which reported it as a schema fault and so replaced the
    CLP-15-008 explanation with a Pydantic isoformat dump (ISSUE-3217).
    """
    with pytest.raises(VultronParseMissingPublishedError):
        parse_activity(
            {
                "type": "Create",
                "actor": "https://example.org/alice",
                "published": blank,
                "object": "https://example.org/notes/1",
            }
        )


@pytest.mark.spec("MV-03-002")
@pytest.mark.spec("CLP-15-008")
def test_parse_activity_reports_unparseable_published_as_malformed() -> None:
    """Blank is absence; garbage is malformed, and the two stay distinct.

    Pins the boundary the blank guard must not cross.  A bare falsy check would
    also absorb ``0`` and ``[]``, reporting a corrupt timestamp as a missing
    one and telling the sender to add a field they already sent.
    """
    for value in ("not-a-date", 0, [], {}):
        with pytest.raises(VultronParseValidationError):
            parse_activity(
                {
                    "type": "Create",
                    "actor": "https://example.org/alice",
                    "published": value,
                    "object": "https://example.org/notes/1",
                }
            )


@pytest.mark.spec("CLP-15-004")
@pytest.mark.spec("CLP-15-008")
def test_parse_activity_raises_missing_published_for_empty_string() -> None:
    """``"published": ""`` is absence-by-empty-value and refused the same way.

    ``body.get("published") is None`` evaluates to False for ``""``, so an
    is-None guard silently passes an empty string on to ``model_validate``
    which then raises a Pydantic ``ValidationError`` instead of the
    protocol-level ``VultronParseMissingPublishedError`` callers expect.
    """
    with pytest.raises(VultronParseMissingPublishedError):
        parse_activity(
            {
                "type": "Create",
                "actor": "https://example.org/alice",
                "published": "",
                "object": "https://example.org/notes/1",
            }
        )


@pytest.mark.spec("CLP-15-004")
@pytest.mark.spec("CLP-15-008")
def test_parse_activity_preserves_the_senders_published_verbatim() -> None:
    """The guard is non-vacuous only if the sender's value survives parsing.

    Pins the value against the receiver's clock: a regression that reinstated
    the default would produce ``now``, not the 2026 timestamp asserted here.
    """
    from datetime import datetime

    result = parse_activity(
        {
            "type": "Create",
            "id": "https://example.org/activities/parser-1",
            "actor": "https://example.org/alice",
            "published": PUBLISHED,
            "object": "https://example.org/notes/1",
        }
    )

    assert result.published == datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)
    assert result.published != datetime.now(tz=UTC)


@pytest.mark.spec("MV-01-001")
def test_parse_activity_raises_validation_error_for_invalid_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vultron.wire.as2 import parser as p
    from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

    class _FailingModel(as_Activity):
        @classmethod
        def model_validate(
            cls, data: dict[str, str], **kwargs: object
        ) -> Never:  # type: ignore[override]
            raise ValueError("bad data")

    monkeypatch.setattr(p, "resolve_wire_type", lambda _: _FailingModel)
    with pytest.raises(VultronParseValidationError):
        parse_activity({"type": "Create", "published": PUBLISHED})


@pytest.mark.spec("MV-01-001")
def test_parse_activity_returns_typed_activity_for_valid_create() -> None:
    from vultron.wire.as2.vocab.base.objects.activities.transitive import (
        as_Create,
    )

    result = parse_activity(
        {
            "type": "Create",
            "id": "https://example.org/activities/parser-2",
            "actor": "https://example.org/alice",
            "published": PUBLISHED,
            "object": "https://example.org/notes/1",
        }
    )
    assert isinstance(result, as_Create)


def _invite_response_body(activity_type: str) -> dict[str, object]:
    return {
        "type": activity_type,
        "id": f"urn:uuid:{activity_type.lower()}-invite-response-1",
        "actor": "https://example.org/actors/coordinator",
        "published": PUBLISHED,
        "inReplyTo": "urn:uuid:invite-1",
        "object": {
            "type": "Invite",
            "published": PUBLISHED,
            "id": "urn:uuid:invite-1",
            "actor": "https://example.org/actors/vendor",
            "object": {
                "type": "VulnerabilityCase",
                "id": "https://example.org/cases/case-1",
                "preview": {
                    "type": "CasePreview",
                    "attributedTo": "https://example.org/actors/vendor",
                    "id": "urn:uuid:case-1-preview",
                    "summary": (
                        "Security issue — details shared after acceptance"
                    ),
                },
            },
            "target": {
                "type": "Organization",
                "id": "https://example.org/actors/coordinator",
                "name": "Coordinator",
            },
            "to": ["https://example.org/actors/coordinator"],
        },
    }


@pytest.mark.parametrize(
    ("activity_type", "expected_semantics"),
    [
        ("Accept", MessageSemantics.ACCEPT_INVITE_ACTOR_TO_CASE),
        ("Reject", MessageSemantics.REJECT_INVITE_ACTOR_TO_CASE),
    ],
)
def test_parse_activity_extracts_invite_response_semantics_from_nested_stub_case(
    activity_type: str, expected_semantics: MessageSemantics
) -> None:
    parsed = parse_activity(_invite_response_body(activity_type))

    event = extract_event(parsed)

    assert event.semantic_type == expected_semantics
    assert event.in_reply_to == "urn:uuid:invite-1"
    assert event.object_ is not None
    assert event.object_.id_ == "urn:uuid:invite-1"

    assert (
        getattr(event, "case_id", None) == "https://example.org/cases/case-1"
    )
    if activity_type == "Accept":
        assert (
            getattr(event, "invitee_id", None)
            == "https://example.org/actors/coordinator"
        )


@pytest.mark.spec("CS-08-001")
@pytest.mark.spec("MV-04-003")
@pytest.mark.spec("CLP-15-011")
def test_parse_activity_refuses_a_nested_object_whose_published_is_blank() -> (
    None
):
    """A blank nested ``published`` is refused, never degraded to a ``Link``.

    ``_expand_inline_value`` types nested dicts so pattern matching can see the
    inner ``Invite``.  When that validation failed the raw dict was once
    returned instead, the parent validated it as a bare ``as_Link``, and the
    activity parsed *clean*, extracting as ``UNKNOWN`` with the case id gone
    (ISSUE-3217).  A blank time is absence (CS-08-001), and a nested whole
    object without its time is refused, naming where it sits (CLP-15-011).
    """
    body = _invite_response_body("Accept")
    body["object"]["published"] = ""  # type: ignore[index]

    with pytest.raises(
        VultronParseMissingPublishedError, match=r"at 'object'.*CLP-15-011"
    ):
        parse_activity(body)


@pytest.mark.spec("MV-04-003")
@pytest.mark.spec("MV-10-009")
def test_parse_activity_refuses_malformed_nested_object_of_known_type() -> (
    None
):
    """A nested object we recognised but cannot validate is refused, not degraded.

    Substituting the raw dict is silent data loss: the parent accepts it as a
    bare ``as_Link``, so a corrupt inner object produces a *successful* parse
    and a 202 for a message the receiver never understood.  Once the type has
    resolved to a wire class, failing that class's validation is a message
    fault and belongs in the 422 (ADR-0032: validate at the edge).
    """
    body = _invite_response_body("Accept")
    body["object"]["published"] = "not-a-date"  # type: ignore[index]

    with pytest.raises(VultronParseValidationError):
        parse_activity(body)


@pytest.mark.spec("ARCH-22-001")
@pytest.mark.spec("MV-04-003")
@pytest.mark.spec("MV-04-004")
def test_parse_activity_keeps_inline_actor_subtype_with_inline_collections() -> (
    None
):
    """An inline actor's subtype must survive its ``inbox``/``outbox``.

    ``OrderedCollection`` was once registered only in ``CORE_TYPE_MAP``, so
    ``find_in_vocabulary`` handed the nested expansion a *core* class the
    actor's ``inbox`` rejected, and the swallowed failure degraded the whole
    actor to an ``as_Link`` (ISSUE-3217).  The wire class now owns the name
    (VM-03-002), and the Vultron actor reduces each expanded collection to its
    address — an assertion about what the endpoints *are*, not about which
    class they are not, which would pass vacuously once the offending class was
    gone (ISSUE-3563).  The rule is MV-04-003: which registry an inline type
    string resolves against.
    """
    actor = {
        "type": "Organization",
        "id": "https://example.org/alice",
        "name": "Alice",
        "inbox": {
            "type": "OrderedCollection",
            "id": "https://example.org/alice/inbox",
            "items": [],
        },
        "outbox": {
            "type": "OrderedCollection",
            "id": "https://example.org/alice/outbox",
            "items": [],
        },
    }

    result = parse_activity(
        {
            "type": "Create",
            "id": "urn:uuid:create-with-inline-actor",
            "published": PUBLISHED,
            "actor": actor,
            "object": "https://example.org/notes/1",
        }
    )

    assert type(result.actor) is as_VultronOrganization
    assert getattr(result.actor, "id_", None) == "https://example.org/alice"
    for field_name in ("inbox", "outbox"):
        assert (
            getattr(result.actor, field_name)
            == f"https://example.org/alice/{field_name}"
        )


def test_parsing_activity_line_is_debug_not_info(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """ "Parsing activity from body" is HTTP handler internals (SL-04-007)."""
    import logging

    with caplog.at_level(logging.DEBUG, logger="vultron.wire.as2.parser"):
        parse_activity(
            {
                "type": "Create",
                "id": "https://example.org/activities/parser-3",
                "actor": "https://example.org/alice",
                "published": PUBLISHED,
                "object": "https://example.org/notes/1",
            }
        )

    parsing = [
        r for r in caplog.records if "Parsing activity from" in r.getMessage()
    ]
    assert parsing, "Expected the 'Parsing activity from body' log entry"
    assert all(r.levelno == logging.DEBUG for r in parsing)


#: ``type`` values that are present and name *something*, but nothing we can
#: look up.  ``[]`` and ``{}`` are the load-bearing pair: they are unhashable,
#: so a dict membership test on them raises ``TypeError`` rather than
#: ``KeyError``.  A list that names a known type resolves (VM-03-006,
#: ``test_type_list.py``); one that names none is unknown.
NON_STRING_TYPES: tuple[object, ...] = (
    0,
    123,
    True,
    [],
    {},
    ["NotAType"],
    {"type": "Create"},
)


@pytest.mark.spec("MV-04-001")
@pytest.mark.spec("MV-03-002")
@pytest.mark.parametrize("bad_type", NON_STRING_TYPES)
def test_parse_activity_reports_non_string_type_as_unknown(
    bad_type: object,
) -> None:
    """A non-string ``type`` is an unknown type, never an escaping exception.

    ``find_in_vocabulary`` resolves by dict membership, so an unhashable
    ``type`` such as ``[]`` or ``{}`` raised ``TypeError`` — which the local
    ``except KeyError`` did not catch and which the inbox adapter does not map,
    so it escaped ``parse_activity`` and drew a 500.  That is the very
    unhandled-exception symptom ISSUE-3217 was filed about, in a sibling
    spelling of the same field.
    """
    with pytest.raises(VultronParseUnknownTypeError):
        parse_activity(
            {
                "type": bad_type,
                "actor": "https://example.org/alice",
                "published": PUBLISHED,
                "object": "https://example.org/notes/1",
            }
        )


@pytest.mark.spec("MV-04-003")
def test_refusal_of_malformed_inline_object_names_the_field_path() -> None:
    """A refusal must say *where* the fault is, not only which type failed.

    ``_expand_inline_value`` recurses before it raises, so naming just the
    innermost class left the sender unable to tell which of two same-typed
    objects was corrupt (MV-04-003 is only actionable if the sender can locate
    the fault).
    """
    with pytest.raises(VultronParseValidationError) as exc_info:
        parse_activity(
            {
                "type": "Accept",
                "actor": "https://example.org/alice",
                "published": PUBLISHED,
                "object": {
                    "type": "Invite",
                    "id": "https://example.org/invites/1",
                    "published": "not-a-date",
                },
            }
        )

    message = str(exc_info.value)
    assert "as_Invite" in message
    assert "'object'" in message


@pytest.mark.spec("MV-04-003")
@pytest.mark.spec("ARCH-22-001")
@pytest.mark.spec("MV-04-004")
def test_inline_ordered_collection_resolves_to_the_wire_class() -> None:
    """An inline ``OrderedCollection`` must resolve to the wire class.

    ``find_in_vocabulary`` falls back to the core map (ARCH-12-014), where
    ``OrderedCollection`` was once registered alone, so resolving it placed a
    core instance in a wire tree and the whole object degraded (ISSUE-3217).
    The wire class now declares the ``type`` it presents (VM-03-002), so the
    wire registry answers first.  Asserting the positive identity keeps the
    test meaningful now that the core class is gone (ISSUE-3563).
    """
    result = parse_activity(
        {
            "type": "Create",
            "id": "https://example.org/activities/parser-6",
            "actor": "https://example.org/alice",
            "published": PUBLISHED,
            "object": {
                "type": "OrderedCollection",
                "id": "https://example.org/collections/1",
                "items": [],
            },
        }
    )

    inline = getattr(result, "object_", None)
    assert type(inline) is as_OrderedCollection
    assert inline.id_ == "https://example.org/collections/1"


@pytest.mark.spec("CS-08-001")
@pytest.mark.parametrize("field", ["target", "origin", "object", "actor"])
@pytest.mark.parametrize("blank", BLANKS)
def test_parse_activity_rejects_blank_reference(
    field: str, blank: str
) -> None:
    """A blank reference names no resource, so the activity is refused.

    Before #3876 the wire reference aliases carried bare ``str``, so an inbound
    ``"target": ""`` validated and reached the core.  Nothing strips a blank
    value on output, so refusing it here is the only guard.  CS-08-001's "if
    present, then non-empty" is now enforced by the aliases themselves, so the
    refusal surfaces here as a schema fault on the offending field.
    """
    body = {
        "type": "Create",
        "actor": "https://example.org/alice",
        "published": PUBLISHED,
        "object": "https://example.org/notes/1",
        "target": "https://example.org/cases/1",
    }
    body[field] = blank
    with pytest.raises(VultronParseValidationError) as exc_info:
        parse_activity(body)
    assert field in str(exc_info.value)


@pytest.mark.spec("CS-08-001")
def test_parse_activity_keeps_a_non_blank_target() -> None:
    """The control for the blank-reference refusal: a real IRI still parses."""
    activity = parse_activity(
        {
            "type": "Create",
            "id": "https://example.org/activities/parser-4",
            "actor": "https://example.org/alice",
            "published": PUBLISHED,
            "object": "https://example.org/notes/1",
            "target": "https://example.org/cases/1",
        }
    )
    assert activity.target == "https://example.org/cases/1"


@pytest.mark.parametrize("owner", [None, *BLANKS, "absent"])
def test_parse_activity_refuses_inbound_case_without_owner(
    owner: object,
) -> None:
    """An inbound case naming no owner is refused at the parse edge.

    Every case has an owner: its genesis hash, and so its whole ledger chain,
    is computed from it (CLP-08-002/003).  The parse edge refuses an inline
    ``VulnerabilityCase`` without ``attributedTo`` so core receives only
    owned cases (ADR-0032, ARCH-10-001).
    """
    case: dict[str, object] = {
        "type": "VulnerabilityCase",
        "id": "https://example.org/cases/ownerless",
        "published": PUBLISHED,
    }
    if owner != "absent":
        case["attributedTo"] = owner
    body = {
        "type": "Create",
        "id": "https://example.org/activities/create-ownerless",
        "actor": "https://example.org/actors/sender",
        "published": PUBLISHED,
        "object": case,
    }

    with pytest.raises(VultronParseValidationError, match="attributed"):
        parse_activity(body)


@pytest.mark.spec("CLP-15-011")
def test_missing_claimed_time_refusal_reads_the_object_alone_without_a_position() -> (
    None
):
    """A refusal raised for the object itself names no position, only the rule."""
    from pydantic import ValidationError

    from vultron.core.models._helpers import INBOUND_CONTEXT_KEY
    from vultron.core.models.case_status import CaseStatus
    from vultron.wire.as2.parser import refuse_missing_claimed_time

    with pytest.raises(ValidationError) as caught:
        CaseStatus.model_validate(
            {
                "type": "CaseStatus",
                "id": "https://example.org/cases/1/statuses/0",
                "context": "https://example.org/cases/1",
            },
            context={INBOUND_CONTEXT_KEY: True},
        )

    with pytest.raises(VultronParseMissingPublishedError) as refused:
        refuse_missing_claimed_time(caught.value, "")
    assert str(refused.value).startswith("Missing 'published': ")


def test_missing_claimed_time_refusal_ignores_other_faults() -> None:
    """Any other validation fault is left to the caller's schema-fault refusal."""
    from vultron.wire.as2.parser import refuse_missing_claimed_time

    refuse_missing_claimed_time(ValueError("not a validation error"), "object")


@pytest.fixture
def network_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any attempt to resolve a host or open a connection."""
    import socket

    def _refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the receiver tried to reach the network")

    monkeypatch.setattr(socket, "getaddrinfo", _refuse)
    monkeypatch.setattr(socket, "create_connection", _refuse)
    monkeypatch.setattr(socket.socket, "connect", _refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", _refuse)


@pytest.mark.spec("VM-10-003")
@pytest.mark.usefixtures("network_blocked")
def test_parse_activity_processes_the_vultron_context_without_fetching_it() -> (
    None
):
    """A receiver processes a message without dereferencing its ``@context``.

    The Vultron context URI (VM-10-001) does not resolve yet, so a receiver
    that fetched it would fail on every sender's message.  With the network
    blocked, a body declaring that context on the activity and its nested
    objects parses and extracts its semantics all the same.
    """
    from vultron.wire.as2.vocab.base.base import VULTRON_CONTEXT_URI

    body = _invite_response_body("Accept")
    body["@context"] = VULTRON_CONTEXT_URI
    invite = body["object"]
    assert isinstance(invite, dict)
    invite["@context"] = VULTRON_CONTEXT_URI
    invite["object"]["preview"]["@context"] = VULTRON_CONTEXT_URI

    event = extract_event(parse_activity(body))

    assert event.semantic_type == MessageSemantics.ACCEPT_INVITE_ACTOR_TO_CASE
    assert (
        getattr(event, "case_id", None) == "https://example.org/cases/case-1"
    )


@pytest.mark.spec("AKM-02-006")
@pytest.mark.spec("MV-10-011")
def test_a_partial_inline_case_participant_is_a_reference_not_filled_in() -> (
    None
):
    """A receiver records no participant state the sender did not send.

    A ``Remove`` whose ``object`` is only ``{id, type: CaseParticipant}``
    states no status and no membership.  It is a typed reference (ADR-0198):
    it names the participant and is never read as one, so no status is
    invented and no ``joined`` flag is set (AKM-02-006, #5265).
    """
    body = {
        "@context": "https://www.w3.org/ns/activitystreams",
        "id": "https://example.org/activities/remove-1",
        "type": "Remove",
        "actor": "https://example.org/actors/case-manager",
        "published": PUBLISHED,
        "object": {
            "id": "https://example.org/participants/p1",
            "type": "CaseParticipant",
        },
        "target": "https://example.org/cases/case-1",
    }

    parsed = parse_activity(body)

    assert isinstance(parsed, as_TransitiveActivity)
    assert isinstance(parsed.object_, as_TypedReference)
    assert not hasattr(parsed.object_, "participant_statuses")
    assert not hasattr(parsed.object_, "joined")
