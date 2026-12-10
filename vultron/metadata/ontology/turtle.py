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
first relabels every blank node from its content
(:func:`rdflib.compare.to_canonical_graph`).
"""

from __future__ import annotations

from collections.abc import Iterable

from rdflib import Graph, Namespace
from rdflib.compare import to_canonical_graph
from rdflib.namespace import OWL, RDF, RDFS, XSD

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
    for triple in to_canonical_graph(graph):
        canonical.add(triple)
    body = canonical.serialize(format="turtle").strip("\n")
    comment = "".join(f"# {line}".rstrip() + "\n" for line in header)
    return f"{comment}\n{body}\n" if comment else f"{body}\n"


__all__ = ["AS", "PREFIXES", "VULTRON", "new_graph", "render_turtle"]
