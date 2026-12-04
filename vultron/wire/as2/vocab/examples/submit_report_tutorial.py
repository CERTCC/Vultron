#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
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
"""Single source of truth for the "Submit a report" tutorial.

The tutorial page ``docs/tutorials/submit-a-report.md`` does not hard-code its
commands or its ``Create(VulnerabilityReport)`` payload.  Instead it imports the
renderers here through ``markdown-exec`` and displays their output, so the
examples the reader copies are the same values this module builds — and the same
values the end-to-end test exercises.  When the wire format or the API changes,
the test in ``test/demo/test_submit_report_tutorial.py`` fails and the rendered
page changes with the code, rather than drifting silently.

Three kinds of thing live here:

- **Canonical values** — the base URL, actor slug, and report identifiers the
  tutorial uses throughout.
- **Builders** — :func:`vendor_create_body` and :func:`create_report_activity`
  construct the two request bodies from the same vocabulary classes the server
  parses, so they track schema changes.
- **Renderers** — the ``render_*`` functions return fenced Markdown blocks for
  the tutorial to display, and :func:`run_end_to_end` drives the whole flow
  against any client exposing ``post``/``get`` (the FastAPI ``TestClient`` in
  tests).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlparse

from vultron.core.models._helpers import format_timestamp
from vultron.wire.as2.factories import rm_create_report_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Create
from vultron.wire.as2.vocab.examples._base import (
    EXAMPLE_TIMESTAMP,
    _strip_published_udpated,
    _to_json,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

# --- Canonical values shared by the docs, the commands, and the test ---------

#: Base URL the reference server serves when started with the documented
#: ``uv run uvicorn`` command (the default ``VULTRON_SERVER__BASE_URL``).  Every
#: rendered URL and path below derives from this one value.
API_BASE_URL = "http://localhost:7999/api/v2"

#: Scheme + host (e.g. ``http://localhost:7999``) and API prefix (``/api/v2``)
#: split out of :data:`API_BASE_URL` so the commands and the path helpers cannot
#: disagree about where the server lives.
SERVER_ORIGIN = (
    f"{urlparse(API_BASE_URL).scheme}://{urlparse(API_BASE_URL).netloc}"
)
_API_PREFIX = urlparse(API_BASE_URL).path

#: Short id of the actor that receives the report (a stand-in vendor).
VENDOR_SLUG = "vendorco"
#: The vendor's actor id: the URL that reaches it, ``{API_BASE_URL}/actors/{slug}``.
#: The report is addressed to this id, because a receiver acts only on an
#: activity whose ``to`` names its own id (HP-01-005, HP-01-012).
VENDOR_ID = f"{API_BASE_URL}/actors/{VENDOR_SLUG}"
VENDOR_NAME = "VendorCo"
VENDOR_ACTOR_TYPE = "Organization"

#: Short id of the actor that sends the report (a stand-in finder).  The
#: finder is hosted on the same server as the vendor, so the vendor can fetch
#: its profile to get the key that verifies its proof (SIG-02-001), and its
#: own outbox signs what it sends (SIG-01-001, SIG-05-004).
FINDER_SLUG = "finn"
#: The finder's actor id, the URL that reaches it, as :data:`VENDOR_ID` is.
FINDER_ID = f"{API_BASE_URL}/actors/{FINDER_SLUG}"
FINDER_NAME = "Finn"
FINDER_ACTOR_TYPE = "Person"

#: The report the finder submits.
REPORT_ID = "urn:uuid:22222222-2222-2222-2222-222222222222"
REPORT_NAME = "FDR-0001"
REPORT_CONTENT = "I found a vulnerability!"
ACTIVITY_ID = "urn:uuid:11111111-1111-1111-1111-111111111111"

#: Fixed timestamp for the report we send.  Because we set the report's
#: ``published``/``updated`` explicitly, the store echoes them back unchanged, so
#: both the rendered payload and the rendered store response stay deterministic
#: across docs builds.  (The activity's own top-level timestamps default to build
#: time and are stripped in :func:`create_report_activity_body`.)
_FIXED_TS = datetime(2026, 1, 1, tzinfo=UTC)

#: Command the reader runs to start the reference implementation.  The server
#: is its own CaseActor service: the vendor proposes the case for the report it
#: receives there, and with no ``VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL`` that
#: proposal fails and no case is opened (CP-08-001, CP-08-005, #5464).
SERVER_COMMAND = (
    "VULTRON_ACTOR__CASE_ACTOR_SERVICE_URL=http://localhost:7999/api/v2 \\\n"
    "  uv run uvicorn vultron.adapters.driving.fastapi.main:app "
    "--host 127.0.0.1 --port 7999"
)

#: The record the vendor's store returns from ``GET .../datalayer/Reports/``
#: after the report is accepted, keyed by the report id.  The timestamps are the
#: ones we send (:data:`_FIXED_TS`), so the whole record is deterministic — the
#: tutorial renders it and ``test/demo/test_submit_report_tutorial.py`` asserts
#: the live response equals it, so this cannot drift from the datalayer silently.
STORED_REPORT_RESPONSE: dict[str, dict[str, Any]] = {
    REPORT_ID: {
        "id": REPORT_ID,
        "type": "VulnerabilityReport",
        "name": REPORT_NAME,
        "published": format_timestamp(_FIXED_TS),
        "updated": format_timestamp(_FIXED_TS),
        "content": REPORT_CONTENT,
        # The submitted report carries ``attributed_to`` as a single-element
        # list (AS2 permits an array).  The inbound report now parses straight
        # into the core class (ARCH-25-003, ADR-0099), which reduces it to the
        # scalar it stores, so the listing shows the scalar too.
        "attributedTo": FINDER_ID,
        "@context": [
            "https://www.w3.org/ns/activitystreams",
            "https://certcc.github.io/Vultron/ns/context.jsonld",
        ],
    }
}


class _HttpClient(Protocol):
    """Minimal client contract satisfied by ``requests`` and ``TestClient``."""

    def post(self, url: str, *args: Any, **kwargs: Any) -> object: ...

    def get(self, url: str, *args: Any, **kwargs: Any) -> object: ...


# --- Endpoint paths ----------------------------------------------------------


def actors_path() -> str:
    """Return the ``POST`` path that creates an actor."""
    return f"{_API_PREFIX}/actors/"


def inbox_path(slug: str = VENDOR_SLUG) -> str:
    """Return the path of *slug*'s inbox."""
    return f"{_API_PREFIX}/actors/{slug}/inbox/"


