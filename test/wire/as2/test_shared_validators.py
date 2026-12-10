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

"""A field typed as a Vultron model runs that model's own compiled code (ADR-0233).

The roots ``CoreRecord`` and ``as_Base`` share each model's compiled
validator and serializer with every field typed as it, including a model
with an ``after`` or ``wrap`` model validator, which pydantic would otherwise
copy into every enclosing class (ARCH-26-001, ARCH-26-002).  Sharing changes
nothing a field accepts, refuses, chooses or dumps (ARCH-26-003).

The structural checks read the enclosing class's core schema, not memory: a
shared process's peak is a high-water mark an earlier test can already have
set.  Each behavioural check runs one model family twice, once on the
sharing roots and once on a twin whose hook builds the schema natively, and
compares the two.
"""

import pickle
import warnings
from collections import Counter
from collections.abc import Iterator
from typing import Annotated, Any, Literal, cast

import pytest
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    ModelWrapValidatorHandler,
    SerializerFunctionWrapHandler,
    ValidationError,
    field_validator,
    model_serializer,
    model_validator,
)
from pydantic_core import CoreSchema, PydanticSerializationError

from test.wire.as2.vocab._activity_build_driver import activity_classes
from vultron.core.models.base import CoreRecord
from vultron.core.models.base.shared_schema import (
    FUNCTION_ROOTS,
    _tag_fields,
    blocks_reuse,
    shared_root_ref,
)
from vultron.wire.as2.vocab.base.base import as_Base

_SHARING_ROOTS = (CoreRecord, as_Base)


def _model_nodes(
    node: object, parent: dict[str, Any] | None = None
) -> Iterator[tuple[dict[str, Any], dict[str, Any] | None]]:
    """Every ``model`` node in a core schema, with the node that holds it."""
    if isinstance(node, list):
        for item in node:
            yield from _model_nodes(item, parent)
        return
    if not isinstance(node, dict):
        return
    if node.get("type") == "model":
        yield node, parent
    for key, value in node.items():
        if key not in ("metadata", "cls"):
            yield from _model_nodes(value, node)


def _is_shared_field(node: dict[str, Any]) -> bool:
    """Whether *node* is the hook's call into a model's own compiled code."""
    return (
        "serialization" not in node
        and shared_root_ref(node["cls"]) is not None
        and node.get("ref") == shared_root_ref(node["cls"])
    )


def _copies(cls: type[BaseModel]) -> list[str]:
    """The nested models whose code *cls*'s compiled schema holds a copy of.

    A copy is a ``model`` node of another class that pydantic-core cannot
    reuse: one under an ``after``/``wrap`` model validator, or carrying a
    ``wrap`` model serializer.  Only models under the sharing roots count.
    """
    found = []
    for node, parent in _model_nodes(cls.__pydantic_core_schema__):
        nested = node["cls"]
        if nested is cls or not issubclass(nested, _SHARING_ROOTS):
            continue
        if _is_shared_field(node):
            continue
        wrapped = parent is not None and parent.get("type") in FUNCTION_ROOTS
        if wrapped or blocks_reuse(cast(CoreSchema, node)):
            found.append(nested.__name__)
    return sorted(set(found))


def _shared_fields(cls: type[BaseModel]) -> list[str]:
    return sorted(
        {
            node["cls"].__name__
            for node, _ in _model_nodes(cls.__pydantic_core_schema__)
            if node["cls"] is not cls and _is_shared_field(node)
        }
    )


class _NativeRecord(CoreRecord):
    """A ``CoreRecord`` whose subclasses compile their schemas as pydantic does."""

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[BaseModel], handler: GetCoreSchemaHandler, /
    ) -> CoreSchema:
        return handler(source)


