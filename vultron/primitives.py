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

"""Branch-neutral string primitive types for Vultron.

``NonEmptyString`` and ``UriString`` are Pydantic annotated type aliases used
by both ``vultron/core/`` and ``vultron/wire/``.  They live here because they
are not domain models: they are shared string primitives, and a module that both
branches need belongs below both.

Note the original reason has expired. They were relocated to avoid creating
``vultron.core.models`` imports from wire, which ARCH-22-001 then forbade; that
prohibition is repealed by ADR-0099 and wire may now name core model types
directly. The relocation still stands on the reason above.

:func:`validation_problems` is the one line of text every reader that
reports an unreadable record gives a Pydantic failure (CS-22-001).

This module MUST NOT import from ``vultron.core``, ``vultron.config``,
``vultron.wire``, or ``vultron.adapters``.
"""

import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from typing import Annotated, TypeVar

from pydantic import AfterValidator, BeforeValidator, Field, ValidationError

_BLANK_MESSAGE = "must be a non-empty string"


def is_blank_string(value: str) -> bool:
    """True when *value* is empty or whitespace-only.

    The project's one predicate for "blank" (CS-08-001, "if present, then
    non-empty"): ``NonEmptyString``, :func:`require_non_empty` and the wire
    layer's ``is_blank`` all decide through it, so a guard that catches ``""``
    cannot miss ``"   "`` one character over.
    """
    return not value.strip()


def _non_empty(v: str) -> str:
    if is_blank_string(v):
        raise ValueError(_BLANK_MESSAGE)
    return v


NonEmptyString = Annotated[str, AfterValidator(_non_empty)]


def require_non_empty(value: str, field_name: str) -> str:
    """Return *value* if it is non-blank, else raise ``ValueError`` naming the field.

    The plain-function form of ``NonEmptyString`` for the few core records that
    are stdlib dataclasses rather than Pydantic models (CS-08-001 reaches them
    too, but an ``Annotated`` validator does not).  Call it from
    ``__post_init__``.
    """
    if is_blank_string(value):
        raise ValueError(f"{field_name} {_BLANK_MESSAGE}")
    return value


_URI_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+\-.]*:[^\s]")


def is_uri(value: str) -> bool:
    """True when *value* starts with a URI scheme and is not blank after it.

    The project's one URI-form predicate (MV-05-001, OID-01-001):
    ``UriString`` and the parse edge's reference check both decide through
    it, so a value the one takes the other cannot refuse.  It checks the
    scheme form only; an id is otherwise opaque (MV-05-002).
    """
    return _URI_SCHEME_RE.match(value) is not None


def _valid_uri(v: str) -> str:
    if not is_uri(v):
        raise ValueError("must be a URI (e.g. urn:uuid:... or https://...)")
    return v


UriString = Annotated[NonEmptyString, AfterValidator(_valid_uri)]


def normalise_actor_id(actor_id: str) -> str:
    """Return *actor_id* without a trailing slash, its canonical spelling.

    Use it where an id a sender wrote becomes an identity the receiver looks
    up, so a recipient spelled ``…/vendor/`` still names ``…/vendor``
    (OID-01-006).

    Normalisation deliberately stops at the trailing slash.  A bare slug such
    as ``vendor`` names an actor under *some* authority, not necessarily this
    one, so matching it against a full URI would accept mail addressed to
    another host's ``vendor``.

    It lives here, below both ``vultron/wire/`` and ``vultron/core/models/``,
    because the wire extractor normalises the sender id with it and the
    received event refuses an id it would change, and neither may import
    ``vultron/core/predicates/`` (ARCH-22-001, OID-01-007).
    """
    return actor_id.rstrip("/")


def same_actor_id(a: str, b: str) -> bool:
    """Return True when *a* and *b* identify the same actor.

    The two differ at most by a trailing slash.
    """
    return normalise_actor_id(a) == normalise_actor_id(b)


def _normalised_actor_id(v: str) -> str:
    if normalise_actor_id(v) != v:
        raise ValueError(
            f"actor id {v!r} is not normalised: it ends in a trailing slash"
            " (OID-01-007); normalise it where it is extracted"
        )
    return v


NormalisedActorId = Annotated[
    NonEmptyString, AfterValidator(_normalised_actor_id)
]
"""A non-empty actor id with no trailing slash (OID-01-006, OID-01-007).

A field of this type refuses an id :func:`normalise_actor_id` would change,
so a value that skipped normalisation fails where it is built rather than
storing the other spelling (ARCH-10-001).
"""

_T = TypeVar("_T")


@dataclass(frozen=True)
class UniqueBy:
    """A list validator: no two items share the value of attribute *key*.

    Used as ``Annotated[list[Model], AfterValidator(UniqueBy("key", rule))]``,
    so the constraint is data an exporter can read and carry, not a closure
    it must drop.  *rule* names the requirement the refusal cites.

    Raises:
        ValueError: naming each value more than one item holds.
    """

    key: str
    rule: str

    def __call__(self, items: list[_T]) -> list[_T]:
        counts = Counter(getattr(item, self.key) for item in items)
        shared = [value for value, count in counts.items() if count > 1]
        if shared:
            raise ValueError(
                f"each item's {self.key} must be unique; more than one item"
                f" holds {', '.join(map(repr, shared))} ({self.rule})"
            )
        return items


def _exact_share(v: object) -> object:
    """A float as the decimal it was written as, so ``0.1`` is one-tenth
    and not the binary fraction nearest it; anything else as given.

    Raises:
        ValueError: When *v* is a boolean, which a YAML ``true`` gives and
            which is no share.
    """
    if isinstance(v, bool):
        # pydantic reports a ValueError as a validation error; a TypeError
        # would escape it.
        raise ValueError(  # noqa: TRY004 — pydantic validator, see above
            "a share is a number, not a boolean"
        )
    if isinstance(v, float):
        return Fraction(str(v))
    return v


#: A non-negative share, read exactly: ``"1/3"``, ``0.6`` or a
#: :class:`~fractions.Fraction` (CEH-09-022).
NonNegativeShare = Annotated[
    Fraction, BeforeValidator(_exact_share), Field(ge=0)
]
#: A share of a whole, more than zero and at most one, read exactly
#: (CEH-09-027).
ShareOfWhole = Annotated[
    Fraction, BeforeValidator(_exact_share), Field(gt=0, le=1)
]


__all__ = [
    "NonEmptyString",
    "NonNegativeShare",
    "ShareOfWhole",
    "NormalisedActorId",
    "UniqueBy",
    "UriString",
    "is_blank_string",
    "is_uri",
    "normalise_actor_id",
    "require_non_empty",
    "same_actor_id",
]


def validation_problems(exc: ValidationError, *, root: str | None) -> str:
    """*exc*'s errors on one line, each with the field it is about.

    Args:
        exc: The validation failure.
        root: The name to give an error about the whole record, which has no
            field; ``None`` gives such an error its message alone.
    """
    problems: list[str] = []
    for error in exc.errors(include_input=False):
        where = ".".join(str(part) for part in error["loc"]) or root
        problems.append(
            error["msg"] if where is None else f"{where}: {error['msg']}"
        )
    return "; ".join(problems)
