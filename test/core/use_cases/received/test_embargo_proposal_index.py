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

"""AC-5 tests: embargo accept/reject/no-op correlate via core state index.

Verifies that:
  - InviteToEmbargoOnCaseReceivedUseCase populates pending_embargo_proposal_index
  - SvcAcceptEmbargoUseCase resolves proposal from core state (no Invite DL read)
  - SvcRejectEmbargoUseCase resolves proposal from core state (no Invite DL read)
  - Counter-proposal case: the earliest-expiring open proposal is used when no
    proposal_id is given (EP-08-002) — never the first recorded
  - No-op: VultronNotFoundError raised when pending_embargo_proposal_index is empty
  - RejectInviteToEmbargoOnCaseReceivedEvent.case_id comes from inner_context_id
"""

from collections.abc import Callable
from datetime import UTC, timedelta
from typing import Any, cast

import pytest

from test.core.use_cases.received.conftest import (
    seed_case_owner_participant,
    seed_case_participant,
)
from test.support.act_runner import run_in_act
from test.support.embargo_register import (
    propose,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.owner_decision import SEEDED_PROPOSAL_ID
from test.support.received import received_event
from test.support.trigger_results import activity_of
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.embargo import (
    InviteToEmbargoOnCaseReceivedEvent,
    RejectEmbargoProposalOnCaseReceivedEvent,
    RejectInviteToEmbargoOnCaseReceivedEvent,
)
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.use_cases.received.embargo import (
    InviteToEmbargoOnCaseReceivedUseCase,
    RejectEmbargoProposalOnCaseReceivedUseCase,
    RejectInviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.core.use_cases.triggers.embargo import (
    SvcAcceptEmbargoUseCase,
    SvcProposeEmbargoUseCase,
    SvcRejectEmbargoUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptEmbargoTriggerRequest,
    RejectEmbargoTriggerRequest,
)
from vultron.errors import VultronNotFoundError
from vultron.wire.as2.factories import (
    em_propose_embargo_activity,
    reject_embargo_proposal_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Invite
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)


def _make_case_with_case_manager(
    dl: SqliteDataLayer, actor_id: str, manager_id: str | None = None
) -> tuple[VulnerabilityCase, as_Service]:
    """Create and persist a VulnerabilityCase with a CASE_MANAGER participant.

    The case starts with an empty embargo register (EM NONE); a test that
    needs an open proposal proposes it.  The role holder is a fresh
    ``CaseManager`` service unless *manager_id*
    names an actor already in *dl* — the receiver, for a test of work only
    the CASE_MANAGER does (BT-17-001, BT-17-005).
    """
    from vultron.enums.roles import CVDRole

    case = make(
        VulnerabilityCase,
        name="Proposal Index Test",
        attributed_to=actor_id,
    )
    dl.create(case)

    if manager_id is None:
        case_manager = make(as_Service, name="CaseManager")
        dl.create(case_manager)
    else:
        case_manager = cast(as_Service, dl.read(manager_id))
    cm_p = make(
        as_CaseParticipant,
        attributed_to=case_manager.id_,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    # On the roster too (CM-19-001): a proposal writes a consent row for
    # every participant the case lists (ADR-0122).
    case.add_participant(cm_p)
    dl.create(cm_p)
    dl.save(case)
    return case, case_manager


class TestInviteToEmbargoRecordsIndex:
    """InviteToEmbargoOnCaseReceivedUseCase must populate pending_embargo_proposal_index."""

    def test_invite_populates_pending_embargo_proposal_index(self) -> None:
        """After receiving EP, case.pending_embargo_proposal_index maps embargo → invite."""
        actor_id = "https://example.org/actors/vendor"
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=actor_id,
        )

        actor = make(as_Service, id_=actor_id, name="Vendor")
        dl.create(actor)
        # The vendor is the CASE_MANAGER, so its own proposal is adjudicated
        # here and its index is written (ADR-0115: a replica takes a
        # proposal from the CASE_MANAGER only).
        case, _cm = _make_case_with_case_manager(
            dl, actor_id, manager_id=actor_id
        )

        embargo = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/e1",
            context=case.id_,
            end_time=days_from_now(45),
        )
        dl.create(embargo)

        proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor=actor_id,
            to=[actor_id],
            at=authored_at(),
        )
        raw_event = received_event(proposal, at=dl)
        event = cast(
            InviteToEmbargoOnCaseReceivedEvent,
            raw_event.model_copy(update={"receiving_actor_id": actor_id}),
        )

        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        updated_case = dl.read(case.id_)
        assert isinstance(updated_case, VulnerabilityCase)
        assert (
            proposal.id_
            in updated_case.pending_embargo_proposal_index.values()
        )
        assert embargo.id_ in updated_case.pending_embargo_proposal_index

    def test_invite_index_idempotent(self) -> None:
        """Receiving the same EP twice does not duplicate the index entry."""
        actor_id = "https://example.org/actors/vendor-idem"
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=actor_id,
        )

        actor = make(as_Service, id_=actor_id, name="Vendor")
        dl.create(actor)
        # The vendor is the CASE_MANAGER, so its own proposal is adjudicated
        # here and its index is written (ADR-0115: a replica takes a
        # proposal from the CASE_MANAGER only).
        case, _cm = _make_case_with_case_manager(
            dl, actor_id, manager_id=actor_id
        )

        embargo = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/e_idem",
            context=case.id_,
            end_time=days_from_now(45),
        )
        dl.create(embargo)

        proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor=actor_id,
            to=[actor_id],
            at=authored_at(),
        )
        raw_event = received_event(proposal, at=dl)
        event = cast(
            InviteToEmbargoOnCaseReceivedEvent,
            raw_event.model_copy(update={"receiving_actor_id": actor_id}),
        )

        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        updated_case = dl.read(case.id_)
        assert isinstance(updated_case, VulnerabilityCase)
        assert len(updated_case.pending_embargo_proposal_index) == 1


