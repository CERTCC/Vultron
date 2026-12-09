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

import json
from typing import Any

import pytest

from test.adapters.driven.trigger_activity_adapter.test_sealed_body_audit import (  # noqa: F401
    _ACTOR,
    _PEER,
    RECIPES,
    _World,
    seal_recipe,
    world,
)
from test.support.objects import authored_at
from test.support.outbox_delivery import assert_posted_once_to_inbox_of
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


def test_every_response_names_a_recipe() -> None:
    assert set(_RELEVANT_ACTOR) <= set(RECIPES)


@pytest.mark.spec("RF-06-001")
@pytest.mark.parametrize("method", sorted(_RELEVANT_ACTOR))
def test_the_response_is_delivered_to_the_answered_actors_inbox(
    world: _World,  # noqa: F811
    method: str,
) -> None:
    store, activity_id, body = seal_recipe(world, method)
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

    delivered = assert_posted_once_to_inbox_of(
        relevant, responder, activity_id, store
    )
    assert delivered["type"] == body["type"]


@pytest.mark.spec("RF-06-001")
def test_the_processing_fault_is_delivered_to_the_failed_senders_inbox(
    world: _World,  # noqa: F811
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

    delivered = assert_posted_once_to_inbox_of(_PEER, _ACTOR, fault_id, store)
    assert delivered["type"] == body["type"]
