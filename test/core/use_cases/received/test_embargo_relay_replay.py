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
"""The revision relay converges every store through the ledger (EP-09-007).

Each actor has its own store (TB-06-007).  An activity crosses from one store
to another only as the sealed body the sender's outbox would deliver, parsed
and routed the way the inbox routes it.  A replica that never receives the
proposal or the owner's answer directly still reaches the CASE_MANAGER's
state, from the ``Add(CaseLedgerEntry)`` broadcast alone (RSH-08-004,
ADR-0108, ADR-0113).
"""

import json
from typing import Any, cast

import pytest

from test.support.act_runner import run_in_act
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.owner_decision import owner_decision_body
from test.support.received import (
    assert_held_only_as_received,
    received_event,
    received_record,
)
from test.support.signing import resigned, signed_body
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.behaviors.embargo.nodes import EMBARGO_TEARDOWN_SEMANTIC_TYPE
from vultron.core.models._helpers import _as_id
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events import MessageSemantics
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.services.dereference import references_to_fetch
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.use_cases.triggers.embargo import (
    SvcAcceptEmbargoUseCase,
    SvcProposeEmbargoRevisionUseCase,
    SvcProposeEmbargoUseCase,
    SvcRejectEmbargoUseCase,
    SvcTerminateEmbargoUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptEmbargoTriggerRequest,
    ProposeEmbargoRevisionTriggerRequest,
    ProposeEmbargoTriggerRequest,
    RejectEmbargoTriggerRequest,
    TerminateEmbargoTriggerRequest,
)
from vultron.errors import VultronBTInternalError
from vultron.wire.as2.factories import em_propose_embargo_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.rehydration import rehydrate
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from ._ledger_network import (
    BROADCAST,
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork as _Network,
)


def _propose(net: _Network, suffix: str, days: int) -> str:
    """PROPOSER sends a revision to the CASE_MANAGER only (EP-09-001)."""
    revision = make(
        as_EmbargoEvent,
        id_=f"{net.case_id}/embargo_events/{suffix}",
        content=f"Terms {suffix}",
        context=net.case_id,
        end_time=days_from_now(days),
    )
    proposal = em_propose_embargo_activity(
        revision,
        context=net.case_id,
        actor=PROPOSER,
        to=[MANAGER],
        id_=f"{net.case_id}/embargo_proposals/{suffix}",
        at=authored_at(),
    )
    verdict = net.receive(MANAGER, json.loads(dump_outbound_body(proposal)))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    return revision.id_


def _owner_decides(
    net: _Network, embargo_id: str, *, accept: bool = True
) -> HandlerResult:
    """The owner gets its relayed Invite and decides the proposal (ADR-0180).

    A revision is the owner's to answer (EP-09-006), so its replica holds
    the Invite; the owner then sends its decision for the case —
    ``Add`` or ``Reject`` of the embargo itself, naming that Invite in
    ``inReplyTo`` — to the CASE_MANAGER.
    """
    for _type, verdict in net.deliver(MANAGER, to=OWNER, type_="Invite"):
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            verdict.reason
        )
    _, body = owner_decision_body(
        net.stores[OWNER],
        net.case_id,
        embargo_id,
        owner=OWNER,
        manager=MANAGER,
        accept=accept,
    )
    return net.receive(MANAGER, body)


def _owner_answers(net: _Network, embargo_id: str) -> None:
    """The owner activates *embargo_id*; the CASE_MANAGER applies it."""
    verdict = _owner_decides(net, embargo_id)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason


def _replay_to_bystander(net: _Network) -> None:
    """The bystander receives the CASE_MANAGER's ledger broadcast only."""
    delivered = net.deliver(MANAGER, to=BYSTANDER, type_=BROADCAST)
    assert delivered, "the CASE_MANAGER broadcast no ledger entry"
    for type_, verdict in delivered:
        # The CASE_MANAGER's Announce of an embargo's end changes nothing at
        # a replica the ledger reaches (HP-01-014, ADR-0203).
        expected = (
            HandlerDisposition.SKIPPED
            if type_ == "Announce"
            and "no receiver-side state change" in (verdict.reason or "")
            else HandlerDisposition.APPLIED
        )
        assert verdict.disposition is expected, (type_, verdict.reason)


@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("EP-09-025")
@pytest.mark.spec("RSH-08-004")
@pytest.mark.spec("TB-06-007")
def test_a_replica_follows_a_revision_from_proposal_to_activation() -> None:
    """ACTIVE → REVISE → ACTIVE in the manager's store and the replica's.

    The replayed proposal entry is case state, not an invitation, so the
    bystander answers nothing on it (EP-09-025).
    """
    net = _Network("https://example.org/cases/relay-replay")

    revision_id = _propose(net, "revision", 90)
    _replay_to_bystander(net)
    assert net.queued(BYSTANDER, to=MANAGER) == []

    for actor_id in (MANAGER, BYSTANDER):
        case = net.case(actor_id)
        assert case.current_status.em.state == EM.REVISE, actor_id
        assert case.active_embargo_id == net.initial_embargo_id, actor_id
        assert case.proposed_embargo_ids == [revision_id], actor_id

    _owner_answers(net, revision_id)
    _replay_to_bystander(net)

    for actor_id in (MANAGER, BYSTANDER):
        case = net.case(actor_id)
        assert case.current_status.em.state == EM.ACTIVE, actor_id
        assert case.active_embargo_id == revision_id, actor_id
        assert case.proposed_embargo_ids == [], actor_id


# Integration tier, with the rest of the LedgerNetwork replay group
# (#4917): about 11s idle, most of it in DataLayer reads, so under the full
# unit run's load it can pass the 30s ceiling (notes/testing-pitfalls.md).
@pytest.mark.integration
@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("SYNC-12-001")
def test_a_ledger_only_replica_resolves_two_successive_revisions() -> None:
    """Proposal A, accept A, proposal B, accept B: both resolve in the replica.

    Each revision is shorter than the terms it replaces, so every signatory
    carries over (ADR-0093) and the bystander's ledger stream is never paused.
    A longer revision lapses the bystander, which never answered its Invite,
    and the content gate then pauses its stream (CM-10-005; see
    ``test_a_lapsed_bystander_gets_its_invite_but_no_ledger_entry``).
    """
    net = _Network("https://example.org/cases/relay-replay-twice")

    first = _propose(net, "first", 30)
    _owner_answers(net, first)
    second = _propose(net, "second", 20)
    _owner_answers(net, second)
    _replay_to_bystander(net)

    manager, replica = net.case(MANAGER), net.case(BYSTANDER)
    assert manager.active_embargo_id == second
    assert replica.active_embargo_id == second
    assert replica.current_status.em.state == EM.ACTIVE
    assert replica.proposed_embargo_ids == []
    # Both terms resolve in a store seeded only from the ledger (EMB-18-003).
    for embargo_id in (first, second):
        assert isinstance(net.stores[BYSTANDER].read(embargo_id), EmbargoEvent)


