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

"""A nested object's time is taken as received — never the receiver's clock.

AS2 makes ``published`` and ``updated`` optional on every object.  Vultron
requires ``published`` on every received whole object other than an actor
profile or a collection, at any depth, and refuses one without it, naming
where it sat (CLP-15-011, ADR-0198); the top-level activity's is refused the
same way (CLP-15-008).  ``updated`` stays optional, and an absent one is
carried as absent (CLP-15-007).  Before ISSUE-3257 neither held: the wire
``default_factory=now_utc`` filled an omitted value with the receiver's clock,
``_get_timestamp`` did the same for ``None``, and four builders dropped even a
real sender value.  Downstream every one of those read as the sender's claim.

Each body is raw JSON through ``parse_activity`` → ``extract_event``, the real
inbound path, so the test sees what a receiver sees.

Most nested kinds validate into a *core* class (ARCH-25-003, ADR-0099), which is
why the rule is held twice: ``as_Base.carry_absent_times_on_inbound`` and its
core twin ``CoreObject._carry_absent_times_on_inbound`` both call
``refuse_absent_published`` and ``absent_times_as_none``.  Both find the
timestamp fields by class introspection, so they need no per-class list and
work the same for either branch (ISSUE-3589); the kinds exempt from the
``published`` rule declare it on their base class
(``received_without_published``).
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest
from pydantic import BaseModel

from test.support.case_owner import INBOUND_CASE_OWNERSHIP
from test.support.objects import make
from test.support.received import extract_stamped
from vultron.core.models._helpers import absent_times_as_none
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.wire.as2.errors import (
    VultronParseMissingPublishedError,
    VultronParseValidationError,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.base import as_Base

ACTOR = "https://example.org/actors/alice"
CASE_ID = "https://example.org/cases/c1"
ACTIVITY_PUBLISHED = "2026-01-02T03:04:05+00:00"
SENDER_PUBLISHED = "2025-05-05T05:05:05+00:00"
SENDER_UPDATED = "2025-06-06T06:06:06+00:00"
SENDER_GENESIS = "f" * 64

#: Every spelling of "the sender supplied no time" (ADR-0090: blank is absence).
ABSENT: dict[str, Callable[[dict[str, Any]], None]] = {
    "omitted": lambda d: d.pop("published", None),
    "blank": lambda d: d.__setitem__("published", ""),
    "null": lambda d: d.__setitem__("published", None),
}


def _body(
    obj: dict[str, Any] | str, activity_type: str = "Create", **extra: Any
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "@context": "https://www.w3.org/ns/activitystreams",
        "type": activity_type,
        "id": "https://example.org/activities/1",
        "actor": ACTOR,
        "published": ACTIVITY_PUBLISHED,
        "object": obj,
    }
    body.update(extra)
    return body


#: One inbound shape per nested object type the extractor builds, each a whole
#: object carrying its author's ``published`` (CLP-15-011).  ``Case`` carries a
#: ``genesisHash`` so that the hash is the sender's, not one derived here.
KINDS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "VulnerabilityReport": (
        {
            "type": "VulnerabilityReport",
            "id": "https://example.org/reports/1",
            "name": "r",
            "content": "x",
            "attributedTo": ACTOR,
            "published": SENDER_PUBLISHED,
        },
        {},
    ),
    "VulnerabilityCase": (
        {
            "type": "VulnerabilityCase",
            "id": CASE_ID,
            "published": SENDER_PUBLISHED,
            "name": "c",
            "attributedTo": ACTOR,
            "genesisHash": SENDER_GENESIS,
            # The wire form names the case's ledger position (SYNC-16-018).
            "ledgerPosition": {"logIndex": -1, "entryHash": SENDER_GENESIS},
            # A received case carries its status history (CM-29-004).
            "caseStatuses": [
                {
                    "type": "CaseStatus",
                    "id": f"{CASE_ID}/statuses/0",
                    "context": CASE_ID,
                    "published": SENDER_PUBLISHED,
                }
            ],
        },
        {},
    ),
    "CaseParticipant": (
        {
            "type": "CaseParticipant",
            "id": "https://example.org/participants/1",
            "published": SENDER_PUBLISHED,
            "attributedTo": ACTOR,
            "context": CASE_ID,
        },
        {"context": CASE_ID},
    ),
    "Note": (
        {
            "type": "Note",
            "id": "https://example.org/notes/1",
            "published": SENDER_PUBLISHED,
            "content": "hi",
            "attributedTo": ACTOR,
            "context": CASE_ID,
        },
        {"context": CASE_ID},
    ),
    "CaseStatus": (
        {
            "type": "CaseStatus",
            "id": "https://example.org/case-statuses/1",
            "context": CASE_ID,
            "published": SENDER_PUBLISHED,
            "emState": "NONE",
            "pxaState": "pxa",
        },
        {"activity_type": "Add", "target": CASE_ID},
    ),
    "ParticipantStatus": (
        {
            "type": "ParticipantStatus",
            "id": "https://example.org/participant-statuses/1",
            "published": SENDER_PUBLISHED,
            "context": CASE_ID,
            "attributedTo": ACTOR,
            "rmState": "RECEIVED",
        },
        {
            "activity_type": "Add",
            "target": "https://example.org/participants/1",
            "context": CASE_ID,
        },
    ),
    "EmbargoEvent": (
        {
            "type": "EmbargoEvent",
            "id": "https://example.org/embargoes/1",
            "published": SENDER_PUBLISHED,
            "context": CASE_ID,
            "startTime": "2026-01-01T00:00:00+00:00",
            "endTime": "2027-01-01T00:00:00+00:00",
        },
        {"context": CASE_ID},
    ),
}


def _extracted(obj: dict[str, Any], extra: dict[str, Any]) -> CoreObject:
    extra = dict(extra)
    activity_type = extra.pop("activity_type", "Create")
    event = extract_stamped(parse_activity(_body(obj, activity_type, **extra)))
    domain = getattr(event, "object_", None)
    assert domain is not None, f"{obj['type']} did not extract a domain object"
    return domain


def _parsed(obj: dict[str, Any], extra: dict[str, Any]) -> CoreObject:
    """Return the nested object exactly as ``parse_activity`` built it."""
    extra = dict(extra)
    activity_type = extra.pop("activity_type", "Create")
    activity = parse_activity(_body(obj, activity_type, **extra))
    nested = getattr(activity, "object_", None)
    assert nested is not None, f"{obj['type']} was not expanded"
    assert not isinstance(nested, str), f"{obj['type']} was not expanded"
    return nested


#: The nested kinds that validate straight into a core class once ARCH-25-003
#: (ADR-0099) deleted their paired ``as_*`` twins (#3487).  Absence handling for
#: these runs in ``CoreObject._carry_absent_times_on_inbound``, not in
#: ``as_Base.carry_absent_times_on_inbound`` which was written first (ISSUE-3589).
CORE_KINDS = [k for k in KINDS if k != "Note"]


@pytest.mark.spec("ARCH-12-001")
@pytest.mark.parametrize("kind", CORE_KINDS)
def test_collapsed_nested_kind_parses_into_a_core_class(kind: str) -> None:
    """The parser hands these kinds to a core class, not a wire subclass.

    This is the premise the two parser-level tests below rest on: they pin the
    timestamp rule *for core classes*, so if a kind stops landing in core they
    stop testing the interaction they exist for (ISSUE-3589).
    """
    obj, extra = KINDS[kind]

    nested = _parsed(dict(obj), extra)

    assert isinstance(nested, CoreObject)
    assert not isinstance(nested, as_Base)


@pytest.mark.spec("CLP-15-011")
@pytest.mark.parametrize("spelling", list(ABSENT))
@pytest.mark.parametrize("kind", list(KINDS))
def test_parse_refuses_a_nested_whole_object_without_published(
    kind: str, spelling: str
) -> None:
    """Every nested whole object carries its author's time (CLP-15-011).

    Every spelling of absence is one omission (ADR-0090), and the refusal
    names the field, the object's position and the rule, so the sender can
    tell it from the activity-level refusal of CLP-15-008.  Holds for the core
    classes the parser builds as well as for the wire ones (ISSUE-3589).
    """
    obj, extra = KINDS[kind]
    obj = dict(obj)
    ABSENT[spelling](obj)
    extra = dict(extra)
    activity_type = extra.pop("activity_type", "Create")

    with pytest.raises(
        VultronParseMissingPublishedError,
        match=r"Missing 'published' at 'object'.*CLP-15-011",
    ):
        parse_activity(_body(obj, activity_type, **extra))


@pytest.mark.spec("CLP-15-007")
@pytest.mark.parametrize("kind", list(KINDS))
def test_parsed_nested_object_carries_sender_times(kind: str) -> None:
    """A nested time the sender supplied comes out of the parser unchanged."""
    obj, extra = KINDS[kind]
    obj = {**obj, "published": SENDER_PUBLISHED, "updated": SENDER_UPDATED}

    nested = _parsed(obj, extra)

    assert nested.published == datetime.fromisoformat(SENDER_PUBLISHED)
    assert nested.updated == datetime.fromisoformat(SENDER_UPDATED)


@pytest.mark.spec("CLP-15-007")
@pytest.mark.parametrize("kind", list(KINDS))
def test_extracted_object_carries_sender_published_and_updated(
    kind: str,
) -> None:
    """A timestamp the sender supplied reaches core unchanged, for every type.

    ``_build_participant_object``, ``_build_note_object``,
    ``_build_case_status_object`` and ``_build_participant_status_object`` never
    passed ``published``/``updated``, so the core ``default_factory`` replaced a
    real sender value with the receiver's clock.
    """
    obj, extra = KINDS[kind]
    obj = {**obj, "published": SENDER_PUBLISHED, "updated": SENDER_UPDATED}

    domain = _extracted(obj, extra)

    assert domain.published == datetime.fromisoformat(SENDER_PUBLISHED)
    assert domain.updated == datetime.fromisoformat(SENDER_UPDATED)


@pytest.mark.spec("CLP-15-007")
@pytest.mark.spec("MV-03-002")
@pytest.mark.parametrize("spelling", list(ABSENT))
@pytest.mark.parametrize("kind", list(KINDS))
def test_nested_object_without_updated_extracts_with_no_updated(
    kind: str, spelling: str
) -> None:
    """``updated`` stays optional: no time on the wire means none in core.

    Every spelling of absence reads the same (ADR-0090), none of them comes
    out as a clock reading the sender never made, and the parser's own result
    is free of it too, since a parsed activity is also what the inbox stores
    and rehydrates (ISSUE-3257).
    """
    obj, extra = KINDS[kind]
    obj = {**obj, "updated": SENDER_UPDATED}
    scratch = {"published": obj.pop("updated")}
    ABSENT[spelling](scratch)
    if "published" in scratch:
        obj["updated"] = scratch["published"]

    nested = _parsed(dict(obj), extra)
    domain = _extracted(obj, extra)

    assert nested.updated is None
    assert domain.updated is None
    assert domain.published == datetime.fromisoformat(SENDER_PUBLISHED)


@pytest.mark.spec("CLP-15-007")
@pytest.mark.parametrize("spelling", list(ABSENT))
def test_nested_updated_is_not_filled_when_only_published_is_sent(
    spelling: str,
) -> None:
    """An omitted ``updated`` stays absent even when ``published`` is present.

    Filled with the receiver's clock, it would claim a change at a time the
    sender never sent, and differ from the status's ``published`` (CM-29-006).
    """
    obj, extra = KINDS["CaseStatus"]
    # Vary ``updated`` by reusing the ``published`` spellings on a scratch dict.
    scratch = {"published": SENDER_UPDATED}
    ABSENT[spelling](scratch)
    obj = {**obj, "published": SENDER_PUBLISHED}
    if "published" in scratch:
        obj["updated"] = scratch["published"]

    domain = _extracted(obj, extra)

    assert domain.published == datetime.fromisoformat(SENDER_PUBLISHED)
    assert domain.updated is None


def _untimed_status(spelling: str, **extra: Any) -> dict[str, Any]:
    """A case status whose ``published`` is absent in *spelling*."""
    status: dict[str, Any] = {
        "type": "CaseStatus",
        "id": "https://example.org/case-statuses/1",
        "context": CASE_ID,
        "published": SENDER_PUBLISHED,
        "emState": "NONE",
        "pxaState": "pxa",
        **extra,
    }
    ABSENT[spelling](status)
    return status


@pytest.mark.spec("CLP-15-010")
@pytest.mark.parametrize("spelling", list(ABSENT))
def test_parse_refuses_inline_case_status_without_published(
    spelling: str,
) -> None:
    """A status the activity carries as its object needs its sender's time.

    The refusal names the field and the status's position, so the sender can
    tell it from the activity-level refusal of CLP-15-008.
    """
    body = _body(_untimed_status(spelling), "Add", target=CASE_ID)

    with pytest.raises(
        VultronParseMissingPublishedError, match=r"at 'object'.*CLP-15-011"
    ):
        parse_activity(body)


@pytest.mark.spec("CLP-15-010")
@pytest.mark.parametrize("typed", [True, False], ids=["typed", "untyped"])
@pytest.mark.parametrize("spelling", list(ABSENT))
def test_parse_refuses_case_status_without_published_in_case_statuses(
    spelling: str, typed: bool
) -> None:
    """A status inside a case's ``caseStatuses`` is refused the same way.

    Before CLP-15-010 it extracted with ``published = None`` and sorted to the
    bottom of the history under a fallback no requirement stated.  A status
    without ``type`` is validated by the parent field rather than the parser's
    inline expansion, so both shapes are pinned.
    """
    status = _untimed_status(spelling)
    if not typed:
        del status["type"]
    case = {
        **KINDS["VulnerabilityCase"][0],
        "published": SENDER_PUBLISHED,
        "caseStatuses": [status],
    }

    with pytest.raises(
        VultronParseMissingPublishedError,
        match=r"at 'object\.caseStatuses\[0\]'",
    ):
        parse_activity(_body(case))


@pytest.mark.spec("CLP-15-010")
@pytest.mark.parametrize("spelling", list(ABSENT))
def test_parse_refuses_case_status_without_published_in_a_participant_status(
    spelling: str,
) -> None:
    """The rule holds at any depth: a participant status's ``caseStatus`` too."""
    participant_status = {
        **KINDS["ParticipantStatus"][0],
        "caseStatus": _untimed_status(spelling),
    }
    extra = dict(KINDS["ParticipantStatus"][1])
    activity_type = extra.pop("activity_type")

    with pytest.raises(
        VultronParseMissingPublishedError, match=r"at 'object\.caseStatus'"
    ):
        parse_activity(_body(participant_status, activity_type, **extra))


