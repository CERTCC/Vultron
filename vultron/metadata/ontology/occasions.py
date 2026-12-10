"""The ontology's occasion layer, generated from the semantic registry.

One individual of ``vultron:Occasion`` per occasion an entry of
``SEMANTIC_REGISTRY`` declares (MSM-08), named by the occasion's anchor,
which is unique across the registry (MSM-08-004), and labelled with the
name of its section (:func:`occasion_label`)::

    vultron:occasion-<anchor>

Each occasion links by ``vultron:occasionOf`` to the semantic type whose
wire activity it conveys.  An occasion that serves a formal message's
purpose on a different axis (MSM-05, MSM-08-028) is also
``vultron:evolvedMechanism true``.  The formal message an occasion carries
is a link of the formal-protocol layer, which reads the occasion's
shorthand (:mod:`vultron.metadata.ontology.formal_protocol`).
"""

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

from __future__ import annotations

from collections.abc import Sequence

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from vultron import semantic_registry
from vultron.metadata.ontology.layer import GeneratedLayer, declare_term
from vultron.metadata.ontology.semantic_types import semantic_type_iri
from vultron.metadata.ontology.turtle import VULTRON, new_graph
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import Occasion


def occasion_iri(occasion: Occasion) -> URIRef:
    """The term of *occasion*: ``vultron:occasion-<anchor>``."""
    return VULTRON[f"occasion-{occasion.anchor}"]


def occasion_label(occasion: Occasion) -> str:
    """The name of *occasion*'s section: its plain-English heading, or the
    formal name of its shorthand when it has no heading (MSM-08-008)."""
    if occasion.heading is not None:
        return occasion.heading
    if occasion.shorthand is None:
        raise ValueError(
            f"occasion {occasion.anchor!r} has neither a heading nor a"
            " shorthand (MSM-08-008)"
        )
    return occasion.shorthand.formal_name


def _declare_vocabulary(graph: Graph) -> None:
    declare_term(
        graph,
        "Occasion",
        OWL.Class,
        "One situation a sender conveys with a semantic type's wire"
        " activity, as the semantic registry declares it (MSM-08).",
    )
    occasion_of = declare_term(
        graph,
        "occasionOf",
        OWL.ObjectProperty,
        "The semantic type whose wire activity the occasion conveys.",
    )
    graph.add((occasion_of, RDFS.domain, VULTRON.Occasion))
    graph.add((occasion_of, RDFS.range, VULTRON.SemanticType))
    evolved = declare_term(
        graph,
        "evolvedMechanism",
        OWL.DatatypeProperty,
        "True when the occasion serves a formal message's purpose on a"
        " different axis, so it carries no shorthand (MSM-05, MSM-08-028).",
    )
    graph.add((evolved, RDFS.domain, VULTRON.Occasion))
    graph.add((evolved, RDFS.range, XSD.boolean))


def build_occasion_graph(
    registry: Sequence[SemanticEntry] | None = None,
) -> Graph:
    """The occasion layer's triples, one occasion per registry occasion.

    Args:
        registry: The entries to state; by default
            ``SEMANTIC_REGISTRY``, read when called.
    """
    entries = (
        semantic_registry.SEMANTIC_REGISTRY if registry is None else registry
    )
    graph = new_graph()
    _declare_vocabulary(graph)
    for entry in entries:
        for occasion in entry.occasions:
            term = occasion_iri(occasion)
            graph.add((term, RDF.type, OWL.NamedIndividual))
            graph.add((term, RDF.type, VULTRON.Occasion))
            graph.add((term, RDFS.label, Literal(occasion_label(occasion))))
            graph.add(
                (
                    term,
                    RDFS.comment,
                    Literal(" ".join(occasion.description.split())),
                )
            )
            graph.add(
                (term, VULTRON.occasionOf, semantic_type_iri(entry.semantics))
            )
            if occasion.evolved:
                graph.add((term, VULTRON.evolvedMechanism, Literal(True)))
    return graph


LAYER = GeneratedLayer(
    name="occasions",
    title="Vultron occasions",
    description=(
        "Each occasion the semantic registry declares: a situation a sender"
        " conveys with a semantic type's wire activity."
    ),
    sources=("vultron/semantic_registry/ (each entry's occasions)",),
    build=build_occasion_graph,
)

__all__ = ["LAYER", "build_occasion_graph", "occasion_iri", "occasion_label"]