@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("RSH-08-004")
def test_a_participants_rejection_is_fanned_out_and_replayed() -> None:
    """The CASE_MANAGER's commit of a Reject reaches every other replica."""
    net = _Network("https://example.org/cases/relay-replay-reject")
    revision_id = _propose(net, "rejected", 90)
    net.deliver(MANAGER, to=BYSTANDER, type_="Invite")
    (invite,) = net.queued(MANAGER, to=BYSTANDER, type_="Invite")
    # Its default Accept stays undelivered, so the Reject takes its number.
    net.withdraw_unsent_numbers(BYSTANDER)

    # The bystander answers Reject instead of its default Accept (EMB-15).
    _, sealed = TriggerActivityAdapter(net.stores[BYSTANDER]).reject_embargo(
        proposal_id=invite.id_,
        case_id=net.case_id,
        actor=BYSTANDER,
        to=[MANAGER],
        at=authored_at(),
    )
    verdict = net.receive(MANAGER, json.loads(sealed))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason

    rejections = [
        activity
        for activity in net.queued(MANAGER, to=OWNER, type_=BROADCAST)
        if (read_sealed_body_dict(net.stores[MANAGER], activity.id_) or {})
        .get("object", {})
        .get("semanticType")
        == "reject_invite_to_embargo_on_case"
    ]
    assert len(rejections) == 1, "the Reject commit was not fanned out"
    # In chain order, so the Reject entry finds its predecessors (SYNC-14-001).
    delivered = net.deliver(MANAGER, to=OWNER, type_=BROADCAST)
    assert len(delivered) >= 2
    for type_, replayed in delivered:
        assert replayed.disposition is HandlerDisposition.APPLIED, (
            type_,
            replayed.reason,
        )

    # The owner's replica records the bystander's refusal, and only that: a
    # participant's Reject is consent and decides nothing (EP-08-003).
    replica = net.stores[OWNER]
    case = net.case(OWNER)
    bystander = replica.read(case.actor_participant_index[BYSTANDER])
    assert isinstance(bystander, CaseParticipant)
    assert bystander.consent_for(revision_id) != EmbargoConsentState.AGREED
    assert case.current_status.em.state == EM.REVISE
    assert case.proposed_embargo_ids == [revision_id]


@pytest.mark.spec("CM-18-003")
@pytest.mark.spec("CM-13-005")
@pytest.mark.spec("IE-10-001")
@pytest.mark.spec("SYNC-21-001")
def test_a_participants_reject_accept_reject_of_one_invite_records_final_reject() -> (
    None
):
    """Three deliberate answers to one Invite land as three distinct activities.

    A participant that changes its answer Reject → Accept → Reject sends
    three separate activities, each with its own id.  The CASE_MANAGER
    commits all three, and the consent row ends at ``DECLINED`` (CM-18-003,
    CM-13-005).  On main without the fix, the second Reject reuses the first
    one's derived id and is dropped as a redelivery (IE-10-001), leaving the
    row at ``AGREED`` after the Accept.
    """
    net = _Network("https://example.org/cases/relay-reject-accept-reject")
    revision_id = _propose(net, "change-of-mind", 90)

    # Deliver the Invite to BYSTANDER: the BT builds a derived-id Accept.
    # Withdraw it so our deliberate answers start at the expected number.
    net.deliver(MANAGER, to=BYSTANDER, type_="Invite")
    (invite,) = net.queued(MANAGER, to=BYSTANDER, type_="Invite")
    net.withdraw_unsent_numbers(BYSTANDER)

    adapter = TriggerActivityAdapter(net.stores[BYSTANDER])

    # First answer: deliberate Reject (fresh id, not derived).
    _, sealed_reject1 = adapter.reject_embargo(
        proposal_id=invite.id_,
        case_id=net.case_id,
        actor=BYSTANDER,
        to=[MANAGER],
        at=authored_at(),
    )
    verdict1 = net.receive(MANAGER, json.loads(sealed_reject1))
    assert verdict1.disposition is HandlerDisposition.APPLIED, verdict1.reason

    # Second answer: deliberate Accept (fresh id).
    _, sealed_accept = adapter.accept_embargo(
        proposal_id=invite.id_,
        case_id=net.case_id,
        actor=BYSTANDER,
        to=[MANAGER],
        at=authored_at(),
    )
    verdict2 = net.receive(MANAGER, json.loads(sealed_accept))
    assert verdict2.disposition is HandlerDisposition.APPLIED, verdict2.reason

    # Third answer: deliberate Reject again (fresh id, different from Reject #1).
    _, sealed_reject2 = adapter.reject_embargo(
        proposal_id=invite.id_,
        case_id=net.case_id,
        actor=BYSTANDER,
        to=[MANAGER],
        at=authored_at(),
    )
    verdict3 = net.receive(MANAGER, json.loads(sealed_reject2))
    assert verdict3.disposition is HandlerDisposition.APPLIED, verdict3.reason

    # All three activity ids are distinct (none was treated as a redelivery).
    body1 = json.loads(sealed_reject1)
    body2 = json.loads(sealed_accept)
    body3 = json.loads(sealed_reject2)
    activity_ids = {body1["id"], body2["id"], body3["id"]}
    assert len(activity_ids) == 3, (
        "expected three distinct activity ids, got"
        f" {len(activity_ids)}: {activity_ids}"
    )
    # Each fresh-id answer takes the sender's next number, so the
    # CASE_MANAGER judges the three in send order (SYNC-21-001, ADR-0178).
    numbers = [body["senderSequence"] for body in (body1, body2, body3)]
    assert numbers == list(range(numbers[0], numbers[0] + 3)), numbers

    # The CASE_MANAGER's consent row for BYSTANDER ends at DECLINED.
    manager_case = net.case(MANAGER)
    bystander_p = net.stores[MANAGER].read(
        manager_case.actor_participant_index[BYSTANDER]
    )
    assert isinstance(bystander_p, CaseParticipant)
    assert bystander_p.consent_for(revision_id) is EmbargoConsentState.DECLINED


