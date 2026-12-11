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
"""Tests for the ontology's wire-term layer (ADR-0238, #6425 AC-1, AC-4)."""

from __future__ import annotations

from typing import Literal

import pytest
from pydantic import BaseModel, Field
from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from vultron.core.models.base import PropertyValueKind, vultron_property
from vultron.metadata.ontology.layer import declared_terms
from vultron.metadata.ontology.turtle import AS, VULTRON
from vultron.metadata.ontology.wire_terms import LAYER, build_wire_term_graph
from vultron.metadata.wire_context import sync

pytestmark = pytest.mark.spec("VM-11-001")


@pytest.fixture(scope="module")
def graph() -> Graph:
    return build_wire_term_graph()


def _context_terms() -> tuple[set[str], set[str]]:
    """The type and property terms ``context.jsonld`` declares."""
    context = sync.build_context_document()["@context"]
    assert isinstance(context, list)
    block = context[1]
    assert isinstance(block, dict)
    types = {
        t for t, v in block.items() if isinstance(v, str) and t != "vultron"
    }
    properties = set(block) - types - {"vultron"}
    # A plain property's term is the bare IRI, like a type's: tell them
    # apart by the declarations the document is built from.
    plain = set(sync.vultron_property_declarations()) & types
    return types - plain, properties | plain


def test_the_layer_declares_every_context_term_and_nothing_else(
    graph: Graph,
) -> None:
    """AC-1: the wire terms are exactly the terms context.jsonld declares."""
    types, properties = _context_terms()
    assert types
    assert properties
    assert declared_terms(graph) == {VULTRON[t] for t in types | properties}
    assert set(graph.subjects(RDF.type, OWL.Class)) == {
        VULTRON[t] for t in types
    }
    assert set(graph.subjects(RDF.type, RDF.Property)) == {
        VULTRON[p] for p in properties
    }


def test_each_declared_supertype_is_a_subclass_statement(graph: Graph) -> None:
    statements = sync.vultron_subtype_statements()
    assert statements
    assert {
        (str(s), str(o)) for s, o in graph.subject_objects(RDFS.subClassOf)
    } == {(str(VULTRON[t]), str(AS[p])) for t, p in statements.items()}


@pytest.mark.parametrize(
    ("term", "kinds"),
    [
        ("caseParticipants", {RDF.Property, OWL.ObjectProperty}),
        ("logObjectId", {RDF.Property, OWL.ObjectProperty}),
        ("payloadSnapshot", {RDF.Property, OWL.DatatypeProperty}),
        ("attacksObserved", {RDF.Property}),
        ("embargoRegister", {RDF.Property}),
    ],
)
def test_a_property_is_typed_by_the_kind_of_value_it_holds(
    graph: Graph, term: str, kinds: set[URIRef]
) -> None:
    assert set(graph.objects(VULTRON[term], RDF.type)) == kinds


def test_a_json_property_ranges_over_rdf_json(graph: Graph) -> None:
    ranged = set(graph.subject_objects(RDFS.range))
    json_terms = {
        name
        for name, declaration in sync.vultron_property_declarations().items()
        if declaration.kind is PropertyValueKind.JSON
    }
    assert json_terms
    assert ranged == {(VULTRON[name], RDF.JSON) for name in json_terms}


def test_a_property_carries_its_declared_definition(graph: Graph) -> None:
    declaration = sync.vultron_property_declarations()["caseParticipants"]
    comments = list(graph.objects(VULTRON.caseParticipants, RDFS.comment))
    assert [str(c) for c in comments] == [declaration.definition]


class _ProbeWireType(BaseModel):
    """A core class a registry gains, as a new Vultron type would be."""

    type_: Literal["ProbeWireType"] = "ProbeWireType"
    probe_value: str = Field(
        default="",
        serialization_alias="probeValue",
        json_schema_extra=vultron_property(
            "A probe property", PropertyValueKind.PLAIN
        ),
    )


# The context's walks keep only classes defined under the core models.
_ProbeWireType.__module__ = "vultron.core.models.probe"


def test_a_type_and_a_property_added_to_the_registry_join_the_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC-4: registering a class adds its type and property terms, with no
    edit to the generator."""
    monkeypatch.setitem(sync.WIRE_TYPE_MAP, "ProbeWireType", _ProbeWireType)
    probed = build_wire_term_graph()
    assert (VULTRON.ProbeWireType, RDF.type, OWL.Class) in probed
    assert (VULTRON.probeValue, RDF.type, RDF.Property) in probed
    assert "vultron:ProbeWireType" in LAYER.render(LAYER.graph())


def test_a_property_named_like_a_type_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    declarations = sync.vultron_property_declarations()
    clash = {"CaseStatus": declarations["caseParticipants"]}
    monkeypatch.setattr(sync, "vultron_property_declarations", lambda: clash)
    with pytest.raises(ValueError, match=r"\['CaseStatus'\] share a name"):
        build_wire_term_graph()
