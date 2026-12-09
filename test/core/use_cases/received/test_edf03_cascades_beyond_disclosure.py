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
"""More cascades that one delivery determines, and where one stops (EDF-03-004).

``test_edf03_cascade_from_one_delivery.py`` drives the public-report
cascade.  These tests drive two more, each with no call but deliveries
(``LedgerNetwork``):

- the Case Owner's activation of a revision: the CASE_MANAGER activates it,
  supersedes the embargo in force, commits each change and queues every
  entry for each participant, and a replica reaches the same register from
  the broadcast alone;
- a participant's recommendation of an actor, which cascades up to the
  Case Owner's decision (an EDF-04 decision point: the CASE_MANAGER asks
  the owner with ``Offer(CaseParticipant)`` and stops), and the owner's
  ``Accept``, whose one delivery cascades to the Invite.

The last test stops at the other decision point the status cascade has: a
non-owner's public report waits at the ``CaseOwnerApprovesStatusUpdate``
call-out, under the conservative default bundle, so no embargo teardown
follows its delivery.
"""

import json

import pytest

from test.support.ledger import ledger_entries
from test.support.objects import authored_at
from test.support.owner_decision import owner_decision_body
from test.support.public_state_evidence import supported_bases
from vultron.adapters.outbox_sealed_body import (
    dump_outbound_body,
    read_sealed_body_dict,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.wire.as2.factories import (
    accept_case_participant_offer_activity,
    recommend_actor_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer

from ._ledger_network import (
    BROADCAST,
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)
from .test_cm_embargo_acceptance import _propose_revision, _register
from .test_edf03_cascade_from_one_delivery import _queued_for

#: Every participant but the CASE_MANAGER, each told of every entry.
PARTICIPANTS = (OWNER, PROPOSER, BYSTANDER)
#: The actor a participant recommends to the case.
RECOMMENDED = "https://example.org/users/vendor-c"


def _committed_since(net: LedgerNetwork, count: int) -> list[str]:
    """The CASE_MANAGER's entries after its first *count*, in chain order."""
    return [
        e.semantic_type
        for e in ledger_entries(net.stores[MANAGER], net.case_id)[count:]
    ]


def _new_queue(net: LedgerNetwork, member: str, before: int) -> list:
    """What the CASE_MANAGER queued for *member* after its first *before*."""
    return _queued_for(net, member)[before:]


@pytest.mark.spec("EDF-03-004")
def test_the_owners_activation_cascades_from_its_delivery_alone() -> None:
    net = LedgerNetwork("https://example.org/cases/edf03-activation")
    revision = _propose_revision(net, "revision")
    net.deliver(MANAGER, to=OWNER, type_="Invite")
    _, decision = owner_decision_body(
        net.stores[OWNER],
        net.case_id,
        revision,
        owner=OWNER,
        manager=MANAGER,
        accept=True,
    )
    entries = len(ledger_entries(net.stores[MANAGER], net.case_id))
    queued = {member: len(_queued_for(net, member)) for member in PARTICIPANTS}

    verdict = net.receive(MANAGER, decision)

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    case = net.case(MANAGER)
    assert case.em_state is EM.ACTIVE
    assert case.active_embargo_id == revision
    assert (
        case.embargo_register_status(net.initial_embargo_id)
        is EmbargoRegisterStatus.SUPERSEDED
    )
    committed = _committed_since(net, entries)
    assert committed[0] == "activate_embargo_on_case", committed
    for member in PARTICIPANTS:
        assert _new_queue(net, member, queued[member]) == [
            ("Add", semantic_type) for semantic_type in committed
        ], member

    # The replica completes the cascade from the CASE_MANAGER's broadcast.
    for type_, delivered in net.deliver(
        MANAGER, to=BYSTANDER, type_=BROADCAST
    ):
        assert delivered.disposition in (
            HandlerDisposition.APPLIED,
            HandlerDisposition.SKIPPED,
        ), (type_, delivered.reason)
    assert _register(net, BYSTANDER) == _register(net, MANAGER)
    assert net.case(BYSTANDER).em_state is EM.ACTIVE


@pytest.mark.spec("EDF-03-004")
def test_a_recommendation_cascades_to_the_owners_decision_and_stops() -> None:
    """The recommendation's delivery runs up to the Case Owner's decision
    and no further; the owner's ``Accept`` is the input that resumes it,
    and its delivery alone runs the rest, up to the Invite."""
    net = LedgerNetwork(
        "https://example.org/cases/edf03-recommendation", em_state=EM.NONE
    )
    # An invitation preview shows the case's stub summary (MV-10-001).
    case = net.case(MANAGER)
    case.stub_summary = "A flaw in a widget"
    net.stores[MANAGER].save(case)

    verdict = net.receive(
        MANAGER,
        json.loads(
            dump_outbound_body(
                recommend_actor_activity(
                    RECOMMENDED,
                    target=net.case_id,
                    actor=BYSTANDER,
                    to=[MANAGER],
                    at=authored_at(),
                )
            )
        ),
    )

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    assert _committed_since(net, 0) == [
        "offer_actor_to_case",
        "offer_case_participant",
    ]
    (offer,) = net.queued(MANAGER, to=OWNER, type_="Offer")
    # The decision is the owner's: nothing reaches the recommended actor.
    assert net.queued(MANAGER, to=RECOMMENDED) == []
    owner_queue = set(net.stores[OWNER].outbox_list())
    for type_, delivered in net.deliver(MANAGER, to=OWNER):
        assert delivered.disposition is HandlerDisposition.APPLIED, (
            type_,
            delivered.reason,
        )
    # The owner keeps the Offer for its operator and decides nothing itself.
    assert set(net.stores[OWNER].outbox_list()) == owner_queue

    # The Offer as the owner received it, which its Accept embeds.
    held = parse_activity(
        read_sealed_body_dict(net.stores[MANAGER], offer.id_) or {}
    )
    assert isinstance(held, as_Offer)
    entries = len(ledger_entries(net.stores[MANAGER], net.case_id))
    accept = accept_case_participant_offer_activity(
        held,
        target=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )

    verdict = net.receive(MANAGER, json.loads(dump_outbound_body(accept)))

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    committed = _committed_since(net, entries)
    assert "invite_actor_to_case" in committed, committed
    assert "accept_actor_recommendation" in committed, committed
    assert [a.type_ for a in net.queued(MANAGER, to=RECOMMENDED)] == ["Invite"]
    assert "Accept" in [a.type_ for a in net.queued(MANAGER, to=BYSTANDER)]


@pytest.mark.spec("EDF-03-004")
@pytest.mark.parametrize(
    "learned",
    [
        pytest.param(CS_pxa.Pxa, id="public"),
        pytest.param(CS_pxa.pXa, id="exploit-public"),
    ],
)
def test_a_non_owners_public_report_stops_at_the_owners_approval(
    learned: CS_pxa,
) -> None:
    """Under the default status-authorization bundle the adoption gate's
    call-out answers *not yet*: the report is recorded, and nothing it would
    cascade into (adoption, the embargo's end) follows."""
    net = LedgerNetwork(
        f"https://example.org/cases/edf03-approval-{learned.name}",
        em_state=EM.ACTIVE,
    )

    verdict = net.receive(
        MANAGER,
        json.loads(
            dump_outbound_body(
                net.pxa_report(BYSTANDER, learned, supported_bases(learned))
            )
        ),
    )

    assert verdict.disposition is HandlerDisposition.SKIPPED, verdict.reason
    assert "CASE_OWNER approval required" in (verdict.reason or "")
    case = net.case(MANAGER)
    assert case.em_state is EM.ACTIVE
    assert case.active_embargo_id == net.initial_embargo_id
    assert case.current_status.pxa.state is CS_pxa.pxa
    committed = _committed_since(net, 0)
    assert "add_participant_status_to_participant" in committed, committed
    assert {"add_case_status_to_case", "terminate_embargo_on_case"}.isdisjoint(
        committed
    ), committed
