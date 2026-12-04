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
"""Tests for the generated ``docs/ns/context.jsonld`` (#2943, VM-10-001/002)."""

import json
import re
from pathlib import Path

import pytest
from pydantic import BaseModel, Field
from pydantic.fields import FieldInfo

from vultron.core.models.base import (
    PropertyValueKind,
    VultronPropertyDeclaration,
    vultron_property,
)
from vultron.core.models.case_reference import (
    CASE_REFERENCE_REL_VOCABULARY,
    CVE_REFERENCE_TAG_RELS,
)
from vultron.core.models.dimensions import EmDimension
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    FixReadyCause,
    ThreatSignalCause,
)
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.vulnerability_item import (
    VulnerabilityItemId,
    VulnerabilityItemNote,
)
from vultron.metadata.base import repo_root
from vultron.metadata.wire_context import sync
from vultron.metadata.wire_context.sync import (
    CONTEXT_JSONLD_PATH,
    NS_INDEX_PATH,
    RDFS_SUBCLASS_OF,
    WRITE_COMMAND,
    _all_object_subclasses,
    _concrete_type_value,
    _term_definition,
    as2_term_values,
    build_context_document,
    is_stale,
    render_context_json,
    render_property_table,
    vultron_context_terms,
    vultron_property_terms,
    vultron_subtype_statements,
    wire_field_classes,
    wire_name,
    write_context,
)
from vultron.wire.as2.vocab.base.base import (
    ACTIVITY_STREAMS_NS,
    VULTRON_NS_URI,
)
from vultron.wire.as2.vocab.base.enums import VocabNamespace
from vultron.wire.as2.vocab.base.registry import WIRE_TYPE_MAP


def _ns_page_section(heading: str) -> str:
    """The text of ``docs/ns/index.md``'s ``## <heading>`` section."""
    page = (repo_root() / "docs/ns/index.md").read_text(encoding="utf-8")
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)",
        page,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert match, f"docs/ns/index.md has no '## {heading}' section"
    return match.group(1)


def _committed_context() -> dict:
    path = repo_root() / CONTEXT_JSONLD_PATH
    parsed: dict = json.loads(path.read_text(encoding="utf-8"))
    return parsed


def _term_block(document: dict) -> dict[str, str]:
    """Return the ``vultron:``-prefixed term-mapping object of ``@context``."""
    context = document["@context"]
    assert isinstance(context, list)
    term_block: dict[str, str] = context[1]
    return term_block


def test_committed_context_is_not_stale() -> None:
    """AC-2: the committed file matches what the generator produces.

    This is the drift guard. It runs in the ordinary unit suite (and via
    ``wire-context --check`` in pre-commit/CI), so adding, removing, or
    re-annotating a Vultron-namespace wire type without regenerating goes red.
    """
    assert not is_stale(), (
        f"{CONTEXT_JSONLD_PATH} is out of sync with the wire vocabulary — "
        f"run '{WRITE_COMMAND}'."
    )


def test_as2_namespace_import_is_first() -> None:
    """AC-4: the AS2 namespace import stays first in the ``@context`` array."""
    context = build_context_document()["@context"]
    assert isinstance(context, list)
    assert context[0] == ACTIVITY_STREAMS_NS
    assert _term_block({"@context": context})["vultron"] == VULTRON_NS_URI


def test_every_vultron_type_resolves_through_context() -> None:
    """AC-5: every Vultron-namespace wire type has a term in the context.

    Enumerated straight from the class annotations, independently of the
    generator's own term collection, so the two must agree.
    """
    committed_terms = _term_block(_committed_context())
    for cls in _all_object_subclasses():
        if getattr(cls, "_vocab_ns", None) is not VocabNamespace.VULTRON:
            continue
        value = _concrete_type_value(cls)
        if value is None:
            continue
        assert value in committed_terms, (
            f"{cls.__name__} emits Vultron type {value!r} but no context term "
            f"resolves it — run '{WRITE_COMMAND}'."
        )
        assert committed_terms[value] == f"vultron:{value}"


