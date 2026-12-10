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
"""Tests for the ontology's state-machine layer (ADR-0238, ADR-0162, #6426)."""

from __future__ import annotations

from enum import Enum, StrEnum

import pytest
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF
from rdflib.term import Node

from vultron.core.states.cs.states import CS_pxa
from vultron.core.states.em import EM, EM_Trigger
from vultron.core.states.machine_tables import (
    MachineTable,
    MachineTransition,
    ProtocolMachine,
    StateScope,
    machine_table,
    machine_tables,
)
from vultron.core.states.rm import RM, RM_Trigger
from vultron.metadata.ontology.state_machines import (
    build_state_machine_graph,
    enum_label,
    machine_iri,
    trigger_iri,
)
from vultron.metadata.ontology.turtle import VULTRON

_Triple = tuple[str, str, str]


@pytest.fixture(scope="module")
def graph() -> Graph:
    return build_state_machine_graph()


def _only(graph: Graph, subject: Node, predicate: Node) -> Node:
    values = list(graph.objects(subject, predicate))
    assert len(values) == 1, (subject, predicate, values)
    return values[0]


def _label(graph: Graph, term: Node) -> str:
    return str(_only(graph, term, VULTRON.enumLabel))


def _labels(graph: Graph, machine: Node, predicate: Node) -> set[str]:
    return {_label(graph, term) for term in graph.objects(machine, predicate)}


def _read_back_rows(graph: Graph, machine: Node) -> set[_Triple]:
    """Each transition of *machine*, by the labels the graph states."""
    return {
        (
            _label(graph, _only(graph, row, VULTRON.fromState)),
            _label(graph, _only(graph, row, VULTRON.onTrigger)),
            _label(graph, _only(graph, row, VULTRON.toState)),
        )
        for row in graph.objects(machine, VULTRON.hasTransition)
    }


def _table_rows(table: MachineTable) -> set[_Triple]:
    return {
        (enum_label(r.source), enum_label(r.trigger), enum_label(r.dest))
        for r in table.transitions
    }


def test_the_layer_states_every_machine_the_reader_returns(
    graph: Graph,
) -> None:
    machines = set(graph.subjects(RDF.type, VULTRON.StateMachine))
    assert machines == {machine_iri(m) for m in ProtocolMachine}
    assert len(machine_tables()) == len(ProtocolMachine)


@pytest.mark.parametrize(
    "table", machine_tables(), ids=lambda t: str(t.machine)
)
def test_each_machine_has_exactly_its_tables_states_triggers_and_rows(
    graph: Graph, table: MachineTable
) -> None:
    """AC-1: read back from the graph, each machine is its core table."""
    machine = machine_iri(table.machine)
    assert _labels(graph, machine, VULTRON.hasState) == {
        enum_label(s) for s in table.states
    }
    assert _labels(graph, machine, VULTRON.hasTrigger) == {
        enum_label(t) for t in table.triggers
    }
    assert _read_back_rows(graph, machine) == _table_rows(table)
    assert len(list(graph.objects(machine, VULTRON.hasTransition))) == len(
        table.transitions
    )


@pytest.mark.parametrize(
    "table", machine_tables(), ids=lambda t: str(t.machine)
)
def test_each_machine_states_its_scope(
    graph: Graph, table: MachineTable
) -> None:
    scope = _only(graph, machine_iri(table.machine), VULTRON.stateScope)
    assert scope == Literal(str(table.scope))


def test_each_term_is_typed_once_by_its_kind(graph: Graph) -> None:
    kinds = {
        VULTRON.StateMachine,
        VULTRON.MachineState,
        VULTRON.MachineTrigger,
        VULTRON.MachineTransition,
    }
    for kind in kinds:
        for term in graph.subjects(RDF.type, kind):
            assert (term, RDF.type, OWL.NamedIndividual) in graph
            assert set(graph.objects(term, RDF.type)) & kinds == {kind}


