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
"""Tests for the ontology's object layer (ADR-0238, #7249 AC-1, AC-4)."""

from __future__ import annotations

from collections.abc import Callable
from enum import Enum
from typing import Literal

import pytest
from pydantic import BaseModel, Field, model_serializer
from rdflib import Graph, URIRef
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS, XSD
from rdflib.term import Node

from test.support.as2_ontology import pinned_ontology_supertypes
from vultron.core.models.actor import VultronOrganization, VultronPerson
from vultron.core.models.base import PropertyValueKind, vultron_property
from vultron.core.models.case.vulnerability_case import VulnerabilityCase
from vultron.core.models.case_participant.participant import CaseParticipant
from vultron.core.models.dimensions import _ScalarDimension
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.multikey import Multikey
from vultron.core.models.report import VulnerabilityReport
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.metadata.ontology import objects
from vultron.metadata.ontology.layer import declared_terms
from vultron.metadata.ontology.objects import (
    LAYER,
    build_object_graph,
    domain_object_classes,
    field_property,
    stated_fields,
)
from vultron.metadata.ontology.objects.ranges import Range
from vultron.metadata.ontology.turtle import AS, VULTRON
from vultron.metadata.ontology.wire_terms import build_wire_term_graph
from vultron.metadata.wire_context import sync

pytestmark = pytest.mark.spec("VM-11-005")


@pytest.fixture(scope="module")
def graph() -> Graph:
    return build_object_graph()


def _ranges(graph: Graph, cls_node: URIRef) -> dict[Node, Node]:
    """Each property restricted on *cls_node*, with its range."""
    found: dict[Node, Node] = {}
    for restriction in graph.objects(cls_node, RDFS.subClassOf):
        prop = graph.value(restriction, OWL.onProperty)
        values = graph.value(restriction, OWL.allValuesFrom)
        if prop is not None and values is not None:
            assert prop not in found, f"{prop} is restricted twice"
            found[prop] = values
    return found


def _listed(graph: Graph, node: Node, predicate: URIRef) -> list[Node]:
    head = graph.value(node, predicate)
    assert head is not None, f"{node} has no {predicate}"
    return list(Collection(graph, head))


def test_the_domain_objects_are_the_core_models_vultron_owns() -> None:
    """AC-1: typed and untyped domain models are in; AS2-typed and other
    vocabularies' models are not."""
    classes = set(domain_object_classes().values())
    assert {
        VulnerabilityCase,
        VulnerabilityReport,
        CaseParticipant,
        EmbargoEvent,
        LedgerPosition,
    } <= classes
    assert VultronPerson not in classes
    assert Multikey not in classes


@pytest.mark.spec("VM-11-009")
def test_the_layer_declares_only_the_untyped_models(graph: Graph) -> None:
    """A typed model's class is the wire-term layer's; the object layer
    declares no term that layer declares."""
    untyped = {
        node
        for node, cls in domain_object_classes().items()
        if node not in {VULTRON[t] for t in sync.vultron_context_terms()}
    }
    assert VULTRON.LedgerPosition in untyped
    assert declared_terms(graph) == untyped
    assert not declared_terms(graph) & declared_terms(build_wire_term_graph())
    for node in untyped:
        assert (node, RDF.type, OWL.Class) in graph


def test_every_stated_field_is_a_restriction_on_its_class(
    graph: Graph,
) -> None:
    """AC-1: each field a domain model adds or narrows is stated."""
    checked = 0
    for node, cls in domain_object_classes().items():
        ranges = _ranges(graph, node)
        for name, info in stated_fields(cls):
            assert field_property(cls, name, info) in ranges, (
                f"{cls.__qualname__}.{name}"
            )
            checked += 1
    assert checked


def test_a_vultron_property_on_an_as2_typed_model_is_stated(
    graph: Graph,
) -> None:
    """An actor is an AS2 class, but the Vultron property it adds is
    stated on that class; its AS2 and other-vocabulary fields are not."""
    for node in (AS.Person, AS.Organization, AS.Service):
        assert _ranges(graph, node) == {
            VULTRON.embargoPolicy: VULTRON.EmbargoPolicy
        }
    assert not _ranges(graph, AS.Object)


