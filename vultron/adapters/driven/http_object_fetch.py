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

"""Fetch an object a received activity names, over HTTP (AKM-05-003).

One ``GET`` per attempt, to the object's source
(:class:`~vultron.core.models.object_fetch.ObjectFetchSource`):

- a case object, from the case host's case-scoped read,
  ``{host}/cases/{case key}/objects?object_id=…`` (AKM-05-006), the case
  named by its surrogate key, the last segment of its id;
- an actor's profile, from ``{actor}/profile`` (AR-10-001).

The request names the fetching actor in the :data:`REQUESTER_HEADER` header.
That is a claim, not a proof: unlike a delivery, whose proof the inbox
verifies (SIG-03-002), a fetch request carries none, and the case host trusts
the claim (HTTP-level request authentication is #509).

Attempts are bounded and back off exponentially; a 4xx answer ends the fetch
at once, since the same request will never succeed (AKM-05-008, OX-13-005).
"""

from __future__ import annotations

import asyncio
import logging
import urllib.parse
from dataclasses import dataclass
from typing import Any, Protocol

import httpx2 as httpx

from vultron.adapters.driven.http_delivery import (
    DEFAULT_BACKOFF_MULTIPLIER,
    DEFAULT_DELIVERY_TIMEOUT,
    DEFAULT_INITIAL_DELAY,
    DEFAULT_MAX_DELAY,
)
from vultron.adapters.driven.http_retry import (
    Backoff,
    RetriesExhaustedError,
    TerminalAttemptError,
    retry_with_backoff,
)
from vultron.adapters.media_types import AS2_CONTENT_TYPE
from vultron.adapters.utils import strip_id_prefix
from vultron.config import get_config
from vultron.core.models._helpers import INBOUND_CONTEXT_KEY
from vultron.core.models.base import CoreObject
from vultron.core.models.object_fetch import ObjectFetchSource, ObjectReference
from vultron.errors import VultronValidationError
from vultron.primitives import same_actor_id
from vultron.wire.as2 import signing
from vultron.wire.as2.errors import (
    VultronParseError,
    VultronParseMissingPublishedError,
)
from vultron.wire.as2.reference_uris import refuse_non_uri_references
from vultron.wire.as2.unknown_keys import (
    partition_unknown_keys,
    report_set_aside,
)
from vultron.wire.as2.validation_faults import refuse_missing_claimed_time

# parse_fetched_object types a body by WIRE_TYPE_MAP, which these packages
# fill on import.  Without them a fetched ``Person`` is unknown, or parses as
# the plain wire actor without its assertionMethod.
from vultron.wire.as2.vocab import (
    activities as _activities,  # noqa: F401
    objects as _objects,  # noqa: F401
)
from vultron.wire.as2.vocab.base.base import as_Base
from vultron.wire.as2.vocab.base.registry import resolve_received_type

logger = logging.getLogger(__name__)

#: The header a fetch names its requesting actor in (AKM-05-006).
REQUESTER_HEADER = "X-Vultron-Actor"

#: Default maximum attempts per fetch (AKM-05-008).
DEFAULT_MAX_ATTEMPTS: int = 3

#: Retry delays and the per-attempt timeout are the delivery adapter's
#: (SYNC-05-002, SYNC-05-004): a fetch is the same kind of call to a peer.
DEFAULT_FETCH_TIMEOUT: float = DEFAULT_DELIVERY_TIMEOUT


@dataclass(frozen=True)
class ObjectFetchResult:
    """What one fetch came to.

    Attributes:
        body: The fetched JSON object, or ``None`` when the fetch failed.
        failure: Why the fetch failed, or ``None`` when it succeeded.
        attempts: The attempts made.
    """

    body: dict[str, Any] | None
    failure: str | None
    attempts: int


class ObjectFetcher(Protocol):
    """Fetches the object a reference names."""

    async def fetch(
        self, reference: ObjectReference, requester_id: str
    ) -> ObjectFetchResult:
        """Fetch *reference*'s object on behalf of *requester_id*."""
        ...  # pragma: no cover


def fetch_url(reference: ObjectReference) -> str:
    """The URL a fetch of *reference* is sent to.

    A case is named in the path by its surrogate key (``strip_id_prefix``),
    since a full case id may carry slashes no path segment can; the object
    id, any URI, travels as a query parameter.
    """
    host = reference.host_actor_id.rstrip("/")
    if reference.source is ObjectFetchSource.ACTOR_PROFILE:
        return f"{host}/profile"
    # Every other source is a case-host read, which ObjectReference refuses
    # to build without its case.
    assert reference.case_id is not None
    case_key = urllib.parse.quote(strip_id_prefix(reference.case_id), safe="")
    query = urllib.parse.urlencode({"object_id": reference.object_id})
    return f"{host}/cases/{case_key}/objects?{query}"