@pytest.mark.spec("CLP-08-002")
def test_extracted_case_keeps_the_sender_genesis_hash() -> None:
    """The sender's ``genesisHash`` crosses the boundary instead of being redone.

    ``_build_case_object`` dropped it, so core recomputed the hash from
    ``published`` — which, when that was absent, meant from the receiver's clock,
    giving every receiver a different genesis for the same case.
    """
    obj, extra = KINDS["VulnerabilityCase"]

    domain = _extracted({**obj, "published": SENDER_PUBLISHED}, extra)

    assert isinstance(domain, VulnerabilityCase)
    assert domain.genesis_hash == SENDER_GENESIS


@pytest.mark.spec("CLP-08-002")
@pytest.mark.spec("MV-03-002")
@pytest.mark.parametrize("spelling", list(ABSENT))
@pytest.mark.spec("CLP-15-009")
@pytest.mark.spec("CLP-15-011")
def test_case_needing_its_time_for_genesis_is_refused_at_parse(
    spelling: str,
) -> None:
    """A case with no time is refused before any genesis is derived from it.

    A case with no ``genesisHash`` has its genesis computed from ``published``
    (CLP-08-002).  *Omitted* was once filled with the receiver's clock and
    accepted, so each receiver derived its own genesis.  Every spelling is one
    omission, and a received case is a whole object, so all three draw the
    CLP-15-011 refusal.
    """
    obj = {
        key: value
        for key, value in KINDS["VulnerabilityCase"][0].items()
        if key not in ("genesisHash", "ledgerPosition")
    }
    ABSENT[spelling](obj)

    with pytest.raises(
        VultronParseMissingPublishedError, match=r"at 'object'.*CLP-15-011"
    ):
        parse_activity(_body(obj))


