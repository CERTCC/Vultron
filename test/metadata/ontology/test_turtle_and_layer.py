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
"""Tests for the shared Turtle writer and layer record (ADR-0238)."""

from __future__ import annotations

import pytest
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.compare import isomorphic
from rdflib.namespace import FOAF, OWL, RDF, RDFS

from vultron.metadata.ontology import turtle
from vultron.metadata.ontology.layer import (
    WRITE_COMMAND,
    GeneratedLayer,
    declared_terms,
)
from vultron.metadata.ontology.sync import build_layer_graphs
from vultron.metadata.ontology.turtle import (
    AS,
    PREFIXES,
    VULTRON,
    new_graph,
    render_turtle,
)

_TRIPLES = [
    (VULTRON.Beta, RDF.type, OWL.Class),
    (VULTRON.Alpha, RDF.type, OWL.Class),
    (VULTRON.Alpha, RDFS.label, Literal("Alpha")),
    (VULTRON.Alpha, RDFS.subClassOf, AS.Object),
]


def _graph(triples: list[tuple[URIRef, URIRef, URIRef | Literal]]) -> Graph:
    graph = new_graph()
    for triple in triples:
        graph.add(triple)
    return graph


def _with_blank_nodes(names: list[str]) -> Graph:
    """A subject with one blank node per name under one predicate, each
    holding a nested blank node: the shape whose order rdflib leaves to
    random labels."""
    graph = new_graph()
    for name in names:
        outer, inner = BNode(), BNode()
        graph.add((VULTRON.subject, VULTRON.part, outer))
        graph.add((outer, RDFS.label, Literal(name)))
        graph.add((outer, VULTRON.nested, inner))
        graph.add((inner, RDFS.label, Literal(f"{name} inner")))
    return graph


@pytest.mark.spec("VM-11-012")
def test_render_does_not_depend_on_insertion_order() -> None:
    """Learning ISSUE-5776: a check that compares bytes needs text that is
    insertion-stable, not only deterministic within one order."""
    forward = render_turtle(_graph(_TRIPLES), header=["h"])
    backward = render_turtle(_graph(list(reversed(_TRIPLES))), header=["h"])
    assert forward == backward


@pytest.mark.spec("VM-11-012")
def test_render_does_not_depend_on_blank_node_labels() -> None:
    first = render_turtle(_with_blank_nodes(["b", "a", "c"]), header=[])
    second = render_turtle(_with_blank_nodes(["c", "b", "a"]), header=[])
    assert first == second


def _twins(order: list[int]) -> Graph:
    """Blank nodes with the same content under one subject, added in
    *order*; canonical labelling must still keep them apart."""
    graph = new_graph()
    nodes = [BNode() for _ in order]
    for index in order:
        graph.add((VULTRON.subject, VULTRON.part, nodes[index]))
        graph.add((nodes[index], RDFS.label, Literal("same")))
    return graph


@pytest.mark.spec("VM-11-012")
def test_blank_nodes_with_the_same_content_stay_apart_and_stable() -> None:
    first = render_turtle(_twins([0, 1, 2]), header=[])
    assert first == render_turtle(_twins([2, 0, 1]), header=[])
    parsed = Graph().parse(data=first, format="turtle")
    assert len(list(parsed.objects(VULTRON.subject, VULTRON.part))) == 3


def _cycle(reverse: bool) -> Graph:
    """Two blank nodes that name each other."""
    graph = new_graph()
    left, right = BNode(), BNode()
    triples = [
        (VULTRON.subject, VULTRON.part, left),
        (left, VULTRON.next, right),
        (right, VULTRON.next, left),
        (right, RDFS.label, Literal("right")),
    ]
    for triple in reversed(triples) if reverse else triples:
        graph.add(triple)
    return graph


@pytest.mark.spec("VM-11-012")
def test_a_blank_node_cycle_renders_stably() -> None:
    first = render_turtle(_cycle(reverse=False), header=[])
    assert first == render_turtle(_cycle(reverse=True), header=[])
    assert len(Graph().parse(data=first, format="turtle")) == 4


def test_an_empty_header_writes_no_blank_first_line() -> None:
    assert render_turtle(_graph(_TRIPLES), header=[]).startswith("@prefix ")


