#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

# python
import json
import uuid
from typing import Any, cast

import pytest
from _pytest.monkeypatch import MonkeyPatch
from fastapi import status
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from test.support.case_owner import CASE_OWNER_ID
from test.support.inbox_posts import store_snapshot
from test.support.objects import make
from test.support.signing import signed_body
from vultron.adapters.driven.actor_hosts import canonical_actor_uri
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    get_all_actor_datalayers,
    get_datalayer,
)
from vultron.adapters.driving.fastapi.routers.actors._lookup import (
    _ACTOR_RECORD_TYPES,
    _find_actor_record_by_id,
)
from vultron.adapters.driving.fastapi.routers.actors._routes import (
    mailbox as mailbox_routes,
    registry as registry_routes,
)
from vultron.adapters.utils import strip_id_prefix
from vultron.core.models._helpers import URN_UUID_PREFIX
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_reference import CVE_REFERENCE_TAG_RELS
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import (
    EmDimension,
    PxaDimension,
    RmDimension,
    VfDimension,
)
from vultron.core.states.cs import CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.wire.as2 import signing
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Create
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.examples.content_offer import (
    offer_case_reference_to_case,
)
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import (  # noqa: F401
    as_CaseStatus,
    as_ParticipantStatus,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)

_ACTOR_ID = "https://example.org/actors/alice"

# Ids used in action-rules and sub-route tests. The actor is hosted here, so
# its id is the URL that reaches it; the case and participant are plain objects
# and keep opaque urns.
_LOCAL_ACTOR_ID = canonical_actor_uri("participant-1")
_URN_CASE_ID = "urn:uuid:aaaaaaaa-0000-0000-0000-000000000003"
_URN_PARTICIPANT_ID = "urn:uuid:aaaaaaaa-0000-0000-0000-000000000004"


def _route_key(object_id: str) -> str:
    return strip_id_prefix(object_id)


@pytest.fixture
def urn_actor_dl() -> SqliteDataLayer:
    """The urn actor's own store — the one the route will open for it."""
    from vultron.adapters.driven.datalayer_sqlite import get_datalayer

    return get_datalayer(_LOCAL_ACTOR_ID, db_url="sqlite:///:memory:")


def test_created_actors_fixture_has_expected_count(
    created_actors: list[Any],
) -> None:
    assert len(created_actors) == 6  # matches _actor_classes in conftest


@pytest.mark.spec("HTTP-03-001")
def test_get_actors_list_returns_all_actors(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    resp = client_actors.get("/actors/")
    assert resp.status_code == status.HTTP_200_OK
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) == len(created_actors)


