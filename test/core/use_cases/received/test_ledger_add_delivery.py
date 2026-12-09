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
"""The ``Add(CaseLedgerEntry)`` the CASE_MANAGER delivers, as it goes out.

The CASE_MANAGER of a :class:`LedgerNetwork` commits real entries, and its
outbox handler hands each queued ``Add(CaseLedgerEntry)`` to the real HTTP
delivery adapter.  Only the HTTP POST itself is replaced, so each test reads
the body as it leaves the CASE_MANAGER: it names the sender, its one target
recipient and both hashes (SYNC-02-002), and carries the entry with every
field the recipient's hash check needs (SYNC-02-004).  A POST that fails is
retried with exponential backoff (SYNC-05-001).
"""

import asyncio
import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import MagicMock, patch

import httpx2 as httpx
import pytest

from test.support.ledger import ledger_entries
from test.support.received import received_event
from vultron.adapters.driven.http_delivery import (
    DEFAULT_BACKOFF_MULTIPLIER,
    DEFAULT_INITIAL_DELAY,
    DEFAULT_MAX_RETRIES,
    DeliveryError,
    HttpDeliveryAdapter,
)
from vultron.adapters.driving.fastapi import outbox_handler as oh
from vultron.adapters.outbox_sealed_body import read_sealed_body
from vultron.core.models.case_ledger.record import ledger_entry_hash_intact
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.events import AddLogEntryReceivedEvent
from vultron.core.states.cs import CS_pxa
from vultron.wire.as2.parser import parse_activity

from ._ledger_network import BYSTANDER, MANAGER, OWNER, LedgerNetwork


@dataclass
class _Posts:
    """What the delivery adapter POSTed, in order, and the waits between."""

    urls: list[str] = field(default_factory=list)
    bodies: list[str] = field(default_factory=list)
    waits: list[float] = field(default_factory=list)


@contextmanager
def _http(*, failures: int) -> Iterator[_Posts]:
    """Replace the HTTP POST: the first *failures* attempts cannot connect,
    and every later one is answered 202.  The adapter's waits are recorded,
    not slept, and jitter is zero."""
    posts = _Posts()

    async def post(url: str, **kwargs: Any) -> MagicMock:
        posts.urls.append(url)
        posts.bodies.append(str(kwargs["content"]))
        if len(posts.urls) <= failures:
            raise httpx.ConnectError("connection refused")
        response = MagicMock()
        response.status_code = 202
        return response

    async def sleep(delay: float) -> None:
        posts.waits.append(delay)

    with (
        patch("httpx2.AsyncClient.post", side_effect=post),
        patch("asyncio.sleep", side_effect=sleep),
        patch("random.uniform", return_value=0.0),
    ):
        yield posts


def _committed_network(case_id: str) -> LedgerNetwork:
    """A network whose CASE_MANAGER has committed several chained entries
    and queued their ``Add(CaseLedgerEntry)`` for every participant."""
    net = LedgerNetwork(case_id)
    net.send(net.pxa_report(OWNER, CS_pxa.pXa))
    net.send(net.pxa_report(OWNER, CS_pxa.pXA))
    return net


def _ledger_adds_for(net: LedgerNetwork, recipient: str) -> list[str]:
    """The ids of the ``Add(CaseLedgerEntry)`` queued for *recipient*."""
    return [
        body["id"]
        for body in net.ledger_announcements(recipient)
        if isinstance(body.get("id"), str)
    ]


def _deliver(net: LedgerNetwork, activity_id: str) -> None:
    """Run the CASE_MANAGER's outbox handler once for *activity_id*, with
    the delivery adapter's own retry settings."""
    asyncio.run(
        oh.handle_outbox_item(
            MANAGER, activity_id, net.stores[MANAGER], HttpDeliveryAdapter()
        )
    )


def _delivered_ledger_adds(
    net: LedgerNetwork, recipient: str
) -> list[tuple[str, dict[str, Any]]]:
    """Deliver each ``Add(CaseLedgerEntry)`` queued for *recipient*; return
    each POST's URL and the body it carried, parsed."""
    activity_ids = _ledger_adds_for(net, recipient)
    assert len(activity_ids) >= 2, "the network committed too few entries"
    with _http(failures=0) as posts:
        for activity_id in activity_ids:
            _deliver(net, activity_id)
    assert len(posts.bodies) == len(activity_ids), posts.urls
    return [
        (url, json.loads(body))
        for url, body in zip(posts.urls, posts.bodies, strict=True)
    ]


def _received_entry(body: dict[str, Any]) -> CaseLedgerEntry:
    """The entry *body* announces, as its recipient's inbox extracts it."""
    event = received_event(parse_activity(body))
    assert isinstance(event, AddLogEntryReceivedEvent), type(event)
    assert event.log_entry is not None
    return event.log_entry