class _Family:
    """One set of models, built over *root*; *calls* counts validator runs."""

    def __init__(self, root: type[CoreRecord]) -> None:
        self.calls: Counter[str] = Counter()
        calls = self.calls

        class Leaf(root):
            kind: Literal["leaf"] = "leaf"
            value: int = 0
            note: str | None = None

            @model_validator(mode="after")
            def _count(self) -> Leaf:
                calls["Leaf"] += 1
                if self.value < 0:
                    raise ValueError("value must not be negative")
                return self

            @model_serializer(mode="wrap")
            def _mark(
                self, handler: SerializerFunctionWrapHandler
            ) -> dict[str, Any]:
                return {**handler(self), "marked": True}

        class Wide(root):
            # A union of literals discriminates as one Literal does.
            kind: Literal["wide"] | Literal["broad"] = "wide"  # noqa: PYI030
            value: int = 0
            note: str | None = None
            extra_one: int = 0
            extra_two: int = 0

            @field_validator("kind")
            @classmethod
            def _same_kind(cls, kind: str) -> str:
                # A discriminator with a field validator still discriminates.
                return kind

            @model_validator(mode="after")
            def _count(self) -> Wide:
                calls["Wide"] += 1
                return self

        class Wrapped(root):
            value: int = 0

            @model_validator(mode="wrap")
            @classmethod
            def _count(
                cls, data: object, handler: ModelWrapValidatorHandler[Wrapped]
            ) -> Wrapped:
                calls["Wrapped"] += 1
                made = handler(data)
                if made.value < 0:
                    raise ValueError("value must not be negative")
                return made

        class Dumped(root):
            value: int = 0

            @model_serializer(mode="wrap")
            def _mark(
                self, handler: SerializerFunctionWrapHandler
            ) -> dict[str, Any]:
                return {**handler(self), "dumped": True}

        class Middle(root):
            leaf: Leaf
            leaves: list[Leaf] = Field(default_factory=list)
            either: Leaf | Wide | None = None
            wrapped: Wrapped | None = None
            dumped: Dumped | None = None

            @model_validator(mode="after")
            def _count(self) -> Middle:
                calls["Middle"] += 1
                return self

        class Top(root):
            middle: Middle
            tagged: (
                Annotated[Leaf | Wide, Field(discriminator="kind")] | None
            ) = None

        class Other(root):
            leaf: Leaf | None = None

        self.Leaf, self.Wide, self.Middle = Leaf, Wide, Middle
        self.Wrapped, self.Dumped = Wrapped, Dumped
        self.Top, self.Other = Top, Other


@pytest.fixture(scope="module")
def shared() -> _Family:
    return _Family(CoreRecord)


@pytest.fixture(scope="module")
def native() -> _Family:
    return _Family(_NativeRecord)


def _outcome(cls: type[BaseModel], data: object, **kwargs: Any) -> object:
    """What validating *data* gives: the dump and chosen classes, or the errors."""
    try:
        made = cls.model_validate(data, **kwargs)
    except ValidationError as error:
        return [(e["loc"], e["type"]) for e in error.errors()]
    either = getattr(getattr(made, "middle", made), "either", None)
    return (_without_ids(made.model_dump()), type(either).__name__)


def _without_ids(value: object) -> object:
    """*value* with the minted record ids removed, so two runs compare."""
    if isinstance(value, dict):
        return {k: _without_ids(v) for k, v in value.items() if k != "id_"}
    if isinstance(value, list):
        return [_without_ids(v) for v in value]
    return value


_INPUTS = [
    {"middle": {"leaf": {"value": 1}}},
    {"middle": {"leaf": {"value": 1}, "leaves": [{"value": 2}, {}]}},
    # A union member is chosen by the fields it sets: Wide sets more.
    {"middle": {"leaf": {}, "either": {"value": 1, "extra_one": 2}}},
    {"middle": {"leaf": {}, "either": {"value": 1}}},
    {"middle": {"leaf": {"value": -1}}},
    {"middle": {"leaf": {"value": "x"}, "either": {"value": "y"}}},
    {"middle": {"leaf": {"unknown": 1}}},
    {"middle": {"leaf": {}}, "tagged": {"kind": "wide", "extra_two": 3}},
    {"middle": {"leaf": {}}, "tagged": {"kind": "broad", "extra_two": 3}},
    {"middle": {"leaf": {}}, "tagged": {"kind": "other"}},
    {"middle": "not a mapping"},
    {"middle": {"leaf": {}, "wrapped": {"value": 1}, "dumped": {"value": 2}}},
    {"middle": {"leaf": {}, "wrapped": {"value": -1}}},
]


@pytest.mark.spec("ARCH-26-001")
def test_an_enclosing_class_holds_no_copy_of_a_model_with_an_after_validator(
    shared: _Family, native: _Family
) -> None:
    for enclosing in (shared.Middle, shared.Top, shared.Other):
        assert _copies(enclosing) == []
        assert "Leaf" in _shared_fields(enclosing)
        assert "Prebuilt" in repr(enclosing.__pydantic_validator__)
    # The check finds the copies pydantic makes without the hook.
    assert "Leaf" in _copies(native.Middle)