def _accepted_invite(**invite_extra: Any) -> dict[str, Any]:
    """An ``Accept`` of an ``Invite`` of an actor to a case, inline."""
    return _body(
        {
            "type": "Invite",
            "id": "urn:uuid:invite-1",
            "actor": "https://example.org/actors/vendor",
            "object": {"type": "Organization", "id": ACTOR, "name": "Alice"},
            "target": {
                **INBOUND_CASE_OWNERSHIP,
                "type": "VulnerabilityCase",
                "id": CASE_ID,
                "published": SENDER_PUBLISHED,
            },
            **invite_extra,
        },
        activity_type="Accept",
    )


@pytest.mark.spec("CLP-15-011")
def test_nested_activity_without_published_is_refused() -> None:
    """An inner activity (the ``Invite`` inside an ``Accept``) is a whole
    object too, so it carries its sender's time."""
    with pytest.raises(
        VultronParseMissingPublishedError,
        match=r"Missing 'published' at 'object'.*CLP-15-011",
    ):
        parse_activity(_accepted_invite())


@pytest.mark.spec("CLP-15-007")
@pytest.mark.spec("CLP-15-011")
def test_nested_activity_with_published_keeps_it_and_no_updated() -> None:
    """The inner activity's time is the sender's, and ``updated`` stays
    absent; the actor profile it invites carries no time and is accepted."""
    activity = parse_activity(_accepted_invite(published=SENDER_PUBLISHED))

    inner = getattr(activity, "object_", None)
    assert getattr(inner, "published", None) == datetime.fromisoformat(
        SENDER_PUBLISHED
    )
    assert getattr(inner, "updated", "missing") is None
    assert getattr(getattr(inner, "object_", None), "published", 0) is None


