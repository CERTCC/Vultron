"""The report of what the implemented protocol does beyond the formal
protocol (ADR-0238 § "Where the implementation goes beyond the formal
protocol").

It reads the generated ontology, not the code: an occasion, semantic type,
state or transition the layers declare and that has no
``vultron:formalCounterpart`` is in the report, grouped by kind.  The two
dispatcher fallbacks are left out, because they route an activity the
registry does not recognize and are not protocol messages (MSM-06-002).

The report informs a choice to add formality later.  An item in it is not
a defect, so the report never fails on what it lists, and nothing checks
it against a committed copy.

Known limitation: the formal RM and EM models name no trigger, so an RM or
EM transition counts as formal when a formal move has its source and
destination, whatever its trigger.  An EM transition that shares a formal
move's source and destination but not its trigger is not reported: the
multi-proposal moves ``reject`` from PROPOSED to PROPOSED, and ``accept``
and ``reject`` from REVISE to REVISE, match the formal ``propose``
self-loops.  The report's text states this limitation too.

Run it as ``uv run --group ontology ontology --report [PATH]``.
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

from dataclasses import dataclass
from enum import StrEnum

from rdflib import Graph, URIRef
from rdflib.namespace import RDF, RDFS

from vultron.metadata.ontology.layer import WRITE_COMMAND
from vultron.metadata.ontology.turtle import VULTRON


class ItemKind(StrEnum):
    """The kinds of implemented item the report groups, in report order,
    each valued by the ontology class that declares it."""

    OCCASION = "Occasion"
    SEMANTIC_TYPE = "SemanticType"
    STATE = "MachineState"
    TRANSITION = "MachineTransition"

    @property
    def heading(self) -> str:
        """The report section's heading."""
        return _HEADINGS[self]


_HEADINGS: dict[ItemKind, str] = {
    ItemKind.OCCASION: "Occasions",
    ItemKind.SEMANTIC_TYPE: "Semantic types",
    ItemKind.STATE: "States",
    ItemKind.TRANSITION: "Transitions",
}


@dataclass(frozen=True, order=True)
class ReportItem:
    """One implemented item with no formal counterpart.

    Attributes:
        name: The item's term, without the Vultron namespace.
        label: The item's ``rdfs:label``.
        detail: What else the report says of it: an occasion's semantic
            type, and whether it is an evolved mechanism (MSM-05).
    """

    name: str
    label: str
    detail: str = ""


def _name(term: URIRef) -> str:
    return term.removeprefix(str(VULTRON))


def _label(graph: Graph, term: URIRef) -> str:
    """*term*'s ``rdfs:label``; every term a layer declares has one.

    Raises:
        ValueError: When *term* has no label.
    """
    label = graph.value(term, RDFS.label)
    if label is None:
        raise ValueError(
            f"{term} has no rdfs:label; every layer labels its terms"
        )
    return str(label)


def _occasion_detail(graph: Graph, term: URIRef) -> str:
    """The semantic type of the occasion *term*, and whether it is an
    evolved mechanism.

    Raises:
        TypeError: When the occasion names no semantic type, which the
            occasion layer always states.
    """
    semantic_type = graph.value(term, VULTRON.occasionOf)
    if not isinstance(semantic_type, URIRef):
        raise TypeError(f"{term} names no semantic type by vultron:occasionOf")
    detail = f"of `{_name(semantic_type)}`"
    if graph.value(term, VULTRON.evolvedMechanism) is not None:
        detail += "; an evolved mechanism (MSM-05)"
    return detail


def _terms(graph: Graph, kind: ItemKind) -> set[URIRef]:
    """Every term *graph* declares a *kind*.

    Raises:
        ValueError: When a blank node is declared a *kind*; every item the
            layers declare is a named term.
    """
    subjects = set(graph.subjects(RDF.type, VULTRON[kind.value]))
    terms = {t for t in subjects if isinstance(t, URIRef)}
    if blank := len(subjects) - len(terms):
        raise ValueError(
            f"{blank} unnamed {kind.value} node(s); every item is a term"
        )
    return terms


def items_beyond_formal(graph: Graph) -> dict[ItemKind, list[ReportItem]]:
    """Each implemented item in *graph* with no formal counterpart, by kind,
    sorted by name.

    Args:
        graph: The whole generated ontology: every layer's triples.

    Raises:
        ValueError: When an item has no ``rdfs:label``, or a blank node is
            declared an item.
        TypeError: When an occasion names no semantic type.
    """
    report: dict[ItemKind, list[ReportItem]] = {}
    for kind in ItemKind:
        items = []
        for term in _terms(graph, kind):
            if (term, RDF.type, VULTRON.DispatcherFallback) in graph:
                continue
            if graph.value(term, VULTRON.formalCounterpart) is not None:
                continue
            detail = (
                _occasion_detail(graph, term)
                if kind is ItemKind.OCCASION
                else ""
            )
            items.append(ReportItem(_name(term), _label(graph, term), detail))
        report[kind] = sorted(items)
    return report


def render_report(graph: Graph) -> str:
    """The report's Markdown text for *graph*, the whole generated
    ontology."""
    lines = [
        "# Implemented Beyond the Formal Protocol",
        "",
        "Each item below is an occasion, semantic type, state or transition"
        " that the generated ontology declares with no formal-protocol"
        " counterpart (ADR-0238).",
        "An item here is not a defect: the list informs a choice to add"
        " formality later.",
        f"The ontology it reads is the one `{WRITE_COMMAND}` writes.",
        "The formal RM and EM models name no trigger, so an RM or EM"
        " transition counts as formal when a formal move has its source and"
        " destination.",
        "An EM transition with a formal move's source and destination but"
        " another trigger is therefore not listed here.",
    ]
    for kind, items in items_beyond_formal(graph).items():
        lines += ["", f"## {kind.heading} ({len(items)})", ""]
        if not items:
            lines.append("None.")
        for item in items:
            line = f"- `{item.name}` — {item.label}"
            if item.detail:
                line += f" ({item.detail})"
            lines.append(line)
    return "\n".join(lines) + "\n"


def merged_graph(graphs: dict[str, Graph]) -> Graph:
    """One graph holding the triples of every graph in *graphs*."""
    whole = Graph()
    for graph in graphs.values():
        whole += graph
    return whole


__all__ = [
    "ItemKind",
    "ReportItem",
    "items_beyond_formal",
    "merged_graph",
    "render_report",
]
