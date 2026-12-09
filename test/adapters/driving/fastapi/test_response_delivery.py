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
"""Every response activity reaches the inbox of the actor it answers (RF-06-001).

``test_proposal_answer_delivery.py`` covers the answers to a case proposal.
This module covers the other responses the trigger port builds — the
report answers (RV, RI, RC, the acknowledgement), the case-Invite and
full-case-Invite replies, the embargo-Invite answers, the answers to a
recommendation, a content offer, a role offer and an ownership offer, and
the refusal notice — each built by the port's own recipe in
``test_sealed_body_audit.py`` and handed to the real outbox drain with the
real HTTP delivery adapter.  The processing fault, the inbox's answer to an
activity it failed to process, is built by the inbox's own
:func:`~vultron.adapters.driving.fastapi.inbox_handler.emit_processing_fault`.
The request is caught at ``AsyncClient.send``, so the URL is the one the
adapter chose.
"""

import asyncio
import json
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from test.adapters.driven.trigger_activity_adapter.test_sealed_body_audit import (
    _ACTOR,
    _PEER,
    RECIPES,
    _World,
)
from test.support.objects import authored_at
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.http_delivery import HttpDeliveryAdapter
from vultron.adapters.driving.fastapi import outbox_handler as oh
from vultron.adapters.driving.fastapi.inbox_handler import (
    emit_processing_fault,
)
from vultron.core.models.fault_classes import (
    VULTRON_FAILURE_INTERNAL_PROCESSING_ERROR,
)

#: Each response recipe, and the actor whose act it answers: the sender of
#: the received Offer or Invite, or (for a refusal notice) the actor whose
#: assertion was refused.  Every entry is answered by some other actor, so
#: a delivery back to the responder's own inbox fails.
_RELEVANT_ACTOR: dict[str, str] = {
    # report answers to the finder's Offer
    "validate_report": _PEER,
    "invalidate_report": _PEER,
    "close_report": _PEER,
    "ack_report": _PEER,
    # case-Invite and full-case-Invite replies to the inviter
    "accept_case_invite": _ACTOR,
    "reject_case_invite": _ACTOR,
    "accept_full_case_invite": _ACTOR,
    "tentative_reject_full_case_invite": _ACTOR,
    "reject_full_case_invite": _ACTOR,
    # embargo-Invite answers to the proposer
    "accept_embargo": _ACTOR,
    "reject_embargo": _ACTOR,
    # answers to a recommendation and a content offer
    "emit_accept_actor_recommendation": _PEER,
    "emit_reject_actor_recommendation": _PEER,
    "emit_accept_case_content_offer": _PEER,
    "emit_reject_case_content_offer": _PEER,
    # answers to a role offer and an ownership offer
    "accept_case_participant_role": _ACTOR,
    "reject_case_participant_role": _ACTOR,
    "accept_case_ownership_transfer": _ACTOR,
    "reject_case_ownership_transfer": _ACTOR,
    # a refusal goes back to the asserter
    "refusal_notice": _PEER,
}

#: Responses whose ``object`` is the act they answer, so the relevant actor
#: is that act's ``actor`` (the refusal notice is the exception: it embeds
#: the refused body, whose author need not be the asserter it notifies).
_ANSWERS_AN_EMBEDDED_ACT = frozenset(_RELEVANT_ACTOR) - {"refusal_notice"}


@pytest.fixture
def world() -> Iterator[_World]:
    world = _World()
    yield world
    world.close()


def test_every_response_names_a_recipe() -> None:
    assert set(_RELEVANT_ACTOR) <= set(RECIPES)


@pytest.mark.spec("RF-06-001")
@pytest.mark.parametrize("method", sorted(_RELEVANT_ACTOR))
def test_the_response_is_delivered_to_the_answered_actors_inbox(
    world: _World, method: str
) -> None:
    result: Any = RECIPES[method](world)
    activity_id = result[0] if isinstance(result, tuple) else result
    store, sealed = world.sealed_by(activity_id)
    body: dict[str, Any] = json.loads(sealed.body)
    relevant = _RELEVANT_ACTOR[method]
    responder = body["actor"]
    assert responder != relevant, f"{method} answers its own act"
    if method in _ANSWERS_AN_EMBEDDED_ACT:
        answered = body.get("object")
        assert isinstance(answered, dict), f"{method} embeds no answered act"
        assert answered.get("actor") == relevant, (
            f"{method} answers {answered.get('actor')!r}'s act, not"
            f" {relevant!r}'s"
        )

    _assert_delivered_to(relevant, responder, activity_id, store, body)


def _assert_delivered_to(
    relevant: str,
    responder: str,
    activity_id: str,
    store: SqliteDataLayer,
    body: dict[str, Any],
) -> None:
    """Drain *activity_id* from *responder*'s outbox through the real HTTP
    adapter, and require one POST, of that activity, to *relevant*'s inbox."""
    adapter = HttpDeliveryAdapter(max_retries=0, initial_delay=0.0)
    with patch("httpx2.AsyncClient.send", new_callable=AsyncMock) as send:
        send.return_value = MagicMock(status_code=202)
        asyncio.run(
            oh.handle_outbox_item(responder, activity_id, store, adapter)
        )

    posts = [call.args[0] for call in send.call_args_list]
    assert [str(request.url) for request in posts] == [f"{relevant}/inbox/"]
    delivered = json.loads(posts[0].content)
    assert delivered["id"] == activity_id
    assert delivered["type"] == body["type"]


@pytest.mark.spec("RF-06-001")
def test_the_processing_fault_is_delivered_to_the_failed_senders_inbox(
    world: _World,
) -> None:
    """The fault the inbox raises for an activity it could not process
    reaches the inbox of that activity's sender, and nobody else's."""
    failed_activity_id = "https://example.org/activities/failed-to-process"
    fault_id = emit_processing_fault(
        world.dl,
        receiver_id=_ACTOR,
        failed_activity_id=failed_activity_id,
        sender_id=_PEER,
        failure_class=VULTRON_FAILURE_INTERNAL_PROCESSING_ERROR,
        at=authored_at(),
    )
    store, sealed = world.sealed_by(fault_id)
    body: dict[str, Any] = json.loads(sealed.body)
    assert body["actor"] == _ACTOR
    assert body["object"]["inReplyTo"] == failed_activity_id

    _assert_delivered_to(_PEER, _ACTOR, fault_id, store, body)