@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("EP-08-003")
@pytest.mark.spec("TB-06-007")
def test_the_owners_rejection_returns_every_store_to_the_prior_terms() -> None:
    """ACTIVE → REVISE → ACTIVE on the prior embargo when the owner rejects.

    The owner's ``Update(EmbargoEvent{status: REJECTED})`` decides the revision
    and writes no consent (ADR-0122).
    """
    net = _Network("https://example.org/cases/relay-replay-owner-reject")
    refused = _propose(net, "refused", 90)

    verdict = _owner_decides(net, refused, accept=False)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    _replay_to_bystander(net)

    for actor_id in (MANAGER, BYSTANDER):
        case = net.case(actor_id)
        assert case.current_status.em.state == EM.ACTIVE, actor_id
        assert case.active_embargo_id == net.initial_embargo_id, actor_id
        assert case.proposed_embargo_ids == [], actor_id
        owner = _participant(net, actor_id, OWNER)
        assert owner.consent_for(refused) != EmbargoConsentState.DECLINED
        assert owner.is_signatory(net.initial_embargo_id), actor_id


def _set_pxa(net: _Network, actor_id: str) -> None:
    """Make the case public in *actor_id*'s store (P/X/A set).

    The write is test setup outside the ledger, so the CASE_MANAGER's store no
    longer rebuilds from it (``bypass_ledger``).
    """
    if actor_id == MANAGER:
        net.bypass_ledger()
    case = net.case(actor_id)
    case.current_status.pxa.state = CS_pxa.Pxa
    net.stores[actor_id].save(case)


def _participant(net: _Network, store_of: str, member: str) -> CaseParticipant:
    """*member*'s participant record as *store_of*'s store holds it."""
    participant = net.stores[store_of].read(
        net.case(store_of).actor_participant_index[member]
    )
    assert isinstance(participant, CaseParticipant)
    return participant


def _consent_states(
    net: _Network, actor_id: str
) -> dict[str, dict[str, EmbargoConsentState]]:
    """Every participant's consent rows as *actor_id*'s store holds them."""
    case = net.case(actor_id)
    states: dict[str, dict[str, EmbargoConsentState]] = {}
    for member, participant_id in case.actor_participant_index.items():
        participant = net.stores[actor_id].read(participant_id)
        assert isinstance(participant, CaseParticipant)
        states[member] = {
            row.embargo_id: row.state for row in participant.embargo_consents
        }
    return states


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("EP-09-003")
@pytest.mark.spec("TB-06-007")
def test_a_participant_with_pxa_set_rejects_a_relayed_invite_to_the_case_manager() -> (
    None
):
    """A public case refuses the relayed Invite and answers with a Reject (#4104)."""
    net = _Network("https://example.org/cases/relay-replay-pxa")
    _propose(net, "public", 90)
    _set_pxa(net, OWNER)
    em_before = net.case(OWNER).current_status.em.state
    consent_before = _consent_states(net, OWNER)
    (invite,) = net.queued(MANAGER, to=OWNER, type_="Invite")

    ((_, verdict),) = net.deliver(MANAGER, to=OWNER, type_="Invite")

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert verdict.reason is not None
    assert "EMB-01-002" in verdict.reason
    (reject,) = net.queued(OWNER, to=MANAGER, type_="Reject")
    assert reject.to == [MANAGER]
    sealed = read_sealed_body_dict(net.stores[OWNER], reject.id_)
    assert sealed is not None
    assert sealed["object"]["id"] == invite.id_
    # The refusal moves no case EM or consent state (EP-09-003).
    assert net.case(OWNER).current_status.em.state == em_before
    assert _consent_states(net, OWNER) == consent_before
    # The Reject reaches the CASE_MANAGER as a routable activity.
    ((type_, answered),) = net.deliver(OWNER, to=MANAGER, type_="Reject")
    assert answered.disposition is HandlerDisposition.APPLIED, (
        type_,
        answered.reason,
    )


@pytest.mark.spec("EMB-03-003")
@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("VP-11-012")
@pytest.mark.spec("TB-06-007")
@pytest.mark.spec("EMB-03-004")
def test_a_participant_with_pxa_set_answers_a_revision_with_a_reject_never_et() -> (
    None
):
    """A non-owner, non-manager answers a P/X/A revision with a Reject only.

    Termination is the case owner's or the delegated CASE_MANAGER's to
    initiate (EMB-03-003, EP-09-003, ADR-0113): the participant's store
    queues exactly one activity — the Reject of the Invite, to the
    CASE_MANAGER (EMB-03-004) — and its
    EM state and active embargo stay as they were.
    """
    net = _Network("https://example.org/cases/relay-replay-pxa-revision")
    _propose(net, "public-revision", 90)
    _set_pxa(net, BYSTANDER)
    before = net.case(BYSTANDER)
    em_before = before.current_status.em.state
    active_before = before.active_embargo_id
    assert active_before is not None, "the Invite must be a revision"
    outbox_before = set(net.stores[BYSTANDER].outbox_list())

    ((_, verdict),) = net.deliver(MANAGER, to=BYSTANDER, type_="Invite")

    assert verdict.disposition is HandlerDisposition.REFUSED
    queued = [
        cast(VultronActivity, net.stores[BYSTANDER].read(activity_id))
        for activity_id in net.stores[BYSTANDER].outbox_list()
        if activity_id not in outbox_before
    ]
    assert [(a.type_, a.to) for a in queued] == [("Reject", [MANAGER])]
    after = net.case(BYSTANDER)
    assert after.current_status.em.state == em_before
    assert after.active_embargo_id == active_before


def _bare_uri_invite_at_owner(net: _Network) -> tuple[Any, dict[str, Any]]:
    """The relayed Invite to OWNER, its terms cut to a bare URI.

    OWNER holds no copy of the terms, so the bare ``object`` cannot show
    that the Invite proposes an embargo rather than invites an actor: it is
    ``UNKNOWN_UNRESOLVABLE_OBJECT`` (SE-01-006), and the receiver names the
    terms to fetch from the CASE_MANAGER (AKM-05-007).
    """
    (invite,) = net.queued(MANAGER, to=OWNER, type_="Invite")
    body = read_sealed_body_dict(net.stores[MANAGER], invite.id_)
    assert body is not None
    # Altered after its outbox sealed it, so its author signs it again.
    body = resigned(body, object=body["object"]["id"])
    event = received_event(parse_activity(body), receiving_actor_id=OWNER)
    assert event.semantic_type is MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT
    (reference,) = references_to_fetch(
        event, net.stores[OWNER], OWNER, net.case_id
    )
    assert reference.object_id == body["object"]
    assert reference.host_actor_id == MANAGER
    return invite, body


