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
"""The range of a field's values, from its Python type (ADR-0238).

:class:`Range` collects what an annotation admits; :class:`Members` is
the result, which one field or several under one property contribute to,
and which becomes one range node.  The rules are listed in
:mod:`vultron.metadata.ontology.objects`.
"""

from __future__ import annotations

import datetime
import types
import typing
from collections.abc import Mapping, Sequence, Set as AbstractSet
from dataclasses import dataclass
from enum import Enum
from typing import Any, TypeAliasType, TypeVar

from pydantic import AwareDatetime, BaseModel
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS, XSD
from rdflib.term import Node

from vultron.core.models.dimensions import _ScalarDimension
from vultron.core.models.redacted import Redacted
from vultron.metadata.ontology.objects.classes import class_node
from vultron.metadata.wire_context.model_shape import (
    qualified_name,
    serializes_its_fields,
)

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


class Range:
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
        elif issubclass(annotation, BaseModel):
            self._add_model(annotation)
        else:
            self._refuse(annotation)

    def _add_model(self, model: type[BaseModel]) -> None:
        """Add a model: its class, or, when it serializes as one value
        (:func:`~vultron.metadata.wire_context.model_shape.serializes_its_fields`,
        the test the context walk applies), that value's range.  A state
        dimension writes its state's name (``_serialize_bare``); any other
        one-value model has no rule yet.
        """
        if serializes_its_fields(model):
            self.classes.add(class_node(model))
            return
        if not issubclass(model, _ScalarDimension):
            self._refuse(model)
        state = model.model_fields["state"].annotation
        if not (isinstance(state, type) and issubclass(state, Enum)):
            raise TypeError(
                f"{self.where}: the state of {qualified_name(model)}"
                " is not an enumeration"
            )
        self.add_values([member.name for member in state])

    def _refuse(self, annotation: object) -> typing.NoReturn:
        raise ValueError(
            f"{self.where}: the type {annotation!r} has no range rule;"
            " add one to vultron/metadata/ontology/objects/ranges.py"
        )

    def members(self, *, reference: bool, language: bool = False) -> Members:
        """The terms the collected values are members of.

        When *reference* is true a string is an IRI: it names a model the
        field may hold inline, else any resource.  The ``Redacted`` marker
        withholds a value and is never what an IRI names.  When *language*
        is true a string is a language-tagged one.
        """
        if self.anything:
            return Members(objects=frozenset({OWL.Thing}))
        objects = set(self.classes)
        datatypes = set(self.datatypes)
        if self.strings and not reference:
            datatypes.add(RDF.langString if language else XSD.string)
        if self.strings and reference and not objects - {class_node(Redacted)}:
            objects.add(OWL.Thing)
        if not objects and not datatypes and not self.values:
            raise ValueError(f"{self.where}: the field admits no value")
        return Members(
            frozenset(objects), frozenset(datatypes), tuple(self.values)
        )


@dataclass(frozen=True)
class Members:
    """The terms a field's values are members of: classes, datatypes, and
    the literal values of an enumeration, in their declared order."""

    objects: frozenset[URIRef] = frozenset()
    datatypes: frozenset[URIRef] = frozenset()
    values: tuple[str | int, ...] = ()

    def __or__(self, other: Members) -> Members:
        extra = tuple(v for v in other.values if v not in self.values)
        return Members(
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


__all__ = ["Members", "Range"]