@pytest.mark.spec("ARCH-26-001")
@pytest.mark.spec("ARCH-26-002")
def test_no_wire_activity_class_holds_a_copy_of_a_nested_model() -> None:
    classes = activity_classes()
    for cls in classes.values():
        if not cls.__pydantic_complete__:
            cls.model_rebuild()
    copies = {name: _copies(cls) for name, cls in classes.items()}
    assert {name: found for name, found in copies.items() if found} == {}
    shared_anywhere = {
        nested for cls in classes.values() for nested in _shared_fields(cls)
    }
    assert {"VulnerabilityCase", "CaseParticipant"} <= shared_anywhere


@pytest.mark.spec("ARCH-26-002")
def test_a_shared_field_serializes_through_the_models_own_serializer(
    shared: _Family,
) -> None:
    middle = shared.Middle.model_validate({"leaf": {"value": 4}})
    assert "Prebuilt" in repr(shared.Middle.__pydantic_serializer__)
    for by_alias in (True, False):
        for mode in ("python", "json"):
            alone = middle.leaf.model_dump(mode=mode, by_alias=by_alias)
            nested = middle.model_dump(mode=mode, by_alias=by_alias)["leaf"]
            assert nested == alone
            assert alone["marked"] is True


@pytest.mark.spec("ARCH-26-003")
def test_an_after_validator_runs_once_per_instance_however_deep(
    shared: _Family,
) -> None:
    shared.calls.clear()
    shared.Leaf.model_validate({"value": 1})
    assert shared.calls == Counter({"Leaf": 1})

    shared.calls.clear()
    shared.Middle.model_validate({"leaf": {"value": 1}})
    assert shared.calls == Counter({"Leaf": 1, "Middle": 1})

    shared.calls.clear()
    shared.Top.model_validate_json(
        '{"middle": {"leaf": {"value": 1}, "leaves": [{"value": 2}]}}'
    )
    assert shared.calls == Counter({"Leaf": 2, "Middle": 1})


@pytest.mark.spec("ARCH-26-003")
def test_a_wrap_validator_runs_once_per_instance_however_deep(
    shared: _Family,
) -> None:
    shared.calls.clear()
    shared.Wrapped.model_validate({"value": 1})
    assert shared.calls == Counter({"Wrapped": 1})

    shared.calls.clear()
    shared.Top.model_validate(
        {"middle": {"leaf": {}, "wrapped": {"value": 1}}}
    )
    assert shared.calls == Counter({"Leaf": 1, "Middle": 1, "Wrapped": 1})


@pytest.mark.spec("ARCH-26-003")
def test_assigning_a_field_of_a_shared_model_runs_its_validator_once(
    shared: _Family,
) -> None:
    middle = shared.Middle.model_validate({"leaf": {"value": 1}})
    shared.calls.clear()
    middle.leaf.value = 2
    assert shared.calls == Counter({"Leaf": 1})
    with pytest.raises(ValidationError):
        middle.leaf.value = -1
    assert middle.leaf.value == 2


@pytest.mark.spec("ARCH-26-001")
@pytest.mark.spec("ARCH-26-003")
@pytest.mark.parametrize("data", _INPUTS)
@pytest.mark.parametrize(
    "options",
    [{}, {"strict": True}, {"context": {"k": 1}}, {"by_name": True}],
    ids=["lax", "strict", "context", "by-name"],
)
def test_a_shared_field_accepts_refuses_and_chooses_as_a_copy_does(
    shared: _Family,
    native: _Family,
    data: dict[str, Any],
    options: dict[str, Any],
) -> None:
    """Same dumps, chosen union members, and error locations and types."""
    assert _outcome(shared.Top, data, **options) == _outcome(
        native.Top, data, **options
    )


@pytest.mark.spec("ARCH-26-001")
def test_a_shared_field_reads_attributes_as_a_copy_does(
    shared: _Family, native: _Family
) -> None:
    class _Source:
        def __init__(self, **values: object) -> None:
            self.__dict__.update(values)

    data = _Source(
        id_="urn:uuid:0",
        type_=None,
        name=None,
        leaf=_Source(id_="urn:uuid:1", value=3, kind="leaf", note=None),
    )
    made = [
        _outcome(family.Middle, data, from_attributes=True)
        for family in (shared, native)
    ]
    assert made[0] == made[1]
    assert isinstance(made[0], tuple)


@pytest.mark.spec("ARCH-26-001")
def test_a_shared_field_takes_a_model_instance_as_a_copy_does(
    shared: _Family, native: _Family
) -> None:
    """The instance is kept, and its validators run as often as a copy runs them."""
    runs = []
    for family in (shared, native):
        leaf = family.Leaf(value=5)
        family.calls.clear()
        assert family.Middle(leaf=leaf).leaf is leaf
        runs.append(dict(family.calls))
    assert runs[0] == runs[1]