def test_two_models_of_one_as2_class_share_one_restriction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Models that name one AS2 class merge their Vultron properties into
    one restriction per property."""
    monkeypatch.setattr(
        objects,
        "as2_typed_core_models",
        lambda: {AS.Person: [VultronPerson, VultronOrganization]},
    )
    assert _ranges(build_object_graph(), AS.Person) == {
        VULTRON.embargoPolicy: VULTRON.EmbargoPolicy
    }


def test_an_inherited_as2_field_is_left_to_as2(graph: Graph) -> None:
    ranges = _ranges(graph, VULTRON.VulnerabilityCase)
    assert AS.tag not in ranges
    assert (VULTRON.VulnerabilityCase, RDFS.subClassOf, AS.Object) in graph


@pytest.mark.parametrize(
    ("cls_node", "prop", "expected"),
    [
        (
            VULTRON.VulnerabilityCase,
            VULTRON.caseParticipants,
            VULTRON.CaseParticipant,
        ),
        (
            VULTRON.VulnerabilityCase,
            VULTRON.ledgerPosition,
            VULTRON.LedgerPosition,
        ),
        (VULTRON.VulnerabilityCase, VULTRON.parentCases, OWL.Thing),
        (VULTRON.VulnerabilityCase, VULTRON.genesisHash, XSD.string),
        (VULTRON.CaseLedgerEntry, VULTRON.payloadSnapshot, RDF.JSON),
        (VULTRON.CaseLedgerEntry, VULTRON.logIndex, XSD.integer),
        (VULTRON.CaseLedgerEntry, VULTRON.logObjectId, OWL.Thing),
        (VULTRON.CaseLedgerEntry, AS.context, OWL.Thing),
        (VULTRON.CaseParticipant, VULTRON.joined, XSD.boolean),
        (VULTRON.CaseProposal, AS.object, VULTRON.VulnerabilityReport),
        (VULTRON.EmbargoPolicy, VULTRON.preferredDuration, XSD.duration),
        (VULTRON.LedgerPosition, VULTRON.entryHash, XSD.string),
        (VULTRON.VulnerabilityReport, AS.attachment, OWL.Thing),
    ],
)
def test_a_field_ranges_over_its_type(
    graph: Graph, cls_node: URIRef, prop: URIRef, expected: URIRef
) -> None:
    assert _ranges(graph, cls_node)[prop] == expected


def test_an_enumeration_ranges_over_its_values(graph: Graph) -> None:
    values = _ranges(graph, VULTRON.EmbargoConsent)[VULTRON.state]
    assert (values, RDF.type, RDFS.Datatype) in graph
    assert [str(v) for v in _listed(graph, values, OWL.oneOf)] == [
        state.value for state in EmbargoConsentState
    ]


def test_a_state_dimension_ranges_over_its_state_names(graph: Graph) -> None:
    values = _ranges(graph, VULTRON.ParticipantStatus)[VULTRON.rmState]
    assert [str(v) for v in _listed(graph, values, OWL.oneOf)] == [
        state.name for state in RM
    ]


def test_a_union_of_models_is_an_owl_union(graph: Graph) -> None:
    values = _ranges(graph, VULTRON.EmbargoTermination)[VULTRON.cause]
    assert (values, RDF.type, OWL.Class) in graph
    assert VULTRON.FixReadyCause in _listed(graph, values, OWL.unionOf)


def test_two_fields_under_one_property_share_one_range(graph: Graph) -> None:
    """A preview's ``name`` and ``nameMap`` are both ``as:name``: one
    restriction holds what either holds, the marker included."""
    values = _ranges(graph, VULTRON.CasePreview)[AS.name]
    assert set(_listed(graph, values, OWL.unionOf)) == {
        VULTRON.Redacted,
        RDF.langString,
        XSD.string,
    }
    # Objects and literals together: no OWL 2 DL class, so left untyped.
    assert graph.value(values, RDF.type) is None


def test_a_withheld_reference_is_a_resource_or_the_marker(
    graph: Graph,
) -> None:
    values = _ranges(graph, VULTRON.CasePreview)[VULTRON.parentCases]
    assert set(_listed(graph, values, OWL.unionOf)) == {
        OWL.Thing,
        VULTRON.Redacted,
    }


def test_every_as2_term_the_layer_names_is_an_as2_term(graph: Graph) -> None:
    """A property is an AS2 context term, and a class an AS2 ontology class,
    so a field the AS2 vocabulary lacks cannot hide under ``as:``."""
    properties = {str(t.iri) for t in objects.as2_terms().values()}
    named_properties = {
        str(p)
        for p in graph.objects(None, OWL.onProperty)
        if str(p).startswith(str(AS))
    }
    assert named_properties
    assert named_properties <= properties
    classes = {str(AS[name]) for name in pinned_ontology_supertypes()}
    named_classes = {
        str(o)
        for predicate in (OWL.allValuesFrom, RDF.first, RDFS.subClassOf)
        for o in graph.objects(None, predicate)
        if isinstance(o, URIRef) and str(o).startswith(str(AS))
    }
    assert named_classes
    assert named_classes <= classes


class _ProbeNested(BaseModel):
    """A nested value a probe type holds."""

    probe_count: int = Field(
        default=0,
        serialization_alias="probeCount",
        json_schema_extra=vultron_property(
            "A probe count", PropertyValueKind.PLAIN
        ),
    )


class _ProbeWireType(BaseModel):
    """A core class a registry gains, as a new domain object would be."""

    type_: Literal["ProbeWireType"] = Field(
        default="ProbeWireType", serialization_alias="type"
    )
    probe_value: str = Field(
        default="",
        serialization_alias="probeValue",
        json_schema_extra=vultron_property(
            "A probe property", PropertyValueKind.PLAIN
        ),
    )
    probe_nested: _ProbeNested | None = Field(
        default=None,
        serialization_alias="probeNested",
        json_schema_extra=vultron_property(
            "A probe nested value", PropertyValueKind.PLAIN
        ),
    )


# The walks keep only classes defined under the core models.
_ProbeWireType.__module__ = "vultron.core.models.probe"
_ProbeNested.__module__ = "vultron.core.models.probe"


def test_a_field_added_to_a_core_model_joins_the_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC-4: a model's new field, and the model it holds, appear with no
    edit to the generator."""
    monkeypatch.setitem(sync.WIRE_TYPE_MAP, "ProbeWireType", _ProbeWireType)
    probed = build_object_graph()
    ranges = _ranges(probed, VULTRON.ProbeWireType)
    assert ranges[VULTRON.probeValue] == XSD.string
    assert ranges[VULTRON.probeNested] == VULTRON["_ProbeNested"]
    assert (VULTRON["_ProbeNested"], RDF.type, OWL.Class) in probed
    assert _ranges(probed, VULTRON["_ProbeNested"])[VULTRON.probeCount] == (
        XSD.integer
    )
    assert "vultron:probeValue" in LAYER.render(probed)


