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
"""The inbox refuses an activity addressed to everyone (IE-11-005).

Case traffic is point to point and often under embargo, so an activity that
names the ActivityStreams public collection, in any spelling and any of
``to``, ``cc``, ``bto``, ``bcc`` and ``audience``, is refused with 400 and a
reason that names public addressing.  The receiving actor is named in ``to``
in every post below, so the refusal comes from the public collection, not
from IE-11-001.
"""

from typing import Any, cast

import pytest
from fastapi import status
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient
from httpx2 import Response

from test.support.objects import make
from test.support.signing import signed_body
from vultron.adapters.driven.datalayer_sqlite import get_datalayer
from vultron.adapters.utils import strip_id_prefix
from vultron.wire.as2.reference_uris import AS2_PUBLIC_ADDRESSES
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Create
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

#: Every AS2 audience property the refusal reads.
_FIELDS = ("to", "cc", "bto", "bcc", "audience")


def _post(
    client: TestClient,
    receiver_id: str,
    sender_id: str,
    public_in: tuple[str, ...] = (),
    spelling: str = "https://www.w3.org/ns/activitystreams#Public",
) -> tuple[Response, as_Create]:
    """Post a note addressed to *receiver_id*, plus *spelling* in each of
    *public_in*; return the response and the activity posted."""
    addressing: dict[str, list[str]] = {
        field: [spelling] for field in public_in
    }
    addressing["to"] = [receiver_id, *addressing.get("to", [])]
    activity = make(
        as_Create,
        actor=sender_id,
        object_=make(as_Note, content="addressed to everyone"),
        **addressing,
    )
    payload = signed_body(jsonable_encoder(activity, exclude_none=True))
    # The body posted carries exactly the addressing under test.
    for field in _FIELDS:
        assert payload.get(field) == addressing.get(field), field
    response = client.post(
        f"/actors/{strip_id_prefix(receiver_id)}/inbox/", json=payload
    )
    return response, activity


@pytest.mark.spec("IE-11-005")
@pytest.mark.parametrize("spelling", sorted(AS2_PUBLIC_ADDRESSES))
@pytest.mark.parametrize("field", _FIELDS)
def test_an_activity_naming_the_public_collection_is_refused(
    client_actors: TestClient,
    created_actors: list[Any],
    field: str,
    spelling: str,
) -> None:
    """Each spelling, in each field, draws a 400 naming public addressing.

    The short spellings pass the parse edge's URI check (MV-05-001), so the
    reason is public addressing, never a malformed URI.
    """
    receiver, sender = created_actors[0], created_actors[1]

    response, activity = _post(
        client_actors, receiver.id_, sender.id_, (field,), spelling
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    detail = response.json()["detail"]
    assert "public collection" in detail
    assert f"`{field}`" in detail
    assert activity.id_ in detail
    assert "IE-11-005" in detail
    assert "URI" not in detail


@pytest.mark.spec("IE-11-005")
def test_the_refusal_names_every_field_holding_the_public_collection(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    receiver, sender = created_actors[0], created_actors[1]

    response, _activity = _post(
        client_actors, receiver.id_, sender.id_, ("cc", "audience")
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    detail = response.json()["detail"]
    assert "`cc`" in detail
    assert "`audience`" in detail
    assert "`to`" not in detail


@pytest.mark.spec("IE-11-004")
@pytest.mark.spec("IE-11-005")
def test_a_public_activity_writes_nothing_to_the_receivers_store(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """The refusal leaves the receiving actor's store unchanged."""
    receiver, sender = created_actors[0], created_actors[1]
    dl = get_datalayer(receiver.id_, db_url="sqlite:///:memory:")

    def _snapshot() -> tuple[frozenset[str], list[str], list[str]]:
        records = cast(dict[str, object], dl.all())
        return frozenset(records), dl.inbox_list(), dl.outbox_list()

    before = _snapshot()

    response, activity = _post(
        client_actors, receiver.id_, sender.id_, ("cc",)
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    after = _snapshot()
    assert after == before
    assert activity.id_ not in after[0]


def test_the_control_without_the_public_collection_is_accepted(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """The same post with no public address is accepted, so the 400s above
    come from the public collection, not from the rest of the post."""
    receiver, sender = created_actors[0], created_actors[1]

    response, _activity = _post(client_actors, receiver.id_, sender.id_)

    assert response.status_code == status.HTTP_202_ACCEPTED
