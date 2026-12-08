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
"""Each activity type's required fields are checked at the parse edge (MV-03-001).

ActivityStreams 2.0 gives an activity its fields by its type: a transitive
activity (``Accept``, ``Create``, ``Offer`` ...) acts on an ``object``, and an
intransitive one (``Arrive``, ``Question``, ``Travel``) has none.  The parser
builds the class the ``type`` names, so a received ``Accept`` with no
``object`` is refused before any handler sees it, while an intransitive
activity with no ``object`` is not.  The check follows the type, not one rule
for every activity.
"""

from typing import Any

import pytest

from vultron.wire.as2.enums import (
    as_IntransitiveActivityType,
    as_TransitiveActivityType,
)
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.parser import parse_activity

_ENVELOPE: dict[str, Any] = {
    "@context": "https://www.w3.org/ns/activitystreams",
    "id": "https://example.org/activities/required-fields",
    "actor": "https://example.org/actors/sender",
    "published": "2026-01-01T00:00:00Z",
}
_OBJECT = "https://example.org/objects/thing"


def _body(activity_type: str, **fields: Any) -> dict[str, Any]:
    return {**_ENVELOPE, "type": activity_type, **fields}


@pytest.mark.spec("MV-03-001")
@pytest.mark.parametrize(
    "activity_type", [str(t) for t in as_TransitiveActivityType]
)
def test_a_transitive_activity_without_its_object_is_refused(
    activity_type: str,
) -> None:
    """An activity of a type that acts on an object must name one."""
    with pytest.raises(VultronParseValidationError, match=r"(?m)^object$"):
        parse_activity(_body(activity_type))


@pytest.mark.spec("MV-03-001")
@pytest.mark.parametrize(
    "activity_type", [str(t) for t in as_TransitiveActivityType]
)
def test_the_same_transitive_activity_with_its_object_is_accepted(
    activity_type: str,
) -> None:
    """The refusal above is for the missing field, not for the type."""
    activity = parse_activity(_body(activity_type, object=_OBJECT))

    assert activity.type_ == activity_type


@pytest.mark.spec("MV-03-001")
@pytest.mark.parametrize(
    "activity_type", [str(t) for t in as_IntransitiveActivityType]
)
def test_an_intransitive_activity_needs_no_object(activity_type: str) -> None:
    """A type with no ``object`` field is not held to the transitive rule."""
    activity = parse_activity(_body(activity_type))

    assert activity.type_ == activity_type
