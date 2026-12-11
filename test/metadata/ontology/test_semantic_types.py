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
"""Tests for the ontology's semantic-type layer (ADR-0238, #6425 AC-2, AC-4)."""

from __future__ import annotations

import dataclasses
from enum import StrEnum
from typing import cast

import pytest
from rdflib import BNode, Graph, Literal
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS
from rdflib.term import Node

from vultron import semantic_registry
from vultron.core.models.events.base import MessageSemantics
from vultron.enums.object_types import VultronActorType
from vultron.metadata.msm.occasions.table import format_pattern
from vultron.metadata.ontology.semantic_types import (
    _PatternWriter,
    build_semantic_type_graph,
)
from vultron.metadata.ontology.turtle import AS, VULTRON, new_graph
from vultron.semantic_registry import SEMANTIC_REGISTRY, SemanticEntry
from vultron.semantic_registry._entry import DISPATCHER_FALLBACKS
from vultron.wire.as2.enums import (
    as_ObjectType as AOtype,
    as_TransitiveActivityType as TAtype,
)
from vultron.wire.as2.extractor._pattern import (
    ActivityPattern,
    InlineActivityObjectPattern,
    LedgerPositionReadPattern,
    ObjectForm,
)

pytestmark = pytest.mark.spec("VM-11-002")


@pytest.fixture(scope="module")
def graph() -> Graph:
    return build_semantic_type_graph()


def _only(graph: Graph, subject: Node, predicate: Node) -> Node:
    values = list(graph.objects(subject, predicate))
    assert len(values) == 1, (subject, predicate, values)
    return values[0]


def _type_name(graph: Graph, node: Node) -> str:
    """A type term as the pattern names it; the actor union is ``Actor``."""
    if isinstance(node, BNode):
        members = Collection(graph, _only(graph, node, OWL.unionOf))
        assert {str(m) for m in members} == {
            str(AS[str(kind)]) for kind in VultronActorType
        }
        return str(AOtype.ACTOR)
    for namespace in (VULTRON, AS):
        if str(node).startswith(str(namespace)):
            return str(node).removeprefix(str(namespace))
    raise AssertionError(f"{node} is in neither namespace")


def _read_back(graph: Graph, node: Node) -> str:
    """Rebuild a pattern node in ``format_pattern``'s notation."""
    assert (node, RDF.type, VULTRON.ActivityPattern) in graph
    text = _type_name(graph, _only(graph, node, VULTRON.activityType))
    if nested := list(graph.objects(node, VULTRON.objectPattern)):
        text += f"({_read_back(graph, nested[0])})"
    elif objects := list(graph.objects(node, VULTRON.objectType)):
        name = _type_name(graph, objects[0])
        form = graph.value(node, VULTRON.objectForm)
        if form == Literal(str(ObjectForm.PREVIEWED_REFERENCE)):
            name = f"{name} preview"
        elif form == Literal(str(ObjectForm.WHOLE_OBJECT)):
            name = f"whole {name}"
        if (status := graph.value(node, VULTRON.objectStatus)) is not None:
            name += f"{{status: {status}}}"
        text += f"({name})"
    qualifiers = []
    for slot in ("target", "origin", "context"):
        if nested := list(graph.objects(node, VULTRON[f"{slot}Pattern"])):
            qualifiers.append(f"{slot}={_read_back(graph, nested[0])}")
        elif named := list(graph.objects(node, VULTRON[f"{slot}Type"])):
            qualifiers.append(f"{slot}={_type_name(graph, named[0])}")
    return text + (f"[{', '.join(qualifiers)}]" if qualifiers else "")


def test_the_layer_declares_each_registry_semantic_type(graph: Graph) -> None:
    """AC-2: one semantic type per registry entry, and no other."""
    assert set(graph.subjects(RDF.type, VULTRON.SemanticType)) == {
        VULTRON[str(entry.semantics.value)] for entry in SEMANTIC_REGISTRY
    }


def test_every_message_semantics_value_is_a_semantic_type(
    graph: Graph,
) -> None:
    """The registry recognizes every ``MessageSemantics`` value, so the
    layer declares each one."""
    declared = set(graph.subjects(RDF.type, VULTRON.SemanticType))
    assert {VULTRON[str(member.value)] for member in MessageSemantics} == (
        declared
    )


@pytest.mark.parametrize(
    "entry",
    [e for e in SEMANTIC_REGISTRY if e.pattern is not None],
    ids=lambda e: e.semantics.name,
)
def test_each_semantic_type_carries_its_pattern(
    graph: Graph, entry: SemanticEntry
) -> None:
    """AC-2: the activity type and the object, target, origin and context
    the pattern requires, nested patterns and object form and status too."""
    assert entry.pattern is not None
    semantic_type = VULTRON[str(entry.semantics.value)]
    node = _only(graph, semantic_type, VULTRON.pattern)
    assert _read_back(graph, node) == format_pattern(entry.pattern)
    assert graph.value(semantic_type, RDFS.label) == Literal(
        entry.semantics.name
    )
    description = entry.pattern.description
    expected = Literal(" ".join(description.split())) if description else None
    assert graph.value(semantic_type, RDFS.comment) == expected


