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
"""The inbox accepts an activity it cannot prove is for someone else (IE-11-002).

Liberal Accept: an activity whose ``to``, ``cc``, ``bto`` and ``bcc`` are all
absent, or name only addresses that cannot be confirmed to be one actor, such
as a case's ``{case_id}/participants`` collection, is accepted with 202.  Only
provable exclusion is refused (IE-11-001).
"""

from typing import Any

import pytest
from fastapi import status
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from test.support.addressing import ADDRESSING_FIELDS
from test.support.objects import make
from test.support.signing import signed_body
from vultron.adapters.utils import strip_id_prefix
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Create
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

_PARTICIPANTS = "https://example.org/cases/liberal-accept-case/participants"


def _post(
    client: TestClient,
    receiver_id: str,
    sender_id: str,
    **addressing: list[str],
) -> int:
    activity = make(
        as_Create,
        actor=sender_id,
        object_=make(as_Note, content="addressed loosely"),
        **addressing,
    )
    payload = signed_body(jsonable_encoder(activity, exclude_none=True))
    # The body posted carries exactly the addressing under test.
    for field in ADDRESSING_FIELDS:
        assert payload.get(field) == addressing.get(field), field
    return client.post(
        f"/actors/{strip_id_prefix(receiver_id)}/inbox/", json=payload
    ).status_code


@pytest.mark.spec("IE-11-002")
def test_an_activity_with_no_addressing_is_accepted(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    receiver, sender = created_actors[0], created_actors[1]

    assert (
        _post(client_actors, receiver.id_, sender.id_)
        == status.HTTP_202_ACCEPTED
    )


@pytest.mark.spec("IE-11-002")
@pytest.mark.parametrize("field", ADDRESSING_FIELDS)
def test_an_activity_addressed_only_to_a_collection_is_accepted(
    client_actors: TestClient, created_actors: list[Any], field: str
) -> None:
    """A participants collection cannot be confirmed to be one actor."""
    receiver, sender = created_actors[0], created_actors[1]

    code = _post(
        client_actors, receiver.id_, sender.id_, **{field: [_PARTICIPANTS]}
    )

    assert code == status.HTTP_202_ACCEPTED


@pytest.mark.spec("IE-11-002")
def test_an_activity_naming_the_collection_in_every_field_is_accepted(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    receiver, sender = created_actors[0], created_actors[1]
    addressing = {field: [_PARTICIPANTS] for field in ADDRESSING_FIELDS}

    code = _post(client_actors, receiver.id_, sender.id_, **addressing)

    assert code == status.HTTP_202_ACCEPTED


def test_the_control_naming_only_another_actor_is_refused(
    client_actors: TestClient, created_actors: list[Any]
) -> None:
    """The same post addressed to another individual is refused (IE-11-001).

    So the 202s above come from the addresses, not from a route that accepts
    everything.
    """
    receiver, sender = created_actors[0], created_actors[1]

    code = _post(client_actors, receiver.id_, sender.id_, to=[sender.id_])

    assert code == status.HTTP_400_BAD_REQUEST
