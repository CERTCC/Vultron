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
"""A received embargo activity is acknowledged by its commit, not by an EK.

EMB-01-003, EMB-03-002, EMB-05-001 and EMB-07-001 to EMB-07-003 each name
the EM move a Participant makes on receipt, and say "Emit EK" is discharged
by the CASE_MANAGER's commit of the received activity, fanned out as
``Add(CaseLedgerEntry)``, with no EK message (EP-09-009, MSM-02-009).  Each
test here runs on a ``LedgerNetwork``, one store per actor (TB-06-007): the
CASE_MANAGER receives the activity, commits it and announces the entry, and
queues nothing else beyond the relays the act names; the bystander, a
non-manager participant, copies the entry from the broadcast alone, makes
the same EM move, and queues nothing.
"""

import json
from typing import cast

import pytest

from test.support.embargo_ack import (
    assert_ek_discharged_by_commit,
    assert_nothing_queued,
    queued_since,
)
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.owner_decision import owner_decision_body
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.wire.as2.factories import (
    em_propose_embargo_activity,
    terminate_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Announce,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from ._ledger_network import (
    BROADCAST,
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)
from .test_embargo_relay_replay import _propose

#: The participants other than the CASE_MANAGER, each of which gets its own
#: teardown ``Announce`` (EMB-19-003).
_OTHERS = frozenset({OWNER, PROPOSER, BYSTANDER})


def _assert_teardown_announced(
    net: LedgerNetwork, before: list[str], termination_id: str
) -> None:
    """Each ``Announce`` the CASE_MANAGER queued is the teardown of
    *termination_id*, one per other participant, addressed to it alone
    (EMB-19-001, EMB-19-003): none is an acknowledgement of the ET."""
    announces = [
        a
        for a in queued_since(net.stores[MANAGER], before)
        if isinstance(a, as_Announce)
    ]
    assert all(_as_id(a.object_) == termination_id for a in announces), [
        _as_id(a.object_) for a in announces
    ]
    recipients = [tuple(a.to or []) for a in announces]
    assert sorted(recipients) == sorted((r,) for r in _OTHERS), recipients


def _received_by_manager(
    net: LedgerNetwork, activity: as_Activity
) -> list[str]:
    """Deliver *activity* to the CASE_MANAGER, which must apply it; return
    the CASE_MANAGER's outbox as it stood before."""
    before = net.stores[MANAGER].outbox_list()
    verdict = net.receive(MANAGER, json.loads(dump_outbound_body(activity)))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    return before


def _bystander_copies(net: LedgerNetwork) -> None:
    """The bystander receives the CASE_MANAGER's ledger broadcast, and
    queues nothing in answer to it.

    A relayed Invite is not delivered: the bystander's answer to an
    invitation is its own decision (EMB-15), not an acknowledgement.
    """
    before = net.stores[BYSTANDER].outbox_list()
    delivered = net.deliver(MANAGER, to=BYSTANDER, type_=BROADCAST)
    assert delivered, "the CASE_MANAGER broadcast no ledger entry"
    for type_, verdict in delivered:
        # The CASE_MANAGER's Announce of an embargo's end changes nothing
        # at a replica the ledger reaches (ADR-0203); every ledger Add is
        # applied.
        allowed = (
            (HandlerDisposition.APPLIED, HandlerDisposition.SKIPPED)
            if type_ == "Announce"
            else (HandlerDisposition.APPLIED,)
        )
        assert verdict.disposition in allowed, (type_, verdict.reason)
    assert_nothing_queued(net.stores[BYSTANDER], before)


def _case(net: LedgerNetwork, actor_id: str) -> VulnerabilityCase:
    return net.case(actor_id)


def _terms(net: LedgerNetwork, suffix: str, days: int) -> as_EmbargoEvent:
    return make(
        as_EmbargoEvent,
        id_=f"{net.case_id}/embargo_events/{suffix}",
        content=f"Terms {suffix}",
        context=net.case_id,
        end_time=days_from_now(days),
    )


def _proposal(
    net: LedgerNetwork, terms: as_EmbargoEvent, *, actor: str, suffix: str
) -> as_Activity:
    return em_propose_embargo_activity(
        terms,
        context=net.case_id,
        actor=actor,
        to=[MANAGER],
        id_=f"{net.case_id}/embargo_proposals/{suffix}",
        at=authored_at(),
    )


def _termination(net: LedgerNetwork, embargo_id: str) -> as_Activity:
    """The owner's ET: ``Update(EmbargoEvent)`` with the embargo TERMINATED."""
    embargo = net.stores[OWNER].read(embargo_id)
    assert isinstance(embargo, as_EmbargoEvent)
    return terminate_embargo_activity(
        embargo,
        EmbargoTermination.other(),
        context=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )


# ---------------------------------------------------------------------------
# EMB-01-003: a counter EP in Proposed
# ---------------------------------------------------------------------------


@pytest.mark.spec("EMB-01-003")
@pytest.mark.spec("EP-09-009")
@pytest.mark.spec("TB-06-007")
def test_a_counter_proposal_in_proposed_is_acknowledged_by_its_commit() -> (
    None
):
    """A second EP at PROPOSED: EM stays PROPOSED with both proposals open,
    in the CASE_MANAGER's store and the bystander's; the counter is
    committed once and announced, relayed as an Invite, and no
    acknowledgement is queued by either."""
    net = LedgerNetwork(
        "https://example.org/cases/no-ek-counter-proposal",
        em_state=EM.PROPOSED,
    )
    first = net.initial_embargo_id
    counter = _terms(net, "counter", 30)
    net.stores[MANAGER].create(counter)
    proposal = _proposal(net, counter, actor=OWNER, suffix="counter")

    before = _received_by_manager(net, proposal)

    assert_ek_discharged_by_commit(
        net.stores[MANAGER],
        net.case_id,
        proposal.id_,
        before=before,
        also_queued={"Invite": 2},
    )
    _bystander_copies(net)
    for actor_id in (MANAGER, BYSTANDER):
        case = _case(net, actor_id)
        assert case.em_state is EM.PROPOSED, actor_id
        assert set(case.proposed_embargo_ids) == {first, counter.id_}, actor_id


# ---------------------------------------------------------------------------
# EMB-03-002: a counter EV in Revise
# ---------------------------------------------------------------------------


@pytest.mark.spec("EMB-03-002")
@pytest.mark.spec("EP-09-009")
@pytest.mark.spec("TB-06-007")
def test_a_counter_revision_in_revise_is_acknowledged_by_its_commit() -> None:
    """A counter EV from another signatory at REVISE: EM stays REVISE, the
    counter is open in both stores, committed once and announced, relayed
    as an Invite, and no acknowledgement is queued by either."""
    net = LedgerNetwork("https://example.org/cases/no-ek-counter-revision")
    revision_id = _propose(net, "revision", 90)
    _bystander_copies(net)
    assert _case(net, MANAGER).em_state is EM.REVISE
    counter = _terms(net, "counter-revision", 60)
    net.stores[MANAGER].create(counter)
    # OWNER signed the active embargo, so its counter is admissible.
    proposal = _proposal(net, counter, actor=OWNER, suffix="counter-revision")

    before = _received_by_manager(net, proposal)

    assert_ek_discharged_by_commit(
        net.stores[MANAGER],
        net.case_id,
        proposal.id_,
        before=before,
        also_queued={"Invite": 2},
    )
    _bystander_copies(net)
    for actor_id in (MANAGER, BYSTANDER):
        case = _case(net, actor_id)
        assert case.em_state is EM.REVISE, actor_id
        assert case.active_embargo_id == net.initial_embargo_id, actor_id
        assert set(case.proposed_embargo_ids) == {revision_id, counter.id_}, (
            actor_id
        )


# ---------------------------------------------------------------------------
# EMB-05-001: EC of the last open revision
# ---------------------------------------------------------------------------


@pytest.mark.spec("EMB-05-001")
@pytest.mark.spec("EP-09-009")
@pytest.mark.spec("TB-06-007")
def test_an_accepted_last_revision_returns_to_active_with_no_ek() -> None:
    """The owner's ``Update(EmbargoEvent{status: ACTIVE})`` of the one open
    revision: EM goes back to ACTIVE on the revised terms in both stores;
    the CASE_MANAGER commits the Update once and announces it, and no
    acknowledgement is queued by either."""
    net = LedgerNetwork("https://example.org/cases/no-ek-revision-accepted")
    revision_id = _propose(net, "revision", 30)
    _bystander_copies(net)
    assert _case(net, MANAGER).proposed_embargo_ids == [revision_id]
    # The owner holds the relayed Invite its decision answers (EP-09-006).
    for _type, held in net.deliver(MANAGER, to=OWNER, type_="Invite"):
        assert held.disposition is HandlerDisposition.APPLIED, held.reason
    decision_id, body = owner_decision_body(
        net.stores[OWNER],
        net.case_id,
        revision_id,
        owner=OWNER,
        manager=MANAGER,
        accept=True,
    )
    assert body["type"] == "Update"
    before = net.stores[MANAGER].outbox_list()

    verdict = net.receive(MANAGER, body)

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert_ek_discharged_by_commit(
        net.stores[MANAGER], net.case_id, decision_id, before=before
    )
    _bystander_copies(net)
    for actor_id in (MANAGER, BYSTANDER):
        case = _case(net, actor_id)
        assert case.em_state is EM.ACTIVE, actor_id
        assert case.active_embargo_id == revision_id, actor_id
        assert case.proposed_embargo_ids == [], actor_id


# ---------------------------------------------------------------------------
# EMB-07-001 to EMB-07-003: ET in Active, Revise and Exited
# ---------------------------------------------------------------------------


def _assert_terminated_everywhere(net: LedgerNetwork) -> None:
    for actor_id in (MANAGER, BYSTANDER):
        case = _case(net, actor_id)
        assert case.em_state is EM.EXITED, actor_id
        assert case.current_status.em.state is EM.EXITED, actor_id
        assert case.active_embargo_id is None, actor_id
        assert case.proposed_embargo_ids == [], actor_id


@pytest.mark.spec("EMB-07-001")
@pytest.mark.spec("EP-09-009")
@pytest.mark.spec("TB-06-007")
def test_et_in_active_exits_with_no_ek() -> None:
    """ET at ACTIVE: EM goes to EXITED in both stores; the CASE_MANAGER
    commits the ET once, announces its entry and the embargo's end, and no
    acknowledgement is queued by either."""
    net = LedgerNetwork("https://example.org/cases/no-ek-et-active")
    termination = _termination(net, net.initial_embargo_id)

    before = _received_by_manager(net, termination)

    assert_ek_discharged_by_commit(
        net.stores[MANAGER],
        net.case_id,
        termination.id_,
        before=before,
        also_queued={"Announce": len(_OTHERS)},
    )
    _assert_teardown_announced(net, before, termination.id_)
    _bystander_copies(net)
    _assert_terminated_everywhere(net)


@pytest.mark.spec("EMB-07-002")
@pytest.mark.spec("EP-09-009")
@pytest.mark.spec("TB-06-007")
def test_et_in_revise_exits_with_no_ek() -> None:
    """ET at REVISE: EM goes to EXITED in both stores and the pending
    revision is cancelled; the CASE_MANAGER commits the ET once and
    announces it, and no acknowledgement is queued by either."""
    net = LedgerNetwork("https://example.org/cases/no-ek-et-revise")
    revision_id = _propose(net, "revision", 90)
    _bystander_copies(net)
    assert _case(net, BYSTANDER).em_state is EM.REVISE
    termination = _termination(net, net.initial_embargo_id)

    before = _received_by_manager(net, termination)

    assert_ek_discharged_by_commit(
        net.stores[MANAGER],
        net.case_id,
        termination.id_,
        before=before,
        also_queued={"Announce": len(_OTHERS)},
    )
    _assert_teardown_announced(net, before, termination.id_)
    _bystander_copies(net)
    _assert_terminated_everywhere(net)
    for actor_id in (MANAGER, BYSTANDER):
        statuses = {
            entry.id_: entry.status
            for entry in _case(net, actor_id).embargo_register
        }
        assert statuses[revision_id] is EmbargoRegisterStatus.CANCELLED, (
            actor_id
        )


@pytest.mark.spec("EMB-07-003")
@pytest.mark.spec("EP-09-009")
@pytest.mark.spec("TB-06-007")
def test_et_in_exited_stays_exited_with_no_ek() -> None:
    """A second ET once EXITED: EM stays EXITED in both stores and the
    register does not change; the CASE_MANAGER commits the second ET once
    and announces it, and no acknowledgement is queued by either."""
    net = LedgerNetwork("https://example.org/cases/no-ek-et-exited")
    _received_by_manager(net, _termination(net, net.initial_embargo_id))
    _bystander_copies(net)
    _assert_terminated_everywhere(net)
    registers = {
        actor_id: list(_case(net, actor_id).embargo_register)
        for actor_id in (MANAGER, BYSTANDER)
    }
    again = _termination(net, net.initial_embargo_id)

    before = _received_by_manager(net, again)

    assert_ek_discharged_by_commit(
        net.stores[MANAGER],
        net.case_id,
        again.id_,
        before=before,
    )
    _bystander_copies(net)
    _assert_terminated_everywhere(net)
    for actor_id, register in registers.items():
        assert cast(
            list[object], list(_case(net, actor_id).embargo_register)
        ) == cast(list[object], register), actor_id
