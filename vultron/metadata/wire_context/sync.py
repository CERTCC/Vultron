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
"""Generate the normative JSON-LD ``@context`` from the wire vocabulary (#2943).

VM-10-001 requires every outbound Vultron message to list
``"https://certcc.github.io/Vultron/ns/context.jsonld"`` in its ``@context``,
after the AS2 namespace. That document maps every Vultron-namespace ``type``
string (``CaseParticipant``, ``ProcessingFault``, …) to its ``vultron:`` IRI so
a receiver can resolve the term. Hand-maintaining it means a new
Vultron-namespace wire type is added to the code but forgotten in the context,
and receivers silently cannot resolve it. This module derives the document
from the one source of truth — the wire classes' ``_vocab_ns`` annotation —
and a drift check fails when the committed file diverges.  The check runs
three ways: ``--check`` in the local pre-commit hook; ``--check`` in
``docs-build-check.yml``, on a pull request that changes ``docs/``
(DOCBW-03-013); and ``test_committed_context_is_not_stale`` in the unit suite,
on a pull request that changes ``vultron/``.

The term set is every distinct concrete ``type_`` value carried by a wire class
whose ``_vocab_ns`` is :data:`VocabNamespace.VULTRON`, plus every non-AS2
``type_`` value of a core class registered in ``WIRE_TYPE_MAP`` (the ADR-0099
aliases; VM-10-002), plus the wire name of every field that a wire class, or
a model nested in one, declares a Vultron property, each typed by its declared
value kind (:func:`vultron_property_terms`, VM-10-007, VM-10-010). A type term
is keyed by the emitted ``type`` *value*, not the class name: a class that
shares another's ``type`` value needs no separate term, because the value's
term already resolves it. A type that declares an AS2 core supertype
(``_as2_core_supertype``) also gets an ``rdfs:subClassOf`` statement in the
document's ``@graph`` (:func:`vultron_subtype_statements`, ADR-0196).

The same declarations write the "Declared properties" table of
``docs/ns/index.md`` (:func:`render_property_table`), so the namespace page
describes each property by the definition that declares it.

The ``uv run wire-context`` command lives in
:mod:`~vultron.metadata.wire_context.cli`.
"""

from __future__ import annotations

import importlib
import json
import pkgutil
import typing
from collections.abc import Iterator
from pathlib import Path
from typing import TypeAliasType

from pydantic import BaseModel
from pydantic.fields import ComputedFieldInfo, FieldInfo

import vultron.wire.as2.vocab as vocab_pkg
from vultron.core.models._helpers import own_type
from vultron.core.models.as2_base import AS2_BASE_CLASSES
from vultron.core.models.attached_document import ATTACHED_FILE_TYPES
from vultron.core.models.base import (
    PropertyValueKind,
    VultronPropertyDeclaration,
    declared_vultron_property,
)
from vultron.metadata.base import repo_root
from vultron.metadata.generated_block import splice_between
from vultron.metadata.generated_files import stale_paths, write_generated
from vultron.subclasses import all_subclasses
from vultron.wire.as2.vocab.base.base import (
    ACTIVITY_STREAMS_NS,
    VULTRON_NS_URI,
)
from vultron.wire.as2.vocab.base.enums import VocabNamespace
from vultron.wire.as2.vocab.base.objects.base import as_Object
from vultron.wire.as2.vocab.base.registry import (
    WIRE_TYPE_MAP,
    core_supertype_term,
    declared_wire_type,
    wire_type_value,
)

#: Repository-relative path of the generated artifact.
CONTEXT_JSONLD_PATH = "docs/ns/context.jsonld"

#: The ``rdfs:subClassOf`` predicate, as a full IRI: neither the AS2 context
#: nor Vultron's defines an ``rdfs`` prefix, and adding one would add a term
#: every message resolves.
RDFS_SUBCLASS_OF = "http://www.w3.org/2000/01/rdf-schema#subClassOf"

#: Command that regenerates the artifact, quoted in every failure message.
WRITE_COMMAND = "uv run wire-context --write"