def _receive_rehydrated(
    net: _Network, receiver: str, body: dict[str, Any]
) -> HandlerResult:
    """Route *body* at *receiver* after rehydrating it, as the inbox does."""
    activity = rehydrate(parse_activity(body), net.stores[receiver])
    assert isinstance(activity, as_Activity)
    return net.receive_event(
        receiver, received_event(activity, receiving_actor_id=receiver)
    )


def _receive_after_fetch(net: _Network, body: dict[str, Any]) -> HandlerResult:
    """OWNER stores the fetched terms, then rehydrates and routes *body*."""
    terms = net.stores[MANAGER].read(body["object"])
    assert isinstance(terms, EmbargoEvent)
    net.stores[OWNER].save(terms)
    return _receive_rehydrated(net, OWNER, body)


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("MSM-05-001")
@pytest.mark.spec("SE-01-006")
@pytest.mark.spec("AKM-05-007")
def test_a_bare_uri_invite_with_pxa_set_gets_an_er_once_its_terms_are_fetched() -> (
    None
):
    """Terms held by bare URI only: fetched, then the Reject names the Invite.

    The Reject answers the Invite, not the terms (EMB-01-002), but a bare
    ``object`` does not say the Invite is an embargo's (SE-01-006), so the
    receiver fetches the terms first (AKM-05-007) and then declines.
    """
    net = _Network("https://example.org/cases/relay-replay-pxa-uri")
    _propose(net, "public-uri", 90)
    _set_pxa(net, OWNER)
    invite, body = _bare_uri_invite_at_owner(net)
    assert net.queued(OWNER, to=MANAGER, type_="Reject") == []

    verdict = _receive_after_fetch(net, body)
    again = _receive_after_fetch(net, body)

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert verdict.reason is not None
    assert "EMB-01-002" in verdict.reason
    # The resend is refused again from the receipt stub, for the first
    # reason, and runs nothing (ADR-0154).
    assert again.disposition is HandlerDisposition.REFUSED
    assert again.reason == verdict.reason
    (reject,) = net.queued(OWNER, to=MANAGER, type_="Reject")
    sealed = read_sealed_body_dict(net.stores[OWNER], reject.id_)
    assert sealed is not None
    assert sealed["object"]["id"] == invite.id_
    # The proposer understands it: the Reject echoes the Invite as received, its
    # terms bare, and the CASE_MANAGER, which holds them, rehydrates it.
    received = _receive_rehydrated(net, MANAGER, sealed)
    assert received.disposition is HandlerDisposition.APPLIED, received.reason


@pytest.mark.spec("TB-06-007")
@pytest.mark.spec("EMB-02-004")
def test_a_case_manager_with_pxa_set_rejects_a_participants_acceptance() -> (
    None
):
    """A public case at the CASE_MANAGER answers an Accept with a Reject."""
    net = _Network("https://example.org/cases/relay-replay-pxa-accept")
    _propose(net, "public-accept", 90)
    net.deliver(MANAGER, to=BYSTANDER, type_="Invite")
    (invite,) = net.queued(MANAGER, to=BYSTANDER, type_="Invite")
    _set_pxa(net, MANAGER)

    ((_, verdict),) = net.deliver(BYSTANDER, to=MANAGER, type_="Accept")

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert verdict.reason is not None
    assert "EMB-02-004" in verdict.reason
    (reject,) = net.queued(MANAGER, to=BYSTANDER, type_="Reject")
    assert reject.to == [BYSTANDER]
    sealed = read_sealed_body_dict(net.stores[MANAGER], reject.id_)
    assert sealed is not None
    assert sealed["object"]["id"] == invite.id_