@pytest.mark.spec("ARCH-26-002")
@pytest.mark.parametrize("mode", ["validation", "serialization"])
@pytest.mark.parametrize("by_alias", [True, False])
def test_a_shared_field_keeps_the_models_json_schema(
    shared: _Family,
    native: _Family,
    mode: Literal["validation", "serialization"],
    by_alias: bool,
) -> None:
    for name in ("Top", "Middle", "Other"):
        assert getattr(shared, name).model_json_schema(
            mode=mode, by_alias=by_alias
        ) == getattr(native, name).model_json_schema(
            mode=mode, by_alias=by_alias
        )


def test_a_forced_rebuild_of_an_enclosing_class_fails_loudly() -> None:
    """A forced rebuild compiles no shared code, so its field is refused."""

    class _Leaf(CoreRecord):
        @model_validator(mode="after")
        def _keep(self) -> _Leaf:
            return self

    class _Holder(CoreRecord):
        model_config = ConfigDict(extra="forbid")
        leaf: _Leaf

    held = _Holder.model_validate({"leaf": {}})
    _Holder.model_rebuild(force=True)
    with pytest.raises(RuntimeError, match="ADR-0233"):
        _Holder.model_validate({"leaf": {}})
    with pytest.raises(PydanticSerializationError, match="ADR-0233"):
        held.model_dump()


class _PickledLeaf(CoreRecord):
    @model_validator(mode="after")
    def _keep(self) -> _PickledLeaf:
        return self


class _PickledHolder(CoreRecord):
    leaf: _PickledLeaf


def test_an_unpickled_validator_fails_loudly() -> None:
    """Unpickling compiles without shared code too, so it refuses as well."""
    pickled = pickle.dumps(_PickledHolder.__pydantic_validator__)
    validator = pickle.loads(pickled)  # noqa: S301 - bytes made just above
    with pytest.raises(RuntimeError, match="ADR-0233"):
        validator.validate_python({"leaf": {}})


@pytest.mark.spec("ARCH-26-002")
def test_a_model_with_only_a_wrap_serializer_is_shared(
    shared: _Family, native: _Family
) -> None:
    assert "Dumped" in _shared_fields(shared.Middle)
    assert "Dumped" in _copies(native.Middle)
    middle = shared.Middle.model_validate({"leaf": {}, "dumped": {"value": 2}})
    dumped = middle.dumped
    assert dumped is not None
    assert middle.model_dump()["dumped"] == dumped.model_dump()
    assert dumped.model_dump()["dumped"] is True


def test_a_model_without_model_fields_carries_no_discriminator_fields() -> (
    None
):
    own = {
        "definitions": [
            {"type": "model", "ref": "r", "schema": {"type": "any"}}
        ]
    }
    assert _tag_fields(own, "r") == {}


def test_the_field_schema_keeps_every_field_that_can_discriminate() -> None:
    """A ``Literal``, ``None`` or a union of them is kept; anything else not."""
    literal = {"type": "literal", "expected": ["a"]}
    fields = {
        "plain": {"type": "model-field", "schema": literal},
        "none": {"type": "model-field", "schema": {"type": "none"}},
        "union": {
            "type": "model-field",
            "schema": {
                "type": "default",
                "default": "a",
                "schema": {
                    "type": "union",
                    "choices": [literal, ({"type": "none"}, "none")],
                },
            },
        },
        "mixed": {
            "type": "model-field",
            "schema": {"type": "union", "choices": [literal, {"type": "int"}]},
        },
        "number": {"type": "model-field", "schema": {"type": "int"}},
    }
    own = {
        "definitions": [
            {
                "type": "model",
                "ref": "r",
                "schema": {"type": "model-fields", "fields": fields},
            }
        ]
    }
    assert sorted(_tag_fields(own, "r")) == ["none", "plain", "union"]


class _OverridingLeaf(CoreRecord):
    value: int = 0

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[BaseModel], handler: GetCoreSchemaHandler, /
    ) -> CoreSchema:
        return super().__get_pydantic_core_schema__(source, handler)

    @model_validator(mode="after")
    def _keep(self) -> _OverridingLeaf:
        return self


