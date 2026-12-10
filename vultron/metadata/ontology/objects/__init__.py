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
layer does not restate, and whose AS2 fields the AS2 vocabulary states.
A Vultron property such a model adds, such as an actor's
``embargoPolicy``, is stated as a restriction on that AS2 class: it
constrains only the Vultron property, and no other layer gives it a
range.  A field such a model holds under another vocabulary (an actor's
``assertionMethod``, a ``Multikey``'s) is that vocabulary's to state.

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

A field's type becomes its range by these rules
(:mod:`~vultron.metadata.ontology.objects.ranges`):

- a model is its class: a Vultron class as above, an AS2 type's class, or
  ``as:Object`` for an abstract base; a preview's loose form is the class
  of its full form (ADR-0217);
- a state dimension, which serializes as its state's name, is the set of
  its state names;
- an enumeration or a ``Literal`` is the set of its values;
- ``str``, ``int``, ``bool``, ``float`` and the time types are their XSD
  datatypes;
- a string that is an IRI (a Vultron property whose values are IRIs, or
  an AS2 term the pinned AS2 context types ``"@type": "@id"``) is a
  reference: ``owl:Thing``, or nothing beside a model the same field may
  hold inline, since an IRI then names that model;
- a Vultron property kept as a JSON literal is ``rdf:JSON``;
- ``Any``, an open slot kept as received, is ``owl:Thing``.

Most of the file is OWL 2 DL.  The exception is a field that holds either
an object or a literal, as a preview's field holds its value or the
``Redacted`` marker (ADR-0217): no OWL 2 DL range states both, so that
union is written untyped, which an OWL 2 Full or RDF Schema reader takes as
it is and an OWL 2 DL tool reports.

A type no rule covers is refused, not left out: a new kind of field gets a
rule here, so the layer never drops a field without saying so.
"""

from __future__ import annotations

import inspect

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS
from rdflib.term import Node

from vultron.core.models.base.core_object import CoreObject
from vultron.metadata.ontology.layer import GeneratedLayer
from vultron.metadata.ontology.objects.classes import (
    as2_typed_core_models,
    class_node,
    domain_object_classes,
    is_untyped,
    stated_fields,
)
from vultron.metadata.ontology.objects.fields import (
    as2_terms,
    class_members,
    class_ranges,
    field_members,
    field_property,
)
from vultron.metadata.ontology.objects.ranges import Members
from vultron.metadata.ontology.turtle import AS, new_graph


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
        TypeError: When an enumeration's value is neither a string nor an
            integer, or a state dimension's state is not an enumeration.
    """
    graph = new_graph()
    for node, cls in domain_object_classes().items():
        if is_untyped(cls):
            graph.add((node, RDF.type, OWL.Class))
            graph.add((node, RDFS.label, Literal(cls.__name__)))
        if comment := _first_paragraph(cls):
            graph.add((node, RDFS.comment, Literal(comment)))
        if issubclass(cls, CoreObject):
            graph.add((node, RDFS.subClassOf, AS.Object))
        for prop, values in class_ranges(graph, cls).items():
            _restrict(graph, node, prop, values)
    for node, models in as2_typed_core_models().items():
        merged: dict[URIRef, Members] = {}
        for model in models:
            for prop, found in class_members(model, vultron_only=True).items():
                merged[prop] = (
                    merged[prop] | found if prop in merged else found
                )
        for prop, members in merged.items():
            _restrict(graph, node, prop, members.node(graph))
    return graph


def _restrict(graph: Graph, node: Node, prop: URIRef, values: Node) -> None:
    """State that every value of *prop* on *node* is in *values*."""
    restriction = BNode()
    graph.add((restriction, RDF.type, OWL.Restriction))
    graph.add((restriction, OWL.onProperty, prop))
    graph.add((restriction, OWL.allValuesFrom, values))
    graph.add((node, RDFS.subClassOf, restriction))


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
    "as2_typed_core_models",
    "class_members",
    "build_object_graph",
    "class_node",
    "class_ranges",
    "domain_object_classes",
    "field_members",
    "field_property",
    "stated_fields",
]