@pytest.mark.spec("CLP-15-011")
def test_a_deeply_nested_whole_object_is_refused_naming_its_position() -> None:
    """The rule reaches every depth, and the refusal names the full path."""
    invite = _accepted_invite(published=SENDER_PUBLISHED)
    target = invite["object"]["target"]
    del target["published"]

    with pytest.raises(
        VultronParseMissingPublishedError,
        match=r"Missing 'published' at 'object\.target'.*CLP-15-011",
    ) as refused:
        parse_activity(invite)
    assert str(refused.value).count("'object.target'") == 1


@pytest.mark.spec("CLP-15-007")
def test_top_level_updated_is_not_filled_with_the_receiver_clock() -> None:
    """The activity's own ``updated`` is optional, and absent means absent."""
    body = _body("https://example.org/notes/1")

    activity = parse_activity(body)
    event = extract_stamped(activity)

    assert activity.updated is None
    assert event.activity is None or event.activity.updated is None


@pytest.mark.spec("CLP-15-007")
def test_embargo_without_start_time_extracts_with_no_start_time() -> None:
    """An embargo's ``startTime`` is optional on the wire and is not invented.

    ``endTime`` is what embargo decisions read; nothing decides on the start, so
    an absent one stays absent rather than becoming the receiver's clock.
    """
    obj, extra = KINDS["EmbargoEvent"]
    obj = {key: value for key, value in obj.items() if key != "startTime"}

    domain = _extracted(obj, extra)

    assert isinstance(domain, EmbargoEvent)
    assert domain.start_time is None


