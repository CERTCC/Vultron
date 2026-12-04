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

"""
Tests for the terminate-embargo trigger endpoint
(POST /actors/{actor_id}/trigger/terminate-embargo).

Verifies TB-01 through TB-07 requirements from specs/triggerable-behaviors.yaml.
"""

from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.states.em import EM
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Invite
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import make_case_manager

# ---------------------------------------------------------------------------
# Module-level fixture: suppress outbox delivery retries
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _no_outbox_delivery() -> Iterator[None]:
    """Suppress real outbox delivery for every test in this module."""
    with patch(
        "vultron.adapters.driving.fastapi.trigger_runner.outbox_handler",
        new_callable=AsyncMock,
    ):
        yield


# ===========================================================================
# Tests for trigger/terminate-embargo
# ===========================================================================


def test_trigger_terminate_embargo_returns_202(
    client_triggers: TestClient,
    actor: as_Service,
    case_with_embargo: tuple[VulnerabilityCase, EmbargoEvent],
) -> None:
    """TB-01-002: POST /actors/{id}/trigger/terminate-embargo returns HTTP 202."""
    case_obj, _ = case_with_embargo
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_obj.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_terminate_embargo_response_contains_activity_key(
    client_triggers: TestClient,
    actor: as_Service,
    case_with_embargo: tuple[VulnerabilityCase, EmbargoEvent],
) -> None:
    """TB-04-001: Successful trigger response body contains 'activity' key."""
    case_obj, _ = case_with_embargo
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_obj.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert "activity" in data
    assert data["activity"] is not None


def test_trigger_terminate_embargo_missing_case_id_returns_422(
    client_triggers: TestClient, actor: as_Service
) -> None:
    """TB-03-001: Request missing case_id returns HTTP 422."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


@pytest.mark.spec("EMB-14-001")
def test_trigger_terminate_embargo_carries_the_requested_cause(
    client_triggers: TestClient,
    actor: as_Service,
    case_with_embargo: tuple[VulnerabilityCase, EmbargoEvent],
) -> None:
    """The cause in the body reaches the termination the Update carries."""
    case_obj, _ = case_with_embargo
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_obj.id_, "cause": {"kind": "FIX_DEPLOYED"}},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    activity = resp.json()["activity"]
    assert activity["type"] == "Update"
    assert activity["object"]["termination"]["cause"] == {
        "kind": "FIX_DEPLOYED"
    }


@pytest.mark.spec("EMB-13-005")
@pytest.mark.parametrize(
    "body",
    [
        {"cause": {"kind": "THREAT_SIGNAL", "signals": ["P"]}},
        {"cause": {"kind": "END_TIME_REACHED", "signals": ["P"]}},
    ],
    ids=["threat-signal", "end-time-with-detail"],
)
def test_trigger_terminate_embargo_refuses_a_cause_it_may_not_name(
    client_triggers: TestClient,
    actor: as_Service,
    case_with_embargo: tuple[VulnerabilityCase, EmbargoEvent],
    body: dict[str, dict[str, list | str]],
) -> None:
    """A THREAT_SIGNAL cause, or a malformed one, is a 422."""
    case_obj, _ = case_with_embargo
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_obj.id_, **body},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_trigger_terminate_embargo_ignores_unknown_fields(
    client_triggers: TestClient,
    actor: as_Service,
    case_with_embargo: tuple[VulnerabilityCase, EmbargoEvent],
) -> None:
    """TB-03-002: Unknown fields in request body are silently ignored."""
    case_obj, _ = case_with_embargo
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_obj.id_, "extra": "ignored"},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_terminate_embargo_unknown_actor_returns_404(
    client_triggers: TestClient,
) -> None:
    """HTTP-03-005: Unknown actor_id returns HTTP 404 with structured body."""
    resp = client_triggers.post(
        "/actors/nonexistent-actor/trigger/terminate-embargo",
        json={"case_id": "urn:uuid:any-case"},
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    data = resp.json()
    assert data["detail"]["error"] == "NotFound"


def test_trigger_terminate_embargo_unknown_case_returns_404(
    client_triggers: TestClient, actor: as_Service
) -> None:
    """HTTP-03-005: Unknown case_id returns HTTP 404."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": "urn:uuid:nonexistent-case"},
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


def test_trigger_terminate_embargo_no_active_embargo_returns_409(
    client_triggers: TestClient,
    actor: as_Service,
    case_without_participant: VulnerabilityCase,
) -> None:
    """terminate-embargo returns HTTP 409 when case has no active embargo."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_without_participant.id_},
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
    data = resp.json()
    assert data["detail"]["error"] == "Conflict"


def test_trigger_terminate_embargo_adds_activity_to_outbox(
    client_triggers: TestClient,
    dl: SqliteDataLayer,
    actor: as_Service,
    case_with_embargo: tuple[VulnerabilityCase, EmbargoEvent],
) -> None:
    """TB-07-001: Successful trigger adds a new activity to actor's outbox."""
    case_obj, _ = case_with_embargo
    outbox_before = set(dl.outbox_list())

    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_obj.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED

    outbox_after = set(dl.outbox_list())
    assert len(outbox_after - outbox_before) >= 1


def test_trigger_terminate_embargo_updates_em_state_to_exited(
    client_triggers: TestClient,
    dl: SqliteDataLayer,
    actor: as_Service,
    case_with_embargo: tuple[VulnerabilityCase, EmbargoEvent],
) -> None:
    """terminate-embargo transitions case EM state to EXITED."""
    case_obj, _ = case_with_embargo
    make_case_manager(case_obj.id_, actor.id_, dl)  # EP-09-008

    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_obj.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED

    updated_case = dl.read(case_obj.id_)
    assert isinstance(updated_case, VulnerabilityCase)
    assert updated_case.current_status.em.state == EM.EXITED


def test_trigger_terminate_embargo_clears_active_embargo(
    client_triggers: TestClient,
    dl: SqliteDataLayer,
    actor: as_Service,
    case_with_embargo: tuple[VulnerabilityCase, EmbargoEvent],
) -> None:
    """terminate-embargo clears the active_embargo field on the case."""
    case_obj, _ = case_with_embargo
    make_case_manager(case_obj.id_, actor.id_, dl)  # EP-09-008

    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_obj.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED

    updated_case = dl.read(case_obj.id_)
    assert isinstance(updated_case, VulnerabilityCase)
    assert updated_case.active_embargo is None


def test_trigger_terminate_embargo_invalid_em_state_returns_409(
    client_triggers: TestClient,
    dl: SqliteDataLayer,
    actor: as_Service,
    case_with_proposal: tuple[VulnerabilityCase, as_Invite, EmbargoEvent],
) -> None:
    """terminate-embargo returns HTTP 409 when EM state is not ACTIVE or REVISE.

    A case at PROPOSED has an open proposal but no embargo in force, so there
    is nothing to terminate (ADR-0122: EM is derived from the register, and
    only an ACTIVE entry can be TERMINATED).
    """
    case_obj, _, _ = case_with_proposal
    stored = dl.read(case_obj.id_)
    assert isinstance(stored, VulnerabilityCase)
    assert stored.em_state == EM.PROPOSED
    make_case_manager(case_obj.id_, actor.id_, dl)  # EP-09-008

    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/terminate-embargo",
        json={"case_id": case_obj.id_},
    )
    assert resp.status_code == status.HTTP_409_CONFLICT
    data = resp.json()
    assert data["detail"]["error"] == "Conflict"
