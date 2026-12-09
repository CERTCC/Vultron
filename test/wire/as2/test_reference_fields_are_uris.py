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
fields as an omitted one (CS-08-002, MV-03-002), and any other value with no
URI scheme as not a URI, at every depth (#7052).
"""

from typing import Any

import pytest

from vultron.wire.as2.errors import (
    NonUriReference,
    VultronParseNonUriError,
    VultronParseValidationError,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.reference_uris import (
    AS2_PUBLIC_ADDRESSES,
    non_uri_references,
    reference_keys,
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

#: The id field and each reference field an activity may carry (#7052 AC-1).
_URI_FIELDS = (
    "id",
    "actor",
    "object",
    "target",
    "origin",
    "instrument",
    "context",
    "inReplyTo",
    "to",
    "cc",
    "bto",
    "bcc",
    "audience",
    "attributedTo",
)

#: The fields AS2 lets hold several values, which the tests send as a list.
_LIST_FIELDS = frozenset({"to", "cc", "bto", "bcc", "audience"})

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
    body[field] = [value] if field in _LIST_FIELDS else value

    parse_activity(body)


@pytest.mark.spec("OID-01-001")
@pytest.mark.spec("MV-05-001")
@pytest.mark.parametrize("value", _NOT_URIS)
@pytest.mark.parametrize("field", _URI_FIELDS)
def test_an_id_or_reference_field_that_is_not_a_uri_is_refused(
    field: str, value: str
) -> None:
    """A field that should hold a URI but holds another string is refused."""
    body = dict(_WELL_FORMED)
    body[field] = [value] if field in _LIST_FIELDS else value
    where = f"{field}[0]" if field in _LIST_FIELDS else field

    with pytest.raises(VultronParseNonUriError) as refused:
        parse_activity(body)

    assert refused.value.references == (
        NonUriReference(path=where, value=value),
    )
    assert repr(where) in str(refused.value)


def _note(**fields: object) -> dict[str, Any]:
    """An inline ``Note``, with *fields* added or replaced."""
    note: dict[str, Any] = {
        "type": "Note",
        "id": "https://example.org/notes/n1",
        "content": "A note.",
        "published": "2026-01-01T00:00:00Z",
    }
    note.update(fields)
    return note


@pytest.mark.spec("OID-01-001")
@pytest.mark.spec("MV-05-001")
@pytest.mark.parametrize(
    ("note", "where"),
    [
        (_note(id="vendor"), "object.id"),
        (_note(attributedTo="vendor"), "object.attributedTo"),
        (
            _note(inReplyTo=["https://example.org/x", "vendor"]),
            "object.inReplyTo[1]",
        ),
        (
            _note(tag=[{"type": "Link", "href": "vendor"}]),
            "object.tag[0].href",
        ),
    ],
    ids=["id", "reference", "list-member", "link-href"],
)
def test_an_inline_object_s_id_or_reference_is_read_at_its_depth(
    note: dict[str, Any], where: str
) -> None:
    """An inline object's id and references are URIs too, named by position."""
    body = {**_WELL_FORMED, "type": "Create", "object": note}

    with pytest.raises(VultronParseNonUriError) as refused:
        parse_activity(body)

    assert [reference.path for reference in refused.value.references] == [
        where
    ]


@pytest.mark.spec("MV-05-001")
@pytest.mark.spec("EH-07-001")
def test_every_non_uri_is_named_in_one_refusal() -> None:
    """Each id or reference that is not a URI is reported, not only the first."""
    body = {**_WELL_FORMED, "actor": "vendor", "to": ["finder", "urn:uuid:1"]}

    with pytest.raises(VultronParseNonUriError) as refused:
        parse_activity(body)

    assert refused.value.references == (
        NonUriReference(path="actor", value="vendor"),
        NonUriReference(path="to[0]", value="finder"),
    )
    assert "'actor' holds 'vendor'" in str(refused.value)
    assert "'to[0]' holds 'finder'" in str(refused.value)


@pytest.mark.spec("MV-03-002")
@pytest.mark.parametrize("field", ["actor", "object"])
def test_a_blank_reference_is_still_refused_as_blank(field: str) -> None:
    """A blank value is the models' to report, not a non-URI (MV-03-002)."""
    body = {**_WELL_FORMED, field: "   "}

    with pytest.raises(VultronParseValidationError) as refused:
        parse_activity(body)

    assert not isinstance(refused.value, VultronParseNonUriError)


@pytest.mark.spec("MV-05-001")
def test_a_set_aside_key_is_not_read() -> None:
    """A key no vocabulary names is set aside unjudged (MV-11-004)."""
    parse_activity({**_WELL_FORMED, "vendorNickname": {"id": "vendor"}})


@pytest.mark.spec("MV-05-001")
@pytest.mark.parametrize(
    "key", ["@context", "payloadSnapshot", "payload_snapshot"]
)
def test_a_value_that_is_not_an_as2_object_is_not_read(key: str) -> None:
    """The JSON-LD context and an opaque payload hold no AS2 reference."""
    assert non_uri_references({key: {"id": "vendor", "to": ["x"]}}) == ()


#: The keys outside #7052 AC-1 that also name another object, and the field
#: spelling of each AC-1 key that has one, with the wire key it replaces.
_OTHER_KEYS = (
    ("result", None),
    ("generator", None),
    ("tag", None),
    ("location", None),
    ("attachment", None),
    ("icon", None),
    ("image", None),
    ("url", None),
    ("replies", None),
    ("id_", "id"),
    ("object_", "object"),
    ("in_reply_to", "inReplyTo"),
    ("attributed_to", "attributedTo"),
)


@pytest.mark.spec("MV-05-001")
@pytest.mark.parametrize(("key", "replaces"), _OTHER_KEYS)
def test_every_reference_key_and_spelling_is_read(
    key: str, replaces: str | None
) -> None:
    """Each derived key is checked, in its field spelling too."""
    body = {k: v for k, v in _WELL_FORMED.items() if k != replaces}
    body[key] = "vendor"

    with pytest.raises(VultronParseNonUriError) as refused:
        parse_activity(body)

    assert refused.value.references == (
        NonUriReference(path=key, value="vendor"),
    )


@pytest.mark.spec("MV-05-001")
def test_the_reference_keys_are_derived_from_the_as2_roots() -> None:
    """The derived set is the id, href and every AS2 object-or-link property.

    Pinned, so a change to the root classes' annotations that moves the set
    shows here (ARCH-23-004).
    """
    camel = {"attributedTo", "inReplyTo"}
    snake = {"id_", "object_", "attributed_to", "in_reply_to"}
    assert reference_keys() == (
        set(_URI_FIELDS)
        | {key for key, _ in _OTHER_KEYS}
        | {"href"}
        | camel
        | snake
    )


@pytest.mark.spec("MV-05-001")
@pytest.mark.parametrize("address", sorted(AS2_PUBLIC_ADDRESSES))
def test_the_public_collection_is_read_in_each_as2_spelling(
    address: str,
) -> None:
    """``Public`` has no scheme but names the public collection's IRI."""
    parse_activity({**_WELL_FORMED, "cc": [address]})
