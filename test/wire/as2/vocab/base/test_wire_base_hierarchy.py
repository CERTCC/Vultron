#!/usr/bin/env python
"""Boundary tests verifying the wire base hierarchy has its own root.

ARCH-25-004 (ADR-0099) retired the shared root that issue #799 introduced:
``as_Base`` now stands on ``BaseModel`` directly, so no wire class inherits
core fields, configuration or registration hooks (ARCH-12-001, ARCH-12-002).
"""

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

import json
from datetime import UTC, datetime
from typing import Literal

import pytest
from pydantic import BaseModel, Field, ValidationError

from test.support.objects import make, with_times
from vultron.core.models._helpers import URN_UUID_PREFIX
from vultron.core.models.base import CoreObject, CoreRecord
from vultron.wire.as2.vocab.base.base import (
    ACTIVITY_STREAMS_NS,
    VULTRON_CONTEXT_URI,
    as_Base,
)
from vultron.wire.as2.vocab.base.links import as_Link
from vultron.wire.as2.vocab.base.objects.base import as_Object
from vultron.wire.as2.vocab.base.registry import VOCABULARY, WIRE_TYPE_MAP

# --- Own root (ARCH-25-004, ARCH-12-001; ADR-0099) -----------------------------


def test_as_base_stands_directly_on_base_model() -> None:
    """``as_Base`` has its own root; nothing core sits between it and Pydantic."""
    assert as_Base.__bases__ == (BaseModel,)


def test_wire_base_inherits_no_core_root() -> None:
    """Neither wire base inherits either core root."""
    for wire_cls in (as_Base, as_Object):
        assert not issubclass(wire_cls, CoreRecord)
        assert not issubclass(wire_cls, CoreObject)


def test_as_object_still_inherits_as_base() -> None:
    """Wire-branch shape preserved: as_Object -> as_Base."""
    assert issubclass(as_Object, as_Base)


def test_as_object_mro_is_wire_only() -> None:
    """No ``vultron.core`` class appears in ``as_Object``'s MRO."""
    core_bases = [
        cls.__qualname__
        for cls in as_Object.__mro__
        if cls.__module__.startswith("vultron.core")
    ]
    assert core_bases == []


# --- Field-precedence / wire-semantics preserved ---------------------------


def test_as_base_id_uses_wire_default() -> None:
    """as_Base.id_ defaults through the shared minter (urn:uuid: prefix)."""
    obj = as_Base()
    assert obj.id_.startswith(URN_UUID_PREFIX)


@pytest.mark.spec("VM-10-002")
def test_as_base_context_is_the_default_list() -> None:
    """Wire branch: context_ defaults to AS2 then Vultron (VM-10-001).

    AS2 first, so a receiver that does not process JSON-LD still finds it;
    then the Vultron context, so Vultron terms expand (#5168, #6006).
    """
    obj = as_Base()
    assert obj.context_ == [ACTIVITY_STREAMS_NS, VULTRON_CONTEXT_URI]


def test_as_base_default_context_is_a_fresh_list() -> None:
    """Each object gets its own default list, so mutating one leaves others."""
    first, second = as_Base(), as_Base()
    assert isinstance(first.context_, list)
    first.context_.append("urn:x:extra")
    assert second.context_ == [ACTIVITY_STREAMS_NS, VULTRON_CONTEXT_URI]


def test_as_base_type_set_from_class_name() -> None:
    """Wire model_validator sets type_ from stripped class name."""
    obj = as_Base()
    assert obj.type_ == "Base"


def test_as_base_context_alias_accepted() -> None:
    """@context validation alias still accepted on as_Base."""
    obj = as_Base.model_validate(
        with_times(
            as_Base, {"@context": "https://www.w3.org/ns/activitystreams"}
        )
    )
    assert obj.context_ == "https://www.w3.org/ns/activitystreams"


def test_as_object_type_set_from_class_name() -> None:
    """Wire model_validator sets type_ from stripped class name on as_Object."""
    obj = make(as_Object)
    assert obj.type_ == "Object"


def test_as_object_published_defaults_to_now() -> None:
    """as_Object.published default still provided (from as_Object field def)."""
    obj = make(as_Object)
    assert obj.published is not None


def test_as_object_datetime_roundtrip() -> None:
    """as_Object wire datetime validators still accept ISO strings."""
    iso = "2026-01-15T12:00:00+00:00"
    obj = as_Object.model_validate(with_times(as_Object, {"published": iso}))
    assert isinstance(obj.published, datetime)
    assert obj.published.tzinfo is not None


def test_as_object_naive_datetime_string_normalized_to_utc() -> None:
    """validate_datetime normalizes offset-less ISO strings to UTC (CS-13-001, ADR-0032)."""

    naive_iso = "2026-01-15T12:00:00"
    obj = as_Object.model_validate(
        with_times(as_Object, {"published": naive_iso})
    )
    assert isinstance(obj.published, datetime)
    assert obj.published.tzinfo is not None
    assert obj.published.tzinfo == UTC
    assert obj.published.year == 2026
    assert obj.published.hour == 12


