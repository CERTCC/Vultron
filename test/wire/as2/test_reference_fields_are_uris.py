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
"""A received activity's id and reference fields must be URIs (MV-05-001).

ActivityStreams 2.0 gives every ``id`` and every reference to another object
as an IRI, so a value with no scheme, such as ``vendor`` or ``not a uri``, does
not make a well-formed activity.  The parse edge refuses a blank value in these
fields today (CS-08-002), but it takes any non-blank string, so these tests
are held as strict xfails until it checks the URI form as well.
"""

from typing import Any

import pytest

from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.parser import parse_activity

#: Why the refusal tests are held, and where the fix is tracked.
_HELD = (
    "MV-05-001: the parser takes any non-blank string in an id or reference"
    " field. Tracked by #7052."
)

_WELL_FORMED: dict[str, Any] = {
    "@context": "https://www.w3.org/ns/activitystreams",
    "type": "Offer",
    "id": "https://example.org/activities/uri-fields",
    "actor": "https://example.org/actors/sender",
    "object": "urn:uuid:6f1c3e2a-6b9b-4f43-9c1d-2a0f4f6c9b11",
    "target": "https://example.org/cases/case-1",
    "context": "https://example.org/cases/case-1",
    "inReplyTo": "https://example.org/activities/earlier",
    "to": ["https://example.org/actors/receiver"],
    "attributedTo": "https://example.org/actors/sender",
    "published": "2026-01-01T00:00:00Z",
}

#: The id field and each reference field the activity above carries.
_URI_FIELDS = (
    "id",
    "actor",
    "object",
    "target",
    "context",
    "inReplyTo",
    "to",
    "attributedTo",
)

#: Non-blank strings with no URI scheme.
_NOT_URIS = ("vendor", "not a uri")


def test_the_well_formed_activity_parses() -> None:
    """The control: every field below holds a URI, so the body parses."""
    activity = parse_activity(dict(_WELL_FORMED))

    assert activity.id_ == _WELL_FORMED["id"]


@pytest.mark.parametrize("value", ["https://example.org/x/1", "urn:uuid:1"])
@pytest.mark.parametrize("field", _URI_FIELDS)
def test_an_id_or_reference_field_takes_a_uri(field: str, value: str) -> None:
    """Both URI forms Vultron mints, ``https:`` and ``urn:uuid:``, are taken.

    A control for the held test below, so it carries no marker: it shows the
    refusal it expects would be for the value, not for the field.
    """
    body = dict(_WELL_FORMED)
    body[field] = [value] if field == "to" else value

    parse_activity(body)


@pytest.mark.xfail(strict=True, reason=_HELD)
@pytest.mark.spec("MV-05-001")
@pytest.mark.parametrize("value", _NOT_URIS)
@pytest.mark.parametrize("field", _URI_FIELDS)
def test_an_id_or_reference_field_that_is_not_a_uri_is_refused(
    field: str, value: str
) -> None:
    """A field that should hold a URI but holds another string is refused."""
    body = dict(_WELL_FORMED)
    body[field] = [value] if field == "to" else value

    with pytest.raises(VultronParseValidationError):
        parse_activity(body)
