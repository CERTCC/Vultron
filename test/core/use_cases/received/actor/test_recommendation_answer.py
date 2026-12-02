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
"""The recommender's receipt of the CASE_MANAGER's answer (CM-16-006/007/009).

Before #4527 no registry entry routed ``Accept``/``Reject(Offer(Actor))``, so
the recommender refused every answer as ``UNKNOWN``.  The answer is built here
by the adapter method the CASE_MANAGER sends it with and parsed as the inbox
parses it, so the shape tested is the one that goes out.
"""

import json
from collections.abc import Callable
from typing import Literal, cast

import pytest

from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
    seed_case_participant,
)
from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import authored_at, make
from test.support.received import (
    archive_received,
    extract_stamped,
    settle_as_the_inbox,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.events.actor import (
    AcceptActorRecommendationReceivedEvent,
    RejectActorRecommendationReceivedEvent,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.use_cases.received.actor.recommendation_answer import (
    AcceptActorRecommendationReceivedUseCase,
    RejectActorRecommendationReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import recommend_actor_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

CASE_ID = "https://example.org/cases/recommendation-answer-case"
CASE_ACTOR_ID = "https://example.org/actors/case-actor"
RECOMMENDER_ID = "https://example.org/actors/finder"
RECOMMENDED_ID = "https://example.org/actors/vendor-new"
BYSTANDER_ID = "https://example.org/actors/bystander"
RECOMMENDATION_ID = "https://example.org/activities/recommendation-001"

Verb = Literal["accept", "reject"]
type AnswerEvent = (
    AcceptActorRecommendationReceivedEvent
    | RejectActorRecommendationReceivedEvent
)
_USE_CASES: dict[
    Verb,
    Callable[
        ...,
        AcceptActorRecommendationReceivedUseCase
        | RejectActorRecommendationReceivedUseCase,
    ],
] = {
    "accept": AcceptActorRecommendationReceivedUseCase,
    "reject": RejectActorRecommendationReceivedUseCase,
}
_SEMANTICS = {
    "accept": MessageSemantics.ACCEPT_ACTOR_RECOMMENDATION,
    "reject": MessageSemantics.REJECT_ACTOR_RECOMMENDATION,
}


def recommendation() -> as_Activity:
    """The recommender's ``Offer(Actor)``, as it sent it."""
    return recommend_actor_activity(
        recommended=RECOMMENDED_ID,
        target=CASE_ID,
        id_=RECOMMENDATION_ID,
        actor=RECOMMENDER_ID,
        to=[CASE_ACTOR_ID],
        at=authored_at(),
    )


def _answer(
    verb: Verb,
    sender_id: str = CASE_ACTOR_ID,
    to: list[str] | None = None,
) -> as_Activity:
    """The answer as the CASE_MANAGER's adapter builds it (CM-16-006/007).

    The adapter embeds the recommendation as the CASE_MANAGER received it,
    so its store holds the recommender's Offer first.
    """
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=sender_id)
    archive_received(store, recommendation())
    builder = TriggerActivityAdapter(store)
    emit = (
        builder.emit_accept_actor_recommendation
        if verb == "accept"
        else builder.emit_reject_actor_recommendation
    )
    _, body = emit(
        recommender_id=RECOMMENDER_ID,
        recommendation_id=RECOMMENDATION_ID,
        recommended_id=RECOMMENDED_ID,
        case_id=CASE_ID,
        actor=sender_id,
        to=to,
        at=authored_at(),
    )
    return parse_activity(json.loads(body))


def _event(
    verb: Verb,
    sender_id: str = CASE_ACTOR_ID,
    to: list[str] | None = None,
) -> AnswerEvent:
    event = extract_stamped(_answer(verb, sender_id, to))
    assert event.semantic_type is _SEMANTICS[verb]
    return cast(AnswerEvent, event)


def _store(receiver_id: str = RECOMMENDER_ID) -> SqliteDataLayer:
    """A participant replica whose case names ``CASE_ACTOR_ID`` as manager."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=receiver_id)
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="RecommendationAnswerTest",
        attributed_to=CASE_OWNER_ID,
    )
    seed_case_manager_participant(dl, case, CASE_ACTOR_ID)
    seed_case_participant(dl, case, receiver_id, [CVDRole.REPORTER])
    dl.create(make(as_Actor, id_=receiver_id))  # type: ignore[arg-type]
    dl.create(case)
    return dl


def _run(
    dl: SqliteDataLayer, verb: Verb, event: AnswerEvent | None = None
) -> HandlerResult:
    use_case = _USE_CASES[verb]
    return run_in_act(
        use_case(
            dl,
            event if event is not None else _event(verb),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
        )
    )


@pytest.mark.spec("CM-16-006")
@pytest.mark.spec("CM-16-007")
@pytest.mark.spec("VAM-04-016")
@pytest.mark.spec("VAM-04-017")
@pytest.mark.parametrize("verb", ["accept", "reject"])
def test_answer_routes_to_its_own_semantics_with_in_reply_to(
    verb: Verb,
) -> None:
    """The sent answer dispatches, and ``inReplyTo`` names the recommendation."""
    event = _event(verb)
    assert event.in_reply_to == RECOMMENDATION_ID
    assert event.object_id == RECOMMENDATION_ID


@pytest.mark.spec("CLP-02-013")
@pytest.mark.spec("HP-01-040")
@pytest.mark.parametrize("verb", ["accept", "reject"])
def test_recommender_archives_the_answer_and_commits_nothing(
    verb: Verb,
) -> None:
    """A participant never commits; the CASE_MANAGER ledgered the answer.

    Also the admitted arm of the tree's path stage: the tree names no commit
    case, so the stage reads the receiver's role in the case the sender
    context names and puts the recommender on the declared
    participant-replica path (HP-01-040).
    """
    dl = _store()
    event = _event(verb)

    result = _run(dl, verb, event)

    assert result.disposition is HandlerDisposition.APPLIED
    assert dl.read(ReceivedActivityRecord.build_id(event.activity_id))
    assert dl.list_objects("CaseLedgerEntry") == []
    assert dl.outbox_list() == []


@pytest.mark.parametrize("verb", ["accept", "reject"])
def test_redelivered_answer_is_skipped(verb: Verb) -> None:
    dl = _store()
    event = _event(verb)
    first = _run(dl, verb, event)
    assert first.disposition is HandlerDisposition.APPLIED
    # The inbox's outcome stage archives it, so the resend meets its
    # seen-before door (ADR-0154).
    settle_as_the_inbox(dl, event, first)

    assert _run(dl, verb, event).disposition is HandlerDisposition.SKIPPED


@pytest.mark.spec("PCR-03-001")
@pytest.mark.parametrize("verb", ["accept", "reject"])
def test_answer_from_anyone_but_the_case_manager_is_refused(
    verb: Verb,
) -> None:
    """The Case Owner decides, but only the CASE_MANAGER answers (CM-16-019)."""
    dl = _store()

    result = _run(dl, verb, _event(verb, sender_id=CASE_OWNER_ID))

    assert result.disposition is HandlerDisposition.REFUSED
    assert "is not the CASE_MANAGER" in (result.reason or "")
    assert dl.list_objects("CaseLedgerEntry") == []
    assert dl.outbox_list() == []


@pytest.mark.spec("HP-01-005")
@pytest.mark.parametrize("verb", ["accept", "reject"])
def test_bystander_copy_is_refused(verb: Verb) -> None:
    """A copy addressed to the recommender, held by someone else."""
    dl = _store(receiver_id=BYSTANDER_ID)

    result = _run(dl, verb)

    assert result.disposition is HandlerDisposition.REFUSED
    assert result.reason is not None
    assert BYSTANDER_ID in result.reason


@pytest.mark.spec("CLP-10-018")
@pytest.mark.parametrize("verb", ["accept", "reject"])
def test_answer_naming_no_case_is_archived_and_refused(verb: Verb) -> None:
    """With no case to check the sender against, the tree refuses it."""
    dl = _store()
    event = _event(verb).model_copy(update={"target": None})

    result = _run(dl, verb, event)

    assert result.disposition is HandlerDisposition.REFUSED
    assert "names no case" in (result.reason or "")
    assert dl.read(ReceivedActivityRecord.build_id(event.activity_id))


@pytest.mark.spec("HP-01-006")
@pytest.mark.spec("HP-01-038")
@pytest.mark.spec("HP-01-039")
@pytest.mark.parametrize("verb", ["accept", "reject"])
def test_case_manager_refuses_an_answer_addressed_to_itself(
    verb: Verb,
) -> None:
    """The type declares the replica path alone, so the manager is refused.

    The CASE_MANAGER ledgered the answer when it sent it and never receives
    it, so this tree declares ``PARTICIPANT_REPLICA`` only (HP-01-038) and
    its path stage turns the manager away.  The reason it gives is the one
    composed from the resolved path and the declaration: it names the
    receiver the case's CASE_MANAGER and says the type has no branch for
    that path.  The single fixed string this replaced told the case's actual
    CASE_MANAGER it was "not the CASE_MANAGER", which HP-01-005 forbids
    (HP-01-039).
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_ACTOR_ID)
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="RecommendationAnswerTest",
        attributed_to=CASE_OWNER_ID,
    )
    seed_case_manager_participant(dl, case, CASE_ACTOR_ID)
    dl.create(make(as_Actor, id_=CASE_ACTOR_ID))  # type: ignore[arg-type]
    dl.create(case)

    result = _run(dl, verb, _event(verb, to=[CASE_ACTOR_ID]))

    assert result.disposition is HandlerDisposition.REFUSED
    assert result.reason == (
        f"the CASE_MANAGER of case '{CASE_ID}',"
        " which this message type does not address"
    )
    assert "not the CASE_MANAGER" not in (result.reason or "")
    assert dl.list_objects("CaseLedgerEntry") == []
    assert dl.outbox_list() == []


@pytest.mark.spec("HP-01-038")
@pytest.mark.spec("HP-01-039")
@pytest.mark.parametrize("verb", ["accept", "reject"])
def test_a_store_holding_no_replica_is_refused_for_holding_none(
    verb: Verb,
) -> None:
    """The third path, with the reason the composer gives it.

    The declaration names neither the manager nor the no-case path, so a
    store with no replica is refused and told so: what is missing is the
    replica, not the role (HP-01-039).
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=RECOMMENDER_ID)
    dl.create(make(as_Actor, id_=RECOMMENDER_ID))  # type: ignore[arg-type]

    result = _run(dl, verb)

    assert result.disposition is HandlerDisposition.REFUSED
    assert result.reason == (
        f"holds no replica of case '{CASE_ID}',"
        " which this message type does not address"
    )
    assert dl.list_objects("CaseLedgerEntry") == []
    assert dl.outbox_list() == []
