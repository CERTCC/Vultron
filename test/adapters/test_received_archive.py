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

"""Loading a received activity from the body the receiver archived (ADR-0149)."""

import json
from collections.abc import Iterator
from typing import Any

import pytest

from test.support.objects import authored_at, make
from test.support.received import (
    archive_delivered,
    delivered_body,
    hold_deferred,
)
from test.support.signing import resigned
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.outbox_sealed_body import (
    SealedOutboundBody,
    seal_outbound_body,
    sealed_body_id,
)
from vultron.adapters.received_archive import (
    load_received_view,
    read_held_as_received,
    read_received_as_received,
)
from vultron.core.models.received_activity_view import ReceivedActivityView
from vultron.errors import VultronNotFoundError
from vultron.wire.as2 import signing
from vultron.wire.as2.errors import VultronParseError
from vultron.wire.as2.factories import add_note_to_case_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

_ME = "https://example.org/actors/me"
_PEER = "https://example.org/actors/peer"
_CASE = "https://example.org/cases/archive"


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    store = SqliteDataLayer("sqlite:///:memory:", actor_id=_ME)
    yield store
    store.close()


def _add(note_id: str = "https://example.org/notes/n-1") -> as_Add:
    return add_note_to_case_activity(
        make(as_Note, id_=note_id, content="as received", context=_CASE),
        target=_CASE,
        context=_CASE,
        actor=_PEER,
        to=[_ME],
        at=authored_at(),
    )


def _body(activity: as_Activity) -> dict[str, Any]:
    body: dict[str, Any] = delivered_body(activity)
    return body


@pytest.mark.spec("DL-06-004")
def test_the_reply_seam_parses_the_archived_body_with_its_evidence(
    dl: SqliteDataLayer,
) -> None:
    """The parsed activity carries the archived body as its evidence, a key
    no vocabulary names included, so a reply can embed it verbatim."""
    body = resigned(
        _body(_add()), alter=lambda b: b.update({"x-peerExtension": [1, 2]})
    )
    archive_delivered(dl, body)

    parsed = read_received_as_received(dl, body["id"])

    assert parsed.id_ == body["id"]
    assert parsed.received_evidence == body


@pytest.mark.spec("DL-06-001")
def test_core_s_view_is_the_extraction_of_the_archived_body(
    dl: SqliteDataLayer,
) -> None:
    add = _add()
    archive_delivered(dl, _body(add))

    view = load_received_view(dl, add.id_)

    assert isinstance(view, ReceivedActivityView)
    assert view.type_ == "Add"
    assert view.actor == _PEER


@pytest.mark.spec("DL-06-006")
def test_a_deferred_body_is_loaded_both_ways(dl: SqliteDataLayer) -> None:
    add = _add()
    hold_deferred(dl, add)

    view = load_received_view(dl, add.id_)
    parsed = read_received_as_received(dl, add.id_)

    assert view is not None
    assert view.id_ == add.id_
    assert parsed.received_evidence_json is not None


@pytest.mark.spec("DL-06-006")
def test_nothing_held_is_not_found(dl: SqliteDataLayer) -> None:
    assert load_received_view(dl, "urn:uuid:never-held") is None
    with pytest.raises(VultronNotFoundError):
        read_received_as_received(dl, "urn:uuid:never-held", "Note")
    with pytest.raises(VultronNotFoundError):
        read_held_as_received(dl, "urn:uuid:never-held", "Note")


@pytest.mark.spec("DL-06-006")
def test_a_sent_activity_is_read_under_its_own_id(dl: SqliteDataLayer) -> None:
    """An activity this actor sent is held under its own id, so the held
    read returns that record and never the received loader's parse."""
    sent = _add("https://example.org/notes/sent")
    dl.create(sent)

    held = read_held_as_received(dl, sent.id_)

    assert held.id_ == sent.id_
    with pytest.raises(VultronNotFoundError):
        read_received_as_received(dl, sent.id_)


@pytest.mark.spec("SIG-01-004")
def test_an_own_act_is_read_as_its_outbox_sealed_it(
    dl: SqliteDataLayer,
) -> None:
    """An activity this actor sent and sealed is read from its sealed body,
    its own proof included, so a reply embeds it exactly as it went out
    and never a dump of the stored record (ADR-0222)."""
    sent = add_note_to_case_activity(
        make(as_Note, id_="https://example.org/notes/own", context=_CASE),
        target=_CASE,
        context=_CASE,
        actor=_ME,
        to=[_PEER],
        at=authored_at(),
    )
    dl.create(sent)
    sealed = json.loads(seal_outbound_body(dl, sent))

    held = read_held_as_received(dl, sent.id_)

    assert isinstance(held, as_Activity)
    assert held.received_evidence == sealed
    assert sealed["proof"]["verificationMethod"] == signing.key_id_for(_ME)


@pytest.mark.spec("SIG-01-004")
def test_an_own_sealed_body_that_no_longer_parses_is_raised(
    dl: SqliteDataLayer,
) -> None:
    """A sealed body that does not parse is a defect in this actor's own
    store: it is raised, never answered with the stored record instead."""
    activity_id = "https://example.org/activities/own-broken"
    dl.save(
        SealedOutboundBody(
            id_=sealed_body_id(activity_id),
            activity_id=activity_id,
            body=json.dumps({"type": "NotAnActivity", "id": activity_id}),
        )
    )

    with pytest.raises(VultronParseError):
        read_held_as_received(dl, activity_id)
