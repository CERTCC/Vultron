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
"""An embargo answer is idempotent per participant and invitation (#4597).

A repeated ``Accept`` or ``Reject`` of the same embargo Invite by the same
actor, under a new activity id, changes no state at the CASE_MANAGER, adds no
ledger entry and sends no message (CM-13-005, HP-01-014).  A *changed* answer
by the same actor is a consent change, not a repeat, and still flows; an
answer by a different participant is its own consent.

Every store is its own (TB-06-007), using the harness of
``test_embargo_relay_replay.py``.
"""

import json
from collections import Counter
from typing import Any, cast

import pytest
from py_trees.common import Status

from test.core.use_cases.received.conftest import refusal_notices_since
from test.support.act_runner import run_tree
from test.support.objects import authored_at
from test.support.owner_decision import owner_decision_body
from test.support.received import extract_stamped, received_activity
from test.support.signing import signed_body
from test.support.use_case_ports import use_case_ports
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.behaviors.act_key_scope import unscoped
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.received_run import find_node
from vultron.core.behaviors.embargo.answer_trees import (
    accept_invite_to_embargo_tree,
)
from vultron.core.behaviors.embargo.nodes.answer_repeat import (
    EmbargoAnswerNotRecordedNode,
    case_manager_admits_embargo_answer_guard,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent_semantic_types import (
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.use_cases.received.embargo.accept import (
    AcceptInviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.errors import VultronWiringError
from vultron.wire.as2.factories import (
    em_accept_embargo_activity,
    em_reject_embargo_activity,
    withdraw_from_embargo_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Invite

from ._ledger_network import (
    BROADCAST,
    BYSTANDER,
    MANAGER,
    OWNER,
    LedgerNetwork,
)
from .test_embargo_relay_replay import _owner_answers, _propose

ACCEPT_EVENT = "accept_invite_to_embargo_on_case"
REJECT_EVENT = "reject_invite_to_embargo_on_case"
WITHDRAW_EVENT = "withdraw_from_embargo_on_case"


def _invited(net: LedgerNetwork, actor: str, suffix: str) -> tuple[str, str]:
    """A revision is proposed and *actor* holds its relayed Invite.

    Returns ``(embargo_id, invite_id)``.  The Invite is delivered, so the
    actor's replica auto-answers it; that answer is left in the actor's
    outbox, undelivered, and the test sends its own, numbered as the
    auto-answer would have been (``withdraw_unsent_numbers``).
    """
    embargo_id = _propose(net, suffix, 90)
    net.deliver(MANAGER, to=actor, type_="Invite")
    net.withdraw_unsent_numbers(actor)
    invites = net.queued(MANAGER, to=actor, type_="Invite")
    return embargo_id, invites[-1].id_


def _answer_body(
    net: LedgerNetwork,
    actor: str,
    invite_id: str,
    *,
    accept: bool,
    tag: str,
    receiver: str = MANAGER,
) -> dict[str, Any]:
    """*actor*'s answer to *invite_id* under a fresh id, addressed to *receiver*."""
    # The actor holds the Invite as the body intake archived (DL-06-006).
    proposal = received_activity(net.stores[actor], invite_id)
    assert isinstance(proposal, as_Invite)
    build = (
        em_accept_embargo_activity if accept else em_reject_embargo_activity
    )
    activity = build(
        proposal,
        context=net.case_id,
        actor=actor,
        to=sorted({MANAGER, receiver}),
        id_=f"{actor}/answers/{tag}",
        at=authored_at(),
    )
    return cast(dict[str, Any], json.loads(dump_outbound_body(activity)))


def _answer(
    net: LedgerNetwork,
    actor: str,
    invite_id: str,
    *,
    accept: bool,
    tag: str,
    receiver: str = MANAGER,
) -> HandlerResult:
    """*actor* answers *invite_id* under a fresh activity id; *receiver* gets it."""
    body = _answer_body(
        net, actor, invite_id, accept=accept, tag=tag, receiver=receiver
    )
    return cast(HandlerResult, net.receive(receiver, body))


def _withdraw(
    net: LedgerNetwork, actor: str, embargo_id: str, *, tag: str
) -> HandlerResult:
    """*actor* leaves *embargo_id* with ``Leave(EmbargoEvent)`` (MSM-07-010)."""
    embargo = cast(Any, net.stores[actor].read(embargo_id))
    activity = withdraw_from_embargo_activity(
        embargo,
        context=net.case_id,
        actor=actor,
        to=[MANAGER],
        id_=f"{actor}/withdrawals/{tag}",
        at=authored_at(),
    )
    body = cast(dict[str, Any], json.loads(dump_outbound_body(activity)))
    return cast(HandlerResult, net.receive(MANAGER, body))


def _entries(net: LedgerNetwork) -> list[str]:
    return [
        str(obj.semantic_type)
        for obj in net.stores[MANAGER].list_objects("CaseLedgerEntry")
        if isinstance(obj, CaseLedgerEntry)
    ]


def _consent(
    net: LedgerNetwork, actor: str, embargo_id: str, *, store: str = MANAGER
) -> str:
    case = net.case(store)
    participant = net.stores[store].read(case.actor_participant_index[actor])
    assert isinstance(participant, CaseParticipant)
    return participant.consent_for(embargo_id)


def _snapshot(net: LedgerNetwork) -> dict[str, Any]:
    """Everything a repeat must leave as it was at the CASE_MANAGER."""
    dl = net.stores[MANAGER]
    case = net.case(MANAGER)
    rows = {}
    for member, participant_id in case.actor_participant_index.items():
        participant = dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)
        rows[member] = [r.model_dump() for r in participant.embargo_consents]
    return {
        "entries": _entries(net),
        "outbox": list(dl.outbox_list()),
        "rows": rows,
        "case": case.model_dump(exclude={"updated"}),
    }


@pytest.mark.spec("CM-13-005")
@pytest.mark.spec("HP-01-003")
@pytest.mark.parametrize("accept", [True, False], ids=["accept", "reject"])
def test_a_repeat_answer_under_a_new_id_changes_nothing(accept: bool) -> None:
    """A second identical answer adds no entry, no Announce, no state."""
    net = LedgerNetwork(
        f"https://example.org/cases/answer-repeat-{'a' if accept else 'r'}"
    )
    embargo_id, invite_id = _invited(net, BYSTANDER, "repeat")
    expected = (
        EmbargoConsentState.AGREED if accept else EmbargoConsentState.DECLINED
    )

    first = _answer(net, BYSTANDER, invite_id, accept=accept, tag="1")
    assert first.disposition is HandlerDisposition.APPLIED, first.reason
    assert _consent(net, BYSTANDER, embargo_id) == expected
    before = _snapshot(net)

    again = _answer(net, BYSTANDER, invite_id, accept=accept, tag="2")

    assert again.disposition is HandlerDisposition.SKIPPED, again.reason
    after = _snapshot(net)
    assert after["entries"] == before["entries"]
    assert after["outbox"] == before["outbox"]
    assert after["rows"] == before["rows"]
    assert after["case"] == before["case"]


@pytest.mark.spec("CM-13-005")
@pytest.mark.parametrize("accept", [True, False], ids=["accept", "reject"])
def test_another_participants_answer_is_still_its_own_consent(
    accept: bool,
) -> None:
    """The guard is per actor: a second participant's answer is recorded."""
    net = LedgerNetwork(
        f"https://example.org/cases/answer-other-{'a' if accept else 'r'}"
    )
    event = ACCEPT_EVENT if accept else REJECT_EVENT
    expected = (
        EmbargoConsentState.AGREED if accept else EmbargoConsentState.DECLINED
    )
    embargo_id, bystander_invite = _invited(net, BYSTANDER, "two-actors")
    net.deliver(MANAGER, to=OWNER, type_="Invite")
    (owner_invite,) = net.queued(MANAGER, to=OWNER, type_="Invite")

    first = _answer(net, BYSTANDER, bystander_invite, accept=accept, tag="b")
    assert first.disposition is HandlerDisposition.APPLIED, first.reason
    committed = _entries(net).count(event)

    second = _answer(net, OWNER, owner_invite.id_, accept=accept, tag="o")

    assert second.disposition is HandlerDisposition.APPLIED, second.reason
    assert _entries(net).count(event) == committed + 1
    assert _consent(net, OWNER, embargo_id) == expected
    assert _consent(net, BYSTANDER, embargo_id) == expected


@pytest.mark.spec("CM-13-005")
@pytest.mark.spec("MSM-07-004")
def test_a_reject_after_an_accept_is_a_consent_change() -> None:
    """Accept → Reject of a *proposed* embargo is a consent change, not a repeat.

    The row becomes ``DECLINED`` and the answer is ledgered.
    """
    net = LedgerNetwork("https://example.org/cases/answer-accept-then-reject")
    embargo_id, invite_id = _invited(net, BYSTANDER, "change-ar")
    accepted = _answer(net, BYSTANDER, invite_id, accept=True, tag="1")
    assert accepted.disposition is HandlerDisposition.APPLIED
    committed = _entries(net).count(REJECT_EVENT)

    rejected = _answer(net, BYSTANDER, invite_id, accept=False, tag="2")

    assert rejected.disposition is HandlerDisposition.APPLIED, rejected.reason
    assert _entries(net).count(REJECT_EVENT) == committed + 1
    assert _consent(net, BYSTANDER, embargo_id) == EmbargoConsentState.DECLINED


@pytest.mark.spec("MSM-07-014")
@pytest.mark.spec("MSM-07-010")
def test_a_reject_of_the_agreed_embargo_in_force_is_refused_leave_withdraws() -> (
    None
):
    """Accept → activation → Reject is refused: a Reject never withdraws.

    The refusal is decided before the commit, so nothing is ledgered and the
    row stays ``AGREED``; the signatory withdraws with ``Leave(EmbargoEvent)``.
    """
    net = LedgerNetwork("https://example.org/cases/answer-accept-then-leave")
    embargo_id, invite_id = _invited(net, BYSTANDER, "change-al")
    accepted = _answer(net, BYSTANDER, invite_id, accept=True, tag="1")
    assert accepted.disposition is HandlerDisposition.APPLIED
    _owner_answers(net, embargo_id)
    assert net.case(MANAGER).active_embargo_id == embargo_id
    entries = len(_entries(net))

    rejected = _answer(net, BYSTANDER, invite_id, accept=False, tag="2")

    assert rejected.disposition is HandlerDisposition.REFUSED
    assert "Leave(EmbargoEvent)" in (rejected.reason or "")
    assert len(_entries(net)) == entries
    assert _consent(net, BYSTANDER, embargo_id) == EmbargoConsentState.AGREED

    withdrawn = _withdraw(net, BYSTANDER, embargo_id, tag="3")

    assert withdrawn.disposition is HandlerDisposition.APPLIED, (
        withdrawn.reason
    )
    # The Leave, then its declined row as the CASE_MANAGER's own entry
    # (ADR-0124, CLP-07-013).
    assert _entries(net)[entries:] == [
        WITHDRAW_EVENT,
        UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
    ]
    assert _consent(net, BYSTANDER, embargo_id) == EmbargoConsentState.DECLINED


@pytest.mark.spec("CM-13-005")
@pytest.mark.spec("EMB-02-004")
def test_a_repeat_accept_on_a_public_case_sends_no_refusal() -> None:
    """The repeat guard runs before the P/X/A refusal, which sends a Reject.

    An Accept recorded before the case went public, repeated after, changes
    nothing and is answered with nothing.
    """
    net = LedgerNetwork("https://example.org/cases/answer-repeat-pxa")
    _embargo_id, invite_id = _invited(net, BYSTANDER, "repeat-pxa")
    first = _answer(net, BYSTANDER, invite_id, accept=True, tag="1")
    assert first.disposition is HandlerDisposition.APPLIED, first.reason
    # P/X/A set outside the ledger, as test setup (``bypass_ledger``).
    net.bypass_ledger()
    case = net.case(MANAGER)
    case.current_status.pxa.state = CS_pxa.Pxa
    net.stores[MANAGER].save(case)
    before = _snapshot(net)

    again = _answer(net, BYSTANDER, invite_id, accept=True, tag="2")

    assert again.disposition is HandlerDisposition.SKIPPED, again.reason
    assert net.queued(MANAGER, to=BYSTANDER, type_="Reject") == []
    assert _snapshot(net)["outbox"] == before["outbox"]
    assert _snapshot(net)["entries"] == before["entries"]


def test_the_repeat_guard_takes_only_an_answer_state() -> None:
    """Only AGREED and DECLINED are answers (CM-18-003)."""
    with pytest.raises(VultronWiringError):
        EmbargoAnswerNotRecordedNode(answer=EmbargoConsentState.INVITED)


@pytest.mark.spec("CM-13-005")
@pytest.mark.spec("CM-18-003")
@pytest.mark.spec("EMB-17-002")
@pytest.mark.parametrize(
    "activated", [False, True], ids=["proposed", "active"]
)
def test_an_accept_after_a_reject_records_the_new_answer(
    activated: bool,
) -> None:
    """Reject → Accept by one actor changes the recorded answer to ``AGREED``.

    The participant has just said it accepts, so its row moves straight from
    ``DECLINED`` to ``AGREED`` (CM-18-003): there is no re-invite step, real
    or bookkeeping, and no Invite is sent.  On the embargo in force the
    Accept follows a withdrawal
    (``Leave(EmbargoEvent)``, MSM-07-010), so the Accept is a late answer the
    CASE_MANAGER honours (EMB-17-002).
    """
    net = LedgerNetwork(
        "https://example.org/cases/answer-reject-then-accept"
        f"-{'active' if activated else 'proposed'}"
    )
    embargo_id, invite_id = _invited(net, BYSTANDER, "change-ra")
    if activated:
        agreed = _answer(net, BYSTANDER, invite_id, accept=True, tag="0")
        assert agreed.disposition is HandlerDisposition.APPLIED
        _owner_answers(net, embargo_id)
        assert net.case(MANAGER).active_embargo_id == embargo_id
        declined = _withdraw(net, BYSTANDER, embargo_id, tag="1")
    else:
        declined = _answer(net, BYSTANDER, invite_id, accept=False, tag="1")
    assert declined.disposition is HandlerDisposition.APPLIED, declined.reason
    assert _consent(net, BYSTANDER, embargo_id) == EmbargoConsentState.DECLINED
    entries = _entries(net)
    invites = net.queued(MANAGER, to=BYSTANDER, type_="Invite")

    accepted = _answer(net, BYSTANDER, invite_id, accept=True, tag="2")

    assert accepted.disposition is HandlerDisposition.APPLIED, accepted.reason
    assert _consent(net, BYSTANDER, embargo_id) == EmbargoConsentState.AGREED
    # Either way the Accept's own entry records the change: on the embargo
    # in force the CASE_MANAGER honours it by committing it as an on-time
    # Accept is, with no Update(EmbargoConsent) after it (CLP-07-002,
    # ADR-0152).
    added = Counter(_entries(net)) - Counter(entries)
    assert added == Counter(
        [MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE.value]
    )
    assert net.queued(MANAGER, to=BYSTANDER, type_="Invite") == invites


# Integration tier, with the rest of the LedgerNetwork replay group
# (#4917): about 9s idle plus a 2s teardown rebuild, so under the
# full unit run's load it can pass the 30s ceiling.
@pytest.mark.integration
@pytest.mark.spec("CM-13-005")
@pytest.mark.spec("EMB-17-003")
@pytest.mark.spec("CM-18-003")
@pytest.mark.spec("MSM-07-012")
def test_an_accept_after_a_reject_of_replaced_terms_is_not_recorded_on_them() -> (
    None
):
    """A changed answer to terms no longer current is not recorded on them.

    The bystander withdraws from embargo B, and B is then replaced by C.  Its
    Accept of B's Invite is an Accept of stale terms, refused with the
    refusal notice (MSM-07-012): B's row stays ``DECLINED``.  The
    CASE_MANAGER would invite it to C (EMB-17-003), but C's relay already
    invited it and that Invite is still open: an ``INVITED`` row takes no
    ``INVITE`` (CM-18-003), so no second Invite is sent and the row stays
    ``INVITED``.
    """
    net = LedgerNetwork("https://example.org/cases/answer-ra-replaced")
    stale_id, invite_id = _invited(net, BYSTANDER, "change-stale")
    agreed = _answer(net, BYSTANDER, invite_id, accept=True, tag="0")
    assert agreed.disposition is HandlerDisposition.APPLIED
    _owner_answers(net, stale_id)
    withdrawn = _withdraw(net, BYSTANDER, stale_id, tag="1")
    assert withdrawn.disposition is HandlerDisposition.APPLIED, (
        withdrawn.reason
    )
    current_id = _propose(net, "change-current", 120)
    _owner_answers(net, current_id)
    assert net.case(MANAGER).active_embargo_id == current_id
    invites = len(net.queued(MANAGER, to=BYSTANDER, type_="Invite"))

    accepted = _answer(net, BYSTANDER, invite_id, accept=True, tag="2")

    assert accepted.disposition is HandlerDisposition.REFUSED, accepted.reason
    assert "SUPERSEDED" in (accepted.reason or "")
    assert _consent(net, BYSTANDER, stale_id) == EmbargoConsentState.DECLINED
    assert _consent(net, BYSTANDER, current_id) == EmbargoConsentState.INVITED
    assert net.queued(MANAGER, to=BYSTANDER, type_="Invite")[invites:] == []


@pytest.mark.spec("CM-13-005")
@pytest.mark.spec("HP-01-005")
def test_a_repeat_at_a_replica_is_refused_not_skipped() -> None:
    """Only the CASE_MANAGER treats a repeat as a no-op.

    A replica that holds the recorded answer still refuses the copy, because
    it holds no role to act on it (HP-01-005), so the repeat guard does not
    turn the refusal into a ``SKIPPED``.
    """
    net = LedgerNetwork("https://example.org/cases/answer-repeat-replica")
    embargo_id, invite_id = _invited(net, BYSTANDER, "repeat-replica")
    first = _answer(net, BYSTANDER, invite_id, accept=True, tag="1")
    assert first.disposition is HandlerDisposition.APPLIED, first.reason
    net.deliver(MANAGER, to=OWNER, type_=BROADCAST)
    assert (
        _consent(net, BYSTANDER, embargo_id, store=OWNER)
        == EmbargoConsentState.AGREED
    )

    again = _answer(
        net, BYSTANDER, invite_id, accept=True, tag="2", receiver=OWNER
    )

    assert again.disposition is HandlerDisposition.REFUSED, again.reason


def _guard(
    net: LedgerNetwork,
    actor: str,
    embargo_id: str,
    answer: EmbargoConsentState,
) -> tuple[EmbargoAnswerNotRecordedNode, Status]:
    guard = case_manager_admits_embargo_answer_guard(
        net.case_id, embargo_id, actor, answer
    )
    node = unscoped(guard)
    assert isinstance(node, EmbargoAnswerNotRecordedNode)
    result = run_tree(
        BTBridge(datalayer=net.stores[MANAGER]), tree=guard, actor_id=MANAGER
    )
    return node, result.status


@pytest.mark.spec("CM-13-005")
@pytest.mark.parametrize(
    "answer",
    [EmbargoConsentState.AGREED, EmbargoConsentState.DECLINED],
    ids=["accept", "reject"],
)
def test_the_repeat_guard_admits_an_answer_with_no_recorded_one(
    answer: EmbargoConsentState,
) -> None:
    """No participant record, or no row for the embargo, is not a repeat."""
    net = LedgerNetwork(f"https://example.org/cases/answer-guard-{answer}")
    embargo_id, _invite_id = _invited(net, BYSTANDER, "guard")

    stranger, stranger_status = _guard(
        net, "https://example.org/actors/stranger", embargo_id, answer
    )
    unknown, unknown_status = _guard(
        net, BYSTANDER, f"{net.case_id}/embargo_events/unknown", answer
    )

    assert stranger_status is Status.SUCCESS
    assert not stranger.is_repeat
    assert unknown_status is Status.SUCCESS
    assert not unknown.is_repeat


@pytest.mark.spec("CM-13-005")
def test_the_accept_trees_own_repeat_guard_stops_a_repeat() -> None:
    """The in-tree guard is the one repeat check: no handler check precedes it."""
    net = LedgerNetwork("https://example.org/cases/answer-guard-tree")
    embargo_id, invite_id = _invited(net, BYSTANDER, "guard-tree")
    first = _answer(net, BYSTANDER, invite_id, accept=True, tag="1")
    assert first.disposition is HandlerDisposition.APPLIED, first.reason
    entries = _entries(net)
    tree = accept_invite_to_embargo_tree(
        case_id=net.case_id,
        embargo_id=embargo_id,
        accepting_actor_id=BYSTANDER,
        invite_id=invite_id,
        sender_rule=AcceptInviteToEmbargoOnCaseReceivedUseCase.sender_entitlement,
        expiry_out={},
    )

    event = extract_stamped(
        parse_activity(
            signed_body(
                _answer_body(net, BYSTANDER, invite_id, accept=True, tag="2")
            )
        ),
        at=net.stores[MANAGER],
    ).model_copy(update={"receiving_actor_id": MANAGER})

    result = run_tree(
        BTBridge(
            datalayer=net.stores[MANAGER],
            **use_case_ports(net.stores[MANAGER]),
        ),
        tree=tree,
        actor_id=MANAGER,
        activity=event,
    )

    assert result.status is Status.FAILURE
    guard = find_node(tree, EmbargoAnswerNotRecordedNode)
    assert guard is not None
    assert guard.is_repeat
    assert _entries(net) == entries


@pytest.mark.spec("MSM-07-037")
@pytest.mark.spec("MSM-07-028")
@pytest.mark.spec("CM-18-003")
@pytest.mark.spec("CLP-05-001")
def test_an_owner_that_declined_accepts_then_activates() -> None:
    """Reject, Accept, then Add: the order an owner that changes its mind uses.

    The owner's activation while its row reads ``DECLINED`` is refused with
    nothing committed, and the notice tells it to accept first (MSM-07-037).
    Its ``Accept(Invite(EmbargoEvent))`` then changes its answer (CM-18-003),
    and the activation that follows is admitted: the embargo is ``ACTIVE``
    and the owner's row ``AGREED`` (MSM-07-028, ADR-0180).
    """
    net = LedgerNetwork("https://example.org/cases/owner-reject-accept-add")
    embargo_id, invite_id = _invited(net, OWNER, "owner-raa")

    declined = _answer(net, OWNER, invite_id, accept=False, tag="1")
    assert declined.disposition is HandlerDisposition.APPLIED, declined.reason
    assert _consent(net, OWNER, embargo_id) == EmbargoConsentState.DECLINED
    entries = _entries(net)
    outbox = list(net.stores[MANAGER].outbox_list())

    refused_id, refused_body = owner_decision_body(
        net.stores[OWNER],
        net.case_id,
        embargo_id,
        owner=OWNER,
        manager=MANAGER,
        accept=True,
    )
    refused = net.receive(MANAGER, refused_body)

    assert refused.disposition is HandlerDisposition.REFUSED
    assert _entries(net) == entries
    assert _consent(net, OWNER, embargo_id) == EmbargoConsentState.DECLINED
    assert net.case(MANAGER).proposed_embargo_ids == [embargo_id]
    (notice,) = refusal_notices_since(net.stores[MANAGER], outbox, OWNER)
    assert notice["inReplyTo"] == refused_id
    assert "Accept the invitation" in str(notice["summary"])

    accepted = _answer(net, OWNER, invite_id, accept=True, tag="2")
    assert accepted.disposition is HandlerDisposition.APPLIED, accepted.reason
    assert _consent(net, OWNER, embargo_id) == EmbargoConsentState.AGREED

    _, activation = owner_decision_body(
        net.stores[OWNER],
        net.case_id,
        embargo_id,
        owner=OWNER,
        manager=MANAGER,
        accept=True,
    )
    activated = net.receive(MANAGER, activation)

    assert activated.disposition is HandlerDisposition.APPLIED, (
        activated.reason
    )
    case = net.case(MANAGER)
    assert case.active_embargo_id == embargo_id
    assert case.em_state == EM.ACTIVE
    assert _consent(net, OWNER, embargo_id) == EmbargoConsentState.AGREED
