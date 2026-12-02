"""Tests for CoreObject base class and CORE_VOCABULARY registry."""

import importlib.util
import pathlib
import re
import tokenize
from datetime import UTC
from pathlib import Path
from typing import Literal, Never

import pytest
from pydantic import BaseModel, ValidationError

import vultron
from test.support.act_clock import ACT_AT
from test.support.core_vocab import restore_core_registries
from test.support.objects import make, with_times
from vultron.core.models import (
    CORE_VOCABULARY,
    CoreObject,
    find_in_core_vocabulary,
)
from vultron.core.models.activity import VultronActivity
from vultron.core.models.actor import CoreActor
from vultron.core.models.base import VULTRON_CONTEXT_URI, CoreRecord
from vultron.core.models.base.context import DEFAULT_JSONLD_CONTEXT
from vultron.core.models.base.record import concrete_type_annotation
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import (
    CaseLedgerEntry as CoreCaseLedgerEntry,
)
from vultron.core.models.note import VultronNote
from vultron.core.models.registry import CORE_TYPE_MAP
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.vulnerability_item import VulnerabilityItem

# --- Inheritance shape ------------------------------------------------------


def test_core_object_extends_the_core_record_root() -> None:
    assert issubclass(CoreObject, CoreRecord)
    assert issubclass(CoreObject, BaseModel)


def test_core_object_has_required_as2_fields() -> None:
    """AC-2: CoreObject must carry the AS2 fields the domain needs."""
    fields = set(CoreObject.model_fields.keys())
    for required in (
        "id_",
        "type_",
        "name",
        "attributed_to",
        "published",
        "updated",
        "context_",
    ):
        assert required in fields, (
            f"CoreObject missing required field {required!r}"
        )


def test_core_object_default_instance() -> None:
    obj = make(CoreObject)
    assert obj.id_.startswith("urn:uuid:")
    # The bare root is the extractor's minimal reference: its type is the
    # referenced object's, so the class name is never invented for it.
    assert obj.type_ is None
    assert make(CoreObject, type_="Invite").type_ == "Invite"
    # context_ is a wire concern and defaults to None on the domain side.
    assert obj.context_ is None
    assert obj.published is not None
    assert obj.updated is not None


def test_core_object_context_is_emitted_on_the_as2_path_only() -> None:
    """@context appears on the AS2 dump and not on the persistence dump.

    ARCH-25-001 (ADR-0099) gives one class two serializations, chosen by destination:
    ``by_alias=True`` is inter-actor delivery (camelCase plus ``@context``), a
    plain dump is persistence (Python field names, no ``@context``).  ``context_``
    stays ``exclude=True`` so a stored row never carries it, which is what lets
    core objects round-trip through the DataLayer.

    This previously asserted ``@context`` was absent from *both*.  That held only
    while a paired ``as_*`` class supplied it; deleting those classes took the
    Vultron context off every promoted type and left the AS2 namespace alone on
    the wire, which VM-10-001 (MUST) says "is not sufficient".
    """
    obj = CoreObject.model_validate(
        with_times(
            CoreObject, {"@context": "https://www.w3.org/ns/activitystreams"}
        )
    )
    assert obj.context_ == "https://www.w3.org/ns/activitystreams"

    # Delivery form: the supplied context wins, so a document round-trips with
    # the context it arrived carrying rather than being relabelled.
    as2 = obj.model_dump(by_alias=True, exclude_none=True)
    assert as2["@context"] == "https://www.w3.org/ns/activitystreams"

    # Persistence form: neither the alias nor the field name is stored.
    stored = obj.model_dump(exclude_none=True)
    assert "@context" not in stored
    assert "context_" not in stored


_SIGNED_CONTEXT = [
    VULTRON_CONTEXT_URI,
    "https://w3id.org/security/data-integrity/v2",
]


