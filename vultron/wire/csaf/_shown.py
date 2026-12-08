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

"""Read a value of a preview as a projection may use it (ADR-0219).

A withheld value is an absence: a ``Redacted`` marker anywhere in a preview
reads as nothing, as an omitted field does.
"""

from collections.abc import Mapping
from datetime import datetime

from pydantic import (
    AwareDatetime,
    BaseModel,
    JsonValue,
    TypeAdapter,
    ValidationError,
)

from vultron.core.models.redacted import Redacted

_AWARE: TypeAdapter[datetime] = TypeAdapter(AwareDatetime)


def shown(value: object) -> object | None:
    """*value* as the document may use it: ``None`` for a marker."""
    return None if isinstance(value, Redacted) else value


def shown_text(value: object) -> str | None:
    """*value* when it is shown, non-empty text."""
    value = shown(value)
    return value if isinstance(value, str) and value else None


def shown_entry[V](mapping: Mapping[str, V], value: object) -> V | None:
    """The entry *mapping* holds under *value*'s shown text, if any.

    ``None`` when *value* is withheld, absent or not non-empty text, as when
    *mapping* holds nothing under it: a reference the preview does not show
    names no entry, and is never looked up as a blank key.
    """
    key = shown_text(value)
    return None if key is None else mapping.get(key)


def shown_items(value: object) -> list[object]:
    """The items a shown list holds that are themselves shown objects: an
    item named only by id, or a marker, has nothing to render."""
    value = shown(value)
    if not isinstance(value, list):
        return []
    return [
        item
        for item in value
        if item is not None and not isinstance(item, (Redacted, str))
    ]


def shown_values(value: object) -> list[object]:
    """The members of a shown list, markers included; empty for anything
    else."""
    value = shown(value)
    return list(value) if isinstance(value, list) else []


def shown_time(value: object) -> datetime | None:
    """*value* when it is a shown time with a zone, as one; else ``None``."""
    try:
        return _AWARE.validate_python(value)
    except ValidationError:
        return None


def csaf_value[M: BaseModel](
    value: object, model: type[M]
) -> dict[str, JsonValue] | None:
    """*value*, a loose form of the generated CSAF *model*, as the CSAF
    JSON it holds; ``None`` when it is withheld or is no valid *model*, a
    marker in one of its members included."""
    if not isinstance(value, BaseModel):
        return None
    try:
        parsed = model.model_validate(
            value.model_dump(mode="json", exclude_none=True)
        )
    except ValidationError:
        return None
    dumped: dict[str, JsonValue] = parsed.model_dump(
        mode="json", by_alias=True, exclude_none=True
    )
    return dumped


__all__ = [
    "csaf_value",
    "shown",
    "shown_entry",
    "shown_items",
    "shown_text",
    "shown_time",
    "shown_values",
]
