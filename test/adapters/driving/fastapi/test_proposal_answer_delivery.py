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
"""The CASE_MANAGER's answer to a case proposal goes back to the proposer (RF-06, RF-09).

The report receiver sends ``Create(CaseProposal)`` to the CASE_MANAGER's
inbox, and the CASE_MANAGER answers with ``Accept(CaseProposal)`` when it
admits the proposal or ``Reject(CaseProposal)`` when its policy declines it.
Each answer is a response activity:

* it is addressed to the actor that initiated the exchange, the proposal's
  sender, and not to the inbox that received the proposal (RF-06-002);
* the outbox delivers it to that actor's inbox (RF-06-001);
* a second delivery of the same proposal produces no second answer
  (RF-09-001).
"""

import asyncio
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from test.support.call_out import no as call_out_no
from test.support.case_creation import (
    MANAGER,
    OWNER,
    PROPOSAL,
    CreationOrderStore,
    accept_case_proposal,
)
from vultron.adapters.driven.http_delivery import HttpDeliveryAdapter
from vultron.adapters.driving.fastapi import outbox_handler as oh
from vultron.adapters.outbox_sealed_body import sealed_body_id
from vultron.core.behaviors.call_out.bundles.case_proposal import (
    CaseProposalCallOutBundle,
)
from vultron.core.models.use_case_result import HandlerDisposition

#: The two answers, by the admission policy that produces each.
_ANSWERS = [
    pytest.param(None, "Accept", HandlerDisposition.APPLIED, id="admitted"),
    pytest.param(
        CaseProposalCallOutBundle(evaluate_proposal_factory=call_out_no),
        "Reject",
        HandlerDisposition.REFUSED,
        id="declined",
    ),
]

_ADDRESSING = ("to", "cc", "bto", "bcc")


def _object_id(value: object) -> object:
    return getattr(value, "id_", value)


def _answers(dl: CreationOrderStore) -> list[Any]:
    """Every queued Accept or Reject whose object is the proposal."""
    queued = [dl.read(activity_id) for activity_id in dl.outbox_list()]
    return [
        activity
        for activity in queued
        if str(getattr(activity, "type_", "")) in {"Accept", "Reject"}
        and _object_id(getattr(activity, "object_", None)) == PROPOSAL
    ]


def _answer_of(
    call_out: CaseProposalCallOutBundle | None,
    verb: str,
    disposition: HandlerDisposition,
    *,
    dl: CreationOrderStore | None = None,
    activity_id: str | None = None,
) -> tuple[CreationOrderStore, Any]:
    creation = accept_case_proposal(
        call_out=call_out, dl=dl, activity_id=activity_id
    )
    assert creation.result.disposition is disposition
    (answer,) = _answers(creation.dl)
    assert str(answer.type_) == verb
    return creation.dl, answer


def _addressees(activity: object) -> list[str]:
    return [
        recipient
        for field in _ADDRESSING
        for recipient in (getattr(activity, field, None) or [])
    ]


@pytest.mark.spec("RF-06-002")
@pytest.mark.parametrize(("call_out", "verb", "disposition"), _ANSWERS)
def test_the_answer_is_addressed_to_the_proposer_not_the_receiving_inbox(
    call_out: CaseProposalCallOutBundle | None,
    verb: str,
    disposition: HandlerDisposition,
) -> None:
    _, answer = _answer_of(call_out, verb, disposition)

    assert answer.to == [OWNER]
    assert MANAGER not in _addressees(answer)


@pytest.mark.spec("RF-06-001")
@pytest.mark.parametrize(("call_out", "verb", "disposition"), _ANSWERS)
def test_the_answer_is_delivered_to_the_proposers_inbox(
    call_out: CaseProposalCallOutBundle | None,
    verb: str,
    disposition: HandlerDisposition,
) -> None:
    """The outbox posts the answer to the inbox of the actor it addresses.

    The request is caught at ``AsyncClient.send``, so the URL is the one the
    real delivery adapter chose.
    """
    dl, answer = _answer_of(call_out, verb, disposition)
    response = MagicMock(status_code=202)
    adapter = HttpDeliveryAdapter(max_retries=0, initial_delay=0.0)

    with patch("httpx2.AsyncClient.send", new_callable=AsyncMock) as send:
        send.return_value = response
        asyncio.run(oh.handle_outbox_item(MANAGER, answer.id_, dl, adapter))

    posts = [call.args[0] for call in send.call_args_list]
    assert [str(request.url) for request in posts] == [f"{OWNER}/inbox/"]
    body = json.loads(posts[0].content)
    assert body["id"] == answer.id_
    assert body["type"] == verb


@pytest.mark.spec("RF-09-001")
@pytest.mark.parametrize(("call_out", "verb", "disposition"), _ANSWERS)
def test_a_redelivered_proposal_gets_the_same_answer_once(
    call_out: CaseProposalCallOutBundle | None,
    verb: str,
    disposition: HandlerDisposition,
) -> None:
    """The same ``Create(CaseProposal)`` twice leaves one answer, unchanged."""
    activity_id = "https://example.org/activities/proposal-sent-twice"
    dl, first = _answer_of(
        call_out, verb, disposition, activity_id=activity_id
    )
    queued = dl.outbox_list()
    sealed = _sealed_body(dl, first.id_)

    creation = accept_case_proposal(
        call_out=call_out, dl=dl, activity_id=activity_id
    )

    (answer,) = _answers(creation.dl)
    assert answer.id_ == first.id_
    assert _sealed_body(creation.dl, answer.id_) == sealed
    assert creation.dl.outbox_list() == queued


def _sealed_body(dl: CreationOrderStore, activity_id: str) -> str:
    """The body the outbox delivers for *activity_id* (VM-08-003)."""
    sealed = dl.read(sealed_body_id(activity_id))
    body = getattr(sealed, "body", None)
    assert isinstance(body, str)
    return body