def _pxa_invite_body(
    net: _Network,
    sender: str,
    to: str,
    suffix: str,
    cc: list[str] | None = None,
) -> tuple[str, Any]:
    """An inline ``Invite(EmbargoEvent)`` from *sender* to *to* alone.

    *cc* names copy recipients that are not the invitee.
    """
    terms = make(
        as_EmbargoEvent,
        id_=f"{net.case_id}/embargo_events/{suffix}",
        content=f"Terms {suffix}",
        context=net.case_id,
        end_time=days_from_now(90),
    )
    proposal = em_propose_embargo_activity(
        terms,
        context=net.case_id,
        actor=sender,
        to=[to],
        cc=cc,
        id_=f"{net.case_id}/embargo_proposals/{suffix}",
        at=authored_at(),
    )
    return proposal.id_, json.loads(dump_outbound_body(proposal))


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("HP-01-003")
@pytest.mark.spec("TB-06-007")
def test_a_redelivered_invite_with_pxa_set_is_refused_once() -> None:
    """A re-delivery was answered on first arrival: no second Reject.

    It is refused again from the receipt stub the first refusal left, for
    the first reason, with nothing re-run (ADR-0154).
    """
    net = _Network("https://example.org/cases/relay-replay-pxa-again")
    _propose(net, "public-again", 90)
    _set_pxa(net, OWNER)
    (invite,) = net.queued(MANAGER, to=OWNER, type_="Invite")
    body = read_sealed_body_dict(net.stores[MANAGER], invite.id_)
    assert body is not None

    first = net.receive(OWNER, body)
    again = net.receive(OWNER, body)

    assert first.disposition is HandlerDisposition.REFUSED
    assert again.disposition is HandlerDisposition.REFUSED
    assert again.reason == first.reason
    assert len(net.queued(OWNER, to=MANAGER, type_="Reject")) == 1


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("HP-01-003")
def test_an_invite_answered_before_pxa_is_not_contradicted_on_redelivery() -> (
    None
):
    """An Invite accepted before the case went public gets no later Reject."""
    net = _Network("https://example.org/cases/relay-replay-pxa-late")
    _propose(net, "late", 90)
    (invite,) = net.queued(MANAGER, to=BYSTANDER, type_="Invite")
    body = read_sealed_body_dict(net.stores[MANAGER], invite.id_)
    assert body is not None
    net.deliver(MANAGER, to=BYSTANDER, type_="Invite")
    assert net.queued(BYSTANDER, to=MANAGER, type_="Accept")
    _set_pxa(net, BYSTANDER)

    verdict = net.receive(BYSTANDER, body)

    assert verdict.disposition is HandlerDisposition.SKIPPED
    assert net.queued(BYSTANDER, to=MANAGER, type_="Reject") == []


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("EP-09-003")
@pytest.mark.spec("PCR-08-001")
@pytest.mark.spec("HP-01-006")
def test_a_participant_refuses_a_peers_invite_and_answers_nobody() -> None:
    """A peer is no CASE_MANAGER: its Invite is refused and draws no Reject.

    A participant takes an Invite from the CASE_MANAGER alone (EP-09-003,
    PCR-08-001, ADR-0115), so the peer's Invite is refused before the P/X/A
    check and neither the peer nor the CASE_MANAGER is sent anything.
    """
    net = _Network("https://example.org/cases/relay-replay-pxa-peer")
    _set_pxa(net, OWNER)
    _invite_id, body = _pxa_invite_body(net, BYSTANDER, OWNER, "peer")

    verdict = net.receive(OWNER, body)

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert "CASE_MANAGER" in (verdict.reason or "")
    assert net.queued(OWNER, to=BYSTANDER) == []
    assert net.queued(OWNER, to=MANAGER) == []


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("HP-01-005")
def test_an_invite_with_pxa_set_addressed_to_another_actor_gets_no_er(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unaddressed copy is refused at the door, and not answered.

    EMB-01-002's refusal binds only the addressee (ADR-0118, #4132): a
    store named in neither ``to`` nor ``cc`` runs no tree, so P/X/A is
    never consulted and no Reject is built.
    """
    net = _Network("https://example.org/cases/relay-replay-pxa-misrouted")
    _set_pxa(net, BYSTANDER)
    _, body = _pxa_invite_body(net, MANAGER, OWNER, "misrouted")

    with caplog.at_level("WARNING"):
        verdict = net.receive(BYSTANDER, body)

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert verdict.reason is not None
    assert "neither the sender nor a recipient" in verdict.reason
    assert BYSTANDER in verdict.reason
    assert OWNER in verdict.reason
    assert net.queued(BYSTANDER, to=MANAGER) == []
    assert net.queued(BYSTANDER, to=OWNER) == []
    assert not any(
        "EMB-01-002" in record.getMessage() for record in caplog.records
    )


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("HP-01-005")
@pytest.mark.spec("HP-10-001")
def test_a_cc_copy_of_an_invite_with_pxa_set_gets_no_er(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A ``cc`` recipient is not addressed at all: no Reject.

    ``cc`` has no handler semantics and the extractor does not carry it into
    core (ADR-0109), so the copy is refused at the door check (HP-01-005)
    before any tree runs; only the invitee answers.
    """
    net = _Network("https://example.org/cases/relay-replay-pxa-cc")
    _set_pxa(net, BYSTANDER)
    _, body = _pxa_invite_body(net, MANAGER, OWNER, "cc-copy", cc=[BYSTANDER])

    with caplog.at_level("WARNING"):
        verdict = net.receive(BYSTANDER, body)

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert verdict.reason is not None
    assert "neither the sender nor a recipient" in verdict.reason
    assert net.queued(BYSTANDER, to=MANAGER) == []
    assert net.queued(BYSTANDER, to=OWNER) == []
    assert any(
        "HP-01-005" in record.getMessage() and record.levelname == "WARNING"
        for record in caplog.records
    )


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("TB-06-007")
def test_a_case_manager_with_pxa_set_rejects_a_proposal_to_its_proposer() -> (
    None
):
    """The CASE_MANAGER answers the proposer that sent the Invite."""
    net = _Network("https://example.org/cases/relay-replay-pxa-manager")
    _set_pxa(net, MANAGER)
    invite_id, body = _pxa_invite_body(net, PROPOSER, MANAGER, "to-manager")

    verdict = net.receive(MANAGER, body)

    assert verdict.disposition is HandlerDisposition.REFUSED
    (reject,) = net.queued(MANAGER, to=PROPOSER, type_="Reject")
    assert reject.to == [PROPOSER]
    assert net.queued(MANAGER, to=OWNER, type_="Invite") == []
    sealed = read_sealed_body_dict(net.stores[MANAGER], reject.id_)
    assert sealed is not None
    assert sealed["object"]["id"] == invite_id


def _manager_ports(net: _Network) -> dict[str, Any]:
    """The ports ``TriggerDispatcher`` hands a trigger run by the manager."""
    dl = net.stores[MANAGER]
    return {
        "trigger_activity": TriggerActivityAdapter(dl),
        "sync_port": SyncActivityAdapter(dl),
        "wire_render_port": As2WireRenderAdapter(),
    }


def _managing_owner_network(case_id: str, **kwargs: Any) -> _Network:
    """A network whose case owner is the CASE_MANAGER and has an actor."""
    net = _Network(case_id, owner=MANAGER, **kwargs)
    net.stores[MANAGER].create(
        make(as_Service, id_=MANAGER, name="Coordinator")
    )
    return net


def _manager_revises(net: _Network, *, days: int = 90) -> str:
    """The managing owner proposes a revision by trigger; return its id."""
    run_in_act(
        SvcProposeEmbargoRevisionUseCase(
            net.stores[MANAGER],
            ProposeEmbargoRevisionTriggerRequest(
                actor_id=MANAGER,
                case_id=net.case_id,
                end_time=days_from_now(days),
            ),
            **_manager_ports(net),
            clock=SystemClock(),
        )
    )
    (revision_id,) = net.case(MANAGER).proposed_embargo_ids
    return revision_id


@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("EP-09-008")
@pytest.mark.spec("RSH-08-004")
@pytest.mark.spec("TB-06-007")
def test_a_replica_follows_the_managing_owners_revision_by_trigger() -> None:
    """The owner is the CASE_MANAGER and decides by trigger (#4085).

    Its revision and its own acceptance are committed as ledger entries, so a
    replica that receives nothing but the ``Add(CaseLedgerEntry)``
    fan-out converges ``ACTIVE → REVISE → ACTIVE`` with it.  The revision is
    shorter than the initial terms, so the bystander stays a signatory
    (ADR-0093) and its stream is not paused (CM-10-005).
    """
    net = _managing_owner_network("https://example.org/cases/manager-owner")
    dl = net.stores[MANAGER]

    revision_id = _manager_revises(net, days=30)
    # The manager mails itself nothing (CLP-10-032); each participant gets
    # its relayed Invite (EP-09-002).
    assert net.queued(MANAGER, to=MANAGER) == []
    assert len(net.queued(MANAGER, to=BYSTANDER, type_="Invite")) == 1
    _replay_to_bystander(net)

    for actor_id in (MANAGER, BYSTANDER):
        case = net.case(actor_id)
        assert case.current_status.em.state == EM.REVISE, actor_id
        assert case.active_embargo_id == net.initial_embargo_id, actor_id
        assert case.proposed_embargo_ids == [revision_id], actor_id

    run_in_act(
        SvcAcceptEmbargoUseCase(
            dl,
            AcceptEmbargoTriggerRequest(actor_id=MANAGER, case_id=net.case_id),
            **_manager_ports(net),
            clock=SystemClock(),
        )
    )
    assert net.queued(MANAGER, to=MANAGER) == []
    _replay_to_bystander(net)

    for actor_id in (MANAGER, BYSTANDER):
        case = net.case(actor_id)
        assert case.current_status.em.state == EM.ACTIVE, actor_id
        assert case.active_embargo_id == revision_id, actor_id
        assert case.proposed_embargo_ids == [], actor_id


@pytest.mark.spec("CM-10-005")
@pytest.mark.spec("CM-10-006")
@pytest.mark.spec("EP-09-002")
@pytest.mark.spec("TB-06-007")
def test_a_lapsed_bystander_gets_its_invite_but_no_ledger_entry() -> None:
    """Longer terms lapse a silent signatory and pause its ledger stream.

    The managing owner activates a revision longer than the terms the
    bystander signed, before the bystander answers its Invite, so the
    bystander lapses (derived, ADR-0093, ADR-0122).  The activation's own
    entry, committed before the activation is applied, is the last it is
    sent: the content gate then withholds every later
    ``Add(CaseLedgerEntry)`` from it (CM-10-005), while its relayed
    Invite, which is embargo meta-protocol traffic, still reaches it
    directly.  Once it accepts, the paused stream is backfilled in log order
    and its replica converges on the new terms (CM-10-006).
    """
    net = _managing_owner_network("https://example.org/cases/lapsed-bystander")
    dl = net.stores[MANAGER]

    revision_id = _manager_revises(net, days=90)
    _replay_to_bystander(net)
    run_in_act(
        SvcAcceptEmbargoUseCase(
            dl,
            AcceptEmbargoTriggerRequest(actor_id=MANAGER, case_id=net.case_id),
            **_manager_ports(net),
            clock=SystemClock(),
        )
    )

    bystander = _participant(net, MANAGER, BYSTANDER)
    assert bystander.has_lapsed(net.case(MANAGER).embargo_register)
    assert not bystander.is_signatory(revision_id)
    # The activation is committed before it is applied (ADR-0124,
    # CLP-07-013), as on the received path, so its entry reaches the
    # bystander while it is still a signatory of the prior terms; nothing
    # after it does.
    ((_type, applied),) = net.deliver(MANAGER, to=BYSTANDER, type_=BROADCAST)
    assert applied.disposition is HandlerDisposition.APPLIED, applied.reason
    assert net.case(BYSTANDER).active_embargo_id == revision_id
    (invite,) = net.queued(MANAGER, to=BYSTANDER, type_="Invite")
    assert invite.to == [BYSTANDER]

    net.deliver(MANAGER, to=BYSTANDER, type_="Invite")
    delivered = net.deliver(BYSTANDER, to=MANAGER, type_="Accept")
    assert delivered, "the bystander did not answer its relayed Invite"
    for type_, verdict in delivered:
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            type_,
            verdict.reason,
        )
    assert _participant(net, MANAGER, BYSTANDER).is_signatory(revision_id)
    _replay_to_bystander(net)

    replica = net.case(BYSTANDER)
    assert replica.current_status.em.state == EM.ACTIVE
    assert replica.active_embargo_id == revision_id
    assert replica.proposed_embargo_ids == []


