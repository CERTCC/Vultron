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
"""Blackboard keys scoped to one object id (BTND-03-004, MV-05-002)."""

import pytest

from vultron.core.behaviors.case.nodes.participant.roles import (
    suggested_roles_key,
)
from vultron.core.behaviors.case.nodes.suggest_actor.recorded_offer import (
    recorded_offer_answer_key,
)
from vultron.core.behaviors.helpers.object_nodes import (
    ReadObject,
    UpdateObject,
)

_SAME_LAST_SEGMENT = (
    "https://a.example/objects/1",
    "https://b.example/objects/1",
)


def _read_key(object_id: str) -> str:
    return ReadObject(table="t", object_id=object_id).blackboard_key


@pytest.mark.spec("BTND-03-005")
@pytest.mark.spec("OID-03-001")
def test_the_key_has_no_slash_and_is_not_the_raw_uri() -> None:
    object_id = "https://example.org/objects/report-1"

    key = _read_key(object_id)

    assert key.startswith("object_")
    assert "/" not in key
    assert object_id not in key


def test_the_same_id_always_gives_the_same_key() -> None:
    object_id = "https://example.org/objects/report-1"

    assert _read_key(object_id) == _read_key(object_id)


@pytest.mark.spec("MV-05-002")
def test_two_ids_that_end_alike_get_two_keys() -> None:
    first, second = _SAME_LAST_SEGMENT

    assert _read_key(first) != _read_key(second)


def test_every_noun_hashes_the_id_the_same_way() -> None:
    """One id gives one ``id_hash`` part, whichever noun the key names."""
    object_id = _SAME_LAST_SEGMENT[0]
    keys = {
        "object": _read_key(object_id),
        "suggested_roles": suggested_roles_key(object_id),
        "recorded_offer_answer": recorded_offer_answer_key(object_id),
    }

    hashes = {key.removeprefix(f"{noun}_") for noun, key in keys.items()}
    assert len(hashes) == 1
    assert len(set(keys.values())) == len(keys)


@pytest.mark.spec("MV-05-002")
def test_read_and_update_nodes_for_ids_that_end_alike_use_two_keys() -> None:
    """Each node's key is scoped by the whole id, and read and update agree."""
    first, second = _SAME_LAST_SEGMENT
    readers = [ReadObject(table="t", object_id=i) for i in (first, second)]
    updaters = [UpdateObject(object_id=i, updates={}) for i in (first, second)]

    assert readers[0].blackboard_key != readers[1].blackboard_key
    assert [r.blackboard_key for r in readers] == [
        u.blackboard_key for u in updaters
    ]
