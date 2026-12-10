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
"""The case-state event layer: the six CS events of the ``CSEvent`` enum.

One ``vultron:CaseStateEvent`` individual per ``CSEvent`` member, named by
the event's name (:data:`~vultron.core.states.cs_invariants.CS_EVENT_NAMES`)
with its spaces removed, such as ``vultron:VendorAwareness``.  Each carries
the letter the CS model writes it with, as ``vultron:eventSymbol``.  The
class is the closed list of the six, in the enum's order, the canonical
``VFDPXA`` order (CSB-17).

The state-machine layer, not this one, states which transitions an event
triggers.
"""

from __future__ import annotations

import inspect

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS, XSD

from vultron.core.states.cs_invariants import CS_EVENT_NAMES, CSEvent
from vultron.metadata.ontology.layer import GeneratedLayer
from vultron.metadata.ontology.turtle import VULTRON, new_graph

#: The class of the six events.
EVENT_CLASS = VULTRON.CaseStateEvent

#: The property that holds an event's letter.
SYMBOL_PROPERTY = VULTRON.eventSymbol


def event_iri(event: CSEvent) -> URIRef:
    """The IRI of *event*: its name with the spaces removed.

    Raises:
        KeyError: When *event* has no name in ``CS_EVENT_NAMES``.
    """
    return VULTRON["".join(CS_EVENT_NAMES[event].split())]


def build_case_state_event_graph() -> Graph:
    """The case-state event layer's triples.

    Raises:
        ValueError: When a ``CSEvent`` member has no name, or two members
            share an IRI; every such member is named (EH-07-001).
    """
    if unnamed := [
        event.value for event in CSEvent if event not in CS_EVENT_NAMES
    ]:
        raise ValueError(
            f"the case-state events {unnamed} have no name in CS_EVENT_NAMES"
        )
    iris = [event_iri(event) for event in CSEvent]
    events_of: dict[URIRef, list[str]] = {}
    for event, iri in zip(CSEvent, iris, strict=True):
        events_of.setdefault(iri, []).append(event.value)
    if shared := {i: e for i, e in events_of.items() if len(e) > 1}:
        listed = "; ".join(f"{i} by {e}" for i, e in sorted(shared.items()))
        raise ValueError(f"two case-state events share an IRI: {listed}")
    graph = new_graph()
    graph.add((EVENT_CLASS, RDF.type, OWL.Class))
    graph.add((EVENT_CLASS, RDFS.label, Literal("CaseStateEvent")))
    graph.add(
        (
            EVENT_CLASS,
            RDFS.comment,
            Literal(" ".join(inspect.cleandoc(CSEvent.__doc__ or "").split())),
        )
    )
    members = BNode()
    Collection(graph, members, list(iris))
    graph.add((EVENT_CLASS, OWL.oneOf, members))

    graph.add((SYMBOL_PROPERTY, RDF.type, RDF.Property))
    graph.add((SYMBOL_PROPERTY, RDF.type, OWL.DatatypeProperty))
    graph.add((SYMBOL_PROPERTY, RDFS.label, Literal("eventSymbol")))
    graph.add(
        (
            SYMBOL_PROPERTY,
            RDFS.comment,
            Literal(
                "The letter the CS model writes a case-state event with:"
                " upper case once it has happened."
            ),
        )
    )
    graph.add((SYMBOL_PROPERTY, RDFS.domain, EVENT_CLASS))
    graph.add((SYMBOL_PROPERTY, RDFS.range, XSD.string))

    for event, iri in zip(CSEvent, iris, strict=True):
        graph.add((iri, RDF.type, OWL.NamedIndividual))
        graph.add((iri, RDF.type, EVENT_CLASS))
        graph.add((iri, RDFS.label, Literal(CS_EVENT_NAMES[event])))
        graph.add((iri, SYMBOL_PROPERTY, Literal(event.value)))
    return graph


LAYER = GeneratedLayer(
    name="case-state-events",
    title="Vultron case-state events",
    description=(
        "Each case-state (CS) event the CSEvent enum defines, as an"
        " individual of vultron:CaseStateEvent with its name and letter."
    ),
    sources=(
        "vultron/core/states/cs_invariants/events.py (CSEvent and"
        " CS_EVENT_NAMES)",
    ),
    build=build_case_state_event_graph,
)

__all__ = [
    "EVENT_CLASS",
    "LAYER",
    "SYMBOL_PROPERTY",
    "build_case_state_event_graph",
    "event_iri",
]