@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("EP-09-008")
@pytest.mark.spec("TB-06-007")
def test_a_replica_follows_the_managing_owners_first_proposal_by_trigger() -> (
    None
):
    """NONE → PROPOSED in the manager's store and the replica's (#4085)."""
    net = _managing_owner_network(
        "https://example.org/cases/manager-owner-propose", em_state=EM.NONE
    )

    run_in_act(
        SvcProposeEmbargoUseCase(
            net.stores[MANAGER],
            ProposeEmbargoTriggerRequest(
                actor_id=MANAGER,
                case_id=net.case_id,
                end_time=days_from_now(90),
            ),
            **_manager_ports(net),
            clock=SystemClock(),
        )
    )
    (proposal_id,) = net.case(MANAGER).proposed_embargo_ids
    assert net.queued(MANAGER, to=MANAGER) == []
    _replay_to_bystander(net)

    for actor_id in (MANAGER, BYSTANDER):
        case = net.case(actor_id)
        assert case.current_status.em.state == EM.PROPOSED, actor_id
        assert case.active_embargo_id is None, actor_id
        assert case.proposed_embargo_ids == [proposal_id], actor_id


@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("EP-09-008")
@pytest.mark.spec("TB-06-007")
def test_a_replica_follows_the_managing_owners_rejection_by_trigger() -> None:
    """ACTIVE → REVISE → ACTIVE on the prior terms when the manager rejects."""
    net = _managing_owner_network(
        "https://example.org/cases/manager-owner-reject"
    )
    _manager_revises(net)

    run_in_act(
        SvcRejectEmbargoUseCase(
            net.stores[MANAGER],
            RejectEmbargoTriggerRequest(actor_id=MANAGER, case_id=net.case_id),
            **_manager_ports(net),
            clock=SystemClock(),
        )
    )
    assert net.queued(MANAGER, to=MANAGER) == []
    _replay_to_bystander(net)

    for actor_id in (MANAGER, BYSTANDER):
        case = net.case(actor_id)
        assert case.current_status.em.state == EM.ACTIVE, actor_id
        assert case.active_embargo_id == net.initial_embargo_id, actor_id
        assert case.proposed_embargo_ids == [], actor_id