def test_as2_term_set_excludes_vultron_terms() -> None:
    """The AS2 term set must not be the whole wire registry.

    ``WIRE_TYPE_MAP`` keys every wire type, Vultron ones included, so using it
    as the "is this an AS2 term?" oracle skips every registered class and makes
    the guard below vacuous.  Provenance comes from the defining module
    instead; this test pins that distinction so the shortcut cannot come back.
    """
    as2_terms = as2_term_values()
    for vultron_term in (
        "VulnerabilityCase",
        "CaseParticipant",
        "EmbargoEvent",
    ):
        assert vultron_term in WIRE_TYPE_MAP
        assert vultron_term not in as2_terms
    assert "Note" in as2_terms  # a real AS2 term is still present


def test_non_as2_wire_types_are_annotated_vultron() -> None:
    """AC-6: any wire type whose ``type`` value is not an AS2 term is VULTRON.

    Guards the mis-annotation the issue found (``as_EmbargoEvent`` inheriting
    ``_vocab_ns = AS`` from ``as_Event``): a Vultron-specific type left
    annotated ``AS`` would be silently dropped from the generated context.
    """
    as2_terms = as2_term_values()
    # The guard is only meaningful if Vultron types actually reach the check.
    assert as2_terms, "AS2 term set is empty — the oracle is broken"
    reached = 0
    offenders = []
    for cls in _all_object_subclasses():
        value = _concrete_type_value(cls)
        if value is None or value in as2_terms:
            continue
        reached += 1
        if getattr(cls, "_vocab_ns", None) is not VocabNamespace.VULTRON:
            offenders.append(f"{cls.__name__} (type={value!r})")
    assert not offenders, (
        "these wire classes carry a non-AS2 type but are not annotated "
        f"VocabNamespace.VULTRON, so they miss the context: {offenders}"
    )
    # Without this the assertion above can pass by examining nothing at all.
    # Core-registered terms (ADR-0099) never reach the annotation check, so the
    # floor is the terms the remaining wire classes contribute.
    annotated_terms = len(vultron_context_terms()) - len(
        _core_registered_vultron_terms()
    )
    failure = (
        f"only {reached} Vultron-typed classes reached the annotation check, "
        f"fewer than the {annotated_terms} annotation-sourced terms — the "
        "AS2 term set is over-broad and the guard is silently vacuous"
    )
    assert annotated_terms > 0, failure
    assert reached >= annotated_terms, failure


def _core_registered_vultron_terms() -> set[str]:
    """Non-AS2 ``type`` values of core classes registered in WIRE_TYPE_MAP."""
    as2_terms = as2_term_values()
    return {
        value
        for cls in WIRE_TYPE_MAP.values()
        if cls.__module__.startswith("vultron.core.models")
        and (value := _concrete_type_value(cls)) is not None
        and value not in as2_terms
    }


def test_core_registered_types_resolve_through_context() -> None:
    """Collapsed ``as_*`` aliases keep their context terms (ARCH-25-003, ADR-0099).

    A paired wire class is now an alias of its core class, which is not an
    ``as_Object`` subclass and carries no ``_vocab_ns``.  Enumerating only
    annotated wire classes silently dropped nine terms from the normative
    context; this pins that every such core type still resolves.
    """
    committed_terms = _term_block(_committed_context())
    core_terms = _core_registered_vultron_terms()
    for term in (
        "CaseParticipant",
        "VulnerabilityItem",
        "VulnerabilityReport",
        "ParticipantStatus",
    ):
        assert term in core_terms
    missing = sorted(t for t in core_terms if t not in committed_terms)
    assert not missing, (
        f"core types {missing} are registered on the wire but no context "
        f"term resolves them — run '{WRITE_COMMAND}'."
    )
    assert "Person" not in core_terms  # an AS2 term is not re-declared


