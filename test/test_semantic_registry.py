"""Tests for the unified SemanticRegistry module."""

import importlib

import pytest

from test.support.signatures import signature_of
from vultron.core.behaviors.sender_entitlement import AddresseeSide
from vultron.core.models.enums import VultronObjectType as VOtype
from vultron.core.models.events import MessageSemantics
from vultron.core.models.events.base import VultronEvent
from vultron.errors import RegistryOrderError
from vultron.semantic_registry import (
    SEMANTIC_REGISTRY,
    lookup_entry,
    semantics_to_activity_class,
    use_case_map,
)
from vultron.semantic_registry._entry import SemanticEntry
from vultron.semantic_registry._occasion import MessagePage, Occasion
from vultron.semantic_registry._order import _validate_registry_order
from vultron.wire.as2.enums import as_TransitiveActivityType as TAtype
from vultron.wire.as2.extractor import ActivityPattern
from vultron.wire.as2.extractor._pattern import InlineActivityObjectPattern


@pytest.mark.spec("SE-03-001")
@pytest.mark.spec("VAM-01-001")
def test_registry_covers_all_semantics() -> None:
    registered = {e.semantics for e in SEMANTIC_REGISTRY}
    assert registered == set(MessageSemantics)


@pytest.mark.spec("VAM-09-002")
def test_registry_unknown_is_last_and_has_no_pattern() -> None:
    """UNKNOWN has a registry entry, but no pattern the match loop can select.

    VAM-09-002. The entry itself is required — `lookup_entry()` resolves the
    fallback event class and use case through it. What must be absent is the
    `pattern`, otherwise `find_matching_semantics()` could return UNKNOWN by a
    pattern match rather than by exhausting the loop.
    """
    assert SEMANTIC_REGISTRY[-1].semantics == MessageSemantics.UNKNOWN
    assert SEMANTIC_REGISTRY[-1].pattern is None


@pytest.mark.spec("SE-04-002")
def test_registry_unresolvable_object_is_second_to_last() -> None:
    assert (
        SEMANTIC_REGISTRY[-2].semantics
        == MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT
    )


@pytest.mark.spec("SE-03-001")
@pytest.mark.spec("SE-05-001")
def test_non_unknown_entries_have_patterns() -> None:
    _no_pattern_sentinels = {
        MessageSemantics.UNKNOWN,
        MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT,
    }
    missing = [
        e.semantics
        for e in SEMANTIC_REGISTRY
        if e.semantics not in _no_pattern_sentinels and e.pattern is None
    ]
    assert not missing, f"Missing patterns: {missing}"


def test_non_unknown_entries_have_event_class() -> None:
    missing = [
        e.semantics
        for e in SEMANTIC_REGISTRY
        if e.semantics != MessageSemantics.UNKNOWN and e.event_class is None
    ]
    assert not missing, f"Missing event_class: {missing}"


@pytest.mark.spec("SE-05-002")
@pytest.mark.spec("DR-02-002")
def test_use_case_map_holds_exactly_the_handled_entries() -> None:
    """A semantic type is routed only when its entry names a use case.

    An entry with no use case is recognized but not handled, so it is absent
    from the routing table and its activity is reported as "no use case
    found" (ADR-0140 item 5).  Every handled entry routes to its own class.
    """
    handled = {
        e.semantics: e.use_case_class
        for e in SEMANTIC_REGISTRY
        if e.use_case_class is not None
    }
    assert use_case_map() == handled
    assert all(
        e.handled is (e.semantics in handled) for e in SEMANTIC_REGISTRY
    )