@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("EP-09-008")
@pytest.mark.spec("EMB-19-001")
@pytest.mark.spec("VP-11-011")
@pytest.mark.spec("VM-08-003")
@pytest.mark.spec("TB-06-007")
def test_a_replica_follows_the_managing_owners_termination_by_trigger() -> (
    None
):
    """ACTIVE → EXITED from the fan-out; the Update is sealed as committed.

    The manager commits its own termination ``Update(EmbargoEvent)``, so the
    sealed body names the case in ``context`` (VM-08-003) and the committed
    snapshot is that body unchanged (OX-07-001).  The ``Update`` is
    addressed to nobody; its ``Announce`` goes to every other participant,
    never to the manager itself (EMB-19-001, #4112, ADR-0203).
    """
    net = _managing_owner_network(
        "https://example.org/cases/manager-owner-terminate"
    )

    run_in_act(
        SvcTerminateEmbargoUseCase(
            net.stores[MANAGER],
            TerminateEmbargoTriggerRequest(
                actor_id=MANAGER, case_id=net.case_id
            ),
            **_manager_ports(net),
            clock=SystemClock(),
        )
    )
    assert net.queued(MANAGER, to=MANAGER) == []
    assert net.queued(MANAGER, to=BYSTANDER, type_="Update") == []
    (announce,) = net.queued(MANAGER, to=BYSTANDER, type_="Announce")
    terminate_id = _as_id(announce.object_)
    assert terminate_id is not None
    sealed = read_sealed_body_dict(net.stores[MANAGER], terminate_id)
    assert sealed is not None
    assert sealed["context"] == net.case_id
    (entry,) = [
        obj
        for obj in net.stores[MANAGER].list_objects("CaseLedgerEntry")
        if isinstance(obj, CaseLedgerEntry)
        and str(obj.semantic_type) == EMBARGO_TEARDOWN_SEMANTIC_TYPE
    ]
    assert entry.payload_snapshot == sealed

    _replay_to_bystander(net)

    for actor_id in (MANAGER, BYSTANDER):
        case = net.case(actor_id)
        assert case.current_status.em.state == EM.EXITED, actor_id
        assert case.active_embargo_id is None, actor_id


@pytest.mark.spec("CM-18-003")
@pytest.mark.spec("MSM-07-006")
@pytest.mark.spec("EMB-17-004")
@pytest.mark.spec("TB-06-007")
@pytest.mark.spec("MSM-07-025")
def test_termination_leaves_nobody_a_signatory_in_every_store() -> None:
    """Termination writes no consent, yet no record is bound afterwards.

    With no embargo in force nobody is a signatory or lapsed, on the manager
    and on a replica alike (ADR-0122); the rows are as they were.
    """
    net = _managing_owner_network(
        "https://example.org/cases/manager-owner-terminate-pec"
    )
    rows_before = _consent_states(net, MANAGER)
    run_in_act(
        SvcTerminateEmbargoUseCase(
            net.stores[MANAGER],
            TerminateEmbargoTriggerRequest(
                actor_id=MANAGER, case_id=net.case_id
            ),
            **_manager_ports(net),
            clock=SystemClock(),
        )
    )
    _replay_to_bystander(net)

    for actor_id in (MANAGER, BYSTANDER):
        states = _consent_states(net, actor_id)
        assert set(states) == {MANAGER, PROPOSER, BYSTANDER}, actor_id
        assert states == rows_before, actor_id
        assert net.case(actor_id).active_embargo_id is None, actor_id
        for member in states:
            participant = _participant(net, actor_id, member)
            register = net.case(actor_id).embargo_register
            assert not participant.is_signatory(None), (actor_id, member)
            assert not participant.has_lapsed(register), (actor_id, member)


def _faults(net: _Network, sender: str, to: str) -> list[Any]:
    """``Create(ProcessingFault)`` bodies *sender* queued for *to*."""
    bodies = []
    for activity in net.queued(sender, to=to, type_="Create"):
        body = read_sealed_body_dict(net.stores[sender], activity.id_)
        assert body is not None
        if body["object"]["type"] == "ProcessingFault":
            bodies.append(body)
    return bodies


@pytest.mark.spec("EP-09-010")
@pytest.mark.spec("MSM-05-001")
@pytest.mark.parametrize("recipients", [[OWNER, BYSTANDER], []])
@pytest.mark.spec("EP-09-026")
def test_an_invite_with_zero_or_several_recipients_gets_a_processing_fault(
    recipients: list[str],
) -> None:
    """A shape violation is received but not understood: fault, not a Reject."""
    net = _Network("https://example.org/cases/relay-replay-fault")
    _, body = _pxa_invite_body(net, MANAGER, OWNER, "shape")
    body["to"] = recipients
    body["cc"] = [OWNER]

    verdict = net.receive(OWNER, body)
    again = net.receive(OWNER, body)

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert verdict.reason is not None
    assert "EP-09-010" in verdict.reason
    assert again.disposition is HandlerDisposition.REFUSED
    (fault,) = _faults(net, OWNER, MANAGER)
    assert fault["object"]["failureClass"].endswith("MisroutedEmbargoInvite")
    assert fault["object"]["inReplyTo"] == body["id"]
    assert net.queued(OWNER, to=MANAGER, type_="Reject") == []


@pytest.mark.spec("EMB-02-004")
@pytest.mark.spec("HP-01-003")
@pytest.mark.spec("TB-06-007")
def test_a_redelivered_accept_with_pxa_set_is_answered_once() -> None:
    """The Accept-side refusal answers a repeated Accept once (EMB-02-004).

    The repeat is refused again from the receipt stub, for the first reason,
    with nothing re-run (ADR-0154).
    """
    net = _Network("https://example.org/cases/relay-replay-pxa-accept-again")
    _propose(net, "public-accept-again", 90)
    net.deliver(MANAGER, to=BYSTANDER, type_="Invite")
    _set_pxa(net, MANAGER)
    (accept,) = net.queued(BYSTANDER, to=MANAGER, type_="Accept")
    body = read_sealed_body_dict(net.stores[BYSTANDER], accept.id_)
    assert body is not None

    first = net.receive(MANAGER, body)
    again = net.receive(MANAGER, body)

    assert first.disposition is HandlerDisposition.REFUSED
    assert again.disposition is HandlerDisposition.REFUSED
    assert again.reason == first.reason
    assert len(net.queued(MANAGER, to=BYSTANDER, type_="Reject")) == 1