def test_enumeration_ignores_classes_defined_outside_the_vocab_package() -> (
    None
):
    """A test-defined wire subclass must not leak into enumeration.

    ``as_Object.__subclasses__()`` is a live graph: a class declared inside a
    test function joins it and cannot be removed by deleting its registry
    entries (``test_wire_base_hierarchy`` does exactly that).  Such a leak both
    failed this module's annotation guard spuriously and — when annotated
    VULTRON — injected a bogus term into the *normative* artifact.
    """
    from typing import Literal
    from unittest.mock import patch

    from pydantic import Field

    from vultron.wire.as2.vocab.base.registry import VOCABULARY, WIRE_TYPE_MAP
    from vultron.wire.as2.vocab.objects.base import as_VultronObject

    before = vultron_context_terms()

    # The registries are restored, so the probe owns no key past this test
    # (#3592).
    with patch.dict(WIRE_TYPE_MAP), patch.dict(VOCABULARY):

        class as_LeakProbe(as_VultronObject):
            type_: Literal["LeakProbe"] = Field(
                default="LeakProbe",
                validation_alias="type",
                serialization_alias="type",
            )

    assert as_LeakProbe not in _all_object_subclasses()
    assert "LeakProbe" not in vultron_context_terms()
    assert vultron_context_terms() == before
    assert not is_stale()


def test_generator_terms_match_committed_terms() -> None:
    """The generator's term set equals the committed term set (sans prefix)."""
    committed = _term_block(_committed_context())
    committed.pop("vultron")
    assert committed == vultron_context_terms() | vultron_property_terms()


def test_refuse_is_declared_a_subclass_of_reject() -> None:
    """The committed ``@graph`` says ``vultron:Refuse rdfs:subClassOf as:Reject``.

    ADR-0196's validation: the one supertype declaration on ``as_Refuse``
    feeds the context document, beside the ``@context`` it leaves unchanged.
    """
    document = _committed_context()

    assert {
        "@id": "vultron:Refuse",
        RDFS_SUBCLASS_OF: {"@id": "as:Reject"},
    } in document["@graph"]
    assert _term_block(document)["Refuse"] == "vultron:Refuse"


def test_every_declared_supertype_has_one_subclass_statement() -> None:
    """Each class's supertype declaration is one ``@graph`` statement.

    A wire class's ``_as2_core_supertype`` and a core class's
    ``_as2_core_supertype_term`` (``EmbargoEvent``, ADR-0201).  Enumerated
    straight from the class declarations, independently of the generator, so
    a subclass that inherits ``as_Refuse``'s declaration and type (the
    refusal notice's shape) adds no second statement.
    """
    declared = {
        value: _concrete_type_value(supertype)
        for cls in _all_object_subclasses()
        if (supertype := getattr(cls, "_as2_core_supertype", None))
        and (value := _concrete_type_value(cls)) is not None
    }
    declared |= {
        value: term
        for cls in WIRE_TYPE_MAP.values()
        if isinstance(
            term := getattr(cls, "_as2_core_supertype_term", None), str
        )
        and (value := _concrete_type_value(cls)) is not None
    }
    assert declared["EmbargoEvent"] == "Event"
    graph = build_context_document()["@graph"]
    assert isinstance(graph, list)

    assert declared == vultron_subtype_statements()
    assert len(graph) == len(declared)
    assert {
        entry["@id"]: entry[RDFS_SUBCLASS_OF]["@id"] for entry in graph
    } == {f"vultron:{k}": f"as:{v}" for k, v in declared.items()}


