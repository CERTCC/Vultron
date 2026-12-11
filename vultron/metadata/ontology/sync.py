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
"""Write and check every generated ontology file (ADR-0238).

:data:`GENERATED_LAYERS` is the one list of generated layers.  From it come
every file the write command writes and the in-sync check compares, the
same way ``docs/ns/context.jsonld`` is kept (``vultron/metadata/AGENTS.md``
§ Generate vs. Check):

- each layer's Turtle file (:meth:`GeneratedLayer.render`);
- the entry file :data:`ENTRY_PATH`, which imports every layer, so opening
  it loads the whole ontology;
- the Protégé catalog :data:`CATALOG_PATH`, which resolves each import to
  its local file, so Protégé loads them without the network.

A Vultron term is declared by one layer only: :func:`build_layer_graphs`
refuses two layers that declare the same term, whatever their order.

The check runs as the ``ontology-sync`` pre-commit hook and as
``test_committed_ontology_is_not_stale`` in the unit suite, which also
catches a deleted file.  Run the command through ``uv run --group
ontology``: ``rdflib`` is not in uv's default groups (IMPLTS-06-003).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from xml.sax.saxutils import quoteattr

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from vultron.metadata.base import repo_root
from vultron.metadata.generated_files import stale_paths, write_generated
from vultron.metadata.ontology import (
    case_state_events,
    formal_protocol,
    objects,
    occasions,
    semantic_types,
    state_machines,
    wire_terms,
)
from vultron.metadata.ontology.layer import (
    ONTOLOGY_DIRECTORY,
    ONTOLOGY_IRI,
    WRITE_COMMAND,
    GeneratedLayer,
    declared_terms,
    generated_header,
)
from vultron.metadata.ontology.turtle import new_graph, render_turtle

#: Every generated layer, in the order the entry file names them.  A new
#: layer is a module that defines a :class:`GeneratedLayer` and one entry
#: here.  When it reads code outside the ``ontology-sync`` hook's ``files:``
#: pattern in ``.pre-commit-config.yaml``, add that path there too, or a
#: change to its source never runs the hook's check.
GENERATED_LAYERS: tuple[GeneratedLayer, ...] = (
    wire_terms.LAYER,
    semantic_types.LAYER,
    occasions.LAYER,
    state_machines.LAYER,
    objects.LAYER,
    case_state_events.LAYER,
    formal_protocol.LAYER,
)

#: The entry file: imports every layer.
ENTRY_PATH = f"{ONTOLOGY_DIRECTORY}/vultron.ttl"

#: The Protégé catalog: resolves each import to its file.
CATALOG_PATH = f"{ONTOLOGY_DIRECTORY}/catalog-v001.xml"


def build_layer_graphs(
    layers: Sequence[GeneratedLayer] = GENERATED_LAYERS,
) -> dict[str, Graph]:
    """Each layer's graph, keyed by the layer's path.

    Raises:
        ValueError: When two layers share a name, or declare one Vultron
            term; every such term is reported, not only the first
            (EH-07-001).
    """
    graphs: dict[str, Graph] = {}
    declared_by: dict[URIRef, list[str]] = {}
    for layer in layers:
        if layer.path in graphs:
            raise ValueError(
                f"two generated layers are named {layer.name!r}; each layer"
                " has its own file"
            )
        graph = layer.graph()
        graphs[layer.path] = graph
        for term in declared_terms(graph):
            declared_by.setdefault(term, []).append(layer.name)
    if shared := {t: n for t, n in declared_by.items() if len(n) > 1}:
        listed = "; ".join(
            f"{term} by {', '.join(names)}"
            for term, names in sorted(shared.items())
        )
        raise ValueError(
            f"a Vultron term is declared by one layer only (VM-11-009): {listed}"
        )
    return graphs


def render_entry(layers: Sequence[GeneratedLayer] = GENERATED_LAYERS) -> str:
    """The entry file's text: the Vultron ontology, importing every layer."""
    graph = new_graph()
    ontology = URIRef(ONTOLOGY_IRI)
    graph.add((ontology, RDF.type, OWL.Ontology))
    graph.add((ontology, RDFS.label, Literal("Vultron")))
    graph.add(
        (
            ontology,
            RDFS.comment,
            Literal(
                "The Vultron protocol as the code defines it. Open this file"
                " to load every layer; catalog-v001.xml resolves each import"
                " to its file in this directory."
            ),
        )
    )
    for layer in layers:
        graph.add((ontology, OWL.imports, layer.iri))
    return render_turtle(
        graph,
        header=generated_header(
            ("vultron/metadata/ontology/sync.py (GENERATED_LAYERS)",)
        ),
    )


def render_catalog(layers: Sequence[GeneratedLayer] = GENERATED_LAYERS) -> str:
    """The Protégé catalog's text: one ``uri`` element per layer.

    Each ``uri`` is relative to the catalog's directory, where the layer
    files are.  Ordered by layer IRI, so it does not change with the order
    of :data:`GENERATED_LAYERS`.
    """
    entries = "".join(
        f"    <uri name={quoteattr(str(layer.iri))}"
        f" uri={quoteattr(Path(layer.path).name)}/>\n"
        for layer in sorted(layers, key=lambda layer: str(layer.iri))
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        # An XML comment may not hold "--", so it cannot quote the command.
        "<!-- Generated by vultron/metadata/ontology/sync.py. Do not edit;"
        " run the ontology command's write mode. -->\n"
        '<catalog prefer="public"'
        ' xmlns="urn:oasis:names:tc:entity:xmlns:xml:catalog">\n'
        f"{entries}"
        "</catalog>\n"
    )


def desired_files(
    layers: Sequence[GeneratedLayer] = GENERATED_LAYERS,
) -> dict[str, str]:
    """Each generated path and the text it should hold."""
    graphs = build_layer_graphs(layers)
    files = {layer.path: layer.render(graphs[layer.path]) for layer in layers}
    files[ENTRY_PATH] = render_entry(layers)
    files[CATALOG_PATH] = render_catalog(layers)
    return files


def stale_files(root: Path | None = None) -> list[str]:
    """The generated paths whose committed file differs or is missing."""
    base = root or repo_root()
    return list(stale_paths(base, desired_files()))


def write_ontology(root: Path | None = None) -> list[str]:
    """Rewrite each stale generated file; return the paths written."""
    base = root or repo_root()
    desired = desired_files()
    stale = list(stale_paths(base, desired))
    for path in stale:
        write_generated(base / path, desired[path])
    return stale


__all__ = [
    "CATALOG_PATH",
    "ENTRY_PATH",
    "GENERATED_LAYERS",
    "WRITE_COMMAND",
    "build_layer_graphs",
    "desired_files",
    "render_catalog",
    "render_entry",
    "stale_files",
    "write_ontology",
]
