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
"""Tests for embargo proposal, invitation, accept, and reject use cases."""

import logging
from collections.abc import Callable
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
    seed_case_owner_participant,
    seed_store_owner_as_case_manager,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from test.support.embargo_register import propose, write_consent_rows
from test.support.future_dates import days_from_now
from test.support.misrouted_invite import readdressed
from test.support.objects import authored_at, make
from test.support.owner_decision import (
    SEEDED_PROPOSAL_ID,
    index_seeded_proposals,
)
from test.support.received import MakePayload, assert_held_only_as_received
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.ports.datalayer import StorableRecord
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.use_cases.received.embargo import (
    AcceptInviteToEmbargoOnCaseReceivedUseCase,
    ActivateEmbargoOnCaseReceivedUseCase,
    InviteToEmbargoOnCaseReceivedUseCase,
    RejectInviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.core.use_cases.triggers.embargo import SvcAcceptEmbargoUseCase
from vultron.core.use_cases.triggers.requests import (
    AcceptEmbargoTriggerRequest,
)
from vultron.demo.utils import ref_id
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
)
from vultron.wire.as2.factories import (
    activate_embargo_activity,
    em_accept_embargo_activity,
    em_propose_embargo_activity,
    em_reject_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Invite,
    as_Reject,
)


class TestEmbargoProposalLifecycle:
    """Tests for embargo create, invite, accept, and reject use cases."""

    @pytest.mark.spec("DL-06-006")
    @pytest.mark.spec("CLP-10-017")
    def test_invite_to_embargo_on_case_archives_proposal_not_under_its_id(
        self, monkeypatch: pytest.MonkeyPatch, make_payload: Callable[..., Any]
    ) -> None:
        """The received Invite is held only as intake archived it (DL-06-006).

        The store holds no ingress row: nothing is held under the Invite's id
        after the tree runs, the receiver-keyed archive is, and the Invite is
        applied as before.
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://example.org/users/vendor",
        )

        embargo = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/case_em2/embargo_events/e2",
            content="Proposed embargo",
            context="https://example.org/cases/case_em2",
            end_time=days_from_now(45),
        )
        # The vendor's replica receives the CASE_MANAGER's relayed Invite.
        case_manager_id = "https://example.org/users/case-manager"
        case = make(
            VulnerabilityCase,
            id_="https://example.org/cases/case_em2",
            name="Invite Test",
            attributed_to=case_manager_id,
        )
        seed_case_manager_participant(dl, case, case_manager_id)
        dl.create(case)
        proposal = em_propose_embargo_activity(
            embargo,
            context="https://example.org/cases/case_em2",
            actor=case_manager_id,
            to=["https://example.org/users/vendor"],
            id_="https://example.org/cases/case_em2/embargo_proposals/1",
            at=authored_at(),
        )

        event = make_payload(
            proposal,
            receiving_actor_id="https://example.org/users/vendor",
            at=dl,
        )

        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )
        assert result.disposition is HandlerDisposition.APPLIED

        assert_held_only_as_received(dl, proposal.id_)
        assert dl.read(embargo.id_) is not None

    def test_owners_accept_of_an_invite_records_only_its_consent(
        self, monkeypatch: pytest.MonkeyPatch, make_payload: Callable[..., Any]
    ) -> None:
        """accept_invite_to_embargo_on_case activates the embargo on the case (PROPOSED
        → ACTIVE)."""
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://example.org/users/coordinator",
        )
        coordinator_id = "https://example.org/users/coordinator"
        case = make(
            VulnerabilityCase,
            id_="https://example.org/cases/case_em3",
            name="EM Accept Test",
            attributed_to=coordinator_id,
        )
        embargo = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/case_em3/embargo_events/e3",
            content="Embargo",
            context=case.id_,
            end_time=days_from_now(45),
        )
        # Use inline objects (not string IDs) so rehydration skips DataLayer lookup
        proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor="https://example.org/users/vendor",
            to=[coordinator_id],
            id_="https://example.org/cases/case_em3/embargo_proposals/1",
            at=authored_at(),
        )
        # Start from PROPOSED — the standard pre-condition for activation.
        propose(case, embargo)
        # The receiver is the CASE_MANAGER (CM-02-014, BT-17-005).
        seed_store_owner_as_case_manager(dl, case)
        dl.create(case)
        dl.create(embargo)
        dl.create(proposal)

        accept = em_accept_embargo_activity(
            proposal,
            context=case.id_,
            actor=coordinator_id,
            at=authored_at(),
        )
        event = make_payload(accept, receiving_actor_id=coordinator_id, at=dl)

        result = run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.APPLIED

        # Accept(Invite) is the sender's consent, the owner's included; the
        # owner's decision for the case is Update(EmbargoEvent{status: ACTIVE}) (ADR-0122).
        case = dl.read(case.id_)
        assert case is not None
        case = cast(VulnerabilityCase, case)
        assert case.active_embargo is None
        assert case.current_status.em.state == EM.PROPOSED
        assert case.proposed_embargo_ids == [embargo.id_]
        record = dl.read(case.actor_participant_index[coordinator_id])
        assert isinstance(record, CaseParticipant)
        assert record.consent_for(embargo.id_) == EmbargoConsentState.AGREED

    def test_accept_of_an_unrecorded_proposal_changes_nothing(
        self,
        monkeypatch: pytest.MonkeyPatch,
        make_payload: Callable[..., Any],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """An Accept of terms the register never recorded writes nothing.

        Accept(Invite) moves no register entry (ADR-0122), and a consent row
        is only written for an embargo the register holds, so the store stays
        at EM NONE with no row for the unknown terms.
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://example.org/users/coordinator",
        )
        coordinator_id = "https://example.org/users/coordinator"
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_em3_warn",
            name="EM Accept Warn Test",
            attributed_to=coordinator_id,
        )
        embargo = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/case_em3_warn/embargo_events/e3",
            content="Embargo",
            context=case.id_,
            end_time=days_from_now(45),
        )
        proposal = em_propose_embargo_activity(
            embargo,
            context=case,
            actor="https://example.org/users/vendor",
            to=[coordinator_id],
            id_="https://example.org/cases/case_em3_warn/embargo_proposals/1",
            at=authored_at(),
        )
        # The register is empty (EM NONE): the proposal was never recorded.
        # The receiver is the CASE_MANAGER (CM-02-014, BT-17-005).
        seed_store_owner_as_case_manager(dl, case)
        dl.create(case)
        dl.create(embargo)
        dl.create(proposal)

        accept = em_accept_embargo_activity(
            proposal,
            context=case,
            actor=coordinator_id,
            at=authored_at(),
        )
        event = make_payload(accept, receiving_actor_id=coordinator_id, at=dl)

        with caplog.at_level(logging.WARNING):
            run_in_act(
                AcceptInviteToEmbargoOnCaseReceivedUseCase(
                    dl,
                    event,
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                    trigger_activity=TriggerActivityAdapter(dl),
                )
            )

        assert not any(
            "state-sync override" in r.message for r in caplog.records
        )
        case = dl.read(case.id_)
        assert case is not None
        case = cast(VulnerabilityCase, case)
        assert case.em_state == EM.NONE
        assert case.active_embargo_id is None
        assert case.embargo_register == []
        record = dl.read(case.actor_participant_index[coordinator_id])
        assert isinstance(record, CaseParticipant)
        assert record.embargo_consents == []

    def test_accept_invite_to_embargo_records_embargo_on_participant(
        self, monkeypatch: pytest.MonkeyPatch, make_payload: Callable[..., Any]
    ) -> None:
        """accept_invite_to_embargo_on_case records an AGREED consent row.

        The row is for the embargo (CM-10-001, CM-10-002).
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.core.models.case_participant import CaseParticipant
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://example.org/users/coordinator",
        )
        coordinator_id = "https://example.org/users/coordinator"
        case = make(
            VulnerabilityCase,
            id_="https://example.org/cases/case_em5",
            name="EM Accept Participant Test",
            attributed_to=coordinator_id,
        )
        embargo = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/case_em5/embargo_events/e5",
            content="Embargo",
            context=case.id_,
            end_time=days_from_now(45),
        )
        participant = make(
            CaseParticipant,
            id_="https://example.org/cases/case_em5/participants/coord",
            attributed_to=coordinator_id,
            context=case.id_,
            # The receiver is the CASE_MANAGER (CM-02-014, BT-17-005).
            case_roles=[CVDRole.CASE_MANAGER],
        )
        proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor="https://example.org/users/vendor",
            to=[coordinator_id],
            id_="https://example.org/cases/case_em5/embargo_proposals/1",
            at=authored_at(),
        )
        propose(case, embargo)
        # Attached after the proposal, so it holds the proposal's row.
        case.add_participant(participant)
        dl.create(case)
        dl.create(embargo)
        dl.create(participant)
        dl.create(proposal)

        accept = em_accept_embargo_activity(
            proposal,
            context=case.id_,
            actor=coordinator_id,
            at=authored_at(),
        )
        event = make_payload(accept, receiving_actor_id=coordinator_id, at=dl)

        result = run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.APPLIED

        updated_participant = dl.get(id_=participant.id_)
        assert updated_participant is not None
        updated_participant = cast(Any, updated_participant)
        assert updated_participant.consent_for(embargo.id_) == "AGREED"

    @pytest.mark.spec("EP-09-005")
    @pytest.mark.spec("MSM-07-005")
    def test_owners_accept_of_the_embargo_activates_it(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The owner's Update(EmbargoEvent{status: ACTIVE}) activates the proposal.

        The activation is also the owner's agreement, so its row for the
        embargo becomes ACCEPTED (ADR-0122).
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        coordinator_id = "https://example.org/users/coordinator"
        owner_id = "https://example.org/users/vendor"
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=coordinator_id)
        case = make(
            VulnerabilityCase,
            id_="https://example.org/cases/case_em6",
            name="EM Owner Activation Test",
            attributed_to=owner_id,
        )
        embargo = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/case_em6/embargo_events/e6",
            content="Embargo",
            context=case.id_,
            end_time=days_from_now(45),
        )
        propose(case, embargo)
        seed_store_owner_as_case_manager(dl, case)
        seed_case_owner_participant(dl, case, owner_id)
        dl.create(case)
        dl.create(embargo)
        index_seeded_proposals(dl, case.id_)

        activation = activate_embargo_activity(
            embargo,
            in_reply_to=SEEDED_PROPOSAL_ID,
            context=case.id_,
            actor=owner_id,
            to=[coordinator_id],
            at=authored_at(),
        )
        event = make_payload(
            activation, receiving_actor_id=coordinator_id, at=dl
        )

        result = run_in_act(
            ActivateEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.APPLIED, result.reason

        stored = cast(VulnerabilityCase, dl.read(case.id_))
        assert stored.active_embargo_id == embargo.id_
        assert stored.current_status.em.state == EM.ACTIVE
        owner = dl.read(stored.actor_participant_index[owner_id])
        assert isinstance(owner, CaseParticipant)
        assert owner.is_signatory(embargo.id_)

    def test_reject_invite_to_embargo_on_case_ledgers_rejection(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """reject_invite_to_embargo_on_case ledgers without raising."""
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        embargo = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/case_em4/embargo_events/e4",
            content="Embargo",
            context="https://example.org/cases/case_em4",
            end_time=days_from_now(45),
        )
        proposal = em_propose_embargo_activity(
            embargo,
            context="https://example.org/cases/case_em4",
            actor="https://example.org/users/vendor",
            invitee="https://example.org/users/vendor",
            id_="https://example.org/cases/case_em4/embargo_proposals/1",
            at=authored_at(),
        )
        reject = em_reject_embargo_activity(
            proposal,
            context="https://example.org/cases/case_em4",
            actor="https://example.org/users/coordinator",
            at=authored_at(),
        )

        event = make_payload(reject)

        # Neither source of the receiving actor is available here: the event
        # carries no receiving_actor_id and a MagicMock DataLayer cannot say whose
        # store it is. That is unanswerable, so it raises rather than inventing an
        # identity and applying the message to a scratch store (ARCH-15-001).
        # Unreachable in production: the inbox adapter always sets
        # receiving_actor_id, and a real DataLayer always knows its own actor.
        dl = MagicMock()
        with pytest.raises(VultronValidationError, match="receiving actor"):
            run_in_act(
                RejectInviteToEmbargoOnCaseReceivedUseCase(
                    dl, event, **use_case_ports(dl)
                )
            )

    def test_evaluate_embargo_raises_invalid_state_transition_when_em_state_invalid(
        self,
    ) -> None:
        """SvcAcceptEmbargoUseCase raises VultronInvalidStateTransitionError when EM
        state does not allow ACCEPT."""
        import pytest

        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.wire.as2.vocab.base.objects.actors import (
            as_Actor as Actor,
        )
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        # The trigger runs as the vendor, so this is the vendor's store.
        dl = SqliteDataLayer(
            "sqlite:///:memory:", actor_id="https://example.org/users/vendor"
        )
        actor = make(
            Actor, id_="https://example.org/users/vendor", name="Vendor"
        )
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_eval_invalid",
            name="Evaluate Invalid EM State",
            attributed_to=actor.id_,
        )
        embargo = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/case_eval_invalid/embargo_events/e1",
            context=case.id_,
            end_time=days_from_now(45),
        )
        proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor=actor.id_,
            invitee=actor.id_,
            id_="https://example.org/cases/case_eval_invalid/proposals/p1",
            at=authored_at(),
        )
        # EM state is NONE — ACCEPT transition is not valid from NONE.
        dl.create(
            StorableRecord(
                id_=actor.id_,
                type_="Actor",
                data_=actor.model_dump(exclude_none=True, by_alias=True),
            )
        )
        dl.create(case)
        dl.create(embargo)
        dl.create(proposal)

        # The vendor is the CASE_MANAGER, so the trigger reaches the EM-state
        # validation (the test's actual assertion target): a non-manager
        # writes no EM state and only asks (EP-09-008).
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant as CP,
        )

        cm_p = make(
            CP,
            attributed_to=actor.id_,
            context=case.id_,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        dl.create(cm_p)
        case.actor_participant_index[actor.id_] = cm_p.id_
        case.pending_embargo_proposal_index[embargo.id_] = proposal.id_
        dl.save(case)

        request = AcceptEmbargoTriggerRequest(
            actor_id=actor.id_,
            case_id=case.id_,
            proposal_id=proposal.id_,
        )
        with pytest.raises(VultronInvalidStateTransitionError):
            run_in_act(
                SvcAcceptEmbargoUseCase(
                    dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(dl),
                    clock=SystemClock(),
                    **use_case_ports(dl),
                )
            )


# ---------------------------------------------------------------------------
# Helpers shared by PXA guard tests
# ---------------------------------------------------------------------------

_PXA_INELIGIBLE_STATES = [
    "Pxa",
    "pXa",
    "pxA",
    "PXa",
    "PxA",
    "pXA",
    "PXA",
]


def _make_pxa_case(
    dl: SqliteDataLayer,
    case_id: str,
    coordinator_id: str,
    embargo_id: str,
    pxa_state_name: str,
    em_state: EM = EM.PROPOSED,
    to: list[str] | None = None,
) -> tuple[VulnerabilityCase, EmbargoEvent, as_Invite]:
    """Return (case, embargo, proposal) with pxa_state set.

    *to* addresses the proposal; omitted, it goes to *coordinator_id*,
    since an Invite naming no recipient is refused (EP-09-026).
    """
    from vultron.core.states.cs import CS_pxa
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

    case = make(
        VulnerabilityCase,
        id_=case_id,
        name="PXA Guard Test",
        attributed_to=coordinator_id,
    )
    case.append_case_status(ACT_AT, pxa=CS_pxa[pxa_state_name])
    embargo = make(
        as_EmbargoEvent,
        id_=embargo_id,
        content="PXA test embargo",
        context=case_id,
        end_time=days_from_now(45),
    )
    # The register derives *em_state*: PROPOSED holds the embargo as an open
    # proposal, NONE holds no entry.
    if em_state == EM.PROPOSED:
        propose(case, embargo)
    assert case.em_state == em_state
    proposal = em_propose_embargo_activity(
        embargo,
        context=case.id_,
        actor=coordinator_id,
        id_=f"{case_id}/proposals/p1",
        to=to if to is not None and len(to) == 1 else [coordinator_id],
        at=authored_at(),
    )
    if to is not None and len(to) != 1:
        # No factory builds a misrouted Invite (EP-09-010); its target still
        # names the coordinator, so it is an embargo Invite (VAM-05-005).
        proposal = readdressed(proposal, to)
    # The case's CASE_MANAGER is the coordinator: the role is never unfilled
    # (CM-02-014), and a participant's Reject goes to it (PCR-08-001).
    from vultron.wire.as2.vocab.objects.case_participant import (
        as_CaseParticipant,
    )

    manager = make(
        as_CaseParticipant,
        id_=f"{case_id}/participants/coordinator",
        attributed_to=coordinator_id,
        context=case_id,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    dl.create(manager)
    case.case_participants.append(manager.id_)
    case.actor_participant_index[coordinator_id] = manager.id_
    dl.create(case)
    # Every participant holds a row for every register entry (ADR-0122).
    write_consent_rows(dl, case)
    dl.create(embargo)
    dl.create(proposal)
    return case, embargo, proposal


def _sole_queued_reject(dl: SqliteDataLayer) -> as_Reject:
    """Return the one activity queued in *dl*'s outbox, asserting it is a Reject."""
    outbox = dl.outbox_list()
    assert len(outbox) == 1, (
        f"Expected exactly 1 Reject in outbox; got {outbox}"
    )
    reject = dl.read(outbox[0])
    assert reject is not None, "queued Reject must be readable"
    assert getattr(reject, "type_", None) == "Reject"
    assert isinstance(reject, as_Reject)
    return reject