@pytest.mark.spec("EMB-13-010")
def test_an_embargos_termination_is_a_declared_vultron_property() -> None:
    """The ended embargo's ``termination`` resolves, and the retired
    ``Remove``'s ``terminationCause`` no longer does (ADR-0203, #4857).

    Each is a Vultron property, not an AS2 one, so a receiver resolves it
    only through the Vultron context.
    """
    terms = vultron_property_terms()
    assert terms["termination"] == "vultron:termination"
    assert terms["cause"] == "vultron:cause"
    assert terms["causedBy"] == {"@id": "vultron:causedBy", "@type": "@id"}
    assert "terminationCause" not in terms
    committed = _term_block(_committed_context())
    assert committed["termination"] == "vultron:termination"
    assert "terminationCause" not in committed
    # A property is not a type, so the type-term guards above do not see it.
    assert "termination" not in vultron_context_terms()


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        (
            FieldInfo(alias="inAlias", serialization_alias="outAlias"),
            "outAlias",
        ),
        (FieldInfo(alias="inAlias"), "inAlias"),
        (FieldInfo(), "field_name"),
    ],
    ids=["serialization-alias", "alias", "name"],
)
def test_a_property_term_is_the_field_wire_name(
    info: FieldInfo, expected: str
) -> None:
    """A marked field's term is the name it travels under."""
    assert wire_name("field_name", info) == expected


def test_render_is_deterministic_and_sorted() -> None:
    """Rendering twice is byte-identical and terms are alphabetically ordered."""
    assert render_context_json() == render_context_json()
    terms = list(vultron_context_terms())
    assert terms == sorted(terms)


def test_namespace_index_page_lists_exactly_the_generated_terms() -> None:
    """``docs/ns/index.md``'s "Declared types" table matches the context.

    The page is the human-readable face of the normative artifact, and its table
    is hand-maintained — so unlike ``context.jsonld`` itself, nothing stopped it
    from advertising a term the namespace does not declare. It listed
    ``VulnerabilityCaseStub`` until #2982: the stub emits
    ``type: "VulnerabilityCase"``, so it has no term of its own, and a receiver
    trusting the page would have expected ``vultron:VulnerabilityCaseStub`` to
    resolve.
    """
    page = _ns_page_section("Declared types") + _ns_page_section(
        "Declared properties"
    )
    rows = re.findall(r"^\|\s*`(\w+)`\s*\|", page, flags=re.MULTILINE)
    terms = set(vultron_context_terms()) | set(vultron_property_terms())

    assert rows, "found no 'Declared types' rows in docs/ns/index.md"
    assert set(rows) == terms, (
        "docs/ns/index.md's declared-term tables disagree with the generated "
        f"context. Only on the page: {sorted(set(rows) - terms)}; "
        f"only in the context: {sorted(terms - set(rows))}. "
        f"Regenerate with '{WRITE_COMMAND}' and update the tables to match."
    )


def test_namespace_index_page_names_each_types_supertype() -> None:
    """The "Subtype of" column names exactly the generated supertypes.

    A type row names ``as:<T>`` when the context declares it a subclass of
    ``as:<T>``, and ``—`` otherwise, so the page cannot advertise a subtype
    the document does not state, or hide one it does.
    """
    rows = re.findall(
        r"^\|\s*`(\w+)`\s*\|\s*([^|]+?)\s*\|",
        _ns_page_section("Declared types"),
        flags=re.MULTILINE,
    )
    assert rows, "found no 'Declared types' rows in docs/ns/index.md"

    stated = {term: cell for term, cell in rows if cell != "—"}

    assert stated == {
        term: f"`as:{parent}`"
        for term, parent in vultron_subtype_statements().items()
    }


def test_namespace_index_page_lists_exactly_the_reference_rel_values() -> None:
    """``docs/ns/index.md``'s "Link relation types" table matches the code.

    The table tells a receiver which ``rel`` values a case reference's Link
    may carry (CM-05-012); a value the page names and the model refuses, or
    the reverse, would mislead it.
    """
    section = _ns_page_section("Link relation types")
    rows = re.findall(
        r"^\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|", section, flags=re.MULTILINE
    )
    assert rows, "found no 'Link relation types' rows in docs/ns/index.md"
    assert dict(rows) == {
        rel: tag for tag, rel in CVE_REFERENCE_TAG_RELS.items()
    }
    assert {rel for rel, _ in rows} == CASE_REFERENCE_REL_VOCABULARY


# --- Typed property terms and the nested-model walk (VM-10-007, VM-10-010) ---


