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

"""A received duration outside the restricted grammar is refused at the parse
edge (DUR-04, MV-02-002, MV-02-003).

The activity's own ``duration`` is read by the wire object base, and an
embedded object's by its core class.  Either way the whole activity is
refused, with a reason that names the field, the string and the rule.
"""

from datetime import timedelta
from typing import Any

import pytest

from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.parser import parse_activity

CASE_ID = "https://example.org/cases/durations"
EMBARGO_ID = "https://example.org/embargoes/durations"


def _announce_embargo(
    *, activity_duration: str | None = None, object_duration: str | None = None
) -> dict[str, Any]:
    embargo: dict[str, Any] = {
        "type": "EmbargoEvent",
        "published": "2026-01-01T00:00:00+00:00",
        "id": EMBARGO_ID,
        "context": CASE_ID,
        "endTime": "2026-09-01T12:00:00+00:00",
    }
    body: dict[str, Any] = {
        "@context": "https://www.w3.org/ns/activitystreams",
        "type": "Announce",
        "id": "https://example.org/activities/durations",
        "actor": "https://example.org/actors/alice",
        "published": "2026-03-04T05:06:07+00:00",
        "object": embargo,
    }
    if activity_duration is not None:
        body["duration"] = activity_duration
    if object_duration is not None:
        embargo["duration"] = object_duration
    return body


_SLOTS = ["activity_duration", "object_duration"]


@pytest.mark.spec("DUR-04-001")
@pytest.mark.spec("DUR-04-002")
@pytest.mark.spec("DUR-04-003")
@pytest.mark.spec("MV-02-003")
@pytest.mark.parametrize("slot", _SLOTS)
@pytest.mark.parametrize(
    ("value", "rule"),
    [("P1Y", "DUR-02-002"), ("PT", "DUR-04-003"), ("-P1D", "DUR-04-002")],
)
def test_a_received_duration_outside_the_grammar_is_refused(
    slot: str, value: str, rule: str
) -> None:
    """The activity is refused whole, and the reason names the field, the
    string the sender wrote and the rule it breaks."""
    with pytest.raises(VultronParseValidationError) as caught:
        parse_activity(_announce_embargo(**{slot: value}))

    reason = str(caught.value)
    assert "duration" in reason
    assert repr(value) in reason
    assert rule in reason


@pytest.mark.spec("DUR-02-001")
@pytest.mark.parametrize("slot", _SLOTS)
def test_a_received_duration_in_the_grammar_is_read(slot: str) -> None:
    """A duration in the grammar is read at either depth."""
    activity: Any = parse_activity(_announce_embargo(**{slot: "P1DT2H"}))

    held = (
        activity.duration
        if slot == "activity_duration"
        else activity.object_.duration
    )
    assert held == timedelta(days=1, hours=2)
