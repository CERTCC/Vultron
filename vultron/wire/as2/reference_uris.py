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
object inside a preview.  In each object it reads the ``id``, a Link's
``href`` and each AS2 property whose range is an object or a link
(:func:`reference_keys`, derived from the AS2 root classes' annotations,
ARCH-23-004).  A string value, or a string in a list value, must carry a URI
scheme, which :func:`vultron.primitives.is_uri` decides as ``UriString``
does.  A dict value is an inline object, so its own ``id`` is read where the
walk enters it.  The JSON-LD ``@context`` and an opaque payload are not AS2
objects and are not read.

AS2 spells the public collection's IRI three ways, and ``Public`` alone has
no scheme; it names that IRI all the same, so it is not refused here
(:data:`AS2_PUBLIC_ADDRESSES`).  The inbox refuses an activity addressed to
it, with a reason that names public addressing (IE-11-005).

A blank value is left to the models, which report it as an omitted field
(MV-03-002).  An id is otherwise opaque (MV-05-002): only its form is read.
Every non-URI value is named in one refusal (EH-07-001), and the refusal
carries them as data (EH-07-003).
"""

import types
from collections.abc import Mapping
from functools import cache
from typing import Any, TypeAliasType, Union, get_args, get_origin

from pydantic import BaseModel

from vultron.core.models._helpers import strip_annotated
from vultron.primitives import is_blank_string, is_uri
from vultron.wire.as2.errors import NonUriReference, VultronParseNonUriError
from vultron.wire.as2.unknown_keys import UNEXAMINED_KEYS, join_path
from vultron.wire.as2.vocab.base.links import as_Link
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_TransitiveActivity,
)
from vultron.wire.as2.vocab.base.objects.base import as_Object

#: The AS2 public collection, in each spelling AS2 allows: an audience, not
#: an actor.  ``Public`` is a spelling of the collection's IRI, not a string
#: with no scheme.
AS2_PUBLIC_ADDRESSES: frozenset[str] = frozenset(
    {"https://www.w3.org/ns/activitystreams#Public", "as:Public", "Public"}
)

#: The AS2 audience properties: who an activity is addressed or shown to.
#: ``to`` comes first, as the field a Vultron recipient is named in (OX-08-006).
AS2_AUDIENCE_FIELDS: tuple[str, ...] = ("to", "cc", "bto", "bcc", "audience")


def audience_entries(value: object) -> list[object]:
    """The entries of an audience property: none, one, or each of a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


#: The keys that name the object itself, in each spelling: an object's
#: ``id``, and a Link's ``href``.
_IDENTITY_KEYS = frozenset({"id", "id_", "href"})


def _leaves(annotation: object) -> list[object]:
    """The member types of *annotation*, through aliases, unions and lists."""
    annotation = strip_annotated(annotation)
    if isinstance(annotation, TypeAliasType):
        return _leaves(annotation.__value__)
    origin = get_origin(annotation)
    if isinstance(origin, TypeAliasType):
        return _leaves(origin.__value__)
    if origin is Union or isinstance(annotation, types.UnionType):
        return [leaf for arg in get_args(annotation) for leaf in _leaves(arg)]
    if origin in (list, set, frozenset, tuple):
        return [
            leaf
            for arg in get_args(annotation)
            if arg is not ...
            for leaf in _leaves(arg)
        ]
    return [annotation]


def _is_reference(annotation: object) -> bool:
    """Whether *annotation* is an AS2 "object or IRI" slot: it admits a model
    and a string."""
    leaves = _leaves(annotation)
    return any(strip_annotated(leaf) is str for leaf in leaves) and any(
        isinstance(leaf, type) and issubclass(leaf, BaseModel)
        for leaf in leaves
    )


@cache
def reference_keys() -> frozenset[str]:
    """The keys whose string values name another object, in each spelling.

    The ``id`` and ``href``, and every field of the AS2 root classes
    (``Object``, ``Activity`` and ``Link``) whose declared type admits both
    an object and an IRI string, by field name and by wire name
    (ARCH-23-004, CS-14-001).  ``preview`` is not one: the roots declare it
    as text.
    """
    keys = set(_IDENTITY_KEYS)
    for cls in (as_Object, as_TransitiveActivity, as_Link):
        for name, field in cls.model_fields.items():
            if _is_reference(field.annotation):
                keys.add(name)
                keys.update(
                    alias
                    for alias in (field.alias, field.validation_alias)
                    if isinstance(alias, str)
                )
    return frozenset(keys)


def non_uri_references(body: Mapping[str, Any]) -> tuple[NonUriReference, ...]:
    """Every id or reference in *body* that is a non-blank non-URI string.

    *body* is a declared body, one whose unknown keys are set aside; the
    walk reads it at every depth and does not change it.
    """
    found: list[NonUriReference] = []
    _walk_object(body, "", reference_keys(), found)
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


def _walk_object(
    value: Mapping[str, Any],
    path: str,
    keys: frozenset[str],
    found: list[NonUriReference],
) -> None:
    for key, item in value.items():
        if key in UNEXAMINED_KEYS:
            continue
        where = join_path(path, key)
        if key in keys:
            _check_reference(item, where, found)
        _walk_value(item, where, keys, found)


def _walk_value(
    value: object,
    path: str,
    keys: frozenset[str],
    found: list[NonUriReference],
) -> None:
    if isinstance(value, list):
        for index, item in enumerate(value):
            _walk_value(item, f"{path}[{index}]", keys, found)
    elif isinstance(value, Mapping):
        _walk_object(value, path, keys, found)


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
        and value not in AS2_PUBLIC_ADDRESSES
    ):
        found.append(NonUriReference(path=path, value=value))


__all__ = [
    "AS2_AUDIENCE_FIELDS",
    "AS2_PUBLIC_ADDRESSES",
    "audience_entries",
    "non_uri_references",
    "reference_keys",
    "refuse_non_uri_references",
]