def _import_all_vocab() -> None:
    """Import every wire vocabulary module so no class is missed.

    Enumeration walks ``as_Object.__subclasses__()``, so a class that has not
    been imported is invisible — the exact silent-drop failure this generator
    exists to prevent. Importing the top-level ``vultron.wire.as2`` package does
    **not** transitively load every leaf module (e.g. ``as_EmbargoEvent`` is
    left out), so the package tree is walked and
    every module imported before enumeration.
    """
    for module in pkgutil.walk_packages(
        vocab_pkg.__path__, vocab_pkg.__name__ + "."
    ):
        importlib.import_module(module.name)


#: Package prefix a class must be defined under to count as wire vocabulary.
VOCAB_PACKAGE = "vultron.wire.as2.vocab"

#: Sub-tree holding the ActivityStreams base vocabulary.  A ``type`` value
#: declared here is an AS2 term; anything else is Vultron-specific.
AS2_BASE_PACKAGE = "vultron.wire.as2.vocab.base"

#: Package holding the core classes the wire vocabulary aliases (ADR-0099).
CORE_MODELS_PACKAGE = "vultron.core.models"


def _all_object_subclasses() -> set[type]:
    """Return every wire-vocabulary subclass of :class:`as_Object`, transitively.

    Restricted to classes defined under :data:`VOCAB_PACKAGE`.  ``__subclasses__()``
    is a *live* graph of every subclass currently alive in the interpreter, so a
    class defined inside a test function joins it and — unlike a registry entry —
    cannot be removed by deleting a dict key.  Without this filter a test probe
    leaks into enumeration, which both fails the annotation guard spuriously and,
    if the probe is annotated ``VULTRON``, injects a bogus term into the
    *normative* ``context.jsonld`` (making ``is_stale()`` true on a clean tree).
    """
    _import_all_vocab()

    return {
        cls
        for cls in all_subclasses(as_Object)
        if cls.__module__.startswith(VOCAB_PACKAGE)
    }


def as2_term_values() -> set[str]:
    """Return the ``type`` values that are genuine ActivityStreams terms.

    Provenance is the defining module, not the ``_vocab_ns`` annotation: a
    Vultron type *mis-annotated* ``AS`` is exactly what the annotation guard
    exists to catch, so deriving the AS2 term set from that annotation would
    make the guard unable to see it.  ``WIRE_TYPE_MAP`` is likewise unusable
    here — it is the whole wire registry, Vultron terms included.

    The attached-file types are a second source: the core classes own
    ``Document``, ``Image``, ``Audio`` and ``Video`` (ARCH-25-003, ADR-0099),
    so no base-package wire class declares them, yet they are AS2 terms.  Core's
    AS2 base classes are a third (``Collection``, ADR-0208): each is an AS2 type
    by the conformance check that holds the registry to the AS2 ontology
    (ARCH-25-035).
    """
    return (
        {
            value
            for cls in _all_object_subclasses()
            if cls.__module__.startswith(AS2_BASE_PACKAGE)
            and (value := _concrete_type_value(cls)) is not None
        }
        | set(ATTACHED_FILE_TYPES)
        | {
            declared
            for cls in AS2_BASE_CLASSES
            if isinstance(declared := own_type(cls), str)
        }
    )


def _concrete_type_value(cls: type) -> str | None:
    """Return *cls*'s default wire ``type`` value, or ``None`` if abstract.

    An abstract base (``VultronAS2Object``) leaves ``type_`` a union default of
    ``None``; only classes with a concrete default carry a wire term.

    Shares :func:`~vultron.wire.as2.vocab.base.registry.declared_wire_type` with
    ``WIRE_TYPE_MAP`` key derivation on purpose: the registry key and the JSON-LD
    term are the same fact about a class, and two copies of the rule could drift.
    """
    return declared_wire_type(cls)


