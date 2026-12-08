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
"""A received case, report, note, case status or ledger entry reaches core
with every field its sender put on it (#6565).

Each test parses a whole body and extracts it, end to end.  The parsed case,
report, status and entry already *are* the core class (ARCH-25-003), so the
extracted object equals the parsed one.  A note parses as the wire ``as_Note``
and reaches core as a ``VultronNote`` carrying every field, with the two
reductions its core fields require (one actor id, one IRI) and nothing else
dropped (ARCH-25-009, AKM-02-006).
"""

from collections.abc import Callable
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from test.support.objects import make
from test.support.received import TEST_SENDER_POSITION, extract_stamped
from vultron.adapters.driven.wire_render import As2WireRenderAdapter
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.note import VultronNote
from vultron.core.models.report import VulnerabilityReport
from vultron.wire.as2.extractor._builders.objects import (
    _build_case_ledger_entry_object,
    _build_case_object,
    _build_note_object,
    _build_report_object,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.links import as_Link

_PUBLISHED = "2026-10-26T12:00:00+00:00"
_OWNER = "https://example.org/actors/case-manager"
_FINDER = "https://example.org/actors/finder"
_CASE_ID = "https://example.org/cases/kept-whole"

#: AS2 fields no builder named before #6565, each off its default, so an
#: object rebuilt from a field list differs from the one sent.
_GENERAL: dict[str, Any] = {
    "summary": "what the sender said in brief",
    "tag": ["https://example.org/tags/kept"],
    "contentMap": {"en": "kept", "de": "behalten"},
    "summaryMap": {"en": "kept in brief"},
    "mediaType": "text/plain",
    "preview": "a preview the sender wrote",
    "to": ["https://example.org/actors/vendor"],
    "inReplyTo": "https://example.org/activities/earlier",
    "startTime": _PUBLISHED,
    "image": "https://example.org/images/kept.png",
}


def _body(
    activity_type: str, obj: dict[str, Any], **extra: Any
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "type": activity_type,
        "id": f"https://example.org/activities/{activity_type.lower()}-1",
        "published": _PUBLISHED,
        "actor": _OWNER,
        "object": obj,
    }
    body.update(extra)
    return body


def _parsed_and_extracted(
    activity_type: str, obj: dict[str, Any], **extra: Any
) -> tuple[object, CoreObject]:
    """The nested object as parsed, and as the extracted event carries it."""
    activity = parse_activity(_body(activity_type, obj, **extra))
    event = extract_stamped(activity)
    extracted = event.object_
    assert isinstance(extracted, CoreObject)
    return getattr(activity, "object_", None), extracted


def _wire(obj: CoreObject) -> dict[str, Any]:
    return As2WireRenderAdapter().render(obj)


@pytest.mark.spec("ARCH-25-009")
@pytest.mark.spec("AKM-02-006")
def test_a_received_case_reaches_core_with_every_field_it_carried() -> None:
    report = make(VulnerabilityReport, content="a bug", attributed_to=_FINDER)
    case = make(
        VulnerabilityCase,
        id_=_CASE_ID,
        attributed_to=_OWNER,
        notes=["https://example.org/notes/1"],
        parent_cases=["https://example.org/cases/parent"],
        child_cases=["https://example.org/cases/child"],
        sibling_cases=["https://example.org/cases/sibling"],
        stub_summary="what the stub says",
        pending_embargo_proposal_index={
            "https://example.org/embargoes/1": "https://example.org/invites/1"
        },
        vulnerability_reports=[report],
    )
    sent = {**_wire(case), **_GENERAL}

    parsed, extracted = _parsed_and_extracted(
        "Announce",
        sent,
        to=["https://example.org/actors/vendor"],
        context=_CASE_ID,
        ledgerPosition=TEST_SENDER_POSITION.model_dump(by_alias=True),
    )

    assert isinstance(parsed, VulnerabilityCase)
    assert isinstance(extracted, VulnerabilityCase)
    assert extracted.model_dump() == parsed.model_dump()
    assert extracted.notes == case.notes
    assert extracted.parent_cases == case.parent_cases
    assert extracted.child_cases == case.child_cases
    assert extracted.sibling_cases == case.sibling_cases
    assert extracted.stub_summary == case.stub_summary
    assert (
        extracted.pending_embargo_proposal_index
        == case.pending_embargo_proposal_index
    )
    # Carried inline as sent, not reduced to the report's id (ARCH-25-009).
    assert extracted.vulnerability_reports == [report]
    assert extracted.tag == _GENERAL["tag"]
    assert extracted.content_map == _GENERAL["contentMap"]


@pytest.mark.spec("ARCH-25-009")
@pytest.mark.spec("AKM-02-006")
def test_a_received_report_reaches_core_with_every_field_it_carried() -> None:
    report = make(VulnerabilityReport, content="a bug", attributed_to=_FINDER)
    sent = {
        **_wire(report),
        **_GENERAL,
        "context": _CASE_ID,
        "generator": "https://example.org/tools/scanner",
        "location": "https://example.org/places/lab",
        "duration": "PT1H",
    }

    parsed, extracted = _parsed_and_extracted(
        "Offer", sent, actor=_FINDER, target=_OWNER, to=[_OWNER]
    )

    assert isinstance(parsed, VulnerabilityReport)
    assert isinstance(extracted, VulnerabilityReport)
    assert extracted.model_dump() == parsed.model_dump()
    assert extracted.generator == sent["generator"]
    assert extracted.in_reply_to == _GENERAL["inReplyTo"]
    assert extracted.media_type == "text/plain"
    assert extracted.context == _CASE_ID


def _sent_note(**fields: Any) -> dict[str, Any]:
    return {
        "type": "Note",
        "id": "https://example.org/notes/kept",
        "published": _PUBLISHED,
        "content": "the vendor confirmed",
        "attributedTo": _OWNER,
        "context": _CASE_ID,
        **_GENERAL,
        "attachment": [
            {"type": "Link", "href": "https://example.org/files/poc"}
        ],
        **fields,
    }


@pytest.mark.spec("ARCH-25-009")
@pytest.mark.spec("AKM-02-006")
def test_a_received_note_reaches_core_with_every_field_it_carried() -> None:
    _, extracted = _parsed_and_extracted(
        "Add", _sent_note(), target=_CASE_ID, context=_CASE_ID
    )

    assert isinstance(extracted, VultronNote)
    assert extracted.summary == _GENERAL["summary"]
    assert extracted.tag == _GENERAL["tag"]
    assert extracted.content_map == _GENERAL["contentMap"]
    assert extracted.summary_map == _GENERAL["summaryMap"]
    assert extracted.media_type == "text/plain"
    assert extracted.preview == _GENERAL["preview"]
    assert extracted.to == _GENERAL["to"]
    assert extracted.image == _GENERAL["image"]
    assert extracted.start_time is not None
    assert extracted.in_reply_to == _GENERAL["inReplyTo"]
    assert extracted.context == _CASE_ID
    assert isinstance(extracted.attachment, list)
    (link,) = extracted.attachment
    assert isinstance(link, as_Link)
    assert link.href == "https://example.org/files/poc"


@pytest.mark.spec("ARCH-25-009")
def test_a_received_notes_owner_and_url_reduce_to_one_iri() -> None:
    """The two reductions the core note requires, and only those.

    The core ``attributedTo`` and ``url`` each hold one IRI, so an inline
    actor reduces to its id and a ``Link`` url to its ``href``.
    """
    sent = _sent_note(
        attributedTo={"type": "Person", "id": _OWNER, "name": "CM"},
        url={"type": "Link", "href": "https://example.org/notes/kept.html"},
    )

    _, extracted = _parsed_and_extracted(
        "Add", sent, target=_CASE_ID, context=_CASE_ID
    )

    assert isinstance(extracted, VultronNote)
    assert extracted.attributed_to == _OWNER
    assert extracted.url == "https://example.org/notes/kept.html"


@pytest.mark.spec("ARCH-25-009")
def test_a_received_notes_array_context_and_own_jsonld_context_are_kept() -> (
    None
):
    """``context`` stays the array sent, and a ``@context`` the sender wrote
    on the note itself is the note's, kept like the other kept-whole objects'.
    """
    own_context = [
        "https://www.w3.org/ns/activitystreams",
        "https://example.org/ns",
    ]
    sent = _sent_note(context=[_CASE_ID], **{"@context": own_context})

    _, extracted = _parsed_and_extracted(
        "Add", sent, target=_CASE_ID, context=_CASE_ID
    )

    assert isinstance(extracted, VultronNote)
    assert extracted.context == [_CASE_ID]
    assert extracted.context_ == own_context


_NOT_CORE = SimpleNamespace(
    id_="https://example.org/objects/not-core",
    content="a look-alike",
    published=datetime(2026, 10, 26, 12, tzinfo=UTC),
    attributed_to=_OWNER,
    ledger_position=TEST_SENDER_POSITION,
)


@pytest.mark.parametrize(
    "build",
    [
        _build_report_object,
        _build_note_object,
        _build_case_object,
        _build_case_ledger_entry_object,
    ],
)
def test_an_object_that_is_not_the_core_class_is_not_rebuilt(
    build: Callable[[object], dict[str, Any]],
) -> None:
    """Only the parsed core object is kept; a look-alike yields no object,
    as for the participant builder."""
    assert build(_NOT_CORE) == {}


@pytest.mark.spec("ARCH-25-009")
@pytest.mark.spec("AKM-02-006")
def test_a_received_case_status_reaches_core_with_every_field_it_carried() -> (
    None
):
    status = make(CaseStatus, context=_CASE_ID, attributed_to=_OWNER)
    sent = {**_wire(status), **_GENERAL}

    parsed, extracted = _parsed_and_extracted(
        "Add", sent, target=_CASE_ID, context=_CASE_ID
    )

    assert isinstance(parsed, CaseStatus)
    assert isinstance(extracted, CaseStatus)
    assert extracted.model_dump() == parsed.model_dump()
    assert extracted.summary == _GENERAL["summary"]
    assert extracted.tag == _GENERAL["tag"]


@pytest.mark.spec("ARCH-25-009")
@pytest.mark.spec("CLP-07-013")
def test_a_received_ledger_entry_reaches_core_with_every_field_it_carried() -> (
    None
):
    sent: dict[str, Any] = {
        "type": "CaseLedgerEntry",
        "id": f"{_CASE_ID}/ledger/0",
        "context": _CASE_ID,
        "logIndex": 0,
        "logObjectId": "https://example.org/activities/0",
        "semanticType": "create_case",
        "payloadSnapshot": {"id": "https://example.org/activities/0"},
        "prevLogHash": "0" * 64,
        "entryHash": "a" * 64,
        "published": _PUBLISHED,
        "receivedAt": _PUBLISHED,
        "name": "the case was created",
        "summary": _GENERAL["summary"],
        "tag": _GENERAL["tag"],
    }

    parsed, extracted = _parsed_and_extracted(
        "Add",
        sent,
        target=f"{_CASE_ID}/ledger",
        context=_CASE_ID,
        inReplyTo="https://example.org/activities/0",
    )

    assert isinstance(parsed, CaseLedgerEntry)
    assert isinstance(extracted, CaseLedgerEntry)
    assert extracted.model_dump() == parsed.model_dump()
    assert extracted.name == sent["name"]
    assert extracted.tag == _GENERAL["tag"]
