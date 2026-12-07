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

"""A Coordinator's report intake is documented and public (VP-02-001).

Three parts make the mechanism: a Reporter finds the Coordinator's inbox in
its public profile, which needs no proof to read (SIG-02-002); the API's
OpenAPI document, served to anyone, documents the inbox ``POST``; and a
report ``Offer`` posted there by an actor the Coordinator has never met is
accepted and taken as a report submission, since a new report precedes any
case (HP-01-010).
"""

from typing import Any

import pytest
from _pytest.monkeypatch import MonkeyPatch
from fastapi import status
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from test.adapters.driving.fastapi.routers.test_actors import (
    _record_scheduled_pipelines,
)
from test.support.objects import authored_at, make
from test.support.signing import signed_body
from vultron.adapters.driven.actor_hosts import canonical_actor_uri
from vultron.adapters.driven.datalayer_sqlite import get_datalayer
from vultron.adapters.driven.db_record import object_to_record
from vultron.adapters.driving.fastapi.app import create_app
from vultron.adapters.utils import strip_id_prefix
from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderRule,
)
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.events.base import MessageSemantics
from vultron.core.use_cases.received.report import (
    SubmitReportReceivedUseCase,
)
from vultron.semantic_registry import find_matching_semantics, use_case_map
from vultron.wire.as2.factories import rm_submit_report_activity
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_COORDINATOR = canonical_actor_uri("vp-02-001-coordinator")
_INBOX_PATH = "/api/v2/actors/{actor_id}/inbox/"
_UNKNOWN_FINDER = "https://example.org/actors/unknown-finder"


@pytest.fixture(scope="module")
def openapi_document() -> dict[str, Any]:
    """The API description the app serves, fetched with no credentials.

    The app is shut down once the document is read, so its lifespan does
    not stay open for the rest of the module.
    """
    with TestClient(create_app()) as client:
        response = client.get("/openapi/v2.json")
    assert response.status_code == status.HTTP_200_OK
    return response.json()


def _store_coordinator() -> None:
    """Put the Coordinator in its own store, as a running actor is."""
    get_datalayer(_COORDINATOR, db_url="sqlite:///:memory:").create(
        object_to_record(
            make(VultronOrganization, id_=_COORDINATOR, name="Coordinator")
        )
    )


@pytest.mark.spec("VP-02-001")
def test_a_coordinators_public_profile_names_its_inbox(
    client_actors: TestClient,
) -> None:
    """Anyone may read the Coordinator's profile, and it names the inbox."""
    _store_coordinator()

    response = client_actors.get(
        f"/actors/{strip_id_prefix(_COORDINATOR)}/profile"
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json()["inbox"] == f"{_COORDINATOR}/inbox"


@pytest.mark.spec("VP-02-001")
def test_the_inbox_post_is_formally_documented(
    openapi_document: dict[str, Any],
) -> None:
    """The served OpenAPI document describes the inbox ``POST``."""
    operation = openapi_document["paths"][_INBOX_PATH]["post"]

    assert operation["operationId"] == "actors_post_inbox"
    assert operation["summary"]
    assert "202" in operation["responses"]


@pytest.mark.spec("VP-02-001")
def test_a_report_offer_from_an_unknown_actor_is_taken_as_a_submission(
    client_actors: TestClient, monkeypatch: MonkeyPatch
) -> None:
    """An actor the Coordinator has never met posts a report ``Offer`` to
    the inbox: it is accepted (202) and scheduled for processing.  The
    ``Offer``'s semantics map to report receipt, whose sender rule admits
    any actor before a case exists."""
    _store_coordinator()
    scheduled = _record_scheduled_pipelines(monkeypatch)
    offer = rm_submit_report_activity(
        make(as_VulnerabilityReport, name="Report", content="Details"),
        _COORDINATOR,
        actor=_UNKNOWN_FINDER,
        at=authored_at(),
    )

    response = client_actors.post(
        f"/actors/{strip_id_prefix(_COORDINATOR)}/inbox/",
        json=signed_body(jsonable_encoder(offer, exclude_none=True)),
    )

    assert response.status_code == status.HTTP_202_ACCEPTED
    assert scheduled == [offer.id_]
    semantics = find_matching_semantics(offer)
    assert semantics is MessageSemantics.SUBMIT_REPORT
    assert use_case_map()[semantics] is SubmitReportReceivedUseCase
    assert SubmitReportReceivedUseCase.sender_entitlement == (
        SenderRule.before_case(SenderEntitlementKind.ANY_ACTOR)
    )