class TestProposeTriggerRecordsIndex:
    """SvcProposeEmbargoUseCase must populate pending_embargo_proposal_index."""

    def test_propose_trigger_populates_index(self) -> None:
        """After triggering a proposal, case.pending_embargo_proposal_index is populated."""
        from datetime import datetime, timedelta

        from vultron.core.use_cases.triggers.requests import (
            ProposeEmbargoTriggerRequest,
        )

        actor_id = "https://example.org/actors/coordinator"
        # The store belongs to the actor these trees execute as.
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)

        actor = make(as_Service, id_=actor_id, name="Coordinator")
        dl.create(actor)
        # The CASE_MANAGER indexes its own proposal (EP-09-001, EP-09-008).
        case, _cm = _make_case_with_case_manager(
            dl, actor_id, manager_id=actor_id
        )

        end_time = datetime.now(UTC) + timedelta(days=90)
        request = ProposeEmbargoTriggerRequest(
            actor_id=actor_id,
            case_id=case.id_,
            end_time=end_time,
        )
        result = run_in_act(
            SvcProposeEmbargoUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                clock=SystemClock(),
            )
        )

        assert result.activity is not None
        updated_case = dl.read(case.id_)
        assert isinstance(updated_case, VulnerabilityCase)
        assert len(updated_case.pending_embargo_proposal_index) == 1
        proposal_ids = list(
            updated_case.pending_embargo_proposal_index.values()
        )
        assert proposal_ids[0] == activity_of(result)["id"]

    @pytest.mark.spec("EP-09-008")
    def test_non_manager_proposal_is_not_indexed_locally(self) -> None:
        """A non-manager only asks: the manager's relay indexes the proposal."""
        from datetime import datetime, timedelta

        from vultron.core.use_cases.triggers.requests import (
            ProposeEmbargoTriggerRequest,
        )

        actor_id = "https://example.org/actors/finder"
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        dl.create(make(as_Service, id_=actor_id, name="Finder"))
        case, _cm = _make_case_with_case_manager(dl, actor_id)

        run_in_act(
            SvcProposeEmbargoUseCase(
                dl,
                ProposeEmbargoTriggerRequest(
                    actor_id=actor_id,
                    case_id=case.id_,
                    end_time=datetime.now(UTC) + timedelta(days=90),
                ),
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        updated_case = dl.read(case.id_)
        assert isinstance(updated_case, VulnerabilityCase)
        assert updated_case.pending_embargo_proposal_index == {}
        assert updated_case.current_status.em.state == EM.NONE


class TestAcceptRejectFromCoreState:
    """accept/reject trigger use cases must resolve proposal from core state."""

    def _make_proposed_case(
        self, dl: SqliteDataLayer, actor_id: str, actor: as_Service
    ) -> tuple[VulnerabilityCase, EmbargoEvent, as_Invite]:
        """Build a PROPOSED case with index populated, managed by *actor_id*.

        Only the CASE_MANAGER's answer moves the case (EP-09-008).
        """
        case, _cm = _make_case_with_case_manager(
            dl, actor_id, manager_id=actor_id
        )
        embargo = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/e1",
            context=case.id_,
            end_time=days_from_now(45),
        )
        dl.create(embargo)
        proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor=actor_id,
            invitee=actor_id,
            at=authored_at(),
        )
        dl.create(proposal)
        case_obj = dl.read(case.id_)
        assert isinstance(case_obj, VulnerabilityCase)
        propose(case_obj, embargo)
        case_obj.pending_embargo_proposal_index[embargo.id_] = proposal.id_
        dl.save(case_obj)
        write_consent_rows(dl, case_obj)
        return case, embargo, proposal

    def test_accept_uses_core_state_index(self) -> None:
        """SvcAcceptEmbargoUseCase activates embargo using core state (no Invite DL read)."""
        actor_id = "https://example.org/actors/accept-actor"
        # The trigger runs as actor_id, so this is its store.
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        actor = make(as_Service, id_=actor_id, name="AcceptActor")
        dl.create(actor)

        case, _embargo, proposal = self._make_proposed_case(
            dl, actor_id, actor
        )

        request = AcceptEmbargoTriggerRequest(
            actor_id=actor_id,
            case_id=case.id_,
            proposal_id=proposal.id_,
        )
        result = run_in_act(
            SvcAcceptEmbargoUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                clock=SystemClock(),
            )
        )

        assert result.activity is not None
        updated_case = dl.read(case.id_)
        assert isinstance(updated_case, VulnerabilityCase)
        assert updated_case.current_status.em.state == EM.ACTIVE

    @pytest.mark.spec("EP-08-002")
    def test_accept_without_proposal_id_uses_earliest_expiring(self) -> None:
        """No ``proposal_id``: the earliest-expiring open proposal is accepted.

        The counter-proposal (recorded *second*) expires sooner than the
        original, so an arrival-order resolver would activate the superseded
        terms (EP-08-002, ADR-0100, #3470).
        """
        actor_id = "https://example.org/actors/accept-auto"
        # The trigger runs as actor_id, so this is its store.
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        actor = make(as_Service, id_=actor_id, name="AcceptAutoActor")
        dl.create(actor)

        case, original, _original_proposal = self._make_proposed_case(
            dl, actor_id, actor
        )
        counter = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/e2",
            context=case.id_,
            end_time=original.end_time - timedelta(days=10),
        )
        dl.create(counter)
        counter_proposal = em_propose_embargo_activity(
            counter,
            context=case.id_,
            actor=actor_id,
            invitee=actor_id,
            at=authored_at(),
        )
        dl.create(counter_proposal)
        case_obj = dl.read(case.id_)
        assert isinstance(case_obj, VulnerabilityCase)
        propose(case_obj, counter)
        case_obj.pending_embargo_proposal_index[counter.id_] = (
            counter_proposal.id_
        )
        dl.save(case_obj)
        write_consent_rows(dl, case_obj)

        request = AcceptEmbargoTriggerRequest(
            actor_id=actor_id,
            case_id=case.id_,
        )
        result = run_in_act(
            SvcAcceptEmbargoUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                clock=SystemClock(),
            )
        )

        assert result.activity is not None
        updated_case = dl.read(case.id_)
        assert isinstance(updated_case, VulnerabilityCase)
        # The original is still an open proposal over the now-active
        # counter, so the register derives REVISE (ADR-0122).
        assert updated_case.em_state == EM.REVISE
        assert updated_case.active_embargo_id == counter.id_
        assert updated_case.proposed_embargo_ids == [original.id_]
        # The decided proposal left both records; the other stays open.
        assert counter.id_ not in updated_case.pending_embargo_proposal_index
        assert original.id_ in updated_case.pending_embargo_proposal_index

    def test_reject_uses_core_state_index(self) -> None:
        """SvcRejectEmbargoUseCase resolves embargo from core state (no Invite DL read)."""
        actor_id = "https://example.org/actors/reject-actor"
        # The trigger runs as actor_id, so this is its store.
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        actor = make(as_Service, id_=actor_id, name="RejectActor")
        dl.create(actor)

        case, _embargo, proposal = self._make_proposed_case(
            dl, actor_id, actor
        )

        request = RejectEmbargoTriggerRequest(
            actor_id=actor_id,
            case_id=case.id_,
            proposal_id=proposal.id_,
        )
        result = run_in_act(
            SvcRejectEmbargoUseCase(
                dl,
                request,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                clock=SystemClock(),
            )
        )

        assert result.activity is not None
        updated_case = dl.read(case.id_)
        assert isinstance(updated_case, VulnerabilityCase)
        # Owner-reject drives EM to NONE; non-owner records rejection only.
        assert updated_case.current_status.em.state in (EM.NONE, EM.PROPOSED)

    def test_accept_raises_notfound_when_index_empty(self) -> None:
        """SvcAcceptEmbargoUseCase raises VultronNotFoundError when no pending proposal in index."""
        actor_id = "https://example.org/actors/accept-noproposal"
        # The trigger runs as actor_id, so this is its store.
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        actor = make(as_Service, id_=actor_id, name="AcceptNoProposalActor")
        dl.create(actor)

        case, _cm = _make_case_with_case_manager(dl, actor_id)
        # An open proposal the pending-proposal index has no entry for.
        propose(case, f"{case.id_}/embargo_events/unindexed")
        dl.save(case)
        write_consent_rows(dl, case)

        request = AcceptEmbargoTriggerRequest(
            actor_id=actor_id,
            case_id=case.id_,
        )
        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcAcceptEmbargoUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                    clock=SystemClock(),
                )
            )

    def test_reject_raises_notfound_when_index_empty(self) -> None:
        """SvcRejectEmbargoUseCase raises VultronNotFoundError when no pending proposal in index."""
        actor_id = "https://example.org/actors/reject-noproposal"
        # The trigger runs as actor_id, so this is its store.
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
        actor = make(as_Service, id_=actor_id, name="RejectNoProposalActor")
        dl.create(actor)

        case, _cm = _make_case_with_case_manager(dl, actor_id)
        # An open proposal the pending-proposal index has no entry for.
        propose(case, f"{case.id_}/embargo_events/unindexed")
        dl.save(case)
        write_consent_rows(dl, case)

        request = RejectEmbargoTriggerRequest(
            actor_id=actor_id,
            case_id=case.id_,
        )
        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcRejectEmbargoUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                    clock=SystemClock(),
                )
            )