def test_a_trigger_value_two_machines_share_is_two_terms(
    graph: Graph,
) -> None:
    """RM and EM both have an ``accept`` trigger; each keeps its own."""
    assert str(RM_Trigger.ACCEPT) == str(EM_Trigger.ACCEPT)
    rm = trigger_iri(ProtocolMachine.RM, RM_Trigger.ACCEPT)
    em = trigger_iri(ProtocolMachine.EM, EM_Trigger.ACCEPT)
    assert rm != em
    assert rm in set(
        graph.objects(machine_iri(ProtocolMachine.RM), VULTRON.hasTrigger)
    )
    assert em in set(
        graph.objects(machine_iri(ProtocolMachine.EM), VULTRON.hasTrigger)
    )


def test_two_rows_with_one_source_and_trigger_are_two_transitions(
    graph: Graph,
) -> None:
    """The EM table moves PROPOSED under ``accept`` to ACTIVE or REVISE."""
    rows = _read_back_rows(graph, machine_iri(ProtocolMachine.EM))
    assert {
        ("PROPOSED", "accept", "ACTIVE"),
        ("PROPOSED", "accept", "REVISE"),
    } <= rows


def test_a_pxa_state_is_named_by_its_member_name(graph: Graph) -> None:
    """A PXA state's value is a tuple of flags; it serializes by name."""
    assert enum_label(CS_pxa.pXa) == "pXa"
    state = VULTRON["PXA-state-pXa"]
    assert (state, RDF.type, VULTRON.MachineState) in graph
    assert _label(graph, state) == "pXa"


def test_a_row_added_to_a_table_is_in_the_layer_with_no_generator_edit() -> (
    None
):
    """The layer reads its rows; it holds no list of its own."""
    rm = machine_table(ProtocolMachine.RM)
    extra = MachineTransition(
        trigger=RM_Trigger.CLOSE, source=RM.VALID, dest=RM.CLOSED
    )
    assert extra not in rm.transitions
    grown = rm.model_copy(update={"transitions": (*rm.transitions, extra)})

    rows = _read_back_rows(
        build_state_machine_graph([grown]), machine_iri(ProtocolMachine.RM)
    )

    assert ("VALID", "close", "CLOSED") in rows
    assert rows == _table_rows(rm) | {("VALID", "close", "CLOSED")}


def test_a_table_holding_a_row_twice_is_refused() -> None:
    em = machine_table(ProtocolMachine.EM)
    doubled = em.model_copy(
        update={"transitions": (*em.transitions, em.transitions[0])}
    )
    with pytest.raises(ValueError, match="more than once"):
        build_state_machine_graph([doubled])


class _HyphenState(StrEnum):
    START = "START"
    HALF_DONE = "half-done"


class _HyphenTrigger(StrEnum):
    STEP = "step"


def test_a_label_that_cannot_stand_in_an_iri_part_is_refused() -> None:
    """A ``-`` in a label would make the parts of an IRI ambiguous."""
    table = MachineTable(
        machine=ProtocolMachine.RM,
        scope=StateScope.PARTICIPANT,
        state_enum=_HyphenState,
        trigger_enum=_HyphenTrigger,
        states=tuple(_HyphenState),
        triggers=tuple(_HyphenTrigger),
        transitions=(
            MachineTransition.model_construct(
                trigger=_HyphenTrigger.STEP,
                source=_HyphenState.START,
                dest=_HyphenState.HALF_DONE,
            ),
        ),
    )
    with pytest.raises(ValueError, match="half-done"):
        build_state_machine_graph([table])


def test_every_term_the_layer_mints_names_its_machine(graph: Graph) -> None:
    """Each individual's IRI starts with its machine, so two machines never
    share a term (ADR-0238: stable, predictable IRIs)."""
    prefixes = tuple(f"{VULTRON}{m}-" for m in ProtocolMachine)
    individuals = {
        s
        for s in graph.subjects(RDF.type, OWL.NamedIndividual)
        if isinstance(s, URIRef)
    }
    assert individuals
    assert all(str(s).startswith(prefixes) for s in individuals)


def test_an_enum_member_that_is_no_strenum_is_labelled_by_name() -> None:
    class Plain(Enum):
        ONE = (1, 2)

    assert enum_label(Plain.ONE) == "ONE"
    assert enum_label(EM.PROPOSED) == "PROPOSED"