class HttpObjectFetcher:
    """:class:`ObjectFetcher` over HTTP ``GET``, with bounded retry.

    Args:
        max_attempts: Attempts per fetch, the first included.
        initial_delay: Seconds before the first retry.
        backoff_multiplier: Multiplier applied to the delay after each
            failed attempt.
        max_delay: Upper bound on the retry delay, in seconds.
        timeout: Timeout of one attempt, in seconds: of each network
            operation, and of the whole attempt, so a peer that answers a
            byte at a time still ends the attempt.
        max_body_bytes: The largest body read, in bytes, or ``None`` for no
            limit; a longer body ends the fetch at once.
    """

    def __init__(
        self,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        initial_delay: float = DEFAULT_INITIAL_DELAY,
        backoff_multiplier: float = DEFAULT_BACKOFF_MULTIPLIER,
        max_delay: float = DEFAULT_MAX_DELAY,
        timeout: float = DEFAULT_FETCH_TIMEOUT,
        max_body_bytes: int | None = None,
    ) -> None:
        self._backoff = Backoff(
            attempts=max_attempts,
            initial_delay=initial_delay,
            multiplier=backoff_multiplier,
            max_delay=max_delay,
        )
        self._max_attempts = max_attempts
        self._timeout = timeout
        self._max_body_bytes = max_body_bytes

    async def fetch(
        self, reference: ObjectReference, requester_id: str
    ) -> ObjectFetchResult:
        """Fetch *reference*'s object, retrying a retryable failure.

        Never raises for a failed fetch: the failure is the result.  A 4xx
        answer, or a 2xx that is not a JSON object, ends the fetch at once;
        any other failure, a URL the client refuses included, is retried up
        to the cap (AKM-05-008).
        """
        url = fetch_url(reference)

        def _log_retry(
            number: int, attempts: int, exc: Exception, delay: float
        ) -> None:
            logger.info(
                "Fetch attempt %d/%d of '%s' failed (%s); retrying in %.1fs",
                number,
                attempts,
                reference.object_id,
                _describe(url, exc),
                delay,
            )

        try:
            async with httpx.AsyncClient() as client:
                body, attempts = await retry_with_backoff(
                    lambda: self._get(client, url, requester_id),
                    self._backoff,
                    _log_retry,
                )
        except TerminalAttemptError as exc:
            return ObjectFetchResult(
                None, _describe(url, exc.cause), exc.attempt
            )
        except RetriesExhaustedError as exc:
            return ObjectFetchResult(
                None, _describe(url, exc.last), exc.attempts
            )
        logger.info(
            "Fetched '%s' from %s for actor_id=%s (attempt %d)",
            reference.object_id,
            url,
            requester_id,
            attempts,
        )
        return ObjectFetchResult(body, None, attempts)

    async def _get(
        self, client: httpx.AsyncClient, url: str, requester_id: str
    ) -> dict[str, Any]:
        """One attempt: the fetched JSON object, or the failure raised."""
        try:
            async with asyncio.timeout(self._timeout):
                async with client.stream(
                    "GET",
                    url,
                    headers={
                        REQUESTER_HEADER: requester_id,
                        "Accept": AS2_CONTENT_TYPE,
                    },
                    timeout=self._timeout,
                ) as response:
                    response.raise_for_status()
                    content = await self._read_body(response)
        except httpx.HTTPStatusError as exc:
            if 400 <= exc.response.status_code < 500:
                # The same request will never succeed (OX-13-005).
                raise TerminalAttemptError(exc) from exc
            raise
        try:
            # The strict reader refuses nesting by its own limit, so a deep
            # body fails here on every Python version (#6353).
            body = signing.load_json(content)
        except ValueError as exc:
            # A 2xx whose body is not JSON, or JSON the strict reader
            # refuses: a retry gets the same.
            raise TerminalAttemptError(
                ValueError(
                    f"answered with a body it cannot read as JSON: {exc}"
                )
            ) from exc
        if not isinstance(body, dict):
            raise TerminalAttemptError(
                ValueError(
                    f"answered with a JSON {type(body).__name__}, not an"
                    " object"
                )
            )
        return body

    async def _read_body(self, response: httpx.Response) -> bytes:
        """The body of *response*, read no further than the byte limit."""
        limit = self._max_body_bytes
        chunks: list[bytes] = []
        size = 0
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if limit is not None and size > limit:
                # A retry gets the same body.
                raise TerminalAttemptError(
                    ValueError(f"answered with a body over {limit} bytes")
                )
            chunks.append(chunk)
        return b"".join(chunks)


def default_object_fetcher() -> HttpObjectFetcher:
    """The HTTP fetcher, bounded by the configured attempts (AKM-05-008)."""
    config = get_config()
    return HttpObjectFetcher(
        max_attempts=config.max_object_fetch_attempts,
        timeout=config.object_fetch_timeout_seconds,
    )


