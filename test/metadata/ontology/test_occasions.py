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
"""Tests for the ontology's occasion layer (ADR-0238, #7252)."""

from __future__ import annotations

import pytest
from rdflib import Graph, Literal
from rdflib.namespace import RDF, RDFS

from vultron.metadata.ontology.occasions import (
    build_occasion_graph,
    occasion_iri,
    occasion_label,
)
from vultron.metadata.ontology.semantic_types import semantic_type_iri
from vultron.metadata.ontology.turtle import VULTRON
from vultron.semantic_registry import SEMANTIC_REGISTRY
from vultron.semantic_registry._occasion import ProtocolShorthand


@pytest.fixture(scope="module")
def graph() -> Graph:
    return build_occasion_graph()


def test_each_registry_occasion_is_declared_once_of_its_semantic_type(
    graph: Graph,
) -> None:
    expected = set()
    for entry in SEMANTIC_REGISTRY:
        for occasion in entry.occasions:
            term = occasion_iri(occasion)
            expected.add(term)
            assert list(graph.objects(term, VULTRON.occasionOf)) == [
                semantic_type_iri(entry.semantics)
            ]
            assert graph.value(term, RDFS.label) == Literal(
                occasion_label(occasion)
            )
            evolved = graph.value(term, VULTRON.evolvedMechanism)
            assert (evolved is not None) is occasion.evolved
    assert set(graph.subjects(RDF.type, VULTRON.Occasion)) == expected


def test_an_occasion_is_labelled_by_its_heading_or_formal_name() -> None:
    occasions = [o for e in SEMANTIC_REGISTRY for o in e.occasions]
    submission = next(o for o in occasions if o.anchor == "report-submission")
    assert submission.heading is None
    assert occasion_label(submission) == ProtocolShorthand.RS.formal_name
    headed = next(o for o in occasions if o.heading is not None)
    assert occasion_label(headed) == headed.heading


def test_an_occasion_with_neither_heading_nor_shorthand_is_refused() -> None:
    occasion = next(
        o for e in SEMANTIC_REGISTRY for o in e.occasions if o.heading
    ).model_copy(update={"heading": None, "shorthand": None})
    with pytest.raises(ValueError, match="neither a heading"):
        occasion_label(occasion)