def test_render_writes_the_header_as_comments_then_the_triples() -> None:
    text = render_turtle(_graph(_TRIPLES), header=["one", "  two", ""])
    assert text.startswith("# one\n#   two\n#\n\n@prefix ")
    assert text.endswith(" .\n")
    assert not text.endswith("\n\n")
    assert "\r" not in text


def test_new_graph_binds_only_the_shared_prefixes() -> None:
    """rdflib's own default prefixes are not bound, so an rdflib upgrade
    that changes them cannot change a generated file."""
    bound = {prefix for prefix, _ in new_graph().namespaces()}
    assert bound == set(PREFIXES)


def test_a_rendered_file_parses_back_to_its_triples() -> None:
    source = _with_blank_nodes(["a", "b"])
    source.add((VULTRON.Alpha, RDF.type, OWL.Class))
    parsed = Graph().parse(
        data=render_turtle(source, header=["x"]), format="turtle"
    )
    assert isomorphic(parsed, source)


def test_a_term_outside_the_prefixes_is_written_as_a_full_iri() -> None:
    graph = new_graph()
    graph.add((VULTRON.Alpha, RDFS.seeAlso, FOAF.Person))
    text = render_turtle(graph, header=[])
    assert f"<{FOAF.Person}>" in text


def _layer(
    name: str, triples: list[tuple[URIRef, URIRef, URIRef]]
) -> GeneratedLayer:
    return GeneratedLayer(
        name=name,
        title=f"Probe {name}",
        description="A probe layer.",
        sources=("test",),
        build=lambda: _graph(list(triples)),
    )


@pytest.mark.parametrize("name", ["Wire", "wire_terms", "-wire", "wire-", ""])
def test_a_layer_name_is_lower_case_and_hyphenated(name: str) -> None:
    with pytest.raises(ValueError, match="lower-case"):
        _layer(name, [])


def test_a_layer_names_its_sources() -> None:
    with pytest.raises(ValueError, match="names no source"):
        GeneratedLayer(
            name="probe",
            title="t",
            description="d",
            sources=(),
            build=new_graph,
        )


def test_a_layer_has_its_own_file_iri_and_ontology_header() -> None:
    layer = _layer("probe-layer", _TRIPLES)
    assert layer.path == "ontology/vultron-probe-layer.ttl"
    assert str(layer.iri) == (
        "https://certcc.github.io/Vultron/ns/ontology/probe-layer"
    )
    graph = layer.graph()
    assert (layer.iri, RDF.type, OWL.Ontology) in graph
    assert (layer.iri, RDFS.label, Literal("Probe probe-layer")) in graph
    text = layer.render()
    assert text.startswith(
        f"# Generated by `{WRITE_COMMAND}` from:\n#   - test\n"
    )


def test_a_layer_may_not_build_its_own_ontology() -> None:
    layer = _layer("probe", [(VULTRON.Other, RDF.type, OWL.Ontology)])
    with pytest.raises(ValueError, match="builds its own owl:Ontology"):
        layer.graph()


@pytest.mark.spec("VM-11-009")
def test_declared_terms_are_the_typed_vultron_subjects() -> None:
    graph = _graph(_TRIPLES)
    graph.add((AS.Note, RDF.type, OWL.Class))
    graph.add((VULTRON.untyped, RDFS.label, Literal("named only")))
    graph.add((BNode(), RDF.type, VULTRON.ActivityPattern))
    assert declared_terms(graph) == {VULTRON.Alpha, VULTRON.Beta}


@pytest.mark.spec("VM-11-009")
def test_two_layers_may_not_declare_one_term() -> None:
    """Every shared term is reported, not only the first (EH-07-001)."""
    first = _layer("first", _TRIPLES)
    second = _layer("second", _TRIPLES)
    with pytest.raises(ValueError, match="declared by one layer") as raised:
        build_layer_graphs((first, second))
    message = str(raised.value)
    assert f"{VULTRON.Alpha} by first, second" in message
    assert f"{VULTRON.Beta} by first, second" in message


def test_two_layers_may_not_share_a_name() -> None:
    with pytest.raises(ValueError, match="named 'same'"):
        build_layer_graphs((_layer("same", []), _layer("same", [])))


def _held_cycle(reverse: bool) -> Graph:
    """Two blank nodes, each held by the other only: no IRI holds either."""
    graph = new_graph()
    left, right = BNode(), BNode()
    triples = [
        (left, VULTRON.next, right),
        (right, VULTRON.next, left),
        (left, RDFS.label, Literal("left")),
    ]
    for triple in reversed(triples) if reverse else triples:
        graph.add(triple)
    return graph


