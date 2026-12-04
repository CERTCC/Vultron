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
Tests for the actor trigger endpoints
(POST /actors/{actor_id}/trigger/{suggest-actor-to-case,accept-case-invite}).

Verifies TB-01 through TB-07 requirements from specs/triggerable-behaviors.yaml.
"""

from collections.abc import Iterator, Mapping

import pytest
from fastapi import FastAPI, Path as FastAPIPath, status
from fastapi.testclient import TestClient

import vultron.adapters.driving.fastapi.outbox_handler.drain as _outbox_drain
from test.conftest import seed_case_actor_replica
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import authored_at, make
from test.support.received import archive_received, case_stub
from test.support.transferee import transferee_record
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driving.fastapi import trigger_runner
from vultron.adapters.driving.fastapi.deps import get_trigger_dl
from vultron.adapters.driving.fastapi.routers import (
    trigger_actor as trigger_actor_router,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.ports.datalayer import DataLayer
from vultron.core.ports.emitter import ActivityEmitter
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import rm_invite_to_case_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Invite
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


class _NoopEmitter:
    async def emit(
        self,
        activity_id: str,
        json_body: str,
        recipients: list[str],
        inboxes: Mapping[str, str] | None = None,
    ) -> None:
        pass


def _store_for(actor_id: str) -> SqliteDataLayer:
    """Open the addressed actor's own store, as the real dependencies do.

    ``get_trigger_dispatcher`` builds its dispatcher over the store of the
    actor named in the URL, so an override that hands every request one fixed
    store is not a stand-in for the routing — it is a shared multi-tenant store,
    the thing ADR-0073 removes. Two of these endpoints are addressed to an actor
    other than the ``dl`` fixture's, and with one store they read an invitation
    the accepting actor had never received (#2548, DL-07-009).

    Engines are cached on ``(db_url, actor slug)``, so this returns the same
    underlying store as the ``dl`` fixture for that fixture's actor and a
    genuinely separate one for anybody else.
    """
    return SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)


@pytest.fixture
def client_triggers(
    dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(
        _outbox_drain._DEFAULT_EMITTER_SLOT, "value", _NoopEmitter()
    )
    app = FastAPI()
    app.include_router(trigger_actor_router.router)

    def _dl_for_path(actor_id: str = FastAPIPath(...)) -> SqliteDataLayer:
        return _store_for(actor_id)

    app.dependency_overrides[get_trigger_dl] = _dl_for_path
    client = TestClient(app)
    yield client
    app.dependency_overrides = {}


@pytest.fixture
def other_actor_and_dl(
    dl: SqliteDataLayer,
) -> Iterator[tuple[as_Service, SqliteDataLayer]]:
    """A second actor **and its own store** (ADR-0073).

    What this actor knows lives here, not in the inviter's store: an invitation
    addressed to it is something it received. The inviter's store gets the actor
    record too, because an inviter must know the actor it is inviting.
    """
    other = make(as_Service, name="Other Actor")
    other_dl = _store_for(other.id_)
    other_dl.clear_all()
    other_dl.create(other)
    dl.create(other)
    yield other, other_dl
    other_dl.close()


@pytest.fixture
def other_actor(
    other_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> as_Service:
    """Create and persist a second actor for suggest-actor tests."""
    other, _ = other_actor_and_dl
    return other


@pytest.fixture
def case_obj(dl: SqliteDataLayer, actor: as_Service) -> VulnerabilityCase:
    """Create and persist a as_VulnerabilityCase with a CASE_MANAGER participant."""
    case_actor = make(as_Service, name="Case Actor")
    dl.create(case_actor)
    case = make(
        as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="TEST-CASE-001"
    )
    owner_participant = make(
        as_CaseParticipant,
        attributed_to=actor.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_OWNER],
    )
    case_manager_participant = make(
        as_CaseParticipant,
        attributed_to=case_actor.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case.actor_participant_index[actor.id_] = owner_participant.id_
    case.actor_participant_index[case_actor.id_] = case_manager_participant.id_
    case.case_participants.append(owner_participant.id_)
    case.case_participants.append(case_manager_participant.id_)
    dl.create(case)
    dl.create(owner_participant)
    dl.create(case_manager_participant)
    return case


@pytest.fixture
def case_for_suggestion(
    dl: SqliteDataLayer, actor: as_Service, case_obj: VulnerabilityCase
) -> VulnerabilityCase:
    """``case_obj`` with *actor* seated as a participant, not the Case Owner.

    The Case Owner invites with its own Invite and suggests no one
    (CM-17-007, ADR-0199), so a suggestion comes from another participant.
    """
    participant = dl.read(case_obj.actor_participant_index[actor.id_])
    assert isinstance(participant, as_CaseParticipant)
    participant.case_roles = [CVDRole.VENDOR]
    dl.save(participant)
    return case_obj


@pytest.fixture
def case_obj_with_case_actor(
    dl: SqliteDataLayer, actor: as_Service
) -> tuple[VulnerabilityCase, as_Service]:
    """Case + Case Actor service for offer-case-manager-role tests.

    Identical to ``case_obj`` but also persists the Case Actor service with
    ``context=case.id_`` so that ``_find_case_actor_id`` can resolve it.
    """
    case_actor = make(as_Service, name="Case Actor Service")
    dl.create(case_actor)
    case = make(
        as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, name="TEST-CASE-OCM"
    )
    owner_participant = make(
        as_CaseParticipant,
        attributed_to=actor.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_OWNER],
    )
    case_manager_participant = make(
        as_CaseParticipant,
        attributed_to=case_actor.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case.actor_participant_index[actor.id_] = owner_participant.id_
    case.actor_participant_index[case_actor.id_] = case_manager_participant.id_
    case.case_participants.append(owner_participant.id_)
    case.case_participants.append(case_manager_participant.id_)
    dl.create(case)
    dl.create(owner_participant)
    dl.create(case_manager_participant)
    # Update the Case Actor Service with context=case.id_ so that
    # _find_case_actor_id resolves it for this case.
    case_actor_with_context = make(
        as_Service,
        id_=case_actor.id_,
        name="Case Actor Service",
        context=case.id_,
    )
    dl.save(case_actor_with_context)
    return case, case_actor


@pytest.fixture
def invite(
    other_actor_and_dl: tuple[as_Service, SqliteDataLayer],
    actor: as_Service,
    case_obj: VulnerabilityCase,
) -> as_Invite:
    """Archive an RmInviteToCaseActivity in the *invitee's* store.

    The invitee is the actor that accepts or rejects, and the accept/reject
    trigger runs against its own store — the one it received the invitation into.
    Seeding the inviter's store instead only worked while the two shared one
    store (#2548, DL-07-009). A received activity that reached its use case is
    held as intake's archive record (CLP-10-017, ADR-0111), so that is what is
    seeded.
    """
    other, other_dl = other_actor_and_dl
    invite_activity = rm_invite_to_case_activity(
        other,
        case=case_stub(case_obj.id_),
        actor=actor.id_,
        at=authored_at(),
    )
    archive_received(other_dl, invite_activity)
    return invite_activity


# ===========================================================================
# Tests for trigger/suggest-actor-to-case
# ===========================================================================


def test_trigger_suggest_actor_to_case_returns_202(
    client_triggers: TestClient,
    actor: as_Service,
    case_for_suggestion: VulnerabilityCase,
    other_actor: as_Service,
) -> None:
    """TB-01-002: POST /actors/{id}/trigger/suggest-actor-to-case returns 202."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/suggest-actor-to-case",
        json={
            "case_id": case_for_suggestion.id_,
            "suggested_actor_id": other_actor.id_,
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_suggest_actor_to_case_response_contains_activity(
    client_triggers: TestClient,
    actor: as_Service,
    case_for_suggestion: VulnerabilityCase,
    other_actor: as_Service,
) -> None:
    """TB-04-001: Successful trigger response body contains 'activity' key."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/suggest-actor-to-case",
        json={
            "case_id": case_for_suggestion.id_,
            "suggested_actor_id": other_actor.id_,
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert "activity" in data
    assert data["activity"] is not None


def test_trigger_suggest_actor_to_case_missing_case_id_returns_422(
    client_triggers: TestClient, actor: as_Service, other_actor: as_Service
) -> None:
    """TB-03-001: Missing case_id returns HTTP 422."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/suggest-actor-to-case",
        json={"suggested_actor_id": other_actor.id_},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_trigger_suggest_actor_to_case_ignores_unknown_fields(
    client_triggers: TestClient,
    actor: as_Service,
    case_for_suggestion: VulnerabilityCase,
    other_actor: as_Service,
) -> None:
    """TB-03-002: Unknown fields in request body are silently ignored."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/suggest-actor-to-case",
        json={
            "case_id": case_for_suggestion.id_,
            "suggested_actor_id": other_actor.id_,
            "extra_field": "ignored",
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_suggest_actor_to_case_unknown_actor_returns_404(
    client_triggers: TestClient,
) -> None:
    """HTTP-03-005: Unknown actor_id returns HTTP 404."""
    resp = client_triggers.post(
        "/actors/nonexistent-actor/trigger/suggest-actor-to-case",
        json={
            "case_id": "urn:uuid:any-case",
            "suggested_actor_id": "urn:uuid:any-actor",
        },
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    data = resp.json()
    assert data["detail"]["error"] == "NotFound"


def test_trigger_suggest_actor_to_case_unknown_case_returns_404(
    client_triggers: TestClient, actor: as_Service, other_actor: as_Service
) -> None:
    """HTTP-03-005: Unknown case_id returns HTTP 404."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/suggest-actor-to-case",
        json={
            "case_id": "urn:uuid:nonexistent-case",
            "suggested_actor_id": other_actor.id_,
        },
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


def test_trigger_suggest_actor_to_case_undeliverable_suggested_actor_is_422(
    client_triggers: TestClient,
    actor: as_Service,
    case_for_suggestion: VulnerabilityCase,
) -> None:
    """An undeliverable ``suggested_actor_id`` is a validation error, not a 404.

    This asserted 404 under HTTP-03-005, but that rule is about a missing
    resource *of this API*, and a recommended peer's own actor record is not
    one: the whole point of a recommendation is to name an actor the case does
    not have, and under per-actor storage a peer's record lives in the store of
    whichever actor knows it (ADR-0073#peer-records-in-knowers-store). Refusing therefore refused
    every genuinely remote candidate (#2548, rcvcv).

    A ``urn:uuid:`` id is still refused — just for the real reason. That id is
    the address delivery POSTs to, so it must be an absolute http(s) URI; saying
    422 here reports the actual defect in the request rather than blaming a
    resource that was never expected to be local.
    """
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/suggest-actor-to-case",
        json={
            "case_id": case_for_suggestion.id_,
            "suggested_actor_id": "urn:uuid:nonexistent-actor",
        },
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert "deliverable actor URI" in resp.json()["detail"]["message"]


def test_trigger_suggest_actor_to_case_unrecorded_remote_peer_is_accepted(
    client_triggers: TestClient,
    actor: as_Service,
    case_for_suggestion: VulnerabilityCase,
) -> None:
    """A deliverable peer URI with no local record proceeds (ADR-0073)."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/suggest-actor-to-case",
        json={
            "case_id": case_for_suggestion.id_,
            "suggested_actor_id": "http://vendor.example:7999/api/v2/actors/v1",
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED, resp.text


# ===========================================================================
# Tests for trigger/accept-case-invite
# ===========================================================================


def test_trigger_accept_case_invite_returns_202(
    client_triggers: TestClient,
    other_actor: as_Service,
    invite: as_Invite,
    dl: SqliteDataLayer,
) -> None:
    """TB-01-002: POST /actors/{id}/trigger/accept-case-invite returns 202."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/accept-case-invite",
        json={"invite_id": invite.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_accept_case_invite_response_contains_activity(
    client_triggers: TestClient,
    other_actor: as_Service,
    invite: as_Invite,
    dl: SqliteDataLayer,
) -> None:
    """TB-04-001: Successful trigger response body contains 'activity' key."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/accept-case-invite",
        json={"invite_id": invite.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert "activity" in data
    assert data["activity"] is not None


def test_trigger_accept_case_invite_object_is_invite(
    client_triggers: TestClient,
    other_actor: as_Service,
    invite: as_Invite,
    dl: SqliteDataLayer,
) -> None:
    """DR-05: Accept activity object_ must be the original invite, not the case."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/accept-case-invite",
        json={"invite_id": invite.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert data["activity"]["object"]["id"] == invite.id_


def test_trigger_accept_case_invite_missing_invite_id_returns_422(
    client_triggers: TestClient, other_actor: as_Service
) -> None:
    """TB-03-001: Missing invite_id returns HTTP 422."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/accept-case-invite",
        json={},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_trigger_accept_case_invite_ignores_unknown_fields(
    client_triggers: TestClient,
    other_actor: as_Service,
    invite: as_Invite,
    dl: SqliteDataLayer,
) -> None:
    """TB-03-002: Unknown fields are silently ignored."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/accept-case-invite",
        json={"invite_id": invite.id_, "extra": "ignored"},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_accept_case_invite_unknown_actor_returns_404(
    client_triggers: TestClient,
) -> None:
    """HTTP-03-005: Unknown actor_id returns HTTP 404."""
    resp = client_triggers.post(
        "/actors/nonexistent-actor/trigger/accept-case-invite",
        json={"invite_id": "urn:uuid:any-invite"},
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    data = resp.json()
    assert data["detail"]["error"] == "NotFound"


def test_trigger_accept_case_invite_unknown_invite_returns_404(
    client_triggers: TestClient, other_actor: as_Service
) -> None:
    """HTTP-03-005: Unknown invite_id returns HTTP 404."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/accept-case-invite",
        json={"invite_id": "urn:uuid:nonexistent-invite"},
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


# ===========================================================================
# Tests for trigger/reject-case-invite
# ===========================================================================


def test_trigger_reject_case_invite_returns_202(
    client_triggers: TestClient,
    other_actor: as_Service,
    invite: as_Invite,
    dl: SqliteDataLayer,
) -> None:
    """TB-01-002: POST /actors/{id}/trigger/reject-case-invite returns 202."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/reject-case-invite",
        json={"invite_id": invite.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_reject_case_invite_response_contains_activity(
    client_triggers: TestClient,
    other_actor: as_Service,
    invite: as_Invite,
    dl: SqliteDataLayer,
) -> None:
    """TB-04-001: Successful trigger response body contains 'activity' key."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/reject-case-invite",
        json={"invite_id": invite.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert "activity" in data
    assert data["activity"] is not None


def test_trigger_reject_case_invite_object_is_invite(
    client_triggers: TestClient,
    other_actor: as_Service,
    invite: as_Invite,
    dl: SqliteDataLayer,
) -> None:
    """DR-05: Reject activity object_ must be the original invite, not the case."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/reject-case-invite",
        json={"invite_id": invite.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert data["activity"]["object"]["id"] == invite.id_


def test_trigger_reject_case_invite_missing_invite_id_returns_422(
    client_triggers: TestClient, other_actor: as_Service
) -> None:
    """TB-03-001: Missing invite_id returns HTTP 422."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/reject-case-invite",
        json={},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_trigger_reject_case_invite_ignores_unknown_fields(
    client_triggers: TestClient,
    other_actor: as_Service,
    invite: as_Invite,
    dl: SqliteDataLayer,
) -> None:
    """TB-03-002: Unknown fields are silently ignored."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/reject-case-invite",
        json={"invite_id": invite.id_, "extra": "ignored"},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_reject_case_invite_unknown_actor_returns_404(
    client_triggers: TestClient,
) -> None:
    """HTTP-03-005: Unknown actor_id returns HTTP 404."""
    resp = client_triggers.post(
        "/actors/nonexistent-actor/trigger/reject-case-invite",
        json={"invite_id": "urn:uuid:any-invite"},
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    data = resp.json()
    assert data["detail"]["error"] == "NotFound"


def test_trigger_reject_case_invite_unknown_invite_returns_404(
    client_triggers: TestClient, other_actor: as_Service
) -> None:
    """HTTP-03-005: Unknown invite_id returns HTTP 404."""
    resp = client_triggers.post(
        f"/actors/{other_actor.id_}/trigger/reject-case-invite",
        json={"invite_id": "urn:uuid:nonexistent-invite"},
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


# ===========================================================================
# Tests for trigger/offer-case-participant-role
# ===========================================================================


@pytest.fixture
def target_actor(dl: SqliteDataLayer) -> as_Service:
    """A second actor to receive the role offer."""
    target = make(as_Service, name="Target Actor")
    dl.create(target)
    return target


def test_trigger_offer_case_participant_role_returns_202(
    client_triggers: TestClient,
    actor: as_Service,
    case_obj: VulnerabilityCase,
    target_actor: as_Service,
) -> None:
    """POST /actors/{id}/trigger/offer-case-participant-role returns 202."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/offer-case-participant-role",
        json={
            "case_id": case_obj.id_,
            "target_actor_id": target_actor.id_,
            "role": "vendor",
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_offer_case_participant_role_response_contains_activity(
    client_triggers: TestClient,
    actor: as_Service,
    case_obj: VulnerabilityCase,
    target_actor: as_Service,
) -> None:
    """Successful trigger response body contains 'activity' key with Offer type."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/offer-case-participant-role",
        json={
            "case_id": case_obj.id_,
            "target_actor_id": target_actor.id_,
            "role": "vendor",
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert "activity" in data
    assert data["activity"] is not None
    assert data["activity"]["type"] == "Offer"


def test_trigger_offer_case_participant_role_missing_required_fields_returns_422(
    client_triggers: TestClient, actor: as_Service
) -> None:
    """Missing case_id or target_actor_id returns HTTP 422."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/offer-case-participant-role",
        json={"role": "vendor"},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


@pytest.mark.spec("CM-33-014")
def test_trigger_offer_case_participant_role_missing_role_returns_422(
    client_triggers: TestClient,
    actor: as_Service,
    case_obj: VulnerabilityCase,
    target_actor: as_Service,
) -> None:
    """``role`` is required: no role is read as a default (CM-33-014)."""
    resp = client_triggers.post(
        f"/actors/{actor.id_}/trigger/offer-case-participant-role",
        json={
            "case_id": case_obj.id_,
            "target_actor_id": target_actor.id_,
        },
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_trigger_offer_case_participant_role_unknown_actor_returns_404(
    client_triggers: TestClient,
) -> None:
    """Unknown actor_id returns HTTP 404."""
    resp = client_triggers.post(
        "/actors/nonexistent-actor/trigger/offer-case-participant-role",
        json={
            "case_id": "urn:uuid:any-case",
            "target_actor_id": "urn:uuid:any-actor",
            "role": "vendor",
        },
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND
    data = resp.json()
    assert data["detail"]["error"] == "NotFound"


# ===========================================================================
# Tests for trigger/invite-actor-to-case
# ===========================================================================


@pytest.fixture
def client_triggers_invite(dl: SqliteDataLayer) -> Iterator[TestClient]:
    """TestClient for invite-actor-to-case tests.

    Patches get_default_emitter with a no-op AsyncMock so outbox_handler
    completes without real HTTP delivery (which would block on retry backoff
    against a non-existent test host).
    """
    from unittest.mock import AsyncMock, patch

    app = FastAPI()
    app.include_router(trigger_actor_router.router)
    app.dependency_overrides[get_trigger_dl] = lambda: dl
    mock_emitter = AsyncMock()
    with patch(
        "vultron.adapters.driving.fastapi.outbox_handler.drain.get_default_emitter",
        return_value=mock_emitter,
    ):
        yield TestClient(app)
    app.dependency_overrides = {}


@pytest.fixture
def case_for_invite(
    dl: SqliteDataLayer, actor: as_Service
) -> tuple[VulnerabilityCase, as_Service]:
    """Case + Case Actor for invite-actor-to-case tests.

    Sets attributed_to=actor.id_ on the case so the BT can bootstrap the
    ledger chain (genesis hash derived from attributed_to — CLP-08-005).
    """
    case_actor = make(as_Service, name="Case Actor for Invite")
    dl.create(case_actor)
    case = make(
        as_VulnerabilityCase,
        name="TEST-CASE-INVITE",
        attributed_to=actor.id_,
        # The owner's Invite carries its preview of the case (CM-17-010).
        stub_summary="Details shared after acceptance",
    )
    owner_participant = make(
        as_CaseParticipant,
        attributed_to=actor.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_OWNER],
    )
    case_manager_participant = make(
        as_CaseParticipant,
        attributed_to=case_actor.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case.actor_participant_index[actor.id_] = owner_participant.id_
    case.actor_participant_index[case_actor.id_] = case_manager_participant.id_
    case.case_participants.append(owner_participant.id_)
    case.case_participants.append(case_manager_participant.id_)
    dl.create(case)
    dl.create(owner_participant)
    dl.create(case_manager_participant)
    # Delegated emits (an ownership-transfer Offer) are authored as the
    # CaseActor and committed to its ledger, so they run in the CaseActor's
    # store — which needs the case for its genesis anchor (CLP-08-001/002).
    seed_case_actor_replica(
        dl, case_actor.id_, case, owner_participant, case_manager_participant
    )
    case_actor_with_context = make(
        as_Service,
        id_=case_actor.id_,
        name="Case Actor for Invite",
        context=case.id_,
    )
    dl.save(case_actor_with_context)
    return case, case_actor


@pytest.fixture
def case_for_transfer(
    dl: SqliteDataLayer,
    case_for_invite: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
) -> tuple[VulnerabilityCase, as_Service]:
    """The invite case, with *other_actor* seated as an active participant.

    Only an active participant may be offered the case (CM-21-021).
    """
    case, case_actor = case_for_invite
    dl.save(transferee_record(case, other_actor.id_))
    dl.save(case)
    return case, case_actor


def test_trigger_invite_actor_to_case_returns_202(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_invite: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
) -> None:
    """TB-01-002: POST /actors/{id}/trigger/invite-actor-to-case returns 202."""
    case, _ = case_for_invite
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/invite-actor-to-case",
        json={
            "case_id": case.id_,
            "invitee_id": other_actor.id_,
            "roles": ["vendor"],
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED


def test_trigger_invite_actor_to_case_response_contains_activity(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_invite: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
) -> None:
    """TB-04-001: Successful trigger response body contains 'activity' key."""
    case, _ = case_for_invite
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/invite-actor-to-case",
        json={
            "case_id": case.id_,
            "invitee_id": other_actor.id_,
            "roles": ["vendor"],
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert "activity" in data
    assert data["activity"] is not None
    assert data["activity"]["type"] == "Invite"


@pytest.mark.spec("CM-17-007")
def test_trigger_invite_actor_to_case_sends_the_owners_invite(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_invite: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
) -> None:
    """The owner's own Invite goes to the CASE_MANAGER (CM-17-007, ADR-0199).

    The owner's container never emits as the CASE_MANAGER, so the activity
    and the outbox it is queued in are the owner's; the CASE_MANAGER sends
    the stub Invite when the owner's Invite reaches it.
    """
    case, case_actor = case_for_invite
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/invite-actor-to-case",
        json={
            "case_id": case.id_,
            "invitee_id": other_actor.id_,
            "roles": ["vendor"],
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert data["activity"]["actor"] == actor.id_
    assert data["activity"]["to"] == [case_actor.id_]
    assert "cc" not in data["activity"]
    assert data["emitting_actor_id"] == actor.id_


def test_trigger_invite_actor_to_case_missing_case_id_returns_422(
    client_triggers_invite: TestClient,
    actor: as_Service,
    other_actor: as_Service,
) -> None:
    """TB-03-001: Missing case_id returns HTTP 422."""
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/invite-actor-to-case",
        json={"invitee_id": other_actor.id_},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_trigger_invite_actor_to_case_missing_invitee_id_returns_422(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_invite: tuple[VulnerabilityCase, as_Service],
) -> None:
    """TB-03-001: Missing invitee_id returns HTTP 422."""
    case, _ = case_for_invite
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/invite-actor-to-case",
        json={"case_id": case.id_},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_trigger_invite_actor_to_case_unknown_actor_returns_404(
    client_triggers_invite: TestClient,
) -> None:
    """HTTP-03-005: Unknown actor_id returns HTTP 404."""
    resp = client_triggers_invite.post(
        "/actors/nonexistent-actor/trigger/invite-actor-to-case",
        json={
            "case_id": "urn:uuid:any-case",
            "invitee_id": "urn:uuid:any-invitee",
        },
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


def test_trigger_invite_actor_to_case_unknown_case_returns_404(
    client_triggers_invite: TestClient,
    actor: as_Service,
    other_actor: as_Service,
) -> None:
    """HTTP-03-005: Unknown case_id returns HTTP 404."""
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/invite-actor-to-case",
        json={
            "case_id": "urn:uuid:nonexistent-case",
            "invitee_id": other_actor.id_,
        },
    )
    assert resp.status_code == status.HTTP_404_NOT_FOUND


def test_trigger_invite_actor_to_case_unknown_invitee_is_accepted(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_invite: tuple[VulnerabilityCase, as_Service],
) -> None:
    """An invitee with no local record is invited by URI, not refused.

    This asserted HTTP 404, citing an id in the ``TB`` topic that is not in the
    spec corpus at all — and could not be, since that topic covers pytest and
    ``pyproject.toml`` — so the behaviour had no normative basis. The id is not
    reproduced here: ``_check_phantom_spec_id_citations`` rejects a phantom id
    wherever it appears in a Python file, prose included, and rightly so.

    A local record is not required: it was read and discarded, delivery derives
    the invitee's inbox from its URI alone, and under per-actor storage a peer's
    record lives in its own store (ADR-0073#peer-records-in-knowers-store) — so refusing meant
    refusing every cross-node invitee. The injectable ActorResolutionCallOutBundle
    seam (ADR-0025) handles the gap; with the DETERMINISTIC default it logs at
    DEBUG rather than WARNING (AKM-05-016).

    Not a HTTP-03-005 case either: that rule is about a missing resource *of
    this API*, and a peer's own actor record is not one.
    """
    case, _ = case_for_invite
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/invite-actor-to-case",
        json={
            "case_id": case.id_,
            "invitee_id": "urn:uuid:nonexistent-invitee",
        },
    )
    assert resp.status_code != status.HTTP_404_NOT_FOUND
    assert resp.status_code < 500, resp.text


# ---------------------------------------------------------------------------
# The ownership-transfer Offer drains the owner's own outbox (ADR-0109)
# ---------------------------------------------------------------------------


@pytest.fixture
def drained(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None]]:
    """Record every ``(actor_id, store actor)`` the route schedules a drain for.

    The route runs through ``run_trigger``, which calls the ``outbox_handler``
    name *it* imported, so that is what is replaced; the recorder resolves the
    store's actor so the assertion is about *which outbox* will be drained,
    not just which id was passed.
    """
    calls: list[tuple[str, str | None]] = []

    async def _record(
        actor_id: str, dl: DataLayer, emitter: ActivityEmitter | None = None
    ) -> None:
        calls.append((actor_id, getattr(dl, "actor_id", None)))

    monkeypatch.setattr(trigger_runner, "outbox_handler", _record)
    return calls


@pytest.mark.spec("CM-21-005")
@pytest.mark.spec("CM-24-004")
def test_offer_case_ownership_transfer_drains_the_owners_outbox(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_transfer: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
    drained: list[tuple[str, str | None]],
) -> None:
    """The owner's own Offer is queued in the owner's outbox, which is drained.

    The owner no longer emits as the CaseActor (ADR-0109): it sends the
    CASE_MANAGER its own Offer, so the drain targets the owner's queue and the
    CaseActor's is untouched.
    """
    case, case_actor = case_for_transfer
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/offer-case-ownership-transfer",
        json={"case_id": case.id_, "transferee_id": other_actor.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    data = resp.json()
    assert data["emitting_actor_id"] == actor.id_
    assert data["activity"]["actor"] == actor.id_
    assert data["activity"]["to"] == [case_actor.id_]
    assert "attributedTo" not in data["activity"]
    assert drained == [(actor.id_, actor.id_)]


@pytest.mark.spec("CM-21-021")
@pytest.mark.spec("TRIG-01-003")
@pytest.mark.spec("EH-05-001")
def test_offer_case_ownership_transfer_route_refuses_an_inactive_transferee(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_invite: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
    drained: list[tuple[str, str | None]],
) -> None:
    """A transferee off the owner's roster gets a structured 422, and no
    proposal is queued or drained."""
    case, _ = case_for_invite
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/offer-case-ownership-transfer",
        json={"case_id": case.id_, "transferee_id": other_actor.id_},
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    detail = resp.json()["detail"]
    assert detail["status"] == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert detail["error"]
    assert "CM-21-021" in detail["message"]
    assert drained == []


@pytest.mark.spec("TRIG-11-007")
def test_offer_case_ownership_transfer_route_passes_end_time(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_transfer: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
    drained: list[tuple[str, str | None]],
) -> None:
    """The route hands the body's end_time to the trigger: the Offer's
    deadline to answer (CM-21-016)."""
    from datetime import UTC, datetime, timedelta

    case, _ = case_for_transfer
    deadline = (datetime.now(UTC) + timedelta(days=2)).replace(microsecond=0)
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/offer-case-ownership-transfer",
        json={
            "case_id": case.id_,
            "transferee_id": other_actor.id_,
            "end_time": deadline.isoformat(),
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    # The activity is the owner's own Offer, which carries the deadline the
    # CASE_MANAGER copies onto the Offer it makes (CM-21-041, ADR-0199).
    end_time = resp.json()["activity"]["endTime"]
    assert datetime.fromisoformat(end_time) == deadline


@pytest.mark.spec("TRIG-11-007")
def test_offer_case_ownership_transfer_route_refuses_a_past_end_time(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_transfer: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
) -> None:
    case, _ = case_for_transfer
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/offer-case-ownership-transfer",
        json={
            "case_id": case.id_,
            "transferee_id": other_actor.id_,
            "end_time": "2020-01-01T00:00:00+00:00",
        },
    )
    assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


@pytest.mark.spec("CM-24-001")
def test_suggest_actor_to_case_drains_the_emitting_actors_outbox(
    client_triggers_invite: TestClient,
    dl: SqliteDataLayer,
    actor: as_Service,
    case_for_invite: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
    drained: list[tuple[str, str | None]],
) -> None:
    """The drain targets whichever outbox the trigger reports it wrote to.

    A suggestion emits as the CaseActor when the case has one it can act for
    and as the requesting actor otherwise (CM-24-001..003); either way the
    scheduled drain must be for that emitter's outbox, never blindly the
    requesting actor's.
    """
    case, _ = case_for_invite
    # A suggestion comes from a participant, not the Case Owner (CM-17-007).
    participant = dl.read(case.actor_participant_index[actor.id_])
    assert isinstance(participant, as_CaseParticipant)
    participant.case_roles = [CVDRole.VENDOR]
    dl.save(participant)
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/suggest-actor-to-case",
        json={"case_id": case.id_, "suggested_actor_id": other_actor.id_},
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    emitter = resp.json()["emitting_actor_id"]
    assert drained == [(emitter, emitter)]


@pytest.mark.spec("CM-24-004")
def test_invite_actor_to_case_drains_the_owners_outbox(
    client_triggers_invite: TestClient,
    actor: as_Service,
    case_for_invite: tuple[VulnerabilityCase, as_Service],
    other_actor: as_Service,
    drained: list[tuple[str, str | None]],
) -> None:
    """The owner's Invite is queued in the owner's outbox, so that is drained.

    Before ADR-0109 the Invite was queued as the CaseActor and its outbox was
    drained (#2484); the owner now emits nothing as the CaseActor.
    """
    case, _ = case_for_invite
    resp = client_triggers_invite.post(
        f"/actors/{actor.id_}/trigger/invite-actor-to-case",
        json={
            "case_id": case.id_,
            "invitee_id": other_actor.id_,
            "roles": ["vendor"],
        },
    )
    assert resp.status_code == status.HTTP_202_ACCEPTED
    assert drained == [(actor.id_, actor.id_)]