@pytest.mark.spec("SE-05-002")
@pytest.mark.spec("DR-02-002")
def test_use_case_map_omits_an_entry_with_no_use_case(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unhandled entry is recognized, so it stays in the registry, but it
    is not routed.  The CASE_MANAGER-only types are unhandled, and one more
    stands in so the test does not rest on them alone."""
    import dataclasses

    import vultron.semantic_registry as registry

    unhandled = MessageSemantics.ADD_NOTE_TO_CASE
    monkeypatch.setattr(
        registry,
        "SEMANTIC_REGISTRY",
        [
            dataclasses.replace(e, use_case_class=None)
            if e.semantics is unhandled
            else e
            for e in SEMANTIC_REGISTRY
        ],
    )

    ucm = registry.use_case_map()

    assert unhandled not in ucm
    assert set(ucm) == set(MessageSemantics) - {
        unhandled,
        MessageSemantics.UNDO_INVITE_TO_EMBARGO_ON_CASE,
        MessageSemantics.ADD_CASE_PARTICIPANT_TO_CASE,
        MessageSemantics.UPDATE_CASE_PARTICIPANT,
        MessageSemantics.UPDATE_CASE_OWNER,
        MessageSemantics.ADD_VULNERABILITY_ITEM_TO_CASE,
        MessageSemantics.ADD_CASE_REFERENCE_TO_CASE,
        MessageSemantics.UPDATE_VULNERABILITY_ITEM,
        MessageSemantics.ADD_PRODUCT_TO_PARTICIPANT,
        MessageSemantics.UPDATE_PRODUCT,
        MessageSemantics.CREATE_EMBARGO_EVENT,
        MessageSemantics.CREATE_EMBARGO_CONSENT,
        MessageSemantics.UPDATE_EMBARGO_CONSENT,
    }


@pytest.mark.spec("SE-05-002")
@pytest.mark.spec("SE-04-002")
def test_every_dispatcher_fallback_routes_to_a_use_case() -> None:
    """An unrecognized activity still takes the SE-04 path through a handler."""
    ucm = use_case_map()
    assert {
        MessageSemantics.UNKNOWN,
        MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT,
    } <= set(ucm)


@pytest.mark.spec("SE-04-002")
def test_each_sentinel_routes_to_its_own_use_case() -> None:
    """Each cause of an unrecognized activity reaches its own handler."""
    from vultron.core.use_cases.received.unknown import (
        UnknownUseCase,
        UnresolvableObjectUseCase,
    )

    ucm = use_case_map()
    assert ucm[MessageSemantics.UNKNOWN] is UnknownUseCase
    assert (
        ucm[MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT]
        is UnresolvableObjectUseCase
    )


@pytest.mark.spec("HP-02-002")
@pytest.mark.spec("HP-03-002")
def test_each_use_case_accepts_the_event_class_its_semantics_route() -> None:
    """Each registry row pairs a semantics with a handler that reads its event.

    The dispatcher keys on ``event.semantic_type``; the handler it reaches must
    annotate ``request`` as exactly that row's ``event_class``, so
    the semantics verified at dispatch and the typed event the handler reads
    are the same registry row.
    """
    mismatched: dict[str, str] = {}
    checked = 0
    for entry in SEMANTIC_REGISTRY:
        if entry.event_class is None or entry.use_case_class is None:
            continue
        checked += 1
        annotation = (
            signature_of(entry.use_case_class.__init__)
            .parameters["request"]
            .annotation
        )
        # A ``TYPE_CHECKING``-only name elsewhere in the signature keeps
        # ``get_type_hints`` from resolving, so compare by name: the handler
        # annotates ``request`` as exactly the event class its row routes.
        name = getattr(annotation, "__name__", None) or str(annotation)
        if name != entry.event_class.__name__:
            mismatched[entry.semantics.name] = (
                f"{entry.use_case_class.__name__}(request: {name}) "
                f"routed for {entry.event_class.__name__}"
            )
    assert checked > 0, "no registry entries carry both classes"
    assert mismatched == {}, mismatched


@pytest.mark.spec("SE-02-001")
def test_lookup_entry_returns_correct_entry() -> None:
    entry = lookup_entry(MessageSemantics.CREATE_REPORT)
    assert entry is not None
    assert entry.semantics == MessageSemantics.CREATE_REPORT


def test_lookup_entry_unknown_returns_unknown() -> None:
    entry = lookup_entry(MessageSemantics.UNKNOWN)
    assert entry is not None
    assert entry.semantics == MessageSemantics.UNKNOWN


@pytest.mark.spec("VAM-01-001")
def test_semantics_to_activity_class_excludes_none_wire_class() -> None:
    mapping = semantics_to_activity_class()
    for semantics, cls in mapping.items():
        assert cls is not None, f"{semantics} mapped to None"


@pytest.mark.spec("VAM-01-001")
def test_no_duplicate_semantics() -> None:
    seen = set()
    for entry in SEMANTIC_REGISTRY:
        assert entry.semantics not in seen, f"Duplicate: {entry.semantics}"
        seen.add(entry.semantics)


# ---------------------------------------------------------------------------
# _validate_registry_order() unit tests
# ---------------------------------------------------------------------------


class _StubEvent(VultronEvent):
    """Minimal VultronEvent subclass for use in validator unit tests."""


class _StubUseCase:
    """Minimal use-case stub for use in validator unit tests."""


def _make_entry(
    semantics: MessageSemantics, pattern: ActivityPattern
) -> SemanticEntry:
    return SemanticEntry(
        semantics=semantics,
        pattern=pattern,
        event_class=_StubEvent,
        use_case_class=_StubUseCase,
        phrase="{actor} performed an action",
        occasions=(
            Occasion(
                when="a stub situation arises",
                anchor="stub",
                addressee=AddresseeSide.CASE_MANAGER,
                heading="Stub",
                description="Stands in for a real occasion.",
                example="stub_example",
            ),
        ),
        page=MessagePage.GENERAL,
    )


@pytest.mark.spec("SE-03-002")
@pytest.mark.spec("VAM-01-003")
def test_validate_registry_order_valid_ordering_passes() -> None:
    """Specific-before-general ordering must not raise."""
    # specific: Create + VulnerabilityReport object
    specific = _make_entry(
        MessageSemantics.CREATE_REPORT,
        ActivityPattern(
            activity_=TAtype.CREATE,
            object_=VOtype.VULNERABILITY_REPORT,
        ),
    )
    # general: Create only
    general = _make_entry(
        MessageSemantics.CREATE_CASE,
        ActivityPattern(activity_=TAtype.CREATE),
    )
    # specific first — correct order
    _validate_registry_order([specific, general])


@pytest.mark.spec("SE-03-002")
@pytest.mark.spec("VAM-01-003")
@pytest.mark.spec("SE-08-006")
def test_validate_registry_order_reversed_pair_raises() -> None:
    """General-before-specific ordering must raise RegistryOrderError."""
    specific = _make_entry(
        MessageSemantics.CREATE_REPORT,
        ActivityPattern(
            activity_=TAtype.CREATE,
            object_=VOtype.VULNERABILITY_REPORT,
        ),
    )
    general = _make_entry(
        MessageSemantics.CREATE_CASE,
        ActivityPattern(activity_=TAtype.CREATE),
    )
    # general first — wrong order
    with pytest.raises(RegistryOrderError):
        _validate_registry_order([general, specific])


def _inline_activity_reject_entry() -> SemanticEntry:
    return _make_entry(
        MessageSemantics.REFUSAL_NOTICE,
        InlineActivityObjectPattern(activity_=TAtype.REJECT),
    )


def _reject_of(verb: TAtype) -> SemanticEntry:
    return _make_entry(
        MessageSemantics.REJECT_CASE_OWNERSHIP_TRANSFER,
        ActivityPattern(
            activity_=TAtype.REJECT,
            object_=ActivityPattern(activity_=verb),
        ),
    )


@pytest.mark.spec("SE-03-002")
@pytest.mark.parametrize("verb", [TAtype.INVITE, TAtype.OFFER])
def test_an_entry_after_an_inline_activity_catch_all_it_shadows_raises(
    verb: TAtype,
) -> None:
    """The catch-all takes every inline verb, so it shadows each one."""
    with pytest.raises(RegistryOrderError, match="never reached"):
        _validate_registry_order(
            [_inline_activity_reject_entry(), _reject_of(verb)]
        )


@pytest.mark.spec("SE-03-002")
def test_an_inline_activity_catch_all_last_passes() -> None:
    _validate_registry_order(
        [_reject_of(TAtype.OFFER), _inline_activity_reject_entry()]
    )


@pytest.mark.spec("SE-03-002")
def test_validate_registry_order_same_specificity_passes() -> None:
    """Entries with identical pattern dumps must not raise.

    The import-time guard checks only strict-subset violations; equal-specificity
    (ambiguous) pairs are left to test_non_overlapping_activity_patterns().
    """
    pattern_a = _make_entry(
        MessageSemantics.CREATE_REPORT,
        ActivityPattern(
            activity_=TAtype.CREATE,
            object_=VOtype.VULNERABILITY_REPORT,
        ),
    )
    pattern_b = _make_entry(
        MessageSemantics.CREATE_CASE,
        ActivityPattern(
            activity_=TAtype.CREATE,
            object_=VOtype.VULNERABILITY_REPORT,
        ),
    )
    _validate_registry_order([pattern_a, pattern_b])


@pytest.mark.spec("SE-03-002")
@pytest.mark.spec("VAM-01-003")
@pytest.mark.spec("SE-08-006")
def test_live_registry_import_guard_passes() -> None:
    """Reload semantic_registry to exercise the import-time order guard.

    Verifies that _validate_registry_order(SEMANTIC_REGISTRY) is called at
    module load and does not raise for the live registry.
    """
    import vultron.semantic_registry

    importlib.reload(vultron.semantic_registry)


# ---------------------------------------------------------------------------
# SE-07 phrase field requirements (AC-6)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry", SEMANTIC_REGISTRY, ids=lambda e: e.semantics.name
)
def test_every_entry_has_non_empty_phrase(entry: SemanticEntry) -> None:
    """Every registry entry MUST have a non-empty phrase (SE-07-001, SE-07-003)."""
    assert entry.phrase, f"{entry.semantics.name} has empty phrase"


@pytest.mark.parametrize(
    "entry", SEMANTIC_REGISTRY, ids=lambda e: e.semantics.name
)
def test_phrase_format_map_with_defaults_returns_non_empty(
    entry: SemanticEntry,
) -> None:
    """Phrase format_map with defaultdict fallback must not raise and return
    a non-empty string (SE-07-004)."""
    from collections import defaultdict

    slots: dict[str, str] = defaultdict(lambda: "X")
    result = entry.phrase.format_map(slots)
    assert result, (
        f"{entry.semantics.name} phrase produced empty string after format_map"
    )


def test_create_case_proposal_phrase_has_no_target_slot() -> None:
    """CREATE_CASE_PROPOSAL must not reference a ``{target}`` slot (#1787).

    ``create_case_proposal_activity`` builds a ``Create(CaseProposal)`` with
    no ``target`` field, so a ``{target}`` slot can never be filled at render
    time and always resolves to the em-dash fallback — producing a dangling
    ``"proposed a case to —"``.  The two SE-07 tests above do not catch this:
    they fill every slot from a ``defaultdict``, so an unfillable slot still
    renders non-empty.  Pin the phrase to a form that carries no ``{target}``.
    """
    entry = lookup_entry(MessageSemantics.CREATE_CASE_PROPOSAL)
    assert "{target}" not in entry.phrase, (
        "CREATE_CASE_PROPOSAL phrase references {target}, but the factory "
        "sets no target; the slot renders as a dangling em-dash. See #1787."
    )


# SE-07-005 — structural slot-allowlist test (CONCERN-1898)
_RUNTIME_POPULATED_SLOTS = frozenset({"actor", "object", "target"})
_RESERVED_UNPOPULATED_SLOTS = frozenset({"context", "origin", "inner_object"})


def test_no_phrase_uses_unpopulated_slots() -> None:
    """No phrase may reference a slot the render pipeline never fills (SE-07-005).

    The runtime render pipeline (``CaseTimelineEvent.summary``,
    ``event_phrase()``) only populates ``{actor}``, ``{object}``, and
    ``{target}``.  A phrase referencing ``{context}``, ``{origin}``, or
    ``{inner_object}`` passes ``test_phrase_format_map_with_defaults_returns_non_empty``
    (which uses a ``defaultdict`` that fills every slot) but produces a dangling
    ``"—"`` in production because those slots are never set at render time.
    This test makes unfillable-slot bugs a CI failure (CONCERN-1898).
    """
    import re

    slot_re = re.compile(r"\{(\w+)\}")
    violations: list[str] = []
    for entry in SEMANTIC_REGISTRY:
        slots = set(slot_re.findall(entry.phrase))
        bad = slots & _RESERVED_UNPOPULATED_SLOTS
        if bad:
            violations.append(
                f"{entry.semantics.name}: phrase={entry.phrase!r} uses "
                f"unpopulated slot(s) {sorted(bad)}"
            )
    assert not violations, (
        "The following phrases reference slots the render pipeline never fills:\n"
        + "\n".join(violations)
        + "\nUse only {actor}, {object}, {target}. "
        "If the pipeline is extended to populate a new slot, update "
        "_RUNTIME_POPULATED_SLOTS in this test."
    )


@pytest.mark.parametrize(
    "entry", SEMANTIC_REGISTRY, ids=lambda e: e.semantics.name
)
def test_no_phrase_uses_unknown_slots(entry: SemanticEntry) -> None:
    """Every slot name in a phrase must be a known identifier (SE-07-002).

    Catches typos like ``{actr}`` or new slot names introduced without
    updating the allowlist.  Valid slot names are the runtime-populated set
    plus the reserved-for-future set documented in SE-07-002.
    """
    import re

    all_known = _RUNTIME_POPULATED_SLOTS | _RESERVED_UNPOPULATED_SLOTS
    slot_re = re.compile(r"\{(\w+)\}")
    slots = set(slot_re.findall(entry.phrase))
    unknown = slots - all_known
    assert not unknown, (
        f"{entry.semantics.name}: phrase={entry.phrase!r} uses unknown "
        f"slot(s) {sorted(unknown)}. Valid names: {sorted(all_known)}"
    )


# ---------------------------------------------------------------------------
# SE-07-006 — parametrised behavioural render check (AC-2, AC-4)
# ---------------------------------------------------------------------------


_TRAILING_DASH_XFAIL_REASONS: dict[MessageSemantics, str] = {}


@pytest.mark.spec("SE-07-006")
@pytest.mark.parametrize(
    "entry",
    [
        (
            pytest.param(
                e,
                id=e.semantics.name,
                marks=[
                    pytest.mark.xfail(
                        strict=True,
                        reason=_TRAILING_DASH_XFAIL_REASONS[e.semantics],
                    )
                ],
            )
            if e.semantics in _TRAILING_DASH_XFAIL_REASONS
            else pytest.param(e, id=e.semantics.name)
        )
        for e in SEMANTIC_REGISTRY
    ],
)
def test_event_phrase_render_no_dangling_output(entry: SemanticEntry) -> None:
    """Parametrised: event_phrase() must not produce trailing em-dash or leave
    un-substituted ``{slot}`` markers for any semantic type (SE-07-006, AC-2, AC-4).

    Calls the real runtime render function — unlike the SE-07-004 defaultdict
    test, which fills every slot (including reserved ones), masking the class of
    bug where a phrase references a slot the runtime never populates.
    """
    import re

    from vultron.demo.report import event_phrase

    _slot_re = re.compile(r"\{(\w+)\}")
    result = event_phrase(entry.semantics.value)
    assert not result.endswith("—"), (
        f"{entry.semantics.name}: event_phrase() ends with '—': {result!r}"
    )
    assert not _slot_re.search(result), (
        f"{entry.semantics.name}: event_phrase() left un-substituted slot: {result!r}"
    )