class _ProbeUnknownType(BaseModel):
    type_: Literal["ProbeUnknownType"] = Field(
        default="ProbeUnknownType", serialization_alias="type"
    )
    probe_bytes: bytes = Field(
        default=b"",
        serialization_alias="probeBytes",
        json_schema_extra=vultron_property(
            "A probe of a type with no rule", PropertyValueKind.PLAIN
        ),
    )


_ProbeUnknownType.__module__ = "vultron.core.models.probe"


def test_a_type_with_no_range_rule_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(
        sync.WIRE_TYPE_MAP, "ProbeUnknownType", _ProbeUnknownType
    )
    with pytest.raises(ValueError, match=r"_ProbeUnknownType\.probe_bytes"):
        build_object_graph()


class _ProbeUntermedType(BaseModel):
    type_: Literal["ProbeUntermedType"] = Field(
        default="ProbeUntermedType", serialization_alias="type"
    )
    probe_untermed: str = Field(
        default="", serialization_alias="probeUntermed"
    )


_ProbeUntermedType.__module__ = "vultron.core.models.probe"


def test_a_field_with_no_term_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A field that is neither a Vultron property nor an AS2 term is
    refused, not written under ``as:``."""
    monkeypatch.setitem(
        sync.WIRE_TYPE_MAP, "ProbeUntermedType", _ProbeUntermedType
    )
    with pytest.raises(ValueError, match=r"probeUntermed.*VM-10-007"):
        build_object_graph()


def test_two_models_named_alike_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    twin = type("LedgerPosition", (LedgerPosition,), {})
    twin.__module__ = "vultron.core.models.probe"
    walked = sync.wire_field_classes()
    monkeypatch.setattr(sync, "wire_field_classes", lambda: [*walked, twin])
    with pytest.raises(ValueError, match="would be one ontology class"):
        domain_object_classes()


def test_a_float_is_an_xsd_double() -> None:
    collected = Range("probe")
    collected.add(float)
    assert collected.members(reference=False).datatypes == {XSD.double}


class _ProbeFloats(Enum):
    HALF = 0.5


def test_an_enumeration_of_other_values_is_refused() -> None:
    with pytest.raises(TypeError, match="neither a string nor an integer"):
        Range("probe").add(_ProbeFloats)


class _ProbeDimension(_ScalarDimension):
    state: int = 0


def test_a_dimension_whose_state_is_no_enumeration_is_refused() -> None:
    with pytest.raises(TypeError, match="is not an enumeration"):
        Range("probe").add(_ProbeDimension)


def test_a_special_form_with_no_rule_is_refused() -> None:
    with pytest.raises(ValueError, match="has no range rule"):
        Range("probe").add(Callable[[], None])


def test_a_field_that_admits_nothing_is_refused() -> None:
    collected = Range("probe")
    collected.add(None)
    with pytest.raises(ValueError, match="admits no value"):
        collected.members(reference=False)


def test_an_inherited_twin_joins_a_narrowed_field(graph: Graph) -> None:
    """A product narrows ``name`` but inherits ``nameMap``: ``as:name``
    holds either, a union of literals only, so an ``rdfs:Datatype``."""
    values = _ranges(graph, VULTRON.Product)[AS.name]
    assert (values, RDF.type, RDFS.Datatype) in graph
    assert set(_listed(graph, values, OWL.unionOf)) == {
        RDF.langString,
        XSD.string,
    }
    summary = _ranges(graph, VULTRON.CasePreview)[AS.summary]
    assert XSD.string in _listed(graph, summary, OWL.unionOf)


def test_a_variable_length_tuple_holds_its_items() -> None:
    collected = Range("probe")
    collected.add(tuple[int, ...])
    assert collected.members(reference=False).datatypes == {XSD.integer}


class _ProbeOneValue(BaseModel):
    """A model that serializes as one value but is no state dimension."""

    value: int = 0

    @model_serializer
    def _bare(self) -> int:
        return self.value


def test_a_one_value_model_with_no_rule_is_refused() -> None:
    with pytest.raises(ValueError, match="has no range rule"):
        Range("probe").add(_ProbeOneValue)
