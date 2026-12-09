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
"""A bare-URI embargo Invite at P/X/A is answered only once its terms arrive.

An Invite that names its terms by URI only is an embargo Invite only once
the receiver holds the terms (SE-01-006), so its ``Reject`` follows the
fetch (AKM-05-007), and none is sent when the fetch fails (EMB-01-002,
AKM-05-015).  Each test runs the production inbox run,
``run_inbox_pipeline``, behind the production dispatcher, with a fake fetcher
in place of HTTP, on the participant's own store from a ``LedgerNetwork``
(TB-06-007).
"""

import asyncio
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock

import pytest

from test.support.act_clock import ACT_AT
from vultron.adapters.driven.http_object_fetch import ObjectFetchResult
from vultron.adapters.driving.fastapi.inbox_handler import make_dispatcher
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    pipeline as io,
)
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models.object_fetch import ObjectReference
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)

from ._ledger_network import MANAGER, OWNER, LedgerNetwork
from .test_embargo_relay_replay import (
    _bare_uri_invite_at_owner,
    _consent_states,
    _propose,
    _set_pxa,
)


class _OneAnswerFetcher:
    """Answers every fetch with one result, recording what it was asked."""

    def __init__(self, result: ObjectFetchResult) -> None:
        self._result = result
        self.asked: list[str] = []

    async def fetch(
        self, reference: ObjectReference, requester_id: str
    ) -> ObjectFetchResult:
        assert requester_id == OWNER
        self.asked.append(reference.object_id)
        return self._result


@pytest.fixture(autouse=True)
def _inbox_run_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep what the run queues in the outbox, with no HTTP delivery, and
    clear the process-global per-actor inbox locks around each test."""

    async def _no_drain(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(io, "outbox_handler", _no_drain)
    io._actor_inbox_locks.clear()
    yield
    io._actor_inbox_locks.clear()


def _public_case_with_bare_invite(
    suffix: str,
) -> tuple[LedgerNetwork, str, dict[str, Any]]:
    """OWNER's case is public, and the relayed Invite names its terms by URI.

    OWNER holds no copy of the terms, so the Invite waits on a fetch of them
    from the CASE_MANAGER (AKM-05-007).
    """
    net = LedgerNetwork(f"https://example.org/cases/terms-fetch-{suffix}")
    _propose(net, suffix, 90)
    _set_pxa(net, OWNER)
    invite, body = _bare_uri_invite_at_owner(net)
    return net, invite.id_, body


def _deliver_to_owner(
    net: LedgerNetwork, body: dict[str, Any], fetcher: _OneAnswerFetcher
) -> None:
    """One inbound POST to OWNER, its fetch and the replay it settles."""
    asyncio.run(
        io.run_inbox_pipeline(
            body,
            net.stores[OWNER],
            OWNER,
            make_dispatcher(),
            AsyncMock(),
            fetcher=fetcher,
            arrived_at=ACT_AT,
        )
    )


def _rejects_queued(net: LedgerNetwork) -> list[Any]:
    return net.queued(OWNER, to=MANAGER, type_="Reject")


def _record(net: LedgerNetwork, activity_id: str) -> ReceivedActivityRecord:
    record = net.stores[OWNER].read(
        ReceivedActivityRecord.build_id(activity_id)
    )
    assert isinstance(record, ReceivedActivityRecord), activity_id
    return record


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("AKM-05-015")
@pytest.mark.spec("TB-06-007")
def test_a_bare_uri_invite_at_pxa_whose_terms_fetch_fails_gets_no_reject() -> (
    None
):
    """The fetch fails, so the Invite is refused as an unresolved object, as
    it was before dereference existed, and no ``Reject`` is queued."""
    net, invite_id, body = _public_case_with_bare_invite("failed")
    em_before = net.case(OWNER).current_status.em.state
    consent_before = _consent_states(net, OWNER)
    fetcher = _OneAnswerFetcher(
        ObjectFetchResult(None, "GET … answered HTTP 404", 1)
    )

    _deliver_to_owner(net, body, fetcher)

    assert fetcher.asked == [body["object"]], "the terms fetch was made"
    assert _rejects_queued(net) == []
    assert net.stores[OWNER].outbox_list() == [], "nothing is sent at all"
    record = _record(net, invite_id)
    assert record.stage is ReceivedStage.REFUSED, record.stage
    assert record.refusal_reason is not None
    assert "EMB-01-002" not in record.refusal_reason, (
        "refused as an unresolved object, not as a declined embargo"
    )
    assert not record.replay_owed, "the Invite waits on nothing any more"
    assert net.case(OWNER).current_status.em.state == em_before
    assert _consent_states(net, OWNER) == consent_before


@pytest.mark.spec("EMB-01-002")
@pytest.mark.spec("AKM-05-007")
@pytest.mark.spec("TB-06-007")
def test_a_bare_uri_invite_at_pxa_whose_terms_arrive_gets_one_reject() -> None:
    """The same delivery with the fetch answered: one ``Reject`` of the
    Invite, so the failed-fetch test above reads a real difference."""
    net, invite_id, body = _public_case_with_bare_invite("fetched")
    terms = net.stores[MANAGER].read(body["object"])
    assert terms is not None
    fetcher = _OneAnswerFetcher(
        ObjectFetchResult(
            terms.model_dump(mode="json", by_alias=True, exclude_none=True),
            None,
            1,
        )
    )

    _deliver_to_owner(net, body, fetcher)

    assert fetcher.asked == [body["object"]]
    (reject,) = _rejects_queued(net)
    sealed = read_sealed_body_dict(net.stores[OWNER], reject.id_)
    assert sealed is not None
    assert sealed["object"]["id"] == invite_id
    record = _record(net, invite_id)
    assert record.stage is ReceivedStage.REFUSED, record.stage
    assert record.refusal_reason is not None
    assert "EMB-01-002" in record.refusal_reason