@dataclass(frozen=True)
class FetchedObject:
    """A fetched object, and the body it was validated from.

    Attributes:
        value: The object, typed by its ``type``.
        declared_body: A copy of the fetched document with every set-aside
            key removed (MV-11-001).  A hand-off record keeps this body, not
            the document, so parsing it again reports nothing a second time
            (MV-11-003).
    """

    value: CoreObject | as_Base
    declared_body: dict[str, Any]


def _reason(exc: Exception) -> str:
    """*exc*'s message; a ``KeyError``'s without the quotes ``str()`` adds."""
    if isinstance(exc, KeyError) and exc.args:
        return str(exc.args[0])
    return str(exc)


def parse_fetched_object(
    document: dict[str, Any], object_id: str, holder_id: str
) -> CoreObject | as_Base:
    """The object a fetch answered with; see :func:`parse_fetched_body`."""
    return parse_fetched_body(document, object_id, holder_id).value


def parse_fetched_body(
    document: dict[str, Any], object_id: str, holder_id: str
) -> FetchedObject:
    """The object a fetch answered with, typed by its ``type``.

    *holder_id* is the actor that served *document* (AKM-05-007): the case's
    CASE_MANAGER for a case object, the actor itself for its profile.  A
    set-aside key's report names it as the ``actor_id``, as a received
    activity's names its sender (MV-11-003).

    *document* is what the object's holder served, not a received body: the
    receive path's parsed activity stays the authority for what arrived
    (MV-11-005).  It is inbound data all the same, so its keys are
    partitioned as the parse edge partitions a received activity's, at every
    depth, before anything validates it (MV-11-001): a near miss refuses the
    object (MV-11-002), and any other unknown key is set aside and reported
    (MV-11-003).  The class's ``extra`` configuration never decides a peer's
    property (MV-11-004).  *document* itself is not modified.

    Raises:
        VultronParseMissingPublishedError: When a whole object in the body,
            other than an actor profile or a collection, carries no
            ``published`` (CLP-15-011).
        VultronValidationError: When the body names no type the vocabulary
            knows, carries a near miss of a declared spelling, does not
            validate as its type, holds an id or reference that is not a
            URI (MV-05-001), or is not the object *object_id* names.
    """
    type_name = document.get("type")
    if not type_name:
        raise VultronValidationError(
            f"the fetched body for {object_id!r} names no type"
        )
    try:
        # The shared resolver reads a ``type`` list too (ADR-0196).
        cls, document_typed = resolve_received_type(document)
        declared, set_aside = partition_unknown_keys(
            document_typed,
            cls,
            subject="The body",
            root="the fetched object",
        )
        report_set_aside(
            set_aside, {"object_id": object_id, "actor_id": holder_id}
        )
        # A fetched body is received data: a whole object in it that omits
        # its ``published`` is refused, naming where it sat (CLP-15-011), and
        # any other time it omits is the holder claiming none, read as
        # ``None``, never this node's clock (ADR-0103, ADR-0176).
        try:
            parsed = cls.model_validate(
                declared, context={INBOUND_CONTEXT_KEY: True}
            )
        except ValueError as exc:
            refuse_missing_claimed_time(
                exc, "", f"the fetched body for {object_id!r}: "
            )
            raise
        # The holder names objects by URI too (MV-05-001).
        refuse_non_uri_references(declared)
    except VultronParseMissingPublishedError:
        raise
    except (KeyError, ValueError, VultronParseError) as exc:
        raise VultronValidationError(
            f"the fetched body for {object_id!r} is not a valid"
            f" {type_name!r}: {_reason(exc)}"
        ) from exc
    if not isinstance(parsed, (CoreObject, as_Base)):
        raise VultronValidationError(
            f"the fetched body for {object_id!r} is a {type_name!r}, which"
            " is not an object"
        )
    parsed_id = getattr(parsed, "id_", None)
    if not isinstance(parsed_id, str) or not same_actor_id(
        parsed_id, object_id
    ):
        raise VultronValidationError(
            f"the fetched object {parsed_id!r} is not the {object_id!r}"
            " that was asked for"
        )
    return FetchedObject(value=parsed, declared_body=declared)


def _describe(url: str, exc: Exception) -> str:
    """One line naming why a fetch of *url* failed."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"GET {url} answered HTTP {exc.response.status_code}"
    if isinstance(exc, ValueError):
        return f"GET {url} {exc}"
    return f"GET {url} failed: {exc!r}"


__all__ = [
    "DEFAULT_MAX_ATTEMPTS",
    "REQUESTER_HEADER",
    "HttpObjectFetcher",
    "ObjectFetchResult",
    "ObjectFetcher",
    "FetchedObject",
    "default_object_fetcher",
    "fetch_url",
    "parse_fetched_body",
    "parse_fetched_object",
]