#: A replicated ledger entry, shaped as ``Add(CaseLedgerEntry)`` carries it.
LEDGER_ENTRY: dict[str, Any] = {
    "type": "CaseLedgerEntry",
    "id": f"{CASE_ID}/ledger/0",
    "context": CASE_ID,
    "logIndex": 0,
    "logObjectId": "https://example.org/activities/0",
    "semanticType": "create_case",
    "payloadSnapshot": {"id": "https://example.org/activities/0"},
    "prevLogHash": "0" * 64,
    "entryHash": "a" * 64,
    "published": SENDER_PUBLISHED,
    "receivedAt": SENDER_UPDATED,
}

#: The ``Add`` that carries :data:`LEDGER_ENTRY`: to the case's ledger,
#: answering the act the entry commits (ADR-0204).
LEDGER_ADD: dict[str, Any] = {
    "activity_type": "Add",
    "target": f"{CASE_ID}/ledger",
    "context": CASE_ID,
    "inReplyTo": "https://example.org/activities/0",
}


@pytest.mark.spec("CLP-14-002")
def test_replicated_ledger_entry_keeps_the_case_actor_stamps() -> None:
    """A replica keeps the CaseActor's commit and receipt times.

    ``received_at`` is hashed content, so a replica that stamped its own could
    never re-verify the entry; the builder dropped both fields.
    """
    domain = _extracted(LEDGER_ENTRY, LEDGER_ADD)

    assert isinstance(domain, CaseLedgerEntry)
    assert domain.published == datetime.fromisoformat(SENDER_PUBLISHED)
    assert domain.received_at == datetime.fromisoformat(SENDER_UPDATED)


