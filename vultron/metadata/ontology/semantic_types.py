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
"""The semantic-type layer: each semantic type and the pattern that carries it.

One individual of ``vultron:SemanticType`` per ``SEMANTIC_REGISTRY`` entry,
named by its ``MessageSemantics`` value, the label a case ledger entry's
``semanticType`` carries.  Each links by ``vultron:pattern`` to the
ActivityStreams activity pattern the receiver matches it by
(``vultron/wire/as2/extractor/``): the activity type, and the type, or
nested pattern, the pattern requires of each of the activity's object,
target, origin, context and ``to``, with the form and the status it
requires of the object (SE-01-009, ADR-0199).  The two dispatcher
fallbacks, which route an activity the registry does not recognize, have
no pattern and are also ``vultron:DispatcherFallback``s (MSM-06-002).

A pattern subclass that matches on more than these fields must say how
the layer states it (:data:`_EXTRA_CONSTRAINTS`); an unknown subclass is
refused, not written as if it were a plain pattern.  A pattern's
``strict`` flag is left out: it tells how a bare URI in ``target`` or
``origin`` matches, not what the activity is.

A type a pattern names is the Vultron wire term when ``context.jsonld``
declares one (:func:`~vultron.metadata.wire_context.sync.vultron_context_terms`),
and otherwise an ActivityStreams term.  The generic ``Actor`` names no AS2
class, so it is written as the union of the AS2 actor types.
"""

from __future__ import annotations

from collections.abc import Callable

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS
from rdflib.term import Node

from vultron import semantic_registry
from vultron.core.models.events.base import MessageSemantics
from vultron.enums.object_types import VultronActorType
from vultron.metadata.ontology.layer import (
    GeneratedLayer,
    declare_individual,
    declare_property,
    declare_term,
)
from vultron.metadata.ontology.turtle import AS, VULTRON, new_graph
from vultron.metadata.wire_context import sync
from vultron.semantic_registry._entry import DISPATCHER_FALLBACKS
from vultron.wire.as2.enums import (
    as_IntransitiveActivityType as IAtype,
    as_ObjectType as AOtype,
    as_TransitiveActivityType as TAtype,
)
from vultron.wire.as2.extractor._pattern import (
    ActivityPattern,
    InlineActivityObjectPattern,
    LedgerPositionReadPattern,
)

#: The classes this layer declares, with their comments.
_CLASSES: dict[str, str] = {
    "SemanticType": (
        "A kind of Vultron message, as the receiver's semantic registry"
        " recognizes it from the activity's pattern."
    ),
    "DispatcherFallback": (
        "A reserved semantic type for an activity the registry does not"
        " recognize. It is not a protocol message and has no pattern."
    ),
    "ActivityPattern": (
        "The shape of the ActivityStreams activity that carries a semantic"
        " type: its activity type and what it requires of each field."
    ),
}

#: The activity fields a pattern constrains, by the wire name of the field
#: and the ``ActivityPattern`` attribute that holds the constraint.
_SLOTS: dict[str, str] = {
    "object": "object_",
    "target": "target_",
    "origin": "origin_",
    "context": "context_",
    "to": "to_",
}

#: The properties this layer declares: ``(OWL kind, comment)`` by name.
_PROPERTIES: dict[str, tuple[URIRef, str]] = {
    "pattern": (
        OWL.ObjectProperty,
        "The activity pattern that carries a semantic type.",
    ),
    "activityType": (
        OWL.ObjectProperty,
        "The ActivityStreams activity type a pattern requires.",
    ),
    **{
        f"{slot}Type": (
            OWL.ObjectProperty,
            f"The type a pattern requires of the activity's {slot}.",
        )
        for slot in _SLOTS
    },
    **{
        f"{slot}Pattern": (
            OWL.ObjectProperty,
            f"The pattern of the activity a pattern requires as the"
            f" activity's {slot}.",
        )
        for slot in _SLOTS
    },
    "objectForm": (
        OWL.DatatypeProperty,
        "The form a pattern requires of the activity's object: a"
        " previewed reference or a whole object (SE-01-009).",
    ),
    "objectStatus": (
        OWL.DatatypeProperty,
        "The status a pattern requires the activity's object to set"
        " (ADR-0199).",
    ),
    "excludesObject": (
        OWL.ObjectProperty,
        "A pattern of an inline activity object that a more specific"
        " semantic type owns, so this pattern does not match it.",
    ),
    "requiresProperty": (
        OWL.ObjectProperty,
        "A wire property the activity must carry for the pattern to match.",
    ),
    "objectExcludesProperty": (
        OWL.ObjectProperty,
        "A property the activity's object must not carry for the pattern"
        " to match.",
    ),
}

