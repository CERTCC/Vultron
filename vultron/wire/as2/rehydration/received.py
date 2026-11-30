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
"""Resolve the references of a received activity, keeping what it carries.

The parsed received activity is the one routing and every handler act on,
with each inline object exactly as its sender sent it (ADR-0221).  Only a
reference is resolved against the receiver's store: a bare id, and a typed
reference whose held object is of the type it names (MV-10-011).  No inline
object is ever replaced by one the receiver holds under its id; a guard that
needs the receiver's record reads it by id (HP-08-006).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, cast

from pydantic import BaseModel

from vultron.wire.as2.rehydration.resolve import (
    MAX_REHYDRATION_DEPTH,
    _rehydrate_nested_object_field,
)
from vultron.wire.as2.typed_reference import as_TypedReference
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.base import as_Object

if TYPE_CHECKING:
    from vultron.core.ports.datalayer import DataLayer

logger = logging.getLogger(__name__)

__all__ = ["resolve_received_references"]


def _actor_id(activity: as_Activity) -> str | None:
    actor = activity.actor
    if actor is None:
        return None
    found = actor if isinstance(actor, str) else getattr(actor, "id_", None)
    return found if isinstance(found, str) and found else None


def _resolve_object_slots(
    owner: BaseModel, dl: DataLayer, depth: int, sender_id: str | None
) -> None:
    """Resolve the reference in *owner*'s ``object_``, in place, recursively.

    A bare id or a typed reference is resolved as :func:`rehydrate` resolves
    a nested ``object_``: from the receiver's store, or left as the bare id
    no pattern's ``object_`` accepts (SE-01-006, MV-10-011).  An embedded
    activity its sender *sender_id* did not perform is a reference too: a
    sender speaks only for its own acts, so its inline copy is read as its
    id and none of its fields are read (ADR-0221).  Any other inline object
    is the sender's content: walked into, never cast or replaced.
    """
    if depth > MAX_REHYDRATION_DEPTH:
        raise RecursionError(
            f"Maximum rehydration depth of {MAX_REHYDRATION_DEPTH} exceeded."
        )
    nested = getattr(owner, "object_", None)
    if nested is None:
        return
    if isinstance(nested, as_Activity) and _actor_id(nested) != sender_id:
        logger.debug(
            "Embedded activity %s was performed by %s, not by the sender %s;"
            " reading it as a reference (ADR-0221).",
            nested.id_,
            _actor_id(nested),
            sender_id,
        )
        object.__setattr__(owner, "object_", nested.id_)
        nested = nested.id_
    if isinstance(nested, (str, as_TypedReference)):
        _rehydrate_nested_object_field(cast(as_Object, owner), dl, depth)
        return
    if isinstance(nested, BaseModel):
        _resolve_object_slots(nested, dl, depth + 1, sender_id)


def resolve_received_references(
    activity: as_Activity, dl: DataLayer
) -> as_Activity:
    """The received *activity* with its references resolved through *dl*.

    Works on a copy that carries no received evidence
    (:meth:`~as_Activity.unsealed_copy`), so the parsed activity is left as it
    arrived and the caller decides which evidence the copy carries
    (VM-08-002, VM-08-010).  ``dl.hydrate`` expands each bare id in a
    reference field (``object_``, ``target``, ``origin``, ``result``,
    ``instrument`` and the reference lists) from the receiver's store, and
    walks into an inline object without replacing it; then each typed
    reference in an ``object_`` is resolved as :func:`_resolve_object_slots`
    says.

    A typed reference carrying a preview, and a case reference, stay as they
    arrived (ADR-0205, ADR-0165).  An inline object whose ``type`` the wire
    vocabulary does not name stays as sent, so no pattern that asks for a
    type matches it (VM-06-013).
    """
    # Hydrate first: it reads every bare id it meets, so run after the
    # typed references were reduced to bare ids it would read a held object
    # of another type in their place (MV-10-011).  It leaves a typed
    # reference as it is, for the walk below to judge.
    hydrated = dl.hydrate(activity.unsealed_copy())
    if not isinstance(hydrated, as_Activity):  # pragma: no cover - defensive
        raise TypeError(
            f"hydrating received activity {activity.id_!r} returned a"
            f" {type(hydrated).__name__}, not an activity"
        )
    _resolve_object_slots(hydrated, dl, 0, _actor_id(activity))
    return hydrated
