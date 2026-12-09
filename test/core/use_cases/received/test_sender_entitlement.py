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
"""Marker tests for the received-side sender-entitlement rules (ADR-0115).

ADR-0115 (``docs/adr/0115-received-handlers-check-sender-entitlement.md``)
and HP-01-006 require a received handler to establish that the *sender* of
an activity is entitled to make its assertion before any write, outbound
activity or ledger commit, and to report ``REFUSED`` when it cannot.  The
receiver's own role (the CASE_MANAGER gate, BT-17-001) never satisfies it.

Each test below sends an activity from an unentitled sender to the real
received use case, with every other precondition for the effect in place,
and asserts ``REFUSED`` with no protocol effect.  None of these handlers
checks its sender yet, so each test is a strict ``xfail``: the handler
applies the change.  The implementation issue that adds a handler's sender
check removes that test's ``xfail`` marker (tracked by #3733).
"""

from collections.abc import Callable
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from test.core.use_cases.received.actor.test_offer_case_participant import (
    CASE_ACTOR_ID as RECOMMEND_CASE_MANAGER_ID,
    CASE_ID as RECOMMEND_CASE_ID,
    CASE_OWNER_ID as RECOMMEND_CASE_OWNER_ID,
    _build_offer_activity,
    _case_ref,
    _seed_dl_for_case_actor,
)
from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
    seed_case_owner_participant,
    seed_case_participant,
    seed_inert_invitee,
    seed_store_owner_as_case_manager,
)
from test.core.use_cases.received.test_case_proposal import (
    _VENDOR_URI,
    _make_proposal,
    _seed_vendor_link,
)
from test.core.use_cases.received.test_reject_sync import (
    CASE_ACTOR_URI as SYNC_CASE_MANAGER_ID,
    CASE_URI as SYNC_CASE_ID,
    _make_entry,
    _make_reject_event,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_announce import announced_activation
from test.support.embargo_register import (
    activate,
    propose,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.owner_decision import (
    seeded_activation,
    seeded_proposal_rejection,
)
from test.support.received import case_stub, received_event
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.sender_entitlement import SenderEntitlementKind
from vultron.core.models._helpers import _as_id
from vultron.core.models.base import CoreObject
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.events.actor import (
    AcceptOfferCaseParticipantReceivedEvent,
    OfferCaseParticipantReceivedEvent,
    RejectOfferCaseParticipantReceivedEvent,
)
from vultron.core.models.replication_state import VultronReplicationState
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.participants.ownership_offer import ownership_offer_id
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import EmbargoConsentState
from vultron.core.use_cases.received.actor.invite import (
    AcceptInviteActorToCaseReceivedUseCase,
    RejectInviteActorToCaseReceivedUseCase,
)
from vultron.core.use_cases.received.actor.offer_case_participant import (
    AcceptOfferCaseParticipantReceivedUseCase,
    OfferCaseParticipantReceivedUseCase,
    RejectOfferCaseParticipantReceivedUseCase,
)
from vultron.core.use_cases.received.actor.ownership import (
    AcceptCaseOwnershipTransferReceivedUseCase,
    OfferCaseOwnershipTransferReceivedUseCase,
    RejectCaseOwnershipTransferReceivedUseCase,
)
from vultron.core.use_cases.received.case.lifecycle import (
    AddReportToCaseReceivedUseCase,
)
from vultron.core.use_cases.received.case_proposal import (
    AcceptCaseProposalReceivedUseCase,
    RejectCaseProposalReceivedUseCase,
)
from vultron.core.use_cases.received.embargo import (
    AcceptInviteToEmbargoOnCaseReceivedUseCase,
    ActivateEmbargoOnCaseReceivedUseCase,
    AnnounceEmbargoActivationReceivedUseCase,
    InviteToEmbargoOnCaseReceivedUseCase,
    RejectEmbargoProposalOnCaseReceivedUseCase,
    RejectInviteToEmbargoOnCaseReceivedUseCase,
    TerminateEmbargoOnCaseReceivedUseCase,
)
from vultron.core.use_cases.received.note import (
    RemoveNoteFromCaseReceivedUseCase,
)
from vultron.core.use_cases.received.sync import (
    RejectLedgerEntryReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    accept_case_ownership_transfer_activity,
    accept_case_participant_offer_activity,
    add_report_to_case_activity,
    em_accept_embargo_activity,
    em_propose_embargo_activity,
    em_reject_embargo_activity,
    offer_case_ownership_transfer_activity,
    reject_case_ownership_transfer_activity,
    reject_case_participant_offer_activity,
    rm_accept_invite_to_case_activity,
    rm_invite_to_case_activity,
    rm_reject_invite_to_case_activity,
    terminate_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Invite,
    as_Offer,
    as_Reject,
    as_Remove,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.examples._base import gen_report
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: The receiving store's owner, seeded as the case's CASE_MANAGER, so every
#: receiver-side gate passes and only the sender check can refuse.
_CASE_MANAGER_ID = "https://example.org/actors/case-manager"
_OWNER_ID = "https://example.org/actors/case-owner"
#: An actor with no standing for any of the assertions below.
_IMPOSTOR_ID = "https://example.org/actors/impostor"
#: A plain participant: on the roster, but with no standing for the embargo
#: activities that need the Case Owner or the CASE_MANAGER.
_BYSTANDER_ID = "https://example.org/actors/bystander"


@pytest.fixture
def cm_store() -> SqliteDataLayer:
    """The CASE_MANAGER's own store (the case is seeded by each test)."""
    return SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_MANAGER_ID)


@pytest.fixture
def owned_case(cm_store: SqliteDataLayer) -> as_VulnerabilityCase:
    """A case owned by ``_OWNER_ID`` and managed by the store's owner."""
    case = make(
        as_VulnerabilityCase,
        id_="https://example.org/cases/sender-entitlement",
        name="Sender entitlement",
        attributed_to=_OWNER_ID,
    )
    seed_store_owner_as_case_manager(cm_store, case)
    return case


def _reload_case(dl: SqliteDataLayer, case_id: str) -> VulnerabilityCase:
    case = dl.read(case_id)
    assert isinstance(case, VulnerabilityCase)
    return case


def _ref_id(ref: str | CoreObject) -> str:
    return ref if isinstance(ref, str) else ref.id_


def _report_id(report: object) -> str:
    report_id = getattr(report, "id_", None)
    assert isinstance(report_id, str)
    return report_id


_TRANSFEREE_ID = "https://example.org/actors/transferee"


def _record_ownership_offer(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    offer_id: str,
) -> as_Offer:
    """The CASE_MANAGER makes and ledgers an Offer naming ``_TRANSFEREE_ID``.

    The owner proposes it (ADR-0148); the owner holds ``CASE_OWNER`` on the
    roster, since only it may propose (CM-21-019), and the transferee is an
    active participant, since only one may be offered the case (CM-21-021).
    Returns the Offer the CASE_MANAGER made, the one the transferee answers.
    """
    seed_case_owner_participant(cm_store, owned_case, _OWNER_ID)
    seed_case_participant(cm_store, owned_case, _TRANSFEREE_ID)
    cm_store.create(owned_case)
    proposal = offer_case_ownership_transfer_activity(
        owned_case,
        target=make(as_Actor, id_=_TRANSFEREE_ID),
        actor=_OWNER_ID,
        to=[_CASE_MANAGER_ID],
        id_=offer_id,
        at=authored_at(),
    )
    recorded = run_in_act(
        OfferCaseOwnershipTransferReceivedUseCase(
            cm_store,
            make_payload(
                proposal, receiving_actor_id=_CASE_MANAGER_ID, at=cm_store
            ),
            trigger_activity=TriggerActivityAdapter(cm_store),
            sync_port=SyncActivityAdapter(cm_store),
            wire_render_port=As2WireRenderAdapter(),
        )
    )
    assert recorded.disposition is HandlerDisposition.APPLIED
    offer = cm_store.read(
        ownership_offer_id(
            _CASE_MANAGER_ID, owned_case.id_, offer_id, _OWNER_ID
        )
    )
    assert isinstance(offer, as_Offer)
    return offer


def _reject_ownership_offer(
    cm_store: SqliteDataLayer,
    make_payload: Callable[..., Any],
    offer: as_Offer,
    sender: str,
) -> HandlerResult:
    """*sender* declines *offer* at the CASE_MANAGER."""
    event = make_payload(
        reject_case_ownership_transfer_activity(
            offer, actor=sender, to=[_CASE_MANAGER_ID], at=authored_at()
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )
    return run_in_act(
        RejectCaseOwnershipTransferReceivedUseCase(
            cm_store,
            event,
            sync_port=SyncActivityAdapter(cm_store),
            wire_render_port=As2WireRenderAdapter(),
        )
    )


@pytest.mark.spec("CM-21-011")
@pytest.mark.spec("HP-01-006")
@pytest.mark.spec("HP-01-018")
def test_ownership_accept_from_non_transferee_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """The recorded Offer names another transferee; the impostor accepts it."""
    offer = _record_ownership_offer(
        cm_store,
        owned_case,
        make_payload,
        "https://example.org/activities/offer-ownership-se",
    )
    entries_before = list(cm_store.list_objects("CaseLedgerEntry"))
    outbox_before = cm_store.outbox_list()
    event = make_payload(
        accept_case_ownership_transfer_activity(
            offer, actor=_IMPOSTOR_ID, to=[_CASE_MANAGER_ID], at=authored_at()
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )

    result = run_in_act(
        AcceptCaseOwnershipTransferReceivedUseCase(
            cm_store,
            event,
            sync_port=SyncActivityAdapter(cm_store),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert result.reason is not None
    assert "is not the transferee" in result.reason
    assert _reload_case(cm_store, owned_case.id_).attributed_to == _OWNER_ID
    # No ledger commit and nothing sent for the refused Accept.
    assert list(cm_store.list_objects("CaseLedgerEntry")) == entries_before
    assert cm_store.outbox_list() == outbox_before


_REJECTED_OFFER_ID = "https://example.org/activities/offer-ownership-se-reject"


@pytest.mark.spec("CM-21-013")
@pytest.mark.spec("HP-01-006")
def test_ownership_reject_from_non_transferee_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """The recorded Offer names another transferee; the impostor declines it."""
    offer = _record_ownership_offer(
        cm_store, owned_case, make_payload, _REJECTED_OFFER_ID
    )
    entries_before = list(cm_store.list_objects("CaseLedgerEntry"))
    outbox_before = cm_store.outbox_list()

    result = _reject_ownership_offer(
        cm_store, make_payload, offer, _IMPOSTOR_ID
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert result.reason is not None
    assert "is not the transferee" in result.reason
    # No ledger commit and nothing sent for the refused Reject: the Offer
    # stays open.
    assert cm_store.outbox_list() == outbox_before
    assert list(cm_store.list_objects("CaseLedgerEntry")) == entries_before


@pytest.mark.spec("CM-21-013")
def test_ownership_reject_from_the_named_transferee_is_not_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """The sender check refuses impostors only, not the transferee it names."""
    offer = _record_ownership_offer(
        cm_store, owned_case, make_payload, _REJECTED_OFFER_ID
    )

    result = _reject_ownership_offer(
        cm_store, make_payload, offer, _TRANSFEREE_ID
    )

    assert result.disposition is HandlerDisposition.APPLIED


@pytest.mark.spec("CM-11-017")
def test_accept_of_unrecorded_invite_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """The CASE_MANAGER never sent or recorded the Invite being accepted."""
    cm_store.create(owned_case)
    invite = rm_invite_to_case_activity(
        make(as_Actor, id_=_IMPOSTOR_ID),
        case=case_stub(owned_case.id_),
        roles=[CVDRole.VENDOR],
        actor=_OWNER_ID,
        id_=f"{owned_case.id_}/invitations/forged",
        at=authored_at(),
    )
    event = make_payload(
        rm_accept_invite_to_case_activity(
            invite, actor=_IMPOSTOR_ID, to=[_CASE_MANAGER_ID], at=authored_at()
        ),
        at=cm_store,
    )

    result = run_in_act(
        AcceptInviteActorToCaseReceivedUseCase(
            cm_store,
            event,
            sync_port=MagicMock(),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "is not the invitee" in (result.reason or "")
    case = _reload_case(cm_store, owned_case.id_)
    assert _IMPOSTOR_ID not in case.actor_participant_index
    assert cm_store.outbox_list() == []


@pytest.mark.spec("CM-11-047")
def test_accept_of_invite_takes_roles_from_recorded_invite(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """The invitee's reply embeds a copy of its Invite with a forged role."""
    invitee_id = "https://example.org/actors/invitee"
    invite_id = f"{owned_case.id_}/invitations/recorded"
    # The recorded Invite's roles are on the inert record it created.
    seed_inert_invitee(cm_store, owned_case, invitee_id, [CVDRole.VENDOR])
    cm_store.create(owned_case)
    cm_store.create(
        rm_invite_to_case_activity(
            make(as_Actor, id_=invitee_id),
            case=case_stub(owned_case.id_),
            roles=[CVDRole.VENDOR],
            to=[invitee_id],
            actor=_CASE_MANAGER_ID,
            id_=invite_id,
            at=authored_at(),
        )
    )
    forged = rm_invite_to_case_activity(
        make(as_Actor, id_=invitee_id),
        case=case_stub(owned_case.id_),
        roles=[CVDRole.VENDOR, CVDRole.CASE_OWNER],
        actor=_OWNER_ID,
        id_=invite_id,
        at=authored_at(),
    )
    event = make_payload(
        rm_accept_invite_to_case_activity(
            forged, actor=invitee_id, to=[_CASE_MANAGER_ID], at=authored_at()
        ),
        at=cm_store,
    )

    run_in_act(
        AcceptInviteActorToCaseReceivedUseCase(
            cm_store,
            event,
            sync_port=MagicMock(),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(cm_store),
        )
    )

    case = _reload_case(cm_store, owned_case.id_)
    participant = cm_store.read(case.actor_participant_index[invitee_id])
    assert isinstance(participant, CaseParticipant)
    assert CVDRole.CASE_OWNER not in participant.case_roles
    assert participant.case_roles == [CVDRole.VENDOR]


_INVITEE_ID = "https://example.org/actors/invitee"


def _record_stub_invite(
    cm_store: SqliteDataLayer,
    case: VulnerabilityCase,
    invitee_id: str = _INVITEE_ID,
    suffix: str = "rec",
) -> as_Invite:
    """The stub Invite the CASE_MANAGER sent and recorded, addressed to the invitee."""
    invite = rm_invite_to_case_activity(
        make(as_Actor, id_=invitee_id),
        case=case_stub(case.id_),
        roles=[CVDRole.VENDOR],
        to=[invitee_id],
        actor=_CASE_MANAGER_ID,
        id_=f"{case.id_}/invitations/{suffix}",
        at=authored_at(),
    )
    cm_store.create(invite)
    return invite


@pytest.mark.spec("CM-11-017")
@pytest.mark.spec("HP-01-006")
@pytest.mark.parametrize("sender", [_IMPOSTOR_ID, _OWNER_ID])
def test_accept_from_a_sender_that_is_not_the_recorded_invitee_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    sender: str,
) -> None:
    """A third party echoes the real Invite; nobody is admitted."""
    cm_store.create(owned_case)
    invite = _record_stub_invite(cm_store, owned_case)
    event = make_payload(
        rm_accept_invite_to_case_activity(
            invite, actor=sender, to=[_CASE_MANAGER_ID], at=authored_at()
        ),
        at=cm_store,
    )
    entries_before = len(cm_store.list_objects("CaseLedgerEntry"))

    result = run_in_act(
        AcceptInviteActorToCaseReceivedUseCase(
            cm_store,
            event,
            sync_port=MagicMock(),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "is not the invitee" in (result.reason or "")
    # The reason names only the sender's own standing, never the invitee,
    # since it may reach a participant sender as a refusal notice
    # (CLP-05-010, ADR-0141).
    assert _INVITEE_ID not in (result.reason or "")
    case = _reload_case(cm_store, owned_case.id_)
    assert sender not in case.actor_participant_index
    assert _INVITEE_ID not in case.actor_participant_index
    assert cm_store.outbox_list() == []
    assert len(cm_store.list_objects("CaseLedgerEntry")) == entries_before


@pytest.mark.spec("CM-11-017")
@pytest.mark.spec("HP-01-006")
def test_accept_of_an_invite_recorded_for_another_case_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """The invitee cannot carry a recorded Invite's roles into another case."""
    cm_store.create(owned_case)
    other_case_id = "https://example.org/cases/another-case"
    other_invite = rm_invite_to_case_activity(
        make(as_Actor, id_=_INVITEE_ID),
        case=case_stub(other_case_id),
        roles=[CVDRole.VENDOR],
        to=[_INVITEE_ID],
        actor=_CASE_MANAGER_ID,
        id_=f"{other_case_id}/invitations/rec",
        at=authored_at(),
    )
    cm_store.create(other_invite)
    forged = rm_invite_to_case_activity(
        make(as_Actor, id_=_INVITEE_ID),
        case=case_stub(owned_case.id_),
        roles=[CVDRole.VENDOR],
        to=[_INVITEE_ID],
        actor=_OWNER_ID,
        id_=other_invite.id_,
        at=authored_at(),
    )
    event = make_payload(
        rm_accept_invite_to_case_activity(
            forged, actor=_INVITEE_ID, to=[_CASE_MANAGER_ID], at=authored_at()
        ),
        at=cm_store,
    )

    result = run_in_act(
        AcceptInviteActorToCaseReceivedUseCase(
            cm_store,
            event,
            sync_port=MagicMock(),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "is for case" in (result.reason or "")
    case = _reload_case(cm_store, owned_case.id_)
    assert _INVITEE_ID not in case.actor_participant_index
    assert cm_store.outbox_list() == []


@pytest.mark.spec("CM-11-017")
@pytest.mark.spec("HP-01-006")
def test_accept_of_an_invite_the_case_manager_did_not_issue_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """A stored Invite the CASE_MANAGER did not send admits no one."""
    cm_store.create(owned_case)
    invite = rm_invite_to_case_activity(
        make(as_Actor, id_=_IMPOSTOR_ID),
        case=case_stub(owned_case.id_),
        roles=[CVDRole.VENDOR],
        to=[_IMPOSTOR_ID],
        actor=_IMPOSTOR_ID,
        id_=f"{owned_case.id_}/invitations/self-issued",
        at=authored_at(),
    )
    cm_store.create(invite)
    event = make_payload(
        rm_accept_invite_to_case_activity(
            invite, actor=_IMPOSTOR_ID, to=[_CASE_MANAGER_ID], at=authored_at()
        ),
        at=cm_store,
    )
    entries_before = len(cm_store.list_objects("CaseLedgerEntry"))

    result = run_in_act(
        AcceptInviteActorToCaseReceivedUseCase(
            cm_store,
            event,
            sync_port=MagicMock(),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "was not issued by this CASE_MANAGER" in (result.reason or "")
    case = _reload_case(cm_store, owned_case.id_)
    assert _IMPOSTOR_ID not in case.actor_participant_index
    assert cm_store.outbox_list() == []
    assert len(cm_store.list_objects("CaseLedgerEntry")) == entries_before


@pytest.mark.spec("CM-11-017")
@pytest.mark.spec("CLP-05-010")
def test_the_refusal_of_another_actors_invite_does_not_name_its_issuer(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """The reason may reach the invitee as a notice, so it names no issuer."""
    issuer_id = "https://example.org/actors/former-case-manager"
    cm_store.create(owned_case)
    invite = rm_invite_to_case_activity(
        make(as_Actor, id_=_IMPOSTOR_ID),
        case=case_stub(owned_case.id_),
        roles=[CVDRole.VENDOR],
        to=[_IMPOSTOR_ID],
        actor=issuer_id,
        id_=f"{owned_case.id_}/invitations/other-issuer",
        at=authored_at(),
    )
    cm_store.create(invite)
    event = make_payload(
        rm_accept_invite_to_case_activity(
            invite, actor=_IMPOSTOR_ID, to=[_CASE_MANAGER_ID], at=authored_at()
        ),
        at=cm_store,
    )

    result = run_in_act(
        AcceptInviteActorToCaseReceivedUseCase(
            cm_store,
            event,
            sync_port=MagicMock(),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "was not issued by this CASE_MANAGER" in (result.reason or "")
    assert issuer_id not in (result.reason or "")


@pytest.mark.spec("CM-11-017")
@pytest.mark.spec("HP-01-006")
@pytest.mark.parametrize("recorded", [True, False])
def test_reject_from_a_sender_that_is_not_the_recorded_invitee_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    recorded: bool,
) -> None:
    """The same sender check applies to
    Reject(Invite(VulnerabilityCase preview)[target=Actor]).
    """
    cm_store.create(owned_case)
    if recorded:
        invite = _record_stub_invite(cm_store, owned_case)
    else:
        invite = rm_invite_to_case_activity(
            make(as_Actor, id_=_IMPOSTOR_ID),
            case=case_stub(owned_case.id_),
            roles=[CVDRole.VENDOR],
            to=[_IMPOSTOR_ID],
            actor=_OWNER_ID,
            id_=f"{owned_case.id_}/invitations/forged",
            at=authored_at(),
        )
    event = make_payload(
        rm_reject_invite_to_case_activity(
            invite, actor=_IMPOSTOR_ID, to=[_CASE_MANAGER_ID], at=authored_at()
        ),
        at=cm_store,
    )

    result = run_in_act(
        RejectInviteActorToCaseReceivedUseCase(
            cm_store,
            event,
            sync_port=MagicMock(),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "is not the invitee" in (result.reason or "")
    case = _reload_case(cm_store, owned_case.id_)
    assert _IMPOSTOR_ID not in case.actor_participant_index
    assert cm_store.outbox_list() == []


@pytest.mark.spec("CM-16-019")
@pytest.mark.spec("HP-01-006")
@pytest.mark.spec("CM-02-005")
def test_recommendation_accept_from_non_owner_is_refused() -> None:
    """The Accept comes from a participant that is not the Case Owner.

    Seeding the sender as a participant shows the check is about ownership,
    not case membership.
    """
    dl, _ = _seed_dl_for_case_actor()
    _seed_impostor_participant(dl)
    accept = accept_case_participant_offer_activity(
        _build_offer_activity(),
        target=_case_ref(RECOMMEND_CASE_ID),
        actor=_IMPOSTOR_ID,
        to=[RECOMMEND_CASE_MANAGER_ID],
        at=authored_at(),
    )
    event = cast(
        AcceptOfferCaseParticipantReceivedEvent, received_event(accept, at=dl)
    )

    result = run_in_act(
        AcceptOfferCaseParticipantReceivedUseCase(
            dl,
            event,
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "Case Owner" in (result.reason or "")
    # A participant is told why, and nothing else is sent (CLP-05-010).
    _assert_notified_only(dl, _IMPOSTOR_ID)


def _seed_impostor_participant(dl: SqliteDataLayer) -> None:
    """Make the impostor a plain participant of the recommendation's case."""
    case = _reload_case(dl, RECOMMEND_CASE_ID)
    seed_case_participant(dl, case, _IMPOSTOR_ID, [CVDRole.VENDOR])
    dl.save(case)


@pytest.mark.spec("CM-16-019")
@pytest.mark.spec("HP-01-006")
@pytest.mark.spec("CM-02-005")
def test_recommendation_reject_from_non_owner_is_refused() -> None:
    """The Reject comes from a participant that is not the Case Owner.

    The recommender must not be told the recommendation was rejected by
    someone with no standing to decide it.
    """
    dl, _ = _seed_dl_for_case_actor()
    _seed_impostor_participant(dl)
    reject = reject_case_participant_offer_activity(
        _build_offer_activity(),
        target=_case_ref(RECOMMEND_CASE_ID),
        actor=_IMPOSTOR_ID,
        to=[RECOMMEND_CASE_MANAGER_ID],
        at=authored_at(),
    )
    event = cast(
        RejectOfferCaseParticipantReceivedEvent, received_event(reject, at=dl)
    )

    result = run_in_act(
        RejectOfferCaseParticipantReceivedUseCase(
            dl,
            event,
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "Case Owner" in (result.reason or "")
    # Only the impostor, a participant, is told why; the recommender is not
    # (CLP-05-010).
    _assert_notified_only(dl, _IMPOSTOR_ID)
    assert dl.list_objects("CaseLedgerEntry") == []


@pytest.mark.spec("CM-16-004")
@pytest.mark.spec("HP-01-006")
def test_offer_case_participant_from_non_case_manager_is_refused() -> None:
    """The Case Owner receives an Offer(CaseParticipant) a stranger sent.

    Only the CASE_MANAGER forwards a recommendation to the owner (CM-16-004),
    so an Offer from any other actor is not the owner's to decide.
    """
    dl = SqliteDataLayer(
        "sqlite:///:memory:", actor_id=RECOMMEND_CASE_OWNER_ID
    )
    case = make(
        as_VulnerabilityCase,
        id_=RECOMMEND_CASE_ID,
        name="Sender entitlement",
        attributed_to=RECOMMEND_CASE_OWNER_ID,
    )
    seed_case_manager_participant(dl, case, RECOMMEND_CASE_MANAGER_ID)
    dl.create(case)
    offer = _build_offer_activity(
        actor=_IMPOSTOR_ID, to=[RECOMMEND_CASE_OWNER_ID]
    )
    event = cast(
        OfferCaseParticipantReceivedEvent, received_event(offer, at=dl)
    )

    result = run_in_act(
        OfferCaseParticipantReceivedUseCase(
            dl,
            event,
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "CASE_MANAGER" in (result.reason or "")
    assert dl.outbox_list() == []


@pytest.mark.spec("CP-06-005")
@pytest.mark.spec("CP-06-008")
def test_case_proposal_accept_from_non_addressee_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """The vendor addressed the proposal to another case actor."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_VENDOR_URI)
    proposal = _make_proposal()
    _seed_vendor_link(dl, proposal)
    report = proposal.object_
    assert report is not None
    link_id = VultronReportCaseLink.build_id(_report_id(report))
    event = make_payload(
        make(
            as_Accept, actor=_IMPOSTOR_ID, object_=proposal, to=[_VENDOR_URI]
        ),
        receiving_actor_id=_VENDOR_URI,
        at=dl,
    )

    result = run_in_act(
        AcceptCaseProposalReceivedUseCase(dl, event, **use_case_ports(dl))
    )

    assert result.disposition is HandlerDisposition.REFUSED
    link = dl.read(link_id)
    assert isinstance(link, VultronReportCaseLink)
    assert link.case_manager_id is None
    assert dl.outbox_list() == []


@pytest.mark.spec("CP-06-005")
@pytest.mark.spec("CP-06-008")
def test_case_proposal_reject_from_non_addressee_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """A Reject from an actor the proposal was not addressed to is refused."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_VENDOR_URI)
    proposal = _make_proposal()
    _seed_vendor_link(dl, proposal)
    report = proposal.object_
    assert report is not None
    link_id = VultronReportCaseLink.build_id(_report_id(report))
    event = make_payload(
        make(
            as_Reject, actor=_IMPOSTOR_ID, object_=proposal, to=[_VENDOR_URI]
        ),
        receiving_actor_id=_VENDOR_URI,
        at=dl,
    )

    result = run_in_act(
        RejectCaseProposalReceivedUseCase(dl, event, **use_case_ports(dl))
    )

    assert result.disposition is HandlerDisposition.REFUSED
    link = dl.read(link_id)
    assert isinstance(link, VultronReportCaseLink)
    assert link.proposal_rejected is False
    assert link.rejection_reason is None
    assert dl.outbox_list() == []


@pytest.mark.spec("CP-06-005")
def test_case_proposal_reply_with_no_recorded_addressee_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """A link that records nobody entitles nobody."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_VENDOR_URI)
    proposal = _make_proposal()
    report = proposal.object_
    assert report is not None
    link_id = VultronReportCaseLink.build_id(_report_id(report))
    dl.create(VultronReportCaseLink(report_id=_report_id(report)))
    event = make_payload(
        make(
            as_Accept, actor=_IMPOSTOR_ID, object_=proposal, to=[_VENDOR_URI]
        ),
        receiving_actor_id=_VENDOR_URI,
        at=dl,
    )

    result = run_in_act(
        AcceptCaseProposalReceivedUseCase(dl, event, **use_case_ports(dl))
    )

    assert result.disposition is HandlerDisposition.REFUSED
    link = dl.read(link_id)
    assert isinstance(link, VultronReportCaseLink)
    assert link.case_manager_id is None


@pytest.mark.spec("CP-06-005")
@pytest.mark.spec("CP-06-007")
def test_case_proposal_accept_after_case_established_keeps_case_manager(
    make_payload: Callable[..., Any],
) -> None:
    """Once a case is established, even the addressee's reply replaces nothing."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_VENDOR_URI)
    proposal = _make_proposal()
    _seed_vendor_link(dl, proposal)
    report = proposal.object_
    assert report is not None
    link_id = VultronReportCaseLink.build_id(_report_id(report))
    link = dl.read(link_id)
    assert isinstance(link, VultronReportCaseLink)
    link.case_id = "https://example.org/cases/established"
    link.case_manager_id = _CASE_MANAGER_ID
    dl.save(link)
    event = make_payload(
        make(
            as_Accept,
            actor=link.case_creator_id,
            object_=proposal,
            to=[_VENDOR_URI],
        ),
        receiving_actor_id=_VENDOR_URI,
        at=dl,
    )

    run_in_act(
        AcceptCaseProposalReceivedUseCase(dl, event, **use_case_ports(dl))
    )

    reloaded = dl.read(link_id)
    assert isinstance(reloaded, VultronReportCaseLink)
    assert reloaded.case_manager_id == _CASE_MANAGER_ID


@pytest.mark.spec("CP-06-005")
@pytest.mark.spec("CP-06-007")
def test_case_proposal_reject_after_case_established_leaves_link_unchanged(
    make_payload: Callable[..., Any],
) -> None:
    """A late Reject from the addressee must not re-open the proposal."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_VENDOR_URI)
    proposal = _make_proposal()
    _seed_vendor_link(dl, proposal)
    report = proposal.object_
    assert report is not None
    link_id = VultronReportCaseLink.build_id(_report_id(report))
    link = dl.read(link_id)
    assert isinstance(link, VultronReportCaseLink)
    link.case_id = "https://example.org/cases/established"
    dl.save(link)
    event = make_payload(
        make(
            as_Reject,
            actor=link.case_creator_id,
            object_=proposal,
            to=[_VENDOR_URI],
        ),
        receiving_actor_id=_VENDOR_URI,
        at=dl,
    )

    run_in_act(
        RejectCaseProposalReceivedUseCase(dl, event, **use_case_ports(dl))
    )

    reloaded = dl.read(link_id)
    assert isinstance(reloaded, VultronReportCaseLink)
    assert reloaded.proposal_rejected is False
    assert reloaded.rejection_reason is None


@pytest.mark.spec("CP-06-005")
@pytest.mark.spec("OID-01-006")
def test_case_proposal_accept_from_addressee_with_trailing_slash_is_applied(
    make_payload: Callable[..., Any],
) -> None:
    """The addressee is recognised whichever way the id is written, and the
    CASE_MANAGER is recorded in the canonical spelling (OID-01-006)."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_VENDOR_URI)
    proposal = _make_proposal()
    _seed_vendor_link(dl, proposal)
    report = proposal.object_
    assert report is not None
    link_id = VultronReportCaseLink.build_id(_report_id(report))
    link = dl.read(link_id)
    assert isinstance(link, VultronReportCaseLink)
    assert link.case_creator_id is not None
    sender = link.case_creator_id + "/"
    event = make_payload(
        make(as_Accept, actor=sender, object_=proposal, to=[_VENDOR_URI]),
        receiving_actor_id=_VENDOR_URI,
        at=dl,
    )

    result = run_in_act(
        AcceptCaseProposalReceivedUseCase(dl, event, **use_case_ports(dl))
    )

    assert result.disposition is HandlerDisposition.APPLIED
    reloaded = dl.read(link_id)
    assert isinstance(reloaded, VultronReportCaseLink)
    assert reloaded.case_manager_id == link.case_creator_id


@pytest.mark.spec("CM-30-001")
@pytest.mark.spec("CM-30-004")
def test_note_removal_by_stranger_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """The note's author and the case owner are both somebody else."""
    note = make(
        as_Note,
        id_="https://example.org/notes/sender-entitlement",
        content="A note",
        attributed_to="https://example.org/actors/note-author",
    )
    owned_case.notes.append(note.id_)
    cm_store.create(note)
    cm_store.create(owned_case)
    event = make_payload(
        make(
            as_Remove,
            actor=_IMPOSTOR_ID,
            object_=note,
            origin=owned_case.id_,
            to=[_CASE_MANAGER_ID],
        ),
        at=cm_store,
    )

    result = run_in_act(
        RemoveNoteFromCaseReceivedUseCase(
            cm_store,
            event,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    # The CM-30-001 sender guard refuses it before the tree's refusal of
    # every Remove(Note) (CM-30-003) is reached.
    assert "(CASE_OWNER, AUTHOR)" in (result.reason or "")
    case = _reload_case(cm_store, owned_case.id_)
    assert note.id_ in [_ref_id(n) for n in case.notes]
    assert cm_store.outbox_list() == []


@pytest.mark.spec("CM-30-002")
@pytest.mark.spec("CM-30-006")
def test_report_addition_by_non_owner_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """Only the Case Owner may add a report to the case."""
    cm_store.create(owned_case)
    report = gen_report()
    event = make_payload(
        add_report_to_case_activity(
            report,
            target=owned_case.id_,
            actor=_IMPOSTOR_ID,
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        at=cm_store,
    )

    result = run_in_act(
        AddReportToCaseReceivedUseCase(
            cm_store, event, **use_case_ports(cm_store)
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "is not the Case Owner" in (result.reason or "")
    case = _reload_case(cm_store, owned_case.id_)
    assert report.id_ not in [_ref_id(r) for r in case.vulnerability_reports]
    assert cm_store.outbox_list() == []


@pytest.mark.spec("SYNC-03-011")
@pytest.mark.spec("SYNC-03-005")
def test_ledger_reject_from_non_participant_is_refused() -> None:
    """A stranger claims an empty ledger, asking for a replay from genesis."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=SYNC_CASE_MANAGER_ID)
    entry0 = _make_entry(SYNC_CASE_ID, 0, "0" * 64)
    dl.save(entry0)
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=SYNC_CASE_ID,
        name="Reject Sync Case",
    )
    seed_store_owner_as_case_manager(dl, case)
    dl.create(case)
    event = _make_reject_event(entry0, "", _IMPOSTOR_ID)

    result = run_in_act(
        RejectLedgerEntryReceivedUseCase(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert dl.outbox_list() == []
    assert not dl.by_type("Add")
    state_id = VultronReplicationState(
        case_id=SYNC_CASE_ID, peer_id=_IMPOSTOR_ID, updated_at=ACT_AT
    ).id_
    assert dl.read(state_id) is None


@pytest.mark.spec("SYNC-03-005")
def test_ledger_reject_for_unknown_case_is_refused() -> None:
    """With no case there is no participant, so nothing is written or sent."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=SYNC_CASE_MANAGER_ID)
    entry0 = _make_entry(SYNC_CASE_ID, 0, "0" * 64)
    dl.save(entry0)
    event = _make_reject_event(entry0, "", _IMPOSTOR_ID)

    result = run_in_act(
        RejectLedgerEntryReceivedUseCase(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert dl.outbox_list() == []
    state_id = VultronReplicationState(
        case_id=SYNC_CASE_ID, peer_id=_IMPOSTOR_ID, updated_at=ACT_AT
    ).id_
    assert dl.read(state_id) is None


@pytest.mark.spec("CM-23-018", "CM-23-020", "HP-01-009")
@pytest.mark.spec("CM-23-055")
def test_ledger_reject_does_not_declare_the_active_participant_standing() -> (
    None
):
    """A closed participant keeps its resync request, so its kind is its own.

    ``ACTIVE_PARTICIPANT`` refuses a sender at RM ``CLOSED`` (CM-23-018); the
    resync request is the ``LEDGER_PEER`` kind, checked by SYNC-03-005.
    """
    rule = RejectLedgerEntryReceivedUseCase.sender_entitlement
    assert SenderEntitlementKind.ACTIVE_PARTICIPANT not in rule.kinds
    assert rule.kinds == {SenderEntitlementKind.LEDGER_PEER}


# ---------------------------------------------------------------------------
# Embargo activities (EP-09, CM-10-004; #4256)
# ---------------------------------------------------------------------------

_INVITEE_ID = "https://example.org/actors/embargo-invitee"


def _embargo_case(
    cm_store: SqliteDataLayer,
    case: as_VulnerabilityCase,
    *,
    em_state: EM,
    active: bool = False,
) -> as_EmbargoEvent:
    """Seed *case* at *em_state* with one embargo, the owner and a bystander.

    The bystander is a plain participant and the impostor is on no roster, so
    each refusal below is about the sender's standing, not its membership.
    """
    embargo = make(
        as_EmbargoEvent,
        id_=f"{case.id_}/embargo_events/e1",
        content="Embargo",
        context=case.id_,
        end_time=days_from_now(45),
    )
    seed_case_owner_participant(cm_store, case, _OWNER_ID)
    seed_case_participant(cm_store, case, _BYSTANDER_ID, [CVDRole.VENDOR])
    seed_case_participant(cm_store, case, _INVITEE_ID, [CVDRole.VENDOR])
    # The register derives *em_state*: the embargo in force when *active*,
    # an open proposal at PROPOSED, and no entry at all at NONE.
    if active:
        activate(case, embargo)
    elif em_state == EM.PROPOSED:
        propose(case, embargo)
    assert case.em_state == em_state
    cm_store.create(case)
    cm_store.create(embargo)
    write_consent_rows(cm_store, case)
    return embargo


def _assert_embargo_untouched(
    store: SqliteDataLayer,
    case_id: str,
    *,
    em_state: EM,
    embargo_id: str,
    active: bool,
    notified: str | None = None,
) -> None:
    """The refused activity changed no EM, consent or ledger state.

    Nothing is sent, except one refusal notice to *notified*: a participant
    the sender guard refused is told why (CLP-05-010).
    """
    case = _reload_case(store, case_id)
    assert case.current_status.em.state == em_state
    if active:
        assert case.active_embargo_id == embargo_id
    else:
        assert case.active_embargo_id is None
        assert case.proposed_embargo_ids == [embargo_id]
    for participant_id in case.actor_participant_index.values():
        participant = store.read(participant_id)
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(embargo_id) != EmbargoConsentState.AGREED
        )
    assert store.list_objects("CaseLedgerEntry") == []
    _assert_notified_only(store, notified)


def _assert_notified_only(
    store: SqliteDataLayer, notified: str | None
) -> None:
    """The outbox holds nothing, or one refusal notice to *notified* alone."""
    queued = [store.read(i) for i in store.outbox_list()]
    if notified is None:
        assert queued == []
        return
    (notice,) = queued
    assert getattr(notice, "type_", None) == "Refuse"
    assert [_as_id(t) for t in getattr(notice, "to", None) or []] == [notified]


def _embargo_ports(store: SqliteDataLayer) -> dict[str, Any]:
    return {
        "sync_port": SyncActivityAdapter(store),
        "wire_render_port": As2WireRenderAdapter(),
    }


@pytest.mark.spec("CM-10-004")
@pytest.mark.spec("HP-01-006")
def test_embargo_invite_from_a_stranger_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """A proposal from an actor on no roster is not adjudicated or relayed."""
    embargo = _embargo_case(cm_store, owned_case, em_state=EM.NONE)
    stored_case = cm_store.read(owned_case.id_)
    assert stored_case is not None
    cm_store.save(stored_case)
    proposal = em_propose_embargo_activity(
        embargo,
        context=owned_case.id_,
        actor=_IMPOSTOR_ID,
        to=[_CASE_MANAGER_ID],
        id_=f"{owned_case.id_}/embargo_proposals/forged",
        at=authored_at(),
    )
    event = make_payload(
        proposal, receiving_actor_id=_CASE_MANAGER_ID, at=cm_store
    )

    result = run_in_act(
        InviteToEmbargoOnCaseReceivedUseCase(
            cm_store,
            event,
            trigger_activity=TriggerActivityAdapter(cm_store),
            **_embargo_ports(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "ACTIVE_PARTICIPANT" in (result.reason or "")
    case = _reload_case(cm_store, owned_case.id_)
    assert case.current_status.em.state == EM.NONE
    assert case.pending_embargo_proposal_index == {}
    assert cm_store.list_objects("CaseLedgerEntry") == []
    assert cm_store.outbox_list() == []


@pytest.mark.spec("EP-09-003")
@pytest.mark.spec("PCR-08-001")
@pytest.mark.spec("HP-01-006")
def test_embargo_invite_at_a_participant_from_a_peer_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """A participant takes an Invite from the CASE_MANAGER alone."""
    replica = SqliteDataLayer("sqlite:///:memory:", actor_id=_INVITEE_ID)
    case = make(
        as_VulnerabilityCase,
        id_="https://example.org/cases/sender-entitlement-replica",
        name="Replica",
        attributed_to=_OWNER_ID,
    )
    seed_case_manager_participant(replica, case, _CASE_MANAGER_ID)
    seed_case_participant(replica, case, _INVITEE_ID, [CVDRole.VENDOR])
    seed_case_participant(replica, case, _BYSTANDER_ID, [CVDRole.VENDOR])
    replica.create(case)
    embargo = make(
        as_EmbargoEvent,
        id_=f"{case.id_}/embargo_events/e1",
        context=case.id_,
        end_time=days_from_now(45),
    )
    replica.create(embargo)
    invite = em_propose_embargo_activity(
        embargo,
        context=case.id_,
        actor=_BYSTANDER_ID,
        to=[_INVITEE_ID],
        id_=f"{case.id_}/embargo_invites/peer",
        at=authored_at(),
    )
    event = make_payload(invite, receiving_actor_id=_INVITEE_ID)

    result = run_in_act(
        InviteToEmbargoOnCaseReceivedUseCase(
            replica,
            event,
            trigger_activity=TriggerActivityAdapter(replica),
            **_embargo_ports(replica),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "CASE_MANAGER" in (result.reason or "")
    assert replica.outbox_list() == []
    assert replica.read(invite.id_) is None


@pytest.mark.spec("EP-09-010")
@pytest.mark.spec("HP-01-006")
def test_embargo_accept_from_a_non_invitee_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """An Accept of an Invite addressed to another actor records no consent."""
    embargo = _embargo_case(cm_store, owned_case, em_state=EM.PROPOSED)
    invite = em_propose_embargo_activity(
        embargo,
        context=owned_case.id_,
        actor=_CASE_MANAGER_ID,
        attributed_to=_OWNER_ID,
        to=[_INVITEE_ID],
        id_=f"{owned_case.id_}/embargo_invites/invitee",
        at=authored_at(),
    )
    cm_store.create(invite)
    event = make_payload(
        em_accept_embargo_activity(
            invite,
            context=owned_case.id_,
            actor=_BYSTANDER_ID,
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )

    result = run_in_act(
        AcceptInviteToEmbargoOnCaseReceivedUseCase(
            cm_store,
            event,
            trigger_activity=TriggerActivityAdapter(cm_store),
            **_embargo_ports(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "invitee" in (result.reason or "")
    _assert_embargo_untouched(
        cm_store,
        owned_case.id_,
        em_state=EM.PROPOSED,
        embargo_id=embargo.id_,
        active=False,
        notified=_BYSTANDER_ID,
    )


@pytest.mark.spec("EP-09-010")
@pytest.mark.spec("HP-01-006")
def test_embargo_accept_of_an_unrecorded_invite_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """No recorded Invite names no invitee, so the sender is refused."""
    embargo = _embargo_case(cm_store, owned_case, em_state=EM.PROPOSED)
    forged = em_propose_embargo_activity(
        embargo,
        context=owned_case.id_,
        actor=_CASE_MANAGER_ID,
        to=[_BYSTANDER_ID],
        id_=f"{owned_case.id_}/embargo_invites/never-sent",
        at=authored_at(),
    )
    event = make_payload(
        em_accept_embargo_activity(
            forged,
            context=owned_case.id_,
            actor=_BYSTANDER_ID,
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )

    result = run_in_act(
        AcceptInviteToEmbargoOnCaseReceivedUseCase(
            cm_store,
            event,
            trigger_activity=TriggerActivityAdapter(cm_store),
            **_embargo_ports(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "never recorded" in (result.reason or "")
    _assert_embargo_untouched(
        cm_store,
        owned_case.id_,
        em_state=EM.PROPOSED,
        embargo_id=embargo.id_,
        active=False,
        notified=_BYSTANDER_ID,
    )


@pytest.mark.spec("EP-09-010")
@pytest.mark.spec("HP-01-006")
def test_embargo_reject_from_a_non_invitee_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """A Reject of another actor's Invite declines nothing and closes nothing."""
    embargo = _embargo_case(cm_store, owned_case, em_state=EM.PROPOSED)
    invite = em_propose_embargo_activity(
        embargo,
        context=owned_case.id_,
        actor=_CASE_MANAGER_ID,
        attributed_to=_OWNER_ID,
        to=[_INVITEE_ID],
        id_=f"{owned_case.id_}/embargo_invites/invitee",
        at=authored_at(),
    )
    cm_store.create(invite)
    event = make_payload(
        em_reject_embargo_activity(
            invite,
            context=owned_case.id_,
            actor=_OWNER_ID,
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )

    result = run_in_act(
        RejectInviteToEmbargoOnCaseReceivedUseCase(
            cm_store, event, **_embargo_ports(cm_store)
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "invitee" in (result.reason or "")
    _assert_embargo_untouched(
        cm_store,
        owned_case.id_,
        em_state=EM.PROPOSED,
        embargo_id=embargo.id_,
        active=False,
    )


@pytest.mark.spec("EP-09-005")
@pytest.mark.spec("HP-01-006")
@pytest.mark.parametrize(
    ("factory", "use_case"),
    [
        (seeded_activation, ActivateEmbargoOnCaseReceivedUseCase),
        (
            seeded_proposal_rejection,
            RejectEmbargoProposalOnCaseReceivedUseCase,
        ),
    ],
    ids=["activate", "reject-proposal"],
)
@pytest.mark.spec("MSM-07-027")
@pytest.mark.spec("MSM-07-030")
@pytest.mark.spec("CM-02-005")
def test_owner_embargo_decision_from_a_non_owner_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    factory: Callable[..., Any],
    use_case: type[
        ActivateEmbargoOnCaseReceivedUseCase
        | RejectEmbargoProposalOnCaseReceivedUseCase
    ],
) -> None:
    """Only the Case Owner decides a proposal for the case (ADR-0122)."""
    embargo = _embargo_case(cm_store, owned_case, em_state=EM.PROPOSED)
    event = make_payload(
        factory(
            embargo,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=owned_case.id_,
            ),
            actor=_BYSTANDER_ID,
            to=[_CASE_MANAGER_ID],
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )

    result = run_in_act(use_case(cm_store, event, **_embargo_ports(cm_store)))

    assert result.disposition is HandlerDisposition.REFUSED
    assert "Case Owner" in (result.reason or "")
    _assert_embargo_untouched(
        cm_store,
        owned_case.id_,
        em_state=EM.PROPOSED,
        embargo_id=embargo.id_,
        active=False,
    )
    assert cm_store.list_objects("CaseLedgerEntry") == []


#: Termination authority stays with the Case Owner whether or not attacks are
#: known (VP-11-006): a known attack does not open teardown to any participant.
#: It stays there too once the vul or an exploit is public (VP-11-002), with
#: the embargo still in force, the state a failed teardown leaves.  X is
#: stored as ``PXa``: a public exploit makes the vul public (CSB-17).
_TERMINATION_AUTHORITY_STATES = pytest.mark.parametrize(
    "pxa",
    [
        pytest.param(
            CS_pxa.pxa,
            id="attacks-unknown",
            marks=pytest.mark.spec("VP-11-006"),
        ),
        pytest.param(
            CS_pxa.pxA,
            id="attacks-known",
            marks=pytest.mark.spec("VP-11-006"),
        ),
        pytest.param(
            CS_pxa.Pxa, id="vul-public", marks=pytest.mark.spec("VP-11-002")
        ),
        pytest.param(
            CS_pxa.PXa,
            id="exploit-public",
            marks=pytest.mark.spec("VP-11-002"),
        ),
    ],
)


def _terminate_as(
    cm_store: SqliteDataLayer,
    case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    *,
    sender: str,
    pxa: CS_pxa,
) -> tuple[str, HandlerDisposition, str | None]:
    """Seed *case* at *pxa* under an active embargo; *sender* terminates it.

    The use case gets the CASE_MANAGER's trigger port, which sends both the
    end's announcement (ADR-0203) and a refusal notice (CLP-05-010).
    Returns the embargo id and the handler's disposition and reason.
    """
    case.current_status.pxa.state = pxa
    embargo = _embargo_case(cm_store, case, em_state=EM.ACTIVE, active=True)
    event = make_payload(
        terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=case.id_,
            actor=sender,
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )
    result = run_in_act(
        TerminateEmbargoOnCaseReceivedUseCase(
            cm_store,
            event,
            trigger_activity=TriggerActivityAdapter(cm_store),
            **_embargo_ports(cm_store),
        )
    )
    return embargo.id_, result.disposition, result.reason


@pytest.mark.spec("EP-09-005")
@pytest.mark.spec("HP-01-006")
@pytest.mark.spec("VP-11-012")
@_TERMINATION_AUTHORITY_STATES
@pytest.mark.spec("CM-02-005")
def test_embargo_termination_from_a_non_owner_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    pxa: CS_pxa,
) -> None:
    """A participant that is not the Case Owner cannot terminate the embargo.

    Its termination is refused, the embargo stays in force with nothing
    committed, and the sender is told why and nothing else is sent
    (CLP-05-010)."""
    embargo_id, disposition, reason = _terminate_as(
        cm_store, owned_case, make_payload, sender=_BYSTANDER_ID, pxa=pxa
    )

    assert disposition is HandlerDisposition.REFUSED
    assert "CASE_OWNER" in (reason or "")
    _assert_embargo_untouched(
        cm_store,
        owned_case.id_,
        em_state=EM.ACTIVE,
        embargo_id=embargo_id,
        active=True,
        notified=_BYSTANDER_ID,
    )


@pytest.mark.spec("EP-09-005")
@pytest.mark.spec("HP-01-006")
@pytest.mark.spec("VP-11-011")
@_TERMINATION_AUTHORITY_STATES
def test_embargo_termination_from_the_owner_is_applied(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    pxa: CS_pxa,
) -> None:
    """The Case Owner's termination still reaches the CASE_MANAGER's tree,
    which ends the embargo on the Owner's authority."""
    _, disposition, reason = _terminate_as(
        cm_store, owned_case, make_payload, sender=_OWNER_ID, pxa=pxa
    )

    assert disposition is HandlerDisposition.APPLIED, reason
    case = _reload_case(cm_store, owned_case.id_)
    assert case.current_status.em.state == EM.EXITED
    assert case.active_embargo_id is None


@pytest.mark.spec("EP-09-003")
@pytest.mark.spec("HP-01-006")
def test_embargo_announce_from_a_non_manager_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """Only the CASE_MANAGER announces canonical embargo state."""
    embargo = _embargo_case(
        cm_store, owned_case, em_state=EM.ACTIVE, active=True
    )
    event = make_payload(
        announced_activation(
            embargo=embargo,
            context=owned_case.id_,
            actor=_OWNER_ID,
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )

    result = run_in_act(
        AnnounceEmbargoActivationReceivedUseCase(
            cm_store,
            event,
            sync_port=SyncActivityAdapter(cm_store),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "CASE_MANAGER" in (result.reason or "")


@pytest.mark.spec("HP-01-006")
def test_embargo_termination_from_the_owner_with_trailing_slash_is_applied(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """The owner's id is compared as an actor id, so a trailing slash holds."""
    embargo = _embargo_case(
        cm_store, owned_case, em_state=EM.ACTIVE, active=True
    )
    event = make_payload(
        terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=owned_case.id_,
            actor=f"{_OWNER_ID}/",
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )

    result = run_in_act(
        TerminateEmbargoOnCaseReceivedUseCase(
            cm_store,
            event,
            # The CASE_MANAGER announces the end (ADR-0203), so it can emit.
            trigger_activity=TriggerActivityAdapter(cm_store),
            **_embargo_ports(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.APPLIED


@pytest.mark.spec("EP-09-003")
@pytest.mark.spec("PCR-08-001")
@pytest.mark.spec("HP-01-006")
def test_embargo_announce_at_a_participant_from_a_peer_is_refused(
    make_payload: Callable[..., Any],
) -> None:
    """A participant replica takes an Announce from the CASE_MANAGER alone."""
    replica = SqliteDataLayer("sqlite:///:memory:", actor_id=_INVITEE_ID)
    case = make(
        as_VulnerabilityCase,
        id_="https://example.org/cases/sender-entitlement-announce",
        name="Replica",
        attributed_to=_OWNER_ID,
    )
    seed_case_manager_participant(replica, case, _CASE_MANAGER_ID)
    seed_case_participant(replica, case, _INVITEE_ID, [CVDRole.VENDOR])
    seed_case_participant(replica, case, _BYSTANDER_ID, [CVDRole.VENDOR])
    replica.create(case)
    embargo = make(
        as_EmbargoEvent,
        id_=f"{case.id_}/embargo_events/e1",
        context=case.id_,
        end_time=days_from_now(45),
    )
    replica.create(embargo)
    event = make_payload(
        announced_activation(
            embargo=embargo,
            context=case.id_,
            actor=_BYSTANDER_ID,
            to=[_INVITEE_ID],
            at=authored_at(),
        ),
        receiving_actor_id=_INVITEE_ID,
    )

    result = run_in_act(
        AnnounceEmbargoActivationReceivedUseCase(
            replica,
            event,
            sync_port=SyncActivityAdapter(replica),
            wire_render_port=As2WireRenderAdapter(),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "CASE_MANAGER" in (result.reason or "")
    assert replica.outbox_list() == []
    assert replica.list_objects("CaseLedgerEntry") == []


# ---------------------------------------------------------------------------
# A closed Case Owner (CM-23-018; #4746)
# ---------------------------------------------------------------------------


def _close_owner(store: SqliteDataLayer, case_id: str) -> None:
    """Record the Case Owner's closure (RM ``CLOSED``) on the open case."""
    from vultron.core.models.dimensions import RmDimension
    from vultron.core.models.participant_status import ParticipantStatus
    from vultron.core.states.rm import RM

    case = _reload_case(store, case_id)
    record = store.read(case.actor_participant_index[_OWNER_ID])
    assert isinstance(record, CaseParticipant)
    record.participant_statuses.append(
        make(
            ParticipantStatus,
            context=case_id,
            attributed_to=_OWNER_ID,
            rm=RmDimension(state=RM.CLOSED),
        )
    )
    store.save(record)


@pytest.mark.spec("CM-23-018")
@pytest.mark.spec("CM-30-002")
def test_report_addition_by_a_closed_owner_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """An owner that has left the case may add no report to it."""
    seed_case_owner_participant(cm_store, owned_case, _OWNER_ID)
    cm_store.create(owned_case)
    _close_owner(cm_store, owned_case.id_)
    report = gen_report()
    event = make_payload(
        add_report_to_case_activity(
            report,
            target=owned_case.id_,
            actor=_OWNER_ID,
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        at=cm_store,
    )

    result = run_in_act(
        AddReportToCaseReceivedUseCase(
            cm_store, event, **use_case_ports(cm_store)
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "already closed" in (result.reason or "")
    case = _reload_case(cm_store, owned_case.id_)
    assert report.id_ not in [_ref_id(r) for r in case.vulnerability_reports]
    assert cm_store.list_objects("CaseLedgerEntry") == []
    assert cm_store.outbox_list() == []


@pytest.mark.spec("CM-23-018")
@pytest.mark.spec("EP-09-005")
@pytest.mark.parametrize(
    ("factory", "use_case"),
    [
        (seeded_activation, ActivateEmbargoOnCaseReceivedUseCase),
        (
            seeded_proposal_rejection,
            RejectEmbargoProposalOnCaseReceivedUseCase,
        ),
    ],
    ids=["activate", "reject-proposal"],
)
def test_owner_embargo_decision_from_a_closed_owner_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
    factory: Callable[..., Any],
    use_case: type[
        ActivateEmbargoOnCaseReceivedUseCase
        | RejectEmbargoProposalOnCaseReceivedUseCase
    ],
) -> None:
    """An owner that has left the case decides no embargo proposal."""
    embargo = _embargo_case(cm_store, owned_case, em_state=EM.PROPOSED)
    _close_owner(cm_store, owned_case.id_)
    event = make_payload(
        factory(
            embargo,
            context=make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=owned_case.id_,
            ),
            actor=_OWNER_ID,
            to=[_CASE_MANAGER_ID],
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )

    result = run_in_act(use_case(cm_store, event, **_embargo_ports(cm_store)))

    assert result.disposition is HandlerDisposition.REFUSED
    assert "already closed" in (result.reason or "")
    _assert_embargo_untouched(
        cm_store,
        owned_case.id_,
        em_state=EM.PROPOSED,
        embargo_id=embargo.id_,
        active=False,
    )


@pytest.mark.spec("CM-23-018")
@pytest.mark.spec("EP-09-005")
def test_embargo_termination_from_a_closed_owner_is_refused(
    cm_store: SqliteDataLayer,
    owned_case: VulnerabilityCase,
    make_payload: Callable[..., Any],
) -> None:
    """An owner that has left the case cannot terminate its embargo."""
    embargo = _embargo_case(
        cm_store, owned_case, em_state=EM.ACTIVE, active=True
    )
    _close_owner(cm_store, owned_case.id_)
    event = make_payload(
        terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=owned_case.id_,
            actor=_OWNER_ID,
            to=[_CASE_MANAGER_ID],
            at=authored_at(),
        ),
        receiving_actor_id=_CASE_MANAGER_ID,
        at=cm_store,
    )

    result = run_in_act(
        TerminateEmbargoOnCaseReceivedUseCase(
            cm_store,
            event,
            # The CASE_MANAGER announces the end (ADR-0203), so it can emit.
            trigger_activity=TriggerActivityAdapter(cm_store),
            **_embargo_ports(cm_store),
        )
    )

    assert result.disposition is HandlerDisposition.REFUSED
    _assert_embargo_untouched(
        cm_store,
        owned_case.id_,
        em_state=EM.ACTIVE,
        embargo_id=embargo.id_,
        active=True,
    )
