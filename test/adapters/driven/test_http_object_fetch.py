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
"""The HTTP object fetcher: URLs, retries and terminal answers (AKM-05-008)."""

import asyncio
import copy
import json
import logging
import subprocess
import sys
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import httpx2 as httpx
import pytest

from test.support.case_owner import INBOUND_CASE_OWNERSHIP
from vultron.adapters.driven import http_object_fetch
from vultron.adapters.driven.http_object_fetch import (
    REQUESTER_HEADER,
    HttpObjectFetcher,
    default_object_fetcher,
    fetch_url,
    parse_fetched_object,
)
from vultron.core.models.actor import CoreActor
from vultron.core.models.base import CoreObject
from vultron.core.models.object_fetch import (
    ObjectFetchSource,
    ObjectFetchUse,
    ObjectReference,
)
from vultron.errors import VultronValidationError
from vultron.wire.as2 import signing
from vultron.wire.as2.errors import VultronParseMissingPublishedError
from vultron.wire.as2.vocab.base.base import as_Base
from vultron.wire.as2.vocab.base.objects.base import as_Object

_HOST = "https://example.org/api/v2/actors/case-actor"
_CASE = "https://example.org/cases/c-1"
_OBJECT = "urn:uuid:embargo-1"
_REQUESTER = "https://example.org/actors/vendor"
_PUBLISHED = "2026-01-01T00:00:00+00:00"

_CASE_REF = ObjectReference(
    object_id=_OBJECT,
    source=ObjectFetchSource.CASE_HOST,
    host_actor_id=_HOST,
    case_id=_CASE,
    use=ObjectFetchUse.STORE,
)


def _response(
    status: int, body: object = None, content: bytes | None = None
) -> MagicMock:
    """A streamed response: the async context ``client.stream`` opens."""
    response = MagicMock()
    response.__aenter__.return_value = response
    response.status_code = status
    raw = json.dumps(body).encode() if content is None else content

    async def _chunks() -> AsyncIterator[bytes]:
        for start in range(0, len(raw), 4):
            yield raw[start : start + 4]

    response.aiter_bytes = _chunks
    if status >= 400:
        request = httpx.Request("GET", _HOST)
        error = httpx.HTTPStatusError(
            "error", request=request, response=httpx.Response(status)
        )
        response.raise_for_status = MagicMock(side_effect=error)
    else:
        response.raise_for_status = MagicMock()
    return response


def _fetch(
    fetcher: HttpObjectFetcher, answers: list[Any]
) -> tuple[Any, MagicMock]:
    with (
        patch("httpx2.AsyncClient.stream") as get,
        patch("asyncio.sleep", new_callable=AsyncMock),
    ):
        get.side_effect = answers
        result = asyncio.run(fetcher.fetch(_CASE_REF, _REQUESTER))
    return result, get


class TestFetchUrl:
    def test_a_case_object_is_read_from_the_case_hosts_objects_route(
        self,
    ) -> None:
        """The case goes in the path by its surrogate key and the object as a
        query parameter, since either id may carry slashes."""
        url = urlsplit(fetch_url(_CASE_REF))

        assert (
            f"{url.scheme}://{url.netloc}{url.path}"
            == f"{_HOST}/cases/c-1/objects"
        )
        assert parse_qs(url.query) == {"object_id": [_OBJECT]}

    def test_a_profile_is_read_from_the_actors_profile_route(self) -> None:
        reference = ObjectReference(
            object_id=_REQUESTER,
            source=ObjectFetchSource.ACTOR_PROFILE,
            host_actor_id=f"{_REQUESTER}/",
            use=ObjectFetchUse.HAND_OFF,
        )

        assert fetch_url(reference) == f"{_REQUESTER}/profile"


