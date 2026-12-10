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
"""Tests for the ontology's formal-protocol layer (ADR-0238, #7252 AC-1)."""

from __future__ import annotations

from enum import StrEnum
from types import ModuleType

import pytest
from rdflib import Graph, URIRef
from rdflib.namespace import RDF

from vultron.core.case_states.validations import valid_states
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs.states import CS_d, CS_vf
from vultron.core.states.cs.transitions import VF_Trigger
from vultron.core.states.em import EM, EM_Trigger
from vultron.core.states.machine_tables import (
    MachineTransition,
    ProtocolMachine,
    machine_table,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM, RM_Trigger
from vultron.metadata.ontology import formal_protocol
from vultron.metadata.ontology.formal_protocol import (
    FormalModel,
    build_formal_protocol_graph,
    formal_code,
    formal_message_iri,
    formal_states,
    formal_transitions,
    state_counterparts,
    transition_counterparts,
)
from vultron.metadata.ontology.occasions import occasion_iri
from vultron.metadata.ontology.semantic_types import semantic_type_iri
from vultron.metadata.ontology.state_machines import state_iri, transition_iri
from vultron.metadata.ontology.turtle import VULTRON
from vultron.semantic_registry import SEMANTIC_REGISTRY
from vultron.semantic_registry._occasion import ProtocolShorthand


@pytest.fixture(scope="module")
def graph() -> Graph:
    return build_formal_protocol_graph()


def _counterparts(graph: Graph, term: URIRef) -> set[str]:
    return {
        str(o).removeprefix(str(VULTRON))
        for o in graph.objects(term, VULTRON.formalCounterpart)
    }


@pytest.mark.spec("VM-11-007")
def test_each_formal_message_is_a_shorthand(graph: Graph) -> None:
    assert set(graph.subjects(RDF.type, VULTRON.FormalMessage)) == {
        formal_message_iri(s) for s in ProtocolShorthand
    }


@pytest.mark.spec("VM-11-007")
def test_formal_rm_and_em_states_are_named_by_their_one_letter_code() -> None:
    assert formal_code(RM.RECEIVED) == "R"
    assert formal_code(EM.REVISE) == "R"
    codes = {(s.model, s.code) for s in formal_states()}
    assert {c for m, c in codes if m is FormalModel.RM} == set("SRIVDAC")
    assert {c for m, c in codes if m is FormalModel.EM} == set("NPARX")


@pytest.mark.spec("VM-11-007")
def test_a_state_with_no_one_letter_code_is_refused() -> None:
    with pytest.raises(ValueError, match="single-letter"):
        formal_code(EmbargoConsentState.INVITED)


@pytest.mark.spec("VM-11-007")
def test_the_formal_cs_model_is_the_reference_models_states_and_moves() -> (
    None
):
    cs = [m for m in formal_transitions() if m.source.model is FormalModel.CS]
    assert {s.code for s in formal_states() if s.model is FormalModel.CS} == (
        set(valid_states())
    )
    for move in cs:
        assert move.event is not None
        assert move.event in "VFDPXA"
        position = "VFDPXA".index(move.event)
        assert move.source.code[position] == move.event.lower()
        assert move.dest.code[position] == move.event


@pytest.mark.spec("VM-11-007")
def test_a_cs_move_that_changes_two_letters_is_refused() -> None:
    with pytest.raises(ValueError, match="changes 2 letters"):
        formal_protocol._cs_event("vfdpxa", "VfdPxa")


@pytest.mark.spec("VM-11-007")
def test_a_reference_module_with_no_transitions_is_refused() -> None:
    empty = ModuleType("empty_reference_model")
    with pytest.raises(ValueError, match="states no RM transition"):
        formal_protocol._legacy_transitions(FormalModel.RM, empty)


def _moves(model: FormalModel) -> set[tuple[str, str]]:
    return {
        (m.source.code, m.dest.code)
        for m in formal_transitions()
        if m.source.model is model
    }


@pytest.mark.spec("VM-11-007")
def test_the_formal_rm_moves_are_the_reference_models() -> None:
    assert _moves(FormalModel.RM) == {
        ("S", "R"),
        ("R", "I"),
        ("R", "V"),
        ("I", "V"),
        ("V", "D"),
        ("A", "D"),
        ("V", "A"),
        ("D", "A"),
        ("R", "C"),
        ("I", "C"),
        ("D", "C"),
        ("A", "C"),
    }


@pytest.mark.spec("VM-11-007")
def test_the_formal_em_moves_are_the_reference_models() -> None:
    assert _moves(FormalModel.EM) == {
        ("N", "P"),
        ("P", "P"),
        ("P", "N"),
        ("N", "N"),
        ("P", "A"),
        ("R", "A"),
        ("A", "R"),
        ("R", "R"),
        ("A", "X"),
        ("R", "X"),
    }


@pytest.mark.spec("VM-11-007")
def test_the_formal_cs_model_has_its_58_moves() -> None:
    assert len(_moves(FormalModel.CS)) == 58


@pytest.mark.spec("VM-11-007")
def test_a_state_with_two_one_letter_codes_is_refused() -> None:
    class _Doubled(StrEnum):
        ON = "ON"
        O = ON  # noqa: E741
        N = ON

    with pytest.raises(ValueError, match="2 single-letter codes"):
        formal_code(_Doubled.ON)


@pytest.mark.spec("VM-11-008")
def test_every_rm_em_vf_d_and_pxa_state_has_a_formal_counterpart(
    graph: Graph,
) -> None:
    for machine in ProtocolMachine:
        table = machine_table(machine)
        for state in table.states:
            linked = _counterparts(graph, state_iri(machine, state))
            if machine is ProtocolMachine.PEC:
                assert not linked, (machine, state)
            else:
                assert linked, (machine, state)


@pytest.mark.spec("VM-11-008")
def test_an_rm_state_is_its_own_formal_state(graph: Graph) -> None:
    assert _counterparts(
        graph, state_iri(ProtocolMachine.RM, RM.ACCEPTED)
    ) == {"formal-RM-state-A"}


@pytest.mark.spec("VM-11-008")
def test_a_vf_state_is_part_of_each_cs_state_that_contains_it() -> None:
    table = machine_table(ProtocolMachine.VF)
    states = state_counterparts(table, CS_vf.Vf)
    assert {s.code[:2] for s in states} == {"Vf"}
    assert len(states) == 8
    d_states = state_counterparts(machine_table(ProtocolMachine.D), CS_d.D)
    assert {s.code[:3] for s in d_states} == {"VFD"}


@pytest.mark.spec("VM-11-008")
def test_a_transition_links_to_the_formal_moves_it_is_part_of(
    graph: Graph,
) -> None:
    rm_receive = MachineTransition(
        trigger=RM_Trigger.RECEIVE, source=RM.START, dest=RM.RECEIVED
    )
    term = transition_iri(ProtocolMachine.RM, rm_receive)
    assert _counterparts(graph, term) == {"formal-RM-transition-S-R"}

    vf = machine_table(ProtocolMachine.VF)
    moves = transition_counterparts(vf, CS_vf.vf, CS_vf.Vf)
    assert moves
    assert {m.event for m in moves} == {VF_Trigger.V.name}
    assert {(m.source.code[:3], m.dest.code[:3]) for m in moves} == {
        ("vfd", "Vfd")
    }
    # A pX state is ephemeral: the formal model's next move is P, not V.
    assert not [m for m in moves if m.source.code[3:5] == "pX"]


@pytest.mark.spec("VM-11-008")
def test_a_transition_the_formal_model_lacks_has_no_counterpart(
    graph: Graph,
) -> None:
    """EM's accept from PROPOSED to REVISE, with another proposal still
    open, goes beyond the formal EM model."""
    row = MachineTransition(
        trigger=EM_Trigger.ACCEPT, source=EM.PROPOSED, dest=EM.REVISE
    )
    assert not _counterparts(graph, transition_iri(ProtocolMachine.EM, row))


@pytest.mark.spec("VM-11-008")
def test_semantic_types_link_to_their_occasions_shorthands(
    graph: Graph,
) -> None:
    submit = semantic_type_iri(MessageSemantics.SUBMIT_REPORT)
    assert _counterparts(graph, submit) == {"formal-message-RS"}
    create = semantic_type_iri(MessageSemantics.CREATE_REPORT)
    assert not _counterparts(graph, create)


@pytest.mark.spec("VM-11-008")
def test_each_occasion_links_to_its_shorthand_and_no_other(
    graph: Graph,
) -> None:
    for entry in SEMANTIC_REGISTRY:
        for occasion in entry.occasions:
            linked = _counterparts(graph, occasion_iri(occasion))
            expected = (
                {f"formal-message-{occasion.shorthand}"}
                if occasion.shorthand is not None
                else set()
            )
            assert linked == expected, occasion.anchor


@pytest.mark.spec("VM-11-008")
def test_every_counterpart_is_a_formal_term_this_layer_declares(
    graph: Graph,
) -> None:
    formal = {
        term
        for kind in ("FormalMessage", "FormalState", "FormalTransition")
        for term in graph.subjects(RDF.type, VULTRON[kind])
    }
    targets = set(graph.objects(None, VULTRON.formalCounterpart))
    assert targets
    assert targets <= formal