#: Every type value a pattern may name that is an ActivityStreams term.
_AS2_VALUES: frozenset[str] = frozenset(
    {str(value) for value in (*AOtype, *TAtype, *IAtype, *VultronActorType)}
)


class _PatternWriter:
    """Writes activity patterns into one graph, as blank nodes.

    The type-term sets are read once, when the writer is made, not once
    per type a pattern names.
    """

    def __init__(self, graph: Graph) -> None:
        self.graph = graph
        self._vultron_terms = set(sync.vultron_context_terms())
        self._as2_terms = _AS2_VALUES | sync.as2_term_values()

    def type_node(self, value: str) -> Node:
        """The term for a type *value* a pattern names.

        Raises:
            ValueError: When *value* is neither a Vultron wire term nor an
                ActivityStreams term.
        """
        if value in self._vultron_terms:
            return VULTRON[value]
        if value == AOtype.ACTOR:
            return self._actor_union()
        if value in self._as2_terms:
            return AS[value]
        raise ValueError(
            f"a pattern names the type {value!r}, which is neither a Vultron"
            " term docs/ns/context.jsonld declares nor an ActivityStreams"
            " term"
        )

    def _actor_union(self) -> BNode:
        """The class of every AS2 actor type, which ``Actor`` means."""
        union, members = BNode(), BNode()
        Collection(
            self.graph,
            members,
            [AS[str(kind)] for kind in sorted(VultronActorType, key=str)],
        )
        self.graph.add((union, RDF.type, OWL.Class))
        self.graph.add((union, OWL.unionOf, members))
        return union

    def pattern_node(self, pattern: ActivityPattern) -> BNode:
        """Add *pattern*, and any pattern nested in it, as blank nodes.

        Raises:
            TypeError: When *pattern* is of an ``ActivityPattern`` subclass
                :data:`_EXTRA_CONSTRAINTS` does not cover.
        """
        extra = _EXTRA_CONSTRAINTS.get(type(pattern))
        if extra is None:
            raise TypeError(
                f"{type(pattern).__qualname__} is an ActivityPattern subclass"
                " the semantic-type layer cannot state; add how it matches"
                " to _EXTRA_CONSTRAINTS in"
                " vultron/metadata/ontology/semantic_types.py"
            )
        graph = self.graph
        node = BNode()
        graph.add((node, RDF.type, VULTRON.ActivityPattern))
        graph.add(
            (node, VULTRON.activityType, self.type_node(pattern.activity_))
        )
        for slot, attribute in _SLOTS.items():
            value = getattr(pattern, attribute)
            if isinstance(value, ActivityPattern):
                nested = self.pattern_node(value)
                graph.add((node, VULTRON[f"{slot}Pattern"], nested))
            elif value is not None:
                term = self.type_node(str(value))
                graph.add((node, VULTRON[f"{slot}Type"], term))
        if pattern.object_form is not None:
            form = Literal(str(pattern.object_form))
            graph.add((node, VULTRON.objectForm, form))
        if pattern.object_status is not None:
            status = Literal(str(pattern.object_status))
            graph.add((node, VULTRON.objectStatus, status))
        extra(self, node, pattern)
        return node


def _no_extra_constraint(
    writer: _PatternWriter, node: BNode, pattern: ActivityPattern
) -> None:
    """A plain pattern matches on its fields alone."""


