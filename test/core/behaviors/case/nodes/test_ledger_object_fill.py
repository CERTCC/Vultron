#!/usr/bin/env python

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

"""A ledger object fill sets only what the received object omits (RSH-09-010).

The CASE_MANAGER records the meaning of a status's omitted tracking IDs
(CM-35-004), and nothing else: a fill never replaces a key the sender sent,
never reaches another activity's entry, and leaves a by-reference object as
it is.
"""

from typing import Any

import pytest

from vultron.core.behaviors.case.nodes.ledger_payload import LedgerObjectFill

ACTIVITY_ID = "https://example.org/activities/add-status-1"
FILLED = [{"value": "SEC-1234", "tracker": "PSIRT"}]


def _fill(activity_id: str = ACTIVITY_ID) -> LedgerObjectFill:
    return LedgerObjectFill(
        activity_id=activity_id, object_fields={"trackingIds": FILLED}
    )


def _snapshot(obj: Any) -> dict[str, Any]:
    return {"id": ACTIVITY_ID, "type": "Add", "object": obj}


@pytest.mark.spec("CM-35-004")
def test_an_omitted_key_is_filled_and_the_rest_kept():
    snapshot = _snapshot({"id": "s1", "rmState": "ACCEPTED"})

    filled = _fill().filled(snapshot, ACTIVITY_ID)

    assert filled["object"] == {
        "id": "s1",
        "rmState": "ACCEPTED",
        "trackingIds": FILLED,
    }
    assert "trackingIds" not in snapshot["object"], "the input is not changed"


@pytest.mark.spec("RSH-09-010")
@pytest.mark.parametrize(
    ("obj", "fill", "activity_id"),
    [
        ({"id": "s1", "trackingIds": []}, _fill(), ACTIVITY_ID),
        (
            {"id": "s1"},
            _fill("https://example.org/activities/other"),
            ACTIVITY_ID,
        ),
        ("https://example.org/statuses/1", _fill(), ACTIVITY_ID),
    ],
    ids=["sent-key-kept", "other-activity", "by-reference"],
)
def test_nothing_else_is_filled(obj, fill, activity_id):
    snapshot = _snapshot(obj)

    assert fill.filled(snapshot, activity_id) == snapshot