def vultron_context_terms() -> dict[str, str]:
    """Map each Vultron-namespace wire ``type`` value to its ``vultron:`` IRI.

    Two sources feed the term set, and distinct concrete ``type_`` values from
    both are mapped to ``vultron:<term>`` (VM-10-002):

    - wire classes annotated ``_vocab_ns == VocabNamespace.VULTRON``;
    - core classes registered in ``WIRE_TYPE_MAP``.  Under ARCH-25-003 (ADR-0099)
      the paired ``as_*`` classes are aliases of their core classes, which are
      not ``as_Object`` subclasses and carry no ``_vocab_ns`` — so the
      annotation walk alone would silently drop ``CaseParticipant``,
      ``VulnerabilityReport`` and the rest.  A core class whose ``type`` is an
      ActivityStreams term (``VultronPerson`` emits ``Person``) contributes
      nothing: the AS2 context already defines it.
    """
    terms: set[str] = set()
    for cls in _all_object_subclasses():
        if getattr(cls, "_vocab_ns", None) is not VocabNamespace.VULTRON:
            continue
        value = _concrete_type_value(cls)
        if value is not None:
            terms.add(value)
    as2_terms = as2_term_values()
    for cls in WIRE_TYPE_MAP.values():
        if not cls.__module__.startswith(CORE_MODELS_PACKAGE):
            continue
        value = _concrete_type_value(cls)
        if value is not None and value not in as2_terms:
            terms.add(value)
    return {term: f"vultron:{term}" for term in sorted(terms)}


#: A field a model serializes: a declared field or a ``@computed_field``.
type WireField = FieldInfo | ComputedFieldInfo


def serialized_fields(
    cls: type[BaseModel],
) -> Iterator[tuple[str, WireField]]:
    """Each field *cls* serializes, by Python name.

    Its declared fields, less those ``exclude=True``, and its computed
    fields, which a dump writes too: a case publishes its derived
    ``activeParticipants`` (CM-31-003).
    """
    for name, info in cls.model_fields.items():
        if not info.exclude:
            yield name, info
    yield from cls.model_computed_fields.items()


def wire_name(name: str, info: WireField) -> str:
    """The name a field travels under: its serialization alias, else its
    alias, else its Python name."""
    if isinstance(info, FieldInfo) and info.serialization_alias:
        return info.serialization_alias
    return info.alias or name


def vultron_property_terms() -> dict[str, str | dict[str, str]]:
    """Map each Vultron-namespace wire property to its typed JSON-LD term.

    A property is a field marked with
    :func:`~vultron.core.models.base.vultron_property`, such as an embargo's
    ``termination`` (EMB-13-010) or a case's
    ``ledgerPosition`` (SYNC-16-005).  The fields walked are those of every
    class whose fields travel on the wire (:func:`wire_field_classes`).  The
    term is keyed by the field's wire name, and typed by its declared value
    kind (VM-10-010, :func:`_term_definition`).
    """
    return {
        name: _term_definition(name, declaration)
        for name, declaration in sorted(
            vultron_property_declarations().items()
        )
    }


def field_declaration(
    cls: type[BaseModel], name: str, info: WireField
) -> VultronPropertyDeclaration | None:
    """The Vultron property the field *name* of *cls* declares, if any.

    A malformed marker raises with the class and field it sits on, so the
    generator and the term check both name where to fix it.
    """
    where = f"{cls.__module__}.{cls.__qualname__}.{name}"
    try:
        return declared_vultron_property(info)
    except TypeError as error:
        raise TypeError(f"the marker on {where}: {error}") from error
    except ValueError as error:
        # A ``pydantic.ValidationError`` is a ``ValueError`` that cannot be
        # rebuilt from a message, so re-raise the base type.
        raise ValueError(f"the marker on {where}: {error}") from error


