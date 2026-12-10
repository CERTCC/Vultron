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
"""The object layer: each core domain object and the fields it serializes.

The domain objects are the core models whose fields travel on the wire
(:func:`~vultron.metadata.wire_context.sync.wire_field_classes`, the walk
``docs/ns/context.jsonld`` is generated from) and that are Vultron's own:

- a model whose wire ``type`` is a Vultron term, such as the case, the
  report, the participant or the embargo event.  The wire-term layer
  declares its class, so this layer only states facts about it;
- a model with no ``type`` field, which travels nested in another, such
  as a ledger position or an embargo termination.  No other layer names
  it, so this layer declares it as an ``owl:Class`` named by its Python
  class name.

A core model whose ``type`` is an ActivityStreams term (an actor, an
attached document, a collection, a link) is the AS2 class, which this
layer does not restate.

Each field is stated as an ``owl:allValuesFrom`` restriction on its class:
the property, and the field's type as the range of its values on that
class.  The property is the Vultron property the field declares, which
the wire-term layer declares, or else the AS2 property of the field's wire
name, as the AS2 context names it (VM-10-007).  So the layer declares no
property, and states no global ``rdfs:range``: two classes may hold
different values under one property.  A container's range is the range of
its items, and an index map's the range of its values.

A model built on :class:`~vultron.core.models.base.core_object.CoreObject`
is an ``as:Object`` and has its AS2 fields; the layer states only the
fields the model adds, and those whose type it narrows.

A field's type becomes its range by these rules (:func:`field_range`):

- a model is its class: a Vultron class as above, an AS2 type's class, or
  ``as:Object`` for an abstract base; a preview's loose form is the class
  of its full form (ADR-0217);
- a state dimension, which serializes as its state's name, is the set of
  its state names;
- an enumeration or a ``Literal`` is the set of its values;
- ``str``, ``int``, ``bool``, ``float`` and the time types are their XSD
  datatypes;
- a string that is an IRI (a Vultron property whose values are IRIs, or a
  field that narrows an AS2 field that may hold an object) is a reference:
  ``rdfs:Resource``, or nothing beside a model the same field may hold
  inline, since an IRI then names that model;
- a Vultron property kept as a JSON literal is ``rdf:JSON``;
- ``Any``, an open slot kept as received, is ``rdfs:Resource``.

A type no rule covers is refused, not left out: a new kind of field gets a
rule here, so the layer never drops a field without saying so.
"""

from __future__ import annotations

import datetime
import inspect
import json
import types
import typing
from collections.abc import Iterator, Mapping, Sequence, Set as AbstractSet
from dataclasses import dataclass
from enum import Enum
from functools import cache
from typing import Any, TypeAliasType, TypeVar

from pydantic import AwareDatetime, BaseModel
from pydantic.fields import FieldInfo
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS, XSD
from rdflib.term import Node

from vultron.core.models.base import PropertyValueKind
from vultron.core.models.base.context import ACTIVITY_STREAMS_NS
from vultron.core.models.base.core_object import CoreObject
from vultron.core.models.dimensions import _ScalarDimension
from vultron.core.models.redacted import Redacted
from vultron.metadata.ontology.layer import GeneratedLayer
from vultron.metadata.ontology.turtle import AS, VULTRON, new_graph
from vultron.metadata.wire_context import sync
from vultron.metadata.wire_context.pin import THIRD_PARTY_JSONLD_DIR, load_pin
from vultron.wire.as2.vocab.base.registry import declared_wire_type

#: Wire names that are JSON-LD keywords, not properties: the AS2 context
#: maps ``id`` and ``type`` to ``@id`` and ``@type``.
_KEYWORDS = frozenset({"id", "type"})

#: The XSD datatype of each scalar Python type a field may hold.
_DATATYPES: dict[object, URIRef] = {
    str: XSD.string,
    bool: XSD.boolean,
    int: XSD.integer,
    float: XSD.double,
    datetime.datetime: XSD.dateTime,
    AwareDatetime: XSD.dateTime,
    datetime.date: XSD.date,
    datetime.timedelta: XSD.duration,
}

#: The origins of the container types whose items a field holds.
_ITEM_CONTAINERS: tuple[type, ...] = (
    list,
    set,
    frozenset,
    tuple,
    Sequence,
    AbstractSet,
)