class _BypassingLeaf(CoreRecord):
    value: int = 0

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: type[BaseModel], handler: GetCoreSchemaHandler, /
    ) -> CoreSchema:
        return handler(source)

    @model_validator(mode="after")
    def _keep(self) -> _BypassingLeaf:
        return self


@pytest.mark.spec("ARCH-26-001")
def test_an_override_returning_super_keeps_the_sharing() -> None:
    """The documented override keeps the sharing; ``handler(source)`` loses it."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")

        class _Holder(CoreRecord):
            kept: _OverridingLeaf
            lost: _BypassingLeaf

    assert _shared_fields(_Holder) == ["_OverridingLeaf"]
    assert _copies(_Holder) == ["_BypassingLeaf"]
    made = _Holder.model_validate({"kept": {"value": 1}, "lost": {"value": 2}})
    assert (made.kept.value, made.lost.value) == (1, 2)


class _Unresolvable(CoreRecord):
    missing: _NeverDefined  # noqa: F821  # pyright: ignore[reportUndefinedVariable]

    @model_validator(mode="after")
    def _keep(self) -> _Unresolvable:
        return self


def test_a_field_typed_as_a_model_that_cannot_build_leaves_it_to_pydantic() -> (
    None
):
    """An unresolvable nested model stays unbuilt, and so does its holder."""

    class _Holder(CoreRecord):
        held: _Unresolvable

    assert not _Unresolvable.__pydantic_complete__
    assert not _Holder.__pydantic_complete__


def test_a_nested_model_that_cannot_build_alone_is_left_to_its_holder() -> (
    None
):
    """A name only the holder's build resolves leaves the nested model unbuilt.

    The holder then compiles a copy of it as pydantic does, and validates,
    dumps and runs its validator as a native holder does.
    """

    def build(root: type[CoreRecord]) -> tuple[type[CoreRecord], Counter[str]]:
        calls: Counter[str] = Counter()

        class Leaf(root):
            # A string: a bare name would close over Later, which resolves.
            later: "Later | None" = None  # noqa: UP037

            @model_validator(mode="after")
            def _count(self) -> Leaf:
                calls["Leaf"] += 1
                return self

        class Later(root):
            value: int = 0

        class Holder(root):
            leaf: Leaf

        assert not Leaf.__pydantic_complete__
        return Holder, calls

    holder, calls = build(CoreRecord)
    twin, twin_calls = build(_NativeRecord)
    assert holder.__pydantic_complete__
    data = {"leaf": {"later": {"value": 2}}}
    assert _without_ids(holder.model_validate(data).model_dump()) == (
        _without_ids(twin.model_validate(data).model_dump())
    )
    assert calls == twin_calls == Counter({"Leaf": 1})


class _DeferredLeaf(CoreRecord):
    model_config = ConfigDict(defer_build=True)
    value: int = 0

    @model_validator(mode="after")
    def _keep(self) -> _DeferredLeaf:
        return self


class _DeferredPeer(CoreRecord):
    model_config = ConfigDict(defer_build=True)
    other: _DeferredOther | None = None

    @model_validator(mode="after")
    def _keep(self) -> _DeferredPeer:
        return self


class _DeferredOther(CoreRecord):
    model_config = ConfigDict(defer_build=True)
    peer: _DeferredPeer | None = None

    @model_validator(mode="after")
    def _keep(self) -> _DeferredOther:
        return self


@pytest.mark.spec("ARCH-26-001")
def test_a_field_typed_as_an_unbuilt_deferred_model_builds_and_shares_it() -> (
    None
):
    """Building the enclosing class first still leaves it no copy (#6958)."""
    assert not _DeferredLeaf.__pydantic_complete__

    class _Holder(CoreRecord):
        leaf: _DeferredLeaf

    assert _DeferredLeaf.__pydantic_complete__
    assert _copies(_Holder) == []
    assert _shared_fields(_Holder) == ["_DeferredLeaf"]
    assert _Holder.model_validate({"leaf": {"value": 2}}).leaf.value == 2


def test_two_deferred_models_naming_each_other_build_and_validate() -> None:
    """The first one used shares the second's code.

    The second, built from within the first's build, compiles the first as
    pydantic does: the first is not built yet, and building it again from
    within would recurse.
    """
    made = _DeferredOther.model_validate({"peer": {"other": {"peer": None}}})
    assert isinstance(made.peer, _DeferredPeer)
    assert isinstance(made.peer.other, _DeferredOther)
    assert _DeferredPeer.__pydantic_complete__
    assert _shared_fields(_DeferredOther) == ["_DeferredPeer"]
    assert _copies(_DeferredOther) == []