def _ledger_position_constraint(
    writer: _PatternWriter, node: BNode, pattern: ActivityPattern
) -> None:
    """A ``Read`` of a case's ledger is a position statement only when it
    carries a ``ledgerPosition`` (SYNC-17-001), and its ledger lists no
    ``items``: the ledger is named by its identity alone (ADR-0204)."""
    writer.graph.add((node, VULTRON.requiresProperty, VULTRON.ledgerPosition))
    writer.graph.add((node, VULTRON.objectExcludesProperty, AS["items"]))


def _excluded_objects_constraint(
    writer: _PatternWriter, node: BNode, pattern: ActivityPattern
) -> None:
    """An inline-activity pattern leaves out the activities a more specific
    entry owns (SE-08-001)."""
    assert isinstance(pattern, InlineActivityObjectPattern)  # for pyright
    for excluded in pattern.excluded_objects:
        writer.graph.add(
            (node, VULTRON.excludesObject, writer.pattern_node(excluded))
        )


#: How the layer states what a pattern subclass matches beyond the base
#: fields.  A subclass missing here is refused (``pattern_node``).
_EXTRA_CONSTRAINTS: dict[
    type[ActivityPattern],
    Callable[[_PatternWriter, BNode, ActivityPattern], None],
] = {
    ActivityPattern: _no_extra_constraint,
    InlineActivityObjectPattern: _excluded_objects_constraint,
    LedgerPositionReadPattern: _ledger_position_constraint,
}


def _declare_vocabulary(graph: Graph) -> None:
    """The classes and properties the layer's statements use."""
    for name, comment in _CLASSES.items():
        declare_term(graph, name, OWL.Class, comment)
    graph.add(
        (VULTRON.DispatcherFallback, RDFS.subClassOf, VULTRON.SemanticType)
    )
    for name, (kind, comment) in _PROPERTIES.items():
        if name != "pattern":
            declare_term(graph, name, kind, comment)
    declare_property(
        graph,
        "pattern",
        *_PROPERTIES["pattern"],
        domain="SemanticType",
        range_="ActivityPattern",
    )


def semantic_type_iri(semantics: MessageSemantics) -> URIRef:
    """The term of *semantics*: ``vultron:<value>``, such as
    ``vultron:create_report``."""
    return VULTRON[str(semantics.value)]


def build_semantic_type_graph() -> Graph:
    """The semantic-type layer's triples, one semantic type per registry entry.

    Reads ``vultron.semantic_registry.SEMANTIC_REGISTRY`` when called, so
    an entry added to the registry is in the layer with no change here.

    Raises:
        ValueError: When an entry outside the dispatcher fallbacks has no
            pattern, or a pattern names a type that is no term.
        TypeError: When a pattern is of a subclass the layer cannot state.
    """
    graph = new_graph()
    _declare_vocabulary(graph)
    writer = _PatternWriter(graph)
    for entry in semantic_registry.SEMANTIC_REGISTRY:
        semantic_type = semantic_type_iri(entry.semantics)
        declare_individual(
            graph, semantic_type, "SemanticType", entry.semantics.name
        )
        if entry.semantics in DISPATCHER_FALLBACKS:
            graph.add((semantic_type, RDF.type, VULTRON.DispatcherFallback))
        if entry.pattern is None:
            if entry.semantics not in DISPATCHER_FALLBACKS:
                raise ValueError(
                    f"{entry.semantics.name} has no pattern, and only a"
                    " dispatcher fallback may have none"
                )
            continue
        if entry.pattern.description:
            graph.add(
                (
                    semantic_type,
                    RDFS.comment,
                    Literal(" ".join(entry.pattern.description.split())),
                )
            )
        pattern = writer.pattern_node(entry.pattern)
        graph.add((semantic_type, VULTRON.pattern, pattern))
    return graph


LAYER = GeneratedLayer(
    name="semantic-types",
    title="Vultron semantic types",
    description=(
        "Each semantic type the semantic registry recognizes, with the"
        " ActivityStreams activity pattern that carries it."
    ),
    sources=(
        "vultron/semantic_registry/ (SEMANTIC_REGISTRY)",
        "vultron/wire/as2/extractor/ (the activity patterns)",
    ),
    build=build_semantic_type_graph,
)

__all__ = ["LAYER", "build_semantic_type_graph", "semantic_type_iri"]
