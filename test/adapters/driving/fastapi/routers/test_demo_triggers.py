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
Tests for the demo-only trigger endpoints
(POST /actors/{actor_id}/demo/add-note-to-case and
 POST /actors/{actor_id}/demo/sync-log-entry).

Verifies TRIG-09-001 through TRIG-09-005, TRIG-10-003, TRIG-10-004.
"""

import json
import threading
from collections.abc import Iterator
from typing import cast

import pytest
from fastapi import FastAPI, status
from fastapi.testclient import TestClient

from test.adapters.driving.fastapi.sse_helpers import (
    parse_sse_body,
    save_ledger_entry,
)
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driving.fastapi.app import create_app
from vultron.adapters.driving.fastapi.deps import (
    get_ledger_stream_shutdown,
    get_trigger_dl,
)
from vultron.adapters.driving.fastapi.routers import (
    demo_triggers as demo_triggers_router,
    trigger_case as trigger_case_router,
)
from vultron.adapters.utils import strip_id_prefix
from vultron.config import config_override
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.states.cs import CS_vf
from vultron.enums.roles import CVDRole
from vultron.errors import VultronWiringError
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)


def _route_key(object_id: str) -> str:
    return strip_id_prefix(object_id)


def _add_case_manager(
    case: as_VulnerabilityCase, dl: SqliteDataLayer
) -> as_Service:
    """Add a CASE_MANAGER participant to *case* and return the case actor."""
    case_actor = make(as_Service, name=f"Case Actor for {case.name}")
    dl.create(case_actor)
    cm_participant = make(
        as_CaseParticipant,
        attributed_to=case_actor.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    dl.create(cm_participant)
    case.actor_participant_index[case_actor.id_] = cm_participant.id_
    dl.save(case)
    return case_actor


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def actor_and_dl() -> Iterator[tuple[as_Service, SqliteDataLayer]]:
    """Create actor + per-actor DataLayer together."""
    from vultron.adapters.driven.datalayer_sqlite import (
        SqliteDataLayer,
        reset_datalayer,
    )

    actor_obj = make(as_Service, name="Demo Actor Co")
    actor_id = actor_obj.id_
    reset_datalayer(actor_id)
    actor_dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    actor_dl.clear_all()
    actor_dl.create(actor_obj)
    yield actor_obj, actor_dl
    actor_dl.close()
    reset_datalayer(actor_id)


@pytest.fixture
def actor(actor_and_dl: tuple[as_Service, SqliteDataLayer]) -> as_Service:
    actor_obj, _ = actor_and_dl
    return actor_obj


@pytest.fixture
def dl(actor_and_dl: tuple[as_Service, SqliteDataLayer]) -> SqliteDataLayer:
    _, actor_dl = actor_and_dl
    return actor_dl


@pytest.fixture
def client_demo(dl: SqliteDataLayer) -> Iterator[TestClient]:
    """Test client with only the demo router mounted.

    Patches ``get_default_emitter`` with a no-op ``AsyncMock`` so that the
    ``outbox_handler`` background task completes immediately without making
    real HTTP delivery attempts (which would add retry-backoff delays and
    exceed the CI per-test timeout).
    """
    from unittest.mock import AsyncMock, patch

    app = FastAPI()
    app.include_router(demo_triggers_router.router)
    app.dependency_overrides[get_trigger_dl] = lambda: dl
    # Already set, so a ledger stream replays what is stored, sends its
    # terminal close event and ends — TestClient reads a response to its end.
    already_shut_down = threading.Event()
    already_shut_down.set()
    app.dependency_overrides[get_ledger_stream_shutdown] = lambda: (
        already_shut_down
    )
    mock_emitter = AsyncMock()
    with patch(
        "vultron.adapters.driving.fastapi.outbox_handler.drain.get_default_emitter",
        return_value=mock_emitter,
    ):
        yield TestClient(app)
    app.dependency_overrides = {}


@pytest.fixture
def client_trigger_only(dl: SqliteDataLayer) -> Iterator[TestClient]:
    """Test client with only general trigger router — no demo routes."""
    app = FastAPI()
    app.include_router(trigger_case_router.router)
    app.dependency_overrides[get_trigger_dl] = lambda: dl
    yield TestClient(app)
    app.dependency_overrides = {}


@pytest.fixture
def case_with_actor(
    dl: SqliteDataLayer, actor: as_Service
) -> VulnerabilityCase:
    """Create a as_VulnerabilityCase listing the actor as a participant."""
    case_obj = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        name="TEST-DEMO-CASE-001",
    )
    participant = make(
        as_CaseParticipant,
        attributed_to=actor.id_,
        context=case_obj.id_,
    )
    case_obj.case_participants.append(participant.id_)
    case_obj.actor_participant_index[actor.id_] = participant.id_
    dl.create(case_obj)
    dl.create(participant)
    _add_case_manager(case_obj, dl)
    return case_obj


def _make_vendor_case(
    dl: SqliteDataLayer, actor: as_Service, vf: CS_vf | None = None
) -> as_VulnerabilityCase:
    """A case where the actor is an engaged VENDOR, at *vf* when given.

    The VF hop vf→Vf is role-gated to the Vendor (ADR-0075), and fix readiness
    (``VF``) entails RM ∈ {ACCEPTED, DEFERRED, CLOSED} (CSB-15), so the demo
    ``notify-fix-ready`` ratchet needs both the role and an RM.ACCEPTED status
    that the bare ``case_with_actor`` participant does not carry.
    """
    from vultron.core.models.dimensions import RmDimension, VfDimension
    from vultron.core.states.rm import RM
    from vultron.wire.as2.vocab.objects.case_participant import (
        as_ParticipantStatus,
    )

    case_obj = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        name="TEST-DEMO-VENDOR-CASE",
    )
    participant = make(
        as_CaseParticipant,
        attributed_to=actor.id_,
        context=case_obj.id_,
        case_roles=[CVDRole.VENDOR],
        participant_statuses=[
            make(
                as_ParticipantStatus,
                attributed_to=actor.id_,
                context=case_obj.id_,
                rm=RmDimension(state=RM.ACCEPTED),
                vf=None if vf is None else VfDimension(state=vf),
            )
        ],
    )
    case_obj.case_participants.append(participant.id_)
    case_obj.actor_participant_index[actor.id_] = participant.id_
    dl.create(case_obj)
    dl.create(participant)
    _add_case_manager(case_obj, dl)
    return case_obj


@pytest.fixture
def vendor_case(dl: SqliteDataLayer, actor: as_Service) -> VulnerabilityCase:
    """A case where the actor is an engaged VENDOR at the initial VF state."""
    return _make_vendor_case(dl, actor)


# ---------------------------------------------------------------------------
# Tests: POST /actors/{actor_id}/demo/notify-fix-ready  (DEMOMA-07-001)
# ---------------------------------------------------------------------------


class TestDemoNotifyFixReady:
    """The two-hop VF ratchet (vf→Vf→VF) over the real dispatcher."""

    @pytest.mark.spec("DEMOMA-07-001")
    @pytest.mark.spec("TRIG-01-002")
    @pytest.mark.spec("RSH-08-006")
    def test_two_hops_are_sent_in_order_and_left_to_the_case_manager(
        self,
        client_demo: TestClient,
        dl: SqliteDataLayer,
        actor: as_Service,
        vendor_case: VulnerabilityCase,
    ) -> None:
        """One request sends vf→Vf then Vf→VF; the response is the second
        hop's status, which follows the first.

        Neither hop is appended to the vendor's record: the CASE_MANAGER
        records each, and the replica copies them (RSH-08-003, CM-23-016).
        So the second hop is validated as following the first, not the
        record's ``vf``.
        """
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_vf

        participant_id = vendor_case.actor_participant_index[actor.id_]
        before = cast(CaseParticipant, dl.read(participant_id))
        statuses_before = list(before.participant_statuses)

        response = client_demo.post(
            f"/actors/{actor.id_}/demo/notify-fix-ready",
            json={"case_id": vendor_case.id_},
        )
        assert response.status_code == status.HTTP_202_ACCEPTED, response.text
        body = response.json()
        assert set(body) == {"activity_id", "status_id"}

        status_obj = dl.read(body["status_id"])
        assert isinstance(status_obj, ParticipantStatus)
        assert status_obj.vf is not None
        assert status_obj.vf.state == CS_vf.VF
        participant = cast(CaseParticipant, dl.read(participant_id))
        assert participant.participant_statuses == statuses_before

    @pytest.mark.spec("TRIG-07-001")
    def test_both_hops_are_queued_and_drained(
        self,
        client_demo: TestClient,
        dl: SqliteDataLayer,
        actor: as_Service,
        vendor_case: VulnerabilityCase,
    ) -> None:
        """Two Add(ParticipantStatus) activities are emitted and the flushes the
        route schedules drain them both."""
        before = set(dl.outbox_list())
        response = client_demo.post(
            f"/actors/{actor.id_}/demo/notify-fix-ready",
            json={"case_id": vendor_case.id_},
        )
        assert response.status_code == status.HTTP_202_ACCEPTED, response.text
        # ``client_demo`` runs the background flushes with a no-op emitter, so
        # nothing the route queued is left behind.
        assert set(dl.outbox_list()) - before == set()

    @pytest.mark.spec("DEMOMA-07-001")
    @pytest.mark.spec("BTND-10-001")
    def test_a_vendor_already_at_vf_sends_only_the_vf_step(
        self, client_demo: TestClient, dl: SqliteDataLayer, actor: as_Service
    ) -> None:
        """An invited vendor is already at ``Vf``, so only ``Vf → VF`` is
        sent: no no-change ``Vf`` status reaches the ledger (#5125)."""
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_vf

        case = _make_vendor_case(dl, actor, vf=CS_vf.Vf)
        before = {
            obj.id_
            for obj in dl.list_objects("ParticipantStatus")
            if isinstance(obj, ParticipantStatus)
        }

        response = client_demo.post(
            f"/actors/{actor.id_}/demo/notify-fix-ready",
            json={"case_id": case.id_},
        )

        assert response.status_code == status.HTTP_202_ACCEPTED, response.text
        sent = [
            obj
            for obj in dl.list_objects("ParticipantStatus")
            if isinstance(obj, ParticipantStatus) and obj.id_ not in before
        ]
        assert [s.vf.state for s in sent if s.vf is not None] == [CS_vf.VF]
        assert len(sent) == 1
        assert response.json()["status_id"] == sent[0].id_

    @pytest.mark.spec("DEMOMA-07-001")
    def test_a_vendor_already_at_vf_ready_is_refused(
        self, client_demo: TestClient, dl: SqliteDataLayer, actor: as_Service
    ) -> None:
        """A fix already ready leaves no step to send: 409, nothing sent."""
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_vf

        case = _make_vendor_case(dl, actor, vf=CS_vf.VF)
        before = len(list(dl.list_objects("ParticipantStatus")))

        response = client_demo.post(
            f"/actors/{actor.id_}/demo/notify-fix-ready",
            json={"case_id": case.id_},
        )

        assert response.status_code == status.HTTP_409_CONFLICT, response.text
        assert (
            len(
                [
                    obj
                    for obj in dl.list_objects("ParticipantStatus")
                    if isinstance(obj, ParticipantStatus)
                ]
            )
            == before
        )

    @pytest.mark.spec("CM-35-005")
    def test_the_body_s_tracking_ids_ride_on_every_hop_sent(
        self,
        client_demo: TestClient,
        dl: SqliteDataLayer,
        actor: as_Service,
        vendor_case: VulnerabilityCase,
    ) -> None:
        """A ``tracking_ids`` list in the body is the whole set each hop
        sends, so the CASE_MANAGER records it with the status."""
        from vultron.core.models.participant_status import ParticipantStatus

        before = {obj.id_ for obj in dl.list_objects("ParticipantStatus")}
        tracking_ids = [
            {"value": "SEC-1234", "tracker": "PSIRT"},
            {"value": "48812"},
        ]

        response = client_demo.post(
            f"/actors/{actor.id_}/demo/notify-fix-ready",
            json={"case_id": vendor_case.id_, "tracking_ids": tracking_ids},
        )

        assert response.status_code == status.HTTP_202_ACCEPTED, response.text
        sent = [
            obj
            for obj in dl.list_objects("ParticipantStatus")
            if isinstance(obj, ParticipantStatus) and obj.id_ not in before
        ]
        assert len(sent) == 2
        for hop in sent:
            assert [
                e.model_dump(exclude_none=True) for e in hop.tracking_ids
            ] == tracking_ids

    @pytest.mark.spec("CM-35-003")
    def test_a_body_with_a_repeated_tracking_id_value_is_refused(
        self,
        client_demo: TestClient,
        dl: SqliteDataLayer,
        actor: as_Service,
        vendor_case: VulnerabilityCase,
    ) -> None:
        """Two entries with one ``value`` are refused before anything is
        sent."""
        before = len(list(dl.list_objects("ParticipantStatus")))

        response = client_demo.post(
            f"/actors/{actor.id_}/demo/notify-fix-ready",
            json={
                "case_id": vendor_case.id_,
                "tracking_ids": [
                    {"value": "SEC-1234", "tracker": "PSIRT"},
                    {"value": "SEC-1234", "tracker": "Engineering"},
                ],
            },
        )

        assert response.status_code == 422, response.text
        assert len(list(dl.list_objects("ParticipantStatus"))) == before

    def test_unknown_case_returns_404(
        self, client_demo: TestClient, actor: as_Service
    ) -> None:
        response = client_demo.post(
            f"/actors/{actor.id_}/demo/notify-fix-ready",
            json={"case_id": "urn:uuid:no-such-case"},
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND


class TestDemoNotifyBodiesCarryTrackingIds:
    """Each one-hop ``notify-*`` route sends the body's tracking IDs."""

    @pytest.fixture
    def ready_case(
        self, dl: SqliteDataLayer, actor: as_Service
    ) -> VulnerabilityCase:
        """The actor is a vendor and deployer whose fix is ready."""
        from vultron.core.models.dimensions import RmDimension, VfDimension
        from vultron.core.states.cs import CS_vf
        from vultron.core.states.rm import RM
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_ParticipantStatus,
        )

        case_obj = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="TEST-DEMO-READY-CASE",
        )
        participant = make(
            as_CaseParticipant,
            attributed_to=actor.id_,
            context=case_obj.id_,
            case_roles=[CVDRole.VENDOR, CVDRole.DEPLOYER],
            participant_statuses=[
                make(
                    as_ParticipantStatus,
                    attributed_to=actor.id_,
                    context=case_obj.id_,
                    rm=RmDimension(state=RM.ACCEPTED),
                    vf=VfDimension(state=CS_vf.VF),
                    cvd_role=[CVDRole.VENDOR, CVDRole.DEPLOYER],
                )
            ],
        )
        case_obj.case_participants.append(participant.id_)
        case_obj.actor_participant_index[actor.id_] = participant.id_
        dl.create(case_obj)
        dl.create(participant)
        _add_case_manager(case_obj, dl)
        return case_obj

    @pytest.mark.spec("CM-35-005")
    @pytest.mark.parametrize(
        "verb", ["notify-fix-deployed", "notify-published"]
    )
    def test_the_body_s_tracking_ids_are_the_set_sent(
        self,
        client_demo: TestClient,
        dl: SqliteDataLayer,
        actor: as_Service,
        ready_case: VulnerabilityCase,
        verb: str,
    ) -> None:
        from vultron.core.models.participant_status import ParticipantStatus

        tracking_ids = [{"value": "SEC-1234", "tracker": "PSIRT"}]

        response = client_demo.post(
            f"/actors/{actor.id_}/demo/{verb}",
            json={"case_id": ready_case.id_, "tracking_ids": tracking_ids},
        )

        assert response.status_code == status.HTTP_202_ACCEPTED, response.text
        sent = dl.read(response.json()["status_id"])
        assert isinstance(sent, ParticipantStatus)
        assert [
            e.model_dump(exclude_none=True) for e in sent.tracking_ids
        ] == tracking_ids

    @pytest.mark.spec("RSH-07-008")
    def test_notify_published_sends_the_bases_the_body_states(
        self,
        client_demo: TestClient,
        dl: SqliteDataLayer,
        actor: as_Service,
        ready_case: VulnerabilityCase,
    ) -> None:
        """The body's bases, with their evidence, ride on the sent status's
        embedded case status (RSH-07-008)."""
        from test.support.public_state_evidence import supported_bases
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_pxa

        bases = supported_bases(CS_pxa.Pxa)
        response = client_demo.post(
            f"/actors/{actor.id_}/demo/notify-published",
            json={
                "case_id": ready_case.id_,
                "public_state_basis": [
                    b.model_dump(mode="json", by_alias=True, exclude_none=True)
                    for b in bases
                ],
            },
        )

        assert response.status_code == status.HTTP_202_ACCEPTED, response.text
        sent = dl.read(response.json()["status_id"])
        assert isinstance(sent, ParticipantStatus)
        assert sent.case_status is not None
        assert [
            ref.url.href
            for basis in sent.case_status.public_state_basis
            for ref in basis.evidence
        ] == [ref.url.href for ref in bases[0].evidence]


