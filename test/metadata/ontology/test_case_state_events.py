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
"""Tests for the ontology's case-state event layer (ADR-0238, #7249 AC-2)."""

from __future__ import annotations

from enum import StrEnum

import pytest
from rdflib import Graph, Literal
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS

from vultron.core.states.cs_invariants import CS_EVENT_NAMES, CSEvent
from vultron.metadata.ontology import case_state_events
from vultron.metadata.ontology.case_state_events import (
    EVENT_CLASS,
    SYMBOL_PROPERTY,
    build_case_state_event_graph,
    event_iri,
)
from vultron.metadata.ontology.layer import declared_terms
from vultron.metadata.ontology.turtle import VULTRON

pytestmark = pytest.mark.spec("VM-11-006")


@pytest.fixture(scope="module")
def graph() -> Graph:
    return build_case_state_event_graph()


def test_each_event_is_an_individual_with_its_name_and_letter(
    graph: Graph,
) -> None:
    """AC-2: one individual per CSEvent member, read from the enum."""
    individuals = set(graph.subjects(RDF.type, EVENT_CLASS))
    assert individuals == {event_iri(event) for event in CSEvent}
    for event in CSEvent:
        iri = event_iri(event)
        assert graph.value(iri, RDFS.label) == Literal(CS_EVENT_NAMES[event])
        assert graph.value(iri, SYMBOL_PROPERTY) == Literal(event.value)
        assert (iri, RDF.type, OWL.NamedIndividual) in graph


def test_the_event_class_is_the_closed_list_in_canonical_order(
    graph: Graph,
) -> None:
    head = graph.value(EVENT_CLASS, OWL.oneOf)
    assert head is not None
    assert list(Collection(graph, head)) == [event_iri(e) for e in CSEvent]


def test_an_event_is_named_by_its_name_without_spaces() -> None:
    assert event_iri(CSEvent.V) == VULTRON.VendorAwareness


def test_the_layer_declares_the_class_the_property_and_the_events(
    graph: Graph,
) -> None:
    assert declared_terms(graph) == {
        EVENT_CLASS,
        SYMBOL_PROPERTY,
        *(event_iri(e) for e in CSEvent),
    }


class _ProbeEvent(StrEnum):
    V = "V"
    Q = "Q"


def test_an_event_added_to_the_enum_joins_the_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(case_state_events, "CSEvent", _ProbeEvent)
    monkeypatch.setattr(
        case_state_events,
        "CS_EVENT_NAMES",
        {_ProbeEvent.V: "Vendor Awareness", _ProbeEvent.Q: "Probe Event"},
    )
    probed = build_case_state_event_graph()
    assert probed.value(VULTRON.ProbeEvent, SYMBOL_PROPERTY) == Literal("Q")


def test_an_event_with_no_name_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = {e: n for e, n in CS_EVENT_NAMES.items() if e is not CSEvent.A}
    monkeypatch.setattr(case_state_events, "CS_EVENT_NAMES", names)
    with pytest.raises(ValueError, match=r"\['A'\] have no name"):
        build_case_state_event_graph()


def test_two_events_named_alike_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    names = {**CS_EVENT_NAMES, CSEvent.A: "Exploit Public"}
    monkeypatch.setattr(case_state_events, "CS_EVENT_NAMES", names)
    with pytest.raises(
        ValueError, match=r"share an IRI: .*ExploitPublic by \['X', 'A'\]"
    ):
        build_case_state_event_graph()
