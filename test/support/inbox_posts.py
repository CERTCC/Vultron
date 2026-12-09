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
"""Post a signed, addressed note to an inbox, and read what a store holds.

The inbox addressing tests (IE-11) post the same note and vary only its
audience properties, then check that a refused post left the receiver's
store as it was.
"""

from typing import cast

from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient
from httpx2 import Response

from test.support.objects import make
from test.support.signing import signed_body
from vultron.adapters.utils import strip_id_prefix
from vultron.core.ports.datalayer import DataLayer
from vultron.wire.as2.reference_uris import AS2_AUDIENCE_FIELDS
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Create
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

#: What a store holds: its record ids, its inbox queue and its outbox queue.
type StoreSnapshot = tuple[frozenset[str], list[str], list[str]]


def post_addressed_note(
    client: TestClient,
    receiver_id: str,
    sender_id: str,
    **addressing: list[str],
) -> tuple[Response, as_Create]:
    """POST *sender_id*'s signed ``Create(Note)`` to *receiver_id*'s inbox.

    The activity carries exactly *addressing* in its audience properties, and
    nothing else there; return the response and the activity posted.
    """
    activity = make(
        as_Create,
        actor=sender_id,
        object_=make(as_Note, content="addressed for an inbox test"),
        **addressing,
    )
    payload = signed_body(jsonable_encoder(activity, exclude_none=True))
    for field in AS2_AUDIENCE_FIELDS:
        assert payload.get(field) == addressing.get(field), field
    response = client.post(
        f"/actors/{strip_id_prefix(receiver_id)}/inbox/", json=payload
    )
    return response, activity


def store_snapshot(dl: DataLayer) -> StoreSnapshot:
    """The record ids, inbox queue and outbox queue *dl* holds."""
    records = cast(dict[str, object], dl.all())
    return frozenset(records), dl.inbox_list(), dl.outbox_list()