def test_the_reserved_values_are_marked_and_carry_no_pattern(
    graph: Graph,
) -> None:
    """AC-2: the two values for unrecognized activities are marked."""
    marked = set(graph.subjects(RDF.type, VULTRON.DispatcherFallback))
    assert marked == {VULTRON[str(s.value)] for s in DISPATCHER_FALLBACKS}
    assert len(marked) == 2
    for fallback in marked:
        assert list(graph.objects(fallback, VULTRON.pattern)) == []
    assert (
        VULTRON.DispatcherFallback,
        RDFS.subClassOf,
        VULTRON.SemanticType,
    ) in graph


def test_an_inline_activity_pattern_states_its_exclusions(
    graph: Graph,
) -> None:
    entries = [
        e
        for e in SEMANTIC_REGISTRY
        if isinstance(e.pattern, InlineActivityObjectPattern)
        and e.pattern.excluded_objects
    ]
    assert entries
    for entry in entries:
        assert isinstance(entry.pattern, InlineActivityObjectPattern)
        node = _only(
            graph, VULTRON[str(entry.semantics.value)], VULTRON.pattern
        )
        excluded = list(graph.objects(node, VULTRON.excludesObject))
        assert sorted(_read_back(graph, n) for n in excluded) == sorted(
            format_pattern(p) for p in entry.pattern.excluded_objects
        )


def test_a_ledger_position_read_requires_its_ledger_position(
    graph: Graph,
) -> None:
    entries = [
        e
        for e in SEMANTIC_REGISTRY
        if isinstance(e.pattern, LedgerPositionReadPattern)
    ]
    assert entries
    for entry in entries:
        node = _only(
            graph, VULTRON[str(entry.semantics.value)], VULTRON.pattern
        )
        assert list(graph.objects(node, VULTRON.requiresProperty)) == [
            VULTRON.ledgerPosition
        ]
        excluded = list(graph.objects(node, VULTRON.objectExcludesProperty))
        assert excluded == [AS["items"]]


def test_a_to_constraint_is_written_like_the_other_fields() -> None:
    """No registry pattern constrains ``to`` today; one that did is kept."""
    graph = new_graph()
    pattern = ActivityPattern(
        activity_=TAtype.OFFER, to_=AOtype.ACTOR, object_=AOtype.NOTE
    )
    node = _PatternWriter(graph).pattern_node(pattern)
    to = _only(graph, node, VULTRON.toType)
    assert _type_name(graph, to) == "Actor"
    assert _only(graph, node, VULTRON.objectType) == AS.Note


def test_a_type_that_is_no_term_is_refused() -> None:
    with pytest.raises(ValueError, match="'NoSuchType'"):
        _PatternWriter(new_graph()).type_node("NoSuchType")


class _ProbeSemantics(StrEnum):
    PROBE = "probe_semantic_type"


def _registry_with(
    monkeypatch: pytest.MonkeyPatch, *entries: SemanticEntry
) -> None:
    monkeypatch.setattr(
        semantic_registry, "SEMANTIC_REGISTRY", [*SEMANTIC_REGISTRY, *entries]
    )


def _probe_entry(pattern: ActivityPattern | None) -> SemanticEntry:
    template = next(e for e in SEMANTIC_REGISTRY if e.pattern is not None)
    return dataclasses.replace(
        template,
        semantics=cast(MessageSemantics, _ProbeSemantics.PROBE),
        pattern=pattern,
    )


def test_a_semantic_type_added_to_the_registry_joins_the_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC-4: a new registry entry is in the layer, with no generator edit."""
    pattern = ActivityPattern(
        activity_=TAtype.FLAG, object_=AOtype.NOTE, target_=AOtype.ACTOR
    )
    _registry_with(monkeypatch, _probe_entry(pattern))
    graph = build_semantic_type_graph()
    probe = VULTRON[_ProbeSemantics.PROBE.value]
    assert (probe, RDF.type, VULTRON.SemanticType) in graph
    node = _only(graph, probe, VULTRON.pattern)
    assert _read_back(graph, node) == "Flag(Note)[target=Actor]"


def test_an_unknown_pattern_subclass_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A subclass may match on more than its fields; the layer does not
    write it as a plain pattern without knowing how."""

    class _UnstatedPattern(ActivityPattern):
        pass

    _registry_with(
        monkeypatch, _probe_entry(_UnstatedPattern(activity_=TAtype.FLAG))
    )
    with pytest.raises(TypeError, match="_UnstatedPattern"):
        build_semantic_type_graph()


def test_an_entry_without_a_pattern_must_be_a_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _registry_with(monkeypatch, _probe_entry(None))
    with pytest.raises(ValueError, match="PROBE has no pattern"):
        build_semantic_type_graph()


def test_a_pattern_description_becomes_one_line_comment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The comment is the pattern's description with its whitespace runs,
    line breaks included, collapsed to single spaces."""
    pattern = ActivityPattern(
        activity_=TAtype.FLAG, description="  A flag\n   on a   note. "
    )
    _registry_with(monkeypatch, _probe_entry(pattern))
    probe = VULTRON[_ProbeSemantics.PROBE.value]
    comment = build_semantic_type_graph().value(probe, RDFS.comment)
    assert comment == Literal("A flag on a note.")