@pytest.mark.spec("VM-10-001")
def test_core_object_keeps_a_list_context_through_a_round_trip() -> None:
    """A signed body's ``@context`` is a list (FEP-8b32), so a core object
    parsed from one, such as a fetched actor profile, accepts it and dumps
    it back unchanged on the AS2 path, and never stores it."""
    actor = CoreActor.model_validate(
        with_times(
            CoreActor,
            {
                "@context": _SIGNED_CONTEXT,
                "id": "https://example.org/actors/signed",
                "type": "Person",
                "name": "Signed",
                "inbox": "https://example.org/actors/signed/inbox",
                "outbox": "https://example.org/actors/signed/outbox",
            },
        )
    )

    assert actor.context_ == _SIGNED_CONTEXT
    as2 = actor.model_dump(mode="json", by_alias=True, exclude_none=True)
    assert as2["@context"] == _SIGNED_CONTEXT
    assert CoreActor.model_validate(with_times(CoreActor, as2)) == actor
    assert "context_" not in actor.model_dump(exclude_none=True)


@pytest.mark.spec("CS-08-002")
@pytest.mark.parametrize(
    "context",
    [[], [""], [VULTRON_CONTEXT_URI, "  "], ""],
    ids=["empty-list", "blank-entry", "one-blank-entry", "blank-string"],
)
def test_core_object_refuses_an_empty_or_blank_context(
    context: object,
) -> None:
    _assert_core_context_refused(context)


@pytest.mark.parametrize(
    "context",
    [{"@vocab": "x"}, [VULTRON_CONTEXT_URI, {"@vocab": "x"}]],
    ids=["term-map", "term-map-entry"],
)
def test_core_object_refuses_an_inline_context_object(context: object) -> None:
    """``@context`` is IRIs only; nothing Vultron reads defines terms inline."""
    _assert_core_context_refused(context)


def _assert_core_context_refused(context: object) -> None:
    with pytest.raises(ValidationError) as raised:
        CoreObject.model_validate(
            with_times(CoreObject, {"@context": context})
        )

    assert {error["loc"][0] for error in raised.value.errors()} == {"@context"}


@pytest.mark.spec("VM-10-002")
def test_core_object_context_defaults_to_the_list_on_the_wire() -> None:
    """An object carrying no context still declares AS2 then Vultron.

    VM-10-001 requires the list on every outbound top-level document.
    """
    as2 = make(CoreObject).model_dump(by_alias=True, exclude_none=True)
    assert as2["@context"] == list(DEFAULT_JSONLD_CONTEXT)


@pytest.mark.spec("VM-10-002")
def test_core_object_reads_the_default_list_back_as_no_override() -> None:
    """The default list reads back as ``None``, so a dump round-trips equal.

    A single Vultron URI, the pre-#6006 default, is not the default any more,
    so it is kept as the context the object arrived with.
    """
    obj = make(CoreObject)
    again = CoreObject.model_validate(
        with_times(CoreObject, obj.model_dump(by_alias=True))
    )
    assert again.context_ is None
    assert again == obj
    single = CoreObject.model_validate(
        with_times(CoreObject, {"@context": VULTRON_CONTEXT_URI})
    )
    assert single.context_ == VULTRON_CONTEXT_URI


