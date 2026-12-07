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
"""A received activity is an assertion about its sender's state (HP-00).

Each actor has its own store (TB-06-007), and an activity moves between them
only as the sealed body its sender's outbox would deliver, routed as the inbox
routes it (``LedgerNetwork``).

- **HP-00-001** — the receiver reads an activity as a report of a move its
  sender made, not as an order to act.  A participant's ``Join`` or
  ``Ignore`` of the case moves that participant's RM record and nobody
  else's: neither the receiver nor a third participant engages or defers
  because of it, and what the receiver sends in response is only its own
  replication of the case (``Add(CaseLedgerEntry)``,
  ``Announce(VulnerabilityCase)``), never a request.  A sender cannot use the
  same activity type to move another participant's record, and a redelivery
  does no work again.
- **HP-00-002** — the receiver's RM, EM and CS state follow the transition
  the activity asserts: the sender's RM move, the case owner's activation of
  the proposed embargo, and the case status a participant reports.  The
  CASE_MANAGER receives the act and records it; a replica receives the
  CASE_MANAGER's ``Add(CaseLedgerEntry)`` broadcast and records the same
  transition from it (RSH-08-004).
"""

import json
from collections.abc import Callable
from typing import cast

import pytest

from test.support.ledger import ledger_entries
from test.support.objects import authored_at, make
from test.support.owner_decision import seeded_activation
from test.support.participant_status import advance_participant_rm
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.models.activity import VultronActivity
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.wire.as2.factories import (
    add_status_to_participant_activity,
    rm_defer_case_activity,
    rm_engage_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

from ._ledger_network import (
    BROADCAST,
    BYSTANDER,
    MANAGER,
    OWNER,
    LedgerNetwork,
)

#: The RM-asserting activities a participant sends about its own work on
#: the case, and the RM state each asserts it has reached.
ENGAGEMENT = pytest.mark.parametrize(
    ("factory", "asserted"),
    [
        (rm_engage_case_activity, RM.ACCEPTED),
        (rm_defer_case_activity, RM.DEFERRED),
    ],
    ids=["engage", "defer"],
)


def _deliver(
    net: LedgerNetwork, activity: as_Activity, *, to: str = MANAGER
) -> HandlerResult:
    """Deliver *activity* to *to* as its sender's outbox would."""
    return net.receive(to, json.loads(dump_outbound_body(activity)))


def _rm(net: LedgerNetwork, holder: str, member: str) -> RM:
    """*member*'s RM state as *holder*'s copy of its record states it."""
    status = net.record(holder, member).participant_status
    assert status is not None, (holder, member)
    return status.rm.state


def _seat_at_valid(net: LedgerNetwork, member: str) -> None:
    """Record *member* at RM VALID in every store, as the ledger already
    had it: RECEIVED, then VALID, each step checked."""
    for holder, dl in net.stores.items():
        participant = net.record(holder, member)
        for state in (RM.RECEIVED, RM.VALID):
            assert advance_participant_rm(
                participant, state, member, net.case_id
            ), (holder, member, state)
        dl.save(participant)


def _queued_types(net: LedgerNetwork) -> list[str]:
    """The activity type of each item the CASE_MANAGER's outbox holds."""
    dl = net.stores[MANAGER]
    return [
        str(cast(VultronActivity, dl.read(activity_id)).type_)
        for activity_id in dl.outbox_list()
    ]


def _engaging_network(name: str) -> LedgerNetwork:
    """A case with no embargo whose owner and bystander are both at VALID."""
    net = LedgerNetwork(
        f"https://example.org/cases/hp00-{name}", em_state=EM.NONE
    )
    for member in (OWNER, BYSTANDER):
        _seat_at_valid(net, member)
    return net


@pytest.mark.spec("HP-00-001")
@ENGAGEMENT
def test_an_engagement_decision_moves_only_its_senders_record(
    factory: Callable[..., as_Activity], asserted: RM
) -> None:
    """The bystander's ``Join``/``Ignore`` reports its own RM move.

    The CASE_MANAGER records the move on the bystander's record.  It does
    not take the same step itself, and the owner, who received nothing,
    stays where it was.  Everything the CASE_MANAGER queues in answer is its
    own replication of the case, addressed to the participants as a
    statement of what it now holds, not a request for work.
    """
    net = _engaging_network(f"assertion-{asserted.name.lower()}")
    manager_before = _rm(net, MANAGER, MANAGER)

    verdict = _deliver(
        net,
        factory(
            net.case(BYSTANDER),
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        ),
    )

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert _rm(net, MANAGER, BYSTANDER) is asserted
    assert _rm(net, MANAGER, MANAGER) is manager_before
    assert _rm(net, MANAGER, OWNER) is RM.VALID
    queued = _queued_types(net)
    assert queued, "the move is replicated to the participants"
    assert set(queued) <= set(BROADCAST), queued


def _owner_status_from(net: LedgerNetwork, sender: str) -> as_Activity:
    """*sender*'s ``Add(ParticipantStatus)`` putting the owner's record at
    DEFERRED."""
    status = make(
        as_ParticipantStatus,
        context=net.case_id,
        attributed_to=OWNER,
        rm=RmDimension(state=RM.DEFERRED),
    )
    return add_status_to_participant_activity(
        status,
        participant=make(
            as_CaseParticipant,
            id_=net.record(MANAGER, OWNER).id_,
            context=net.case_id,
            attributed_to=OWNER,
        ),
        actor=sender,
        to=[MANAGER],
        at=authored_at(),
    )


@pytest.mark.spec("HP-00-001")
def test_a_sender_cannot_move_another_participants_record() -> None:
    """An ``Add(ParticipantStatus)`` from the bystander naming the owner's
    record is not obeyed as an order: the bystander holds no standing over
    the owner's record, so the CASE_MANAGER refuses it for that reason
    (HP-01-006), the owner's RM does not move and no entry is committed.
    """
    net = _engaging_network("third-party")

    verdict = _deliver(net, _owner_status_from(net, BYSTANDER))

    assert verdict.disposition is HandlerDisposition.REFUSED, verdict.reason
    assert verdict.reason is not None
    assert "holds none of the standings" in verdict.reason
    assert "HP-01-006" in verdict.reason
    assert _rm(net, MANAGER, OWNER) is RM.VALID
    assert ledger_entries(net.stores[MANAGER], net.case_id) == []


@pytest.mark.spec("HP-00-001")
def test_the_owner_moves_its_own_record_with_the_same_activity() -> None:
    """Control for the refusal above: the same activity from the owner,
    about its own record, is applied, so the refusal turns on who sent it."""
    net = _engaging_network("own-record")

    verdict = _deliver(net, _owner_status_from(net, OWNER))

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert _rm(net, MANAGER, OWNER) is RM.DEFERRED


@pytest.mark.spec("HP-00-001")
def test_a_redelivered_assertion_does_no_work_again() -> None:
    """A second copy of the same ``Join`` asserts a move already recorded,
    so it changes no state, commits no entry and queues nothing.
    """
    net = _engaging_network("redelivery")
    body = json.loads(
        dump_outbound_body(
            rm_engage_case_activity(
                net.case(BYSTANDER),
                actor=BYSTANDER,
                to=[MANAGER],
                at=authored_at(),
            )
        )
    )
    first = net.receive(MANAGER, body)
    assert first.disposition is HandlerDisposition.APPLIED, first.reason
    entries = ledger_entries(net.stores[MANAGER], net.case_id)
    queued = _queued_types(net)

    second = net.receive(MANAGER, body)

    assert second.disposition is HandlerDisposition.SKIPPED, second.reason
    assert ledger_entries(net.stores[MANAGER], net.case_id) == entries
    assert _queued_types(net) == queued
    assert _rm(net, MANAGER, BYSTANDER) is RM.ACCEPTED


@pytest.mark.spec("HP-00-002")
@ENGAGEMENT
def test_the_receivers_rm_follows_the_asserted_move(
    factory: Callable[..., as_Activity], asserted: RM
) -> None:
    """RM: the bystander's engage or defer is recorded at the CASE_MANAGER,
    which received it, and at the owner's replica, which received only the
    CASE_MANAGER's ledger broadcast.
    """
    net = _engaging_network(f"rm-{asserted.name.lower()}")

    verdict = _deliver(
        net,
        factory(
            net.case(BYSTANDER),
            actor=BYSTANDER,
            to=[MANAGER],
            at=authored_at(),
        ),
    )
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    net.replay_ledger(OWNER)

    for holder in (MANAGER, OWNER):
        assert _rm(net, holder, BYSTANDER) is asserted, holder


@pytest.mark.spec("HP-00-002")
def test_the_receivers_em_follows_the_asserted_activation() -> None:
    """EM: the owner's ``Update`` activating the proposed embargo moves EM
    from PROPOSED to ACTIVE at the CASE_MANAGER and at the bystander's
    replica.
    """
    net = LedgerNetwork(
        "https://example.org/cases/hp00-em", em_state=EM.PROPOSED
    )
    embargo = net.stores[OWNER].read(net.initial_embargo_id)
    assert isinstance(embargo, as_EmbargoEvent)
    for holder in (MANAGER, BYSTANDER):
        assert net.case(holder).em_state is EM.PROPOSED, holder

    verdict = _deliver(
        net,
        seeded_activation(
            embargo, context=net.case_id, actor=OWNER, to=[MANAGER]
        ),
    )
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    net.replay_ledger(BYSTANDER)

    for holder in (MANAGER, BYSTANDER):
        case = net.case(holder)
        assert case.em_state is EM.ACTIVE, holder
        assert case.active_embargo_id == net.initial_embargo_id, holder


@pytest.mark.spec("HP-00-002")
def test_the_receivers_cs_follows_the_asserted_case_status() -> None:
    """CS: the owner's report that the vul is public moves the case status
    to P at the CASE_MANAGER and at the bystander's replica.
    """
    net = LedgerNetwork("https://example.org/cases/hp00-cs", em_state=EM.NONE)
    for holder in (MANAGER, BYSTANDER):
        assert net.case(holder).current_status.pxa.state is CS_pxa.pxa

    verdict = _deliver(net, net.pxa_report(OWNER, CS_pxa.Pxa))
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    net.replay_ledger(BYSTANDER)

    for holder in (MANAGER, BYSTANDER):
        assert net.case(holder).current_status.pxa.state is CS_pxa.Pxa, holder
