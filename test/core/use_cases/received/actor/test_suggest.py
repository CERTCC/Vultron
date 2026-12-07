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
"""Tests for actor suggestion received use cases (ADR-0026 CaseActor-routed)."""

import json
import logging
from collections.abc import Callable
from typing import Any, cast

import pytest

from test.conftest import TEST_ACTOR_ID
from test.core.use_cases.received.conftest import (
    SeedCaseManager,
    seed_case_owner_participant,
    seed_case_participant,
)
from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.case_preview import (
    current_em_state,
    in_force_embargo,
    wire_preview,
)
from test.support.embargo_register import (
    activate,
    agree_to_active_embargo,
    write_consent_rows,
)
from test.support.objects import authored_at, make
from test.support.received import MakePayload
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.actor_recommendation_record import (
    ActorRecommendationRecord,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.actor import (
    InviteActorToCaseReceivedEvent,
    OfferActorToCaseReceivedEvent,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.use_cases.received.actor.invite import (
    InviteActorToCaseReceivedUseCase,
)
from vultron.core.use_cases.received.actor.suggest import (
    OfferActorToCaseReceivedUseCase,
)
from vultron.errors import VultronBTInternalError
from vultron.wire.as2.factories import (
    recommend_actor_activity,
    rm_invite_to_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)


def _case_ref(case_id: str) -> as_VulnerabilityCase:
    """An inline case as ``target``, as the inbox rehydrates a bare id.

    The CASE_MANAGER's receipt commit refuses a bare-string ``target``, so a
    test that reaches that commit must send what production sends.
    """
    return make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=case_id,
        name="OfferActorTest",
    )


class TestOfferActorToCaseReceivedUseCase:
    """Tests for the CaseActor-inbox Offer(Actor)[target=VulnerabilityCase] use case (CM-16)."""

    _RECOMMENDER_ID = "https://example.org/actors/finder"

    def _setup_dl(
        self,
        seed_case_manager: SeedCaseManager,
        owner_is_local: bool = True,
        manager_id: str = TEST_ACTOR_ID,
        recommender_roles: list | None = None,
    ) -> tuple[SqliteDataLayer, str, str]:
        """Return DataLayer seeded with a Service actor and a case.

        The receiving actor (``TEST_ACTOR_ID``, the store's owner) holds
        ``CVDRole.CASE_MANAGER`` unless *manager_id* names somebody else
        (BT-17-005).
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.wire.as2.vocab.base.objects.actors import as_Service

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=TEST_ACTOR_ID,
        )
        local_actor_id = "https://example.org/actors/case-actor"
        local_actor = make(as_Service, id_=local_actor_id)
        case_id = "https://example.org/cases/offer-actor-test-case"
        owner_id = (
            local_actor_id if owner_is_local else "https://other.org/actor"
        )
        case = make(
            as_VulnerabilityCase,
            id_=case_id,
            name="OfferActorTest",
            attributed_to=owner_id,
        )
        seed_case_manager(dl, case, manager_id)
        # The recommender must be a participant (CM-16-001).
        seed_case_participant(
            dl, case, self._RECOMMENDER_ID, roles=recommender_roles
        )
        dl.create(local_actor)
        dl.create(case)
        return dl, local_actor_id, case_id

    def test_offer_actor_to_case_emits_offer_case_participant(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """CaseActor receives Offer(Actor)[target=VulnerabilityCase] and emits
        Offer(CaseParticipant) to owner."""
        from vultron.core.models.events.actor import (
            OfferActorToCaseReceivedEvent,
        )

        dl, local_actor_id, case_id = self._setup_dl(seed_case_manager)
        recommender_id = "https://example.org/actors/finder"
        recommended_id = "https://example.org/actors/vendor-new"
        recommended = make(as_Actor, id_=recommended_id)

        # Build Offer(Actor)[target=VulnerabilityCase] — the wire activity matched by OFFER_ACTOR_TO_CASE.
        # CM-11-050: roles must be explicit; no default to VENDOR.
        activity = recommend_actor_activity(
            recommended,
            target=_case_ref(case_id),
            actor=recommender_id,
            to=[TEST_ACTOR_ID],
            roles=["vendor"],
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)
        assert isinstance(event, OfferActorToCaseReceivedEvent), (
            f"Expected OfferActorToCaseReceivedEvent, got {type(event)}"
        )

        result = run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.APPLIED

        # The ledger fan-out to the recommender (CM-16-002) shares the outbox;
        # the forward to the owner is the one Offer.
        outbox = [
            a
            for a in dl.outbox_list()
            if str(getattr(dl.read(a), "type_", "")) == "Offer"
        ]
        assert len(outbox) == 1, (
            f"Expected exactly 1 outbox entry (Offer(CaseParticipant)), got {len(outbox)}"
        )
        queued = dl.read(outbox[0])
        assert getattr(queued, "actor", None) == TEST_ACTOR_ID
        assert getattr(queued, "to", None) == [local_actor_id]

    @pytest.mark.spec("CM-20-007")
    def test_a_coordinators_suggestion_is_left_to_the_case_owner(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """A Coordinator's suggestion goes to the Case Owner to decide.

        The CASE_MANAGER forwards it as ``Offer(CaseParticipant)`` to the
        owner and invites nobody itself.
        """
        from vultron.enums.roles import CVDRole

        dl, local_actor_id, case_id = self._setup_dl(
            seed_case_manager, recommender_roles=[CVDRole.COORDINATOR]
        )
        activity = recommend_actor_activity(
            make(as_Actor, id_="https://example.org/actors/vendor-new"),
            target=_case_ref(case_id),
            actor=self._RECOMMENDER_ID,
            to=[TEST_ACTOR_ID],
            roles=["vendor"],
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)

        result = run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        queued = [dl.read(a) for a in dl.outbox_list()]
        types = [str(getattr(q, "type_", "")) for q in queued]
        assert "Invite" not in types, types
        offers = [q for q in queued if str(getattr(q, "type_", "")) == "Offer"]
        assert [getattr(q, "to", None) for q in offers] == [[local_actor_id]]

    @pytest.mark.spec("CM-20-006")
    @pytest.mark.spec("CM-20-008")
    @pytest.mark.parametrize(
        "authority_role",
        [
            pytest.param("case_manager", id="case-manager"),
            pytest.param("CASE_OWNER", id="case-owner-any-case"),
        ],
    )
    @pytest.mark.parametrize(
        "already_seated",
        [
            pytest.param(False, id="fresh"),
            pytest.param(True, id="already-participant"),
        ],
    )
    def test_a_suggestion_naming_an_authority_role_is_refused(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
        authority_role: str,
        already_seated: bool,
    ) -> None:
        """A Coordinator suggesting CASE_MANAGER or CASE_OWNER is refused.

        The CASE_MANAGER refuses the Offer before its commit (CM-20-008): it
        records no recommendation, forwards nothing to the Case Owner and
        commits no entry.  It answers the recommender with the refusal
        notice alone (CLP-05-005).  The role is never stripped and the rest
        forwarded.  An actor already seated is refused the same way, not
        answered with the already-participant Accept (CM-16-009): the guard
        runs before every arm.
        """
        from test.support.refusal_notice import assert_refusal_notice
        from vultron.enums.roles import CVDRole

        dl, _, case_id = self._setup_dl(
            seed_case_manager, recommender_roles=[CVDRole.COORDINATOR]
        )
        recommended_id = "https://example.org/actors/vendor-new"
        if already_seated:
            case = dl.read_case(case_id)
            assert case is not None
            seed_case_participant(dl, case, recommended_id)
            dl.save(case)
        activity = recommend_actor_activity(
            make(as_Actor, id_=recommended_id),
            target=_case_ref(case_id),
            actor=self._RECOMMENDER_ID,
            to=[TEST_ACTOR_ID],
            roles=["coordinator", authority_role],
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)

        result = run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "CM-20-008" in (result.reason or ""), result.reason
        assert list(dl.list_objects("CaseLedgerEntry")) == []
        assert dl.list_objects("ActorRecommendationRecord") == []
        assert_refusal_notice(
            dl,
            manager=TEST_ACTOR_ID,
            refused_id=event.activity_id,
            asserter=self._RECOMMENDER_ID,
            reason="CM-20-008",
            case_id=case_id,
        )
        assert len(dl.outbox_list()) == 1, dl.outbox_list()

    def _seated_recommendation(
        self,
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
        make_payload: Callable[..., Any],
    ) -> tuple[SqliteDataLayer, as_Offer, Any]:
        """A store whose case seats the recommended actor, and the
        recommender's ``Offer(Actor)`` for it as received."""
        dl, _, case_id = self._setup_dl(seed_case_manager)
        recommended_id = "https://example.org/actors/vendor-seated"
        case = dl.read_case(case_id)
        assert case is not None
        seed_case_participant(dl, case, recommended_id)
        dl.save(case)
        activity = recommend_actor_activity(
            make(as_Actor, id_=recommended_id),
            target=_case_ref(case_id),
            actor=self._RECOMMENDER_ID,
            to=[TEST_ACTOR_ID],
            roles=["vendor"],
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)
        return dl, activity, event

    @staticmethod
    def _run(
        dl: SqliteDataLayer, event: OfferActorToCaseReceivedEvent
    ) -> HandlerResult:
        return run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

    @pytest.mark.spec("CM-16-009")
    @pytest.mark.spec("DL-06-004")
    def test_an_already_seated_actor_is_accepted_embedding_the_offer_as_received(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """An actor already seated is answered at once with an Accept to the
        recommender (CM-16-009), which embeds the recommender's Offer exactly
        as it arrived, never a rebuild of it (DL-06-004)."""
        from vultron.adapters.outbox_sealed_body import read_sealed_body
        from vultron.core.models.received_activity_record import (
            ReceivedActivityRecord,
        )

        dl, activity, event = self._seated_recommendation(
            seed_case_manager, make_payload
        )

        result = self._run(dl, event)

        assert result.disposition is HandlerDisposition.APPLIED, result
        # Intake held the body that arrived before the answer was built.
        record = dl.read(ReceivedActivityRecord.build_id(activity.id_))
        assert isinstance(record, ReceivedActivityRecord)
        accepts = [
            body
            for activity_id in dl.outbox_list()
            if (sealed := read_sealed_body(dl, activity_id)) is not None
            and (body := json.loads(sealed.body))["type"] == "Accept"
        ]
        assert record.received_body is not None
        assert [body["object"] for body in accepts] == [
            json.loads(record.received_body)
        ]
        assert accepts[0]["to"] == [self._RECOMMENDER_ID]

    @pytest.mark.spec("CM-16-009")
    @pytest.mark.spec("BT-14-001")
    def test_an_unheld_recommendation_escapes_rather_than_trying_another_arm(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """With the recommendation not held, the already-seated answer has
        nothing to embed.  That escapes as an internal error, so the selector
        does not fall through to an arm that forwards the recommendation to
        the Case Owner or invites the actor (a contradictory answer)."""
        from vultron.core.behaviors.case.nodes.suggest_actor import (
            emit_response,
        )
        from vultron.errors import VultronBTInternalError

        dl, _, event = self._seated_recommendation(
            seed_case_manager, make_payload
        )
        monkeypatch.setattr(
            emit_response, "holds_received_body", lambda *_: False
        )

        with pytest.raises(VultronBTInternalError, match="not held"):
            self._run(dl, event)

        sent_types = {
            str(getattr(dl.read(activity_id), "type_", ""))
            for activity_id in dl.outbox_list()
        }
        assert not sent_types & {"Offer", "Invite", "Accept"}, sent_types

    @pytest.mark.spec("CM-16-020")
    @pytest.mark.spec("CM-16-005")
    @pytest.mark.parametrize(
        ("reason_fields", "expected"),
        [
            pytest.param(
                {"content": "This vendor maintains the affected library."},
                "This vendor maintains the affected library.",
                id="content",
            ),
            pytest.param(
                {"summary": "Coordinator has expertise in this vul class."},
                "Coordinator has expertise in this vul class.",
                id="summary-when-no-content",
            ),
            pytest.param(
                {
                    "content": "This vendor maintains the affected library.",
                    "summary": "Short summary.",
                },
                "This vendor maintains the affected library.",
                id="content-over-summary",
            ),
        ],
    )
    def test_offer_actor_to_case_forwards_the_recommenders_reason(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
        reason_fields: dict[str, str],
        expected: str,
    ) -> None:
        """The recommender's reason reaches the Case Owner as ``content``.

        The reason is the Offer(Actor)'s ``content``, or its ``summary`` when
        it has no content (CM-16-005).
        """
        dl, _, case_id = self._setup_dl(seed_case_manager)
        activity = recommend_actor_activity(
            make(as_Actor, id_="https://example.org/actors/vendor-new"),
            target=_case_ref(case_id),
            actor=self._RECOMMENDER_ID,
            to=[TEST_ACTOR_ID],
            roles=["vendor"],
            **reason_fields,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)

        result = run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.APPLIED

        forwarded = [
            dl.read(a)
            for a in dl.outbox_list()
            if str(getattr(dl.read(a), "type_", "")) == "Offer"
        ]
        assert len(forwarded) == 1
        assert getattr(forwarded[0], "content", None) == expected

    @pytest.mark.spec("CM-23-018")
    def test_offer_actor_to_case_from_a_closed_recommender_is_refused(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """A recommender at RM CLOSED has left: nothing is committed or sent."""
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.core.models.dimensions import RmDimension
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.rm import RM

        dl, _, case_id = self._setup_dl(seed_case_manager)
        case = dl.read_case(case_id)
        assert case is not None
        record = dl.read(case.actor_participant_index[self._RECOMMENDER_ID])
        assert isinstance(record, CaseParticipant)
        record.participant_statuses.append(
            make(
                ParticipantStatus,
                context=case_id,
                attributed_to=self._RECOMMENDER_ID,
                rm=RmDimension(state=RM.CLOSED),
            )
        )
        dl.save(record)
        activity = recommend_actor_activity(
            make(as_Actor, id_="https://example.org/actors/vendor-new"),
            target=_case_ref(case_id),
            actor=self._RECOMMENDER_ID,
            to=[TEST_ACTOR_ID],
            roles=["vendor"],
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)

        result = run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "CM-23-018" in (result.reason or "")
        assert list(dl.list_objects("CaseLedgerEntry")) == []
        assert dl.outbox_list() == []

    def test_offer_actor_to_case_runs_as_the_store_owner_without_a_request_actor(
        self,
        make_payload: Callable[..., Any],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """With no receiving_actor_id on the request, the store's actor is used.

        Replaces a test that asserted a "no local actor" skip. That condition is
        unreachable under ADR-0073: a DataLayer always belongs to exactly one
        actor, so "who am I?" always has an answer and there is nothing to skip
        for. The old version resolved the answer by scanning the store for the
        first actor object, which since peer records live in each actor's own
        address book could return a *peer* — so the skip branch was both
        unreachable-by-design and wrong when it did fire.

        What is worth asserting is that the fallback is the store's own actor and
        that it is not fabricated: the use case proceeds, and any failure comes
        from the missing case rather than from an unresolved identity.
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=TEST_ACTOR_ID,
        )
        recommended = make(
            as_Actor, id_="https://example.org/actors/vendor-new"
        )
        activity = recommend_actor_activity(
            recommended,
            target="https://example.org/cases/no-actor-case",
            actor="https://example.org/actors/finder",
            id_="https://example.org/activities/offer-actor-002",
            at=authored_at(),
        )
        # Deliberately no receiving_actor_id — exercise the fallback.
        event = make_payload(activity, at=dl)

        with caplog.at_level(logging.WARNING):
            result = run_in_act(
                OfferActorToCaseReceivedUseCase(
                    dl,
                    event,
                    trigger_activity=TriggerActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                )
            )

        # The store holds no such case, so the recommendation is refused.
        assert result.disposition is HandlerDisposition.REFUSED

        messages = " ".join(r.message.lower() for r in caplog.records)
        assert "no local actor" not in messages, (
            "the no-local-actor branch is unreachable under ADR-0073 and must"
            " not be reintroduced"
        )
        assert "'unknown'" not in messages, (
            "the actor identity must never be fabricated (ARCH-15-001)"
        )

    @pytest.mark.spec("CLP-07-014")
    def test_offer_actor_records_the_recommender_beside_the_case(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """execute() records activity_id→recommender_id as case bookkeeping.

        Verifies that OfferActorToCaseReceivedUseCase stores an
        ActorRecommendationRecord in the CASE_MANAGER's own store so downstream
        Accept/Reject use cases can look up the recommender without re-reading
        the stored wire Offer (ADR-0035 DL-06-002), and that the case itself
        carries no recommender index (CLP-07-014, #4448).
        """
        dl, _, case_id = self._setup_dl(seed_case_manager)
        recommender_id = "https://example.org/actors/finder"
        recommended_id = "https://example.org/actors/vendor-new"
        recommended = make(as_Actor, id_=recommended_id)

        activity = recommend_actor_activity(
            recommended,
            target=_case_ref(case_id),
            actor=recommender_id,
            to=[TEST_ACTOR_ID],
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)
        activity_id = activity.id_

        run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        record = dl.read(
            ActorRecommendationRecord.build_id(case_id, activity_id)
        )
        assert isinstance(record, ActorRecommendationRecord), (
            "the CASE_MANAGER must record who made the recommendation after"
            " OfferActorToCaseReceivedUseCase runs (ADR-0035 DL-06-002)"
        )
        assert record.recommender_id == recommender_id
        case = cast(VulnerabilityCase, dl.read(case_id))
        assert isinstance(case, VulnerabilityCase)
        assert "recommendationRecommenderIndex" not in case.model_dump(
            mode="json", by_alias=True
        ), (
            "who recommended whom is case bookkeeping and must not be"
            " rendered into a case snapshot (CLP-07-014)"
        )
        entries = dl.list_objects("CaseLedgerEntry")
        assert entries, "the Offer's receipt must still be ledgered"
        for entry in entries:
            rendered = json.dumps(entry.model_dump(mode="json", by_alias=True))
            assert "RecommenderIndex" not in rendered
            assert "ActorRecommendationRecord" not in rendered

    @pytest.mark.spec("CLP-07-014")
    def test_a_redelivered_offer_keeps_one_recommendation_record(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """A second delivery of the same Offer rewrites the same record.

        The record id comes from the case and the recommendation, so running
        the Offer again leaves exactly one record naming the same recommender
        rather than adding a second one.
        """
        dl, _, case_id = self._setup_dl(seed_case_manager)
        recommender_id = "https://example.org/actors/finder"
        activity = recommend_actor_activity(
            make(as_Actor, id_="https://example.org/actors/vendor-new"),
            target=_case_ref(case_id),
            actor=recommender_id,
            to=[TEST_ACTOR_ID],
            at=authored_at(),
        )

        for _ in range(2):
            run_in_act(
                OfferActorToCaseReceivedUseCase(
                    dl,
                    make_payload(
                        activity, receiving_actor_id=TEST_ACTOR_ID, at=dl
                    ),
                    trigger_activity=TriggerActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                )
            )

        records = dl.list_objects("ActorRecommendationRecord")
        assert len(records) == 1
        record = records[0]
        assert isinstance(record, ActorRecommendationRecord)
        assert record.id_ == ActorRecommendationRecord.build_id(
            case_id, activity.id_
        )
        assert record.recommender_id == recommender_id


class TestOfferActorToCaseAtNonCaseManager:
    """A receiver that is not the case's CASE_MANAGER refuses (#3752).

    Every step of the suggest-actor flow is the CASE_MANAGER's (CM-16-002
    through CM-16-009), so the emit branches sit behind a role gate
    (BT-17-001).  A participant that merely holds a copy of the Offer queues
    nothing, writes nothing, and says so as a refusal rather than a benign
    skip (HP-01-005).
    """

    _CASE_ID = "https://example.org/cases/offer-actor-cc-case"
    _MANAGER_ID = "https://example.org/actors/case-actor"
    _OWNER_ID = "https://example.org/actors/owner"
    _RECOMMENDER_ID = "https://example.org/actors/finder"
    _RECOMMENDED_ID = "https://example.org/actors/vendor-new"

    def _vendor_store(
        self,
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> SqliteDataLayer:
        """The receiving vendor's own store; somebody else is CASE_MANAGER."""
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=TEST_ACTOR_ID)
        dl.create(make(as_Actor, id_=TEST_ACTOR_ID))
        case = make(
            as_VulnerabilityCase,
            id_=self._CASE_ID,
            name="OfferActorCcTest",
            attributed_to=self._OWNER_ID,
        )
        seed_case_manager(dl, case, self._MANAGER_ID)
        seed_case_participant(dl, case, self._RECOMMENDER_ID)
        dl.create(case)
        return dl

    def _event(
        self, make_payload: MakePayload
    ) -> OfferActorToCaseReceivedEvent:
        activity = recommend_actor_activity(
            make(as_Actor, id_=self._RECOMMENDED_ID),
            target=_case_ref(self._CASE_ID),
            actor=self._RECOMMENDER_ID,
            # The copy is addressed to this participant too, so the door
            # admits it and the CASE_MANAGER role gate is what refuses.
            to=[self._MANAGER_ID, TEST_ACTOR_ID],
            at=authored_at(),
        )
        return make_payload(activity, receiving_actor_id=TEST_ACTOR_ID)

    @pytest.mark.spec("HP-01-017")
    @pytest.mark.spec("BT-17-001")
    @pytest.mark.spec("HP-01-005")
    def test_offer_actor_to_case_refused_when_receiver_is_not_case_manager(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        dl = self._vendor_store(seed_case_manager)
        event = self._event(make_payload)

        result = run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert (
            result.reason == f"not the CASE_MANAGER of case '{self._CASE_ID}'"
        )
        assert dl.outbox_list() == [], (
            "a receiver that is not the CASE_MANAGER must not forward an"
            " Offer(CaseParticipant) to the Case Owner"
        )

    @pytest.mark.spec("BT-17-001")
    def test_non_case_manager_does_not_record_the_recommender(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        dl = self._vendor_store(seed_case_manager)
        event = self._event(make_payload)

        run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert dl.list_objects("ActorRecommendationRecord") == [], (
            "the recommender record is the CASE_MANAGER's; a copy-holder"
            " must not write it"
        )


class TestOwnersInviteAtCaseManager:
    """The Case Owner's own Invite at the CASE_MANAGER (CM-17-007, ADR-0199).

    The Owner's decision is its ``Invite(<case preview>)[target=<invitee>]``,
    so the CASE_MANAGER sends its own stub Invite from it — from its own
    identity and outbox, committed to its ledger, and with no ``cc``
    (ADR-0109) — and asks the Owner nothing.  The Owner's
    ``Offer(Actor)`` is refused: the decision has one wire form.
    """

    _OWNER_ID = "https://example.org/actors/case-owner"
    _INVITEE_ID = "https://example.org/actors/invitee"
    _CASE_ID = "https://example.org/cases/owner-invite-case"

    def _setup_dl(
        self,
        seed_case_manager: SeedCaseManager,
        with_active_embargo: bool = False,
    ) -> SqliteDataLayer:
        from test.support.future_dates import FAR_FUTURE
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=TEST_ACTOR_ID)
        case = make(
            as_VulnerabilityCase,
            id_=self._CASE_ID,
            name="OwnerDirect",
            attributed_to=self._OWNER_ID,
            stub_summary="Security issue — details shared after acceptance",
        )
        seed_case_manager(dl, case, TEST_ACTOR_ID)
        owner = make(
            CaseParticipant,
            id_=f"{case.id_}/participants/owner",
            attributed_to=self._OWNER_ID,
            context=case.id_,
            case_roles=[CVDRole.CASE_OWNER],
        )
        dl.create(owner)
        case.case_participants.append(owner.id_)
        case.actor_participant_index[self._OWNER_ID] = owner.id_
        if with_active_embargo:
            embargo = make(
                as_EmbargoEvent,
                id_=f"{case.id_}/embargo/e1",
                content="Active embargo",
                end_time=FAR_FUTURE,
                context=case.id_,
            )
            dl.create(embargo)
            activate(case, embargo)
        dl.create(case)
        write_consent_rows(dl, case)
        if with_active_embargo:
            # The owner recommends, so it must be an active participant: a
            # signatory to the embargo in force (CM-10-004, CM-23-018).
            agree_to_active_embargo(dl, case, self._OWNER_ID)
        return dl

    def _event(
        self,
        dl: SqliteDataLayer,
        make_payload: MakePayload,
        roles: list[str] | None = None,
        invitee_id: str | None = None,
    ) -> InviteActorToCaseReceivedEvent:
        """The Owner's Invite, as its own store would build it."""
        case = dl.read_case(self._CASE_ID)
        assert case is not None
        activity = rm_invite_to_case_activity(
            make(as_Actor, id_=invitee_id or self._INVITEE_ID),
            case=case,
            roles=roles,
            embargo_obj=(
                dl.read(case.active_embargo_id)
                if case.active_embargo_id
                else None
            ),
            actor=self._OWNER_ID,
            to=[TEST_ACTOR_ID],
            at=authored_at(),
        )
        return make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)

    def _deliver(
        self,
        dl: SqliteDataLayer,
        make_payload: MakePayload,
        roles: list[str] | None = None,
        event: InviteActorToCaseReceivedEvent | None = None,
    ) -> HandlerResult:
        event = event or self._event(dl, make_payload, roles=roles)
        return run_in_act(
            InviteActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

    def _sealed_bodies(self, dl: SqliteDataLayer) -> list[dict]:
        """Sealed outbox bodies, minus the ledger fan-out.

        The CASE_MANAGER announces each entry it commits to every active
        participant (SYNC-02-003); those Add(CaseLedgerEntry) items are
        replication, not the protocol message these tests inspect.
        """
        import json

        from vultron.adapters.outbox_sealed_body import read_sealed_body

        bodies: list[dict] = []
        for item in dl.outbox_list():
            sealed = read_sealed_body(dl, item)
            assert sealed is not None
            body: dict = json.loads(sealed.body)
            obj = body.get("object")
            if body.get("type") == "Add" and (
                isinstance(obj, dict) and obj.get("type") == "CaseLedgerEntry"
            ):
                continue
            bodies.append(body)
        return bodies

    def _sealed_invite(self, dl: SqliteDataLayer) -> dict:
        bodies = self._sealed_bodies(dl)
        invites = [b for b in bodies if b.get("type") == "Invite"]
        assert len(invites) == 1, f"expected one Invite, got {bodies!r}"
        return invites[0]

    @pytest.mark.spec("CM-17-018")
    @pytest.mark.spec("CM-17-007")
    @pytest.mark.spec("CM-24-020")
    def test_case_manager_emits_the_invite_itself(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        dl = self._setup_dl(seed_case_manager)

        # CM-11-050: roles must be explicit; no default to VENDOR.
        event = self._event(dl, make_payload, roles=["vendor"])
        result = self._deliver(dl, make_payload, event=event)

        assert result.disposition is HandlerDisposition.APPLIED
        invite = self._sealed_invite(dl)
        assert invite["type"] == "Invite"
        assert invite["actor"] == TEST_ACTOR_ID
        assert invite.get("attributedTo") == self._OWNER_ID
        # The stub names the Owner's Invite it carries out (ADR-0199).
        assert invite.get("inReplyTo") == event.activity_id
        assert invite.get("to") == [self._INVITEE_ID]
        assert "cc" not in invite
        assert invite.get("roles") == ["vendor"]

    @pytest.mark.spec("CM-17-019")
    @pytest.mark.spec("CM-17-003")
    def test_requested_roles_are_carried(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        dl = self._setup_dl(seed_case_manager)

        self._deliver(dl, make_payload, roles=["coordinator"])

        assert self._sealed_invite(dl).get("roles") == ["coordinator"]

    @pytest.mark.spec("CM-20-008")
    @pytest.mark.parametrize("authority_role", ["case_manager", "case_owner"])
    def test_an_owner_invite_naming_an_authority_role_is_refused(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
        authority_role: str,
    ) -> None:
        """The owner's own Invite gets no authority role for the invitee.

        Ownership moves by transfer and the CASE_MANAGER role by delegation,
        never by an invitation (CM-20-008, CM-33-003): the CASE_MANAGER
        sends no Invite, seats nobody and commits nothing.  It answers the
        Case Owner with the refusal notice alone (CLP-05-005).
        """
        from test.support.refusal_notice import assert_refusal_notice

        dl = self._setup_dl(seed_case_manager)
        event = self._event(dl, make_payload, roles=["vendor", authority_role])

        result = self._deliver(dl, make_payload, event=event)

        assert result.disposition is HandlerDisposition.REFUSED
        assert "CM-20-008" in (result.reason or ""), result.reason
        types = [b.get("type") for b in self._sealed_bodies(dl)]
        assert "Invite" not in types, types
        assert list(dl.list_objects("CaseLedgerEntry")) == []
        case = dl.read_case(self._CASE_ID)
        assert case is not None
        assert self._INVITEE_ID not in case.actor_participant_index
        assert_refusal_notice(
            dl,
            manager=TEST_ACTOR_ID,
            refused_id=event.activity_id,
            asserter=self._OWNER_ID,
            reason="CM-20-008",
            case_id=self._CASE_ID,
        )
        assert len(dl.outbox_list()) == 1, dl.outbox_list()

    @pytest.mark.spec("CM-17-006")
    def test_invite_is_committed_to_the_case_managers_ledger(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        dl = self._setup_dl(seed_case_manager)

        self._deliver(dl, make_payload, roles=["vendor"])

        invite_id = self._sealed_invite(dl)["id"]
        snapshot_ids = [
            getattr(entry, "payload_snapshot", {}).get("id")
            for entry in dl.list_objects("CaseLedgerEntry")
        ]
        assert invite_id in snapshot_ids

    @pytest.mark.spec("CM-17-002")
    def test_active_embargo_enriches_the_case_stub(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        dl = self._setup_dl(seed_case_manager, with_active_embargo=True)

        self._deliver(dl, make_payload, roles=["vendor"])

        preview = wire_preview(self._sealed_invite(dl))
        embargo = in_force_embargo(preview)
        assert embargo is not None
        assert "endTime" in embargo
        assert current_em_state(preview) == "ACTIVE"

    @pytest.mark.spec("CM-17-027")
    def test_the_owners_offer_actor_is_refused(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """The Owner's recommendation is refused with the refusal notice."""
        from test.support.refusal_notice import assert_refusal_notice

        dl = self._setup_dl(seed_case_manager)
        activity = recommend_actor_activity(
            make(as_Actor, id_=self._INVITEE_ID),
            target=_case_ref(self._CASE_ID),
            actor=self._OWNER_ID,
            to=[TEST_ACTOR_ID],
            roles=["vendor"],
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)

        result = run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert list(dl.list_objects("CaseLedgerEntry")) == []
        assert "Invite" not in [b.get("type") for b in self._sealed_bodies(dl)]
        assert_refusal_notice(
            dl,
            manager=TEST_ACTOR_ID,
            refused_id=event.activity_id,
            asserter=self._OWNER_ID,
            reason="CM-17-007",
            case_id=self._CASE_ID,
        )

    def _owners_offer_with_unreadable_record(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> tuple[SqliteDataLayer, OfferActorToCaseReceivedUseCase]:
        """The Owner's Offer(Actor), with the Owner's indexed record deleted."""
        dl = self._setup_dl(seed_case_manager)
        assert dl.delete(
            "CaseParticipant", f"{self._CASE_ID}/participants/owner"
        )
        activity = recommend_actor_activity(
            make(as_Actor, id_=self._INVITEE_ID),
            target=_case_ref(self._CASE_ID),
            actor=self._OWNER_ID,
            to=[TEST_ACTOR_ID],
            roles=["vendor"],
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)
        use_case = OfferActorToCaseReceivedUseCase(
            dl,
            event,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        return dl, use_case

    @pytest.mark.spec("CM-17-027")
    @pytest.mark.spec("BTND-09-004")
    def test_the_owners_offer_with_an_unreadable_owner_record_is_not_forwarded(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """A lookup fault on the Owner's record never forwards the Offer.

        The delivery commits nothing and forwards no
        ``Offer(CaseParticipant)`` to the Owner (#4097).  Today the sender
        guard runs first and refuses the Offer as "not a participant", so
        this test does not reach the owner guard: the owner guard's raise is
        pinned in ``test_case_owner_standing_lookup_fault.py``, and the
        sender guard's refusal is #7090.
        """
        dl, use_case = self._owners_offer_with_unreadable_record(
            make_payload, seed_case_manager
        )
        try:
            result = run_in_act(use_case)
        except VultronBTInternalError:
            pass  # #7090 fixed: the sender guard raises too
        else:
            assert result.disposition is not HandlerDisposition.APPLIED
        assert list(dl.list_objects("CaseLedgerEntry")) == []
        assert self._sealed_bodies(dl) == []

    @pytest.mark.spec("BTND-09-004")
    @pytest.mark.xfail(
        strict=True,
        reason=(
            "#7090: SenderIsParticipantNode reads the unreadable record as"
            " 'not a participant' and refuses the Owner"
        ),
    )
    def test_the_owners_offer_with_an_unreadable_owner_record_is_internal(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """Our own broken record is an internal error, with no refusal notice."""
        dl, use_case = self._owners_offer_with_unreadable_record(
            make_payload, seed_case_manager
        )

        with pytest.raises(VultronBTInternalError):
            run_in_act(use_case)
        assert self._sealed_bodies(dl) == []

    @pytest.mark.spec("CM-17-018")
    def test_owner_is_not_asked_to_decide(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """The fresh path's Offer(CaseParticipant) to the owner is not sent."""
        dl = self._setup_dl(seed_case_manager)

        self._deliver(dl, make_payload, roles=["vendor"])

        queued = self._sealed_bodies(dl)
        assert queued
        # An Add(CaseParticipant) is now emitted alongside the Invite (AC-1,
        # CM-11-006), but no Offer(CaseParticipant) should reach the owner.
        assert any(body.get("type") == "Invite" for body in queued)
        assert not any(body.get("type") == "Offer" for body in queued)

    @pytest.mark.spec("OID-01-006")
    def test_a_slash_spelled_invitee_is_invited_and_stored_canonically(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """The invitee's id is extracted without its trailing slash: the
        stub Invite and the invitee's participant name one spelling."""
        dl = self._setup_dl(seed_case_manager)
        event = self._event(
            dl,
            make_payload,
            roles=["vendor"],
            invitee_id=self._INVITEE_ID + "/",
        )

        result = self._deliver(dl, make_payload, event=event)

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        assert self._sealed_invite(dl).get("to") == [self._INVITEE_ID]
        case = cast(VulnerabilityCase, dl.read(self._CASE_ID))
        assert self._INVITEE_ID in case.actor_participant_index
        assert self._INVITEE_ID + "/" not in case.actor_participant_index


class TestSuggestionFromNonParticipant:
    """A suggestion from an actor the case does not list is refused (CM-16-001).

    The CASE_MANAGER forwards a participant's suggestion to the Case Owner, so
    letting any actor through would be an unspecified admission path (#3668,
    HP-01-006).
    Refusal comes before the receipt is recorded: nothing is written to the
    case and nothing is queued, so nothing reaches the Case Owner.
    """

    _CASE_ID = "https://example.org/cases/suggest-non-participant-case"
    _OWNER_ID = "https://example.org/actors/owner"
    _STRANGER_ID = "https://example.org/actors/stranger"
    _RECOMMENDED_ID = "https://example.org/actors/vendor-new"

    def _store(
        self,
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> SqliteDataLayer:
        """The CASE_MANAGER's store; the stranger is not on the roster."""
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=TEST_ACTOR_ID)
        case = make(
            as_VulnerabilityCase,
            id_=self._CASE_ID,
            name="SuggestNonParticipant",
            attributed_to=self._OWNER_ID,
        )
        seed_case_manager(dl, case, TEST_ACTOR_ID)
        seed_case_owner_participant(dl, case, self._OWNER_ID)
        dl.create(case)
        return dl

    def _deliver(
        self, dl: SqliteDataLayer, make_payload: MakePayload, sender_id: str
    ) -> tuple[HandlerResult, as_Offer]:
        activity = recommend_actor_activity(
            make(as_Actor, id_=self._RECOMMENDED_ID),
            target=_case_ref(self._CASE_ID),
            actor=sender_id,
            to=[TEST_ACTOR_ID],
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=TEST_ACTOR_ID, at=dl)
        return run_in_act(
            OfferActorToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        ), activity

    @pytest.mark.spec("CM-16-001")
    @pytest.mark.spec("HP-01-006")
    def test_suggestion_from_non_participant_is_refused(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """The stranger's Offer is refused by name, with no protocol effect."""
        dl = self._store(seed_case_manager)

        result, _ = self._deliver(dl, make_payload, self._STRANGER_ID)

        assert result.disposition is HandlerDisposition.REFUSED
        assert self._STRANGER_ID in (result.reason or "")
        assert "participant" in (result.reason or "")
        assert dl.outbox_list() == [], (
            "a suggestion from a non-participant must not be forwarded to the"
            " Case Owner"
        )
        assert dl.list_objects("ActorRecommendationRecord") == []
        assert dl.list_objects("CaseLedgerEntry") == [], (
            "the refused Offer must not be ledgered as a case event"
        )

    @pytest.mark.spec("CM-16-001")
    def test_suggestion_from_participant_is_forwarded(
        self,
        make_payload: Callable[..., Any],
        seed_case_manager: Callable[
            [SqliteDataLayer, VulnerabilityCase, str], CaseParticipant
        ],
    ) -> None:
        """Control: the same Offer from a listed participant is applied."""
        dl = self._store(seed_case_manager)
        case = cast(VulnerabilityCase, dl.read(self._CASE_ID))
        seed_case_participant(dl, case, self._STRANGER_ID)
        dl.save(case)

        result, _ = self._deliver(dl, make_payload, self._STRANGER_ID)

        assert result.disposition is HandlerDisposition.APPLIED
        forwarded = [
            a
            for a in dl.outbox_list()
            if str(getattr(dl.read(a), "type_", "")) == "Offer"
        ]
        assert len(forwarded) == 1
