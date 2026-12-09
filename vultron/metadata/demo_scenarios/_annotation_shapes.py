#!/usr/bin/env python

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

"""How the ledger-type export reads a field annotation's JSON shape.

The annotation helpers :mod:`vultron.metadata.demo_scenarios.export_ledger_types`
projects each model field with: a scalar's shape, the constraints it carries,
and the readers that change what absence means.  Kept apart from the
projection and the TypeScript renderer so neither grows with them.
"""

import types
import typing
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import annotated_types
from pydantic import AfterValidator, BeforeValidator
from pydantic.fields import FieldInfo

from vultron.core.models._helpers import Duration
from vultron.core.models.base.language_map import absent_as_empty
from vultron.primitives import NonEmptyString, NormalisedActorId, UniqueBy


def strip_absent_as_empty(annotation: object) -> tuple[object, bool]:
    """Remove a ``null``-as-empty reader from *annotation*'s metadata.

    Returns the annotation without it, and whether it was there
    (:func:`~vultron.core.models.base.language_map.absent_as_empty`).
    """
    if typing.get_origin(annotation) is not typing.Annotated:
        return annotation, False
    base, *metadata = typing.get_args(annotation)
    flat = flat_metadata(metadata)
    kept = [
        item
        for item in flat
        if not (
            isinstance(item, BeforeValidator) and item.func is absent_as_empty
        )
    ]
    if len(kept) == len(flat):
        return annotation, False
    if not kept:
        return base, True
    return typing.Annotated[(base, *kept)], True


def flat_metadata(items: Sequence[object]) -> list[object]:
    """Flatten ``Annotated`` metadata; a ``Field(...)`` carries its own list."""
    flat: list[object] = []
    for item in items:
        if isinstance(item, FieldInfo):
            flat.extend(item.metadata)
        else:
            flat.append(item)
    return flat


def constrained(
    shape: dict[str, Any], metadata: Sequence[object], annotation: object
) -> dict[str, Any]:
    """Add each known constraint in *metadata* to *shape*; refuse the rest.

    A constraint the projection cannot carry would leave the UI accepting a
    value the model refuses, so it fails the export instead.
    """
    shape = dict(shape)
    for item in metadata:
        bound = integer_bound(item) if shape["kind"] == "integer" else None
        if bound is not None:
            shape[bound[0]] = bound[1]
        elif (
            isinstance(item, annotated_types.MinLen)
            and shape["kind"] == "array"
        ):
            shape["minItems"] = item.min_length
        elif (
            isinstance(item, AfterValidator)
            and isinstance(item.func, UniqueBy)
            and shape["kind"] == "array"
        ):
            # A set keyed on one field of its items (CM-35-003).
            shape["uniqueBy"] = item.func.key
        else:
            raise TypeError(
                f"No ledger shape for constraint {item!r} on {annotation!r}. "
                "Teach export_ledger_types.py to carry it rather than "
                "dropping it."
            )
    return shape


def integer_bound(item: object) -> tuple[str, int] | None:
    """``("minimum" | "maximum", n)`` for an integer bound, else ``None``."""
    if isinstance(item, annotated_types.Ge) and isinstance(item.ge, int):
        return "minimum", item.ge
    if isinstance(item, annotated_types.Gt) and isinstance(item.gt, int):
        return "minimum", item.gt + 1
    if isinstance(item, annotated_types.Le) and isinstance(item.le, int):
        return "maximum", item.le
    if isinstance(item, annotated_types.Lt) and isinstance(item.lt, int):
        return "maximum", item.lt - 1
    return None


def is_json_object(args: tuple[object, ...]) -> bool:
    """Whether ``dict[*args]`` is an untyped JSON object: string keys, any values.

    A mapping with typed values says more than ``Record<string, unknown>``,
    so it is not projected as one.
    """
    return (
        len(args) == 2 and args[0] in (str, NonEmptyString) and args[1] is Any
    )


def is_union(annotation: object) -> bool:
    origin = typing.get_origin(annotation)
    return origin is typing.Union or isinstance(annotation, types.UnionType)


def scalar_shape(annotation: object) -> dict[str, Any] | None:
    """The shape of a JSON scalar annotation, or ``None`` if it is not one."""
    if annotation == NonEmptyString:
        return {"kind": "string", "nonEmpty": True}
    if annotation == NormalisedActorId:
        # An actor id in its canonical spelling refuses a trailing slash
        # (OID-01-006), so the UI refuses one too (#5919).
        return {"kind": "string", "nonEmpty": True, "noTrailingSlash": True}
    if annotation == Duration:
        # The restricted-grammar duration type: a duration, as ``timedelta``.
        return {"kind": "duration"}
    simple: dict[object, dict[str, Any]] = {
        str: {"kind": "string", "nonEmpty": False},
        bool: {"kind": "boolean"},
        int: {"kind": "integer"},
        datetime: {"kind": "datetime"},
        timedelta: {"kind": "duration"},
        Any: {"kind": "any"},
    }
    for known, shape in simple.items():
        if annotation is known:
            return dict(shape)
    return None


__all__ = [
    "constrained",
    "is_json_object",
    "is_union",
    "flat_metadata",
    "scalar_shape",
    "strip_absent_as_empty",
]