class TestHttpObjectFetcher:
    @pytest.mark.spec("AKM-05-003")
    @pytest.mark.spec("AKM-05-004")
    def test_a_fetch_answers_with_the_object_and_names_its_requester(
        self,
    ) -> None:
        body = {"type": "EmbargoEvent", "id": _OBJECT}

        result, get = _fetch(HttpObjectFetcher(), [_response(200, body)])

        assert result.body == body
        assert result.failure is None
        assert result.attempts == 1
        assert get.call_args.kwargs["headers"][REQUESTER_HEADER] == _REQUESTER

    @pytest.mark.spec("AKM-05-013")
    @pytest.mark.spec("AKM-05-008")
    def test_a_4xx_ends_the_fetch_at_once(self) -> None:
        result, get = _fetch(
            HttpObjectFetcher(max_attempts=3), [_response(403)]
        )

        assert result.body is None
        assert result.failure is not None
        assert "403" in result.failure
        assert result.attempts == 1
        get.assert_called_once()

    @pytest.mark.spec("AKM-05-008")
    def test_a_5xx_is_retried_up_to_the_cap(self) -> None:
        result, get = _fetch(
            HttpObjectFetcher(max_attempts=3), [_response(503)] * 3
        )

        assert result.body is None
        assert result.failure is not None
        assert "503" in result.failure
        assert result.attempts == 3
        assert get.call_count == 3

    @pytest.mark.spec("AKM-05-008")
    def test_a_network_error_is_retried_and_may_then_succeed(self) -> None:
        body = {"type": "EmbargoEvent", "id": _OBJECT}
        refused = httpx.ConnectError("connection refused")

        result, get = _fetch(
            HttpObjectFetcher(max_attempts=3), [refused, _response(200, body)]
        )

        assert result.body == body
        assert result.attempts == 2
        assert get.call_count == 2

    @pytest.mark.spec("AKM-05-008")
    def test_a_body_that_is_not_a_json_object_fails_the_fetch(self) -> None:
        result, get = _fetch(HttpObjectFetcher(), [_response(200, ["x"])])

        assert result.body is None
        assert result.failure is not None
        assert "not an object" in result.failure
        get.assert_called_once()

    @pytest.mark.spec("AKM-05-008")
    def test_a_body_that_is_not_json_fails_the_fetch_at_once(self) -> None:
        response = _response(200, content=b"not json")

        result, get = _fetch(HttpObjectFetcher(max_attempts=3), [response])

        assert result.body is None
        assert result.failure is not None
        assert "cannot read as JSON" in result.failure
        get.assert_called_once()

    @pytest.mark.spec("AKM-05-008")
    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            pytest.param(
                b'{"id": "a", "id": "b"}', "more than once", id="duplicate-key"
            ),
            pytest.param(b'{"n": NaN}', "NaN", id="nan"),
            pytest.param(
                b'{"n": 1e400}', "double", id="too-large-for-a-double"
            ),
            pytest.param(b'\xef\xbb\xbf{"a": 1}', "BOM", id="byte-order-mark"),
        ],
    )
    def test_a_body_the_strict_reader_refuses_fails_the_fetch_at_once(
        self, content: bytes, reason: str
    ) -> None:
        response = _response(200, content=content)

        result, get = _fetch(HttpObjectFetcher(max_attempts=3), [response])

        assert result.body is None
        assert result.failure is not None
        assert "cannot read as JSON" in result.failure
        assert reason in result.failure
        get.assert_called_once()

    @pytest.mark.spec("AKM-05-008")
    def test_a_body_nested_too_deeply_fails_the_fetch_at_once(self) -> None:
        depth = signing.MAX_JSON_DEPTH + 1
        response = _response(200, content=b"[" * depth + b"]" * depth)

        result, get = _fetch(HttpObjectFetcher(max_attempts=3), [response])

        assert result.body is None
        assert result.failure is not None
        assert "nested too deeply" in result.failure
        get.assert_called_once()

    def test_a_body_over_the_byte_limit_ends_the_fetch_at_once(self) -> None:
        body = {"type": "EmbargoEvent", "id": _OBJECT, "name": "x" * 100}

        result, get = _fetch(
            HttpObjectFetcher(max_attempts=3, max_body_bytes=64),
            [_response(200, body)],
        )

        assert result.body is None
        assert result.failure is not None
        assert "over 64 bytes" in result.failure
        get.assert_called_once()

    def test_a_body_within_the_byte_limit_is_read(self) -> None:
        body = {"type": "EmbargoEvent", "id": _OBJECT}

        result, _ = _fetch(
            HttpObjectFetcher(max_body_bytes=1024), [_response(200, body)]
        )

        assert result.body == body

    def test_the_timeout_bounds_the_whole_attempt(self) -> None:
        """A peer that sends its body slowly still ends the attempt."""
        response = _response(200, {"type": "EmbargoEvent"})

        async def _slow() -> AsyncIterator[bytes]:
            yield b"{"
            await asyncio.Event().wait()  # never set: a peer gone quiet
            yield b"}"  # pragma: no cover

        response.aiter_bytes = _slow
        fetcher = HttpObjectFetcher(max_attempts=1, timeout=0.05)

        with patch("httpx2.AsyncClient.stream", side_effect=[response]):
            result = asyncio.run(fetcher.fetch(_CASE_REF, _REQUESTER))

        assert result.body is None
        assert result.failure is not None
        assert "TimeoutError" in result.failure

    def test_at_least_one_attempt_is_required(self) -> None:
        with pytest.raises(ValueError, match="at least 1"):
            HttpObjectFetcher(max_attempts=0)