def test_core_object_context_empty_string_rejected() -> None:
    """NonEmptyString rule applies to context_ too."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        CoreObject.model_validate(with_times(CoreObject, {"@context": ""}))


# --- CORE_VOCABULARY registration ------------------------------------------


# ``isolated_core_registries`` (snapshot/restore of CORE_VOCABULARY and
# CORE_TYPE_MAP) is provided by ``test/conftest.py`` so every test-local
# CoreObject subclass in the suite shares one registry-isolation mechanism.
# The restore itself is ``test.support.core_vocab.restore_core_registries``,
# tested directly below.


@pytest.mark.spec("TB-06-003")
@pytest.mark.spec("TB-06-004")
def test_restore_core_registries_restores_both_maps() -> None:
    """Both registries return to their prior contents, including the
    ``CORE_TYPE_MAP``-only entry a subclass without its own ``type_`` makes
    (the #3789 gap; see :func:`restore_core_registries`).
    """
    vocab_before = dict(CORE_VOCABULARY)
    type_map_before = dict(CORE_TYPE_MAP)

    with restore_core_registries():

        class RestoreProbeConcrete(CoreObject):
            type_: Literal["RestoreProbeConcrete"] = "RestoreProbeConcrete"

        class RestoreProbeTypeMapOnly(CoreObject):
            pass

        # Both registrations happened, so the restore below is not vacuous.
        assert CORE_VOCABULARY["RestoreProbeConcrete"] is RestoreProbeConcrete
        assert CORE_TYPE_MAP["RestoreProbeConcrete"] is RestoreProbeConcrete
        assert "RestoreProbeTypeMapOnly" not in CORE_VOCABULARY
        assert (
            CORE_TYPE_MAP["RestoreProbeTypeMapOnly"] is RestoreProbeTypeMapOnly
        )

    assert vocab_before == CORE_VOCABULARY
    assert type_map_before == CORE_TYPE_MAP
    assert "RestoreProbeConcrete" not in CORE_TYPE_MAP
    assert "RestoreProbeTypeMapOnly" not in CORE_TYPE_MAP


@pytest.mark.spec("TB-06-003")
def test_restore_core_registries_restores_on_exception() -> Never:
    """A failing test body must not leave its local class registered."""
    # PT012: the body runs in the context manager under test.
    with pytest.raises(RuntimeError):  # noqa: PT012
        with restore_core_registries():

            class RestoreProbeRaises(CoreObject):
                type_: Literal["RestoreProbeRaises"] = "RestoreProbeRaises"

            raise RuntimeError("test body failed")

    assert "RestoreProbeRaises" not in CORE_VOCABULARY
    assert "RestoreProbeRaises" not in CORE_TYPE_MAP


def test_concrete_subclass_registers(isolated_core_registries: None) -> None:
    class CoreVocabFixtureConcrete(CoreObject):
        type_: Literal["CoreVocabFixtureConcrete"] = "CoreVocabFixtureConcrete"

    assert "CoreVocabFixtureConcrete" in CORE_VOCABULARY
    assert (
        CORE_VOCABULARY["CoreVocabFixtureConcrete"] is CoreVocabFixtureConcrete
    )
    assert find_in_core_vocabulary("CoreVocabFixtureConcrete") is (
        CoreVocabFixtureConcrete
    )


def test_subclass_without_type_override_does_not_register(
    isolated_core_registries: None,
) -> None:
    class CoreVocabFixtureAbstract(CoreObject):
        pass

    assert "CoreVocabFixtureAbstract" not in CORE_VOCABULARY


def test_subclass_with_union_type_override_does_not_register(
    isolated_core_registries: None,
) -> None:
    class CoreVocabFixtureUnion(CoreObject):
        # Optional[str] — an abstract intermediate base, must not register.
        type_: str | None = None

    assert "CoreVocabFixtureUnion" not in CORE_VOCABULARY


def test_concrete_type_annotation_is_none_for_an_unresolvable_hint() -> None:
    """An annotation ``get_type_hints`` cannot resolve marks no concrete type.

    A forward reference to an undefined name raises ``NameError`` inside
    ``get_type_hints``; the helper reads that as "not registrable", the same
    as a union ``type_``, so neither registration hook half-registers it.
    """

    class UnresolvableHintProbe:
        type_: UndefinedTypeName  # type: ignore[name-defined]  # noqa: F821

    assert concrete_type_annotation(UnresolvableHintProbe) is None


def test_concrete_type_annotation_returns_a_literal_type_() -> None:
    class ConcreteHintProbe:
        type_: Literal["ConcreteHintProbe"]

    assert (
        concrete_type_annotation(ConcreteHintProbe)
        == Literal["ConcreteHintProbe"]
    )


def test_registry_key_is_class_name_verbatim(
    isolated_core_registries: None,
) -> None:
    """Core uses wire-style names with no prefix; key must equal __name__."""

    class VulnerabilityCaseRegistryProbe(CoreObject):
        type_: Literal["VulnerabilityCaseRegistryProbe"] = (
            "VulnerabilityCaseRegistryProbe"
        )

    assert "VulnerabilityCaseRegistryProbe" in CORE_VOCABULARY
    # No "as_" or other prefix stripping.
    assert "CaseRegistryProbe" not in CORE_VOCABULARY


def test_find_in_core_vocabulary_raises_on_unknown() -> None:
    with pytest.raises(KeyError):
        find_in_core_vocabulary("ThisTypeDoesNotExist")


def test_registry_robust_under_future_annotations(
    tmp_path: Path, isolated_core_registries: None
) -> None:
    """Regression: PEP 563 string annotations must not bypass the union skip.

    Under ``from __future__ import annotations``, raw entries in
    ``__annotations__`` are strings, so inspecting them with
    ``isinstance(..., types.UnionType)`` falsely registers abstract
    intermediate bases.  The implementation must resolve annotations
    via ``typing.get_type_hints`` (which uses the class's module
    globals) instead of pattern-matching the raw annotation values.

    The check has to run in a real importable module — the
    ``__future__`` directive only takes effect at compile time on a
    proper module, and ``typing.get_type_hints`` needs the class's
    ``__module__`` to point at a module whose globals contain
    ``Literal``.
    """
    import importlib
    import sys
    import textwrap

    module_dir = tmp_path / "future_annot_pkg"
    module_dir.mkdir()
    (module_dir / "__init__.py").write_text("")
    (module_dir / "fixtures.py").write_text(
        textwrap.dedent("""
            from __future__ import annotations
            from typing import Literal
            from vultron.core.models import CoreObject

            class FutureAnnotAbstract(CoreObject):
                type_: str | None = None

            class FutureAnnotConcrete(CoreObject):
                type_: Literal["FutureAnnotConcrete"] = "FutureAnnotConcrete"
            """)
    )
    sys.path.insert(0, str(tmp_path))
    try:
        mod = importlib.import_module("future_annot_pkg.fixtures")
    finally:
        sys.path.remove(str(tmp_path))
        sys.modules.pop("future_annot_pkg.fixtures", None)
        sys.modules.pop("future_annot_pkg", None)

    assert "FutureAnnotAbstract" not in CORE_VOCABULARY
    assert "FutureAnnotConcrete" in CORE_VOCABULARY
    assert CORE_VOCABULARY["FutureAnnotConcrete"] is mod.FutureAnnotConcrete


# --- ARCH-25-004 (ADR-0099): AS2-shaped stubs sit on the one AS2 root -----------


def test_as2_shaped_vultron_stubs_are_core_objects() -> None:
    """``VultronNote`` and the ``VultronActivity`` family carry AS2 object
    fields, so they extend ``CoreObject`` — the one AS2 object root — rather
    than the retired middle level (ARCH-25-004, ADR-0099)."""
    for cls in (VultronNote, VultronActivity):
        assert issubclass(cls, CoreObject)


# --- AC-1/#727: migrated types inherit CoreObject ---------------------------


def test_vulnerability_report_inherits_core_object() -> None:
    """VulnerabilityReport (migrated in #727) must be a CoreObject subclass."""
    assert issubclass(VulnerabilityReport, CoreObject)
    assert "VulnerabilityReport" in CORE_VOCABULARY
    assert CORE_VOCABULARY["VulnerabilityReport"] is VulnerabilityReport


def test_vulnerability_item_inherits_core_object() -> None:
    """VulnerabilityItem (new in #727) must be a CoreObject subclass."""
    assert issubclass(VulnerabilityItem, CoreObject)
    assert "VulnerabilityItem" in CORE_VOCABULARY
    assert CORE_VOCABULARY["VulnerabilityItem"] is VulnerabilityItem


def test_core_case_ledger_entry_inherits_core_object() -> None:
    """CaseLedgerEntry from case_ledger_entry (migrated in #727) must be a CoreObject
    subclass.
    """
    assert issubclass(CoreCaseLedgerEntry, CoreObject)
    assert "CaseLedgerEntry" in CORE_VOCABULARY
    assert CORE_VOCABULARY["CaseLedgerEntry"] is CoreCaseLedgerEntry


def test_vulnerability_case_inherits_core_object() -> None:
    """VulnerabilityCase (migrated in #729) must be a CoreObject subclass."""
    assert issubclass(VulnerabilityCase, CoreObject)
    assert "VulnerabilityCase" in CORE_VOCABULARY
    assert CORE_VOCABULARY["VulnerabilityCase"] is VulnerabilityCase


_RETIRED_CORE_ALIASES = frozenset(
    {
        # #3431
        "VultronCase",
        "VultronCaseLedgerEntry",
        "VultronCaseLedgerEntryRef",
        # #3678
        "VultronCaseActor",
        "VultronReport",
        "VultronEmbargoEvent",
        "VultronParticipant",
    }
)


@pytest.mark.parametrize(
    ("module_name", "alias"),
    [
        # #3431
        ("vultron.core.models.case", "VultronCase"),
        ("vultron.core.models.case_ledger_entry", "VultronCaseLedgerEntry"),
        ("vultron.core.models.case_ledger_entry", "VultronCaseLedgerEntryRef"),
        (
            "vultron.wire.as2.vocab.objects.case_ledger_entry",
            "VultronCaseLedgerEntry",
        ),
        (
            "vultron.wire.as2.vocab.objects.case_ledger_entry",
            "VultronCaseLedgerEntryRef",
        ),
        # #3678
        ("vultron.core.models.report", "VultronReport"),
        ("vultron.core.models.embargo_event", "VultronEmbargoEvent"),
        ("vultron.core.models.case_participant", "VultronParticipant"),
        (
            "vultron.wire.as2.vocab.objects.case_participant",
            "VultronParticipant",
        ),
    ],
)
def test_retired_core_alias_is_gone_from_its_old_home(
    module_name: str, alias: str
) -> None:
    """Retired ``Vultron``-prefixed aliases are not re-exported (#3431, #3678).

    Each was an assignment alias of its canonical class, never a distinct type,
    so an ``isinstance`` check against the alias could not fail and the
    re-coercion branch it guarded was unreachable. CS-15-001 forbids keeping
    them to spare call sites; this pins that the module that defined each one
    no longer does.
    """
    assert alias in _RETIRED_CORE_ALIASES
    module = importlib.import_module(module_name)
    assert not hasattr(module, alias), f"{module_name}.{alias}"


@pytest.mark.parametrize(
    "module_name",
    [
        "vultron.core.models.vultron_types",
        "vultron.core.models.participant",
        # #4612: the CaseActor class and its wire alias
        "vultron.core.models.case_actor",
        "vultron.wire.as2.vocab.objects.case_actor",
    ],
)
def test_retired_core_model_shim_modules_are_gone(module_name: str) -> None:
    """Retired modules are deleted, not emptied (#3678, #4612, CS-15-001)."""
    assert importlib.util.find_spec(module_name) is None


_RETIRED_CORE_ALIAS_WORD = re.compile(
    r"\b(?:" + "|".join(sorted(_RETIRED_CORE_ALIASES)) + r")\b"
)


def test_no_source_module_names_a_retired_core_alias() -> None:
    """No identifier, string or comment under ``vultron/`` names a retired alias.

    The per-module checks above catch a re-added definition in its old home;
    this catches one re-introduced anywhere else, or a stale reference. String
    and comment tokens are scanned too, because the retired names mostly lived
    in string annotations (``cast("VultronReport | None", ...)``) and
    docstrings, where neither an import nor a NAME scan would see them. The
    word-boundary match keeps longer legitimate names such as
    ``VultronReportCaseLink`` from being flagged.
    """
    package_root = pathlib.Path(vultron.__file__).parent
    offenders = []
    for path in sorted(package_root.rglob("*.py")):
        with path.open("rb") as handle:
            for token in tokenize.tokenize(handle.readline):
                if token.type == tokenize.NAME:
                    hit = token.string in _RETIRED_CORE_ALIASES
                elif token.type in (tokenize.STRING, tokenize.COMMENT):
                    hit = bool(_RETIRED_CORE_ALIAS_WORD.search(token.string))
                else:
                    continue
                if hit:
                    offenders.append(
                        f"{path}:{token.start[0]}: {token.string}"
                    )
    assert offenders == []


def test_retired_core_alias_word_match_spares_longer_names() -> None:
    """The string/comment scan matches whole words only (guards the scan above)."""
    assert _RETIRED_CORE_ALIAS_WORD.search('cast("VultronReport | None", x)')
    assert _RETIRED_CORE_ALIAS_WORD.search("# see VultronParticipant")
    assert not _RETIRED_CORE_ALIAS_WORD.search("VultronReportCaseLink")
    assert not _RETIRED_CORE_ALIAS_WORD.search("as_VultronCase")


# ---------------------------------------------------------------------------
# #2940 cleanup #1 — strip computed-field inputs before re-validation
# ---------------------------------------------------------------------------


def test_core_object_strips_computed_field_input(
    isolated_core_registries: None,
) -> None:
    """Cleanup #1: a ``@computed_field`` value in the payload is dropped.

    A computed field appears in the ``by_alias`` dump but is not settable.
    Under ``extra="forbid"`` it would be rejected on re-validation unless
    stripped first; the value is re-derived, never taken from the injected
    key.  A local subclass carries one, so the contract is tested apart from
    any production field (ARCH-23-005).
    """

    from pydantic import computed_field

    class _Derived(CoreObject):
        type_: Literal["_Derived"] = "_Derived"
        is_sealed_now: bool = False

        @computed_field  # type: ignore[misc]
        @property
        def is_unsealed(self) -> bool:
            return not self.is_sealed_now

    # The payload agrees with the derived value, so the redundant key is
    # simply stripped.
    obj = _Derived.model_validate(
        with_times(_Derived, {"is_sealed_now": False, "is_unsealed": True})
    )
    assert obj.is_unsealed is True

    # And a full dump round-trips (the computed key in the dump is stripped).
    assert _Derived.model_validate(obj.model_dump(mode="json")) == obj

    # Including the camelCase spelling, which is the AS2 wire form every core
    # class emits (ARCH-25-002, ADR-0099).
    assert (
        _Derived.model_validate(
            obj.model_dump(mode="json", by_alias=True)
        ).model_dump()
        == obj.model_dump()
    )


def test_computed_field_with_a_field_serializer_is_refused(
    isolated_core_registries: None,
) -> None:
    """A computed field may not declare a field serializer (ARCH-23-005).

    The round-trip check derives a computed field's JSON form from its
    return type, so a serializer that changed the published shape would make
    the object refuse its own ``by_alias`` dump.  The class is refused when
    it is defined instead.
    """

    from pydantic import computed_field, field_serializer

    with pytest.raises(TypeError, match="item_count"):

        class _Counted(CoreObject):
            type_: Literal["_Counted"] = "_Counted"
            items: list[str] = []

            @computed_field  # type: ignore[prop-decorator]
            @property
            def item_count(self) -> int:
                return len(self.items)

            @field_serializer("item_count")
            def _count_as_text(self, value: int) -> str:
                return str(value)


# ---------------------------------------------------------------------------
# #2940 cleanup #3 — drop an alias key's field-name twin
# ---------------------------------------------------------------------------


def test_core_object_drops_alias_shadowed_field_name_twin() -> None:
    """Cleanup #3: an alias key beside its field-name twin does not trip forbid.

    ``CaseLedgerEntry._set_id_from_case`` injects the ``id`` alias into a
    payload that already carries the ``id_`` field-name key (from a dump).
    Without the de-dup validator the leftover ``id_`` is an unknown key under
    ``extra="forbid"``; the alias (carrying the derived value) must win.
    """
    entry = make(
        CoreCaseLedgerEntry,
        context="urn:uuid:case-dedup",
        log_object_id="urn:uuid:logobj-dedup",
        semantic_type="RS",
        published=ACT_AT,
        received_at=ACT_AT,
    )
    dumped = entry.model_dump(mode="json")
    assert "id_" in dumped  # the dump uses the Python field name
    # Re-validating triggers _set_id_from_case (injects "id") beside "id_".
    restored = CoreCaseLedgerEntry.model_validate(dumped)
    assert restored == entry

    # Direct both-keys payload: the field-name twin is dropped, alias wins.
    both = dict(dumped)
    both["id"] = dumped["id_"]
    assert CoreCaseLedgerEntry.model_validate(both) == entry


def test_case_ledger_entry_derives_id_from_wire_spelled_coordinates() -> None:
    """An entry parsed off the wire carries ``context``/``logIndex``.

    The derivation must read the AS2 spelling too, or a wire-parsed entry
    keeps a random id instead of its ``{context}/log/{log_index}``
    coordinates.
    """
    entry = CoreCaseLedgerEntry.model_validate(
        {
            "context": "urn:uuid:case-wire",
            "logIndex": 3,
            "logObjectId": "urn:uuid:logobj-wire",
            "semanticType": "RS",
            "published": ACT_AT,
            "receivedAt": ACT_AT,
        }
    )
    assert entry.id_ == "urn:uuid:case-wire/log/3"


# --- #3578 AC-5/AC-6: AS2 envelope spelling on every core vocabulary entry ---

_ENVELOPE_SPELLING = {
    "media_type": "mediaType",
    "start_time": "startTime",
    "end_time": "endTime",
    "attributed_to": "attributedTo",
    "in_reply_to": "inReplyTo",
}


def test_every_core_vocabulary_entry_spells_the_as2_envelope_in_camel_case() -> (
    None
):
    """Each ``CORE_VOCABULARY`` entry dumps the shared AS2 envelope fields in
    AS2 camelCase, not snake_case (#3578 AC-5).

    Before the alias generator reached every core object (ARCH-25-002, ADR-0099),
    ten classes — ``CaseParticipant``, ``CaseActor`` and ``CaseReference``
    among them — dumped ``media_type`` / ``start_time`` / ``end_time`` /
    ``attributed_to`` verbatim.
    """
    from datetime import datetime

    from test.support.core_vocab import build_core_vocab

    when = datetime(2026, 1, 2, tzinfo=UTC)
    built, unconstructible = build_core_vocab(
        "envelope",
        {
            "media_type": "text/plain",
            "start_time": when,
            "end_time": when,
            "attributed_to": "urn:test:attributed-to:1",
            "in_reply_to": "urn:test:in-reply-to:1",
        },
    )
    assert not unconstructible, unconstructible
    misspelled = {
        name: sorted(
            field
            for field, camel in _ENVELOPE_SPELLING.items()
            if camel not in dumped or field in dumped
        )
        for name, obj in built
        if (dumped := obj.model_dump(by_alias=True, exclude_none=True))
    }
    misspelled = {name: bad for name, bad in misspelled.items() if bad}
    assert not misspelled, f"non-AS2 envelope spelling: {misspelled}"
