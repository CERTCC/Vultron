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
"""Merge an admitted update into a case-file record (CM-34-007, CM-34-011).

An offered ``Update`` changes only the fields it supplies, the partial-update
meaning AS2 gives ``Update``.  A single-valued field is replaced.  A list
keeps every entry it holds, in order, and gains each supplied entry it lacks:
a sender's view may be partial or stale, and two updates may cross, so
replacing a list would drop entries silently.  An entry equal to a held one,
or an object or id naming a held one's id, is not added again.

Each record kind names the fields an update replaces and the ones it
merges, an allow-list, so a field an update carries outside them changes
nothing (:class:`UpdatePolicy`).  The vulnerability item's policy is in
:mod:`vultron.core.services.vulnerability_item_update`, the product's in
:mod:`vultron.core.services.product_update`.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

#: How a field's held and supplied values combine into its new value.
type FieldMerge = Callable[[Any, Any], Any]


def states_a_value(value: object) -> bool:
    """Whether *value* says something: not absent, and not an empty list."""
    return value is not None and value != []


def _entry_id(entry: object) -> str | None:
    """The id *entry* names: itself if a string, else its ``id_``, if any."""
    if isinstance(entry, str):
        return entry
    entry_id = getattr(entry, "id_", None)
    return entry_id if isinstance(entry_id, str) else None


def _same_entry(entry: object, held: object) -> bool:
    """Whether *entry* is *held*: the same id where both name one, else equal."""
    entry_id, held_id = _entry_id(entry), _entry_id(held)
    if entry_id is not None and held_id is not None:
        return entry_id == held_id
    return entry == held


def _as_list(value: object) -> list[Any]:
    """*value* as a list: empty when absent, one entry when single."""
    if value is None:
        return []
    if isinstance(value, list):
        return list(value)
    return [value]


def merged_list(held: object, supplied: object) -> list[Any]:
    """*held*'s entries in order, then each *supplied* entry it lacks."""
    merged = _as_list(held)
    for entry in _as_list(supplied):
        if not any(_same_entry(entry, kept) for kept in merged):
            merged.append(entry)
    return merged


@dataclass(frozen=True, slots=True)
class UpdatePolicy:
    """Which fields of a record an update may change, and how.

    Attributes:
        replaced: The single-valued fields an update replaces (CM-34-007).
        merged: The list fields an update merges (CM-34-011).
        combined: Fields whose new value a field-specific merge computes
            from the held and supplied values, such as a product's
            identification helpers (CM-36-007).
    """

    replaced: tuple[str, ...]
    merged: tuple[str, ...] = ()
    combined: Mapping[str, FieldMerge] = field(default_factory=dict)

    @property
    def updatable(self) -> tuple[str, ...]:
        """Every field an update may change, in a fixed order."""
        return (*self.replaced, *self.merged, *self.combined)

    def new_value(self, name: str, held: object, supplied: object) -> object:
        """The value *name* takes when *supplied* is admitted over *held*."""
        if name in self.combined:
            return self.combined[name](held, supplied)
        if name in self.merged:
            return merged_list(held, supplied)
        return supplied


def supplied_fields(update: BaseModel, policy: UpdatePolicy) -> list[str]:
    """The fields of *policy* that *update* supplies.

    A field is supplied when the update states it with a value: one the
    sender left out, or stated as nothing (``null`` or an empty list), is
    not, so it leaves the held value alone (CM-34-007).
    """
    return [
        name
        for name in policy.updatable
        if name in update.model_fields_set
        and states_a_value(getattr(update, name))
    ]


def update_changes(
    held: BaseModel, update: BaseModel, policy: UpdatePolicy
) -> dict[str, Any]:
    """The values admitting *update* would give *held*, by field name.

    Only the fields whose value would change are named, so an update that
    *held* already reflects gives an empty mapping.
    """
    changes: dict[str, Any] = {}
    for name in supplied_fields(update, policy):
        current = getattr(held, name)
        value = policy.new_value(name, current, getattr(update, name))
        if value != current:
            changes[name] = value
    return changes


def revised_record[R: BaseModel](
    held: R, update: BaseModel, policy: UpdatePolicy
) -> R:
    """*held* with *update* admitted, validated anew.

    Built through validation, never by assignment, so the revised record
    meets every rule its class sets (CM-27-001).  The caller checks first
    that the update changes something (:func:`update_changes`).
    """
    data: dict[str, Any] = {
        name: getattr(held, name) for name in held.model_fields_set
    }
    data.update(update_changes(held, update, policy))
    return type(held).model_validate(data)


__all__ = [
    "FieldMerge",
    "UpdatePolicy",
    "merged_list",
    "revised_record",
    "states_a_value",
    "supplied_fields",
    "update_changes",
]