@pytest.mark.spec("VM-11-012")
def test_a_cycle_no_iri_holds_renders_stably() -> None:
    first = render_turtle(_held_cycle(reverse=False), header=[])
    assert first == render_turtle(_held_cycle(reverse=True), header=[])
    assert len(Graph().parse(data=first, format="turtle")) == 3


def _many_trees(order: list[int]) -> Graph:
    """Restriction-shaped trees under several subjects, alike in content
    but held by different subjects, added in *order*."""
    graph = new_graph()
    for index in order:
        restriction, values = BNode(), BNode()
        graph.add((VULTRON[f"Class{index}"], RDFS.subClassOf, restriction))
        graph.add((restriction, VULTRON.onProperty, VULTRON.same))
        graph.add((restriction, VULTRON.allValuesFrom, values))
        graph.add((values, RDFS.label, Literal("alike")))
    return graph


@pytest.mark.spec("VM-11-012")
def test_alike_trees_under_different_holders_stay_apart_and_stable() -> None:
    """The one-pass labelling keys a tree on its holder, so content alike
    under different subjects is neither merged nor ordered at random."""
    first = render_turtle(_many_trees([0, 1, 2]), header=[])
    assert first == render_turtle(_many_trees([2, 0, 1]), header=[])
    parsed = Graph().parse(data=first, format="turtle")
    assert len(parsed) == 12


def test_a_tree_graph_is_labelled_without_the_canonical_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The one-pass labels serve a tree-shaped graph; only a graph they
    cannot label falls back to rdflib's search, which grows fast."""

    def _refuse(graph: Graph) -> Graph:
        raise AssertionError("to_canonical_graph called")

    monkeypatch.setattr(turtle, "to_canonical_graph", _refuse)
    render_turtle(_many_trees([0, 1]), header=[])
    with pytest.raises(AssertionError, match="to_canonical_graph called"):
        render_turtle(_twins([0, 1]), header=[])


def _cycle_below(reverse: bool) -> Graph:
    """A tree whose blank node leads into a cycle of two others."""
    graph = new_graph()
    top, left, right = BNode(), BNode(), BNode()
    triples = [
        (VULTRON.subject, VULTRON.part, top),
        (top, VULTRON.next, left),
        (left, VULTRON.next, right),
        (right, VULTRON.next, left),
    ]
    for triple in reversed(triples) if reverse else triples:
        graph.add(triple)
    return graph


@pytest.mark.spec("VM-11-012")
def test_a_cycle_below_a_tree_renders_stably() -> None:
    first = render_turtle(_cycle_below(reverse=False), header=[])
    assert first == render_turtle(_cycle_below(reverse=True), header=[])
    assert len(Graph().parse(data=first, format="turtle")) == 4


def _long_list_and_siblings(length: int) -> Graph:
    """A long RDF list beside sibling blank nodes under one predicate,
    built with fresh blank node ids each call."""
    graph = new_graph()
    head = BNode()
    Collection(graph, head, [Literal(i) for i in range(length)])
    graph.add((VULTRON.subject, VULTRON.part, head))
    for name in ("a", "b", "c", "d"):
        sibling = BNode()
        graph.add((VULTRON.subject, VULTRON.part, sibling))
        graph.add((sibling, RDFS.label, Literal(name)))
    return graph


def test_a_list_deeper_than_the_recursion_limit_is_labelled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A long RDF list nests one blank node per member; the one-pass
    labels walk it without recursion, so its depth never sends it to the
    canonical search."""

    def _refuse(graph: Graph) -> Graph:
        raise AssertionError("to_canonical_graph called")

    monkeypatch.setattr(turtle, "to_canonical_graph", _refuse)
    graph = _long_list_and_siblings(1500)
    assert turtle._tree_labels(graph) is not None
    assert len(
        Graph().parse(data=render_turtle(graph, header=[]), format="turtle")
    ) == len(graph)


@pytest.mark.spec("VM-11-012")
def test_a_long_list_beside_siblings_renders_the_same_every_build() -> None:
    """Whatever order the nodes come in, the same triples give the same
    text: no path depends on which blank node is reached first."""
    renders = {
        render_turtle(_long_list_and_siblings(700), header=[])
        for _ in range(6)
    }
    assert len(renders) == 1