def test_get_actor_by_id_returns_actor_object(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    for actor in created_actors:
        resp = client_actors.get(f"/actors/{_route_key(actor.id_)}")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert isinstance(data, dict)
        assert "id" in data
        assert data["id"].endswith(actor.id_)


@pytest.mark.spec("HTTP-03-005")
def test_get_actor_not_found_returns_404(client_actors: TestClient) -> None:
    resp = client_actors.get("/actors/nonexistent-actor-id")
    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.spec("IE-02-003")
@pytest.mark.spec("IE-02-004")
@pytest.mark.spec("IE-02-005")
@pytest.mark.spec("IE-07-001")
@pytest.mark.spec("HTTP-03-006")
@pytest.mark.parametrize(
    "method", ["GET", "HEAD", "OPTIONS", "PUT", "PATCH", "DELETE"]
)
@pytest.mark.parametrize("path_suffix", ["/inbox", "/inbox/"])
def test_non_post_on_inbox_path_returns_405(
    client_actors: TestClient,
    created_actors: list[Any],
    method: str,
    path_suffix: str,
) -> None:
    """The inbox has no read surface; every non-POST method is refused.

    Both trailing-slash forms are pinned because ``actors_get`` is a path
    catch-all: without an explicit refusal an unrouted GET on either form falls
    into the profile route and answers 404, not 405 (#3844). The ``Allow``
    header is pinned too: a method left off the refusal route would still 405
    through Starlette's partial match, but advertising the refused methods.
    """
    for actor in created_actors:
        resp = client_actors.request(
            method, f"/actors/{_route_key(actor.id_)}{path_suffix}"
        )
        assert resp.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
        assert resp.headers["allow"] == "POST"


@pytest.mark.spec("IE-02-002")
@pytest.mark.spec("HTTP-03-003")
def test_post_activity_to_actor_inbox_accepted(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    for actor in created_actors:
        note = make(as_Note, content="This is a test note.")
        activity = make(as_Create, object_=note, actor=actor.id_)
        payload = signed_body(jsonable_encoder(activity, exclude_none=True))
        resp = client_actors.post(
            f"/actors/{_route_key(actor.id_)}/inbox/", json=payload
        )
        assert resp.status_code == status.HTTP_202_ACCEPTED


@pytest.mark.spec("IE-04-002")
def test_post_non_activity_to_actor_inbox_returns_422(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    for actor in created_actors:
        note = make(
            as_Note, id_="urn:uuid:test-note", content="This is a test note."
        )
        payload = jsonable_encoder(note, exclude_none=True)
        resp = client_actors.post(
            f"/actors/{_route_key(actor.id_)}/inbox/", json=payload
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


@pytest.mark.spec("IE-07-001")
@pytest.mark.spec("HTTP-03-004")
@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"not json", id="not-json"),
        pytest.param(b'{"id": ', id="truncated"),
        pytest.param(b'{"ratio": NaN}', id="nan"),
        pytest.param(b'{"ratio": Infinity}', id="infinity"),
        pytest.param(b'{"name": "\xff"}', id="not-utf8"),
        pytest.param('{"type": "Create"}'.encode("utf-16"), id="utf-16"),
        pytest.param('{"type": "Create"}'.encode("utf-32"), id="utf-32"),
        pytest.param(b'\xef\xbb\xbf{"type": "Create"}', id="utf-8-bom"),
    ],
)
def test_post_undecodable_body_to_actor_inbox_returns_400(
    client_actors: TestClient, created_actors: list[Any], body: bytes
) -> None:
    """A body that is not JSON by RFC 8259's grammar is malformed: 400.

    The inbox decodes the body itself, before it verifies the proof
    (SIG-03-003), so its answer is the inbox's, not FastAPI's default.
    ``NaN`` and ``Infinity`` are not RFC 8259 JSON, though Python's parser
    reads them, and nor is UTF-16, UTF-32 or a byte-order mark (RFC 8259
    section 8.1), though Python's parser detects them.
    """
    actor = created_actors[0]
    resp = client_actors.post(
        f"/actors/{_route_key(actor.id_)}/inbox/",
        content=body,
        headers={"Content-Type": "application/activity+json"},
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST, resp.text
    assert resp.json()["detail"]["error"] == "JsonSyntaxError"


@pytest.mark.spec("IE-04-002")
@pytest.mark.spec("IE-07-002")
@pytest.mark.parametrize(
    ("body", "reason"),
    [
        pytest.param(b"[1, 2]", "not a JSON array", id="json-not-an-object"),
        pytest.param(b'"Create"', "not a JSON string", id="json-string"),
        pytest.param(
            b'{"type": "Create", "type": "Note"}',
            "more than once",
            id="duplicate-key",
        ),
        pytest.param(
            b'{"count": 1e400}', "too large for a double", id="overflow"
        ),
        pytest.param(
            b'{"object": '
            + b"[" * signing.MAX_JSON_DEPTH
            + b"]" * signing.MAX_JSON_DEPTH
            + b"}",
            "nested too deeply",
            id="nested-too-deeply",
        ),
    ],
)
def test_post_well_formed_json_the_inbox_refuses_returns_422(
    client_actors: TestClient,
    created_actors: list[Any],
    body: bytes,
    reason: str,
) -> None:
    """Well-formed JSON the inbox will not read is content it refuses: 422.

    A value that is not an object cannot be an activity, and a duplicate key
    or an overflowing number is read differently by different parsers, so
    the receiver cannot be sure what the sender signed (I-JSON, RFC 7493).
    Nesting past ``MAX_JSON_DEPTH`` is more than the receiver will process.
    """
    actor = created_actors[0]
    resp = client_actors.post(
        f"/actors/{_route_key(actor.id_)}/inbox/",
        content=body,
        headers={"Content-Type": "application/activity+json"},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    detail = resp.json()["detail"]
    assert detail["error"] == "ValidationError"
    assert reason in detail["message"]


@pytest.mark.spec("CM-34-015")
def test_post_offer_of_an_ambiguous_case_reference_returns_422(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """A ``public_not_disclosing`` reference tagged ``exploit`` fails to
    parse at the inbox edge: the sender's delivery is answered 422 with the
    reason, naming the two explicit forms, and no inbox run starts, so the
    CASE_MANAGER sends no refusal notice."""
    actor = created_actors[0]
    payload = offer_case_reference_to_case().model_dump(
        mode="json", by_alias=True, exclude_none=True
    )
    payload["actor"] = actor.id_
    payload["object"]["actor"] = actor.id_
    payload["object"]["object"]["url"]["rel"] = [
        CVE_REFERENCE_TAG_RELS["exploit"]
    ]
    assert payload["object"]["object"]["visibility"] == "public_not_disclosing"

    resp = client_actors.post(
        _inbox_path(actor.id_), json=signed_body(payload)
    )

    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, resp.text
    assert "mark it 'public_disclosing'" in resp.text
    assert "drop the 'exploit' tag" in resp.text


@pytest.mark.spec("CM-05-031")
@pytest.mark.parametrize("tag", ["mitigation", "signature"])
def test_post_offer_of_a_public_defense_with_no_publisher_returns_422(
    client_actors: TestClient, created_actors: list[Any], tag: str
) -> None:
    """A public mitigation or detection reference that states no publisher
    fails to parse at the inbox edge: the delivery is answered 422 with the
    reason, and no inbox run starts."""
    actor = created_actors[0]
    payload = offer_case_reference_to_case().model_dump(
        mode="json", by_alias=True, exclude_none=True
    )
    payload["actor"] = actor.id_
    payload["object"]["actor"] = actor.id_
    reference = payload["object"]["object"]
    reference["url"]["rel"] = [CVE_REFERENCE_TAG_RELS[tag]]
    reference.pop("attributedTo", None)
    assert reference["visibility"] == "public_not_disclosing"

    resp = client_actors.post(
        _inbox_path(actor.id_), json=signed_body(payload)
    )

    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, resp.text
    assert "states no publisher" in resp.text
    assert "attributedTo" in resp.text


@pytest.mark.spec("CLP-15-010")
def test_post_untimed_case_status_to_actor_inbox_returns_422(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """A case status with no ``published`` is refused at the inbox edge."""
    actor = created_actors[0]
    case_id = "https://example.org/cases/untimed"
    payload = {
        "type": "Add",
        "id": "https://example.org/activities/untimed-status",
        "actor": actor.id_,
        "published": "2026-01-02T03:04:05+00:00",
        "object": {
            "type": "CaseStatus",
            "id": f"{case_id}/statuses/1",
            "context": case_id,
            "emState": "NONE",
        },
        "target": case_id,
    }
    resp = client_actors.post(
        _inbox_path(actor.id_), json=signed_body(payload)
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert "CLP-15-011" in resp.text


def _inbox_path(actor_id: str) -> str:
    return f"/actors/{_route_key(actor_id)}/inbox/"


def _record_scheduled_pipelines(monkeypatch: MonkeyPatch) -> list[str | None]:
    """Replace the inbox background task with a recorder of the ids it is given.

    The endpoint schedules ``run_inbox_pipeline`` only once an activity has
    passed ingress, so a call recorded here means the activity was put on the
    processing path.  It is given the verified body, whose ``id`` is
    recorded.
    """
    scheduled: list[str | None] = []

    def _record(body: object, *_args: object, **_kwargs: object) -> None:
        # The route hands the task the verified body, not a parsed copy.
        assert isinstance(body, dict), type(body)
        scheduled.append(body.get("id"))

    monkeypatch.setattr(mailbox_routes, "run_inbox_pipeline", _record)
    return scheduled


_PUBLISHED = "2026-01-02T03:04:05+00:00"


@pytest.mark.spec("IE-04-001")
@pytest.mark.parametrize(
    ("body", "reason"),
    [
        pytest.param(
            {
                "type": "Question",
                "id": "https://example.org/activities/two-answer-forms",
                "published": _PUBLISHED,
                "anyOf": [
                    {
                        "type": "Note",
                        "published": _PUBLISHED,
                        "id": "https://example.org/notes/yes",
                        "name": "yes",
                    }
                ],
                "oneOf": [
                    {
                        "type": "Note",
                        "published": _PUBLISHED,
                        "id": "https://example.org/notes/no",
                        "name": "no",
                    }
                ],
            },
            "mutually exclusive",
            id="question-with-both-answer-forms",
        ),
        pytest.param(
            {
                "type": "Reject",
                "id": "https://example.org/activities/objectless-reject",
                "published": _PUBLISHED,
            },
            "Field required",
            id="reject-with-no-object",
        ),
    ],
)
def test_an_activity_not_in_its_types_form_is_refused_before_processing(
    client_actors: TestClient,
    created_actors: list[Any],
    monkeypatch: pytest.MonkeyPatch,
    body: dict[str, list[dict] | str] | dict[str, str],
    reason: str,
) -> None:
    """The endpoint checks each body against the form its type requires.

    Both bodies name a known activity type and are valid JSON, but break a rule
    of that type's form: a ``Question`` offers ``anyOf`` or ``oneOf``, never
    both (AS2 §4.1), and no ``Reject`` may name no object (SYNC-16-028). Each
    is refused with 422 and never scheduled for processing.
    """
    scheduled = _record_scheduled_pipelines(monkeypatch)
    actor = created_actors[0]
    resp = client_actors.post(
        _inbox_path(actor.id_), json=signed_body({**body, "actor": actor.id_})
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, resp.text
    assert reason in resp.text
    assert scheduled == []


@pytest.mark.spec("IE-04-001")
def test_an_activity_in_its_types_form_is_scheduled_for_processing(
    client_actors: TestClient,
    created_actors: list[Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The contrast case: a well-formed activity reaches the processing path."""
    scheduled = _record_scheduled_pipelines(monkeypatch)
    actor = created_actors[0]
    activity = make(
        as_Create, object_=make(as_Note, content="hello"), actor=actor.id_
    )
    resp = client_actors.post(
        _inbox_path(actor.id_),
        json=signed_body(jsonable_encoder(activity, exclude_none=True)),
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    assert scheduled == [activity.id_]


@pytest.mark.spec("IE-08-001")
@pytest.mark.parametrize("path_suffix", ["/inbox", "/inbox/"])
def test_an_accepted_delivery_is_answered_with_an_empty_202(
    client_actors: TestClient, created_actors: list[Any], path_suffix: str
) -> None:
    """A 202 carries no body: not even JSON ``null`` (IE-08-001).

    Both registrations are pinned: ``/inbox`` is the address a hosted actor's
    profile names (OX-12-009), ``/inbox/`` the documented one.
    """
    actor = created_actors[0]
    activity = make(
        as_Create, object_=make(as_Note, content="hello"), actor=actor.id_
    )
    resp = client_actors.post(
        f"/actors/{_route_key(actor.id_)}{path_suffix}",
        json=signed_body(jsonable_encoder(activity, exclude_none=True)),
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    assert resp.content == b""


@pytest.mark.spec("IE-08-002")
@pytest.mark.xfail(
    strict=True,
    reason=(
        "IE-08-002: an inbox refusal answers FastAPI's {'detail': ...} body,"
        " not the EH-05-001 error body. Tracked by #5756."
    ),
)
def test_a_refused_delivery_carries_the_error_body(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """A refusal carries top-level ``error``, ``message`` and ``status``."""
    actor = created_actors[0]
    resp = client_actors.post(
        _inbox_path(actor.id_),
        json=signed_body(
            {
                "type": "Bogus",
                "id": "https://example.org/activities/bogus",
                "actor": actor.id_,
                "published": _PUBLISHED,
            }
        ),
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    body = resp.json()
    assert isinstance(body.get("error"), str)
    assert isinstance(body.get("message"), str)
    assert body.get("status") == status.HTTP_422_UNPROCESSABLE_CONTENT


def _create_note_body(actor_id: str) -> str:
    activity = make(
        as_Create, object_=make(as_Note, content="hello"), actor=actor_id
    )
    return json.dumps(
        signed_body(jsonable_encoder(activity, exclude_none=True))
    )


@pytest.mark.spec("HTTP-01-001")
@pytest.mark.spec("HTTP-01-002")
@pytest.mark.parametrize(
    "media_type",
    [
        "application/activity+json",
        'application/ld+json; profile="https://www.w3.org/ns/activitystreams"',
    ],
)
def test_inbox_accepts_both_activitystreams_media_types(
    client_actors: TestClient, created_actors: list[Any], media_type: str
) -> None:
    """Both media types ActivityPub names for delivery are accepted."""
    actor = created_actors[0]
    resp = client_actors.post(
        _inbox_path(actor.id_),
        content=_create_note_body(actor.id_),
        headers={"Content-Type": media_type},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


@pytest.mark.spec("HTTP-03-007")
@pytest.mark.spec("IE-03-003")
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=(
        "HTTP-03-007: the inbox enforces no request body size limit, so an "
        "oversized body is not answered 413. Tracked by #4596."
    ),
)
def test_oversized_inbox_body_answers_413(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """A body over the 1 MB default limit (HTTP-02-001) is answered 413."""
    actor = created_actors[0]
    resp = client_actors.post(
        _inbox_path(actor.id_),
        content=b" " * (2 * 1024 * 1024)
        + _create_note_body(actor.id_).encode(),
        headers={"Content-Type": "application/activity+json"},
    )
    assert resp.status_code == status.HTTP_413_CONTENT_TOO_LARGE


@pytest.mark.spec("HTTP-01-003")
@pytest.mark.spec("HTTP-03-008")
@pytest.mark.spec("IE-03-001")
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=(
        "HTTP-03-008: the inbox does not check Content-Type, so a body sent "
        "with a media type other than ActivityStreams is not answered 415. "
        "Tracked by #4666."
    ),
)
def test_inbox_body_with_a_non_as2_media_type_answers_415(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """A well-formed activity sent as ``text/plain`` is refused with 415."""
    actor = created_actors[0]
    resp = client_actors.post(
        _inbox_path(actor.id_),
        content=_create_note_body(actor.id_),
        headers={"Content-Type": "text/plain"},
    )
    assert resp.status_code == status.HTTP_415_UNSUPPORTED_MEDIA_TYPE


#: Placeholder burst size; #4667 sets the real limit and rewrites the test.
_RATE_LIMIT_BURST = 100


@pytest.mark.spec("HTTP-03-010")
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=(
        "HTTP-03-010: the API enforces no rate limit, so no request is ever "
        "answered 429. Tracked by #4667."
    ),
)
def test_a_burst_over_the_rate_limit_answers_429(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """A burst of requests from one client draws at least one 429."""
    path = f"/actors/{_route_key(created_actors[0].id_)}/profile"
    codes = {
        client_actors.get(path).status_code for _ in range(_RATE_LIMIT_BURST)
    }
    assert status.HTTP_429_TOO_MANY_REQUESTS in codes


@pytest.mark.spec("IE-02-001")
def test_get_actor_profile_returns_discovery_fields(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    for actor in created_actors:
        resp = client_actors.get(f"/actors/{_route_key(actor.id_)}/profile")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert "id" in data
        assert data["id"].endswith(actor.id_)
        assert "type" in data
        assert "inbox" in data
        assert "outbox" in data
        assert isinstance(data["inbox"], str), "inbox must be a URL string"
        assert isinstance(data["outbox"], str), "outbox must be a URL string"


@pytest.mark.spec("ARCH-12-006")
def test_get_actor_profile_publishes_the_inbox_its_record_states(
    client_actors: TestClient,
) -> None:
    """A stated inbox is published as stated; only an absent one is filled.

    The fallback is the address this node routes for the hosted actor, so it
    never overrides what the profile itself states.
    """
    from vultron.adapters.driven.actor_hosts import canonical_actor_uri
    from vultron.adapters.driven.datalayer_sqlite import get_datalayer
    from vultron.adapters.driven.db_record import object_to_record
    from vultron.core.models.actor import VultronOrganization

    actor_id = canonical_actor_uri("stated-inbox-actor")
    stated = "https://boxes.example/stated-inbox"
    get_datalayer(actor_id, db_url="sqlite:///:memory:").create(
        object_to_record(
            make(
                VultronOrganization, id_=actor_id, name="Stated", inbox=stated
            )
        )
    )

    data = client_actors.get(f"/actors/{_route_key(actor_id)}/profile").json()

    assert data["inbox"] == stated
    assert data["outbox"] == f"{actor_id}/outbox"


@pytest.mark.spec("HTTP-04-001")
def test_get_actor_profile_is_served_as_activitystreams(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """An actor profile is an AS2 document, so it is ``application/activity+json``."""
    for actor in created_actors:
        resp = client_actors.get(f"/actors/{_route_key(actor.id_)}/profile")
        assert resp.status_code == status.HTTP_200_OK
        assert resp.headers["content-type"].startswith(
            "application/activity+json"
        )


@pytest.mark.spec("AR-10-002")
@pytest.mark.spec("HTTP-03-005")
def test_get_actor_profile_not_found_returns_404(
    client_actors: TestClient,
) -> None:
    resp = client_actors.get("/actors/nonexistent-actor-id/profile")
    assert resp.status_code == status.HTTP_404_NOT_FOUND


# ---------------------------------------------------------------------------
# IE-11: Activity Addressing — route-level HTTP responses
# ---------------------------------------------------------------------------


@pytest.mark.spec("IE-11-001")
def test_post_inbox_returns_400_when_activity_addressed_to_other_actor(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """AC-1/IE-11-001: Activity whose addressing excludes receiving actor → 400."""
    actor = created_actors[0]
    other_id = created_actors[1].id_

    note = make(as_Note, content="not for you")
    activity = make(as_Create, object_=note, actor=other_id)
    object.__setattr__(
        activity, "to", other_id
    )  # explicitly addressed to a different actor

    payload = signed_body(jsonable_encoder(activity, exclude_none=True))
    resp = client_actors.post(
        f"/actors/{_route_key(actor.id_)}/inbox/", json=payload
    )
    assert resp.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.spec("IE-11-004")
def test_a_misaddressed_activity_writes_nothing_to_the_receivers_store(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """IE-11-004: the refusal leaves the receiving actor's store unchanged."""
    actor = created_actors[0]
    other_id = created_actors[1].id_
    dl = get_datalayer(actor.id_, db_url="sqlite:///:memory:")
    before = store_snapshot(dl)
    note = make(as_Note, content="not for you")
    activity = make(as_Create, object_=note, actor=other_id)
    object.__setattr__(activity, "to", other_id)

    payload = signed_body(jsonable_encoder(activity, exclude_none=True))
    resp = client_actors.post(
        f"/actors/{_route_key(actor.id_)}/inbox/", json=payload
    )

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    after = store_snapshot(dl)
    assert after == before
    assert activity.id_ not in after[0]
    assert note.id_ not in after[0]


def test_post_inbox_returns_202_when_activity_addressed_to_actor(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """AC-2/IE-11-001: Activity explicitly addressed to receiving actor → 202."""
    actor = created_actors[0]

    note = make(as_Note, content="this is for you")
    activity = make(as_Create, object_=note, actor=actor.id_)
    object.__setattr__(activity, "to", actor.id_)

    payload = signed_body(jsonable_encoder(activity, exclude_none=True))
    resp = client_actors.post(
        f"/actors/{_route_key(actor.id_)}/inbox/", json=payload
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_post_inbox_returns_202_when_activity_has_no_addressing(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """AC-3/IE-11-002: Activity with absent addressing → Liberal Accept → 202."""
    actor = created_actors[0]

    note = make(as_Note, content="no addressing")
    activity = make(as_Create, object_=note, actor=actor.id_)
    # no to/cc/bto/bcc set

    payload = signed_body(jsonable_encoder(activity, exclude_none=True))
    resp = client_actors.post(
        f"/actors/{_route_key(actor.id_)}/inbox/", json=payload
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_get_actors_does_not_log_raw_records_at_info_level(
    client_actors: TestClient,
    created_actors: list[Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        resp = client_actors.get("/actors/")

    assert resp.status_code == status.HTTP_200_OK

    info_messages = [
        r.message for r in caplog.records if r.levelno == logging.INFO
    ]
    raw_dumps = [
        m for m in info_messages if m.startswith(("results:", "rec:"))
    ]
    assert not raw_dumps, (
        f"Raw DB record dumps should not be logged at INFO level; found: {raw_dumps}"
    )


def _seed_action_rules_data(dl: SqliteDataLayer) -> None:
    """Insert a minimal valid VulnerabilityCase / as_CaseParticipant pair."""
    participant = make(
        as_CaseParticipant,
        id_=_URN_PARTICIPANT_ID,
        attributed_to=_LOCAL_ACTOR_ID,
        context=_URN_CASE_ID,
        case_roles=[CVDRole.VENDOR],
        participant_statuses=[
            make(
                as_ParticipantStatus,
                context=_URN_CASE_ID,
                rm=RmDimension(state=RM.ACCEPTED),
                vf=VfDimension(state=CS_vf.VF),
            )
        ],
    )
    dl.create(participant)

    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=_URN_CASE_ID,
        name="Test Case",
        case_statuses=[
            make(
                CaseStatus,
                context=_URN_CASE_ID,
                em=EmDimension(state=EM.ACTIVE),
                pxa=PxaDimension(state=CS_pxa.Pxa),
            )
        ],
    )
    case.add_participant(cast(CaseParticipant, participant))
    dl.create(case)


def test_get_action_rules_returns_200_with_expected_fields(
    client_actors: TestClient, urn_actor_dl: SqliteDataLayer
) -> None:
    """Actor/case endpoint returns all required state and action fields."""
    _seed_action_rules_data(urn_actor_dl)

    resp = client_actors.get(
        f"/actors/{_route_key(_LOCAL_ACTOR_ID)}/cases/"
        f"{_route_key(_URN_CASE_ID)}/action-rules"
    )
    assert resp.status_code == status.HTTP_200_OK

    body = resp.json()
    expected_keys = {
        "participant_id",
        "participant_actor_id",
        "case_id",
        "role",
        "rm_state",
        "em_state",
        "vf_state",
        "d_state",
        "pxa_state",
        "cs_state",
        "actions",
    }
    assert expected_keys.issubset(body.keys())
    assert body["case_id"] == _URN_CASE_ID
    assert body["participant_id"] == _URN_PARTICIPANT_ID
    assert body["participant_actor_id"] == _LOCAL_ACTOR_ID


def test_get_action_rules_case_not_found_returns_404(
    client_actors: TestClient,
) -> None:
    """Missing case returns 404."""
    resp = client_actors.get(
        f"/actors/{_route_key(_LOCAL_ACTOR_ID)}/cases/"
        "urn:uuid:00000000-0000-0000-0000-000000000000/action-rules"
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


def test_get_action_rules_actor_not_in_case_returns_404(
    client_actors: TestClient,
    datalayer: SqliteDataLayer,
    urn_actor_dl: SqliteDataLayer,
) -> None:
    """Actor outside the selected case returns 404."""
    _seed_action_rules_data(urn_actor_dl)

    resp = client_actors.get(
        "/actors/99999999-0000-0000-0000-000000000000/cases/"
        f"{_route_key(_URN_CASE_ID)}/action-rules"
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.spec("OID-02-004")
def test_get_action_rules_maps_a_bare_uuid_segment_to_the_urn_actor(
    client_actors: TestClient,
) -> None:
    """A bare-UUID actor segment is read as its ``urn:uuid:`` actor (#5737).

    The actor is in no participant of the case, so only the route's
    ``full_object_id`` read can name it: without that mapping the route asks
    for the segment's canonical URL instead, and the 404 names that.
    """
    from vultron.adapters.driven.datalayer_sqlite import get_datalayer
    from vultron.wire.as2.vocab.base.objects.actors import as_Person

    bare = "bbbbbbbb-0000-0000-0000-000000000005"
    urn_actor_id = f"{URN_UUID_PREFIX}{bare}"
    store = get_datalayer(
        canonical_actor_uri(bare), db_url="sqlite:///:memory:"
    )
    store.create(make(as_Person, id_=urn_actor_id))
    _seed_action_rules_data(store)

    resp = client_actors.get(
        f"/actors/{bare}/cases/{_route_key(_URN_CASE_ID)}/action-rules"
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    assert (
        resp.json()["detail"] == f"CaseParticipant '{urn_actor_id}' not found."
    )


# ---------------------------------------------------------------------------
# POST /actors/ — actor creation (D5-1-G2)
# ---------------------------------------------------------------------------


class TestCreateActor:
    """Tests for ``POST /actors/`` idempotent actor creation endpoint."""

    def test_create_organization_returns_201(
        self, client_actors: TestClient
    ) -> None:
        payload = {"name": "TestOrg", "actor_type": "Organization"}
        resp = client_actors.post("/actors/", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data["name"] == "TestOrg"
        assert data["type"] == "Organization"
        assert "id" in data

    def test_create_person_returns_201(
        self, client_actors: TestClient
    ) -> None:
        payload = {"name": "Alice", "actor_type": "Person"}
        resp = client_actors.post("/actors/", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data["name"] == "Alice"
        assert data["type"] == "Person"

    def test_create_service_returns_201(
        self, client_actors: TestClient
    ) -> None:
        payload = {"name": "MyService", "actor_type": "Service"}
        resp = client_actors.post("/actors/", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data["type"] == "Service"

    def test_create_application_returns_201(
        self, client_actors: TestClient
    ) -> None:
        payload = {"name": "MyApp", "actor_type": "Application"}
        resp = client_actors.post("/actors/", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data["type"] == "Application"

    def test_create_group_returns_201(self, client_actors: TestClient) -> None:
        payload = {"name": "MyGroup", "actor_type": "Group"}
        resp = client_actors.post("/actors/", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data["type"] == "Group"

    def test_create_actor_default_type_is_organization(
        self, client_actors: TestClient
    ) -> None:
        payload = {"name": "DefaultTypeActor"}
        resp = client_actors.post("/actors/", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.json()["type"] == "Organization"

    @pytest.mark.spec("OID-01-004")
    def test_create_actor_without_id_takes_a_uuid_slug_from_the_minter(
        self, client_actors: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        minted = uuid.uuid4()
        monkeypatch.setattr(
            registry_routes,
            "new_object_id",
            lambda: f"{URN_UUID_PREFIX}{minted}",
        )
        resp = client_actors.post("/actors/", json={"name": "NoIdActor"})
        assert resp.status_code == status.HTTP_201_CREATED
        head, _, slug = resp.json()["id"].rpartition("/")
        assert head.endswith("/actors")
        assert slug == str(minted)

    def test_create_actor_with_custom_id(
        self, client_actors: TestClient
    ) -> None:
        payload = {
            "name": "Finder",
            "actor_type": "Person",
            "id": "finder-uuid",
        }
        resp = client_actors.post("/actors/", json=payload)
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.json()["id"].endswith("/actors/finder-uuid")

    def test_create_actor_idempotent_returns_200_on_second_call(
        self, client_actors: TestClient
    ) -> None:
        payload = {
            "name": "Vendor",
            "actor_type": "Organization",
            "id": "vendor-uuid",
        }
        first = client_actors.post("/actors/", json=payload)
        assert first.status_code == status.HTTP_201_CREATED

        second = client_actors.post("/actors/", json=payload)
        assert second.status_code == status.HTTP_200_OK
        assert second.json()["id"] == first.json()["id"]

    def test_idempotent_creation_returns_same_actor(
        self, client_actors: TestClient
    ) -> None:
        payload = {"name": "Alice", "actor_type": "Person", "id": "alice-idem"}
        first = client_actors.post("/actors/", json=payload)
        second = client_actors.post("/actors/", json=payload)
        assert first.json()["id"] == second.json()["id"]
        assert first.json()["name"] == second.json()["name"]

    def test_created_actor_appears_in_list(
        self, client_actors: TestClient
    ) -> None:
        payload = {
            "name": "ListCheckActor",
            "actor_type": "Organization",
            "id": "listcheck",
        }
        client_actors.post("/actors/", json=payload)
        resp = client_actors.get("/actors/")
        ids = [a["id"] for a in resp.json()]
        assert any(i.endswith("/actors/listcheck") for i in ids)

    def test_a_bare_slug_is_expanded_to_the_url_that_serves_it(
        self, client_actors: TestClient
    ) -> None:
        """A hosted actor's id is the URL that reaches it on this node.

        An actor is a process with API endpoints, so its id *is* its address:
        ``{base_url}/actors/{slug}``, with its inbox at ``{id}/inbox``. A client
        that supplies only a slug is therefore telling this node what to call the
        actor, and the node supplies the authority.

        This covers the bare-slug shape only. What happens to a client-supplied
        *absolute* id under a foreign authority is tested by
        :meth:`test_a_foreign_absolute_id_is_rejected`.
        """
        from vultron.adapters.driven.actor_hosts import canonical_actor_uri

        payload = {
            "name": "FetchableActor",
            "actor_type": "Organization",
            "id": "fetchable",
        }
        created = client_actors.post("/actors/", json=payload)
        assert created.status_code in (
            status.HTTP_200_OK,
            status.HTTP_201_CREATED,
        )
        expected_id = canonical_actor_uri("fetchable")
        assert created.json()["id"] == expected_id

        resp = client_actors.get("/actors/fetchable")
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json()["id"] == expected_id

    def test_a_foreign_absolute_id_is_rejected(
        self, client_actors: TestClient
    ) -> None:
        """``POST /actors/`` rejects ids from a different authority with 422.

        Peers are not hosted actors — they are address-book entries in each
        hosted actor's own store (ADR-0073#peer-records-in-knowers-store, ADR-0081).  The correct
        route for registering a peer is ``POST /actors/{hosted_actor_id}/peers/``.

        Sending a foreign-authority id here used to mint a local store for an
        actor this node does not host, causing the node to claim to host it and
        silently sharing storage with a co-located actor of the same final-segment
        slug.  Now it is rejected (AC-4 of issue #2549).
        """
        foreign_id = "http://elsewhere.test:7999/api/v2/actors/foreigner"
        resp = client_actors.post(
            "/actors/",
            json={
                "name": "Foreigner",
                "actor_type": "Organization",
                "id": foreign_id,
            },
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

        # The foreign actor must NOT appear in the hosted actors list.
        listed = client_actors.get("/actors/")
        assert foreign_id not in [a["id"] for a in listed.json()]
        # ...and no store was opened for it (DL-07-010).
        assert foreign_id not in get_all_actor_datalayers()

    @pytest.mark.parametrize("bad", ["/", "//"])
    def test_an_id_that_names_no_actor_is_rejected(
        self, client_actors: TestClient, bad: str
    ) -> None:
        """422, not 500, and no store minted for a phantom actor.

        ``"/"`` is not empty but names nothing. Before the guard in
        ``canonical_actor_uri`` it produced ``{base}/actors/``, whose final path
        segment is ``actors`` — a usable slug — so the node opened a store for an
        actor named after a path component and nothing downstream could tell.
        """
        resp = client_actors.post(
            "/actors/",
            json={"name": "Nameless", "actor_type": "Person", "id": bad},
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    def test_ac1_slash_terminated_full_uri_is_stored_without_slash(
        self, client_actors: TestClient
    ) -> None:
        """AC-1 of #4795 (OID-01-005): a full-URI id ending in '/' is stored
        and returned without the trailing slash.

        ``canonical_actor_uri`` used to return any scheme-bearing id unchanged,
        so ``http://…/actors/vendor/`` was stored as-is and then matched nothing
        when the node looked it up under its canonical spelling.
        """
        from vultron.adapters.driven.actor_hosts import canonical_actor_uri

        expected_id = canonical_actor_uri("slash-ac1-vendor")
        resp = client_actors.post(
            "/actors/",
            json={
                "name": "SlashVendor",
                "actor_type": "Organization",
                "id": expected_id + "/",
            },
        )
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.json()["id"] == expected_id

    def test_ac2_read_side_accepts_slash_spelled_path_segment(
        self, client_actors: TestClient
    ) -> None:
        """AC-2 of #4795: a GET with a trailing slash on the slug resolves to
        the stored actor.

        The slug path already stripped slashes via ``canonical_actor_uri``, so
        this pins the behaviour and guards against regressions.
        """
        resp = client_actors.post(
            "/actors/",
            json={"name": "SlashReadVendor", "id": "slash-ac2-read"},
        )
        assert resp.status_code == status.HTTP_201_CREATED
        stored_id = resp.json()["id"]
        slug = stored_id.split("/actors/")[-1]

        get_resp = client_actors.get(f"/actors/{slug}/")
        assert get_resp.status_code == status.HTTP_200_OK
        assert get_resp.json()["id"] == stored_id

    def test_ac2_read_side_accepts_slash_spelled_full_uri(
        self, client_actors: TestClient
    ) -> None:
        """AC-2 of #4795: a GET naming the full id with a trailing slash
        resolves to the stored actor, through the scheme-bearing branch of
        ``canonical_actor_uri``.
        """
        from urllib.parse import quote

        from vultron.adapters.driven.actor_hosts import canonical_actor_uri

        stored_id = canonical_actor_uri("slash-ac2-full")
        resp = client_actors.post(
            "/actors/",
            json={"name": "SlashFullVendor", "id": stored_id + "/"},
        )
        assert resp.status_code == status.HTTP_201_CREATED

        get_resp = client_actors.get(
            f"/actors/{quote(stored_id + '/', safe='')}"
        )
        assert get_resp.status_code == status.HTTP_200_OK
        assert get_resp.json()["id"] == stored_id

    @pytest.mark.parametrize(
        "bad_id", ["http://localhost:7999/", "http://localhost:7999//"]
    )
    def test_absolute_id_with_no_path_is_refused(
        self, client_actors: TestClient, bad_id: str
    ) -> None:
        """An absolute id that is only an authority names no actor (#4795).

        Stripping its slash must not let it mint a store slugged after the
        authority; the route refuses it with 422.
        """
        resp = client_actors.post(
            "/actors/",
            json={"name": "NoPath", "id": bad_id},
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    def test_actors_collection_id_is_refused(
        self, client_actors: TestClient
    ) -> None:
        """``{base}/actors/`` names the collection, not an actor (#4795).

        Stripping its slash must not let it mint a store slugged ``actors``.
        """
        from vultron.adapters.driven.actor_hosts import canonical_actor_uri

        collection = canonical_actor_uri("x").rsplit("/", 1)[0]
        resp = client_actors.post(
            "/actors/",
            json={"name": "Collection", "id": collection + "/"},
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    def test_ac3_foreign_authority_still_refused(
        self, client_actors: TestClient
    ) -> None:
        """AC-3 of #4795: trailing-slash normalisation does not bypass the
        foreign-authority check.

        A foreign id with a trailing slash is normalised first (slash stripped)
        and then rejected because the authority still differs from this node's
        — the same 422 the non-slash form receives.
        """
        foreign_id = "http://elsewhere.test:7999/api/v2/actors/foreigner/"
        resp = client_actors.post(
            "/actors/",
            json={
                "name": "ForeignSlash",
                "actor_type": "Organization",
                "id": foreign_id,
            },
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


# ---------------------------------------------------------------------------
# Tests for POST /actors/{actor_id}/peers/ — peer address-book registration
# ---------------------------------------------------------------------------


class TestRegisterPeer:
    """Peers are address-book entries in a hosted actor's store (ADR-0081)."""

    def _create_host(self, client: TestClient) -> str:
        resp = client.post(
            "/actors/", json={"name": "Host", "actor_type": "Organization"}
        )
        assert resp.status_code == status.HTTP_201_CREATED
        return resp.json()["id"]

    def test_registers_a_peer_in_the_hosted_actors_store(
        self, client_actors: TestClient
    ) -> None:
        host_id = self._create_host(client_actors)
        slug = host_id.split("/actors/")[-1]
        peer_id = "http://elsewhere.test:7999/api/v2/actors/peer"

        resp = client_actors.post(
            f"/actors/{slug}/peers/",
            json={"id": peer_id, "name": "Peer", "actor_type": "Organization"},
        )
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.json()["id"] == peer_id

        # The record lands in the hosted actor's own store, and the peer gets
        # no store of its own (DL-07-007, DL-07-010).
        host_dl = get_datalayer(host_id, db_url="sqlite:///:memory:")
        assert _find_actor_record_by_id(host_dl, peer_id) is not None
        assert peer_id not in get_all_actor_datalayers()

    def test_peer_registration_is_idempotent(
        self, client_actors: TestClient
    ) -> None:
        host_id = self._create_host(client_actors)
        slug = host_id.split("/actors/")[-1]
        peer_id = "http://elsewhere.test:7999/api/v2/actors/peer-idem"

        first = client_actors.post(
            f"/actors/{slug}/peers/",
            json={"id": peer_id, "name": "Peer", "actor_type": "Organization"},
        )
        second = client_actors.post(
            f"/actors/{slug}/peers/",
            json={"id": peer_id, "name": "Peer", "actor_type": "Organization"},
        )
        assert first.status_code == status.HTTP_201_CREATED
        assert second.status_code == status.HTTP_200_OK
        assert second.json() == first.json()

        # Exactly one record for the peer in the host's store (DL-07-010).
        host_dl = get_datalayer(host_id, db_url="sqlite:///:memory:")
        holders = [
            record_type
            for record_type in _ACTOR_RECORD_TYPES
            if peer_id in host_dl.by_type(record_type)
        ]
        assert holders == ["Organization"]

    @pytest.mark.spec("AKM-02-006")
    def test_peer_record_holds_no_value_the_request_did_not_supply(
        self, client_actors: TestClient
    ) -> None:
        host_id = self._create_host(client_actors)
        slug = host_id.split("/actors/")[-1]
        peer_id = "http://elsewhere.test:7999/api/v2/actors/peer-known"

        client_actors.post(
            f"/actors/{slug}/peers/",
            json={"id": peer_id, "name": "Peer", "actor_type": "Organization"},
        )
        host_dl = get_datalayer(host_id, db_url="sqlite:///:memory:")
        record = _find_actor_record_by_id(host_dl, peer_id)
        assert record is not None
        stored = record.get("data_")
        assert isinstance(stored, dict)
        invented = ("published", "updated", "inbox", "outbox")
        assert [key for key in invented if stored.get(key) is not None] == []

    def test_peer_does_not_appear_in_hosted_actors_list(
        self, client_actors: TestClient
    ) -> None:
        host_id = self._create_host(client_actors)
        slug = host_id.split("/actors/")[-1]
        peer_id = "http://elsewhere.test:7999/api/v2/actors/invisible-peer"

        client_actors.post(
            f"/actors/{slug}/peers/",
            json={
                "id": peer_id,
                "name": "InvisiblePeer",
                "actor_type": "Organization",
            },
        )
        listed = client_actors.get("/actors/")
        assert peer_id not in [a["id"] for a in listed.json()]

    def test_rejects_a_non_http_peer_id(
        self, client_actors: TestClient
    ) -> None:
        host_id = self._create_host(client_actors)
        slug = host_id.split("/actors/")[-1]

        resp = client_actors.post(
            f"/actors/{slug}/peers/",
            json={"id": "urn:uuid:1234", "name": "URNPeer"},
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    def test_returns_404_when_host_actor_not_found(
        self, client_actors: TestClient
    ) -> None:
        peer_id = "http://elsewhere.test:7999/api/v2/actors/orphan"
        resp = client_actors.post(
            "/actors/nonexistent-host/peers/",
            json={"id": peer_id, "name": "Orphan"},
        )
        assert resp.status_code == status.HTTP_404_NOT_FOUND


# ---------------------------------------------------------------------------
# Regression tests for #654: actor routes accept surrogate keys
# ---------------------------------------------------------------------------

_HTTP_URL_ACTOR_ID = "http://vendor:7999/api/v2/actors/alice"


def test_get_actor_by_final_path_segment_returns_actor(
    client_actors: TestClient,
) -> None:
    """A hosted actor is addressed by the last segment of its own URL.

    Retitled from "surrogate key". There is no surrogate: the segment is simply
    the tail of the actor's id, and ``base_url + "actors/" + segment`` reassembles
    the id exactly (ADR-0073). The previous version stored an actor under a
    *foreign* authority and expected this node to return it, which conflated
    "an actor I know the address of" with "an actor I host".
    """
    from vultron.adapters.driven.actor_hosts import canonical_actor_uri
    from vultron.adapters.driven.datalayer_sqlite import get_datalayer
    from vultron.adapters.driven.db_record import object_to_record
    from vultron.wire.as2.vocab.base.objects.actors import as_Organization

    actor_id = canonical_actor_uri("vendor-with-path")
    actor = make(as_Organization, id_=actor_id, name="VendorActor")
    get_datalayer(actor_id, db_url="sqlite:///:memory:").create(
        object_to_record(actor)
    )

    resp = client_actors.get("/actors/vendor-with-path")
    assert resp.status_code == status.HTTP_200_OK
    assert resp.json()["id"] == actor_id


def test_specific_actor_routes_not_shadowed_by_catch_all(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """Sub-routes like /{actor_id}/profile still resolve correctly."""
    for actor in created_actors:
        resp = client_actors.get(f"/actors/{_route_key(actor.id_)}/profile")
        assert resp.status_code == status.HTTP_200_OK


@pytest.mark.spec("VM-06-008")
def test_post_inbox_does_not_persist_core_class_for_core_only_type(
    client_actors: TestClient,
    created_actors: list[Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An inline object named by a core-only ``type`` is not persisted as core.

    ISSUE-3565 regression, driven through the inbox route: ``CoreActor`` is
    registered only in ``CORE_TYPE_MAP``, and the inbox re-parse used to
    reconstruct it as that core class before persisting it.  Ingress now
    routes the parsed activity as received (ADR-0224), so the routed copy is
    what is watched: its object stays the generic object the parse produced,
    never the core class, and nothing is written under its id (VM-06-013).
    """
    from vultron.adapters.inbox_holding import holding as holding_module
    from vultron.core.models.actor import CoreActor

    routed: list[object] = []
    real_resolve = holding_module.resolve_received_references

    def _spy(activity: as_Activity, dl: SqliteDataLayer) -> as_Activity:
        result = real_resolve(activity, dl)
        routed.append(result)
        return result

    monkeypatch.setattr(holding_module, "resolve_received_references", _spy)

    actor = created_actors[0]
    payload = {
        "@context": "https://www.w3.org/ns/activitystreams",
        "id": "urn:uuid:add-core-only-type",
        "type": "Add",
        "actor": actor.id_,
        "published": "2026-09-25T00:00:00Z",
        "object": {"id": "urn:uuid:core-only-inline", "type": "CoreActor"},
    }
    payload = signed_body(payload)
    resp = client_actors.post(
        f"/actors/{_route_key(actor.id_)}/inbox/", json=payload
    )

    assert resp.status_code == status.HTTP_202_ACCEPTED
    adds = [o for o in routed if getattr(o, "type_", None) == "Add"]
    assert adds, "the activity was routed, so the spy saw it"
    assert all(
        not isinstance(getattr(o, "object_", None), CoreActor) for o in adds
    )
    store = get_datalayer(actor.id_, db_url="sqlite:///:memory:")
    assert store.read("urn:uuid:core-only-inline") is None