@pytest.mark.spec("CLP-14-002")
@pytest.mark.spec("CLP-15-011")
@pytest.mark.parametrize(
    ("key", "refusal"),
    [
        ("published", VultronParseMissingPublishedError),
        ("receivedAt", VultronParseValidationError),
    ],
)
def test_replicated_ledger_entry_without_its_stamp_is_refused_at_parse(
    key: str, refusal: type[Exception]
) -> None:
    """An entry missing a time it must carry is refused, not stamped locally.

    Refused for that field: no model default supplies the time (ADR-0176).
    An entry is a whole object, so its missing ``published`` is the
    CLP-15-011 refusal.
    """
    entry = {k: v for k, v in LEDGER_ENTRY.items() if k != key}

    with pytest.raises(refusal, match=key):
        parse_activity(_body(entry, "Add"))


@pytest.mark.spec("MV-03-002")
@pytest.mark.spec("CLP-15-009")
def test_embargo_without_end_time_is_refused_at_parse() -> None:
    """``endTime`` is what embargo decisions read, so its absence is refused.

    The wire default was the receiver's clock plus 45 days — an expiry the
    sender never proposed.  The field now has no default at all (#3404), so
    the refusal is Pydantic's own "field required", reported under the wire
    spelling ``endTime``.
    """
    obj, _ = KINDS["EmbargoEvent"]
    obj = {key: value for key, value in obj.items() if key != "endTime"}

    with pytest.raises(VultronParseValidationError, match="endTime"):
        parse_activity(_body(obj))


@pytest.mark.spec("CLP-15-007")
@pytest.mark.parametrize("spelling", list(ABSENT))
def test_inline_object_without_a_type_is_not_stamped_either(
    spelling: str,
) -> None:
    """An inline object that omits ``type`` is carried as received too.

    ``resolve_inline_class`` can only pre-resolve a dict that names its ``type``;
    without one the dict stays raw for the parent field to validate.  Reading
    absences in the parser therefore missed it, and the class the parent chose
    stamped the receiver's clock — which, being the newest value in the list,
    made this status the case's current one ahead of every status the sender
    actually timed.  The read belongs on the class being validated
    (``as_Base.carry_absent_times_on_inbound``), which is the only place that
    knows both that the object has timestamps and which they are.
    """
    # ``context`` is carried because the class the parent chooses is now the
    # core ``CaseStatus`` (ARCH-25-003, ADR-0099), which requires it; the looser
    # wire class it replaced did not.
    #
    # The status carries its ``published``, which CLP-15-010 requires, so the
    # absence under test is ``updated``'s: the ``published`` spellings are
    # reused on a scratch dict.
    scratch = {"published": SENDER_UPDATED}
    ABSENT[spelling](scratch)
    status: dict[str, Any] = {
        "id": "https://example.org/cases/c1/statuses/1",
        "context": CASE_ID,
        "published": SENDER_PUBLISHED,
    }
    if "published" in scratch:
        status["updated"] = scratch["published"]
    case = dict(KINDS["VulnerabilityCase"][0])
    case["caseStatuses"] = [status]

    parsed = parse_activity(_body(case))

    parsed_case = getattr(parsed, "object_", None)
    assert parsed_case is not None
    nested = parsed_case.case_statuses[0]
    assert nested.published == datetime.fromisoformat(SENDER_PUBLISHED)
    assert nested.updated is None


