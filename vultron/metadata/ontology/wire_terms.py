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
"""The wire-term layer: every term ``docs/ns/context.jsonld`` declares.

One ``owl:Class`` per Vultron type term and one property per Vultron
property term, read from the declarations the context document is
generated from (:mod:`vultron.metadata.wire_context.sync`), so the layer
and the context cannot declare different terms (ADR-0238).  A type that
refines an AS2 type is its ``rdfs:subClassOf``, as the context's
``@graph`` states (ADR-0196).

A property's OWL kind follows the kind of value it holds
(:func:`~vultron.metadata.wire_context.sync.value_kind`): an IRI value is an
``owl:ObjectProperty``, a JSON literal an ``owl:DatatypeProperty`` whose
range is ``rdf:JSON``, and a plain value, which may be a literal or a nested
object, an ``rdf:Property`` and no more.
"""

from __future__ import annotations

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from vultron.core.models.base import (
    PropertyValueKind,
    VultronPropertyDeclaration,
)
from vultron.metadata.ontology.layer import GeneratedLayer
from vultron.metadata.ontology.turtle import AS, VULTRON, new_graph
from vultron.metadata.wire_context import sync


def _property_types(
    declaration: VultronPropertyDeclaration,
) -> tuple[URIRef, ...]:
    """The ``rdf:type`` values of a property, by the kind of value it holds."""
    values = sync.value_kind(declaration)
    if values is PropertyValueKind.IRI:
        return (RDF.Property, OWL.ObjectProperty)
    if values is PropertyValueKind.JSON:
        return (RDF.Property, OWL.DatatypeProperty)
    return (RDF.Property,)


def build_wire_term_graph() -> Graph:
    """The wire-term layer's triples.

    Raises:
        ValueError: When a property term shares a name with a type term,
            which the context document refuses too (VM-10-012).
    """
    type_terms = sync.vultron_context_terms()
    declarations = sync.vultron_property_declarations()
    if clashes := sorted(set(type_terms) & set(declarations)):
        raise ValueError(
            f"Vultron property terms {clashes} share a name with a type term;"
            " one name has one term (VM-10-012), so rename the property."
        )
    graph = new_graph()
    for term in type_terms:
        graph.add((VULTRON[term], RDF.type, OWL.Class))
        graph.add((VULTRON[term], RDFS.label, Literal(term)))
    for term, parent in sync.vultron_subtype_statements().items():
        graph.add((VULTRON[term], RDFS.subClassOf, AS[parent]))
    for term, declaration in declarations.items():
        iri = VULTRON[term]
        for kind in _property_types(declaration):
            graph.add((iri, RDF.type, kind))
        graph.add((iri, RDFS.label, Literal(term)))
        graph.add((iri, RDFS.comment, Literal(declaration.definition)))
        if sync.value_kind(declaration) is PropertyValueKind.JSON:
            graph.add((iri, RDFS.range, RDF.JSON))
    return graph


LAYER = GeneratedLayer(
    name="wire-terms",
    title="Vultron wire terms",
    description=(
        "Every Vultron type and property term the JSON-LD context"
        " docs/ns/context.jsonld declares, and nothing else."
    ),
    sources=(
        "vultron/metadata/wire_context/sync.py (the declarations"
        " docs/ns/context.jsonld is generated from)",
    ),
    build=build_wire_term_graph,
)

__all__ = ["LAYER", "build_wire_term_graph"]
