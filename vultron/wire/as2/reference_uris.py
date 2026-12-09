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

"""Parse-edge refusal of an id or reference that is not a URI (MV-05-001).

ActivityStreams 2.0 names every object by an IRI, so an ``id``, and a
reference to another object given as a bare string, is a URI
(OID-01-001).  The models' id and reference slots take any non-blank
string (CS-08-002): the same classes build this actor's own objects, so the
URI form is checked where a peer's data arrives, as ADR-0032 puts it:
validate at the edge.

The check reads the declared body, after its unknown keys are set aside
(MV-11-001), at every depth: the activity, each inline object and each
object inside a preview.  In each object it reads the ``id`` and each AS2
property whose range is an object or a link (:data:`REFERENCE_KEYS`).  A
string value, or a string in a list value, must carry a URI scheme, which
:func:`vultron.primitives.is_uri` decides as ``UriString`` does.  A dict
value is an inline object, so its own ``id`` is read where the walk enters
it.  The JSON-LD ``@context`` and an opaque payload are not AS2 objects and
are not read.

A blank value is left to the models, which report it as an omitted field
(MV-03-002).  An id is otherwise opaque (MV-05-002): only its form is read.
Every non-URI value is named in one refusal (EH-07-001), and the refusal
carries them as data (EH-07-003).
"""

from collections.abc import Mapping
from typing import Any

from vultron.primitives import is_blank_string, is_uri
from vultron.wire.as2.errors import NonUriReference, VultronParseNonUriError
from vultron.wire.as2.inline_class import CONTEXT_KEY
from vultron.wire.as2.unknown_keys import OPAQUE_PAYLOAD_KEYS

#: The ``id``, and every AS2 property whose range is an object or a link, in
#: each spelling the roots accept: the wire name and the field name
#: (CS-14-001).  ``preview`` is left out: the roots declare it as text.
REFERENCE_KEYS: frozenset[str] = frozenset(
    {
        "id",
        "id_",
        "actor",
        "object",
        "object_",
        "target",
        "origin",
        "instrument",
        "result",
        "context",
        "inReplyTo",
        "in_reply_to",
        "to",
        "cc",
        "bto",
        "bcc",
        "audience",
        "attributedTo",
        "attributed_to",
        "generator",
        "tag",
        "location",
        "attachment",
        "icon",
        "image",
        "url",
        "replies",
        "href",
    }
)

#: Keys whose values are not AS2 objects, so the walk does not enter them.
_UNEXAMINED_KEYS = OPAQUE_PAYLOAD_KEYS | {CONTEXT_KEY}


def non_uri_references(body: Mapping[str, Any]) -> tuple[NonUriReference, ...]:
    """Every id or reference in *body* that is a non-blank non-URI string.

    *body* is a declared body, one whose unknown keys are set aside; the
    walk reads it at every depth and does not change it.
    """
    found: list[NonUriReference] = []
    _walk_object(body, "", found)
    return tuple(found)


def refuse_non_uri_references(
    body: Mapping[str, Any], prefix: str = ""
) -> None:
    """Refuse *body* if any id or reference in it is not a URI (MV-05-001).

    Args:
        body: The declared body (MV-11-001) of an activity or a fetched
            object.
        prefix: Leading text naming the activity, as the parser gives it.

    Raises:
        VultronParseNonUriError: Naming every such field.
    """
    references = non_uri_references(body)
    if references:
        raise VultronParseNonUriError(references, prefix)


def _join(path: str, key: str) -> str:
    return f"{path}.{key}" if path else key


def _walk_object(
    value: Mapping[str, Any], path: str, found: list[NonUriReference]
) -> None:
    for key, item in value.items():
        if key in _UNEXAMINED_KEYS:
            continue
        where = _join(path, key)
        if key in REFERENCE_KEYS:
            _check_reference(item, where, found)
        _walk_value(item, where, found)


def _walk_value(
    value: object, path: str, found: list[NonUriReference]
) -> None:
    if isinstance(value, list):
        for index, item in enumerate(value):
            _walk_value(item, f"{path}[{index}]", found)
    elif isinstance(value, Mapping):
        _walk_object(value, path, found)


def _check_reference(
    value: object, path: str, found: list[NonUriReference]
) -> None:
    """Record *value*, or each string in it, that is not a URI."""
    if isinstance(value, list):
        for index, item in enumerate(value):
            _check_string(item, f"{path}[{index}]", found)
    else:
        _check_string(value, path, found)


def _check_string(
    value: object, path: str, found: list[NonUriReference]
) -> None:
    if (
        isinstance(value, str)
        and not is_blank_string(value)
        and not is_uri(value)
    ):
        found.append(NonUriReference(path=path, value=value))


__all__ = [
    "REFERENCE_KEYS",
    "non_uri_references",
    "refuse_non_uri_references",
]