class TestInviteToEmbargoReceivedPxaGuard:
    """EMB-01-002: EP received when P/X/A set — block processing and emit Reject."""

    COORD_ID = "https://example.org/actors/coord-ep-pxa"
    CASE_ID = "https://example.org/cases/c-ep-pxa"
    EMBARGO_ID = f"{CASE_ID}/embargo_events/e1"

    @pytest.mark.spec("CSB-12-002")
    @pytest.mark.spec("CSB-13-003")
    @pytest.mark.parametrize("pxa_state_name", _PXA_INELIGIBLE_STATES)
    def test_pxa_set_blocks_ep_processing(
        self, make_payload: Callable[..., Any], pxa_state_name: str
    ) -> None:
        """invite_to_embargo_on_case does not run BT when P/X/A is set (EMB-01-002)."""
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self.COORD_ID,
        )
        case_id = f"{self.CASE_ID}/{pxa_state_name}"
        embargo_id = f"{case_id}/embargo_events/e1"
        case, _embargo, proposal = _make_pxa_case(
            dl,
            case_id=case_id,
            coordinator_id=self.COORD_ID,
            embargo_id=embargo_id,
            pxa_state_name=pxa_state_name,
            em_state=EM.NONE,
        )

        event = make_payload(proposal, receiving_actor_id=self.COORD_ID, at=dl)
        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl, event, **use_case_ports(dl)
            )
        )
        assert result.disposition is HandlerDisposition.REFUSED
        assert "EMB-01-002" in (result.reason or "")

        # BT was not run: EM state must remain NONE (no PROPOSED transition)
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated is not None
        assert updated.current_status.em.state == EM.NONE

    @pytest.mark.parametrize("pxa_state_name", _PXA_INELIGIBLE_STATES)
    def test_pxa_set_emits_er_when_trigger_activity_provided(
        self, make_payload: Callable[..., Any], pxa_state_name: str
    ) -> None:
        """invite_to_embargo_on_case emits a Reject with P/X/A set (EMB-01-002).

        Only when trigger_activity is available.
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self.COORD_ID,
        )
        case_id = f"{self.CASE_ID}/{pxa_state_name}/er"
        embargo_id = f"{case_id}/embargo_events/e1"
        _case, _embargo, proposal = _make_pxa_case(
            dl,
            case_id=case_id,
            coordinator_id=self.COORD_ID,
            embargo_id=embargo_id,
            pxa_state_name=pxa_state_name,
            em_state=EM.NONE,
        )

        trigger_activity = TriggerActivityAdapter(dl)
        event = make_payload(proposal, receiving_actor_id=self.COORD_ID, at=dl)
        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=trigger_activity,
                **use_case_ports(dl),
            )
        )
        assert result.disposition is HandlerDisposition.REFUSED
        assert "EMB-01-002" in (result.reason or "")

        # The Reject of the Invite must be in the outbox
        _sole_queued_reject(dl)

    @pytest.mark.spec("EP-09-010")
    @pytest.mark.spec("HP-01-005")
    @pytest.mark.parametrize(
        ("to", "count"),
        [([], 0), (["coord", "other"], 2)],
        ids=["no-recipient", "two-recipients"],
    )
    def test_misrouted_ep_on_pxa_case_gets_a_fault_not_an_er(
        self, make_payload: Callable[..., Any], to: list[str], count: int
    ) -> None:
        """A misrouted EP is refused before the P/X/A check answers it.

        EMB-01-002's Reject answers a proposal this receiver was sent; an Invite
        naming no recipient or several is a misrouting (EP-09-026), received
        but not understood, so it is refused with the count and answered with
        a ProcessingFault, never a Reject (MSM-05-001).  Nothing is accepted, so
        EMB-01-002's MUST NOT still holds.
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=self.COORD_ID)
        case_id = f"{self.CASE_ID}/misrouted/{count}"
        recipients = {
            "coord": self.COORD_ID,
            "other": "https://example.org/actors/other-pxa",
        }
        _case, _embargo, proposal = _make_pxa_case(
            dl,
            case_id=case_id,
            coordinator_id=self.COORD_ID,
            embargo_id=f"{case_id}/embargo_events/e1",
            pxa_state_name="Pxa",
            em_state=EM.NONE,
            to=[recipients[name] for name in to],
        )

        event = make_payload(proposal, receiving_actor_id=self.COORD_ID, at=dl)
        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert f"names {count} 'to' recipients" in (result.reason or "")
        assert "EMB-01-002" not in (result.reason or "")
        (queued,) = dl.outbox_list()
        sealed = read_sealed_body_dict(dl, queued)
        assert sealed is not None
        assert sealed["type"] == "Create"
        assert sealed["object"]["type"] == "ProcessingFault"
        assert sealed["object"]["failureClass"].endswith(
            "MisroutedEmbargoInvite"
        )
        assert sealed["object"]["inReplyTo"] == proposal.id_

    def test_pxa_clear_allows_ep_processing(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """invite_to_embargo_on_case runs normally when pxa_state is clear."""
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            # The coordinator receives these, so this is its store.
            actor_id=self.COORD_ID,
        )
        case_id = f"{self.CASE_ID}/clear"
        coordinator_id = self.COORD_ID

        case = make(
            as_VulnerabilityCase,
            id_=case_id,
            name="PXA clear",
            attributed_to=coordinator_id,
        )
        dl.create(case)
        # The CASE_MANAGER role is never unfilled (CM-02-014).
        from vultron.enums.roles import CVDRole
        from vultron.wire.as2.vocab.objects.case_participant import (
            as_CaseParticipant as CP,
        )

        cm_p = make(
            CP,
            attributed_to=coordinator_id,
            context=case_id,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        # On the roster (CM-19-001), so the proposal writes its row (ADR-0122).
        case.add_participant(cm_p)
        dl.create(cm_p)
        dl.save(case)
        embargo = make(
            as_EmbargoEvent,
            id_=f"{case_id}/embargo_events/e1",
            content="clear embargo",
            context=case_id,
            end_time=days_from_now(45),
        )
        dl.create(embargo)
        proposal = em_propose_embargo_activity(
            embargo,
            context=case,
            actor=coordinator_id,
            to=[coordinator_id],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )

        event = make_payload(
            proposal, receiving_actor_id=coordinator_id, at=dl
        )
        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.APPLIED

        # Intake archived the Invite under the receiver's key, and nothing
        # holds it under its own id (CLP-10-017, DL-06-006).
        assert_held_only_as_received(dl, proposal.id_)


class TestAcceptInviteToEmbargoReceivedPxaGuard:
    """EMB-02-004: an Accept of the Invite received when P/X/A is set is refused.

    The receiver records no consent and answers with a Reject of the Invite.
    """

    COORD_ID = "https://example.org/actors/coord-ea-pxa"
    CASE_ID = "https://example.org/cases/c-ea-pxa"

    @pytest.mark.parametrize("pxa_state_name", _PXA_INELIGIBLE_STATES)
    @pytest.mark.spec("CSB-13-003")
    def test_pxa_set_blocks_ea_processing(
        self, make_payload: Callable[..., Any], pxa_state_name: str
    ) -> None:
        """accept_invite_to_embargo_on_case activates no embargo with P/X/A set.

        EMB-02-004.
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self.COORD_ID,
        )
        case_id = f"{self.CASE_ID}/{pxa_state_name}"
        embargo_id = f"{case_id}/embargo_events/e1"
        case, _embargo, proposal = _make_pxa_case(
            dl,
            case_id=case_id,
            coordinator_id=self.COORD_ID,
            embargo_id=embargo_id,
            pxa_state_name=pxa_state_name,
            em_state=EM.PROPOSED,
        )

        accept = em_accept_embargo_activity(
            proposal, context=case.id_, actor=self.COORD_ID, at=authored_at()
        )
        event = make_payload(accept, receiving_actor_id=self.COORD_ID, at=dl)
        result = run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl, event, **use_case_ports(dl)
            )
        )
        assert result.disposition is HandlerDisposition.REFUSED
        assert "EMB-02-004" in (result.reason or "")

        # BT was not run: EM state must remain PROPOSED (not ACTIVE)
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated is not None
        assert updated.current_status.em.state == EM.PROPOSED

    @pytest.mark.parametrize("pxa_state_name", _PXA_INELIGIBLE_STATES)
    def test_pxa_set_emits_er_when_trigger_activity_provided(
        self, make_payload: Callable[..., Any], pxa_state_name: str
    ) -> None:
        """accept_invite_to_embargo_on_case emits a Reject of the Invite (EMB-02-004).

        Only when P/X/A is set.
        """
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self.COORD_ID,
        )
        case_id = f"{self.CASE_ID}/{pxa_state_name}/er"
        embargo_id = f"{case_id}/embargo_events/e1"
        case, _embargo, proposal = _make_pxa_case(
            dl,
            case_id=case_id,
            coordinator_id=self.COORD_ID,
            embargo_id=embargo_id,
            pxa_state_name=pxa_state_name,
            em_state=EM.PROPOSED,
        )

        accept = em_accept_embargo_activity(
            proposal, context=case.id_, actor=self.COORD_ID, at=authored_at()
        )
        trigger_activity = TriggerActivityAdapter(dl)
        event = make_payload(accept, receiving_actor_id=self.COORD_ID, at=dl)
        result = run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=trigger_activity,
                **use_case_ports(dl),
            )
        )
        assert result.disposition is HandlerDisposition.REFUSED
        assert "EMB-02-004" in (result.reason or "")

        # The Reject of the Invite must be in the outbox
        _sole_queued_reject(dl)

    def test_pxa_clear_allows_ea_processing(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """accept_invite_to_embargo_on_case records consent when pxa_state is clear."""
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            # The coordinator receives these, so this is its store.
            actor_id=self.COORD_ID,
        )
        case_id = f"{self.CASE_ID}/clear"
        coordinator_id = self.COORD_ID

        case = make(
            VulnerabilityCase,
            id_=case_id,
            name="PXA clear Accept",
            attributed_to=coordinator_id,
        )
        # The receiver is the CASE_MANAGER (CM-02-014, BT-17-005).
        seed_store_owner_as_case_manager(dl, case)
        embargo = make(
            as_EmbargoEvent,
            id_=f"{case_id}/embargo_events/e1",
            content="clear embargo",
            context=case_id,
            end_time=days_from_now(45),
        )
        propose(case, embargo)
        dl.create(case)
        dl.create(embargo)
        write_consent_rows(dl, case)
        proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor=coordinator_id,
            to=[coordinator_id],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)

        accept = em_accept_embargo_activity(
            proposal, context=case.id_, actor=coordinator_id, at=authored_at()
        )
        event = make_payload(accept, receiving_actor_id=coordinator_id, at=dl)
        result = run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.APPLIED

        # The Accept records the sender's consent and decides nothing
        # (ADR-0122); EM stays PROPOSED.
        updated = cast(VulnerabilityCase, dl.read(case.id_))
        assert updated is not None
        assert updated.current_status.em.state == EM.PROPOSED
        record = dl.read(updated.actor_participant_index[coordinator_id])
        assert isinstance(record, CaseParticipant)
        assert record.consent_for(embargo.id_) == EmbargoConsentState.AGREED


class TestPxaRejectionAttribution:
    """The P/X/A-guard Reject of the Invite is sent as the receiving actor.

    EMB-01-002 / EMB-02-004 name the *receiver* as the actor that emits it:
    this store can only speak for its own actor, and emitting as the subject
    would impersonate it.  An EP is answered only by its invitee (EP-09-010),
    so an EP naming another invitee gets no Reject at all.  In the Accept test the
    accepting actor is both sender and subject, so it tells the receiver apart
    from the accepter but cannot tell "to the sender" apart from "to the
    subject".
    """

    SENDER_ID = "https://example.org/actors/sender-pxa-attr"
    RECEIVER_ID = "https://example.org/actors/receiver-pxa-attr"
    INVITEE_ID = "https://example.org/actors/invitee-pxa-attr"
    CASE_ID = "https://example.org/cases/c-pxa-attr"

    def _dl(self) -> SqliteDataLayer:
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

        return SqliteDataLayer("sqlite:///:memory:", actor_id=self.RECEIVER_ID)

    @pytest.mark.spec("EMB-01-002")
    @pytest.mark.spec("PCR-08-001")
    def test_ep_rejection_is_sent_as_receiver_to_case_manager(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """An EP to this receiver is rejected as it, to the CASE_MANAGER."""
        dl = self._dl()
        case_id = f"{self.CASE_ID}/ep"
        _, _, proposal = _make_pxa_case(
            dl,
            case_id=case_id,
            coordinator_id=self.SENDER_ID,
            embargo_id=f"{case_id}/embargo_events/e1",
            pxa_state_name="Pxa",
            em_state=EM.NONE,
            to=[self.RECEIVER_ID],
        )

        event = make_payload(
            proposal, receiving_actor_id=self.RECEIVER_ID, at=dl
        )
        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        reject = _sole_queued_reject(dl)
        assert ref_id(reject.actor) == self.RECEIVER_ID
        assert [ref_id(r) for r in reject.to or []] == [self.SENDER_ID]

    @pytest.mark.spec("EMB-01-002")
    @pytest.mark.spec("HP-01-005")
    def test_ep_naming_another_invitee_gets_no_er(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """An EP addressed to another actor is refused at the door, unanswered.

        The receiver is neither the sender nor named in ``to``/``cc``, so
        no tree runs and EMB-01-002's Reject duty — which binds only the
        addressee — never arises (ADR-0118, #4132).
        """
        dl = self._dl()
        case_id = f"{self.CASE_ID}/ep-other"
        _, _, proposal = _make_pxa_case(
            dl,
            case_id=case_id,
            coordinator_id=self.SENDER_ID,
            embargo_id=f"{case_id}/embargo_events/e1",
            pxa_state_name="Pxa",
            em_state=EM.NONE,
            to=[self.INVITEE_ID],
        )

        event = make_payload(
            proposal, receiving_actor_id=self.RECEIVER_ID, at=dl
        )
        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        reason = result.reason or ""
        assert "neither the sender nor a recipient" in reason
        assert self.RECEIVER_ID in reason
        assert self.INVITEE_ID in reason
        assert dl.outbox_list() == []

    @pytest.mark.spec("EMB-02-004")
    @pytest.mark.spec("HP-01-038")
    def test_accept_refusal_is_sent_as_receiver_not_accepter(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The invitee's Accept is refused as the receiving actor, to the invitee.

        The receiving actor is the case's CASE_MANAGER here, because
        EMB-02-004's duty is the CASE_MANAGER's and the Accept tree declares
        that path alone (HP-01-038): a store that is not the case's
        CASE_MANAGER is refused at the path stage and answers nothing.  The
        accepter is still a different actor, which is what this pins — the
        Reject is attributed to the receiver, not to the accepter.
        """
        dl = self._dl()
        case_id = f"{self.CASE_ID}/ea"
        case, _, proposal = _make_pxa_case(
            dl,
            case_id=case_id,
            coordinator_id=self.RECEIVER_ID,
            embargo_id=f"{case_id}/embargo_events/e1",
            pxa_state_name="Pxa",
            em_state=EM.PROPOSED,
            # Realism only: the invitee accepts a proposal addressed to it.
            to=[self.INVITEE_ID],
        )
        accept = em_accept_embargo_activity(
            proposal,
            context=case.id_,
            actor=self.INVITEE_ID,
            to=[self.RECEIVER_ID],
            at=authored_at(),
        )

        event = make_payload(
            accept, receiving_actor_id=self.RECEIVER_ID, at=dl
        )
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        reject = _sole_queued_reject(dl)
        assert ref_id(reject.actor) == self.RECEIVER_ID
        assert [ref_id(r) for r in reject.to or []] == [self.INVITEE_ID]


_ANSWERS = {
    "accept": (
        em_accept_embargo_activity,
        AcceptInviteToEmbargoOnCaseReceivedUseCase,
        EmbargoConsentState.AGREED,
    ),
    "reject": (
        em_reject_embargo_activity,
        RejectInviteToEmbargoOnCaseReceivedUseCase,
        EmbargoConsentState.DECLINED,
    ),
}


class _AnsweredInvite:
    """A CASE_MANAGER store in which a participant has answered an Invite.

    The answer was delivered once, so the participant's consent row records
    it, the ledger holds its entry and the outbox its relay.
    """

    COORDINATOR_ID = "https://example.org/users/coordinator"
    VENDOR_ID = "https://example.org/users/vendor"

    def __init__(self, answer: str, make_payload: MakePayload) -> None:
        from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        self._factory, self._use_case, consent = _ANSWERS[answer]
        self._make_payload = make_payload
        self.dl = SqliteDataLayer(
            "sqlite:///:memory:", actor_id=self.COORDINATOR_ID
        )
        case = make(
            VulnerabilityCase,
            id_="https://example.org/cases/case_em_dup",
            name="Duplicate EM Answer Test",
            attributed_to=self.VENDOR_ID,
        )
        embargo = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/case_em_dup/embargo_events/e1",
            content="Embargo",
            context=case.id_,
            end_time=days_from_now(45),
        )
        self._proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor=self.COORDINATOR_ID,
            to=[self.VENDOR_ID],
            id_="https://example.org/cases/case_em_dup/embargo_proposals/1",
            at=authored_at(),
        )
        propose(case, embargo)
        # The receiver is the CASE_MANAGER (CM-02-014, BT-17-005); the
        # sender joins after the proposal, so it holds the proposal's row.
        seed_store_owner_as_case_manager(self.dl, case)
        self._sender_id = seed_case_owner_participant(
            self.dl, case, self.VENDOR_ID
        ).id_
        self._case_id = case.id_
        self.dl.create(case)
        self.dl.create(embargo)
        self.dl.create(self._proposal)

        self.first_answer = self.build_answer()
        self.deliver(self.first_answer)
        record = cast(CaseParticipant, self.dl.read(self._sender_id))
        assert record.consent_for(embargo.id_) == consent
        # The answer commits its entry and queues its relay, so a ledger and
        # outbox left unchanged by a later delivery show it added none.
        assert self.ledger_ids()
        assert self.dl.outbox_list()

    def build_answer(self) -> as_Activity:
        return self._factory(
            self._proposal,
            context=self._case_id,
            actor=self.VENDOR_ID,
            to=[self.COORDINATOR_ID],
            at=authored_at(),
        )

    def deliver(self, activity: as_Activity) -> None:
        event = self._make_payload(
            activity, receiving_actor_id=self.COORDINATOR_ID
        )
        run_in_act(
            self._use_case(
                self.dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(self.dl),
                trigger_activity=TriggerActivityAdapter(self.dl),
            )
        )

    def case_and_sender(self) -> tuple[Any, Any]:
        stored_case = self.dl.read(self._case_id)
        record = self.dl.read(self._sender_id)
        assert stored_case is not None
        assert record is not None
        return stored_case.model_dump(mode="json"), record.model_dump(
            mode="json"
        )

    def ledger_ids(self) -> list[str]:
        return [e.id_ for e in self.dl.list_objects("CaseLedgerEntry")]