class TestAnyFailureIsAResult:
    @pytest.mark.spec("AKM-05-008")
    def test_a_url_the_client_refuses_is_retried_then_a_failed_result(
        self,
    ) -> None:
        """Not only HTTP errors: whatever an attempt raises ends in a result."""
        refused = httpx.InvalidURL("Invalid port: '99999'")

        result, get = _fetch(HttpObjectFetcher(max_attempts=2), [refused] * 2)

        assert result.body is None
        assert result.failure is not None
        assert "Invalid port" in result.failure
        assert result.attempts == 2
        assert get.call_count == 2


class TestTheDefaultFetcher:
    def test_it_takes_its_limits_from_the_config(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            http_object_fetch,
            "get_config",
            lambda: SimpleNamespace(
                max_object_fetch_attempts=7, object_fetch_timeout_seconds=1.5
            ),
        )

        fetcher = default_object_fetcher()

        assert fetcher._max_attempts == 7
        assert fetcher._timeout == 1.5


_FETCHED_ID = "https://example.org/objects/fetched-1"
_FOREIGN_KEY = "peerExtension"

#: One fetched body per root branch (MV-11-006): a ``VulnerabilityReport``
#: resolves to a core class, whose ``extra="forbid"`` would refuse a foreign
#: key, and a ``Note`` to a wire class, whose ``extra="ignore"`` would drop
#: one silently.  Neither configuration may decide (MV-11-001, MV-11-004).
_BRANCHES = [
    pytest.param(
        {
            "type": "VulnerabilityReport",
            "id": _FETCHED_ID,
            "name": "r",
            "published": _PUBLISHED,
        },
        CoreObject,
        id="core-class",
    ),
    pytest.param(
        {
            "type": "Note",
            "id": _FETCHED_ID,
            "name": "n",
            "published": _PUBLISHED,
        },
        as_Base,
        id="wire-class",
    ),
]


#: A fetched object carrying only its ``id`` and ``type``.
_TYPED_NOTE: dict[str, Any] = {"type": "Note", "id": _FETCHED_ID}


def _set_aside_records(
    caplog: pytest.LogCaptureFixture, key: str
) -> list[logging.LogRecord]:
    return [
        record
        for record in caplog.records
        if record.levelno == logging.INFO
        and "Set aside unknown key" in record.getMessage()
        and repr(key) in record.getMessage()
    ]


@pytest.mark.spec("MV-05-001")
class TestAFetchedObjectsReferencesAreUris:
    """A fetched body names objects by URI, as a received activity does."""

    @pytest.mark.parametrize(("body", "branch"), _BRANCHES)
    def test_a_reference_that_is_not_a_uri_is_refused(
        self, body: dict[str, Any], branch: type
    ) -> None:
        document = {**body, "attributedTo": "vendor"}

        with pytest.raises(VultronValidationError) as refused:
            parse_fetched_object(document, _FETCHED_ID, _HOST)

        message = str(refused.value)
        assert "'attributedTo' holds 'vendor'" in message
        assert _FETCHED_ID in message

    @pytest.mark.parametrize(("body", "branch"), _BRANCHES)
    def test_a_uri_reference_is_read(
        self, body: dict[str, Any], branch: type
    ) -> None:
        document = {**body, "attributedTo": _HOST}

        assert isinstance(
            parse_fetched_object(document, _FETCHED_ID, _HOST), branch
        )