@pytest.mark.spec("CLP-15-007")
def test_a_class_without_timestamps_is_untouched_by_the_inbound_read() -> None:
    """The read only names fields the validated class declares.

    Injecting ``published``/``updated`` blindly would hand a timestamp-less
    class keys it refuses under ``extra="forbid"``, turning an absent time into
    a parse failure for an object that never had one.  ``as_Base`` declares no
    timestamp at all, so it is the case that would break.
    """
    data = {"id": "https://example.org/things/1", "name": "no times here"}

    result = absent_times_as_none(as_Base, dict(data))

    assert result == data


@pytest.mark.spec("CLP-15-010")
def test_extractor_refuses_a_case_status_that_bypassed_the_parser() -> None:
    """The extractor never mints a status time the parser would have refused.

    A parsed status always carries ``published``; one built without validation
    (``model_construct``) does not, and the builder names it rather than
    letting the core default stamp the receiver's clock.
    """
    from vultron.core.models.case_status import CaseStatus
    from vultron.wire.as2.extractor._builders.statuses import (
        _build_case_status_object,
    )

    untimed = CaseStatus.model_construct(
        id_="https://example.org/case-statuses/1",
        context=CASE_ID,
        published=None,
    )

    with pytest.raises(
        VultronParseMissingPublishedError, match="case-statuses/1"
    ):
        _build_case_status_object(untimed)


@pytest.mark.spec("CLP-15-011")
@pytest.mark.parametrize("builder", ["report", "note"])
def test_extractor_refuses_a_whole_object_that_bypassed_the_parser(
    builder: str,
) -> None:
    """No builder mints a time the parser would have refused.

    An object built without validation carries no ``published``; each
    builder names it rather than letting a stand-in time through.
    """
    from types import SimpleNamespace

    from vultron.wire.as2.extractor._builders.objects import (
        _build_note_object,
        _build_report_object,
    )

    untimed = SimpleNamespace(
        id_="https://example.org/objects/untimed-1",
        content="x",
        published=None,
    )
    build = {"report": _build_report_object, "note": _build_note_object}

    with pytest.raises(
        VultronParseMissingPublishedError, match=r"untimed-1.*CLP-15-011"
    ):
        build[builder](untimed)


@pytest.mark.spec("CLP-15-010")
@pytest.mark.spec("EH-07-001")
def test_untimed_status_refusal_names_every_fault_in_the_activity() -> None:
    """Every untimed status, and every other fault beside them, is named.

    Untyped, so the case's ``caseStatuses`` field validates all three in one
    pass and one ``ValidationError`` carries every fault.
    """
    status = _untimed_status("omitted")
    del status["type"]
    case = {
        **KINDS["VulnerabilityCase"][0],
        "published": SENDER_PUBLISHED,
        "caseStatuses": [
            {
                **status,
                "id": f"{CASE_ID}/s/0",
                "published": SENDER_PUBLISHED,
                "emState": "BOGUS",
            },
            {**status, "id": f"{CASE_ID}/s/1"},
            {**status, "id": f"{CASE_ID}/s/2"},
        ],
    }

    with pytest.raises(VultronParseMissingPublishedError) as refused:
        parse_activity(_body(case))

    message = str(refused.value)
    assert "'object.caseStatuses[1]', 'object.caseStatuses[2]'" in message
    assert "also refused: object.caseStatuses[0].emState" in message
    assert "BOGUS" in message
    assert "valid string" not in message


@pytest.mark.spec("CM-29-004")
@pytest.mark.parametrize("statuses", ["absent", "empty"])
def test_parse_refuses_a_case_with_no_case_statuses(statuses: str) -> None:
    """A received case carries its own status history; none is seeded."""
    case = dict(KINDS["VulnerabilityCase"][0])
    case.pop("caseStatuses", None)
    if statuses == "empty":
        case["caseStatuses"] = []

    with pytest.raises(VultronParseValidationError, match="CM-29-004"):
        parse_activity(_body(case))


@pytest.mark.spec("CM-29-004")
def test_authored_case_without_statuses_is_seeded() -> None:
    """The refusal is the inbound path's: a case this process builds is seeded."""
    from vultron.core.models.case import VulnerabilityCase

    case = make(VulnerabilityCase, attributed_to=ACTOR, id_=CASE_ID)

    assert len(case.case_statuses) == 1