def outbox_path(slug: str = FINDER_SLUG) -> str:
    """Return the ``POST`` path of *slug*'s outbox."""
    return f"{_API_PREFIX}/actors/{slug}/outbox/"


def reports_path(slug: str = VENDOR_SLUG) -> str:
    """Return the ``GET`` path listing the reports in *slug*'s store."""
    return f"{_API_PREFIX}/actors/{slug}/datalayer/Reports/"


def health_path() -> str:
    """Return the liveness-probe path."""
    return f"{_API_PREFIX}/health/live"


# --- Request-body builders ---------------------------------------------------


def vendor_create_body() -> dict[str, str]:
    """Return the JSON body for ``POST /actors/`` that creates the vendor."""
    return {
        "name": VENDOR_NAME,
        "actor_type": VENDOR_ACTOR_TYPE,
        "id": VENDOR_SLUG,
    }


def finder_create_body() -> dict[str, str]:
    """Return the JSON body for ``POST /actors/`` that creates the finder."""
    return {
        "name": FINDER_NAME,
        "actor_type": FINDER_ACTOR_TYPE,
        "id": FINDER_SLUG,
    }


def create_report_activity() -> as_Create:
    """Build the ``Create(VulnerabilityReport)`` the reporter submits.

    Built from the same vocabulary classes the server parses, addressed to the
    vendor by its actor id (:data:`VENDOR_ID`), so the vendor acts on it.
    """
    report = as_VulnerabilityReport(
        id_=REPORT_ID,
        name=REPORT_NAME,
        content=REPORT_CONTENT,
        attributed_to=FINDER_ID,
        published=_FIXED_TS,
        updated=_FIXED_TS,
    )
    return rm_create_report_activity(
        report,
        id_=ACTIVITY_ID,
        actor=FINDER_ID,
        to=[VENDOR_ID],
        at=EXAMPLE_TIMESTAMP,
    )