@pytest.mark.spec("SYNC-02-002")
def test_a_delivered_ledger_add_names_sender_recipient_and_both_hashes() -> (
    None
):
    """Each ``Add(CaseLedgerEntry)`` POSTed to the bystander names the
    CASE_MANAGER as ``actor``, the bystander alone as ``to``, and the
    entry's ``entryHash`` and ``prevLogHash``; the two hashes are the
    CASE_MANAGER's own chain, so the first entry's predecessor is the case's
    genesis hash and every later one's is the entry before it."""
    net = _committed_network("https://example.org/cases/delivered-ledger-add")
    case = net.case(MANAGER)
    stored = {
        entry.log_index: entry
        for entry in ledger_entries(net.stores[MANAGER], net.case_id)
    }

    delivered = _delivered_ledger_adds(net, BYSTANDER)

    entries = [body["object"] for _url, body in delivered]
    for url, body in delivered:
        assert body["type"] == "Add"
        assert body["actor"] == MANAGER
        assert body["to"] == [BYSTANDER]
        assert url == f"{BYSTANDER}/inbox/"
    for entry in entries:
        assert entry["entryHash"] == stored[entry["logIndex"]].entry_hash
    previous = [case.genesis_hash, *(e["entryHash"] for e in entries[:-1])]
    assert [e["prevLogHash"] for e in entries] == previous
    assert [e["logIndex"] for e in entries] == list(range(len(entries)))


@pytest.mark.spec("SYNC-02-004")
def test_a_delivered_ledger_add_carries_every_field_its_hash_covers() -> None:
    """The ``object`` of each POSTed ``Add(CaseLedgerEntry)`` is the entry
    itself, inline: it parses as the CASE_MANAGER's stored entry, and its
    stated ``entryHash`` is reproduced from the delivered fields alone, so
    a body that dropped or altered any hashed field fails the check."""
    net = _committed_network("https://example.org/cases/delivered-entry-hash")
    stored = {
        entry.log_index: entry
        for entry in ledger_entries(net.stores[MANAGER], net.case_id)
    }

    delivered = _delivered_ledger_adds(net, BYSTANDER)

    for _url, body in delivered:
        carried = body["object"]
        assert isinstance(carried, dict), "the entry is not carried inline"
        assert carried["type"] == "CaseLedgerEntry"
        entry = _received_entry(body)
        assert ledger_entry_hash_intact(entry), carried["logIndex"]
        assert entry.model_dump(mode="json") == stored[
            entry.log_index
        ].model_dump(mode="json")
    # The hash check is not vacuous: the same body with a hashed field
    # dropped or changed no longer reproduces the hash it states.
    _url, body = delivered[-1]
    carried = body["object"]
    dropped = {k: v for k, v in carried.items() if k != "prevLogHash"}
    changed = {**carried, "receivedAt": "2000-01-01T00:00:00Z"}
    for entry_body in (dropped, changed):
        tampered = _received_entry({**body, "object": entry_body})
        assert not ledger_entry_hash_intact(tampered)


@pytest.mark.spec("SYNC-05-001")
def test_a_failing_ledger_add_delivery_backs_off_exponentially() -> None:
    """An ``Add(CaseLedgerEntry)`` whose every POST fails is sent again
    after each failure, the same sealed body each time, and the waits
    between attempts grow by the adapter's backoff multiplier; once the
    retries run out the handler raises, so the outbox keeps the item."""
    net = _committed_network("https://example.org/cases/ledger-add-backoff")
    activity_id = _ledger_adds_for(net, BYSTANDER)[0]
    sealed = read_sealed_body(net.stores[MANAGER], activity_id)
    assert sealed is not None

    with _http(failures=DEFAULT_MAX_RETRIES + 1) as posts:
        with pytest.raises(DeliveryError):
            _deliver(net, activity_id)

    assert posts.bodies == [sealed.body] * (DEFAULT_MAX_RETRIES + 1)
    assert posts.waits == [
        DEFAULT_INITIAL_DELAY * DEFAULT_BACKOFF_MULTIPLIER**attempt
        for attempt in range(DEFAULT_MAX_RETRIES)
    ]
    assert DEFAULT_BACKOFF_MULTIPLIER > 1
    assert posts.waits == sorted(set(posts.waits)), posts.waits


@pytest.mark.spec("SYNC-05-001")
def test_a_ledger_add_delivered_after_failures_stops_retrying() -> None:
    """A POST that succeeds after two failed attempts ends the retries: the
    entry's ``Add`` is sent three times in all, after two growing waits,
    and the handler returns normally."""
    net = _committed_network("https://example.org/cases/ledger-add-recovers")
    activity_id = _ledger_adds_for(net, BYSTANDER)[0]

    with _http(failures=2) as posts:
        _deliver(net, activity_id)

    assert len(posts.bodies) == 3
    assert posts.waits == [
        DEFAULT_INITIAL_DELAY,
        DEFAULT_INITIAL_DELAY * DEFAULT_BACKOFF_MULTIPLIER,
    ]