@pytest.mark.spec("VM-10-010")
@pytest.mark.parametrize(
    ("kind", "items", "expected"),
    [
        (PropertyValueKind.PLAIN, PropertyValueKind.PLAIN, "vultron:p"),
        (
            PropertyValueKind.IRI,
            PropertyValueKind.PLAIN,
            {"@id": "vultron:p", "@type": "@id"},
        ),
        (
            PropertyValueKind.JSON,
            PropertyValueKind.PLAIN,
            {"@id": "vultron:p", "@type": "@json"},
        ),
        (
            PropertyValueKind.LIST,
            PropertyValueKind.PLAIN,
            {"@id": "vultron:p", "@container": "@list"},
        ),
        (
            PropertyValueKind.SET,
            PropertyValueKind.IRI,
            {"@id": "vultron:p", "@type": "@id", "@container": "@set"},
        ),
        (
            PropertyValueKind.INDEX,
            PropertyValueKind.IRI,
            {"@id": "vultron:p", "@type": "@id", "@container": "@index"},
        ),
    ],
    ids=["plain", "iri", "json", "list", "set-of-iri", "index-of-iri"],
)
def test_a_property_term_is_typed_by_its_value_kind(
    kind: PropertyValueKind, items: PropertyValueKind, expected: object
) -> None:
    declaration = VultronPropertyDeclaration(
        definition="A property", kind=kind, items=items
    )
    assert _term_definition("p", declaration) == expected


@pytest.mark.spec("VM-10-007")
def test_the_walk_reaches_nested_models() -> None:
    """Nested models count: their fields reach the wire inside a wire class."""
    reached = set(wire_field_classes())
    nested = {
        EmbargoTermination,
        ThreatSignalCause,
        FixReadyCause,
        LedgerPosition,
        VulnerabilityItemId,
        VulnerabilityItemNote,
    }
    assert nested <= reached, sorted(c.__name__ for c in nested - reached)


def test_the_walk_leaves_out_a_model_that_serializes_as_one_value() -> None:
    """A dimension serializes as its bare state, so ``state`` is no wire key."""
    assert EmDimension not in wire_field_classes()


@pytest.mark.spec("VM-10-010")
@pytest.mark.parametrize(
    "term",
    ["proposedEmbargo", "roles", "logIndex", "kind"],
)
def test_review_table_terms_are_declared(term: str) -> None:
    """Fields the #6253 review left Vultron terms carry the marker,
    including those on the AS2 base ``as_Offer`` and ``as_Invite``."""
    assert term in vultron_property_terms()
    assert term in _term_block(_committed_context())


class _ProbeNested(BaseModel):
    shown: int = Field(
        default=0,
        json_schema_extra=vultron_property(
            "A shown value", PropertyValueKind.PLAIN
        ),
    )
    hidden: int = Field(
        default=0,
        exclude=True,
        json_schema_extra=vultron_property(
            "A hidden value", PropertyValueKind.PLAIN
        ),
    )


class _ProbeOnlyBehindExcluded(BaseModel):
    unsent: int = Field(
        default=0,
        json_schema_extra=vultron_property(
            "A value under an excluded field", PropertyValueKind.PLAIN
        ),
    )


class _ProbeRoot(BaseModel):
    nested: list[_ProbeNested] = Field(default_factory=list)
    skipped: _ProbeOnlyBehindExcluded | None = Field(
        default=None, exclude=True
    )


class _ProbeDisagrees(BaseModel):
    shown: int = Field(
        default=0,
        json_schema_extra=vultron_property(
            "Another meaning", PropertyValueKind.PLAIN
        ),
    )