@pytest.mark.spec("MV-11-001")
class TestAFetchedObjectsUnknownKeys:
    """A fetched body is inbound data, partitioned as the parse edge does."""

    @pytest.mark.spec("MV-11-003", "MV-11-006")
    @pytest.mark.parametrize(("body", "branch"), _BRANCHES)
    def test_a_foreign_key_is_set_aside_and_reported(
        self,
        body: dict[str, Any],
        branch: type,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.INFO)
        document = {**body, _FOREIGN_KEY: "x"}
        received = copy.deepcopy(document)

        parsed = parse_fetched_object(document, _FETCHED_ID, _HOST)

        assert isinstance(parsed, branch)
        assert _FOREIGN_KEY not in parsed.model_dump(by_alias=True)
        assert document == received
        records = _set_aside_records(caplog, _FOREIGN_KEY)
        assert len(records) == 1, [r.getMessage() for r in caplog.records]
        message = records[0].getMessage()
        assert _FETCHED_ID in message
        assert _HOST in message
        assert "the fetched object" in message

    @pytest.mark.spec("MV-11-003", "RMB-14-005")
    def test_a_fetched_status_takes_no_rm_check_key(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A fetched ``ParticipantStatus`` takes no ``forceRmState`` or
        ``previousRmState`` from the serving peer (#6566): a status carries
        no RM-check field, so each key is set aside and the status parses as
        it would without them."""
        from vultron.core.models.participant_status import ParticipantStatus

        caplog.set_level(logging.INFO)
        document = {
            "type": "ParticipantStatus",
            "id": _FETCHED_ID,
            "published": _PUBLISHED,
            "context": _CASE,
        }

        parsed = parse_fetched_object(
            {**document, "forceRmState": True, "previousRmState": "CLOSED"},
            _FETCHED_ID,
            _HOST,
        )
        plain = parse_fetched_object(document, _FETCHED_ID, _HOST)

        assert isinstance(parsed, ParticipantStatus)
        assert parsed.model_dump() == plain.model_dump()
        for key in ("forceRmState", "previousRmState"):
            assert len(_set_aside_records(caplog, key)) == 1, key

    @pytest.mark.spec("CLP-15-011")
    @pytest.mark.parametrize(
        "body",
        [*(branch.values[0] for branch in _BRANCHES), _TYPED_NOTE],
        ids=["core-class", "wire-class", "id-and-type-only"],
    )
    def test_a_fetched_whole_object_without_published_is_refused(
        self, body: dict[str, Any]
    ) -> None:
        """A fetched body is received data: a whole object in it carries its
        author's time, on a core class and on a wire class (CLP-15-011).  A
        fetched object stands in its own slot, so one carrying only its
        ``id`` and ``type`` is that object, not a reference to it."""
        untimed = {k: v for k, v in body.items() if k != "published"}

        with pytest.raises(
            VultronParseMissingPublishedError, match="CLP-15-011"
        ) as refused:
            parse_fetched_object(untimed, _FETCHED_ID, _HOST)
        assert str(body["type"]) in str(refused.value)

    @pytest.mark.spec("CLP-15-011")
    def test_a_fetched_nested_object_without_published_is_refused(
        self,
    ) -> None:
        """The rule reaches a nested whole object, naming where it sat."""
        document = {
            "type": "Create",
            "id": _FETCHED_ID,
            "actor": _HOST,
            "published": _PUBLISHED,
            "object": {
                "type": "Note",
                "id": f"{_FETCHED_ID}/n",
                "content": "x",
            },
        }

        with pytest.raises(
            VultronParseMissingPublishedError, match=r"at 'object'.*CLP-15-011"
        ):
            parse_fetched_object(document, _FETCHED_ID, _HOST)

    @pytest.mark.spec("CLP-15-011")
    def test_a_profile_in_a_slot_admitting_any_object_needs_no_time(
        self,
    ) -> None:
        """A slot that admits any object reads a nested actor profile through
        a generic class; it is still a profile, so it is not refused."""
        document = {
            "type": "Create",
            "id": _FETCHED_ID,
            "actor": _HOST,
            "published": _PUBLISHED,
            "object": {"type": "Organization", "id": _REQUESTER, "name": "V"},
        }

        parsed = parse_fetched_object(document, _FETCHED_ID, _HOST)

        profile = getattr(parsed, "object_", None)
        assert profile is not None
        assert profile.type_ == "Organization"
        assert profile.published is None

    @pytest.mark.spec("CLP-15-007")
    @pytest.mark.spec("CLP-15-011")
    def test_a_fetched_body_that_omits_updated_claims_none(self) -> None:
        """An omitted ``updated`` reads as ``None``, never as this node's
        clock, and a fetched profile needs no ``published`` (ADR-0103,
        ADR-0176)."""
        note = {
            "type": "Note",
            "id": _FETCHED_ID,
            "content": "held",
            "published": _PUBLISHED,
        }
        profile = {"type": "Person", "id": _FETCHED_ID, "name": "Bob"}

        parsed_note = parse_fetched_object(note, _FETCHED_ID, _HOST)
        parsed_profile = parse_fetched_object(profile, _FETCHED_ID, _HOST)

        assert isinstance(parsed_note, as_Object)
        assert parsed_note.updated is None
        assert isinstance(parsed_profile, CoreActor)
        assert parsed_profile.published is None

    @pytest.mark.spec("CM-29-004")
    def test_a_fetched_case_with_no_status_history_is_refused(self) -> None:
        """The inbound refusals hold at the fetch edge too: a received case
        must carry its status history (CM-29-004)."""
        document = {
            **INBOUND_CASE_OWNERSHIP,
            "type": "VulnerabilityCase",
            "id": _FETCHED_ID,
            "published": "2026-01-01T00:00:00+00:00",
        }
        del document["caseStatuses"]

        with pytest.raises(VultronValidationError, match="caseStatuses"):
            parse_fetched_object(document, _FETCHED_ID, _HOST)

    @pytest.mark.spec("MV-11-002", "MV-11-006", "MV-11-008")
    @pytest.mark.parametrize(("body", "branch"), _BRANCHES)
    def test_a_near_miss_is_refused_naming_both_spellings(
        self, body: dict[str, Any], branch: type
    ) -> None:
        document = {**body, "Name": "misspelled"}

        with pytest.raises(VultronValidationError) as refused:
            parse_fetched_object(document, _FETCHED_ID, _HOST)

        message = str(refused.value)
        assert "'Name'" in message
        assert "'name'" in message
        assert _FETCHED_ID in message

    @pytest.mark.spec("ARCH-25-008", "MV-11-003")
    @pytest.mark.parametrize(("body", "branch"), _BRANCHES)
    def test_a_language_map_is_read_not_set_aside(
        self,
        body: dict[str, Any],
        branch: type,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """``contentMap``, ``nameMap`` and ``summaryMap`` are declared (#4471)."""
        caplog.set_level(logging.INFO)
        maps = {
            "contentMap": {"en": "c"},
            "nameMap": {"en": "n"},
            "summaryMap": {"en": "s"},
        }

        parsed = parse_fetched_object({**body, **maps}, _FETCHED_ID, _HOST)

        assert isinstance(parsed, branch)
        assert parsed.model_dump(mode="json", by_alias=True).items() >= (
            maps.items()
        )
        for key in maps:
            assert not _set_aside_records(caplog, key)

    @pytest.mark.spec("MV-11-002", "MV-11-003")
    def test_a_nested_object_is_partitioned_too(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The partition walks every depth of a fetched body, not its root."""
        caplog.set_level(logging.INFO)
        author = {"type": "Person", "id": _REQUESTER, _FOREIGN_KEY: "x"}
        document = {
            "type": "Note",
            "id": _FETCHED_ID,
            "published": _PUBLISHED,
            "attributedTo": author,
        }

        parse_fetched_object(document, _FETCHED_ID, _HOST)

        records = _set_aside_records(caplog, _FOREIGN_KEY)
        assert len(records) == 1, [r.getMessage() for r in caplog.records]
        assert "'attributedTo'" in records[0].getMessage()

        misspelt = {**document, "attributedTo": {**author, "Name": "n"}}
        with pytest.raises(VultronValidationError, match="'Name'"):
            parse_fetched_object(misspelt, _FETCHED_ID, _HOST)

    def test_a_body_nested_too_deeply_is_refused_as_invalid(self) -> None:
        """The partition's refusal reaches callers as a validation fault.

        The profile fetch catches only ``VultronValidationError``, so the
        parse error must not escape as itself (AKM-05-008).
        """
        inner: dict[str, Any] = {"type": "Note", "content": "leaf"}
        for _ in range(sys.getrecursionlimit()):
            inner = {"type": "Note", "inReplyTo": inner}
        document = {**inner, "id": _FETCHED_ID}

        with pytest.raises(VultronValidationError, match="too deeply"):
            parse_fetched_object(document, _FETCHED_ID, _HOST)


class TestParseFetchedObject:
    @pytest.mark.parametrize(
        ("body", "match"),
        [
            ({"id": "urn:uuid:x"}, "names no type"),
            ({"type": "NoSuchType", "id": "urn:uuid:x"}, "not a valid"),
        ],
        ids=["untyped", "unknown-type"],
    )
    def test_a_body_the_vocabulary_cannot_type_is_refused(
        self, body: dict[str, Any], match: str
    ) -> None:
        with pytest.raises(VultronValidationError, match=match):
            parse_fetched_object(body, "urn:uuid:x", _HOST)

    def test_it_types_an_actor_profile_with_nothing_else_imported(
        self,
    ) -> None:
        """The module loads the vocabulary it types by, whoever imports it.

        Run in a fresh interpreter: in this process other imports have
        already filled the registry.
        """
        script = (
            "from vultron.adapters.driven.http_object_fetch import"
            " parse_fetched_object\n"
            "actor = 'https://example.org/actors/vendor'\n"
            "parsed = parse_fetched_object("
            "{'type': 'Person', 'id': actor}, actor, actor)\n"
            "print(type(parsed).__name__)\n"
        )

        run = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

        assert run.returncode == 0, run.stderr
        assert run.stdout.strip() == "VultronPerson"
