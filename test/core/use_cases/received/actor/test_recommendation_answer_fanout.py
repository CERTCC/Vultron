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
"""The CASE_MANAGER records each recommendation answer, fans it out, and
answers the recommender (CM-16-006, CM-16-007, CM-16-009).

Each test runs the suggestion story on a :class:`LedgerNetwork`: a
participant's ``Offer(Actor)[target=VulnerabilityCase]`` reaches the
CASE_MANAGER, which forwards it to the Case Owner, and the Case Owner's
``Accept`` or ``Reject`` comes back.  Every message is delivered as the
sender's outbox seals it and routed as the inbox routes it, so each test
reads what the use case actually commits and queues.

The case seats the Case Owner and two other participants besides the
CASE_MANAGER, with no embargo, so every one of them is an active participant
the ledger fan-out must reach (CM-10-004).  Three recipients make the
fan-out check a broadcast check: a send to one participant alone would fail
it.
"""

from collections.abc import Callable
from typing import Any, cast

import pytest

from test.core.use_cases.received._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)
from test.support.ledger import ledger_entries
from test.support.objects import authored_at
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.states.em import EM
from vultron.wire.as2.factories import (
    accept_case_participant_offer_activity,
    recommend_actor_activity,
    reject_case_participant_offer_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer

_BASE = "https://example.org/cases/recommendation-answer-fanout"
#: An actor that is not on the case, which a participant recommends.
_RECOMMENDED = "https://example.org/users/recommended-newcomer"
#: Every participant but the CASE_MANAGER: each must receive each entry.
_FAN_OUT_RECIPIENTS = (OWNER, PROPOSER, BYSTANDER)


def _network(name: str) -> LedgerNetwork:
    """A case with no embargo and the summary a stub Invite carries."""
    net = LedgerNetwork(f"{_BASE}/{name}", em_state=EM.NONE)
    dl = net.stores[MANAGER]
    case = cast(VulnerabilityCase, dl.read(net.case_id))
    dl.save(
        case.model_copy(
            update={"stub_summary": "A case to join, details on acceptance"}
        )
    )
    return net


def _recommend(net: LedgerNetwork, recommended: str, recommender: str) -> str:
    """*recommender*'s ``Offer(Actor)`` of *recommended* is applied.

    Returns the recommendation's id.
    """
    recommendation = recommend_actor_activity(
        recommended,
        target=net.case_id,
        actor=recommender,
        to=[MANAGER],
        at=authored_at(),
    )
    net.send(recommendation)
    return recommendation.id_


def _offer_to_owner(net: LedgerNetwork) -> as_Offer:
    """The one ``Offer(CaseParticipant)`` the CASE_MANAGER sent the owner,
    parsed from the body its outbox sealed."""
    (queued,) = net.queued(MANAGER, to=OWNER, type_="Offer")
    body = read_sealed_body_dict(net.stores[MANAGER], queued.id_)
    assert body is not None
    offer = parse_activity(body)
    assert isinstance(offer, as_Offer)
    return offer


def _entries(net: LedgerNetwork) -> list[CaseLedgerEntry]:
    return ledger_entries(net.stores[MANAGER], net.case_id)


def _entry_recording(net: LedgerNetwork, activity_id: str) -> CaseLedgerEntry:
    """The one ledger entry that records *activity_id*."""
    recorded = [e for e in _entries(net) if e.log_object_id == activity_id]
    assert len(recorded) == 1, [e.semantic_type for e in _entries(net)]
    return recorded[0]


def _assert_fanned_out(net: LedgerNetwork, entry: CaseLedgerEntry) -> None:
    """*entry* is queued, as ``Add(CaseLedgerEntry)``, to every participant
    but the CASE_MANAGER (SYNC-02-003, CM-10-004)."""
    for recipient in _FAN_OUT_RECIPIENTS:
        announced = [
            body["object"]["id"]
            for body in net.ledger_announcements(recipient)
        ]
        assert entry.id_ in announced, (
            f"entry {entry.log_index} ({entry.semantic_type}) was not fanned"
            f" out to {recipient}; it was sent {announced}"
        )


def _answer_to(
    net: LedgerNetwork, recommender: str, verb: str
) -> dict[str, Any]:
    """The one *verb* of an ``Offer`` the CASE_MANAGER queued to
    *recommender*, as its outbox sealed it."""
    answers = net.sealed_bodies(
        MANAGER, to=recommender, type_=verb, object_type="Offer"
    )
    assert len(answers) == 1, answers
    return answers[0]


def _assert_answers_the_recommendation(
    answer: dict[str, Any], recommendation_id: str, recommended: str
) -> None:
    """*answer* answers the recommender's ``Offer(Actor)[target=case]``
    and names it in ``inReplyTo``."""
    assert answer["inReplyTo"] == recommendation_id
    offer = answer["object"]
    assert offer["id"] == recommendation_id
    assert offer["type"] == "Offer"
    recommended_actor = offer["object"]
    assert (
        recommended_actor
        if isinstance(recommended_actor, str)
        else recommended_actor["id"]
    ) == recommended


@pytest.mark.spec("CM-16-006")
def test_the_owners_accept_is_recorded_fanned_out_and_answered() -> None:
    """The Case Owner's ``Accept(Offer(CaseParticipant))`` is the first
    entry the CASE_MANAGER commits; it reaches every participant, and the
    recommender gets an ``Accept`` of its Offer naming it in ``inReplyTo``,
    and the suggested actor its stub Invite."""
    net = _network("accept")
    recommendation_id = _recommend(net, _RECOMMENDED, PROPOSER)
    before = len(_entries(net))
    accept = accept_case_participant_offer_activity(
        _offer_to_owner(net),
        target=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )

    net.send(accept)

    first = _entries(net)[before]
    assert first.log_object_id == accept.id_
    assert first.semantic_type == "accept_offer_case_participant"
    _assert_fanned_out(net, first)
    _assert_answers_the_recommendation(
        _answer_to(net, PROPOSER, "Accept"),
        recommendation_id,
        _RECOMMENDED,
    )
    assert len(net.queued(MANAGER, to=_RECOMMENDED, type_="Invite")) == 1


@pytest.mark.spec("CM-16-007")
def test_the_owners_reject_is_recorded_fanned_out_and_answered() -> None:
    """The Case Owner's ``Reject(Offer(CaseParticipant))`` is the first
    entry the CASE_MANAGER commits; it reaches every participant, and the
    recommender gets a ``Reject`` of its Offer naming it in ``inReplyTo``.
    The suggested actor is sent nothing."""
    net = _network("reject")
    recommendation_id = _recommend(net, _RECOMMENDED, PROPOSER)
    before = len(_entries(net))
    reject = reject_case_participant_offer_activity(
        _offer_to_owner(net),
        target=net.case_id,
        actor=OWNER,
        to=[MANAGER],
        at=authored_at(),
    )

    net.send(reject)

    first = _entries(net)[before]
    assert first.log_object_id == reject.id_
    assert first.semantic_type == "reject_offer_case_participant"
    _assert_fanned_out(net, first)
    _assert_answers_the_recommendation(
        _answer_to(net, PROPOSER, "Reject"),
        recommendation_id,
        _RECOMMENDED,
    )
    assert net.queued(MANAGER, to=_RECOMMENDED) == []


def _invite_in_flight(net: LedgerNetwork) -> str:
    """``_RECOMMENDED`` has been invited and has not answered yet.

    The proposer's recommendation was approved by the Case Owner, so the
    CASE_MANAGER's stub Invite is in flight.  Returns the recommended actor.
    """
    _recommend(net, _RECOMMENDED, PROPOSER)
    net.send(
        accept_case_participant_offer_activity(
            _offer_to_owner(net),
            target=net.case_id,
            actor=OWNER,
            to=[MANAGER],
            at=authored_at(),
        )
    )
    assert len(net.queued(MANAGER, to=_RECOMMENDED, type_="Invite")) == 1
    return _RECOMMENDED


def _already_participating(net: LedgerNetwork) -> str:
    """The recommended actor already participates: the proposer, seated
    when the case was built."""
    return PROPOSER


@pytest.mark.spec("CM-16-009")
@pytest.mark.parametrize(
    "invited",
    [
        pytest.param(_invite_in_flight, id="invite-in-flight"),
        pytest.param(_already_participating, id="already-participant"),
    ],
)
def test_a_repeat_recommendation_is_recorded_fanned_out_and_accepted(
    invited: Callable[[LedgerNetwork], str],
) -> None:
    """A second ``Offer(Actor)`` for an actor already invited is committed
    as its own entry, which reaches every participant, and its recommender
    is sent an ``Accept`` of it naming it in ``inReplyTo``.  Neither the
    Case Owner nor the actor is asked again."""
    net = _network(f"repeat-{invited.__name__.strip('_')}")
    recommended = invited(net)
    offers_before = len(net.queued(MANAGER, to=OWNER, type_="Offer"))
    invites_before = len(net.queued(MANAGER, to=recommended, type_="Invite"))

    recommendation_id = _recommend(net, recommended, BYSTANDER)

    entry = _entry_recording(net, recommendation_id)
    assert entry.semantic_type == "offer_actor_to_case"
    _assert_fanned_out(net, entry)
    _assert_answers_the_recommendation(
        _answer_to(net, BYSTANDER, "Accept"), recommendation_id, recommended
    )
    assert len(net.queued(MANAGER, to=OWNER, type_="Offer")) == offers_before
    assert (
        len(net.queued(MANAGER, to=recommended, type_="Invite"))
        == invites_before
    )