@pytest.mark.spec("CLP-15-011")
@pytest.mark.spec("CM-23-044")
def test_a_consent_row_in_a_participant_needs_no_published() -> None:
    """A participant's consent rows carry no time (CM-23-044), so they are
    exempt, while the participant holding them still carries its own."""
    participant = dict(KINDS["CaseParticipant"][0])
    participant["embargoConsents"] = [
        {
            "type": "EmbargoConsent",
            "embargoId": "https://example.org/embargoes/1",
            "state": "UNINVITED",
            "attributedTo": ACTOR,
        }
    ]

    parsed = _parsed(participant, KINDS["CaseParticipant"][1])

    assert isinstance(parsed, CaseParticipant)
    (row,) = parsed.embargo_consents
    assert row.published is None


def _untimed(type_: object) -> dict[str, Any]:
    """An object with no ``published`` whose ``type`` is *type_*."""
    return {"type": type_, "id": "https://example.org/objects/1", "name": "x"}


def _inbound[M: BaseModel](cls: type[M], data: dict[str, Any]) -> M:
    return cls.model_validate(
        data, context={as_Base.INBOUND_CONTEXT_KEY: True}
    )


def _generic(name: str) -> type[Any]:
    """The generic class a slot admitting any object validates into."""
    from vultron.wire.as2.vocab.base.objects.base import as_Object

    return {"as_Object": as_Object, "CoreObject": CoreObject}[name]


@pytest.mark.spec("CLP-15-011")
@pytest.mark.parametrize(
    ("generic", "type_"),
    [
        *(
            pytest.param(generic, type_, id=f"{generic}-{type_}")
            for generic in ("as_Object", "CoreObject")
            for type_ in ("Person", "Organization", "Service")
        ),
        # Core receives the narrowed term, never the list (ADR-0196).
        pytest.param("as_Object", ["Foo", "Person"], id="as_Object-list"),
    ],
)
def test_a_generic_slot_passes_an_untimed_object_whose_type_is_exempt(
    generic: str, type_: object
) -> None:
    """A slot that admits any object reads a nested profile through a
    generic class; the profile its ``type`` names is exempt, so it passes."""
    parsed = _inbound(_generic(generic), _untimed(type_))

    assert parsed.published is None


@pytest.mark.spec("CLP-15-011")
@pytest.mark.spec("ARCH-25-034")
@pytest.mark.parametrize("type_", ["Collection", "OrderedCollection"])
@pytest.mark.parametrize("generic", ["as_Object", "CoreObject"])
def test_a_generic_slot_passes_an_untimed_collection(
    generic: str, type_: str
) -> None:
    """A collection is exempt in a generic slot on both sides: core owns the
    collection classes (ADR-0208), so its generic slot knows one by class."""
    parsed = _inbound(_generic(generic), _untimed(type_))

    assert parsed.published is None


@pytest.mark.spec("CLP-15-011")
@pytest.mark.parametrize(
    "type_",
    ["Note", "Bogus", ["Note", "Person"], ["Person", "Note"]],
    ids=[
        "non-exempt",
        "unknown",
        "ambiguous-list",
        "ambiguous-list-reordered",
    ],
)
@pytest.mark.parametrize("generic", ["as_Object", "CoreObject"])
def test_a_generic_slot_refuses_an_untimed_object_whose_type_is_not_exempt(
    generic: str, type_: object
) -> None:
    """The exemption follows only a ``type`` naming an exempt class: a
    non-exempt type and an unknown one are refused without ``published``,
    and a list naming no single class is refused before its time is read."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match=r"CLP-15-011|none is a subtype"):
        _inbound(_generic(generic), _untimed(type_))


@pytest.mark.spec("CLP-15-011")
@pytest.mark.parametrize("spoof", ["Actor", "Person", "Collection"])
def test_a_typed_class_is_not_exempted_by_the_type_its_data_names(
    spoof: str,
) -> None:
    """A class that declares its own type is judged by itself: a ``Note``
    whose data calls it an exempt kind is still refused without
    ``published``, though ``as_Note`` admits that ``type`` value."""
    from pydantic import ValidationError

    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    with pytest.raises(ValidationError, match="CLP-15-011"):
        _inbound(as_Note, _untimed(spoof))
