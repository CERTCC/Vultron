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
"""The one Turtle writer for every generated ontology layer (ADR-0238).

Every file the project generates under ``ontology/`` is written here, so
all of them share one set of prefixes and one byte-stable form.  A
generated file's in-sync check compares bytes, so the text must depend on
the triples alone, never on the order a generator added them or on the
blank-node labels a run happened to draw.  ``rdflib``'s Turtle serializer
sorts subjects and predicates but orders the blank nodes under one
predicate by their labels, which are random, so :func:`render_turtle`
first relabels every blank node from its content.

Most generated graphs hold their blank nodes as trees: each one is the
object of exactly one triple, as an OWL restriction, a union or an RDF list
cell is.  Such a node is labelled in one pass from its place and its
content (:func:`_tree_labels`).  A graph whose blank nodes are not trees,
or where two of them would get one label, is relabelled by
:func:`rdflib.compare.to_canonical_graph` instead, which handles any graph
but whose time grows fast with the number of blank nodes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable

from rdflib import BNode, Graph, Namespace
from rdflib.compare import to_canonical_graph
from rdflib.namespace import OWL, RDF, RDFS, XSD
from rdflib.term import Node

from vultron.core.models.base.context import ACTIVITY_STREAMS_NS
from vultron.wire.as2.vocab.base.base import VULTRON_NS_URI

#: The Vultron term namespace (ADR-0069), unversioned (ADR-0106).
VULTRON = Namespace(VULTRON_NS_URI)

#: The ActivityStreams namespace, as the AS2 context Vultron messages cite
#: expands it (``https``), so a term here is the term a message names.
AS = Namespace(f"{ACTIVITY_STREAMS_NS}#")

#: The prefixes every generated file may use, and no others.
PREFIXES: dict[str, Namespace] = {
    "as": AS,
    "owl": Namespace(str(OWL)),
    "rdf": Namespace(str(RDF)),
    "rdfs": Namespace(str(RDFS)),
    "vultron": VULTRON,
    "xsd": Namespace(str(XSD)),
}


def new_graph() -> Graph:
    """An empty graph bound to :data:`PREFIXES` and nothing else.

    ``rdflib`` binds a long list of prefixes by default; a generated file
    must not change when ``rdflib`` changes that list.
    """
    graph = Graph(bind_namespaces="none")
    for prefix, namespace in PREFIXES.items():
        graph.bind(prefix, namespace)
    return graph


def render_turtle(graph: Graph, *, header: Iterable[str]) -> str:
    """Return *graph* as a generated file's Turtle text.

    *header* is written first, one Turtle comment per line, then a blank
    line and the triples; with no header, the triples alone.  The text
    has ``\\n`` line endings and ends with one newline.  Two graphs with
    the same triples render the same text, whatever order the triples
    were added in and whatever their blank nodes are called.
    """
    canonical = new_graph()
    if (labels := _tree_labels(graph)) is not None:
        for subject, predicate, value in graph:
            canonical.add(
                (
                    labels.get(subject, subject),
                    predicate,
                    labels.get(value, value),
                )
            )
    else:
        for triple in to_canonical_graph(graph):
            canonical.add(triple)
    body = canonical.serialize(format="turtle").strip("\n")
    comment = "".join(f"# {line}".rstrip() + "\n" for line in header)
    return f"{comment}\n{body}\n" if comment else f"{body}\n"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _tree_labels(graph: Graph) -> dict[Node, BNode] | None:
    """A content label for each blank node of *graph*, or ``None``.

    A blank node's label is a digest of the triple that holds it (its
    holder's label or IRI, and the predicate) and of everything under it.
    That needs every blank node to be the object of exactly one triple, so
    it is ``None`` when one is not, when they form a cycle, when they nest
    deeper than the interpreter's recursion limit, or when two would share
    a label (two alike under one holder and predicate).
    """
    labeller = _TreeLabeller(graph)
    labels: dict[Node, BNode] = {}
    for node in labeller.nodes:
        try:
            found = labeller.label(node)
        except RecursionError:
            # A chain deeper than the interpreter's stack, such as a long
            # RDF list: the canonical search labels it instead.
            return None
        if found is None:
            return None
        labels[node] = found
    if len(set(labels.values())) != len(labels):
        return None
    return labels


class _TreeLabeller:
    """Labels the blank nodes of a graph whose blank nodes are trees."""

    def __init__(self, graph: Graph) -> None:
        self.graph = graph
        self.nodes: set[BNode] = set()
        self.holders: dict[BNode, list[tuple[Node, Node]]] = {}
        for subject, predicate, value in graph:
            if isinstance(subject, BNode):
                self.nodes.add(subject)
            if isinstance(value, BNode):
                self.nodes.add(value)
                self.holders.setdefault(value, []).append((subject, predicate))
        self.contents: dict[BNode, str] = {}
        self.labels: dict[BNode, BNode] = {}
        self.visiting: set[BNode] = set()
        self.labelling: set[BNode] = set()

    def content(self, node: BNode) -> str | None:
        """A digest of everything under *node*; ``None`` in a cycle."""
        if node in self.contents:
            return self.contents[node]
        if node in self.visiting:
            return None
        self.visiting.add(node)
        parts: list[str] = []
        for predicate, value in self.graph.predicate_objects(node):
            inner = (
                self.content(value) if isinstance(value, BNode) else value.n3()
            )
            if inner is None:
                return None
            parts.append(f"{predicate.n3()} {inner}")
        self.contents[node] = _digest("\n".join(sorted(parts)))
        return self.contents[node]

    def label(self, node: BNode) -> BNode | None:
        """*node*'s label; ``None`` unless exactly one triple holds it and
        its holders lead to an IRI."""
        if node in self.labels:
            return self.labels[node]
        held = self.holders.get(node, [])
        if len(held) != 1 or node in self.labelling:
            return None
        self.labelling.add(node)
        holder, predicate = held[0]
        held_by = self.label(holder) if isinstance(holder, BNode) else holder
        inner = self.content(node)
        if held_by is None or inner is None:
            return None
        self.labels[node] = BNode(
            "c" + _digest(f"{held_by.n3()} {predicate.n3()} {inner}")
        )
        return self.labels[node]


__all__ = ["AS", "PREFIXES", "VULTRON", "new_graph", "render_turtle"]