def vultron_property_declarations() -> dict[str, VultronPropertyDeclaration]:
    """Map each Vultron property's wire name to its one declaration.

    A property is one term however many classes declare it, so every
    declaration of one wire name must agree on its definition and value kind
    (VM-10-012); a ``ValueError`` names the classes of two that do not, rather
    than letting one of them silently define the term.
    """
    declared: dict[str, tuple[VultronPropertyDeclaration, str]] = {}
    for cls in wire_field_classes():
        for name, info in serialized_fields(cls):
            where = f"{cls.__module__}.{cls.__qualname__}.{name}"
            declaration = field_declaration(cls, name, info)
            if declaration is None:
                continue
            term = wire_name(name, info)
            first = declared.setdefault(term, (declaration, where))
            if first[0] != declaration:
                raise ValueError(
                    f"two declarations of the Vultron property {term!r} "
                    f"disagree (VM-10-012): {first[1]} declares "
                    f"{first[0].as_json()}, {where} declares "
                    f"{declaration.as_json()}. Share one declaration."
                )
    return {term: declaration for term, (declaration, _) in declared.items()}


#: The term that maps the ``vultron:`` prefix to the namespace (VM-10-002).
_NAMESPACE_PREFIX = "vultron"

#: The keyword a scalar kind's term carries, and its value (VM-10-010).
_SCALAR_TYPES: dict[PropertyValueKind, str] = {
    PropertyValueKind.IRI: "@id",
    PropertyValueKind.JSON: "@json",
}

#: The container a container kind's term carries (VM-10-010).
_CONTAINERS: dict[PropertyValueKind, str] = {
    PropertyValueKind.LIST: "@list",
    PropertyValueKind.SET: "@set",
    PropertyValueKind.INDEX: "@index",
}


def value_kind(declaration: VultronPropertyDeclaration) -> PropertyValueKind:
    """The kind of each value a Vultron property holds.

    A container's values are its items; any other kind is its own value
    kind.  A set of IRIs holds IRIs, and a JSON literal holds JSON.  The
    context document types a term by it (VM-10-010), and the ontology's
    wire-term layer chooses a property's OWL kind by it (ADR-0238).
    """
    if declaration.kind in _CONTAINERS:
        return declaration.items
    return declaration.kind


def _term_definition(
    name: str, declaration: VultronPropertyDeclaration
) -> str | dict[str, str]:
    """The JSON-LD term for property *name*, typed as AS2 types its own.

    A plain value needs no typing, so its term is the bare ``vultron:<name>``
    IRI; any other kind is an expanded term definition: ``"@type"`` for an
    IRI or verbatim-JSON value (or a container of IRIs), ``"@container"`` for
    a list, set or index map.
    """
    iri = f"vultron:{name}"
    kind = declaration.kind
    term: dict[str, str] = {"@id": iri}
    if (values := value_kind(declaration)) in _SCALAR_TYPES:
        term["@type"] = _SCALAR_TYPES[values]
    if kind in _CONTAINERS:
        term["@container"] = _CONTAINERS[kind]
    return iri if len(term) == 1 else term


def _nested_models(annotation: object) -> Iterator[type[BaseModel]]:
    """Yield every Pydantic model a field annotation can hold.

    Walks type aliases, unions, ``Annotated``, lists and dict values, so a
    case's ``embargoRegister`` yields ``EmbargoEvent``.  It answers
    "which models can this field hold", so unlike the parse edge's
    ``_model_candidates`` (``vultron.wire.as2.unknown_keys``), which asks
    which model *decides* a dict's keys and so gives up on a union that also
    admits a plain dict, it keeps every model it finds.
    """
    if isinstance(annotation, TypeAliasType):
        yield from _nested_models(annotation.__value__)
        return
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
        return
    for argument in typing.get_args(annotation):
        yield from _nested_models(argument)


def _serializes_its_fields(cls: type[BaseModel]) -> bool:
    """Whether *cls*'s fields reach the wire as its own keys.

    A model with a plain whole-model serializer replaces its fields with one
    value: a case status's ``emState`` dimension serializes as the bare state
    name, so its ``state`` field is never a wire key.
    """
    serializers = cls.__pydantic_decorators__.model_serializers.values()
    return all(s.info.mode != "plain" for s in serializers)


