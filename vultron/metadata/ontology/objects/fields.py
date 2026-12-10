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
"""The property each field travels under, and its range on its class
(ADR-0238)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache

from pydantic import BaseModel
from pydantic.fields import FieldInfo
from rdflib import Graph, URIRef
from rdflib.namespace import RDF
from rdflib.term import Node

from vultron.core.models.base import PropertyValueKind
from vultron.core.models.base.context import ACTIVITY_STREAMS_NS
from vultron.metadata.ontology.objects.classes import (
    KEYWORDS,
    stated_fields,
)
from vultron.metadata.ontology.objects.ranges import Members, Range
from vultron.metadata.ontology.turtle import AS, VULTRON
from vultron.metadata.wire_context import sync
from vultron.metadata.wire_context.model_shape import qualified_name
from vultron.metadata.wire_context.pin import THIRD_PARTY_JSONLD_DIR, load_pin
from vultron.metadata.wire_context.term_definition import (
    ID_KEYWORD,
    TYPE_KEYWORD,
)


@dataclass(frozen=True)
class _AS2Term:
    """What the pinned AS2 context says of one term."""

    iri: URIRef
    reference: bool
    language: bool


@cache
def as2_terms() -> dict[str, _AS2Term]:
    """Each property term of the pinned AS2 context (VM-10-011), by name.

    Read from the pinned copy a receiver's JSON-LD reader would use, so a
    field's property is the IRI its wire name expands to (``nameMap`` is
    ``as:name``), and a term typed ``"@type": "@id"`` holds IRIs.
    """
    filename = load_pin().sources[ACTIVITY_STREAMS_NS]
    document = json.loads(
        (THIRD_PARTY_JSONLD_DIR / filename).read_text(encoding="utf-8")
    )
    terms: dict[str, _AS2Term] = {}
    for name, definition in document["@context"].items():
        expanded = (
            definition.get(ID_KEYWORD)
            if isinstance(definition, dict)
            else definition
        )
        if not isinstance(expanded, str) or not expanded.startswith("as:"):
            continue
        local = expanded.removeprefix("as:")
        if not local[:1].islower():
            continue
        options = definition if isinstance(definition, dict) else {}
        terms[name] = _AS2Term(
            iri=AS[local],
            reference=options.get(TYPE_KEYWORD) == ID_KEYWORD,
            language=options.get("@container") == "@language",
        )
    return terms


def _as2_term(where: str, wire: str) -> _AS2Term:
    if (term := as2_terms().get(wire)) is None:
        raise ValueError(
            f"{where}: {wire!r} is neither a Vultron property nor a property"
            " term of the AS2 context (VM-10-007)"
        )
    return term


def field_property(
    cls: type[BaseModel], name: str, info: sync.WireField
) -> URIRef:
    """The property field *name* of *cls* travels under.

    Raises:
        ValueError: When the field is neither a Vultron property nor an AS2
            context property term.
    """
    wire = sync.wire_name(name, info)
    if sync.field_declaration(cls, name, info) is not None:
        return VULTRON[wire]
    return _as2_term(f"{qualified_name(cls)}.{name}", wire).iri


def field_members(
    cls: type[BaseModel], name: str, info: sync.WireField
) -> Members:
    """The terms field *name* of *cls* holds members of.

    Whether a string is an IRI comes from the field's Vultron property
    declaration, or else from the AS2 context's term.

    Raises:
        ValueError: When the field's type has no range rule, naming the
            field.
        TypeError: When an enumeration's value is neither a string nor an
            integer, or a state dimension's state is not an enumeration.
    """
    where = f"{qualified_name(cls)}.{name}"
    declaration = sync.field_declaration(cls, name, info)
    language = False
    if declaration is not None:
        values = sync.value_kind(declaration)
        if values is PropertyValueKind.JSON:
            return Members(datatypes=frozenset({RDF.JSON}))
        reference = values is PropertyValueKind.IRI
    else:
        term = _as2_term(where, sync.wire_name(name, info))
        reference, language = term.reference, term.language
    annotation: object = (
        info.annotation if isinstance(info, FieldInfo) else info.return_type
    )
    collected = Range(where)
    collected.add(annotation)
    return collected.members(reference=reference, language=language)


def class_members(
    cls: type[BaseModel], *, vultron_only: bool = False
) -> dict[URIRef, Members]:
    """Each property the stated fields of *cls* travel under, with what
    its values on *cls* may be; with *vultron_only*, Vultron properties
    alone.

    Two fields that travel under one property, such as ``name`` and its
    language map ``nameMap`` (both ``as:name``), have one range: the union
    of what each holds, the inherited one included when only the other is
    narrowed.
    """
    stated = {
        field_property(cls, name, info)
        for name, info in stated_fields(cls)
        if not vultron_only
        or sync.field_declaration(cls, name, info) is not None
    }
    merged: dict[URIRef, Members] = {}
    for name, info in sync.serialized_fields(cls):
        if sync.wire_name(name, info) in KEYWORDS:
            continue
        if vultron_only and sync.field_declaration(cls, name, info) is None:
            continue
        prop = field_property(cls, name, info)
        if prop not in stated:
            continue
        found = field_members(cls, name, info)
        merged[prop] = merged[prop] | found if prop in merged else found
    return merged


def class_ranges(graph: Graph, cls: type[BaseModel]) -> dict[URIRef, Node]:
    """Each property the stated fields of *cls* travel under, with the
    range of its values on *cls* (:func:`class_members`)."""
    return {
        prop: members.node(graph)
        for prop, members in class_members(cls).items()
    }


__all__ = [
    "as2_terms",
    "class_members",
    "class_ranges",
    "field_members",
    "field_property",
]