#: The origins of the map types whose values a field holds.
_MAP_CONTAINERS: tuple[type, ...] = (dict, Mapping)


def _qualified(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"


def _full_form(cls: type[BaseModel]) -> type[BaseModel]:
    """The class a preview's loose form stands for, else *cls* (ADR-0217)."""
    return getattr(cls, "full_form", None) or cls


def _is_untyped(cls: type[BaseModel]) -> bool:
    """Whether *cls* is a nested value with no ``type`` of its own."""
    return all(
        sync.wire_name(name, info) != "type"
        for name, info in sync.serialized_fields(cls)
    )


def class_node(cls: type[BaseModel]) -> URIRef:
    """The ontology class of model *cls*.

    A wire ``type`` is a Vultron class when ``context.jsonld`` declares it,
    and otherwise the AS2 class, as a receiver resolves it.
    """
    cls = _full_form(cls)
    value = declared_wire_type(cls)
    if value is not None:
        if value in sync.vultron_context_terms():
            return VULTRON[value]
        return AS[value]
    if cls.__module__.startswith(sync.CORE_MODELS_PACKAGE) and _is_untyped(
        cls
    ):
        return VULTRON[cls.__name__]
    return AS.Object


def domain_object_classes() -> dict[URIRef, type[BaseModel]]:
    """Each domain object's ontology class, mapped to its model.

    Raises:
        ValueError: When two untyped models share a class name, so would
            share one class; every such pair is named (EH-07-001).
    """
    found: dict[URIRef, list[type[BaseModel]]] = {}
    for cls in sync.wire_field_classes():
        if not cls.__module__.startswith(sync.CORE_MODELS_PACKAGE):
            continue
        node = class_node(cls)
        if node.startswith(str(VULTRON)):
            found.setdefault(node, []).append(cls)
    if shared := {n: c for n, c in found.items() if len(c) > 1}:
        listed = "; ".join(
            f"{node} by {', '.join(map(_qualified, classes))}"
            for node, classes in sorted(shared.items())
        )
        raise ValueError(
            f"two core models would be one ontology class: {listed}."
            " Rename one, or give it a wire type."
        )
    return {node: classes[0] for node, classes in sorted(found.items())}


def stated_fields(
    cls: type[BaseModel],
) -> Iterator[tuple[str, sync.WireField]]:
    """The fields of *cls* the layer states, by Python name.

    Every serialized field but ``id`` and ``type``, less the AS2 fields a
    :class:`CoreObject` subclass inherits unchanged.
    """
    inherited = CoreObject.model_fields if issubclass(cls, CoreObject) else {}
    for name, info in sync.serialized_fields(cls):
        if sync.wire_name(name, info) in _KEYWORDS:
            continue
        parent = inherited.get(name)
        if (
            parent is not None
            and isinstance(info, FieldInfo)
            and info.annotation == parent.annotation
        ):
            continue
        yield name, info


def _parts(annotation: object) -> tuple[object, ...] | None:
    """The types *annotation* is made of, or ``None`` for a leaf type.

    A type alias is its value; a generic alias such as ``Redactable[T]`` is
    its arguments and its value, whose type variable adds nothing but whose
    marker does; ``Annotated`` is its type; a union its members; a
    container its items; and a map its values.
    """
    origin = typing.get_origin(annotation)
    arguments = typing.get_args(annotation)
    if isinstance(annotation, TypeAliasType):
        return (annotation.__value__,)
    if isinstance(origin, TypeAliasType):
        return (*arguments, origin.__value__)
    if origin is typing.Annotated:
        return arguments[:1]
    if origin in (typing.Union, types.UnionType):
        return arguments
    if isinstance(origin, type) and issubclass(origin, _MAP_CONTAINERS):
        return arguments[1:2]
    if isinstance(origin, type) and issubclass(origin, _ITEM_CONTAINERS):
        return tuple(a for a in arguments if a is not Ellipsis)
    return None


class _Range:
    """What one field's values may be, collected from its annotation."""

    def __init__(self, where: str) -> None:
        self.where = where
        self.classes: set[URIRef] = set()
        self.datatypes: set[URIRef] = set()
        self.values: list[str | int] = []
        self.strings = False
        self.anything = False

    def add_values(self, values: Sequence[object]) -> None:
        for member in values:
            value = member.value if isinstance(member, Enum) else member
            if not isinstance(value, (str, int)):
                raise TypeError(
                    f"{self.where}: the value {value!r} is neither a string"
                    " nor an integer, so has no literal form"
                )
            if value not in self.values:
                self.values.append(value)

    def add(self, annotation: object) -> None:
        """Add what *annotation* admits."""
        if annotation is None or annotation is type(None):
            return
        if isinstance(annotation, TypeVar):
            return
        if annotation is Any:
            # An open slot kept as received, such as a report's non-file
            # attachment: any resource.
            self.anything = True
            return
        if typing.get_origin(annotation) is typing.Literal:
            self.add_values(typing.get_args(annotation))
            return
        parts = _parts(annotation)
        if parts is None:
            self._add_leaf(annotation)
            return
        for part in parts:
            self.add(part)

    def _add_leaf(self, annotation: object) -> None:
        """Add a type that holds no other type: a scalar, an enumeration, a
        state dimension or a model."""
        if annotation is str:
            self.strings = True
        elif annotation in _DATATYPES:
            self.datatypes.add(_DATATYPES[annotation])
        elif not isinstance(annotation, type):
            self._refuse(annotation)
        elif issubclass(annotation, Enum):
            self.add_values(list(annotation))
        elif issubclass(annotation, _ScalarDimension):
            # Serializes as its state's name (``_serialize_bare``).
            state = annotation.model_fields["state"].annotation
            if not (isinstance(state, type) and issubclass(state, Enum)):
                raise TypeError(
                    f"{self.where}: the state of {_qualified(annotation)}"
                    " is not an enumeration"
                )
            self.add_values([member.name for member in state])
        elif issubclass(annotation, BaseModel):
            self.classes.add(class_node(annotation))
        else:
            self._refuse(annotation)

    def _refuse(self, annotation: object) -> typing.NoReturn:
        raise ValueError(
            f"{self.where}: the type {annotation!r} has no range rule;"
            " add one to vultron/metadata/ontology/objects.py"
        )

    def members(self, *, reference: bool, language: bool = False) -> _Members:
        """The terms the collected values are members of.

        When *reference* is true a string is an IRI: it names a model the
        field may hold inline, else any resource.  The ``Redacted`` marker
        withholds a value and is never what an IRI names.  When *language*
        is true a string is a language-tagged one.
        """
        if self.anything:
            return _Members(objects=frozenset({RDFS.Resource}))
        objects = set(self.classes)
        datatypes = set(self.datatypes)
        if self.strings and not reference:
            datatypes.add(RDF.langString if language else XSD.string)
        if self.strings and reference and not objects - {class_node(Redacted)}:
            objects.add(RDFS.Resource)
        if not objects and not datatypes and not self.values:
            raise ValueError(f"{self.where}: the field admits no value")
        return _Members(
            frozenset(objects), frozenset(datatypes), tuple(self.values)
        )


@dataclass(frozen=True)
class _Members:
    """The terms a field's values are members of: classes, datatypes, and
    the literal values of an enumeration, in their declared order."""

    objects: frozenset[URIRef] = frozenset()
    datatypes: frozenset[URIRef] = frozenset()
    values: tuple[str | int, ...] = ()

    def __or__(self, other: _Members) -> _Members:
        extra = tuple(v for v in other.values if v not in self.values)
        return _Members(
            self.objects | other.objects,
            self.datatypes | other.datatypes,
            self.values + extra,
        )

    def node(self, graph: Graph) -> Node:
        """One term, or the union of them all, added to *graph*.

        An enumeration is one datatype of exactly its values.  Objects
        alone are an ``owl:Class`` and literals alone an ``rdfs:Datatype``.
        A union of both, such as a preview's string or its ``Redacted``
        marker, is left untyped: OWL 2 DL has no class of both kinds.
        """
        members: list[Node] = [*sorted(self.objects), *sorted(self.datatypes)]
        if self.values:
            members.append(_one_of(graph, self.values))
        if len(members) == 1:
            return members[0]
        union = BNode()
        if not self.datatypes and not self.values:
            graph.add((union, RDF.type, OWL.Class))
        elif not self.objects:
            graph.add((union, RDF.type, RDFS.Datatype))
        graph.add((union, OWL.unionOf, _list(graph, members)))
        return union


def _list(graph: Graph, members: Sequence[Node]) -> BNode:
    head = BNode()
    Collection(graph, head, list(members))
    return head


def _one_of(graph: Graph, values: Sequence[str | int]) -> BNode:
    """A datatype of exactly *values*, in their declared order."""
    node = BNode()
    graph.add((node, RDF.type, RDFS.Datatype))
    graph.add(
        (node, OWL.oneOf, _list(graph, [Literal(value) for value in values]))
    )
    return node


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
            definition.get("@id")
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
            reference=options.get("@type") == "@id",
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
    return _as2_term(f"{_qualified(cls)}.{name}", wire).iri


def field_members(
    cls: type[BaseModel], name: str, info: sync.WireField
) -> _Members:
    """The terms field *name* of *cls* holds members of.

    Whether a string is an IRI comes from the field's Vultron property
    declaration, or else from the AS2 context's term.

    Raises:
        ValueError: When the field's type has no range rule, naming the
            field.
    """
    where = f"{_qualified(cls)}.{name}"
    declaration = sync.field_declaration(cls, name, info)
    language = False
    if declaration is not None:
        values = sync.value_kind(declaration)
        if values is PropertyValueKind.JSON:
            return _Members(datatypes=frozenset({RDF.JSON}))
        reference = values is PropertyValueKind.IRI
    else:
        term = _as2_term(where, sync.wire_name(name, info))
        reference, language = term.reference, term.language
    annotation: Any = (
        info.annotation if isinstance(info, FieldInfo) else info.return_type
    )
    collected = _Range(where)
    collected.add(annotation)
    return collected.members(reference=reference, language=language)


def class_ranges(graph: Graph, cls: type[BaseModel]) -> dict[URIRef, Node]:
    """Each property the stated fields of *cls* travel under, with the
    range of its values on *cls*.

    Two fields that travel under one property, such as ``name`` and its
    language map ``nameMap`` (both ``as:name``), have one range: the union
    of what each holds.
    """
    merged: dict[URIRef, _Members] = {}
    for name, info in stated_fields(cls):
        prop = field_property(cls, name, info)
        found = field_members(cls, name, info)
        merged[prop] = merged[prop] | found if prop in merged else found
    return {prop: members.node(graph) for prop, members in merged.items()}


def _first_paragraph(cls: type) -> str | None:
    """The first paragraph of *cls*'s own docstring, on one line."""
    doc = cls.__dict__.get("__doc__")
    if not doc:
        return None
    paragraph = inspect.cleandoc(doc).split("\n\n")[0]
    return " ".join(paragraph.split())


def build_object_graph() -> Graph:
    """The object layer's triples.

    Raises:
        ValueError: When a field's type has no range rule, or two models
            would be one class.
    """
    graph = new_graph()
    for node, cls in domain_object_classes().items():
        if _is_untyped(cls):
            graph.add((node, RDF.type, OWL.Class))
            graph.add((node, RDFS.label, Literal(cls.__name__)))
        if comment := _first_paragraph(cls):
            graph.add((node, RDFS.comment, Literal(comment)))
        if issubclass(cls, CoreObject):
            graph.add((node, RDFS.subClassOf, AS.Object))
        for prop, values in class_ranges(graph, cls).items():
            restriction = BNode()
            graph.add((restriction, RDF.type, OWL.Restriction))
            graph.add((restriction, OWL.onProperty, prop))
            graph.add((restriction, OWL.allValuesFrom, values))
            graph.add((node, RDFS.subClassOf, restriction))
    return graph


LAYER = GeneratedLayer(
    name="objects",
    title="Vultron domain objects",
    description=(
        "Each core domain object as a class, and each field it serializes"
        " as a restriction on that class: the property the field travels"
        " under, and the field's type as the range of its values."
    ),
    sources=(
        "vultron/core/models/ (the core models whose fields travel on the"
        " wire)",
        "vultron/metadata/wire_context/sync.py (the walk and the Vultron"
        " property declarations docs/ns/context.jsonld is generated from)",
    ),
    build=build_object_graph,
)

__all__ = [
    "LAYER",
    "as2_terms",
    "build_object_graph",
    "class_node",
    "class_ranges",
    "domain_object_classes",
    "field_members",
    "field_property",
    "stated_fields",
]
