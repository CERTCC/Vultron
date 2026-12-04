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
"""No coordination decision may depend on arrival order (SYNC-19, ADR-0161).

The transport promises no order (ADR-0037), so a message the CASE_MANAGER
sends outside the ledger can reach a participant before, between or after
the ledger entries it relates to.  ``TestRevisionInvitePermutations``
delivers one such scenario in every order and asserts one final case file.
The other tests pin an order dependency the arrival-order audit found, each
delivering its messages in either order; a dependency still open is a
``xfail(strict=True)`` test that fails loudly once its Bug is fixed.
"""

import itertools
import json
from collections.abc import Callable
from typing import Any, cast

import pytest

from test.core.use_cases.received import (
    test_embargo_ending_notices as notices,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from test.support.embargo_register import activate, propose
from test.support.future_dates import days_from_now
from test.support.ledger import ledger_entries
from test.support.ledger_rebuild import case_file_differences
from test.support.objects import authored_at, make
from test.support.received import MakePayload
from test.support.relayed_invite import (
    COORD,
    INVITEE,
    answers_in_outbox,
    deliver_relayed_invite,
    seed_invitee_case,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.services.held_ledger_announces import held_ledger_announces
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import (
    EmbargoRegisterStatus,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.embargo import (
    InviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
    announce_embargo_activity,
    em_propose_embargo_activity,
    rm_close_case_activity,
    terminate_embargo_activity,
    withdraw_from_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Invite
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from ._ledger_network import BYSTANDER, MANAGER, LedgerNetwork
from .test_embargo_activation_copy import _propose
from .test_embargo_answer_idempotency import _answer_body, _invited

_PROPOSAL_TYPE = "invite_to_embargo_on_case"


def _bodies_for(net: LedgerNetwork, recipient: str) -> list[dict[str, Any]]:
    """The sealed bodies the CASE_MANAGER queued for *recipient*, in order."""
    return [
        cast(dict[str, Any], read_sealed_body_dict(net.stores[MANAGER], a.id_))
        for a in net.queued(MANAGER, to=recipient)
    ]


def _entry(body: dict[str, Any]) -> dict[str, Any]:
    """The ``CaseLedgerEntry`` an ``Add`` carries, or ``{}``."""
    obj = body.get("object")
    if body.get("type") != "Add" or not isinstance(obj, dict):
        return {}
    return obj if obj.get("type") == "CaseLedgerEntry" else {}


def _answers(net: LedgerNetwork, actor: str, invite_id: str) -> list[str]:
    """The types of *actor*'s queued answers to *invite_id*.

    A gap ``Reject(CaseLedgerEntry)`` the replica sends on an entry that
    overtook its predecessor is replication signalling, not an answer.
    """
    answers = []
    for activity in net.queued(actor, to=MANAGER):
        body = read_sealed_body_dict(net.stores[actor], activity.id_) or {}
        obj = body.get("object")
        obj_id = obj.get("id") if isinstance(obj, dict) else obj
        if obj_id == invite_id:
            answers.append(str(body.get("type")))
    return answers


def _addressed_to(entry: dict[str, Any], actor: str) -> bool:
    """Whether the activity *entry* records was sent to *actor*."""
    snapshot = entry.get("payloadSnapshot") or {}
    recipients = snapshot.get("to") or []
    if isinstance(recipients, str):
        recipients = [recipients]
    return actor in recipients


def _stored_hashes(net: LedgerNetwork, actor: str) -> set[str]:
    """The hashes of the entries *actor*'s replica has stored."""
    return {
        e.entry_hash for e in ledger_entries(net.stores[actor], net.case_id)
    }


def _held_hashes(net: LedgerNetwork, actor: str) -> set[str]:
    """The hashes of the entries *actor*'s replica holds out of order."""
    return {
        h.entry_hash
        for h in held_ledger_announces(net.stores[actor], net.case_id)
    }


class TestRevisionInvitePermutations:
    """The revision Invite races its own ledger entries (EP-09-002, SYNC-19).

    A revision proposal reaches a participant as three related units: the
    ``Add`` of the proposal entry (its ``PROPOSE`` register step); the
    relayed ``Invite(EmbargoEvent)``; and the rest of the act's entries in
    chain order, which end with the entry recording the Invite's emission to
    that participant.  Each of the six orders of the three is delivered, and
    the test first checks that the order really happened.  When the entries
    arrive, the replica holds them out of order if the proposal has not come
    yet, and stores them if it has.  When the Invite arrives, the replica
    has stored the proposal entry only if the proposal came first, has stored
    the emission entry only if both entry units did, and holds it only if the
    entries came first and the proposal last.  Every order
    must leave the participant with the CASE_MANAGER's case file, the relayed
    Invite indexed as the proposal it answers, and one answer.
    """

    @pytest.mark.spec("SYNC-19-006")
    @pytest.mark.spec("SYNC-19-005")
    @pytest.mark.spec("SYNC-19-004")
    @pytest.mark.spec("SYNC-19-001")
    @pytest.mark.spec("SYNC-19-002")
    @pytest.mark.spec("SYNC-19-003")
    @pytest.mark.parametrize(
        "order",
        list(itertools.permutations(range(3))),
        ids=lambda order: "-".join(
            ("proposal", "entries", "invite")[i] for i in order
        ),
    )
    def test_every_order_reaches_one_case_file(
        self, order: tuple[int, ...]
    ) -> None:
        net = LedgerNetwork(
            "https://example.org/cases/perm-" + "".join(map(str, order))
        )
        revision_id = _propose(net, "shorter", 20)
        bodies = _bodies_for(net, BYSTANDER)
        announces = [b for b in bodies if _entry(b)]
        invites = [b for b in bodies if b.get("type") == "Invite"]
        assert len(invites) == 1, [b.get("type") for b in bodies]
        proposal, *entries = announces
        assert _entry(proposal)["semanticType"] == _PROPOSAL_TYPE
        (emission,) = [
            b
            for b in entries
            if _entry(b)["semanticType"] == _PROPOSAL_TYPE
            and _addressed_to(_entry(b), BYSTANDER)
        ]
        units: tuple[list[dict[str, Any]], ...] = (
            [proposal],
            entries,
            [invites[0]],
        )

        emission_hash = _entry(emission)["entryHash"]
        stored_at_invite: set[str] = set()
        held_at_invite: set[str] = set()
        emission_held_on_arrival = False
        for unit in order:
            if unit == 2:
                stored_at_invite = _stored_hashes(net, BYSTANDER)
                held_at_invite = _held_hashes(net, BYSTANDER)
            for body in units[unit]:
                net.receive(BYSTANDER, body)
            if unit == 1:
                emission_held_on_arrival = emission_hash in _held_hashes(
                    net, BYSTANDER
                )

        # The order was realized, not undone by holding (SYNC-14): these
        # observations differ for each of the six orders.
        proposal_before_invite = order.index(0) < order.index(2)
        entries_before_invite = order.index(1) < order.index(2)
        entries_before_proposal = order.index(1) < order.index(0)
        assert emission_held_on_arrival is entries_before_proposal
        assert (_entry(proposal)["entryHash"] in stored_at_invite) is (
            proposal_before_invite
        )
        assert (emission_hash in stored_at_invite) is (
            proposal_before_invite and entries_before_invite
        )
        assert (emission_hash in held_at_invite) is (
            entries_before_invite and not proposal_before_invite
        )
        assert (
            case_file_differences(
                net.stores[MANAGER], net.stores[BYSTANDER], net.case_id
            )
            == []
        )
        replica = net.case(BYSTANDER)
        assert (
            replica.pending_embargo_proposal_index[revision_id]
            == (invites[0]["id"])
        )
        assert _answers(net, BYSTANDER, invites[0]["id"]) == ["Accept"]


# -- order dependencies the audit found (SYNC-19-001) ------------------------


@pytest.mark.spec("SYNC-19-001")
@pytest.mark.spec("EP-09-005")
def test_owner_answer_to_first_proposal_does_not_depend_on_its_entry(
    make_payload: Callable[..., Any],
) -> None:
    """The owner's answer is the same whether the PROPOSE entry came first.

    The proposal's own register entry is not "an embargo that exists", so
    the owner auto-accepts a first proposal inside its policy in both orders.
    """
    answers = {}
    for entry_first in (False, True):
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=INVITEE)
        case, embargo = seed_invitee_case(
            dl,
            f"https://example.org/cases/owner-first-{entry_first}",
            em_state=EM.NONE,
            roles=[CVDRole.CASE_OWNER],
            proposal_days=10,
            policy_days=30,
        )
        if entry_first:
            # The proposal's ledger entry is its PROPOSE register step.
            propose(case, embargo)
            dl.save(case)
        deliver_relayed_invite(dl, case, embargo, make_payload)
        answers[entry_first] = answers_in_outbox(dl, INVITEE)
        # One in-memory store per actor id: close it before the next order.
        dl.close()

    # The owner's acceptance is its activation for the case (ADR-0199).
    assert answers[False] == ["Update"]
    assert answers[True] == answers[False]


def _apply_decision(
    dl: SqliteDataLayer, case_id: str, embargo_id: str
) -> None:
    """Apply the PROPOSE and ACTIVATE entries for *embargo_id* to a replica."""
    stored = dl.read_case(case_id)
    assert stored is not None
    propose(stored, embargo_id)
    activate(stored, embargo_id)
    dl.save(stored)


@pytest.mark.spec("SYNC-19-001")
@pytest.mark.spec("EP-08-003")
def test_late_relayed_invite_leaves_the_same_proposal_index(
    make_payload: Callable[..., Any],
) -> None:
    """The proposal index ends the same whether the Invite came first."""
    indexes = {}
    for invite_first in (True, False):
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=INVITEE)
        case, embargo = seed_invitee_case(
            dl,
            f"https://example.org/cases/late-invite-{invite_first}",
            em_state=EM.NONE,
            roles=[CVDRole.VENDOR],
            proposal_days=10,
            policy_days=30,
        )
        if invite_first:
            deliver_relayed_invite(dl, case, embargo, make_payload)
            _apply_decision(dl, case.id_, embargo.id_)
        else:
            _apply_decision(dl, case.id_, embargo.id_)
            stored = dl.read_case(case.id_)
            assert stored is not None
            deliver_relayed_invite(dl, stored, embargo, make_payload)
        final = dl.read_case(case.id_)
        assert final is not None
        indexes[invite_first] = dict(final.pending_embargo_proposal_index)
        dl.close()

    # A decided proposal is not pending (EP-08-003), in either order.
    assert indexes[True] == {}
    assert indexes[True] == indexes[False]


def _deliver(
    dl: SqliteDataLayer, invite: as_Invite, make_payload: MakePayload
) -> HandlerResult:
    """Deliver one relayed *invite* to ``INVITEE``, as often as called."""
    return run_in_act(
        InviteToEmbargoOnCaseReceivedUseCase(
            dl,
            make_payload(invite, receiving_actor_id=INVITEE),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
    )


@pytest.mark.spec("ID-04-004")
@pytest.mark.spec("SYNC-19-001")
@pytest.mark.parametrize("invite_first", [True, False])
def test_a_redelivered_relayed_invite_is_answered_once(
    make_payload: Callable[..., Any], invite_first: bool
) -> None:
    """One Invite, delivered twice around its decision, gets one Accept.

    In one order the ACTIVATE step takes the Invite out of the proposal
    index after it was answered; in the other the Invite arrives after the
    decision and is never indexed.  Either way the index cannot latch the
    redelivery, so the answer itself does (ID-04-004).
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=INVITEE)
    case, embargo = seed_invitee_case(
        dl,
        f"https://example.org/cases/redelivered-{invite_first}",
        em_state=EM.NONE,
        roles=[CVDRole.VENDOR],
        proposal_days=10,
        policy_days=30,
    )
    invite = em_propose_embargo_activity(
        embargo=embargo,
        context=case.id_,
        actor=COORD,
        to=[INVITEE],
        at=authored_at(),
    )
    if invite_first:
        first = _deliver(dl, invite, make_payload)
        _apply_decision(dl, case.id_, embargo.id_)
    else:
        _apply_decision(dl, case.id_, embargo.id_)
        first = _deliver(dl, invite, make_payload)
    stored = dl.read_case(case.id_)
    assert stored is not None
    assert stored.pending_embargo_proposal_index == {}

    again = _deliver(dl, invite, make_payload)

    assert first.disposition is HandlerDisposition.APPLIED
    assert again.disposition is HandlerDisposition.SKIPPED
    assert answers_in_outbox(dl, INVITEE) == ["Accept"]
    dl.close()


@pytest.mark.spec("ID-04-004")
@pytest.mark.spec("CM-18-003")
def test_an_invite_redelivered_after_a_changed_answer_sends_no_accept(
    make_payload: Callable[..., Any],
) -> None:
    """Accept, then the invitee's own Reject, then the Invite again: no Accept.

    The redelivery is a repeat of an Invite already answered, so it neither
    restores the first answer nor queues another.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=INVITEE)
    case, embargo = seed_invitee_case(
        dl,
        "https://example.org/cases/redelivered-after-reject",
        em_state=EM.NONE,
        roles=[CVDRole.VENDOR],
        proposal_days=10,
        policy_days=30,
    )
    invite = em_propose_embargo_activity(
        embargo=embargo,
        context=case.id_,
        actor=COORD,
        to=[INVITEE],
        at=authored_at(),
    )
    _deliver(dl, invite, make_payload)
    reject_id, _ = TriggerActivityAdapter(dl).reject_embargo(
        proposal_id=invite.id_,
        case_id=case.id_,
        actor=INVITEE,
        to=[COORD],
        at=authored_at(),
    )
    dl.outbox_append(reject_id)

    again = _deliver(dl, invite, make_payload)

    assert again.disposition is HandlerDisposition.SKIPPED
    assert answers_in_outbox(dl, INVITEE) == ["Accept", "Reject"]
    dl.close()


@pytest.mark.spec("ID-04-004")
@pytest.mark.spec("EMB-01-002")
def test_an_invite_redelivered_after_its_pxa_refusal_is_refused_once(
    make_payload: Callable[..., Any],
) -> None:
    """P/X/A set: the Invite's automatic Reject is one activity, sent once.

    The refusal's Reject keeps the id derived from (invitee, Invite), so the
    redelivery finds it already sent (``requeue_embargo_refusal``) and the
    answered-Invite guard sees it too (``answered_embargo_invite``).  A
    fresh id would queue a second Reject for the same Invite.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=INVITEE)
    case, embargo = seed_invitee_case(
        dl,
        "https://example.org/cases/redelivered-after-pxa-refusal",
        em_state=EM.NONE,
        roles=[CVDRole.VENDOR],
        proposal_days=10,
        policy_days=30,
    )
    stored = dl.read_case(case.id_)
    assert stored is not None
    stored.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
    dl.save(stored)
    invite = em_propose_embargo_activity(
        embargo=embargo,
        context=case.id_,
        actor=COORD,
        to=[INVITEE],
        at=authored_at(),
    )

    first = _deliver(dl, invite, make_payload)
    again = _deliver(dl, invite, make_payload)

    assert first.disposition is HandlerDisposition.REFUSED, first.reason
    assert again.disposition is HandlerDisposition.SKIPPED, again.reason
    assert answers_in_outbox(dl, INVITEE) == ["Reject"]
    assert TriggerActivityAdapter(dl).answered_embargo_invite(
        INVITEE, invite.id_
    )
    dl.close()


@pytest.mark.spec("SYNC-19-001")
@pytest.mark.spec("SYNC-19-002")
@pytest.mark.spec("CM-31-042")
def test_paused_signatory_ending_notices_converge_in_either_order() -> None:
    """``Announce(R1)`` then ``Remove(R1)`` ends the same in either order."""
    outcomes = {}
    for announce_first in (True, False):
        replica = notices._Replica(notices.REMOVED)
        revision = make(
            as_EmbargoEvent,
            id_=notices.REVISION_ID,
            context=notices.CASE_ID,
            end_time=days_from_now(30),
        )
        announce = announce_embargo_activity(
            revision,
            context=notices.CASE_ID,
            actor=notices.MANAGER,
            to=[replica.actor_id],
            at=authored_at(),
        )
        remove = terminate_embargo_activity(
            revision,
            EmbargoTermination.other(),
            context=notices.CASE_ID,
            actor=notices.MANAGER,
            to=[replica.actor_id],
            at=authored_at(),
        )
        for activity in (
            (announce, remove) if announce_first else (remove, announce)
        ):
            replica.receive(activity)
        case = replica.case()
        outcomes[announce_first] = (
            case.current_status.em.state,
            case.active_embargo_id,
            tuple(
                (entry.id_, entry.status) for entry in case.embargo_register
            ),
            tuple(
                (row.embargo_id, row.state)
                for row in replica.record().embargo_consents
            ),
        )
        replica.dl.close()

    # The Remove ends the revision, in either order: R0 superseded by R1,
    # and R1 terminated, with the same consent rows.
    assert outcomes[True][:3] == (
        EM.EXITED,
        None,
        (
            (notices.EMBARGO_ID, EmbargoRegisterStatus.SUPERSEDED),
            (notices.REVISION_ID, EmbargoRegisterStatus.TERMINATED),
        ),
    )
    assert outcomes[True] == outcomes[False]


def _record(net: LedgerNetwork, actor: str) -> CaseParticipant:
    """*actor*'s participant record in the CASE_MANAGER's store."""
    case = net.case(MANAGER)
    participant = net.stores[MANAGER].read(case.actor_participant_index[actor])
    assert isinstance(participant, CaseParticipant)
    return participant


def _consent(net: LedgerNetwork, actor: str, embargo_id: str) -> str:
    return str(_record(net, actor).consent_for(embargo_id))


@pytest.mark.spec("SYNC-19-001")
def test_same_sender_answers_record_one_consent_in_either_order() -> None:
    """An Accept then a Reject of one Invite record one consent in any order."""
    consents = {}
    # Each order runs in a network of its own case. The actors' in-memory
    # stores are shared by actor id, so every id an order mints names its
    # order, and nothing one order receives is a repeat of the other's.
    for send_order in (True, False):
        net = LedgerNetwork(
            f"https://example.org/cases/two-answers-{send_order}"
        )
        embargo_id, invite_id = _invited(net, BYSTANDER, "two-answers")
        # Each answer is numbered as its sender sends it, the Accept first
        # (SYNC-21-001), whatever order the network then delivers them in.
        accept = net.stamp(
            _answer_body(
                net,
                BYSTANDER,
                invite_id,
                accept=True,
                tag=f"accept-{send_order}",
            )
        )
        reject = net.stamp(
            _answer_body(
                net,
                BYSTANDER,
                invite_id,
                accept=False,
                tag=f"reject-{send_order}",
            )
        )
        for body in (accept, reject) if send_order else (reject, accept):
            net.receive(MANAGER, body)
        consents[send_order] = _consent(net, BYSTANDER, embargo_id)

    # The CASE_MANAGER judges them in their sender's order, so the answer
    # sent last decides in either arrival order (SYNC-21-008, ADR-0178).
    assert consents == {
        True: str(EmbargoConsentState.DECLINED),
        False: str(EmbargoConsentState.DECLINED),
    }


def _note_then_leave(
    name: str, leave_of: Callable[[LedgerNetwork], as_Activity]
) -> dict[bool, LedgerNetwork]:
    """A participant's note, then its *leave_of*, delivered in each order.

    Each is numbered as its sender sends it, the note first (SYNC-21-001),
    whatever order the network then delivers them in.  A Leave that arrives
    first is past a gap, so it is held, not judged (SYNC-21-010), until the
    note it was sent after arrives.  One case per order: the note's id
    carries its case, so neither order's note is a repeat of the other's.
    Returns each order's network, keyed on whether it delivered in send
    order.
    """
    networks = {}
    for send_order in (True, False):
        net = LedgerNetwork(f"https://example.org/cases/{name}-{send_order}")
        note = make(
            as_Note,
            id_=f"{net.case_id}/notes/before-leave",
            content="Sent before leaving",
            context=net.case_id,
            attributed_to=BYSTANDER,
        )
        add = add_note_to_case_activity(
            note,
            target=net.case(BYSTANDER),
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        )
        sent = [
            net.stamp(json.loads(dump_outbound_body(activity)))
            for activity in (add, leave_of(net))
        ]
        delivered = sent if send_order else sent[::-1]
        results = [net.receive(MANAGER, body) for body in delivered]
        # In send order each is judged as it arrives.  Out of order the Leave
        # is held (DEFERRED), and the note that fills the gap is applied,
        # which releases the Leave behind it.
        applied, held = HandlerDisposition.APPLIED, HandlerDisposition.DEFERRED
        assert [r.disposition for r in results] == (
            [applied, applied] if send_order else [held, applied]
        )
        assert [str(n) for n in net.case(MANAGER).notes] == [note.id_]
        networks[send_order] = net
    return networks


@pytest.mark.spec("SYNC-21-010")
@pytest.mark.spec("SYNC-21-008")
@pytest.mark.spec("SYNC-19-001")
def test_note_sent_before_leave_is_kept_in_either_order() -> None:
    """``Add(Note)`` then ``Leave(VulnerabilityCase)`` keep the note in either order."""
    networks = _note_then_leave(
        "note-leave",
        lambda net: rm_close_case_activity(
            net.case(BYSTANDER),
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        ),
    )

    # The note was sent while its sender was a participant, so it is kept,
    # and the sender has left the case in either order (#5203).
    for net in networks.values():
        assert _record(net, BYSTANDER).participant_statuses[-1].rm.state is (
            RM.CLOSED
        )


@pytest.mark.spec("SYNC-21-010")
@pytest.mark.spec("SYNC-21-008")
@pytest.mark.spec("SYNC-19-001")
def test_note_sent_before_embargo_leave_is_kept_in_either_order() -> None:
    """``Add(Note)`` then ``Leave(EmbargoEvent)`` keep the note in either order.

    Under the embargo in force a signatory that withdraws is no longer
    active (CM-10-004), so a note judged after its withdrawal would be
    refused with no notice, as the note before a ``Leave(VulnerabilityCase)``
    was (#5203).
    """

    def withdrawal(net: LedgerNetwork) -> as_Activity:
        # The sender withdraws as a signatory of the embargo in force.
        assert net.case(MANAGER).em_state is EM.ACTIVE
        assert _consent(net, BYSTANDER, net.initial_embargo_id) == str(
            EmbargoConsentState.AGREED
        )
        embargo = net.stores[BYSTANDER].read(net.initial_embargo_id)
        assert isinstance(embargo, as_EmbargoEvent)
        return withdraw_from_embargo_activity(
            embargo,
            context=net.case_id,
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        )

    networks = _note_then_leave("note-embargo-leave", withdrawal)

    # The note was sent while its sender was a signatory, so it is kept,
    # and the sender has withdrawn in either order (MSM-07-010).
    for net in networks.values():
        assert _consent(net, BYSTANDER, net.initial_embargo_id) == str(
            EmbargoConsentState.DECLINED
        )
