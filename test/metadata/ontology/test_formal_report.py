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
"""Tests for the beyond-the-formal-protocol report (ADR-0238, #7252 AC-2,
AC-3)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from rdflib import BNode, Graph, Literal
from rdflib.namespace import RDF, RDFS

from vultron.core.models.events.base import MessageSemantics
from vultron.metadata.ontology import cli
from vultron.metadata.ontology.formal_protocol import (
    build_formal_protocol_graph,
)
from vultron.metadata.ontology.formal_report import (
    ItemKind,
    items_beyond_formal,
    merged_graph,
    render_report,
)
from vultron.metadata.ontology.occasions import (
    build_occasion_graph,
    occasion_iri,
)
from vultron.metadata.ontology.sync import build_layer_graphs
from vultron.metadata.ontology.turtle import VULTRON
from vultron.semantic_registry import SEMANTIC_REGISTRY
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import Occasion


@pytest.fixture(scope="module")
def ontology() -> Graph:
    return merged_graph(build_layer_graphs())


def _entry(semantics: MessageSemantics) -> SemanticEntry:
    return next(e for e in SEMANTIC_REGISTRY if e.semantics is semantics)


def _occasion(anchor: str) -> Occasion:
    return next(
        o for e in SEMANTIC_REGISTRY for o in e.occasions if o.anchor == anchor
    )


def _names(graph: Graph, kind: ItemKind) -> set[str]:
    return {item.name for item in items_beyond_formal(graph)[kind]}


def _name(occasion: Occasion) -> str:
    return occasion_iri(occasion).removeprefix(str(VULTRON))


@pytest.mark.spec("VM-11-019")
def test_an_occasion_without_a_shorthand_is_reported_and_one_with_is_not(
    ontology: Graph,
) -> None:
    """AC-3, on the registry as it is."""
    with_shorthand = _occasion("report-submission")
    without = _occasion("create-report")
    assert with_shorthand.shorthand is not None
    assert without.shorthand is None
    reported = _names(ontology, ItemKind.OCCASION)
    assert _name(without) in reported
    assert _name(with_shorthand) not in reported


@pytest.mark.spec("VM-11-019")
def test_removing_an_occasions_shorthand_puts_it_in_the_report() -> None:
    """AC-3: the report follows the shorthand, not the occasion's name."""
    entry = _entry(MessageSemantics.SUBMIT_REPORT)
    (occasion,) = entry.occasions
    plain = occasion.model_copy(
        update={"shorthand": None, "heading": "Submit report"}
    )
    for occasions, reported in (((occasion,), False), ((plain,), True)):
        probe = replace(entry, occasions=occasions)
        graph = build_occasion_graph([probe]) + build_formal_protocol_graph(
            registry=[probe], tables=[]
        )
        assert (
            _name(occasion) in _names(graph, ItemKind.OCCASION)
        ) is reported


@pytest.mark.spec("VM-11-019")
def test_the_report_groups_every_kind(ontology: Graph) -> None:
    report = items_beyond_formal(ontology)
    assert list(report) == list(ItemKind)
    assert "create_report" in _names(ontology, ItemKind.SEMANTIC_TYPE)
    assert "submit_report" not in _names(ontology, ItemKind.SEMANTIC_TYPE)
    assert "PEC-state-INVITED" in _names(ontology, ItemKind.STATE)
    assert "RM-state-RECEIVED" not in _names(ontology, ItemKind.STATE)
    assert "EM-transition-PROPOSED-accept-REVISE" in _names(
        ontology, ItemKind.TRANSITION
    )
    assert "RM-transition-START-receive-RECEIVED" not in _names(
        ontology, ItemKind.TRANSITION
    )


@pytest.mark.spec("VM-11-019")
def test_the_dispatcher_fallbacks_are_not_reported(ontology: Graph) -> None:
    reported = _names(ontology, ItemKind.SEMANTIC_TYPE)
    assert MessageSemantics.UNKNOWN.value not in reported


@pytest.mark.spec("VM-11-019")
def test_an_evolved_occasion_says_so(ontology: Graph) -> None:
    items = items_beyond_formal(ontology)[ItemKind.OCCASION]
    fault = next(
        i for i in items if i.name == "occasion-create-processing-fault"
    )
    assert "evolved" in fault.detail
    assert "`create_processing_fault`" in fault.detail


def test_an_item_without_a_label_is_refused() -> None:
    graph = Graph()
    graph.add((VULTRON["x-state"], RDF.type, VULTRON.MachineState))
    with pytest.raises(ValueError, match="no rdfs:label"):
        items_beyond_formal(graph)


def test_an_occasion_without_a_semantic_type_is_refused() -> None:
    graph = Graph()
    term = VULTRON["occasion-x"]
    graph.add((term, RDF.type, VULTRON.Occasion))
    graph.add((term, RDFS.label, Literal("X")))
    with pytest.raises(TypeError, match="names no semantic type"):
        items_beyond_formal(graph)


def test_an_unnamed_item_is_refused() -> None:
    graph = Graph()
    graph.add((BNode(), RDF.type, VULTRON.MachineTransition))
    with pytest.raises(ValueError, match="unnamed MachineTransition"):
        items_beyond_formal(graph)


@pytest.mark.spec("VM-11-019")
def test_the_rendered_report_has_a_section_per_kind(ontology: Graph) -> None:
    text = render_report(ontology)
    for kind in ItemKind:
        assert f"\n## {kind.heading} (" in text
    assert "- `occasion-create-report` — " in text
    assert "None." in render_report(Graph())


@pytest.mark.spec("VM-11-019")
def test_an_em_move_sharing_a_formal_moves_ends_is_not_reported(
    ontology: Graph,
) -> None:
    """The known limitation: RM and EM moves match on source and
    destination alone, so a multi-proposal move is not reported."""
    reported = _names(ontology, ItemKind.TRANSITION)
    for name in (
        "EM-transition-PROPOSED-reject-PROPOSED",
        "EM-transition-REVISE-accept-REVISE",
        "EM-transition-REVISE-reject-REVISE",
    ):
        assert (VULTRON[name], RDF.type, VULTRON.MachineTransition) in ontology
        assert name not in reported
    assert "EM-transition-PROPOSED-accept-REVISE" in reported


@pytest.mark.spec("VM-11-019")
def test_the_rendered_report_states_its_known_limitation(
    ontology: Graph,
) -> None:
    text = render_report(ontology)
    assert "name no trigger" in text
    assert "is therefore not listed here" in text


@pytest.mark.spec("VM-11-020")
def test_the_report_command_writes_to_standard_output(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli.main(["--report"])
    out = capsys.readouterr().out
    assert out.startswith("# Implemented Beyond")
    assert "- `occasion-create-report` — " in out


@pytest.mark.spec("VM-11-020")
def test_the_report_command_writes_to_a_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "beyond.md"
    cli.main(["--report", str(path)])
    assert path.read_text(encoding="utf-8").startswith("# Implemented Beyond")
    assert f"Wrote {path}" in capsys.readouterr().out