@pytest.mark.spec("VM-10-007")
def test_an_excluded_field_has_no_term(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A nested model's fields count; an ``exclude=True`` field does not, and
    neither do the fields of a model only an excluded field holds."""
    monkeypatch.setattr(sync, "_wire_object_classes", lambda: [_ProbeRoot])
    assert sync.vultron_property_terms() == {"shown": "vultron:shown"}
    assert _ProbeOnlyBehindExcluded not in sync.wire_field_classes()


class _ProbeBadMarker(BaseModel):
    flagged: int = Field(
        default=0, json_schema_extra={"vultron_property": True}
    )


def test_a_malformed_marker_is_named_by_its_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sync, "_wire_object_classes", lambda: [_ProbeBadMarker]
    )
    with pytest.raises(TypeError, match=r"_ProbeBadMarker\.flagged"):
        sync.vultron_property_declarations()


class _ProbeUnknownKind(BaseModel):
    counted: int = Field(
        default=0,
        json_schema_extra={
            "vultron_property": {"definition": "A count", "kind": "number"}
        },
    )


class _ProbePaddedDefinition(BaseModel):
    padded: int = Field(
        default=0,
        json_schema_extra={
            "vultron_property": {"definition": " A value", "kind": "plain"}
        },
    )


@pytest.mark.parametrize(
    ("probe", "field"),
    [
        (_ProbeUnknownKind, "counted"),
        (_ProbePaddedDefinition, "padded"),
    ],
)
def test_a_refused_declaration_is_named_by_its_field(
    monkeypatch: pytest.MonkeyPatch, probe: type[BaseModel], field: str
) -> None:
    """A marker the declaration refuses, an unknown kind or a padded
    definition (a ``pydantic.ValidationError``), names its field."""
    monkeypatch.setattr(sync, "_wire_object_classes", lambda: [probe])
    with pytest.raises(ValueError, match=rf"{probe.__name__}\.{field}"):
        sync.vultron_property_declarations()


type _ProbeAliased = list[_ProbeNested]


class _ProbeAliasRoot(BaseModel):
    aliased: _ProbeAliased = Field(default_factory=list)


def test_a_type_alias_is_followed_to_its_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sync, "_wire_object_classes", lambda: [_ProbeAliasRoot]
    )
    assert _ProbeNested in sync.wire_field_classes()
    assert sync.vultron_property_terms() == {"shown": "vultron:shown"}


@pytest.mark.parametrize("name", ["VulnerabilityCase", "vultron"])
def test_a_property_term_never_replaces_a_type_or_prefix_term(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """A property spelled like a type, or like the namespace prefix, would
    silently overwrite that term."""
    monkeypatch.setattr(
        sync, "vultron_property_terms", lambda: {name: f"vultron:{name}"}
    )
    with pytest.raises(ValueError, match=rf"\['{name}'\]"):
        sync.build_context_document()


@pytest.mark.spec("VM-10-012")
def test_two_disagreeing_declarations_of_one_name_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sync, "_wire_object_classes", lambda: [_ProbeRoot, _ProbeDisagrees]
    )
    with pytest.raises(ValueError, match="'shown'") as refused:
        sync.vultron_property_declarations()
    # Each side is named by its field and shown as the marker it stores.
    message = str(refused.value)
    assert "_ProbeNested.shown" in message
    assert "_ProbeDisagrees.shown" in message
    assert "'definition': 'Another meaning'" in message


def test_the_namespace_page_property_table_is_generated(
    tmp_path: Path,
) -> None:
    """``--write`` regenerates the page's property table from the definitions
    and leaves the page's prose alone."""
    page = repo_root() / NS_INDEX_PATH
    stale = page.read_text(encoding="utf-8").replace(
        render_property_table(), "| `stale` | plain | A stale row |"
    )
    target = tmp_path / NS_INDEX_PATH
    target.parent.mkdir(parents=True)
    target.write_text(stale, encoding="utf-8")

    assert is_stale(tmp_path)
    assert write_context(tmp_path)
    assert target.read_text(encoding="utf-8") == page.read_text(
        encoding="utf-8"
    )
    assert (tmp_path / CONTEXT_JSONLD_PATH).read_text(
        encoding="utf-8"
    ) == render_context_json()
    assert not is_stale(tmp_path)
    assert not write_context(tmp_path)