class TestReceivedRejectPrunesOpenProposals:
    """Only the owner's Update(EmbargoEvent{status: REJECTED}) prunes an open
    proposal in the CASE_MANAGER's store (EP-08-003, ADR-0122); every
    Reject(Invite(EmbargoEvent)) is consent, the owner's included (#3470).

    Only the CASE_MANAGER receives an answer (EP-09); a participant replica
    learns it from the committed entry's ledger replay, tested in
    ``test/core/behaviors/sync/nodes/test_embargo_relay_effect.py``.
    """

    _OWNER = "https://example.org/actors/reject-owner"
    _REPLICA = "https://example.org/actors/reject-manager"

    def _replica_with_open_proposal(
        self,
    ) -> tuple[
        SqliteDataLayer,
        VulnerabilityCase,
        EmbargoEvent,
        as_Invite,
        Callable[[str], RejectInviteToEmbargoOnCaseReceivedEvent],
    ]:
        """The CASE_MANAGER's store holding the owner's case with one open proposal."""
        from vultron.wire.as2.factories import em_reject_embargo_activity

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=self._REPLICA)
        dl.create(make(as_Service, id_=self._REPLICA, name="Manager"))
        dl.create(make(as_Service, id_=self._OWNER, name="Owner"))
        case, _cm = _make_case_with_case_manager(
            dl, self._OWNER, manager_id=self._REPLICA
        )
        embargo = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/e1",
            context=case.id_,
            end_time=days_from_now(45),
        )
        dl.create(embargo)
        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=self._OWNER,
            invitee=self._OWNER,
            at=authored_at(),
        )
        dl.create(proposal)
        case_obj = cast(VulnerabilityCase, dl.read(case.id_))
        propose(case_obj, embargo)
        case_obj.pending_embargo_proposal_index = {embargo.id_: proposal.id_}
        dl.save(case_obj)
        write_consent_rows(dl, case_obj)

        def received_reject_by(
            actor_id: str,
        ) -> RejectInviteToEmbargoOnCaseReceivedEvent:
            # Each participant answers the Invite the manager relayed to it
            # (EP-09-002); only the invitee may answer it (EP-09-010).
            relayed = em_propose_embargo_activity(
                embargo=embargo,
                context=case.id_,
                actor=self._REPLICA,
                attributed_to=self._OWNER,
                to=[actor_id],
                id_=f"{case.id_}/embargo_invites/{actor_id.rsplit('/', 1)[-1]}",
                at=authored_at(),
            )
            dl.create(relayed)
            reject = em_reject_embargo_activity(
                proposal=relayed,
                context=case.id_,
                actor=actor_id,
                to=[self._REPLICA],
                at=authored_at(),
            )
            return cast(
                RejectInviteToEmbargoOnCaseReceivedEvent,
                received_event(reject, at=dl).model_copy(
                    update={"receiving_actor_id": self._REPLICA}
                ),
            )

        return dl, case, embargo, proposal, received_reject_by

    def _seat_owner(
        self, dl: SqliteDataLayer, case: VulnerabilityCase
    ) -> None:
        stored = cast(VulnerabilityCase, dl.read(case.id_))
        seed_case_owner_participant(dl, stored, self._OWNER)
        dl.save(stored)

    @pytest.mark.spec("EP-08-003")
    def test_owners_decision_prunes_both_records_in_the_managers_store(
        self,
    ) -> None:
        dl, case, embargo, _proposal, _received_reject_by = (
            self._replica_with_open_proposal()
        )
        self._seat_owner(dl, case)
        decision = reject_embargo_proposal_activity(
            embargo,
            in_reply_to=SEEDED_PROPOSAL_ID,
            context=case.id_,
            actor=self._OWNER,
            to=[self._REPLICA],
            at=authored_at(),
        )
        event = cast(
            RejectEmbargoProposalOnCaseReceivedEvent,
            received_event(decision, at=dl).model_copy(
                update={"receiving_actor_id": self._REPLICA}
            ),
        )

        result = run_in_act(
            RejectEmbargoProposalOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        replica_case = cast(VulnerabilityCase, dl.read(case.id_))
        assert replica_case.proposed_embargo_ids == []
        assert replica_case.pending_embargo_proposal_index == {}

    @pytest.mark.spec("EP-08-003")
    @pytest.mark.spec("MSM-07-004")
    @pytest.mark.spec("MSM-07-013")
    def test_owners_reject_of_an_invite_prunes_nothing(self) -> None:
        dl, case, embargo, proposal, received_reject_by = (
            self._replica_with_open_proposal()
        )
        self._seat_owner(dl, case)

        result = run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                received_reject_by(self._OWNER),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        replica_case = cast(VulnerabilityCase, dl.read(case.id_))
        assert replica_case.proposed_embargo_ids == [embargo.id_]
        assert replica_case.pending_embargo_proposal_index == {
            embargo.id_: proposal.id_
        }

    @pytest.mark.spec("EP-08-003")
    def test_participants_reject_is_consent_and_prunes_nothing(self) -> None:
        dl, case, embargo, proposal, received_reject_by = (
            self._replica_with_open_proposal()
        )
        participant = "https://example.org/actors/reject-participant"
        dl.create(make(as_Service, id_=participant, name="Participant"))
        # A participant on the roster, holding its row for the proposal
        # (ADR-0122): the row its Reject states is written there.
        stored = cast(VulnerabilityCase, dl.read(case.id_))
        seed_case_participant(dl, stored, participant)
        dl.save(stored)

        result = run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                received_reject_by(participant),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.APPLIED
        replica_case = cast(VulnerabilityCase, dl.read(case.id_))
        assert replica_case.proposed_embargo_ids == [embargo.id_]
        assert replica_case.pending_embargo_proposal_index == {
            embargo.id_: proposal.id_
        }


class TestRejectEventCarriesCaseAndEmbargoIds:
    """RejectInviteToEmbargoOnCaseReceivedEvent must carry case_id and embargo_id from
    inner_context/object."""

    def test_reject_event_case_id_from_inner_context(self) -> None:
        """RejectInviteToEmbargoOnCaseReceivedEvent.case_id equals inner_context_id."""
        from vultron.wire.as2.factories import em_reject_embargo_activity

        case_id = "https://example.org/cases/reject-case"
        embargo_id = f"{case_id}/embargo_events/e1"
        actor_id = "https://example.org/actors/rejector"
        proposal_id = f"{case_id}/proposals/p1"

        embargo = make(
            as_EmbargoEvent,
            id_=embargo_id,
            context=case_id,
            end_time=days_from_now(45),
        )
        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case_id,
            actor=actor_id,
            invitee=actor_id,
            id_=proposal_id,
            at=authored_at(),
        )
        reject_activity = em_reject_embargo_activity(
            proposal=proposal,
            context=case_id,
            actor=actor_id,
            at=authored_at(),
        )

        raw_event = received_event(reject_activity)
        event = cast(RejectInviteToEmbargoOnCaseReceivedEvent, raw_event)

        assert event.case_id == case_id
        assert event.embargo_id == embargo_id
        assert event.invite_id == proposal_id

    def test_reject_use_case_uses_event_case_id_not_dl_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """RejectInviteToEmbargoOnCaseReceivedUseCase uses case_id from event, not
        dl.read(invite_id)."""
        from unittest.mock import patch

        from vultron.wire.as2.factories import em_reject_embargo_activity

        actor_id = "https://example.org/actors/rej-actor"
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=actor_id,
        )

        actor = make(as_Service, id_=actor_id, name="RejActor")
        dl.create(actor)
        case, _cm = _make_case_with_case_manager(
            dl, actor_id, manager_id=actor_id
        )
        embargo = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/e1",
            context=case.id_,
            end_time=days_from_now(45),
        )
        dl.create(embargo)
        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=actor_id,
            to=[actor_id],
            at=authored_at(),
        )
        dl.create(proposal)
        # A Reject must name an open proposal (or the active embargo).
        case_obj = cast(VulnerabilityCase, dl.read(case.id_))
        propose(case_obj, embargo)
        dl.save(case_obj)
        write_consent_rows(dl, case_obj)

        reject_activity = em_reject_embargo_activity(
            proposal=proposal,
            context=case.id_,
            actor=actor_id,
            at=authored_at(),
        )
        raw_event = received_event(reject_activity, at=dl)
        event = cast(
            RejectInviteToEmbargoOnCaseReceivedEvent,
            raw_event.model_copy(update={"receiving_actor_id": actor_id}),
        )

        dl_read_calls = []
        original_read = dl.read

        def spy_read(obj_id: str, **kwargs: Any) -> PersistableModel | None:
            dl_read_calls.append(obj_id)
            return original_read(obj_id, **kwargs)

        with patch.object(dl, "read", side_effect=spy_read):
            result = run_in_act(
                RejectInviteToEmbargoOnCaseReceivedUseCase(
                    dl,
                    event,
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                    trigger_activity=TriggerActivityAdapter(dl),
                )
            )
        assert result.disposition is HandlerDisposition.APPLIED

        # The use case takes the case and embargo from the event, never from
        # a re-read of the Invite.  The only read of the recorded Invite is
        # the tree's sender guard looking up its invitee (EP-09-010): the
        # door checks are in the one tree, so nothing reads it ahead of it.
        assert dl_read_calls.count(proposal.id_) == 1, (
            f"dl.read({proposal.id_!r}) was called"
            f" {dl_read_calls.count(proposal.id_)} times — only the sender"
            " guard may read the recorded Invite"
        )

        assert event.case_id == case.id_
        assert event.embargo_id == embargo.id_