def test_as_object_naive_datetime_object_normalized_to_utc() -> None:
    """validate_datetime normalizes naive datetime objects to UTC (CS-13-001, ADR-0032)."""

    naive_dt = datetime(2026, 1, 15, 12, 0, 0)  # noqa: DTZ001 — deliberately naive
    assert naive_dt.tzinfo is None
    obj = as_Object.model_validate(
        with_times(as_Object, {"start_time": naive_dt})
    )
    assert isinstance(obj.start_time, datetime)
    assert obj.start_time.tzinfo is not None
    assert obj.start_time.tzinfo == UTC


def test_as_object_attributed_to_accepts_an_inline_object() -> None:
    """``attributedTo`` holds an embedded object, not only an IRI (AS2 4).

    ``CoreObject`` narrows ``attributed_to`` to ``NonEmptyString | None``; the
    wire base keeps AS2's whole ``Object | Link`` range, so an inline object
    validates into an embedded ``as_Object`` carrying its own id.  A value AS2
    does not allow there, such as a number, is refused rather than carried
    (CS-08-001, #3894).
    """
    obj = as_Object.model_validate(
        with_times(
            as_Object,
            {
                "attributed_to": with_times(
                    as_Object, {"id": "https://example.org/alice"}
                )
            },
        )
    )
    assert isinstance(obj.attributed_to, as_Object)
    assert obj.attributed_to.id_ == "https://example.org/alice"

    with pytest.raises(ValidationError, match="attributed_to"):
        as_Object.model_validate(with_times(as_Object, {"attributed_to": 42}))


@pytest.mark.spec("MV-04-005")
def test_as_object_attributed_to_refuses_an_untyped_dict_that_is_no_object() -> (
    None
):
    """An untyped inline dict that fails ``as_Object`` is not read as a Link.

    The dict below lacks the times an ``as_Object`` requires.  A Link needs an
    ``href``, which it lacks too, so no member of the slot's union admits it and
    the object is refused rather than kept with an empty Link (#5715).
    """
    with pytest.raises(ValidationError, match="attributed_to"):
        as_Object.model_validate(
            with_times(
                as_Object,
                {"attributed_to": {"id": "https://example.org/alice"}},
            )
        )


@pytest.mark.spec("MV-04-005")
def test_as_object_attributed_to_keeps_an_inline_link_with_an_href() -> None:
    """A genuine Link, one naming its ``href``, still fills the slot."""
    obj = as_Object.model_validate(
        with_times(
            as_Object,
            {"attributed_to": {"href": "https://example.org/alice"}},
        )
    )
    assert isinstance(obj.attributed_to, as_Link)
    assert obj.attributed_to.href == "https://example.org/alice"


def test_as_object_id_uses_wire_default() -> None:
    """as_Object.id_ defaults through the shared minter."""
    obj = make(as_Object)
    assert obj.id_.startswith(URN_UUID_PREFIX)


# --- Registry: __init_subclass__ still fires for wire concrete types --------


def test_concrete_wire_subclass_still_registers() -> None:
    """A concrete as_Object subclass with Literal type_ is still auto-registered.

    Regression: the inheritance change must not break VOCABULARY/WIRE_TYPE_MAP
    registration via as_Base.__init_subclass__.
    """

    class as_HierarchyTestProbe(as_Object):
        type_: Literal["HierarchyTestProbe"] = Field(
            default="HierarchyTestProbe",
            validation_alias="type",
            serialization_alias="type",
        )

    # VOCABULARY keyed by full class name (ARCH-23-002)
    assert "as_HierarchyTestProbe" in VOCABULARY
    assert VOCABULARY["as_HierarchyTestProbe"] is as_HierarchyTestProbe

    # WIRE_TYPE_MAP keyed by type_ value (for parser lookups)
    assert "HierarchyTestProbe" in WIRE_TYPE_MAP
    assert WIRE_TYPE_MAP["HierarchyTestProbe"] is as_HierarchyTestProbe

    # Cleanup to avoid polluting registries across tests
    del VOCABULARY["as_HierarchyTestProbe"]
    del WIRE_TYPE_MAP["HierarchyTestProbe"]


# --- Convenience serializers (VM-02-003) ----------------------------------------


@pytest.mark.spec("VM-02-003")
def test_to_dict_emits_aliased_keys_without_none_values() -> None:
    """`to_dict()` keys a dict by the wire aliases, as `to_json()` does."""
    obj = make(as_Object, attributed_to="https://example.org/actors/finder")

    data = obj.to_dict()

    assert data["attributedTo"] == "https://example.org/actors/finder"
    assert data["@context"] == obj.context_
    assert data["type"] == "Object"
    assert data["id"] == obj.id_
    for python_name in ("attributed_to", "context_", "type_", "id_"):
        assert python_name not in data
    assert None not in data.values()


@pytest.mark.spec("VM-02-003")
def test_to_dict_has_the_keys_to_json_emits() -> None:
    """One object gives one key set, whichever convenience method serializes it."""
    obj = make(as_Object, attributed_to="https://example.org/actors/finder")

    assert obj.to_dict().keys() == json.loads(obj.to_json()).keys()
