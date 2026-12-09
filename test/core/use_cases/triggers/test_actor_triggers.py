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
Unit tests for actor-level trigger use cases.
Covers SvcInviteActorToCaseUseCase, SvcSuggestActorToCaseUseCase,
SvcAcceptCaseInviteUseCase, SvcRejectCaseInviteUseCase,
SvcAcceptActorRecommendationUseCase and SvcRejectActorRecommendationUseCase.
Includes DR-09 regression tests verifying that short UUIDs in actor_id
are normalised to full URIs before use.
"""

import json
import logging
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timedelta
from typing import Any, LiteralString, Never, cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status
from pydantic import ValidationError

from test.conftest import seed_case_owner_participant
from test.core.use_cases.received._archived_redelivery import (
    route_archived_redelivery,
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
    propose,
    write_consent_rows,
)
from test.support.future_dates import FAR_FUTURE
from test.support.objects import authored_at, make, with_times
from test.support.received import archive_received, case_stub
from test.support.transferee import (
    INACTIVE_STANDINGS,
    TransfereeStanding,
    make_inactive,
    transferee_record,
)
from test.support.trigger_results import activity_of
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body
from vultron.config.actor import ActorConfig
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.behaviors.call_out.backend import CallOutBackend
from vultron.core.behaviors.call_out.capabilities.actor_resolution import (
    RESOLVED_ACTOR_KEY,
)
from vultron.core.behaviors.call_out.nodes import AlwaysFail
from vultron.core.models.actor import CoreActor
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import (
    ActivityResult,
    HandlerResult,
    RoleOfferResult,
)
from vultron.core.states.em import EM
from vultron.core.use_cases.received.actor.invite import (
    InviteActorToCaseReceivedUseCase,
)
from vultron.core.use_cases.triggers.actor import (
    SvcAcceptActorRecommendationUseCase,
    SvcAcceptCaseInviteUseCase,
    SvcInviteActorToCaseUseCase,
    SvcOfferCaseParticipantRoleUseCase,
    SvcRejectActorRecommendationUseCase,
    SvcRejectCaseInviteUseCase,
    SvcSuggestActorToCaseUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptActorRecommendationTriggerRequest,
    AcceptCaseInviteTriggerRequest,
    InviteActorToCaseTriggerRequest,
    OfferCaseParticipantRoleTriggerRequest,
    RejectActorRecommendationTriggerRequest,
    RejectCaseInviteTriggerRequest,
    SuggestActorToCaseTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronBTInternalError,
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)
from vultron.wire.as2.factories import rm_invite_to_case_activity
from vultron.wire.as2.factories.actor import offer_case_participant_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
    as_Offer,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_BASE = "http://coordinator:7999/api/v2/actors"
_UUID = "24d63c7d-6b1e-4f61-a5e1-180d27192d0b"
_HTTP_ACTOR_ID = f"{_BASE}/{_UUID}"
_CREATED_DLS: list[SqliteDataLayer] = []
_CASE_MANAGER_ID = "https://example.org/actors/case-manager"


def _make_actor_dl(actor_name: str) -> tuple[as_Service, SqliteDataLayer]:
    """Create an as_Service actor and a per-actor SqliteDataLayer."""
    actor = make(as_Service, name=actor_name)
    actor_id = actor.id_
    reset_datalayer(actor_id)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    dl.clear_all()
    dl.create(actor)
    _CREATED_DLS.append(dl)
    return actor, dl


def _make_actor_dl_with_http_id(
    actor_name: str, actor_id: str
) -> tuple[as_Service, SqliteDataLayer]:
    """Create an actor with an explicit HTTP-style ID (for short-UUID tests)."""
    actor = make(as_Service, name=actor_name, id_=actor_id)
    reset_datalayer(actor_id)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    dl.clear_all()
    dl.create(actor)
    _CREATED_DLS.append(dl)
    return actor, dl


@pytest.fixture(autouse=True)
def _cleanup_created_dls() -> Iterator[None]:
    """Close any helper-created DataLayers to avoid unraisable sqlite warnings."""
    yield
    while _CREATED_DLS:
        _CREATED_DLS.pop().close()


def _make_case_with_case_manager(
    dl: SqliteDataLayer, owner_actor_id: str, case_actor_id: str
) -> as_VulnerabilityCase:
    case = make(
        as_VulnerabilityCase,
        attributed_to=owner_actor_id,
        name="Test Case",
        content="Content",
        stub_summary="Security issue — details shared after acceptance",
    )
    owner_participant = make(
        as_CaseParticipant,
        attributed_to=owner_actor_id,
        context=case.id_,
        case_roles=[CVDRole.CASE_OWNER],
    )
    case_manager_participant = make(
        as_CaseParticipant,
        attributed_to=case_actor_id,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case.actor_participant_index[owner_actor_id] = owner_participant.id_
    case.actor_participant_index[case_actor_id] = case_manager_participant.id_
    case.case_participants.append(owner_participant.id_)
    case.case_participants.append(case_manager_participant.id_)
    dl.create(case)
    dl.create(owner_participant)
    dl.create(case_manager_participant)
    return case


def _shared_case_with_case_manager(
    owner_actor_id: str, case_actor_id: str, *dls: SqliteDataLayer
) -> as_VulnerabilityCase:
    """One case, with the same CASE_OWNER/CASE_MANAGER roster, in every store.

    The owner and the CASE_MANAGER are distinct actors with their own stores
    (ADR-0073); each holds its replica of the same case.
    """
    case = make(
        as_VulnerabilityCase,
        attributed_to=owner_actor_id,
        name="Test Case",
        content="Content",
        stub_summary="Security issue — details shared after acceptance",
    )
    owner_participant = make(
        as_CaseParticipant,
        attributed_to=owner_actor_id,
        context=case.id_,
        case_roles=[CVDRole.CASE_OWNER],
    )
    case_manager_participant = make(
        as_CaseParticipant,
        attributed_to=case_actor_id,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    case.actor_participant_index[owner_actor_id] = owner_participant.id_
    case.actor_participant_index[case_actor_id] = case_manager_participant.id_
    case.case_participants.append(owner_participant.id_)
    case.case_participants.append(case_manager_participant.id_)
    for dl in dls:
        dl.create(case)
        dl.create(owner_participant)
        dl.create(case_manager_participant)
    return case


def _activate_embargo(
    dl: SqliteDataLayer, case_id: str, *signatories: str
) -> str:
    """Give *case_id* an ACTIVE embargo in *dl*; return the embargo id.

    Each of *signatories* agrees to it, so it stays an active participant
    that may act on the case (CM-10-004, CM-23-018).
    """
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

    embargo = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo/e1",
        content="Active embargo",
        end_time=FAR_FUTURE,
        context=case_id,
    )
    dl.create(embargo)
    case = cast(Any, dl.read(case_id))
    activate(case, embargo)
    dl.save(case)
    write_consent_rows(dl, case)
    agree_to_active_embargo(dl, case, *signatories)
    return embargo.id_


def _open_revision(dl: SqliteDataLayer, case_id: str) -> str:
    """Open a revision of *case_id*'s embargo in force (EM ``REVISE``).

    The prior embargo stays in force and every signatory to it remains one
    (EP-05-002).  Returns the revision's id.
    """
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

    revision = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo/e2",
        content="Revised embargo",
        # Derived from the end `_activate_embargo` gives the embargo in force,
        # so the revision asks for a longer window than the one it revises —
        # the relation the harness has always set up, stated rather than
        # left to two independent literals.
        end_time=FAR_FUTURE + timedelta(days=365),
        context=case_id,
    )
    dl.create(revision)
    case = cast(Any, dl.read(case_id))
    propose(case, revision)
    dl.save(case)
    write_consent_rows(dl, case)
    assert case.em_state == EM.REVISE
    return revision.id_


class _OwnerDirectInvite:
    """The owner's trigger, then the CASE_MANAGER's receipt of its Invite.

    Under ADR-0109 the owner's container never emits as the CASE_MANAGER: the
    owner sends its own ``Invite(<case preview>)[target=<invitee>]`` and the
    CASE_MANAGER's received tree sends its own stub Invite (CM-17-007,
    ADR-0199).  This harness runs both halves against two stores so a test
    can inspect either.
    """

    def __init__(
        self,
        with_active_embargo: bool = False,
        with_open_revision: bool = False,
    ) -> None:
        self.owner, self.owner_dl = _make_actor_dl("CaseOwner")
        self.manager, self.manager_dl = _make_actor_dl("CaseManager")
        self.invitee, _ = _make_actor_dl("Invitee")
        self.owner_dl.create(self.invitee)
        self.owner_dl.create(self.manager)
        self.manager_dl.create(self.owner)
        self.case = _shared_case_with_case_manager(
            self.owner.id_, self.manager.id_, self.owner_dl, self.manager_dl
        )
        if with_active_embargo or with_open_revision:
            self.embargo_id = _activate_embargo(
                self.manager_dl, self.case.id_, self.owner.id_
            )
        if with_open_revision:
            _open_revision(self.manager_dl, self.case.id_)

    def trigger(
        self,
        roles: Sequence[CVDRole] | None = (CVDRole.VENDOR,),
        stub_summary: str | None = None,
    ) -> dict[str, Any]:
        """Run the owner's trigger; return the activity it captured."""
        request = InviteActorToCaseTriggerRequest(
            actor_id=self.owner.id_,
            case_id=self.case.id_,
            invitee_id=self.invitee.id_,
            roles=list(roles) if roles is not None else None,
            stub_summary=stub_summary,
        )
        result = run_in_act(
            SvcInviteActorToCaseUseCase(
                self.owner_dl,
                request,
                trigger_activity=TriggerActivityAdapter(self.owner_dl),
                sync_port=SyncActivityAdapter(self.owner_dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )
        return activity_of(result)

    def owner_invite(
        self,
        roles: list[str] | None,
        invitee_id: str | None = None,
        actor: str | None = None,
        dl: SqliteDataLayer | None = None,
    ) -> str:
        """Build an owner's Invite the trigger would refuse; return its id.

        The CASE_MANAGER judges what arrives, not what the trigger allows,
        so a test of its refusals builds the Invite with the factory.
        """
        activity_id, _blob = TriggerActivityAdapter(
            dl or self.owner_dl
        ).invite_actor_to_case(
            invitee_id=invitee_id or self.invitee.id_,
            case_id=self.case.id_,
            actor=actor or self.owner.id_,
            to=[self.manager.id_],
            roles=roles,
            at=authored_at(),
        )
        return activity_id

    def deliver_to_manager(
        self, owner_invite_id: str, make_payload: Callable[..., Any]
    ) -> HandlerResult:
        """Process the owner's Invite on the CASE_MANAGER's inbox."""
        owner_invite = self.owner_dl.read(owner_invite_id)
        assert owner_invite is not None
        event = make_payload(owner_invite, receiving_actor_id=self.manager.id_)
        return run_in_act(
            InviteActorToCaseReceivedUseCase(
                self.manager_dl,
                event,
                trigger_activity=TriggerActivityAdapter(self.manager_dl),
                sync_port=SyncActivityAdapter(self.manager_dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

    def manager_invite(self) -> as_Invite:
        """The single stub Invite the CASE_MANAGER queued."""
        queued = [
            self.manager_dl.read(item)
            for item in self.manager_dl.outbox_list()
        ]
        invites = [q for q in queued if isinstance(q, as_Invite)]
        assert len(invites) == 1, f"expected one Invite, got {queued!r}"
        return invites[0]

    def invite(
        self,
        make_payload: Callable[..., Any],
        roles: Sequence[CVDRole] | None = (CVDRole.VENDOR,),
    ) -> tuple[Any, dict[str, Any]]:
        """Both halves; return the CASE_MANAGER's Invite and its wire form."""
        owner_invite = self.trigger(roles)
        result = self.deliver_to_manager(owner_invite["id"], make_payload)
        assert result.disposition.value == "applied", result
        invite = self.manager_invite()
        # The body the outbox relays is the sealed one (OX-07-001), so that is
        # the wire form a recipient sees.
        sealed = read_sealed_body(self.manager_dl, invite.id_)
        assert sealed is not None, "the CASE_MANAGER's Invite was not sealed"
        return invite, json.loads(sealed.body)


class TestSvcInviteActorToCaseUseCase:
    """The Case Owner's invite trigger (CM-17-007, CM-24-010, ADR-0199)."""

    @pytest.mark.spec("CM-17-017")
    @pytest.mark.spec("CM-17-007")
    def test_invite_sends_the_owners_own_invite_to_the_case_manager(
        self,
    ) -> None:
        """The owner's activity is its own Invite, to the CASE_MANAGER only.

        Its ``object`` is the case's previewed reference and its ``target``
        the invitee, the stub Invite's one wire shape (ADR-0199, ADR-0205),
        and it carries the roles.
        """
        harness = _OwnerDirectInvite()

        activity = harness.trigger(roles=[CVDRole.VENDOR])

        assert activity["type"] == "Invite"
        assert activity["actor"] == harness.owner.id_
        assert activity.get("to") == [harness.manager.id_]
        assert activity.get("roles") == ["vendor"]
        assert "suggestedRoles" not in activity
        assert activity["object"]["id"] == harness.case.id_
        assert activity["object"]["preview"]["type"] == "CasePreview"
        target = activity["target"]
        assert (target["id"] if isinstance(target, dict) else target) == (
            harness.invitee.id_
        )
        assert "attributedTo" not in activity
        assert "inReplyTo" not in activity
        assert "cc" not in activity

    @pytest.mark.spec("CM-17-020")
    @pytest.mark.spec("PCR-03-002")
    def test_the_owners_chosen_summary_rides_on_the_request(self) -> None:
        """The preview shows the summary the request names, and the owner's
        stored case is unchanged: its copy is a replica it does not write.

        The owner's copy holds no summary of its own, as a replica that was
        never seeded holds none: the Invite is built all the same.
        """
        harness = _OwnerDirectInvite()
        unseeded = harness.owner_dl.read_case(harness.case.id_)
        assert unseeded is not None
        harness.owner_dl.save(
            unseeded.model_copy(update={"stub_summary": None})
        )
        before = harness.owner_dl.read_case(harness.case.id_)
        assert before is not None
        assert before.stub_summary is None

        activity = harness.trigger(stub_summary="A flaw in a widget")

        assert activity["object"]["preview"]["summary"] == "A flaw in a widget"
        assert harness.owner_dl.read_case(harness.case.id_) == before

    @pytest.mark.spec("CM-17-020")
    def test_without_a_chosen_summary_the_preview_shows_the_cases(
        self,
    ) -> None:
        harness = _OwnerDirectInvite()

        activity = harness.trigger()

        assert activity["object"]["preview"]["summary"] == (
            "Security issue — details shared after acceptance"
        )

    @pytest.mark.spec("CM-17-007")
    def test_invite_sends_no_recommend_actor_offer(self) -> None:
        """A direct invite is not a suggestion: no Offer(Actor) is queued."""
        harness = _OwnerDirectInvite()

        harness.trigger()

        queued = [
            harness.owner_dl.read(i) for i in harness.owner_dl.outbox_list()
        ]
        assert len(queued) == 1
        assert isinstance(queued[0], as_Invite)

    @pytest.mark.spec("CM-24-004", "CLP-10-072")
    @pytest.mark.spec("CM-24-010")
    def test_invite_is_queued_in_the_owners_outbox_only(self) -> None:
        """The Invite leaves from the owner's outbox; nothing is queued as the
        CASE_MANAGER and nothing is committed by the owner."""
        harness = _OwnerDirectInvite()

        activity = harness.trigger()

        assert activity["id"] in harness.owner_dl.outbox_list()
        stored = harness.owner_dl.read(activity["id"])
        assert isinstance(stored, as_Invite)
        assert harness.manager_dl.outbox_list() == []
        assert (
            harness.owner_dl.clone_for_actor(harness.manager.id_).outbox_list()
            == []
        )
        assert harness.owner_dl.list_objects("CaseLedgerEntry") == []
        owner_case = cast(Any, harness.owner_dl.read(harness.case.id_))
        assert harness.invitee.id_ not in owner_case.actor_participant_index

    @pytest.mark.spec("CM-11-019")
    @pytest.mark.spec("CM-11-050")
    def test_invite_without_roles_is_refused_before_it_is_sent(self) -> None:
        harness = _OwnerDirectInvite()

        with pytest.raises(VultronValidationError, match="names no role"):
            harness.trigger(roles=None)

        assert harness.owner_dl.outbox_list() == []

    @pytest.mark.spec("CM-17-015")
    @pytest.mark.parametrize("who", ["owner", "manager"])
    def test_invite_of_the_owner_or_the_case_manager_is_refused(
        self, who: str
    ) -> None:
        harness = _OwnerDirectInvite()
        named = harness.owner if who == "owner" else harness.manager
        harness.invitee = named

        with pytest.raises(VultronValidationError, match="CM-17-015"):
            harness.trigger()

        assert harness.owner_dl.outbox_list() == []

    @pytest.mark.spec("CM-17-007")
    def test_invite_from_a_participant_that_is_not_the_owner_is_refused(
        self,
    ) -> None:
        harness = _OwnerDirectInvite()
        participant, participant_dl = _make_actor_dl("Participant")
        harness.owner_dl.create(participant)
        # The trigger's trees run as the participant, so they read the
        # participant's own store (ADR-0073), which knows the invitee and
        # holds its replica of the case.
        participant_dl.create(harness.invitee)
        participant_dl.create(harness.case)
        harness.owner = participant

        with pytest.raises(VultronValidationError, match="CASE_OWNER"):
            harness.trigger()

        assert harness.owner_dl.outbox_list() == []
        assert participant_dl.outbox_list() == []

    @pytest.mark.spec("CM-11-043")
    def test_invite_of_a_joined_participant_is_refused(self) -> None:
        harness = _OwnerDirectInvite()
        joined, _ = _make_actor_dl("Joined")
        harness.owner_dl.create(joined)
        record = make(
            as_CaseParticipant,
            attributed_to=joined.id_,
            context=harness.case.id_,
            case_roles=[CVDRole.VENDOR],
            joined=True,
        )
        harness.owner_dl.create(record)
        case = cast(Any, harness.owner_dl.read(harness.case.id_))
        case.actor_participant_index[joined.id_] = record.id_
        case.case_participants.append(record.id_)
        harness.owner_dl.save(case)
        harness.invitee = joined

        with pytest.raises(
            VultronInvalidStateTransitionError, match="has already joined"
        ):
            harness.trigger()

        assert harness.owner_dl.outbox_list() == []

    @pytest.mark.spec("CM-31-013")
    def test_invite_of_a_removed_participant_is_refused_before_it_is_sent(
        self,
    ) -> None:
        """Also for an Owner that is the CASE_MANAGER, which asks no one."""
        harness = _OwnerDirectInvite()
        _seat(
            harness.owner_dl,
            harness.case.id_,
            harness.invitee.id_,
            [CVDRole.VENDOR],
            joined=False,
            removal_activity="https://example.org/activities/remove-1",
        )

        with pytest.raises(
            VultronInvalidStateTransitionError, match="CM-31-013"
        ):
            harness.trigger()

        assert harness.owner_dl.outbox_list() == []

    @pytest.mark.spec("CM-24-004")
    def test_invite_uses_no_delegated_context(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The trigger never resolves a delegated CASE_MANAGER identity."""
        import vultron.core.use_cases._helpers as use_case_helpers
        import vultron.core.use_cases.triggers.actor.recommendation as actor_triggers

        def _forbidden(*_args: object, **_kwargs: object) -> Never:
            raise AssertionError("the owner must not emit as the CASE_MANAGER")

        # The trigger module no longer imports ``delegated_authorship`` at all
        # (ADR-0109); see test_offer_trigger_has_no_delegated_identity.
        assert not hasattr(actor_triggers, "delegated_authorship")
        monkeypatch.setattr(
            use_case_helpers, "_find_case_actor_id", _forbidden
        )
        harness = _OwnerDirectInvite()

        activity = harness.trigger()

        assert activity["actor"] == harness.owner.id_

    def test_invite_raises_when_no_case_manager(self) -> None:
        actor, dl = _make_actor_dl("Coordinator")
        invitee, _ = _make_actor_dl("Finder")
        dl.create(invitee)
        case = make(
            as_VulnerabilityCase,
            attributed_to=actor.id_,
            name="Test Case",
            content="Content",
        )
        dl.create(case)
        request = InviteActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            invitee_id=invitee.id_,
            roles=[CVDRole.VENDOR],
        )
        with pytest.raises(VultronValidationError):
            run_in_act(
                SvcInviteActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )
        assert dl.outbox_list() == []

    @pytest.mark.spec("AKM-05-001")
    @pytest.mark.spec("CM-17-007")
    def test_an_invite_a_guard_refuses_records_no_invitee(self) -> None:
        """The tree records the invitee only after its guards pass.

        An Invite from an actor that is not the Case Owner is refused
        (CM-17-007), so the invitee is not recorded as a peer it knows.
        """
        actor, dl = _make_actor_dl("Coordinator")
        missing_id = "https://example.org/actors/not-recorded"
        case = _make_case_with_case_manager(
            dl, CASE_OWNER_ID, _CASE_MANAGER_ID
        )
        request = InviteActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            invitee_id=missing_id,
            roles=[CVDRole.VENDOR],
        )

        with pytest.raises(VultronValidationError, match="CM-17-007"):
            run_in_act(
                SvcInviteActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

        assert dl.read(missing_id) is None
        assert dl.outbox_list() == []

    @pytest.mark.spec("AKM-05-001")
    def test_invite_proceeds_when_invitee_not_in_dl(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """An invitee is named by URI; a local record is not required.

        This asserted a 404 before. Holding a local record was never a protocol
        requirement — delivery derives the invitee's inbox from its URI alone,
        and under per-actor storage a peer's record lives in *its* store, not
        the inviter's (ADR-0073#peer-records-in-knowers-store).

        With the injectable ActorResolutionCallOutBundle seam (ADR-0025), the
        default DETERMINISTIC backend (AlwaysSucceed) logs at DEBUG rather than
        WARNING — the seam is wired, no gap to report (AKM-05-016).
        """
        actor, dl = _make_actor_dl("Coordinator")
        missing_id = "https://example.org/actors/nobody"
        case = _make_case_with_case_manager(dl, actor.id_, _CASE_MANAGER_ID)

        request = InviteActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            invitee_id=missing_id,
            roles=[CVDRole.VENDOR],
        )
        with caplog.at_level(logging.WARNING):
            result = run_in_act(
                SvcInviteActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

        assert activity_of(result)["type"] == "Invite"
        assert "actor resolution returned" not in caplog.text

    @pytest.mark.parametrize(
        ("bad_id", "refused_by_model"),
        [
            ("nobody", True),  # bare name, no scheme
            ("/actors/nobody", True),  # relative path
            ("https:///actors/nobody", False),  # scheme but no netloc
            ("ftp://example.org/actors/nobody", False),  # non-HTTP scheme
        ],
    )
    def test_invite_rejects_undeliverable_invitee_uri(
        self, bad_id: str, refused_by_model: bool
    ) -> None:
        """An unknown invitee is minted, but only from a deliverable URI.

        Absence is not grounds for refusal (see the test above), which leaves
        the id itself as the only thing that can be checked. It has to be an
        absolute http(s) URI because it *is* the address the invitation is
        POSTed to: a typo'd or relative id would otherwise become a case
        participant that no delivery attempt can ever reach, failing far away
        in the retry loop instead of here.

        Two layers refuse: an id that is not a URI at all never builds a
        request, because the request derives from the ``UriString``-typed body
        model (validate at the edge, ADR-0032); a URI-shaped id that is not
        deliverable is refused by the use case's tree, after its lookups and
        guards, so the inviter is the Case Owner of a case it holds.
        """
        actor, dl = _make_actor_dl("Coordinator")
        case = _make_case_with_case_manager(dl, actor.id_, _CASE_MANAGER_ID)

        if refused_by_model:
            with pytest.raises(ValidationError, match="must be a URI"):
                InviteActorToCaseTriggerRequest(
                    actor_id=actor.id_,
                    case_id=case.id_,
                    invitee_id=bad_id,
                    roles=[CVDRole.VENDOR],
                )
        else:
            request = InviteActorToCaseTriggerRequest(
                actor_id=actor.id_,
                case_id=case.id_,
                invitee_id=bad_id,
                roles=[CVDRole.VENDOR],
            )
            with pytest.raises(
                VultronValidationError, match="deliverable actor URI"
            ):
                run_in_act(
                    SvcInviteActorToCaseUseCase(
                        dl,
                        request,
                        trigger_activity=TriggerActivityAdapter(dl),
                        sync_port=SyncActivityAdapter(dl),
                        wire_render_port=As2WireRenderAdapter(),
                        clock=SystemClock(),
                    )
                )

        assert dl.read(bad_id) is None, (
            "a rejected invitee must not be recorded as a known actor"
        )

    def test_invite_raises_when_case_not_in_dl(self) -> None:
        actor, dl = _make_actor_dl("Coordinator")
        invitee, _ = _make_actor_dl("Finder")
        dl.create(invitee)
        # case NOT seeded

        missing_case_id = "https://example.org/cases/nope"
        request = InviteActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=missing_case_id,
            invitee_id=invitee.id_,
            roles=[CVDRole.VENDOR],
        )
        with pytest.raises(VultronNotFoundError):  # ruff-baseline #3353
            run_in_act(
                SvcInviteActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )


def _seat(
    dl: SqliteDataLayer,
    case_id: str,
    actor_id: str,
    roles: list[CVDRole],
    *,
    joined: bool,
    removal_activity: str | None = None,
) -> str:
    """Put *actor_id* on *case_id*'s roster in *dl*; return the record id."""
    record = make(
        as_CaseParticipant,
        attributed_to=actor_id,
        context=case_id,
        case_roles=roles,
        joined=joined,
        removal_activity=removal_activity,
    )
    dl.create(record)
    case = cast(Any, dl.read(case_id))
    case.actor_participant_index[actor_id] = record.id_
    case.case_participants.append(record.id_)
    dl.save(case)
    return record.id_


def _entries_for(dl: SqliteDataLayer, object_id: str) -> list[Any]:
    """The ledger entries *dl* holds whose subject is *object_id*."""
    from vultron.core.models.case_ledger_entry import CaseLedgerEntry

    return [
        e
        for e in dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry) and e.log_object_id == object_id
    ]


def _queued_invites(dl: SqliteDataLayer) -> list[Any]:
    queued = [dl.read(item) for item in dl.outbox_list()]
    return [q for q in queued if isinstance(q, as_Invite)]


class TestCaseManagerJudgesTheOwnersInvite:
    """The CASE_MANAGER admits or refuses the Case Owner's Invite (ADR-0199).

    Admitted, the Owner's Invite is one ledger entry and the CASE_MANAGER
    makes its own stub Invite from it (CM-17-006, PCR-08-007).  Refused, it
    is answered with the refusal notice and nothing is committed or sent
    (CLP-05-001, CLP-10-009).
    """

    def _assert_refused(
        self,
        harness: _OwnerDirectInvite,
        result: HandlerResult,
        invite_id: str,
        *,
        asserter: str,
        reason: str,
    ) -> None:
        from test.support.refusal_notice import assert_refusal_notice

        assert result.disposition.value == "refused", result
        assert _entries_for(harness.manager_dl, invite_id) == []
        assert _queued_invites(harness.manager_dl) == []
        assert_refusal_notice(
            harness.manager_dl,
            manager=harness.manager.id_,
            refused_id=invite_id,
            asserter=asserter,
            reason=reason,
            case_id=harness.case.id_,
        )

    @pytest.mark.spec("CM-17-006", "CM-24-002", "CM-24-020")
    @pytest.mark.spec("PCR-08-007")
    def test_an_admitted_invite_is_one_entry_then_the_stub_invite(
        self, make_payload: Callable[..., Any]
    ) -> None:
        harness = _OwnerDirectInvite()

        stub, wire = harness.invite(make_payload, roles=[CVDRole.VENDOR])
        owner_invite_id = stub.in_reply_to

        assert len(_entries_for(harness.manager_dl, owner_invite_id)) == 1
        assert len(_entries_for(harness.manager_dl, stub.id_)) == 1
        assert wire["actor"] == harness.manager.id_
        assert wire["to"] == [harness.invitee.id_]
        assert wire["object"]["id"] == harness.case.id_
        assert wire["roles"] == ["vendor"]
        assert wire["attributedTo"] == harness.owner.id_
        assert wire["inReplyTo"] == owner_invite_id
        owner_invite = harness.owner_dl.read(owner_invite_id)
        assert isinstance(owner_invite, as_Invite)
        assert owner_invite.actor == harness.owner.id_

    @pytest.mark.spec("PCR-08-007")
    def test_the_invitees_accept_names_the_case_managers_invite(
        self, make_payload: Callable[..., Any]
    ) -> None:
        from vultron.core.use_cases.received.actor.invite import (
            AcceptInviteActorToCaseReceivedUseCase,
        )
        from vultron.wire.as2.factories import (
            rm_accept_invite_to_case_activity,
        )

        harness = _OwnerDirectInvite()
        stub, _wire = harness.invite(make_payload)
        accept = rm_accept_invite_to_case_activity(
            stub,
            actor=harness.invitee.id_,
            to=[harness.manager.id_],
            at=authored_at(),
        )

        result = run_in_act(
            AcceptInviteActorToCaseReceivedUseCase(
                harness.manager_dl,
                make_payload(accept, receiving_actor_id=harness.manager.id_),
                sync_port=MagicMock(),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(harness.manager_dl),
            )
        )

        accepted = accept.object_
        assert accepted is not None
        assert not isinstance(accepted, str)
        assert accepted.id_ == stub.id_
        assert result.disposition.value == "applied", result

    @pytest.mark.spec("CM-17-007", "HP-01-006")
    def test_an_invite_from_a_participant_that_is_not_the_owner_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        harness = _OwnerDirectInvite()
        # The participant sends from its own store, which holds the case.
        other, other_dl = _make_actor_dl("Participant")
        other_dl.create(harness.invitee)
        other_dl.create(harness.manager)
        for obj_id in (
            harness.case.id_,
            *(
                p if isinstance(p, str) else p.id_
                for p in harness.case.case_participants
            ),
        ):
            other_dl.create(cast(Any, harness.owner_dl.read(obj_id)))
        for dl in (harness.manager_dl, other_dl):
            _seat(
                dl,
                harness.case.id_,
                other.id_,
                [CVDRole.VENDOR],
                joined=True,
            )
        invite_id = harness.owner_invite(
            roles=["vendor"], actor=other.id_, dl=other_dl
        )
        invite = other_dl.read(invite_id)
        assert invite is not None

        result = run_in_act(
            InviteActorToCaseReceivedUseCase(
                harness.manager_dl,
                make_payload(invite, receiving_actor_id=harness.manager.id_),
                trigger_activity=TriggerActivityAdapter(harness.manager_dl),
                sync_port=SyncActivityAdapter(harness.manager_dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        self._assert_refused(
            harness, result, invite_id, asserter=other.id_, reason="CASE_OWNER"
        )

    @pytest.mark.spec("CM-17-026", "CLP-05-006", "HP-01-006")
    def test_an_invite_from_an_actor_off_the_roster_is_refused_silently(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The sender guard refuses a sender the case does not list, and the
        CASE_MANAGER does not answer it: a notice would tell it the case
        exists (CLP-05-006)."""
        harness = _OwnerDirectInvite()
        # The stranger builds its Invite from a store that holds the case,
        # but the CASE_MANAGER's roster does not list it.
        stranger, stranger_dl = _make_actor_dl("Stranger")
        stranger_dl.create(harness.invitee)
        stranger_dl.create(harness.manager)
        for obj_id in (
            harness.case.id_,
            *(
                p if isinstance(p, str) else p.id_
                for p in harness.case.case_participants
            ),
        ):
            stranger_dl.create(cast(Any, harness.owner_dl.read(obj_id)))
        invite_id = harness.owner_invite(
            roles=["vendor"], actor=stranger.id_, dl=stranger_dl
        )
        invite = stranger_dl.read(invite_id)
        assert invite is not None

        result = run_in_act(
            InviteActorToCaseReceivedUseCase(
                harness.manager_dl,
                make_payload(invite, receiving_actor_id=harness.manager.id_),
                trigger_activity=TriggerActivityAdapter(harness.manager_dl),
                sync_port=SyncActivityAdapter(harness.manager_dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition.value == "refused", result
        assert _entries_for(harness.manager_dl, invite_id) == []
        assert harness.manager_dl.outbox_list() == []

    @pytest.mark.spec("CM-17-015")
    @pytest.mark.parametrize("who", ["manager", "owner"])
    def test_an_invite_naming_the_manager_or_the_owner_is_refused(
        self, make_payload: Callable[..., Any], who: str
    ) -> None:
        harness = _OwnerDirectInvite()
        named = harness.manager if who == "manager" else harness.owner
        invite_id = harness.owner_invite(
            roles=["vendor"], invitee_id=named.id_
        )

        result = harness.deliver_to_manager(invite_id, make_payload)

        self._assert_refused(
            harness,
            result,
            invite_id,
            asserter=harness.owner.id_,
            reason="CM-17-015",
        )

    @pytest.mark.spec("CM-11-043")
    def test_an_invite_of_a_joined_participant_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        harness = _OwnerDirectInvite()
        _seat(
            harness.manager_dl,
            harness.case.id_,
            harness.invitee.id_,
            [CVDRole.VENDOR],
            joined=True,
        )
        invite_id = harness.owner_invite(roles=["vendor"])

        result = harness.deliver_to_manager(invite_id, make_payload)

        self._assert_refused(
            harness,
            result,
            invite_id,
            asserter=harness.owner.id_,
            reason="has already joined",
        )

    @pytest.mark.spec("CM-31-013")
    def test_an_invite_of_a_removed_participant_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Only the Owner's Add(<Actor>) reinstates it (CM-31-011)."""
        harness = _OwnerDirectInvite()
        _seat(
            harness.manager_dl,
            harness.case.id_,
            harness.invitee.id_,
            [CVDRole.VENDOR],
            joined=False,
            removal_activity="https://example.org/activities/remove-1",
        )
        invite_id = harness.owner_invite(roles=["vendor"])

        result = harness.deliver_to_manager(invite_id, make_payload)

        self._assert_refused(
            harness,
            result,
            invite_id,
            asserter=harness.owner.id_,
            reason="CM-31-013",
        )

    @pytest.mark.spec("CM-20-008")
    def test_an_invite_offering_an_authority_role_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        harness = _OwnerDirectInvite()
        invite_id = harness.owner_invite(roles=["case_owner"])

        result = harness.deliver_to_manager(invite_id, make_payload)

        self._assert_refused(
            harness,
            result,
            invite_id,
            asserter=harness.owner.id_,
            reason="CM-20-008",
        )

    @pytest.mark.spec("CM-11-015", "CM-11-042", "CM-11-044")
    def test_a_second_invite_of_an_unanswered_invitee_replaces_its_stub(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The re-invite names the stub it supersedes and seats no new record.

        Its ``attributedTo`` still names the Owner, whose Invite is the
        request it carries out (CM-24-002); the ``inReplyTo`` is the earlier
        stub, as for every replacement (CM-11-044).
        """
        harness = _OwnerDirectInvite()
        first, _ = harness.invite(make_payload)
        record_before = cast(
            Any, harness.manager_dl.read(harness.case.id_)
        ).actor_participant_index[harness.invitee.id_]

        second_owner_invite = harness.trigger()
        result = harness.deliver_to_manager(
            second_owner_invite["id"], make_payload
        )

        assert result.disposition.value == "applied", result
        stubs = _queued_invites(harness.manager_dl)
        replacement = next(s for s in stubs if s.id_ != first.id_)
        sealed = read_sealed_body(harness.manager_dl, replacement.id_)
        assert sealed is not None
        wire = json.loads(sealed.body)
        assert wire["inReplyTo"] == first.id_
        assert wire["attributedTo"] == harness.owner.id_
        assert (
            len(_entries_for(harness.manager_dl, second_owner_invite["id"]))
            == 1
        )
        case = cast(Any, harness.manager_dl.read(harness.case.id_))
        assert case.actor_participant_index[harness.invitee.id_] == (
            record_before
        )

    @pytest.mark.spec("CM-17-007")
    def test_the_owners_recommend_actor_offer_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """AC-5: the Owner's decision has one wire form, its Invite."""
        from vultron.core.use_cases.received.actor.suggest import (
            OfferActorToCaseReceivedUseCase,
        )

        harness = _OwnerDirectInvite()
        offer_id, _blob = TriggerActivityAdapter(
            harness.owner_dl
        ).suggest_actor_to_case(
            recommended_id=harness.invitee.id_,
            case_id=harness.case.id_,
            actor=harness.owner.id_,
            to=[harness.manager.id_],
            roles=["vendor"],
            at=authored_at(),
        )
        offer = harness.owner_dl.read(offer_id)
        assert offer is not None

        result = run_in_act(
            OfferActorToCaseReceivedUseCase(
                harness.manager_dl,
                make_payload(offer, receiving_actor_id=harness.manager.id_),
                trigger_activity=TriggerActivityAdapter(harness.manager_dl),
                sync_port=SyncActivityAdapter(harness.manager_dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        self._assert_refused(
            harness,
            result,
            offer_id,
            asserter=harness.owner.id_,
            reason="CM-17-007",
        )


class TestOwnerHoldingTheCaseManagerRoleInvitesDirectly:
    """An Owner that is the CASE_MANAGER sends the stub Invite itself (AC-4)."""

    @staticmethod
    def _owner_manager() -> tuple[
        SqliteDataLayer, as_Service, as_Service, str
    ]:
        owner, dl = _make_actor_dl("OwnerManager")
        invitee, _ = _make_actor_dl("Invitee")
        dl.create(invitee)
        case = _make_case_with_case_manager(dl, owner.id_, owner.id_)
        record = cast(Any, dl.read(case.actor_participant_index[owner.id_]))
        record.case_roles = [CVDRole.CASE_OWNER, CVDRole.CASE_MANAGER]
        dl.save(record)
        return dl, owner, invitee, case.id_

    @staticmethod
    def _invite(
        roles: list[CVDRole], actor_config: ActorConfig | None = None
    ) -> tuple[dict[str, Any], SqliteDataLayer, as_Service, as_Service]:
        cls = TestOwnerHoldingTheCaseManagerRoleInvitesDirectly
        dl, owner, invitee, case_id = cls._owner_manager()
        return (
            cls._run(dl, owner, invitee, case_id, roles, actor_config),
            dl,
            owner,
            invitee,
        )

    @staticmethod
    def _run(
        dl: SqliteDataLayer,
        owner: as_Service,
        invitee: as_Service,
        case_id: str,
        roles: list[CVDRole],
        actor_config: ActorConfig | None = None,
        stub_summary: str | None = None,
    ) -> dict[str, Any]:
        result = run_in_act(
            SvcInviteActorToCaseUseCase(
                dl,
                InviteActorToCaseTriggerRequest(
                    actor_id=owner.id_,
                    case_id=case_id,
                    invitee_id=invitee.id_,
                    roles=roles,
                    stub_summary=stub_summary,
                ),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                actor_config=actor_config,
                clock=SystemClock(),
            )
        )
        return activity_of(result)

    @pytest.mark.spec("CM-17-017", "CM-17-010")
    def test_its_stub_shows_the_cases_summary_not_the_requests(
        self,
    ) -> None:
        """Its stub Invite is built from its own case, whose summary it sets
        with set-stub-summary, so its arm does not read a summary the request
        names: the preview shows the case's, and the case is unchanged."""
        dl, owner, invitee, case_id = self._owner_manager()
        before = dl.read_case(case_id)
        assert before is not None
        assert before.stub_summary is not None
        assert before.stub_summary != "A flaw in a widget"

        activity = self._run(
            dl,
            owner,
            invitee,
            case_id,
            [CVDRole.VENDOR],
            stub_summary="A flaw in a widget",
        )

        assert activity["object"]["preview"]["summary"] == (
            before.stub_summary
        )
        after = dl.read_case(case_id)
        assert after is not None
        assert after.stub_summary == before.stub_summary

    @pytest.mark.spec("CM-11-014", "CM-28-012")
    def test_the_stub_takes_the_owners_configured_rsvp_window(self) -> None:
        from vultron.config.actor import ActorConfig

        window = timedelta(days=2)
        config = ActorConfig(
            min_rsvp_window=timedelta(hours=1), default_rsvp_window=window
        )

        activity, _dl, _owner, _invitee = self._invite(
            [CVDRole.VENDOR], actor_config=config
        )

        published = datetime.fromisoformat(activity["published"])
        assert (
            datetime.fromisoformat(activity["endTime"]) - published == window
        )

    @pytest.mark.spec("CM-11-015", "CM-11-042")
    def test_a_reinvite_replaces_the_stub_on_the_same_record(self) -> None:
        first, dl, owner, invitee = self._invite([CVDRole.VENDOR])
        case_id = first["object"]["id"]
        record = cast(Any, dl.read(case_id)).actor_participant_index[
            invitee.id_
        ]

        second = self._run(dl, owner, invitee, case_id, [CVDRole.VENDOR])

        assert second["id"] != first["id"]
        assert second["inReplyTo"] == first["id"]
        assert "attributedTo" not in second
        case = cast(Any, dl.read(case_id))
        assert case.actor_participant_index[invitee.id_] == record

    @pytest.mark.spec("CM-24-021", "CM-17-006", "CM-11-006")
    def test_the_stub_goes_straight_to_the_invitee_and_is_its_own(
        self,
    ) -> None:
        activity, dl, owner, invitee = self._invite([CVDRole.VENDOR])

        assert activity["type"] == "Invite"
        assert activity["actor"] == owner.id_
        assert activity["to"] == [invitee.id_]
        assert activity["roles"] == ["vendor"]
        assert "attributedTo" not in activity
        assert "inReplyTo" not in activity
        assert [i.id_ for i in _queued_invites(dl)] == [activity["id"]]
        assert len(_entries_for(dl, activity["id"])) == 1
        invite_entries = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if getattr(e, "semantic_type", None) == "invite_actor_to_case"
        ]
        assert len(invite_entries) == 1
        case = cast(Any, dl.read(activity["object"]["id"]))
        assert invitee.id_ in case.actor_participant_index

    @pytest.mark.spec("RF-08-005")
    def test_the_seating_follows_the_committed_stub(self) -> None:
        """The stub is the CASE_MANAGER's own act, declared as the cause once
        its entry commits, so the seating's ``Add`` names it in
        ``inReplyTo``."""
        activity, dl, _, invitee = self._invite([CVDRole.VENDOR])
        case = cast(Any, dl.read(activity["object"]["id"]))
        record_id = case.actor_participant_index[invitee.id_]

        (seating,) = [
            e
            for e in _entries_for(dl, record_id)
            if e.semantic_type == "add_case_participant_to_case"
        ]

        assert seating.payload_snapshot["inReplyTo"] == activity["id"]


class TestInviteRolesAndEmbargoEnrichment:
    """Roles and embargo enrichment on the CASE_MANAGER's Invite (CM-17-002/003).

    The owner's Invite carries the roles; the CASE_MANAGER's stub carries them
    on, and enriches its case stub from the CASE_MANAGER's own replica.
    """

    def setup_method(self) -> None:
        import py_trees

        py_trees.blackboard.Blackboard.enable_activity_stream()

    def teardown_method(self) -> None:
        import py_trees

        py_trees.blackboard.Blackboard.clear()
        py_trees.blackboard.Blackboard.disable_activity_stream()

    def test_roles_field_accepted_in_request(self) -> None:
        """InviteActorToCaseTriggerRequest accepts an optional roles field."""
        request = InviteActorToCaseTriggerRequest(
            actor_id="https://example.org/actors/owner",
            case_id="https://example.org/cases/c1",
            invitee_id="https://example.org/actors/invitee",
            roles=[CVDRole.VENDOR],
        )
        assert request.roles == [CVDRole.VENDOR]

    @pytest.mark.spec("CM-17-003")
    def test_roles_carried_to_the_case_managers_invite(
        self, make_payload: Callable[..., Any]
    ) -> None:
        harness = _OwnerDirectInvite()

        invite, wire = harness.invite(make_payload, roles=[CVDRole.VENDOR])

        assert invite.roles == ["vendor"]
        assert wire["roles"] == ["vendor"]

    @pytest.mark.spec("CM-11-048")
    @pytest.mark.spec("CM-11-019")
    def test_no_roles_requested_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """CM-11-048: an owner's Invite with no roles is refused, not defaulted."""
        harness = _OwnerDirectInvite()
        owner_invite_id = harness.owner_invite(roles=None)

        result = harness.deliver_to_manager(owner_invite_id, make_payload)

        assert result.disposition.value == "refused", result
        assert result.reason is not None
        assert "no role" in result.reason

    @pytest.mark.spec("CM-17-007")
    @pytest.mark.spec("PCR-07-008")
    def test_invite_is_the_case_managers_attributed_to_the_owner(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The Invite the owner asks for goes out under the CASE_MANAGER's id.

        This is PCR-07-008's first half: ``actor`` is the CASE_MANAGER and
        ``attributedTo`` the owner that asked, and the harness keeps those two
        as distinct actors, so the wire form is read rather than the argument
        the factory was handed.
        """
        harness = _OwnerDirectInvite()

        _invite, wire = harness.invite(make_payload, roles=[CVDRole.VENDOR])

        assert harness.manager.id_ != harness.owner.id_
        assert wire["actor"] == harness.manager.id_
        assert wire.get("attributedTo") == harness.owner.id_
        assert wire.get("to") == [harness.invitee.id_]
        assert "cc" not in wire

    @pytest.mark.spec("CM-17-013")
    @pytest.mark.spec("CM-17-002")
    def test_active_embargo_enriches_case_stub(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The Invite stub carries the in-force embargo, its end included,
        and the current status with ``emState=ACTIVE``."""
        harness = _OwnerDirectInvite(with_active_embargo=True)

        _invite, wire = harness.invite(make_payload, roles=[CVDRole.VENDOR])

        preview = wire_preview(wire)
        embargo = in_force_embargo(preview)
        assert embargo is not None
        assert "endTime" in embargo
        assert current_em_state(preview) == EM.ACTIVE.value

    @pytest.mark.spec("CM-17-013")
    @pytest.mark.spec("CM-17-002")
    def test_revise_stub_carries_the_embargo_in_force(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """In EM REVISE the stub carries the prior embargo and emState=REVISE.

        The prior embargo stays in force while the revision is open
        (EP-05-002), and accepting the stub signs it (CM-11-001), so the
        invitee must see its terms; the revision is relayed after joining
        (EP-09-011).
        """
        harness = _OwnerDirectInvite(with_open_revision=True)

        _invite, wire = harness.invite(make_payload, roles=[CVDRole.VENDOR])

        preview = wire_preview(wire)
        embargo = in_force_embargo(preview)
        assert embargo is not None
        assert embargo.get("id") == harness.embargo_id
        assert current_em_state(preview) == EM.REVISE.value

    @pytest.mark.spec("CM-17-002")
    def test_no_embargo_fields_when_not_active(
        self, make_payload: Callable[..., Any]
    ) -> None:
        harness = _OwnerDirectInvite()

        _invite, wire = harness.invite(make_payload, roles=[CVDRole.VENDOR])

        preview = wire_preview(wire)
        assert in_force_embargo(preview) is None
        assert current_em_state(preview) == EM.NONE.value


class TestRolesThreadingIntegration:
    """The full roles-threading round trip (CM-17-003/004, Issue-1405).

    The owner's request roles → the owner's Invite → the CASE_MANAGER's stub →
    Accept(Invite) on the CASE_MANAGER → CaseParticipant.case_roles.
    """

    def setup_method(self) -> None:
        import py_trees

        py_trees.blackboard.Blackboard.enable_activity_stream()

    def teardown_method(self) -> None:
        import py_trees

        py_trees.blackboard.Blackboard.clear()
        py_trees.blackboard.Blackboard.disable_activity_stream()

    def _run_round_trip(
        self, roles: list[CVDRole], make_payload: Callable[..., Any]
    ) -> CaseParticipant:
        """Run the owner's invite, then Accept(Invite); return the
        CaseParticipant the CASE_MANAGER created."""

        from vultron.core.use_cases.received.actor.invite import (
            AcceptInviteActorToCaseReceivedUseCase,
        )
        from vultron.wire.as2.factories import (
            rm_accept_invite_to_case_activity,
        )

        harness = _OwnerDirectInvite()
        invite, _wire = harness.invite(make_payload, roles=roles)

        accept = rm_accept_invite_to_case_activity(
            invite, actor=harness.invitee.id_, at=authored_at()
        )
        event = make_payload(accept, receiving_actor_id=harness.manager.id_)
        run_in_act(
            AcceptInviteActorToCaseReceivedUseCase(
                harness.manager_dl,
                event,
                sync_port=MagicMock(),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(harness.manager_dl),
            )
        )

        updated_case = cast(Any, harness.manager_dl.read(harness.case.id_))
        participant_id = updated_case.actor_participant_index.get(
            harness.invitee.id_
        )
        assert participant_id is not None, (
            "invitee must be registered after Accept"
        )
        participant = cast(Any, harness.manager_dl.read(participant_id))
        assert participant is not None
        return participant

    @pytest.mark.spec("CM-17-004")
    def test_roles_vendor_reaches_participant_case_roles(
        self, make_payload: Callable[..., Any]
    ) -> None:
        participant = self._run_round_trip(
            roles=[CVDRole.VENDOR], make_payload=make_payload
        )
        assert CVDRole.VENDOR in participant.case_roles

    @pytest.mark.spec("CM-11-050")
    @pytest.mark.spec("CM-11-048")
    @pytest.mark.spec("CM-11-019")
    def test_no_roles_is_refused_not_defaulted(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """CM-11-048, CM-11-050: no roles → CASE_MANAGER refuses, no VENDOR default.

        The CASE_MANAGER must not substitute VENDOR when the owner names no
        roles: no stub Invite goes out and no participant is seated.
        """
        harness = _OwnerDirectInvite()
        owner_invite_id = harness.owner_invite(roles=None)

        result = harness.deliver_to_manager(owner_invite_id, make_payload)

        assert result.disposition.value == "refused", result
        queued = [
            harness.manager_dl.read(item)
            for item in harness.manager_dl.outbox_list()
        ]
        assert not [q for q in queued if isinstance(q, as_Invite)], (
            "CASE_MANAGER must not emit an Invite when no roles are given"
        )
        case = cast(Any, harness.manager_dl.read(harness.case.id_))
        assert harness.invitee.id_ not in case.actor_participant_index


class TestInviteRetrySendsOnce:
    """A retried invite sends its Invite once and records it once (OX-06-002).

    ADR-0119 records a sent act after it reaches the outbox, in the same act,
    so a send whose commit failed leaves nothing queued (OX-03-002).  The
    CASE_MANAGER derives the stub's id from the owner's Invite, so the retry
    rebuilds the same Invite, and the outbox queues it once.
    """

    @staticmethod
    def _invite_entries(harness: _OwnerDirectInvite) -> list[Any]:
        from vultron.core.models.case_ledger_entry import CaseLedgerEntry

        # The CASE_MANAGER's own stub Invites, not the owner's Invite it
        # admitted under the same semantic type.
        return [
            e
            for e in harness.manager_dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
            and e.semantic_type == "invite_actor_to_case"
            and e.payload_snapshot.get("actor") == harness.manager.id_
        ]

    @staticmethod
    def _queued_invites(harness: _OwnerDirectInvite) -> list[str]:
        return [
            item
            for item in harness.manager_dl.outbox_list()
            if isinstance(harness.manager_dl.read(item), as_Invite)
        ]

    @pytest.mark.spec("OX-06-002")
    def test_a_retry_after_an_uncommitted_send_queues_and_commits_once(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The owner's invite trigger, then its Invite processed twice.

        The stub Invite is the CASE_MANAGER's to send (CM-17-007), so the
        retried step is the CASE_MANAGER's tree for the owner's Invite.
        """
        from test.support.ledger import fail_commits

        harness = _OwnerDirectInvite()
        offer = harness.trigger(roles=[CVDRole.VENDOR])

        # The first attempt builds, seals and queues the stub Invite, but its
        # commit fails.  The stub is one act with the owner's Invite's own
        # entry, so the act keeps neither (CLP-07-015).
        with pytest.MonkeyPatch.context() as mp:
            failed = fail_commits(
                mp,
                when=lambda kw: (
                    kw["semantic_type"] == "invite_actor_to_case"
                    and kw["object_id"] != offer["id"]
                ),
            )
            # The Invite is queued, so the failed commit escapes rather than
            # failing the tree into another arm (BT-14-001).
            with pytest.raises(
                VultronBTInternalError, match="ForcedCommitFailure"
            ):
                harness.deliver_to_manager(offer["id"], make_payload)
        assert len(failed) == 1, "the first attempt never built the Invite"
        invite_id = failed[0]
        assert self._invite_entries(harness) == []
        assert self._queued_invites(harness) == []

        # The inbox routes the retry as the copy intake archived
        # (IE-10-001), not as the resent body.
        retry = route_archived_redelivery(
            harness.manager_dl,
            offer["id"],
            receiving_actor_id=harness.manager.id_,
        )

        assert retry.disposition.value == "applied", retry
        assert self._queued_invites(harness) == [invite_id]
        entries = self._invite_entries(harness)
        assert [e.payload_snapshot.get("id") for e in entries] == [invite_id]

    @pytest.mark.spec("OX-06-002")
    def test_the_invite_id_is_derived_from_the_owners_offer(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The id the retry relies on: one per owner's Invite, not per attempt."""
        from vultron.core.behaviors.case.nodes.invite_actor_emit import (
            INVITE_ID_KIND,
        )
        from vultron.core.models.activity_ids import derived_activity_id

        harness = _OwnerDirectInvite()
        offer = harness.trigger(roles=[CVDRole.VENDOR])
        result = harness.deliver_to_manager(offer["id"], make_payload)
        assert result.disposition.value == "applied", result

        assert harness.manager_invite().id_ == derived_activity_id(
            INVITE_ID_KIND, harness.manager.id_, harness.case.id_, offer["id"]
        )


class TestStubInviteIsRecordedAfterItIsSent:
    """A stub Invite reaches the outbox before the entry recording it (AC-5).

    A ledger entry records a completed act, and a send is complete once the
    activity is in the sender's outbox (ADR-0119).  The invitee's inert
    participant record is a consequence of the Invite with no send of its
    own, so its entry follows the Invite's at once (CLP-07-021).
    """

    @pytest.mark.spec("SYNC-09-002")
    @pytest.mark.spec("SBT-04-005")
    @pytest.mark.spec("CM-17-006")
    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("OX-14-002")
    def test_invite_queued_then_its_entry_then_the_participant_entry(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from test.support.ledger import record_sends_and_commits

        harness = _OwnerDirectInvite()
        offer = harness.trigger(roles=[CVDRole.VENDOR])
        events = record_sends_and_commits(monkeypatch, harness.manager.id_)

        result = harness.deliver_to_manager(offer["id"], make_payload)

        assert result.disposition.value == "applied", result
        invite_id = harness.manager_invite().id_
        steps = [
            step
            for step in events
            if step == ("queued", invite_id)
            or step[0]
            in ("invite_actor_to_case", "add_case_participant_to_case")
        ]
        # The owner's Invite is committed first, as the act it is (AC-3);
        # then the stub Invite is queued, committed, and the invitee seated.
        assert steps == [
            ("invite_actor_to_case", offer["id"]),
            ("queued", invite_id),
            ("invite_actor_to_case", invite_id),
            steps[3],
        ]
        assert steps[3][0] == "add_case_participant_to_case"
        # Committed with the Invite still pending: the commit waited for the
        # outbox write, not for delivery (OX-14-002).
        assert invite_id in harness.manager_dl.outbox_list()


class TestSvcSuggestActorToCaseUseCase:
    """Tests for the suggest-actor-to-case trigger use case."""

    def test_suggest_creates_activity(self) -> None:
        actor, dl = _make_actor_dl("Coordinator")
        case_actor, _ = _make_actor_dl("Case Actor")
        suggested, _ = _make_actor_dl("Vendor")
        dl.create(case_actor)
        dl.create(suggested)
        # The suggester is not the Case Owner: the owner invites (CM-17-007).
        case = _make_case_with_case_manager(dl, CASE_OWNER_ID, case_actor.id_)

        request = SuggestActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            suggested_actor_id=suggested.id_,
        )
        result = run_in_act(
            SvcSuggestActorToCaseUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        assert result.activity is not None
        assert activity_of(result)["actor"] == actor.id_
        assert activity_of(result).get("to") == [case_actor.id_]

    def test_suggest_proceeds_when_suggested_actor_missing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A recommended actor is named by URI; a local record is not required.

        This asserted a 404 before, for the same reason the invite path did, and
        it was wrong for the same reason: the whole point of a recommendation is
        to name an actor the case does not have yet, and under per-actor storage
        that actor's record lives in *its* store (ADR-0073#peer-records-in-knowers-store). The old
        behaviour refused every genuinely remote candidate — in the rcvcv demo,
        ``suggest-actor-to-case`` answered ``404 Actor '…/vendor-deployer' not
        found`` for a vendor that was running and reachable in another container
        (#2548).

        With the injectable ActorResolutionCallOutBundle seam (ADR-0025), the
        default DETERMINISTIC backend (AlwaysSucceed) logs at DEBUG, not WARNING.
        """
        actor, dl = _make_actor_dl("Coordinator")
        case_actor, _ = _make_actor_dl("Case Actor")
        dl.create(case_actor)
        # The suggester is not the Case Owner: the owner invites (CM-17-007).
        case = _make_case_with_case_manager(dl, CASE_OWNER_ID, case_actor.id_)

        missing_id = "https://example.org/actors/ghost"
        request = SuggestActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            suggested_actor_id=missing_id,
        )
        with caplog.at_level(logging.WARNING):
            result = run_in_act(
                SvcSuggestActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

        assert result is not None
        # No WARNING with the default DETERMINISTIC bundle (AlwaysSucceed)
        assert "actor resolution returned" not in caplog.text

    @pytest.mark.spec("BTND-03-021")
    def test_a_record_an_earlier_writer_left_is_never_stored(self) -> None:
        """The trigger clears ``resolved_actor`` for its run, so a *yes* with
        no record keeps the minimal peer, not a record another writer left
        on the blackboard."""
        from vultron.core.behaviors.call_out.answer import CallOutAnswer
        from vultron.core.behaviors.call_out.bundles.actor_resolution import (
            ActorResolutionCallOutBundle,
        )

        class _YesWithoutRecord(CallOutBackend):
            def answer(self) -> CallOutAnswer:
                return CallOutAnswer.yes()

        actor, dl = _make_actor_dl("Coordinator")
        case_actor, _ = _make_actor_dl("Case Actor")
        dl.create(case_actor)
        case = _make_case_with_case_manager(dl, CASE_OWNER_ID, case_actor.id_)
        ghost = "https://example.org/actors/ghost"
        stale = py_trees.blackboard.Client(name="stale-writer")
        stale.register_key(RESOLVED_ACTOR_KEY, py_trees.common.Access.WRITE)
        # A well-typed record of the peer itself: only the clear keeps it
        # out of the store, not the wrong-type check (BTND-03-021).
        stale.set(
            RESOLVED_ACTOR_KEY,
            make(CoreActor, id_=ghost, name="Stale"),
        )
        try:
            run_in_act(
                SvcSuggestActorToCaseUseCase(
                    dl,
                    SuggestActorToCaseTriggerRequest(
                        actor_id=actor.id_,
                        case_id=case.id_,
                        suggested_actor_id=ghost,
                    ),
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    call_out=ActorResolutionCallOutBundle(
                        resolve_actor_factory=_YesWithoutRecord
                    ),
                    clock=SystemClock(),
                )
            )
        finally:
            stale.unregister_key(RESOLVED_ACTOR_KEY, clear=True)

        recorded = dl.read(ghost)
        assert recorded is not None
        assert getattr(recorded, "name", None) != "Stale"

    @pytest.mark.parametrize(
        ("bad_id", "refused_by_model"),
        [
            ("ghost", True),
            ("/actors/ghost", True),
            ("https:///actors/ghost", False),
        ],
    )
    def test_suggest_rejects_undeliverable_actor_uri(
        self, bad_id: str, refused_by_model: bool
    ) -> None:
        """The id is the address the eventual invitation is POSTed to.

        A non-URI id is refused by the ``UriString``-typed body model the
        request derives from (ADR-0032); a URI-shaped but undeliverable one by
        the use case.
        """
        actor, dl = _make_actor_dl("Coordinator")
        case_actor, _ = _make_actor_dl("Case Actor")
        dl.create(case_actor)
        # The suggester is not the Case Owner: the owner invites (CM-17-007).
        case = _make_case_with_case_manager(dl, CASE_OWNER_ID, case_actor.id_)

        if refused_by_model:
            with pytest.raises(ValidationError, match="must be a URI"):
                SuggestActorToCaseTriggerRequest(
                    actor_id=actor.id_,
                    case_id=case.id_,
                    suggested_actor_id=bad_id,
                )
        else:
            request = SuggestActorToCaseTriggerRequest(
                actor_id=actor.id_,
                case_id=case.id_,
                suggested_actor_id=bad_id,
            )
            with pytest.raises(
                VultronValidationError, match="deliverable actor URI"
            ):
                run_in_act(
                    SvcSuggestActorToCaseUseCase(
                        dl,
                        request,
                        trigger_activity=TriggerActivityAdapter(dl),
                        sync_port=SyncActivityAdapter(dl),
                        wire_render_port=As2WireRenderAdapter(),
                        clock=SystemClock(),
                    )
                )

        assert dl.read(bad_id) is None, (
            "a rejected candidate must not be recorded as a known actor"
        )

    @pytest.mark.spec("AKM-05-001")
    @pytest.mark.spec("BT-25-009")
    def test_a_suggestion_for_a_case_not_held_records_no_peer(
        self,
    ) -> None:
        """The tree records the named actor only after its lookups pass.

        A suggestion for a case this store does not hold is refused by the
        case lookup, so the named actor is not recorded.
        """
        actor, dl = _make_actor_dl("Coordinator")
        named = "https://example.org/actors/named-peer"
        missing_case = "https://example.org/cases/not-held"
        request = SuggestActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=missing_case,
            suggested_actor_id=named,
        )

        with pytest.raises(VultronNotFoundError, match="not-held"):
            run_in_act(
                SvcSuggestActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

        assert dl.read(named) is None
        assert dl.outbox_list() == []

    @pytest.mark.spec("CM-17-007")
    def test_suggest_by_the_case_owner_is_refused_before_it_is_sent(
        self,
    ) -> None:
        """The Owner decides with its own Invite, so it suggests no one."""
        actor, dl = _make_actor_dl("Coordinator")
        case_actor, _ = _make_actor_dl("Case Actor")
        suggested, _ = _make_actor_dl("Vendor")
        dl.create(case_actor)
        dl.create(suggested)
        case = _make_case_with_case_manager(dl, actor.id_, case_actor.id_)
        request = SuggestActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            suggested_actor_id=suggested.id_,
        )

        with pytest.raises(VultronValidationError, match="CM-17-007"):
            run_in_act(
                SvcSuggestActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

        assert dl.outbox_list() == []

    def test_suggest_raises_when_no_case_manager(self) -> None:
        actor, dl = _make_actor_dl("Coordinator")
        suggested, _ = _make_actor_dl("Vendor")
        dl.create(suggested)
        case = make(
            as_VulnerabilityCase,
            attributed_to=actor.id_,
            name="Test Case",
            content="Content",
        )
        dl.create(case)
        request = SuggestActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            suggested_actor_id=suggested.id_,
        )
        with pytest.raises(VultronValidationError):
            run_in_act(
                SvcSuggestActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )


class TestSvcAcceptCaseInviteUseCase:
    """Tests for the accept-case-invite trigger use case."""

    @pytest.mark.spec("PCR-08-008")
    def test_accept_creates_activity(self) -> None:
        """The Invite is read from intake's archive: a stub Invite precedes its
        case, so the inbox never defers it (PCR-06-005)."""
        inviter, dl_inviter = _make_actor_dl("Coordinator")
        invitee, dl_invitee = _make_actor_dl("Finder")
        dl_inviter.create(invitee)

        case = make(
            as_VulnerabilityCase,
            attributed_to=inviter.id_,
            name="Test Case",
            content="Content",
        )
        dl_inviter.create(case)

        invite = rm_invite_to_case_activity(
            invitee,
            case=case_stub(case.id_),
            actor=inviter.id_,
            to=[invitee.id_],
            at=authored_at(),
        )
        dl_invitee.create(inviter)
        archive_received(dl_invitee, invite)

        request = AcceptCaseInviteTriggerRequest(
            actor_id=invitee.id_,
            invite_id=invite.id_,
        )
        result = run_in_act(
            SvcAcceptCaseInviteUseCase(
                dl_invitee,
                request,
                trigger_activity=TriggerActivityAdapter(dl_invitee),
                sync_port=SyncActivityAdapter(dl_invitee),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        assert result.activity is not None
        assert activity_of(result)["actor"] == invitee.id_
        assert activity_of(result)["inReplyTo"] == invite.id_
        assert activity_of(result).get("to") == [inviter.id_]

    @pytest.mark.spec("PCR-08-008")
    def test_accept_addresses_case_manager_not_case_owner(self) -> None:
        """The Accept goes to the Invite's actor, the CASE_MANAGER, even when
        another actor owns the case (PCR-08-008)."""
        owner, _ = _make_actor_dl("Vendor")
        case_manager, _ = _make_actor_dl("CaseActor")
        invitee, dl_invitee = _make_actor_dl("Finder")

        case = make(
            as_VulnerabilityCase,
            attributed_to=owner.id_,
            name="Test Case",
            content="Content",
        )
        invite = rm_invite_to_case_activity(
            invitee,
            case=case_stub(case.id_),
            actor=case_manager.id_,
            to=[invitee.id_],
            at=authored_at(),
        )
        dl_invitee.create(case_manager)
        archive_received(dl_invitee, invite)

        request = AcceptCaseInviteTriggerRequest(
            actor_id=invitee.id_,
            invite_id=invite.id_,
        )
        result = run_in_act(
            SvcAcceptCaseInviteUseCase(
                dl_invitee,
                request,
                trigger_activity=TriggerActivityAdapter(dl_invitee),
                sync_port=SyncActivityAdapter(dl_invitee),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        addressed = activity_of(result).get("to") or []
        assert addressed == [case_manager.id_]
        assert owner.id_ not in addressed

    def test_accept_raises_when_invite_missing(self) -> None:
        # The invitee runs against its own store (ADR-0073), which holds
        # no such Invite: the Invite lookup refuses it (BT-25-009).
        _, dl = _make_actor_dl_with_http_id("Finder", _HTTP_ACTOR_ID)
        request = AcceptCaseInviteTriggerRequest(
            actor_id=_HTTP_ACTOR_ID,
            invite_id="https://example.org/activities/no-such-invite",
        )

        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcAcceptCaseInviteUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

    def test_accept_no_type_check_on_invite(self) -> None:
        """AC-2: type check removed — _prepare() only guards existence (ADR-0035 DL-06).

        The semantic type-check ('invite_type != Invite') was removed.
        _prepare() now only raises VultronNotFoundError when the invite is
        absent; passing an existing invite_id must reach the BT execution
        stage regardless of the stored object's type_.  Invites are always
        stored as as_Invite objects by invite_actor_to_case(), so this test
        uses a real Invite — it confirms no VultronValidationError is raised,
        which was the removed guard's error type.
        """
        inviter, dl_inviter = _make_actor_dl("Coordinator")
        invitee, dl_invitee = _make_actor_dl("Finder")
        dl_inviter.create(invitee)

        case = make(
            as_VulnerabilityCase,
            attributed_to=inviter.id_,
            name="Test Case",
            content="Content",
        )
        dl_inviter.create(case)

        invite = rm_invite_to_case_activity(
            invitee,
            case=case_stub(case.id_),
            actor=inviter.id_,
            to=[invitee.id_],
            at=authored_at(),
        )
        dl_invitee.create(inviter)
        archive_received(dl_invitee, invite)

        request = AcceptCaseInviteTriggerRequest(
            actor_id=invitee.id_,
            invite_id=invite.id_,
        )
        # Should not raise VultronValidationError (type check removed per DL-06)
        result = run_in_act(
            SvcAcceptCaseInviteUseCase(
                dl_invitee,
                request,
                trigger_activity=TriggerActivityAdapter(dl_invitee),
                sync_port=SyncActivityAdapter(dl_invitee),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )
        assert result.activity is not None


class TestSvcRejectCaseInviteUseCase:
    """Tests for the reject-case-invite trigger use case."""

    def test_reject_creates_activity(self) -> None:
        inviter, dl_inviter = _make_actor_dl("Coordinator")
        invitee, dl_invitee = _make_actor_dl("Vendor")
        dl_inviter.create(invitee)

        case = make(
            as_VulnerabilityCase,
            attributed_to=inviter.id_,
            name="Test Case",
            content="Content",
        )
        dl_inviter.create(case)

        invite = rm_invite_to_case_activity(
            invitee,
            case=case_stub(case.id_),
            actor=inviter.id_,
            to=[invitee.id_],
            at=authored_at(),
        )
        dl_invitee.create(inviter)
        archive_received(dl_invitee, invite)

        request = RejectCaseInviteTriggerRequest(
            actor_id=invitee.id_,
            invite_id=invite.id_,
        )
        result = run_in_act(
            SvcRejectCaseInviteUseCase(
                dl_invitee,
                request,
                trigger_activity=TriggerActivityAdapter(dl_invitee),
                sync_port=SyncActivityAdapter(dl_invitee),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        assert result.activity is not None
        assert activity_of(result)["actor"] == invitee.id_
        assert activity_of(result).get("to") == [inviter.id_]

    def test_reject_raises_when_invite_missing(self) -> None:
        # The invitee runs against its own store (ADR-0073), which holds
        # no such Invite: the Invite lookup refuses it (BT-25-009).
        _, dl = _make_actor_dl_with_http_id("Vendor", _HTTP_ACTOR_ID)
        request = RejectCaseInviteTriggerRequest(
            actor_id=_HTTP_ACTOR_ID,
            invite_id="https://example.org/activities/no-such-invite",
        )

        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcRejectCaseInviteUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )


_RECOMMENDATION_ANSWERS = pytest.mark.parametrize(
    ("use_case_cls", "request_cls", "wire_type"),
    [
        (
            SvcAcceptActorRecommendationUseCase,
            AcceptActorRecommendationTriggerRequest,
            "Accept",
        ),
        (
            SvcRejectActorRecommendationUseCase,
            RejectActorRecommendationTriggerRequest,
            "Reject",
        ),
    ],
    ids=["accept", "reject"],
)


@_RECOMMENDATION_ANSWERS
class TestSvcActorRecommendationAnswerUseCases:
    """Tests for the accept- and reject-actor-recommendation trigger use cases.

    The Case Owner answers the Offer(CaseParticipant) the CaseActor forwarded
    (CM-16-006, CM-16-007).
    """

    _CASE_ID = "https://example.org/cases/recommendation"

    def _make_cp_offer(
        self, dl: SqliteDataLayer, vendor_id: str, case_actor_id: str
    ) -> as_Offer:
        vendor = make(as_Service, id_=vendor_id, name="Vendor")
        offer = offer_case_participant_activity(
            recommended=vendor,
            target=self._CASE_ID,
            actor=case_actor_id,
            to=["http://owner:7999/api/v2/actors/owner"],
            at=authored_at(),
        )
        # Held as intake archived it, participant inline, never under the
        # sender's id (DL-06-006).
        archive_received(dl, offer)
        return offer

    def _execute(
        self,
        use_case_cls: Callable[..., Any],
        dl: SqliteDataLayer,
        request: AcceptActorRecommendationTriggerRequest
        | RejectActorRecommendationTriggerRequest,
    ) -> ActivityResult:
        return run_in_act(
            use_case_cls(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

    def test_answer_names_the_offer_and_its_case(
        self,
        use_case_cls: type[
            SvcAcceptActorRecommendationUseCase
            | SvcRejectActorRecommendationUseCase
        ],
        request_cls: type[
            AcceptActorRecommendationTriggerRequest
            | RejectActorRecommendationTriggerRequest
        ],
        wire_type: str,
    ) -> None:
        """The answer embeds the forwarded Offer and names its case.

        The CASE_MANAGER refuses an answer that names no case (#5459).
        """
        owner, dl = _make_actor_dl("Owner")
        case_actor = make(as_Service, name="CaseActor")
        vendor = make(as_Service, name="Vendor")
        dl.create(case_actor)
        dl.create(vendor)

        offer = self._make_cp_offer(dl, vendor.id_, case_actor.id_)

        request = request_cls(
            actor_id=owner.id_,
            cp_offer_id=offer.id_,
            case_actor_id=case_actor.id_,
        )
        result = self._execute(use_case_cls, dl, request)

        assert result.activity is not None
        activity = activity_of(result)
        assert activity["type"] == wire_type
        assert activity["object"]["id"] == offer.id_
        assert activity["target"] == self._CASE_ID
        assert activity["to"] == [case_actor.id_]

    def test_answer_raises_when_offer_not_found(
        self,
        use_case_cls: type[
            SvcAcceptActorRecommendationUseCase
            | SvcRejectActorRecommendationUseCase
        ],
        request_cls: type[
            AcceptActorRecommendationTriggerRequest
            | RejectActorRecommendationTriggerRequest
        ],
        wire_type: str,
    ) -> None:
        owner, dl = _make_actor_dl("Owner")
        case_actor = make(as_Service, name="CaseActor")
        dl.create(case_actor)

        request = request_cls(
            actor_id=owner.id_,
            cp_offer_id="https://example.org/activities/no-such-offer",
            case_actor_id=case_actor.id_,
        )
        with pytest.raises(
            VultronValidationError,
            match=r"Offer\(CaseParticipant\) '[^']*/no-such-offer' not found",
        ):
            self._execute(use_case_cls, dl, request)

    def test_answer_raises_when_actor_not_found(
        self,
        use_case_cls: type[
            SvcAcceptActorRecommendationUseCase
            | SvcRejectActorRecommendationUseCase
        ],
        request_cls: type[
            AcceptActorRecommendationTriggerRequest
            | RejectActorRecommendationTriggerRequest
        ],
        wire_type: str,
    ) -> None:
        _, dl = _make_actor_dl("Owner")
        case_actor = make(as_Service, name="CaseActor")
        vendor = make(as_Service, name="Vendor")
        dl.create(case_actor)
        dl.create(vendor)
        offer = self._make_cp_offer(dl, vendor.id_, case_actor.id_)

        # An actor this store holds no record of: the actor lookup at the
        # front of the tree refuses it (BT-25-009).
        request = request_cls(
            actor_id="urn:uuid:no-such-actor",
            cp_offer_id=offer.id_,
            case_actor_id=case_actor.id_,
        )
        with pytest.raises(VultronNotFoundError):
            self._execute(use_case_cls, dl, request)


def _seed_managed_case(
    owner: as_Service,
    dl: SqliteDataLayer,
    *peers: Any,
    participant_ids: Sequence[str] = (),
) -> tuple[VulnerabilityCase, as_Service]:
    """A case whose roster names a separate CASE_MANAGER (CM-02-014).

    The owner's trigger runs in the owner's own store only (CM-24-011,
    ADR-0109); the CASE_MANAGER's store is seeded with the case too, so the
    tests that deliver the owner's Offer to it have a replica to act on.
    Each of *peers*, and each of *participant_ids* (an actor this store
    holds no record of), is seated as an active participant: only one may
    be offered the case (CM-21-021).
    """
    case = make(
        as_VulnerabilityCase,
        attributed_to=owner.id_,
        name="Test Case",
        content="Content",
    )
    case_actor = make(
        as_Service, id_=f"{owner.id_}/case-actor", name="CaseActorService"
    )
    dl.create(case_actor)
    manager = make(
        as_CaseParticipant,
        id_=f"{case.id_}/participants/case-manager",
        context=case.id_,
        attributed_to=case_actor.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    dl.create(manager)
    case.case_participants.append(manager.id_)
    case.actor_participant_index[case_actor.id_] = manager.id_
    # The owner holds CASE_OWNER on the roster: only it may offer the case
    # (CM-21-019).
    owner_record = seed_case_owner_participant(dl, case)
    peer_records = [
        transferee_record(case, actor_id)
        for actor_id in (*(peer.id_ for peer in peers), *participant_ids)
    ]
    for record in peer_records:
        dl.create(record)
    dl.create(case)
    case_actor_dl = dl.clone_for_actor(case_actor.id_)
    _CREATED_DLS.append(case_actor_dl)
    for obj in (
        owner,
        *peers,
        case,
        case_actor,
        manager,
        owner_record,
        *peer_records,
    ):
        case_actor_dl.create(obj)
    return case, case_actor


def _offer_ownership(
    dl: SqliteDataLayer,
    owner: as_Service,
    case: VulnerabilityCase,
    transferee_id: str | LiteralString,
    **kwargs: Any,
) -> ActivityResult:
    """Run the owner's offer-case-ownership-transfer trigger in *dl*."""
    from vultron.core.use_cases.triggers.actor import (
        SvcOfferCaseOwnershipTransferUseCase,
    )
    from vultron.core.use_cases.triggers.requests import (
        OfferCaseOwnershipTransferTriggerRequest,
    )

    return run_in_act(
        SvcOfferCaseOwnershipTransferUseCase(
            dl,
            OfferCaseOwnershipTransferTriggerRequest(
                actor_id=owner.id_,
                case_id=case.id_,
                transferee_id=transferee_id,
                **kwargs,
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )


class TestSvcOfferCaseOwnershipTransferUseCase:
    """Tests for the offer-case-ownership-transfer trigger use case (TRIG-11-001)."""

    @pytest.mark.spec("CM-21-005")
    @pytest.mark.spec("CM-24-004")
    @pytest.mark.spec("TRIG-11-004")
    def test_offer_is_the_owners_proposal_to_the_case_manager(self) -> None:
        """The trigger sends the owner's own Offer(VulnerabilityCase), target the
        transferee, from the owner to the CASE_MANAGER only, naming no one else
        as its author (CM-21-005, ADR-0109, ADR-0199)."""
        owner, dl = _make_actor_dl("Vendor")
        transferee, _ = _make_actor_dl("Coordinator")
        dl.create(transferee)
        case, case_actor = _seed_managed_case(owner, dl, transferee)

        result = _offer_ownership(dl, owner, case, transferee.id_)

        assert result.activity is not None
        assert result.emitting_actor_id == owner.id_
        activity_data = activity_of(result)
        assert activity_data["type"] == "Offer"
        assert activity_data["actor"] == owner.id_
        assert activity_data.get("to") == [case_actor.id_]
        assert activity_data["context"] == case.id_
        assert activity_data["object"]["id"] == case.id_
        assert activity_data["object"]["type"] == "VulnerabilityCase"
        # The transferee travels inline (DL-08-003, CLP-07-006, #4843).
        assert activity_data["target"]["id"] == transferee.id_
        assert "attributedTo" not in activity_data
        assert "cc" not in activity_data
        assert "inReplyTo" not in activity_data

    @pytest.mark.spec("CM-21-005")
    @pytest.mark.parametrize("who", ["case_manager", "owner"])
    def test_offer_to_the_case_manager_or_the_owner_is_refused(
        self, who: str
    ) -> None:
        """A transferee the CASE_MANAGER must refuse (itself, BT-17-008, or
        the proposing owner) fails the trigger before anything is queued."""
        owner, dl = _make_actor_dl("Vendor")
        case, case_actor = _seed_managed_case(owner, dl)
        transferee_id = case_actor.id_ if who == "case_manager" else owner.id_

        with pytest.raises(VultronValidationError, match="transferee_id"):
            _offer_ownership(dl, owner, case, transferee_id)
        assert dl.outbox_list() == []

    @pytest.mark.spec("CM-21-021")
    @pytest.mark.spec("TRIG-01-003")
    @pytest.mark.parametrize(
        "standing", INACTIVE_STANDINGS, ids=lambda s: s.name
    )
    def test_offer_to_a_transferee_that_is_not_active_is_refused(
        self, standing: TransfereeStanding
    ) -> None:
        """A transferee the owner's replica does not hold as an active
        participant fails the trigger with a validation error, which the
        route returns as a structured 4xx, before anything is queued."""
        owner, dl = _make_actor_dl("Vendor")
        transferee_id = "https://example.org/actors/lapsed-transferee"
        seated = (
            ()
            if standing is TransfereeStanding.OFF_ROSTER
            else (transferee_id,)
        )
        case, _ = _seed_managed_case(owner, dl, participant_ids=seated)
        if seated:
            make_inactive(case, dl, transferee_id, standing)

        with pytest.raises(VultronValidationError, match="CM-21-021"):
            _offer_ownership(dl, owner, case, transferee_id)
        assert dl.outbox_list() == []

    @pytest.mark.spec("AKM-05-001")
    @pytest.mark.spec("BT-25-009")
    def test_an_offer_a_lookup_refuses_records_no_transferee(
        self,
    ) -> None:
        """The tree records the transferee only after its lookups pass.

        An Offer to an actor off the roster is refused (CM-21-021), so the
        transferee is not recorded as a peer this actor knows.
        """
        owner, dl = _make_actor_dl("Vendor")
        transferee_id = "https://example.org/actors/off-roster-transferee"
        case, _ = _seed_managed_case(owner, dl)

        with pytest.raises(VultronValidationError, match="CM-21-021"):
            _offer_ownership(dl, owner, case, transferee_id)

        assert dl.read(transferee_id) is None
        assert dl.outbox_list() == []

    @pytest.mark.spec("CM-21-021")
    @pytest.mark.spec("OID-01-006")
    def test_a_slash_spelled_active_transferee_is_not_refused(self) -> None:
        """The active check reads the roster by the canonical id, so a
        trailing slash on ``transferee_id`` does not refuse a participant."""
        owner, dl = _make_actor_dl("Vendor")
        transferee_id = "https://example.org/actors/slash-spelled"
        case, _ = _seed_managed_case(
            owner, dl, participant_ids=[transferee_id]
        )

        result = _offer_ownership(dl, owner, case, f"{transferee_id}/")

        assert result.activity is not None

    @pytest.mark.spec("TRIG-11-007")
    @pytest.mark.spec("CM-21-016")
    def test_offer_carries_the_requested_end_time(self) -> None:
        """The trigger's end_time is the Offer's deadline to answer, in UTC."""
        from datetime import UTC, datetime, timedelta, timezone

        owner, dl = _make_actor_dl("Vendor")
        transferee, _ = _make_actor_dl("Coordinator")
        dl.create(transferee)
        case, _ = _seed_managed_case(owner, dl, transferee)

        from vultron.core.use_cases.triggers.actor import (
            SvcOfferCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            OfferCaseOwnershipTransferTriggerRequest,
        )

        deadline = (datetime.now(UTC) + timedelta(days=3)).replace(
            microsecond=0
        )
        request = OfferCaseOwnershipTransferTriggerRequest(
            actor_id=owner.id_,
            case_id=case.id_,
            transferee_id=transferee.id_,
            end_time=deadline.astimezone(timezone(timedelta(hours=5))),
        )
        assert request.end_time is not None
        assert request.end_time.utcoffset() == timedelta(0)
        result = run_in_act(
            SvcOfferCaseOwnershipTransferUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        # The deadline is the Owner's Offer's own, which the CASE_MANAGER
        # copies onto the Offer it makes (CM-21-041, ADR-0199).
        proposal = activity_of(result)
        end_time = proposal["endTime"]
        assert datetime.fromisoformat(end_time) == deadline
        # Generated by this node, so it serialises in UTC (CS-13-005).
        assert end_time.endswith(("+00:00", "Z"))

    @pytest.mark.spec("TRIG-11-007")
    def test_offer_without_end_time_carries_none(self) -> None:
        owner, dl = _make_actor_dl("Vendor")
        transferee, _ = _make_actor_dl("Coordinator")
        dl.create(transferee)
        case, _ = _seed_managed_case(owner, dl, transferee)

        from vultron.core.use_cases.triggers.actor import (
            SvcOfferCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            OfferCaseOwnershipTransferTriggerRequest,
        )

        result = run_in_act(
            SvcOfferCaseOwnershipTransferUseCase(
                dl,
                OfferCaseOwnershipTransferTriggerRequest(
                    actor_id=owner.id_,
                    case_id=case.id_,
                    transferee_id=transferee.id_,
                ),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        assert activity_of(result).get("endTime") is None
        assert activity_of(result)["object"].get("endTime") is None

    @pytest.mark.spec("TRIG-11-007")
    def test_offer_end_time_must_be_aware(self) -> None:
        from datetime import datetime

        from pydantic import ValidationError

        from vultron.core.use_cases.triggers.request_bodies import (
            OfferCaseOwnershipTransferRequest,
        )

        with pytest.raises(ValidationError, match="timezone-aware"):
            OfferCaseOwnershipTransferRequest(
                case_id="https://example.org/cases/c",
                transferee_id="https://example.org/actors/t",
                end_time=datetime(2099, 1, 1),  # noqa: DTZ001 — deliberately naive
            )

    @pytest.mark.spec("TRIG-11-007")
    @pytest.mark.spec("CS-13-002")
    @pytest.mark.parametrize(
        ("offset_us", "refused"),
        [(-1, True), (0, True), (1, False)],
        ids=["before-the-act", "at-the-act", "just-after-the-act"],
    )
    def test_offer_end_time_is_judged_at_the_acts_instant(
        self, offset_us: int, refused: bool
    ) -> None:
        """The deadline must be after the act's instant, not the clock's.

        One microsecond after the act's instant is taken, though the wall
        clock has passed it by the time the trigger runs (ADR-0176).  A
        refused offer queues nothing and records no peer: the transferee is
        on the roster but not in this store, so the deadline is judged
        before the peer record is written.
        """
        from datetime import UTC, datetime, timedelta

        from test.support.act_runner import FixedClock
        from vultron.core.use_cases.triggers.actor import (
            SvcOfferCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            OfferCaseOwnershipTransferTriggerRequest,
        )

        owner, dl = _make_actor_dl("Vendor")
        transferee_id = "https://example.org/actors/unstored-transferee"
        case, _ = _seed_managed_case(
            owner, dl, participant_ids=[transferee_id]
        )
        assert dl.read(transferee_id) is None
        at = datetime.now(UTC)
        use_case = SvcOfferCaseOwnershipTransferUseCase(
            dl,
            OfferCaseOwnershipTransferTriggerRequest(
                actor_id=owner.id_,
                case_id=case.id_,
                transferee_id=transferee_id,
                end_time=at + timedelta(microseconds=offset_us),
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=FixedClock(at),
        )

        if refused:
            with pytest.raises(VultronValidationError, match="in the future"):
                run_in_act(use_case)
            assert dl.outbox_list() == []
            assert dl.read(transferee_id) is None
        else:
            assert run_in_act(use_case).activity is not None
            assert dl.read(transferee_id) is not None

    @pytest.mark.spec("CM-24-004", "CLP-10-072")
    @pytest.mark.spec("CM-24-010")
    def test_offer_is_queued_in_the_owners_outbox_only(self) -> None:
        """The proposal is stored and queued in the owner's store; nothing is
        queued as the CASE_MANAGER and the owner commits no ledger entry."""
        owner, dl = _make_actor_dl("Vendor")
        transferee, _ = _make_actor_dl("Coordinator")
        dl.create(transferee)
        case, case_actor = _seed_managed_case(owner, dl, transferee)

        result = _offer_ownership(dl, owner, case, transferee.id_)

        offer_id = activity_of(result)["id"]
        assert dl.read(offer_id) is not None
        assert offer_id in dl.outbox_list()
        manager_dl = dl.clone_for_actor(case_actor.id_)
        _CREATED_DLS.append(manager_dl)
        assert manager_dl.outbox_list() == []
        assert manager_dl.read(offer_id) is None
        assert list(dl.list_objects("CaseLedgerEntry")) == []

    def test_offer_proceeds_when_transferee_not_in_dl(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A transferee is a peer named by URI; a local record is not required.

        Handing a case to an actor on another node is the ordinary case, and
        under per-actor storage that node's record is in *its* store (ADR-0073
        decision 5) — so the old 404 refused exactly the transfers the protocol
        exists to support. Same defect as the invite and recommend paths; all
        three record it through ``SvcNamedPeerTriggerBase`` and the
        ActorResolutionCallOutBundle seam. With DETERMINISTIC (AlwaysSucceed),
        no WARNING fires (AKM-05-016).
        """
        owner, dl = _make_actor_dl("Vendor")
        missing_id = "https://example.org/actors/nobody"
        # On the roster, with no actor record in this store.
        case, _ = _seed_managed_case(owner, dl, participant_ids=[missing_id])

        from vultron.core.use_cases.triggers.actor import (
            SvcOfferCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            OfferCaseOwnershipTransferTriggerRequest,
        )

        request = OfferCaseOwnershipTransferTriggerRequest(
            actor_id=owner.id_,
            case_id=case.id_,
            transferee_id=missing_id,
        )
        with caplog.at_level(logging.WARNING):
            result = run_in_act(
                SvcOfferCaseOwnershipTransferUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

        assert result is not None
        # No WARNING with the default DETERMINISTIC bundle (AlwaysSucceed)
        assert "actor resolution returned" not in caplog.text

    def test_offer_raises_when_case_not_in_dl(self) -> None:
        owner, dl = _make_actor_dl("Vendor")
        transferee, _ = _make_actor_dl("Coordinator")
        dl.create(transferee)

        from vultron.core.use_cases.triggers.actor import (
            SvcOfferCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            OfferCaseOwnershipTransferTriggerRequest,
        )

        request = OfferCaseOwnershipTransferTriggerRequest(
            actor_id=owner.id_,
            case_id="https://example.org/cases/nope",
            transferee_id=transferee.id_,
        )
        with pytest.raises(VultronNotFoundError):  # ruff-baseline #3353
            run_in_act(
                SvcOfferCaseOwnershipTransferUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

    @pytest.mark.spec("CM-24-004")
    def test_offer_trigger_has_no_delegated_identity(self) -> None:
        """No trigger module builds a delegated authorship (ADR-0109).

        The delegated emit is the CASE_MANAGER's Offer, made in its received
        tree from the owner's proposal; the trigger module does not even
        import the helper.
        """
        import importlib
        import pkgutil

        import vultron.core.use_cases.triggers.actor as actor_package

        modules = [actor_package] + [
            importlib.import_module(f"{actor_package.__name__}.{info.name}")
            for info in pkgutil.iter_modules(actor_package.__path__)
        ]
        assert len(modules) > 1
        for module in modules:
            assert not hasattr(module, "delegated_authorship"), module.__name__

    @pytest.mark.spec("CM-21-005")
    @pytest.mark.spec("CM-24-004")
    @pytest.mark.spec("CM-24-005")
    @pytest.mark.spec("CM-24-010")
    def test_case_manager_makes_the_offer_the_owner_proposed(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """End to end: the CASE_MANAGER's received tree commits the owner's
        proposal, makes the Offer under its own id and ledgers it; the owner
        minted nothing (ADR-0148)."""
        from vultron.core.models.case_ledger_entry import CaseLedgerEntry
        from vultron.core.participants.ownership_offer import (
            ownership_offer_id,
        )
        from vultron.core.use_cases.received.actor.ownership import (
            OfferCaseOwnershipTransferReceivedUseCase,
        )

        owner, owner_dl = _make_actor_dl("Vendor")
        transferee, _ = _make_actor_dl("Coordinator")
        owner_dl.create(transferee)
        case, case_actor = _seed_managed_case(owner, owner_dl, transferee)
        # The CASE_MANAGER's own store, seeded with its replica of the case.
        manager_dl = owner_dl.clone_for_actor(case_actor.id_)
        _CREATED_DLS.append(manager_dl)

        proposal_id = activity_of(
            _offer_ownership(owner_dl, owner, case, transferee.id_)
        )["id"]
        proposal = owner_dl.read(proposal_id)
        assert proposal is not None

        result = run_in_act(
            OfferCaseOwnershipTransferReceivedUseCase(
                manager_dl,
                make_payload(
                    proposal, receiving_actor_id=case_actor.id_, at=manager_dl
                ),
                trigger_activity=TriggerActivityAdapter(manager_dl),
                sync_port=SyncActivityAdapter(manager_dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition.value == "applied", result
        made_id = ownership_offer_id(
            case_actor.id_, case.id_, proposal_id, owner.id_
        )
        entries = sorted(
            (
                cast(CaseLedgerEntry, e)
                for e in manager_dl.list_objects("CaseLedgerEntry")
            ),
            key=lambda e: e.log_index,
        )
        assert [e.log_object_id for e in entries] == [proposal_id, made_id]
        bodies = [
            json.loads(sealed.body)
            for item in manager_dl.outbox_list()
            if (sealed := read_sealed_body(manager_dl, item)) is not None
        ]
        offers = [b for b in bodies if b.get("type") == "Offer"]
        assert len(offers) == 1, bodies
        assert offers[0]["id"] == made_id
        assert offers[0]["actor"] == case_actor.id_
        assert offers[0]["attributedTo"] == owner.id_
        assert offers[0]["to"] == [transferee.id_]
        # The owner's store minted no canonical entry (CLP-10-014).
        assert list(owner_dl.list_objects("CaseLedgerEntry")) == []


class TestSvcAcceptCaseOwnershipTransferUseCase:
    """Tests for the accept-case-ownership-transfer trigger use case (TRIG-11-002)."""

    def _make_ownership_offer(
        self,
        dl: SqliteDataLayer,
        owner_id: str,
        transferee_id: str,
        case: as_VulnerabilityCase,
    ) -> as_Offer:
        from vultron.wire.as2.factories.case import (
            offer_case_ownership_transfer_activity,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase as _VC,
        )

        case_wire = _VC.model_validate(
            with_times(
                _VC,
                {
                    "id": case.id_,
                    "name": case.name or "Test",
                    "attributed_to": case.attributed_to,
                },
            )
        )
        offer = offer_case_ownership_transfer_activity(
            case=case_wire,
            target=transferee_id,
            actor=owner_id,
            to=[transferee_id],
            at=authored_at(),
        )
        # Held as intake archived it, never under the sender's id (DL-06-006).
        archive_received(dl, offer)
        return offer

    @pytest.mark.spec("DL-06-006")
    @pytest.mark.spec("TRIG-11-004")
    def test_accept_creates_activity(self) -> None:
        # The *transferee* accepts, so the store is the transferee's own: it is
        # the actor that received the Offer, and the store an execution runs
        # against is the executing actor's (ADR-0073, DL-07-009).  It holds
        # the Offer only as intake archived it (DL-06-006).
        owner, _ = _make_actor_dl("Vendor")
        transferee, dl = _make_actor_dl("Coordinator")
        dl.create(owner)
        case = make(
            as_VulnerabilityCase,
            attributed_to=owner.id_,
            name="Test Case",
            content="Content",
        )
        dl.create(case)
        offer = self._make_ownership_offer(dl, owner.id_, transferee.id_, case)
        assert dl.read(offer.id_) is None

        from vultron.core.use_cases.triggers.actor import (
            SvcAcceptCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            AcceptCaseOwnershipTransferTriggerRequest,
        )

        request = AcceptCaseOwnershipTransferTriggerRequest(
            actor_id=transferee.id_,
            offer_id=offer.id_,
        )
        result = run_in_act(
            SvcAcceptCaseOwnershipTransferUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        assert result.activity is not None
        activity_data = activity_of(result)
        assert activity_data["type"] == "Accept"
        assert activity_data["actor"] == transferee.id_
        assert activity_data["object"]["id"] == offer.id_
        assert activity_data["object"]["object"]["id"] == case.id_

    def test_accept_persisted_in_datalayer(self) -> None:
        # The transferee's own store, for the reason given in
        # ``test_accept_creates_activity``; it is also the store the Accept must
        # land in, which is what this test reads back.
        owner, _ = _make_actor_dl("Vendor")
        transferee, dl = _make_actor_dl("Coordinator")
        dl.create(owner)
        case = make(
            as_VulnerabilityCase,
            attributed_to=owner.id_,
            name="Test Case",
            content="Content",
        )
        dl.create(case)
        offer = self._make_ownership_offer(dl, owner.id_, transferee.id_, case)

        from vultron.core.use_cases.triggers.actor import (
            SvcAcceptCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            AcceptCaseOwnershipTransferTriggerRequest,
        )

        request = AcceptCaseOwnershipTransferTriggerRequest(
            actor_id=transferee.id_,
            offer_id=offer.id_,
        )
        result = run_in_act(
            SvcAcceptCaseOwnershipTransferUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        accept_id = activity_of(result)["id"]
        stored = dl.read(accept_id)
        assert stored is not None

    def test_accept_raises_when_offer_not_in_dl(self) -> None:
        _owner, dl = _make_actor_dl("Vendor")
        transferee, _ = _make_actor_dl("Coordinator")
        dl.create(transferee)

        from vultron.core.use_cases.triggers.actor import (
            SvcAcceptCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            AcceptCaseOwnershipTransferTriggerRequest,
        )

        request = AcceptCaseOwnershipTransferTriggerRequest(
            actor_id=transferee.id_,
            offer_id="https://example.org/activities/nope",
        )
        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcAcceptCaseOwnershipTransferUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

    def test_accept_raises_when_actor_not_found(self) -> None:
        owner, dl = _make_actor_dl("Vendor")
        case = make(
            as_VulnerabilityCase,
            attributed_to=owner.id_,
            name="Test Case",
            content="Content",
        )
        dl.create(case)
        transferee_id = "https://example.org/actors/coordinator"
        offer = self._make_ownership_offer(dl, owner.id_, transferee_id, case)

        from vultron.core.use_cases.triggers.actor import (
            SvcAcceptCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            AcceptCaseOwnershipTransferTriggerRequest,
        )

        # An actor this store holds no record of: the actor lookup at the
        # front of the tree refuses it (BT-25-009).
        request = AcceptCaseOwnershipTransferTriggerRequest(
            actor_id="urn:uuid:no-such-actor",
            offer_id=offer.id_,
        )
        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcAcceptCaseOwnershipTransferUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

    @pytest.mark.spec("DL-06-006")
    def test_accept_of_an_offer_never_received_raises_not_found(self) -> None:
        """Only the Offer intake archived can be accepted (ADR-0148).

        The transferee's store holds the case and a copy of the Offer under
        the id its sender chose, but no intake archive of it: nothing stored
        under that id stands in for the Offer this actor received, so the
        trigger raises not-found and queues nothing.
        """
        from vultron.core.use_cases.triggers.actor import (
            SvcAcceptCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            AcceptCaseOwnershipTransferTriggerRequest,
        )
        from vultron.wire.as2.factories.case import (
            offer_case_ownership_transfer_activity,
        )

        owner, _ = _make_actor_dl("Vendor")
        transferee, dl = _make_actor_dl("Coordinator")
        case_actor, _ = _make_actor_dl("CaseActor")
        case = _make_case_with_case_manager(dl, owner.id_, case_actor.id_)
        offer = offer_case_ownership_transfer_activity(
            case=as_VulnerabilityCase.model_validate(
                with_times(
                    as_VulnerabilityCase,
                    {
                        "attributed_to": CASE_OWNER_ID,
                        "id": case.id_,
                        "name": case.name or "Test",
                    },
                )
            ),
            target=transferee.id_,
            actor=case_actor.id_,
            to=[transferee.id_],
            at=authored_at(),
        )
        dl.create(offer)
        assert dl.read(offer.id_) is not None

        request = AcceptCaseOwnershipTransferTriggerRequest(
            actor_id=transferee.id_,
            offer_id=offer.id_,
        )
        with pytest.raises(
            VultronNotFoundError, match=r"Offer\(VulnerabilityCase\)"
        ):
            run_in_act(
                SvcAcceptCaseOwnershipTransferUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )
        assert dl.outbox_list() == []

    def test_accept_raises_when_offer_has_no_case_reference(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """VultronNotFoundError raised when the received Offer names no case.

        The Offer lookup reads the case from the loaded Offer's ``object_``
        and refuses when it yields no id (BT-25-009).
        """
        from vultron.core.behaviors.case.nodes import (
            ownership_trigger_lookups as actor_triggers,
        )
        from vultron.core.models.activity import VultronActivity
        from vultron.core.models.received_activity_view import (
            ReceivedActivityView,
        )
        from vultron.core.use_cases.triggers.actor import (
            SvcAcceptCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            AcceptCaseOwnershipTransferTriggerRequest,
        )

        actor_id = "https://example.org/actors/transferee-nobj"
        offer_id = "https://example.org/activities/offer-nobj"

        actor_mock = MagicMock()
        actor_mock.id_ = actor_id

        mock_dl = MagicMock()
        mock_dl.read.side_effect = {actor_id: actor_mock}.get
        # The parse of an archived Offer requires an object, so the loaded
        # view is stood in for to reach the guard.
        monkeypatch.setattr(
            actor_triggers,
            "read_received_activity",
            lambda *_args: ReceivedActivityView(
                make(
                    VultronActivity,
                    type_="Offer",
                    actor=actor_id,
                    object_=None,
                )
            ),
        )

        request = AcceptCaseOwnershipTransferTriggerRequest(
            actor_id=actor_id,
            offer_id=offer_id,
        )
        with pytest.raises(VultronNotFoundError, match="case reference"):
            run_in_act(
                SvcAcceptCaseOwnershipTransferUseCase(
                    mock_dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(mock_dl),
                    sync_port=SyncActivityAdapter(mock_dl),
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

    def test_accept_to_field_is_case_actor(self) -> None:
        """Accept activity must be addressed to the CaseActor (CM-21-006 / ADR-0053).

        ``EmitAcceptCaseOwnershipTransferNode._call_factory()`` calls
        ``resolve_case_manager_id`` and sets ``to=[case_actor_id]``.
        This test seeds a case with a CASE_MANAGER participant and verifies
        the emitted ``to`` field carries the case actor URI.
        """
        # The store is the *transferee's*: it is the requesting actor, so it is
        # the actor the BT executes as, and a BT reads and writes its executing
        # actor's own store (ADR-0073).  Holding the owner's store instead left
        # the tree looking for the case in an empty one, and `to` fell back to an
        # actor that is not the case manager — the assertion below failed on a
        # value that had nothing to do with `resolve_case_manager_id`.
        transferee, dl = _make_actor_dl("Coordinator")

        owner, _ = _make_actor_dl("Vendor")
        dl.create(owner)

        case_actor, _ = _make_actor_dl("CaseActor")
        dl.create(case_actor)

        # _make_case_with_case_manager seeds CASE_MANAGER participant so
        # resolve_case_manager_id can find case_actor.id_ from the case.
        case = _make_case_with_case_manager(dl, owner.id_, case_actor.id_)
        offer = self._make_ownership_offer(dl, owner.id_, transferee.id_, case)

        from vultron.core.use_cases.triggers.actor import (
            SvcAcceptCaseOwnershipTransferUseCase,
        )
        from vultron.core.use_cases.triggers.requests import (
            AcceptCaseOwnershipTransferTriggerRequest,
        )

        request = AcceptCaseOwnershipTransferTriggerRequest(
            actor_id=transferee.id_,
            offer_id=offer.id_,
        )
        result = run_in_act(
            SvcAcceptCaseOwnershipTransferUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        activity_data = activity_of(result)
        assert activity_data["type"] == "Accept"
        # Primary invariant of ADR-0053 CM-21-006: Accept is routed to CaseActor.
        assert case_actor.id_ in activity_data.get("to", [])


class TestSvcOfferCaseParticipantRoleUseCase:
    """Tests for SvcOfferCaseParticipantRoleUseCase (SE-08-003, ADR-0039)."""

    def _setup(
        self,
    ) -> tuple[as_Service, as_Service, SqliteDataLayer, VulnerabilityCase]:
        actor, dl = _make_actor_dl("Vendor")
        target, _ = _make_actor_dl("Coordinator")
        dl.create(target)
        case = _make_case_with_case_manager(dl, actor.id_, _CASE_MANAGER_ID)
        return actor, target, dl, case

    def _execute(
        self,
        actor: as_Service,
        target: as_Service,
        dl: SqliteDataLayer,
        case: VulnerabilityCase,
        role: CVDRole = CVDRole.VENDOR,
    ) -> RoleOfferResult:
        request = OfferCaseParticipantRoleTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            target_actor_id=target.id_,
            role=role,
        )
        return run_in_act(
            SvcOfferCaseParticipantRoleUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                clock=SystemClock(),
            )
        )

    def test_happy_path_returns_activity(self) -> None:
        """SE-08-003: successful offer returns activity_id and activity dict."""
        result = self._execute(*self._setup())

        assert isinstance(result, RoleOfferResult)
        assert result.activity["type"] == "Offer"

    @pytest.mark.spec("CS-13-002")
    def test_runs_as_one_act_and_hands_its_instant_to_the_tree(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Lock, one read, and the sender tree's run carries that instant."""
        from test.support.act_clock import (
            ACT_AT,
            CountingClock,
            tree_lock_held,
        )
        from vultron.core.behaviors.bridge import BTBridge

        original = BTBridge.execute_with_setup
        seen: list[tuple[object, bool]] = []

        def _spy(
            bridge: BTBridge, *args: Any, **kwargs: Any
        ) -> BTExecutionResult:
            seen.append((kwargs.get("at"), tree_lock_held()))
            return original(bridge, *args, **kwargs)

        monkeypatch.setattr(BTBridge, "execute_with_setup", _spy)
        actor, target, dl, case = self._setup()
        clock = CountingClock()
        request = OfferCaseParticipantRoleTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            target_actor_id=target.id_,
            role=CVDRole.VENDOR,
        )

        run_in_act(
            SvcOfferCaseParticipantRoleUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                clock=clock,
            )
        )

        assert clock.reads == 1
        assert clock.locked_at_read == [True]
        assert seen[0] == (ACT_AT, True)

    def test_happy_path_activity_persisted(self) -> None:
        """Emitted Offer activity is readable from the DataLayer."""
        actor, target, dl, case = self._setup()
        result = self._execute(actor, target, dl, case)

        stored = dl.read(result.activity_id)
        assert stored is not None

    @pytest.mark.spec("CM-33-001")
    def test_offer_is_addressed_to_the_case_manager_only(self) -> None:
        """The Case Owner's Offer never goes to the target (CM-33-001)."""
        actor, target, dl, case = self._setup()
        result = self._execute(actor, target, dl, case)

        assert result.activity["to"] == [_CASE_MANAGER_ID]
        assert getattr(dl.read(result.activity_id), "to", None) == [
            _CASE_MANAGER_ID
        ]

    @pytest.mark.spec("CM-33-001")
    def test_offer_is_queued_in_the_owners_outbox(self) -> None:
        actor, target, dl, case = self._setup()
        result = self._execute(actor, target, dl, case)

        assert dl.outbox_list() == [result.activity_id]

    @pytest.mark.spec("PCR-08-011")
    def test_raises_before_sending_when_no_case_manager_resolves(self) -> None:
        """A held case with no CASE_MANAGER is our own fault (CM-02-014):
        internal, not the client's 404 (#6922)."""
        actor, dl = _make_actor_dl("Vendor")
        target, _ = _make_actor_dl("Coordinator")
        case = make(
            as_VulnerabilityCase,
            attributed_to=actor.id_,
            name="No CM Case",
            content="Content",
        )
        dl.create(case)

        with pytest.raises(
            VultronBTInternalError, match="names no CASE_MANAGER"
        ):
            self._execute(actor, target, dl, case)
        assert dl.outbox_list() == []

    def test_raises_when_the_case_is_not_held(self) -> None:
        actor, dl = _make_actor_dl("Vendor")
        target, _ = _make_actor_dl("Coordinator")
        case = make(
            as_VulnerabilityCase, attributed_to=actor.id_, name="Unheld"
        )

        with pytest.raises(VultronNotFoundError):
            self._execute(actor, target, dl, case)

    def test_a_factory_fault_raises_and_queues_nothing(self) -> None:
        """A fault building the Offer fails the trigger before any send, as
        the internal error it is, never the client's (ARCH-20-001)."""
        actor, target, dl, case = self._setup()
        broken = MagicMock(wraps=TriggerActivityAdapter(dl))
        broken.offer_case_participant_role.side_effect = RuntimeError("down")
        request = OfferCaseParticipantRoleTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            target_actor_id=target.id_,
            role=CVDRole.VENDOR,
        )

        with pytest.raises(VultronBTInternalError, match="down"):
            run_in_act(
                SvcOfferCaseParticipantRoleUseCase(
                    dl, request, trigger_activity=broken, clock=SystemClock()
                )
            )
        assert dl.outbox_list() == []

    def test_raises_when_trigger_activity_missing(self) -> None:
        """RuntimeError when trigger_activity is None (SE-08-003 guard)."""
        actor, target, dl, case = self._setup()
        request = OfferCaseParticipantRoleTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            target_actor_id=target.id_,
            role=CVDRole.VENDOR,
        )
        with pytest.raises(RuntimeError):
            run_in_act(
                SvcOfferCaseParticipantRoleUseCase(
                    dl, request, trigger_activity=None, clock=SystemClock()
                )
            )


class TestActorResolutionCallOut:
    """Tests for the ActorResolutionCallOutBundle seam (ADR-0024, ADR-0025, AKM-05).

    Verifies that the injectable call-out factory:
    - fires no WARNING with the DETERMINISTIC default (the bound ceiling)
    - fires a WARNING when a FAILURE backend is injected
    - proceeds in both cases (annotating, not blocking — AC-4)
    """

    def test_default_bundle_no_warning_on_missing_invitee(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The DETERMINISTIC default records the minimal peer; no WARNING."""
        from vultron.core.behaviors.call_out.bundles.actor_resolution import (
            ACTOR_RESOLUTION_DETERMINISTIC,
        )

        actor, dl = _make_actor_dl("Coordinator")
        missing_id = "https://example.org/actors/discovery-test"
        case = _make_case_with_case_manager(dl, actor.id_, _CASE_MANAGER_ID)

        request = InviteActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            invitee_id=missing_id,
            roles=[CVDRole.VENDOR],
        )
        with caplog.at_level(logging.WARNING):
            result = run_in_act(
                SvcInviteActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    call_out=ACTOR_RESOLUTION_DETERMINISTIC,
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

        assert result is not None
        assert "actor resolution returned" not in caplog.text

    def test_failure_backend_warns_on_missing_invitee(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """When the backend returns FAILURE an explicit WARNING is emitted (AKM-05-016)."""
        from vultron.core.behaviors.call_out.bundles.actor_resolution import (
            ActorResolutionCallOutBundle,
        )
        from vultron.core.behaviors.call_out.nodes import AlwaysFail

        def _always_fail(name: str) -> AlwaysFail:
            return AlwaysFail(name)

        fail_bundle = ActorResolutionCallOutBundle(
            resolve_actor_factory=_always_fail
        )

        actor, dl = _make_actor_dl("Coordinator")
        missing_id = "https://example.org/actors/unreachable"
        case = _make_case_with_case_manager(dl, actor.id_, _CASE_MANAGER_ID)

        request = InviteActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            invitee_id=missing_id,
            roles=[CVDRole.VENDOR],
        )
        with caplog.at_level(logging.WARNING):
            result = run_in_act(
                SvcInviteActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    call_out=fail_bundle,
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

        # Invite proceeds even on FAILURE — annotating, not blocking (AC-4)
        assert result is not None
        # Explicit WARNING is emitted (AC-3, AKM-05-016)
        assert "actor resolution returned FAILURE" in caplog.text
        assert missing_id in caplog.text

    def test_failure_backend_records_minimal_peer(self) -> None:
        """Even when discovery fails, a minimal CoreActor record is created."""
        from vultron.core.behaviors.call_out.bundles.actor_resolution import (
            ActorResolutionCallOutBundle,
        )
        from vultron.core.behaviors.call_out.nodes import AlwaysFail

        def _always_fail(name: str) -> AlwaysFail:
            return AlwaysFail(name)

        fail_bundle = ActorResolutionCallOutBundle(
            resolve_actor_factory=_always_fail
        )

        actor, dl = _make_actor_dl("Coordinator")
        missing_id = "https://example.org/actors/unreachable2"
        case = _make_case_with_case_manager(dl, actor.id_, _CASE_MANAGER_ID)

        request = InviteActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            invitee_id=missing_id,
            roles=[CVDRole.VENDOR],
        )
        run_in_act(
            SvcInviteActorToCaseUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                call_out=fail_bundle,
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        # Peer recorded even on FAILURE (protocol proceeds with URI-only record)
        recorded = dl.read(missing_id)
        assert recorded is not None
        assert str(recorded.id_) == missing_id

    @pytest.mark.spec("AKM-02-006")
    def test_minimal_peer_holds_no_value_nobody_asserted(self) -> None:
        """A peer known only by URI is recorded with nothing invented."""
        actor, dl = _make_actor_dl("Coordinator")
        missing_id = "https://example.org/actors/unreachable3"
        case = _make_case_with_case_manager(dl, actor.id_, _CASE_MANAGER_ID)

        request = InviteActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            invitee_id=missing_id,
            roles=[CVDRole.VENDOR],
        )
        run_in_act(
            SvcInviteActorToCaseUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

        recorded = dl.read(missing_id)
        assert recorded is not None
        invented = ("published", "updated", "inbox", "outbox")
        assert [
            key for key in invented if getattr(recorded, key, None) is not None
        ] == []

    @pytest.mark.spec("BT-18-011")
    @pytest.mark.spec("BTND-09-004")
    def test_running_backend_fails_the_trigger_as_an_internal_error(
        self,
    ) -> None:
        """A RUNNING backend violates BT-18-011, and the trigger says so.

        The guard rejects a RUNNING return by raising CallOutContractError.
        The peer is recorded in the trigger's own tree, so that fault is the
        tree's, an internal error: nothing is recorded and nothing queued.
        """
        from py_trees.common import Status

        from vultron.core.behaviors.call_out.bundles.actor_resolution import (
            ActorResolutionCallOutBundle,
        )

        class _Running(CallOutBackend):
            def update(self) -> Status:
                return Status.RUNNING

        running_bundle = ActorResolutionCallOutBundle(
            resolve_actor_factory=_Running
        )

        actor, dl = _make_actor_dl("Coordinator")
        missing_id = "https://example.org/actors/still-resolving"
        case = _make_case_with_case_manager(dl, actor.id_, _CASE_MANAGER_ID)

        request = InviteActorToCaseTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            invitee_id=missing_id,
            roles=[CVDRole.VENDOR],
        )
        with pytest.raises(VultronBTInternalError, match="BT-18-011"):
            run_in_act(
                SvcInviteActorToCaseUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    sync_port=SyncActivityAdapter(dl),
                    call_out=running_bundle,
                    wire_render_port=As2WireRenderAdapter(),
                    clock=SystemClock(),
                )
            )

        assert dl.read(missing_id) is None
        assert dl.outbox_list() == []