def create_report_activity_body() -> dict[str, Any]:
    """Return the ``Create(VulnerabilityReport)`` as a JSON-ready dict.

    The activity is built outside the docs examples' fixed clock, so its own
    ``published``/``updated`` default to build time; they are stripped and
    ``published`` is then re-set to the same fixed timestamp the nested report
    uses.  This keeps the posted body deterministic across docs builds and
    identical to what :func:`render_payload` shows the reader.  The report's
    fixed timestamps, being nested, are preserved.

    ``published`` cannot simply be dropped: the inbox refuses an activity that
    carries none, because a defaulted ``published`` is the *receiver's* clock
    posing as the sender's claim (:class:`VultronParseMissingPublishedError`).
    A pinned value rather than build time is safe here — this flow stores a
    report and creates no case, so it never reaches the ledger's staleness
    check (CLP-14-008).
    """
    activity = _strip_published_udpated(create_report_activity())
    body: dict[str, Any] = json.loads(_to_json(activity))
    body["published"] = format_timestamp(_FIXED_TS)
    return body


# --- Markdown renderers consumed by the tutorial via markdown-exec -----------


def _bash_block(command: str) -> str:
    return f"```bash\n{command}\n```"


def _curl(method: str, path: str, body: dict[str, Any] | None = None) -> str:
    url = f"{SERVER_ORIGIN}{path}"
    if body is None:
        return f"curl {url}"
    payload = json.dumps(body, indent=2)
    return (
        f"curl -i -X {method} {url} \\\n"
        f"  -H 'Content-Type: application/json' \\\n"
        f"  -d '{payload}'"
    )


def render_server_command() -> str:
    """Render the command that starts the reference server."""
    return _bash_block(SERVER_COMMAND)


def render_health_check() -> str:
    """Render the liveness-probe command."""
    return _bash_block(_curl("GET", health_path()))


def render_create_actor() -> str:
    """Render the command that creates the vendor actor."""
    return _bash_block(_curl("POST", actors_path(), vendor_create_body()))


def render_create_finder() -> str:
    """Render the command that creates the finder actor."""
    return _bash_block(_curl("POST", actors_path(), finder_create_body()))


def render_submit_report() -> str:
    """Render the command that hands the report to the finder's outbox.

    The outbox signs the activity as the finder and delivers it to the
    vendor's inbox, which verifies the proof by the key the finder's
    profile publishes (SIG-01-001, SIG-02-001).  An unsigned activity
    posted straight to the inbox is refused (SIG-03-002).
    """
    return _bash_block(
        _curl("POST", outbox_path(), create_report_activity_body())
    )


def render_payload() -> str:
    """Render the ``Create(VulnerabilityReport)`` payload as JSON.

    Rendered from :func:`create_report_activity_body` — the same dict the
    tutorial's ``curl`` command posts — so the block the reader copies and the
    body the reader sends cannot drift apart.  It deliberately does not go
    through :func:`json2md`, which would sign it as the finder; the reader
    posts it unsigned, and the finder's own outbox signs it (SIG-05-004).
    """
    body = json.dumps(create_report_activity_body(), indent=2)
    return f"```json\n{body}\n```"


def render_verify() -> str:
    """Render the command that reads the report back out of the store."""
    return _bash_block(_curl("GET", reports_path()))


def render_stored_report() -> str:
    """Render the report record the vendor's store returns after acceptance."""
    return f"```json\n{json.dumps(STORED_REPORT_RESPONSE, indent=2)}\n```"


# --- End-to-end runner, exercised by the test --------------------------------


def run_end_to_end(client: _HttpClient) -> dict[str, Any]:
    """Run the tutorial flow against *client* and return its responses.

    Mirrors the tutorial exactly: create the vendor and the finder, hand the
    report to the finder's outbox, which signs it and delivers it to the
    vendor's inbox, then read the vendor's report store back.  The FastAPI
    ``TestClient`` runs each background task before ``post`` returns, so the
    stored report is visible to the subsequent ``get``.

    Returns:
        A dict with ``create``, ``create_finder``, ``submit``, and
        ``reports`` response objects.
    """
    create = client.post(actors_path(), json=vendor_create_body())
    create_finder = client.post(actors_path(), json=finder_create_body())
    submit = client.post(outbox_path(), json=create_report_activity_body())
    reports = client.get(reports_path())
    return {
        "create": create,
        "create_finder": create_finder,
        "submit": submit,
        "reports": reports,
    }