@pytest.mark.spec("CM-13-005")
@pytest.mark.parametrize("answer", list(_ANSWERS))
def test_a_redelivered_embargo_answer_has_no_effect(
    make_payload: Callable[..., Any], answer: str
) -> None:
    """Redelivering an answered Accept or Reject changes nothing and sends
    nothing: the case, the sender's record, the ledger and the outbox stay
    as the first delivery left them."""
    store = _AnsweredInvite(answer, make_payload)
    before = (
        store.case_and_sender(),
        store.ledger_ids(),
        store.dl.outbox_list(),
    )

    store.deliver(store.first_answer)

    assert (
        store.case_and_sender(),
        store.ledger_ids(),
        store.dl.outbox_list(),
    ) == before


@pytest.mark.spec("CM-13-009")
@pytest.mark.parametrize("answer", list(_ANSWERS))
def test_a_fresh_repeat_of_an_embargo_answer_changes_no_consent(
    make_payload: Callable[..., Any], answer: str
) -> None:
    """A new Accept or Reject from a participant whose consent already
    records that answer leaves the case and the consent row unchanged."""
    store = _AnsweredInvite(answer, make_payload)
    before = store.case_and_sender()

    store.deliver(store.build_answer())

    assert store.case_and_sender() == before


_CLOSED_CASE = "https://example.org/cases/case_closed_invitee"
_CLOSED_MANAGER = "https://example.org/users/coordinator"
_CLOSED_VENDOR = "https://example.org/users/vendor"