def _refused_invite(net: _Network, suffix: str) -> dict[str, Any]:
    """The CASE_MANAGER's relayed Invite to OWNER, with OWNER's P/X/A set."""
    _propose(net, suffix, 90)
    _set_pxa(net, OWNER)
    (invite,) = net.queued(MANAGER, to=OWNER, type_="Invite")
    body = read_sealed_body_dict(net.stores[MANAGER], invite.id_)
    assert body is not None
    return body


@pytest.mark.spec("ID-04-005")
@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("HP-01-003")
@pytest.mark.spec("EMB-01-006")
@pytest.mark.spec("EMB-01-007")
def test_a_refusal_whose_queue_write_failed_is_queued_on_redelivery(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Reject is sealed before it is queued: a failed queue write loses nothing.

    The sealed body is the record that the Reject was sent, so a redelivery that
    reads it as "already answered" must still see the Reject queued (ID-04-005).
    """
    net = _Network("https://example.org/cases/relay-replay-pxa-queue-fails")
    body = _refused_invite(net, "queue-fails")
    owner_dl = net.stores[OWNER]

    def _outbox_down(activity_id: str) -> None:
        raise RuntimeError("outbox unavailable")

    with monkeypatch.context() as broken:
        broken.setattr(owner_dl, "outbox_append", _outbox_down)
        with pytest.raises(VultronBTInternalError, match="outbox unavailable"):
            net.receive(OWNER, body)
    assert net.queued(OWNER, to=MANAGER, type_="Reject") == []

    again = net.receive(OWNER, body)
    third = net.receive(OWNER, body)

    assert again.disposition is HandlerDisposition.SKIPPED
    assert third.disposition is HandlerDisposition.SKIPPED
    (reject,) = net.queued(OWNER, to=MANAGER, type_="Reject")
    sealed = read_sealed_body_dict(owner_dl, reject.id_)
    assert sealed is not None
    assert sealed["object"]["id"] == body["id"]


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("HP-01-003")
def test_a_refusal_with_no_trigger_port_keeps_the_pxa_reason() -> None:
    """The stage declares the refusal though its Reject was never built."""
    case_id = "https://example.org/cases/relay-replay-pxa-no-port-reason"
    net = _Network(case_id)
    body = _refused_invite(net, "no-port-reason")

    verdict = net.receive(OWNER, body, without=frozenset({"trigger_activity"}))

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert verdict.reason == (
        f"EMB-01-002: P/X/A set on case '{case_id}'; embargo proposal rejected"
    )


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("MSM-05-001")
def test_a_refusal_with_no_trigger_port_stands_without_its_er(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A receiver composed without the port refuses, says so, and sends no Reject."""
    net = _Network("https://example.org/cases/relay-replay-pxa-no-port")
    body = _refused_invite(net, "no-port")

    with caplog.at_level("WARNING"):
        verdict = net.receive(
            OWNER, body, without=frozenset({"trigger_activity"})
        )

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert "trigger_activity unavailable" in caplog.text
    assert net.queued(OWNER, to=MANAGER, type_="Reject") == []
    # A refusal keeps the receipt, not the message (CLP-10-018).
    owner_dl = net.stores[OWNER]
    assert owner_dl.read(body["id"]) is None
    record = received_record(owner_dl, body["id"])
    assert record is not None
    assert record.is_receipt_stub


@pytest.mark.spec("EP-09-010")
@pytest.mark.spec("MSM-05-001")
@pytest.mark.spec("EP-09-026")
def test_an_invite_naming_no_embargo_gets_a_processing_fault() -> None:
    """An Invite with no embargo is received but not understood: a fault."""
    net = _Network("https://example.org/cases/relay-replay-no-embargo")
    _, body = _pxa_invite_body(net, MANAGER, OWNER, "no-embargo")
    event = received_event(parse_activity(signed_body(body))).model_copy(
        update={"receiving_actor_id": OWNER, "object_": None}
    )

    verdict = net.receive_event(OWNER, event)
    again = net.receive_event(OWNER, event)

    assert verdict.disposition is HandlerDisposition.REFUSED
    assert again.disposition is HandlerDisposition.REFUSED
    (fault,) = _faults(net, OWNER, MANAGER)
    assert fault["object"]["failureClass"].endswith(
        "EmbargoInviteWithoutEmbargo"
    )
    assert fault["object"]["inReplyTo"] == body["id"]
    assert net.queued(OWNER, to=MANAGER, type_="Reject") == []


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("MV-09-001")
@pytest.mark.spec("SE-01-006")
def test_a_bare_uri_invite_on_a_private_case_is_fetched_and_not_answered() -> (
    None
):
    """Outside P/X/A a bare-URI Invite is not refused once its terms arrive."""
    net = _Network("https://example.org/cases/relay-replay-uri-private")
    _propose(net, "uri-private", 90)
    _, body = _bare_uri_invite_at_owner(net)

    verdict = _receive_after_fetch(net, body)

    assert verdict.disposition is not HandlerDisposition.REFUSED, (
        verdict.reason
    )
    assert net.queued(OWNER, to=MANAGER) == []
    assert_held_only_as_received(net.stores[OWNER], body["id"])


@pytest.mark.spec("EMB-02-004")
@pytest.mark.spec("HP-01-003")
def test_an_accept_of_an_invite_the_receiver_does_not_hold_sends_no_reject() -> (
    None
):
    """An Accept naming an Invite this store never saw gets no Reject."""
    net = _Network("https://example.org/cases/relay-replay-pxa-accept-unheld")
    _propose(net, "accept-unheld", 90)
    net.deliver(MANAGER, to=BYSTANDER, type_="Invite")
    _set_pxa(net, MANAGER)
    (accept,) = net.queued(BYSTANDER, to=MANAGER, type_="Accept")
    body = read_sealed_body_dict(net.stores[BYSTANDER], accept.id_)
    assert body is not None
    body["object"]["id"] = f"{net.case_id}/embargo_proposals/never-sent"

    # The sender guard refuses an Accept of an Invite the receiver never
    # recorded before any Reject is routed (HP-01-006, ADR-0115).
    result = net.receive(MANAGER, body)

    assert result.disposition is HandlerDisposition.REFUSED
    assert net.queued(MANAGER, to=BYSTANDER, type_="Reject") == []