def wire_field_classes() -> list[type[BaseModel]]:
    """Every class whose fields travel on the wire, nested models included.

    Starts from :func:`_wire_object_classes` and follows each field's
    annotation into the models it holds, so the fields of an
    ``EmbargoEvent`` in a case's register, a ``LedgerPosition`` or an
    embargo termination's cause count (VM-10-007), however deep.  An excluded field is not
    followed, since nothing under it is sent, and a model that serializes as
    one value is left out (:func:`_serializes_its_fields`).  Nor is a field
    whose Vultron property is a JSON literal (``"@type": "@json"``): a
    JSON-LD reader expands none of its keys, so they need no term, as a
    product's CSAF structures do not (ADR-0225).  Ordered by
    qualified name so the walk, and any error it raises, is deterministic.
    """
    seen: set[type[BaseModel]] = set()
    pending = list(_wire_object_classes())
    while pending:
        # A preview's loose form has its full class's fields and terms
        # (ADR-0217), so it is judged as that class.
        popped = pending.pop()
        cls = getattr(popped, "full_form", None) or popped
        if cls in seen or not _serializes_its_fields(cls):
            continue
        seen.add(cls)
        for name, info in serialized_fields(cls):
            if _is_json_literal(cls, name, info):
                continue
            pending.extend(
                _nested_models(
                    info.annotation
                    if isinstance(info, FieldInfo)
                    else info.return_type
                )
            )
    return sorted(seen, key=lambda c: f"{c.__module__}.{c.__qualname__}")


def _is_json_literal(cls: type[BaseModel], name: str, info: WireField) -> bool:
    """Whether field *name* of *cls* is a Vultron property kept as JSON."""
    declaration = field_declaration(cls, name, info)
    return (
        declaration is not None and declaration.kind is PropertyValueKind.JSON
    )


def _wire_object_classes() -> list[type[BaseModel]]:
    """Every class whose fields travel on the wire.

    The wire vocabulary's ``as_Object`` subclasses, and the core classes
    ``WIRE_TYPE_MAP`` registers: under ARCH-25-003 (ADR-0099) a paired type's
    wire class *is* its core class, so a case's ``ledgerPosition`` is declared
    on ``VulnerabilityCase`` itself, which the ``as_Object`` walk never sees
    (the same gap :func:`vultron_context_terms` closes for types).
    """
    classes: list[type[BaseModel]] = []
    for cls in _all_object_subclasses():
        assert issubclass(cls, as_Object)  # narrowed for the type checkers
        classes.append(cls)
    classes.extend(
        cls
        for cls in WIRE_TYPE_MAP.values()
        if cls.__module__.startswith(CORE_MODELS_PACKAGE)
    )
    return classes


def vultron_subtype_statements() -> dict[str, str]:
    """Map each Vultron type that refines an AS2 type to that AS2 type.

    The source is the class's one supertype declaration, which also makes
    the serializer write the ``type`` list: a wire class's
    ``_as2_core_supertype`` (``as_Refuse`` declares ``as_Reject``, so
    ``Refuse`` maps to ``Reject``, ADR-0196), or a core class's
    ``_as2_core_supertype_term`` (``EmbargoEvent`` declares ``Event``,
    ADR-0201).  A subclass that inherits the declaration and its
    supertype's ``type`` adds nothing.  Keyed and sorted by the Vultron
    type's wire value.
    """
    statements: dict[str, str] = {}
    # Only a Vultron class may declare one (``_check_as2_core_supertype``).
    for cls in _all_object_subclasses():
        supertype = getattr(cls, "_as2_core_supertype", None)
        value = _concrete_type_value(cls)
        if supertype is None or value is None:
            continue
        statements[value] = wire_type_value(supertype)
    for cls in WIRE_TYPE_MAP.values():
        term = core_supertype_term(cls)
        value = _concrete_type_value(cls)
        if term is None or value is None:
            continue
        statements[value] = term
    return dict(sorted(statements.items()))