def _closed_invitee_store(closed: bool) -> tuple[Any, Any, Any, str]:
    """The CASE_MANAGER's store: an open embargo Invite to a vendor.

    When *closed*, the vendor left the case (RM ``CLOSED``) while the Invite
    was open.  Returns the store, the Invite, the vendor's record id and the
    embargo id.
    """
    from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
    from vultron.core.models.dimensions import RmDimension
    from vultron.core.models.participant_status import ParticipantStatus
    from vultron.core.states.rm import RM
    from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CLOSED_MANAGER)
    case = make(
        VulnerabilityCase,
        id_=_CLOSED_CASE,
        name="Closed invitee",
        attributed_to=_CLOSED_MANAGER,
    )
    embargo = make(
        as_EmbargoEvent,
        id_=f"{_CLOSED_CASE}/embargo_events/e1",
        content="Embargo",
        context=case.id_,
        end_time=days_from_now(45),
    )
    manager = make(
        CaseParticipant,
        id_=f"{_CLOSED_CASE}/participants/coord",
        attributed_to=_CLOSED_MANAGER,
        context=case.id_,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    vendor = make(
        CaseParticipant,
        id_=f"{_CLOSED_CASE}/participants/vendor",
        attributed_to=_CLOSED_VENDOR,
        context=case.id_,
        case_roles=[CVDRole.VENDOR],
    )
    if closed:
        vendor.participant_statuses.append(
            make(
                ParticipantStatus,
                context=case.id_,
                attributed_to=_CLOSED_VENDOR,
                rm=RmDimension(state=RM.CLOSED),
            )
        )
    invite = em_propose_embargo_activity(
        embargo,
        context=case.id_,
        actor=_CLOSED_MANAGER,
        to=[_CLOSED_VENDOR],
        id_=f"{_CLOSED_CASE}/embargo_proposals/1",
        at=authored_at(),
    )
    propose(case, embargo)
    case.add_participant(manager)
    case.add_participant(vendor)
    for record in (case, embargo, manager, vendor, invite):
        dl.create(record)
    return dl, invite, vendor.id_, embargo.id_


@pytest.mark.spec("CM-23-018")
@pytest.mark.spec("EP-09-010")
@pytest.mark.parametrize(
    ("build", "use_case"),
    [
        (
            em_accept_embargo_activity,
            AcceptInviteToEmbargoOnCaseReceivedUseCase,
        ),
        (
            em_reject_embargo_activity,
            RejectInviteToEmbargoOnCaseReceivedUseCase,
        ),
    ],
    ids=["accept", "reject"],
)
def test_a_closed_invitees_embargo_answer_is_refused(
    build: Callable[..., Any],
    use_case: type[
        AcceptInviteToEmbargoOnCaseReceivedUseCase
        | RejectInviteToEmbargoOnCaseReceivedUseCase
    ],
    make_payload: Callable[..., Any],
) -> None:
    """A participant that left the case answers no embargo Invite.

    Its answer is REFUSED before any write: no consent recorded, no ledger
    entry and nothing sent (CM-23-018).
    """
    dl, invite, vendor_id, embargo_id = _closed_invitee_store(closed=True)
    consent_before = cast(Any, dl.read(vendor_id)).consent_for(embargo_id)
    entries_before = len(dl.list_objects("CaseLedgerEntry"))
    event = make_payload(
        build(
            invite,
            context=_CLOSED_CASE,
            actor=_CLOSED_VENDOR,
            to=[_CLOSED_MANAGER],
            at=authored_at(),
        ),
        receiving_actor_id=_CLOSED_MANAGER,
        at=dl,
    )

    result = run_in_act(
        use_case(
            dl,
            event,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED, result.reason
    assert "CM-23-018" in (result.reason or "")
    assert cast(Any, dl.read(vendor_id)).consent_for(embargo_id) == (
        consent_before
    )
    assert len(dl.list_objects("CaseLedgerEntry")) == entries_before
    assert list(dl.outbox_list()) == []


@pytest.mark.spec("CM-23-018")
@pytest.mark.parametrize(
    ("build", "use_case"),
    [
        (
            em_accept_embargo_activity,
            AcceptInviteToEmbargoOnCaseReceivedUseCase,
        ),
        (
            em_reject_embargo_activity,
            RejectInviteToEmbargoOnCaseReceivedUseCase,
        ),
    ],
    ids=["accept", "reject"],
)
def test_an_open_invitees_embargo_answer_is_not_refused(
    build: Callable[..., Any],
    use_case: type[
        AcceptInviteToEmbargoOnCaseReceivedUseCase
        | RejectInviteToEmbargoOnCaseReceivedUseCase
    ],
    make_payload: Callable[..., Any],
) -> None:
    """Control: the same answer from the vendor before it leaves is acted on."""
    dl, invite, _vendor_id, _embargo_id = _closed_invitee_store(closed=False)
    event = make_payload(
        build(
            invite,
            context=_CLOSED_CASE,
            actor=_CLOSED_VENDOR,
            to=[_CLOSED_MANAGER],
            at=authored_at(),
        ),
        receiving_actor_id=_CLOSED_MANAGER,
        at=dl,
    )

    result = run_in_act(
        use_case(
            dl,
            event,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
            trigger_activity=TriggerActivityAdapter(dl),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