# ---------------------------------------------------------------------------
# Tests: POST /actors/{actor_id}/demo/add-note-to-case  (TRIG-09-001, -003,
#                                                         TRIG-10-003)
# ---------------------------------------------------------------------------


class TestDemoAddNoteToCase:
    """Tests for the demo add-note-to-case endpoint."""

    def test_returns_202_on_success(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """Returns HTTP 202 when request is valid (TRIG-09-001)."""
        response = client_demo.post(
            f"/actors/{actor.id_}/demo/add-note-to-case",
            json={
                "case_id": case_with_actor.id_,
                "note_name": "Test Note",
                "note_content": "This is a test note.",
            },
        )
        assert response.status_code == status.HTTP_202_ACCEPTED

    def test_response_contains_note_and_activity(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """Response body contains 'note' and 'activity' keys."""
        response = client_demo.post(
            f"/actors/{actor.id_}/demo/add-note-to-case",
            json={
                "case_id": case_with_actor.id_,
                "note_name": "Test Note",
                "note_content": "Content here.",
            },
        )
        assert response.status_code == status.HTTP_202_ACCEPTED
        data = response.json()
        assert "note" in data
        assert "activity" in data

    def test_missing_note_name_returns_422(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """Missing note_name returns HTTP 422."""
        response = client_demo.post(
            f"/actors/{actor.id_}/demo/add-note-to-case",
            json={
                "case_id": case_with_actor.id_,
                "note_content": "Content only.",
            },
        )
        assert response.status_code == 422

    def test_missing_note_content_returns_422(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """Missing note_content returns HTTP 422."""
        response = client_demo.post(
            f"/actors/{actor.id_}/demo/add-note-to-case",
            json={
                "case_id": case_with_actor.id_,
                "note_name": "Note title",
            },
        )
        assert response.status_code == 422

    def test_extra_fields_ignored(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """Unknown fields in the request body are silently ignored (TB-03-002)."""
        response = client_demo.post(
            f"/actors/{actor.id_}/demo/add-note-to-case",
            json={
                "case_id": case_with_actor.id_,
                "note_name": "Test Note",
                "note_content": "Content.",
                "unexpected_field": "ignored",
            },
        )
        assert response.status_code == status.HTTP_202_ACCEPTED


class TestDemoAddNoteToCaseNotAtTriggerPrefix:
    """Verify add-note-to-case is absent from the /trigger/ path (TRIG-10-003)."""

    def test_add_note_not_at_trigger_prefix(
        self,
        client_trigger_only: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """POST /actors/{id}/trigger/add-note-to-case returns HTTP 404."""
        response = client_trigger_only.post(
            f"/actors/{actor.id_}/trigger/add-note-to-case",
            json={
                "case_id": case_with_actor.id_,
                "note_name": "Test",
                "note_content": "Body.",
            },
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND


# ---------------------------------------------------------------------------
# Tests: POST /actors/{actor_id}/demo/sync-log-entry  (TRIG-09-001, -003,
#                                                       TRIG-10-004)
# ---------------------------------------------------------------------------


@pytest.fixture
def managed_case(dl: SqliteDataLayer, actor: as_Service) -> VulnerabilityCase:
    """A case the demo ``actor`` manages, so its store holds the canonical log.

    ``attributed_to`` mints the per-case genesis hash the first commit anchors
    on (CLP-08-005).
    """
    case = make(
        as_VulnerabilityCase, name="Sync Demo Case", attributed_to=actor.id_
    )
    cm = make(
        as_CaseParticipant,
        attributed_to=actor.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case.actor_participant_index[actor.id_] = cm.id_
    case.case_participants.append(cm.id_)
    dl.create(case)
    dl.create(cm)
    return case


class TestDemoSyncLogEntry:
    """The route runs ``SvcSyncLogEntryUseCase`` through the trigger
    dispatcher; the response contract is pinned by
    ``test_trigger_routes_contract.py`` (TRIG-12-002)."""

    @pytest.mark.spec("TRIG-10-004")
    @pytest.mark.spec("SYNC-02-002")
    def test_returns_202_with_the_entry_identity(
        self,
        client_demo: TestClient,
        dl: SqliteDataLayer,
        actor: as_Service,
        managed_case: VulnerabilityCase,
    ) -> None:
        resp = client_demo.post(
            f"/actors/{actor.id_}/demo/sync-log-entry",
            json={
                "case_id": managed_case.id_,
                "object_id": managed_case.id_,
            },
        )
        assert resp.status_code == status.HTTP_202_ACCEPTED, resp.text
        body = resp.json()
        assert set(body) == {
            "log_entry_id",
            "entry_hash",
            "log_index",
            "emitting_actor_id",
        }
        assert body["log_index"] == 0
        assert body["emitting_actor_id"] == actor.id_
        entry = dl.read(body["log_entry_id"])
        assert isinstance(entry, CaseLedgerEntry)
        assert entry.entry_hash == body["entry_hash"]
        assert entry.semantic_type == "announce_vulnerability_case"

    @pytest.mark.spec("TRIG-01-003")
    def test_unknown_actor_returns_404(
        self, client_demo: TestClient, managed_case: VulnerabilityCase
    ) -> None:
        resp = client_demo.post(
            "/actors/nonexistent-actor/demo/sync-log-entry",
            json={
                "case_id": managed_case.id_,
                "object_id": managed_case.id_,
            },
        )
        assert resp.status_code == status.HTTP_404_NOT_FOUND
        assert resp.json()["detail"]["error"] == "NotFound"

    @pytest.mark.spec("TRIG-03-002")
    def test_a_caller_supplied_semantic_type_is_ignored(
        self,
        client_demo: TestClient,
        dl: SqliteDataLayer,
        actor: as_Service,
        managed_case: VulnerabilityCase,
    ) -> None:
        """The entry carries the registry's label, never the caller's (#4724)."""
        resp = client_demo.post(
            f"/actors/{actor.id_}/demo/sync-log-entry",
            json={
                "case_id": managed_case.id_,
                "object_id": managed_case.id_,
                "semantic_type": "a_label_of_my_own",
            },
        )
        assert resp.status_code == status.HTTP_202_ACCEPTED, resp.text
        entry = dl.read(resp.json()["log_entry_id"])
        assert isinstance(entry, CaseLedgerEntry)
        assert entry.semantic_type == "announce_vulnerability_case"

    def test_missing_object_id_returns_422(
        self,
        client_demo: TestClient,
        actor: as_Service,
        managed_case: VulnerabilityCase,
    ) -> None:
        resp = client_demo.post(
            f"/actors/{actor.id_}/demo/sync-log-entry",
            json={"case_id": managed_case.id_},
        )
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    @pytest.mark.spec("CM-24-001")
    @pytest.mark.spec("TRIG-07-001")
    def test_requester_that_is_not_the_manager_drains_the_managers_outbox(
        self, client_demo: TestClient, dl: SqliteDataLayer, actor: as_Service
    ) -> None:
        """Single-server shape: the commit runs as a hosted CASE_MANAGER, so
        the flush the route schedules drains *that* actor's outbox."""
        from vultron.adapters.driven.datalayer_sqlite import reset_datalayer

        cm_actor = make(as_Service, name="Hosted Case Manager")
        reset_datalayer(cm_actor.id_)
        cm_dl = dl.clone_for_actor(cm_actor.id_)
        cm_dl.clear_all()
        try:
            cm_dl.create(cm_actor)
            case = make(
                as_VulnerabilityCase,
                name="Managed Elsewhere",
                attributed_to=cm_actor.id_,
            )
            cm = make(
                as_CaseParticipant,
                attributed_to=cm_actor.id_,
                context=case.id_,
                case_roles=[CVDRole.CASE_MANAGER],
            )
            me = make(
                as_CaseParticipant,
                attributed_to=actor.id_,
                context=case.id_,
                case_roles=[CVDRole.REPORTER],
            )
            for participant_actor_id, participant in (
                (cm_actor.id_, cm),
                (actor.id_, me),
            ):
                case.actor_participant_index[participant_actor_id] = (
                    participant.id_
                )
                case.case_participants.append(participant.id_)
            for store in (dl, cm_dl):
                store.create(case)
                store.create(cm)
                store.create(me)

            resp = client_demo.post(
                f"/actors/{actor.id_}/demo/sync-log-entry",
                json={
                    "case_id": case.id_,
                    "object_id": case.id_,
                },
            )

            assert resp.status_code == status.HTTP_202_ACCEPTED, resp.text
            body = resp.json()
            assert body["emitting_actor_id"] == cm_actor.id_
            assert cm_dl.read(body["log_entry_id"]) is not None
            # The background flush ran against the CASE_MANAGER's store: the
            # fan-out it queued there has been popped for delivery.
            assert cm_dl.outbox_list() == []
            assert dl.outbox_list() == []
        finally:
            cm_dl.clear_all()
            reset_datalayer(cm_actor.id_)

    def test_store_without_the_canonical_log_answers_500(
        self, client_demo: TestClient, dl: SqliteDataLayer, actor: as_Service
    ) -> None:
        """The case's CASE_MANAGER is elsewhere, so the edge refuses before
        any tree runs and the route keeps its historical 500."""
        foreign_cm = "https://elsewhere.example/actors/other-cm"
        case = make(
            as_VulnerabilityCase, name="Foreign Case", attributed_to=foreign_cm
        )
        cm = make(
            as_CaseParticipant,
            attributed_to=foreign_cm,
            context=case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        case.actor_participant_index[foreign_cm] = cm.id_
        case.case_participants.append(cm.id_)
        dl.create(case)
        dl.create(cm)

        resp = client_demo.post(
            f"/actors/{actor.id_}/demo/sync-log-entry",
            json={
                "case_id": case.id_,
                "object_id": case.id_,
            },
        )
        assert resp.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert resp.json() == {"detail": "Log entry commit did not persist."}


# ---------------------------------------------------------------------------
# Fixtures and helpers for case ledger endpoint tests
# ---------------------------------------------------------------------------


_make_log_entry = save_ledger_entry


# ---------------------------------------------------------------------------
# Tests: GET /actors/{actor_id}/demo/cases/{case_id}/log
# ---------------------------------------------------------------------------


class TestDemoGetCaseLedger:
    """Tests for GET /actors/{actor_id}/demo/cases/{case_id}/log."""

    def test_returns_200_empty_list_when_no_entries(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """Returns HTTP 200 and empty array when no log entries exist."""
        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == []

    def test_returns_entries_sorted_by_log_index(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        """Returns entries in ascending log_index order."""
        _make_log_entry(dl, case_with_actor.id_, log_index=2)
        _make_log_entry(dl, case_with_actor.id_, log_index=0)
        _make_log_entry(dl, case_with_actor.id_, log_index=1)

        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log"
        )
        assert response.status_code == status.HTTP_200_OK
        entries = response.json()
        assert len(entries) == 3
        assert [e["logIndex"] for e in entries] == [0, 1, 2]

    def test_only_returns_entries_for_requested_case(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        """Entries from other cases are not included in the response."""
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        other_case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="OTHER-CASE",
        )
        dl.create(other_case)
        _make_log_entry(dl, case_with_actor.id_, log_index=0)
        _make_log_entry(dl, other_case.id_, log_index=0)

        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log"
        )
        entries = response.json()
        assert len(entries) == 1
        assert entries[0]["context"] == case_with_actor.id_

    def test_ndjson_via_accept_header(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        """Returns NDJSON when Accept: application/x-ndjson is requested."""
        import json as _json

        _make_log_entry(dl, case_with_actor.id_, log_index=0)
        _make_log_entry(dl, case_with_actor.id_, log_index=1)

        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log",
            headers={"accept": "application/x-ndjson"},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.headers["content-type"].startswith(
            "application/x-ndjson"
        )
        lines = response.text.strip().split("\n")
        assert len(lines) == 2
        parsed = [_json.loads(line) for line in lines]
        assert parsed[0]["logIndex"] == 0
        assert parsed[1]["logIndex"] == 1

    def test_ndjson_via_format_query_param(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        """Returns NDJSON when ?format=ndjson query param is set."""
        import json as _json

        _make_log_entry(dl, case_with_actor.id_, log_index=0)

        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log",
            params={"format": "ndjson"},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.headers["content-type"].startswith(
            "application/x-ndjson"
        )
        parsed = _json.loads(response.text.strip())
        assert parsed["logIndex"] == 0

    def test_list_with_http_url_case_id_surrogate_key(
        self, client_demo: TestClient, actor: as_Service, dl: SqliteDataLayer
    ) -> None:
        """Resolves HTTP URL case IDs through their surrogate key."""
        http_case_id = "https://example.org/cases/demo/123"
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=http_case_id,
            name="HTTP Case",
        )
        dl.create(case)
        _make_log_entry(dl, http_case_id, log_index=0)
        _make_log_entry(dl, http_case_id, log_index=1)

        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/{_route_key(http_case_id)}/log"
        )
        assert response.status_code == status.HTTP_200_OK
        entries = response.json()
        assert len(entries) == 2
        assert all(e["context"] == http_case_id for e in entries)
        assert [e["logIndex"] for e in entries] == [0, 1]


# ---------------------------------------------------------------------------
# Tests: GET /actors/{actor_id}/demo/cases/{case_id}/log/{index}
# ---------------------------------------------------------------------------


class TestDemoGetCaseLedgerEntry:
    """Tests for GET /actors/{actor_id}/demo/cases/{case_id}/log/{index}."""

    def test_returns_correct_entry(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        """Returns HTTP 200 and the correct log entry for a valid index."""
        _make_log_entry(dl, case_with_actor.id_, log_index=0)
        _make_log_entry(dl, case_with_actor.id_, log_index=1)

        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log/1"
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["logIndex"] == 1
        assert data["context"] == case_with_actor.id_
        assert data["semanticType"] == "test_event_1"

    def test_returns_404_for_missing_index(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """Returns HTTP 404 when no entry exists at the given index."""
        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log/99"
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_negative_index_returns_422(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """Negative index returns HTTP 422 (Path(ge=0) validation)."""
        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log/-1"
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    def test_single_entry_with_http_url_case_id_surrogate_key(
        self, client_demo: TestClient, actor: as_Service, dl: SqliteDataLayer
    ) -> None:
        """Resolves HTTP URL case IDs through their surrogate key."""
        http_case_id = "https://example.org/cases/demo/456"
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=http_case_id,
            name="HTTP Case",
        )
        dl.create(case)
        _make_log_entry(dl, http_case_id, log_index=0)

        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/{_route_key(http_case_id)}/log/0"
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["logIndex"] == 0
        assert data["context"] == http_case_id

    def test_response_uses_camelcase_aliases(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        """Response uses camelCase serialization aliases (by_alias=True)."""
        _make_log_entry(dl, case_with_actor.id_, log_index=0)

        response = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log/0"
        )
        data = response.json()
        # camelCase aliases should be present
        assert "logObjectId" in data
        assert "semanticType" in data
        assert "logIndex" in data
        assert "context" in data
        assert "log_object_id" not in data
        assert "semantic_type" not in data


# ---------------------------------------------------------------------------
# Tests: GET /actors/{actor_id}/demo/cases/{case_id}/log/stream (ADR-0104)
# ---------------------------------------------------------------------------

_STREAM_PATH = "/actors/{actor_id}/demo/cases/{case_id}/log/stream"


class TestDemoStreamCaseLedger:
    """Tests for the prototype-only SSE ledger stream (#3641).

    ``client_demo`` hands the route an already-set shutdown event, so every
    response replays the stored entries, ends with ``event: close`` and
    completes.  Live following is covered by ``test_ledger_stream.py`` and the
    integration test in ``test_ledger_stream_live.py``.
    """

    def _url(self, actor: as_Service, case_id: str) -> str:
        return _STREAM_PATH.format(
            actor_id=actor.id_, case_id=_route_key(case_id)
        )

    def test_route_is_reachable_not_parsed_as_an_index(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """Declared after ``…/log/{index}``, ``stream`` would 422 as an int."""
        response = client_demo.get(self._url(actor, case_with_actor.id_))
        assert response.status_code == status.HTTP_200_OK, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-cache"

    def test_replays_entries_serialized_exactly_like_the_list(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        for i in (1, 0, 2):
            _make_log_entry(dl, case_with_actor.id_, log_index=i)
        listed = client_demo.get(
            f"/actors/{actor.id_}/demo/cases/"
            f"{_route_key(case_with_actor.id_)}/log"
        ).json()

        events = parse_sse_body(
            client_demo.get(self._url(actor, case_with_actor.id_)).text
        )

        entry_events, close = events[:-1], events[-1]
        assert [e["id"] for e in entry_events] == ["0", "1", "2"]
        assert [json.loads(e["data"]) for e in entry_events] == listed
        assert close == {"event": "close", "data": ""}

    def test_only_streams_the_requested_case(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        other = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="OTHER-STREAM-CASE",
        )
        dl.create(other)
        _make_log_entry(dl, case_with_actor.id_, log_index=0)
        _make_log_entry(dl, other.id_, log_index=0)
        events = parse_sse_body(
            client_demo.get(self._url(actor, case_with_actor.id_)).text
        )
        assert [json.loads(e["data"])["context"] for e in events[:-1]] == [
            case_with_actor.id_
        ]

    def test_since_skips_entries_at_or_below_it(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        for i in range(4):
            _make_log_entry(dl, case_with_actor.id_, log_index=i)
        events = parse_sse_body(
            client_demo.get(
                self._url(actor, case_with_actor.id_), params={"since": 1}
            ).text
        )
        assert [e.get("id") for e in events[:-1]] == ["2", "3"]

    def test_last_event_id_skips_entries_at_or_below_it(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        for i in range(4):
            _make_log_entry(dl, case_with_actor.id_, log_index=i)
        events = parse_sse_body(
            client_demo.get(
                self._url(actor, case_with_actor.id_),
                headers={"Last-Event-ID": "2"},
            ).text
        )
        assert [e.get("id") for e in events[:-1]] == ["3"]

    def test_reconnect_resumes_from_the_later_of_since_and_last_event_id(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
        dl: SqliteDataLayer,
    ) -> None:
        for i in range(4):
            _make_log_entry(dl, case_with_actor.id_, log_index=i)
        events = parse_sse_body(
            client_demo.get(
                self._url(actor, case_with_actor.id_),
                params={"since": 0},
                headers={"Last-Event-ID": "2"},
            ).text
        )
        assert [e.get("id") for e in events[:-1]] == ["3"]

    def test_http_url_case_id_surrogate_key(
        self, client_demo: TestClient, actor: as_Service, dl: SqliteDataLayer
    ) -> None:
        http_case_id = "https://example.org/cases/demo/stream"
        dl.create(
            make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=http_case_id,
                name="HTTP Case",
            )
        )
        _make_log_entry(dl, http_case_id, log_index=0)
        events = parse_sse_body(
            client_demo.get(self._url(actor, http_case_id)).text
        )
        assert json.loads(events[0]["data"])["context"] == http_case_id

    def test_unknown_case_returns_404(
        self, client_demo: TestClient, actor: as_Service
    ) -> None:
        response = client_demo.get(
            _STREAM_PATH.format(actor_id=actor.id_, case_id="no-such-case")
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json()["detail"] == "Case not found."

    def test_negative_since_returns_422(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        response = client_demo.get(
            self._url(actor, case_with_actor.id_), params={"since": -1}
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    def test_malformed_last_event_id_returns_422(
        self,
        client_demo: TestClient,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        response = client_demo.get(
            self._url(actor, case_with_actor.id_),
            headers={"Last-Event-ID": "not-an-index"},
        )
        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert "Last-Event-ID" in response.json()["detail"]

    def test_app_without_a_lifespan_refuses_to_start_a_stream(
        self,
        dl: SqliteDataLayer,
        actor: as_Service,
        case_with_actor: VulnerabilityCase,
    ) -> None:
        """No shutdown event means a stream that could hold the server open."""
        app = FastAPI()
        app.include_router(demo_triggers_router.router)
        app.dependency_overrides[get_trigger_dl] = lambda: dl
        with pytest.raises(VultronWiringError, match="lifespan"):
            TestClient(app).get(self._url(actor, case_with_actor.id_))


class TestDemoStreamCaseLedgerMounting:
    """The stream route exists only in ``RunMode.PROTOTYPE`` (TRIG-09-002/003)."""

    _PATH = "/api/v2" + _STREAM_PATH

    @staticmethod
    def _route_paths(app: FastAPI) -> set[str]:
        return set(app.openapi()["paths"])

    @pytest.mark.spec("TRIG-09-002")
    def test_mounted_in_prototype(self) -> None:
        with config_override(VULTRON_MODE="prototype"):
            app = create_app(docs_url=None, openapi_url=None)
        assert self._PATH in self._route_paths(app)

    @pytest.mark.spec("TRIG-09-003")
    def test_absent_in_prod_and_answers_404(self) -> None:
        with config_override(VULTRON_MODE="prod"):
            app = create_app(docs_url=None, openapi_url=None)
        assert self._PATH not in self._route_paths(app)
        with TestClient(app) as client:
            response = client.get(
                self._PATH.format(actor_id="vendor", case_id="any-case")
            )
        # With the demo route absent, the general ``/actors/{actor_id:path}``
        # profile route is what answers — and it finds no such actor.
        assert response.status_code == status.HTTP_404_NOT_FOUND