def build_context_document() -> dict[str, object]:
    """Return the full ``context.jsonld`` document as a dict.

    The AS2 namespace import stays first in the ``@context`` array so AS2 terms
    resolve against ActivityStreams and only Vultron-specific terms are drawn
    from the ``vultron:`` namespace (VM-10-002, ADR-0069).  The ``@graph``
    beside it says which Vultron type refines which AS2 type
    (``vultron:Refuse rdfs:subClassOf as:Reject``).  A processor that loads
    the document as a remote context reads only its ``@context``, so the
    ``@graph`` changes no term a message resolves.
    """
    type_terms = vultron_context_terms()
    property_terms = vultron_property_terms()
    reserved = set(type_terms) | {_NAMESPACE_PREFIX}
    if clashes := sorted(reserved & set(property_terms)):
        raise ValueError(
            f"Vultron property terms {clashes} share a name with a type term "
            "or the namespace prefix; one name has one term (VM-10-012), so "
            "rename the property."
        )
    term_block: dict[str, str | dict[str, str]] = {
        _NAMESPACE_PREFIX: VULTRON_NS_URI
    }
    term_block.update(type_terms)
    term_block.update(property_terms)
    graph = [
        {"@id": f"vultron:{term}", RDFS_SUBCLASS_OF: {"@id": f"as:{parent}"}}
        for term, parent in vultron_subtype_statements().items()
    ]
    return {"@context": [ACTIVITY_STREAMS_NS, term_block], "@graph": graph}


def render_context_json() -> str:
    """Return the desired file contents (two-space indent, trailing newline)."""
    return json.dumps(build_context_document(), indent=2) + "\n"


#: Repository-relative path of the namespace page, whose "Declared
#: properties" table is generated from the property declarations.
NS_INDEX_PATH = "docs/ns/index.md"

#: The markers around the generated properties table in :data:`NS_INDEX_PATH`.
PROPERTY_TABLE_BEGIN = (
    "<!-- BEGIN GENERATED PROPERTY TABLE — do not edit; change the field's "
    f"vultron_property() declaration, then run `{WRITE_COMMAND}` -->"
)
PROPERTY_TABLE_END = "<!-- END GENERATED PROPERTY TABLE -->"


def render_property_table() -> str:
    """The namespace page's table of Vultron properties and their definitions.

    One row per property term, in term order, its description the
    declaration's definition, so the page cannot describe a property
    differently from the declaration that defines it.
    """
    rows = [
        "| Property name | Value kind | Description |",
        "|---------------|------------|-------------|",
    ]
    for name, declaration in sorted(vultron_property_declarations().items()):
        rows.append(
            f"| `{name}` | {_kind_label(declaration)} | "
            f"{declaration.definition} |"
        )
    return "\n".join(rows)


def _kind_label(declaration: VultronPropertyDeclaration) -> str:
    """The value kind as the page shows it: ``set of iri``, ``json``, …"""
    if declaration.items is PropertyValueKind.PLAIN:
        return declaration.kind.value
    return f"{declaration.kind.value} of {declaration.items.value}"


def _desired_files(base: Path) -> dict[str, str]:
    """Each generated path and the text it should hold."""
    page = (base / NS_INDEX_PATH).read_text(encoding="utf-8")
    return {
        CONTEXT_JSONLD_PATH: render_context_json(),
        NS_INDEX_PATH: splice_between(
            page,
            render_property_table(),
            NS_INDEX_PATH,
            PROPERTY_TABLE_BEGIN,
            PROPERTY_TABLE_END,
        ),
    }


def is_stale(root: Path | None = None) -> bool:
    """True when a committed artifact differs from its generated form."""
    base = root or repo_root()
    return any(stale_paths(base, _desired_files(base)))


def write_context(root: Path | None = None) -> bool:
    """Rewrite each stale artifact; return whether a write occurred."""
    base = root or repo_root()
    desired = _desired_files(base)
    stale = list(stale_paths(base, desired))
    for path in stale:
        write_generated(base / path, desired[path])
    return bool(stale)
