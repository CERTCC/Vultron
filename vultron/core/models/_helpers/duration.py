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

"""The one reader and writer of a duration: the restricted ISO 8601 grammar
(DUR-01, DUR-02, DUR-04, DUR-05).

Every duration field a message can carry reads its value here: an embargo
policy's durations, the AS2 ``duration`` of a core object and of a wire
object, and the ``duration`` of an object a preview shows.  So each field
refuses the same strings, for the same reason, and writes only strings the
grammar reads.
"""

import re
from datetime import timedelta
from typing import Annotated, cast

import isodate
from pydantic import BeforeValidator, PlainSerializer
from pydantic_core import PydanticSerializationUnexpectedValue

#: ``P[n]DT[n]H[n]M[n]S`` (DUR-01-001): whole days, then a ``T`` and whole
#: hours, whole minutes and seconds with an optional decimal fraction, each
#: optional on its own.  ``_read`` refuses a match that states no unit, or a
#: ``T`` with none after it.  The digits are ASCII: ``\d`` would admit any
#: Unicode decimal digit.
_GRAMMAR = re.compile(
    r"P(?:[0-9]+D)?(?P<time>T(?:[0-9]+H)?(?:[0-9]+M)?(?:[0-9]+(?:\.[0-9]+)?S)?)?"
)

#: A number of years, weeks, or months in the date part (before any ``T``).
#: A letter with no number before it is not a unit, just malformed.
_CALENDAR_UNIT = re.compile(r"P[^T]*[0-9][YWM]")

#: The longest echo of a refused value a reason carries, so a huge string is
#: not copied whole into the response and the log.
_ECHO_LIMIT = 80


class MalformedDurationError(ValueError):
    """A duration value the restricted ISO 8601 grammar refuses (DUR-04).

    Raised from a ``mode="before"`` validator, so a :class:`ValueError`
    subclass: pydantic converts only ``ValueError`` and ``AssertionError``
    into a ``ValidationError``, which a request reports as 422, not 500.
    """


def _refuse(value: object, rule: str, why: str) -> MalformedDurationError:
    shown = repr(value)
    if len(shown) > _ECHO_LIMIT:
        shown = f"{shown[: _ECHO_LIMIT - 3]}..."
    return MalformedDurationError(f"{why} ({rule}): {shown}")


def _read(text: str) -> timedelta:
    """The length *text* states, or raise naming the rule it breaks."""
    if _CALENDAR_UNIT.match(text):
        raise _refuse(
            text,
            "DUR-02-002",
            "A duration must not use a year, month or week unit, which has"
            " no fixed length",
        )
    if text in ("P", "PT"):
        raise _refuse(
            text, "DUR-04-003", "A duration must state at least one unit"
        )
    match = _GRAMMAR.fullmatch(text)
    if match is None or match["time"] == "T":
        raise _refuse(
            text,
            "DUR-04-002",
            "A duration must be written P[n]DT[n]H[n]M[n]S, with no sign",
        )
    try:
        # Only a string the grammar admits reaches isodate (IMPLTS-02-003),
        # so its leniencies (weeks, ``PT`` as zero, a sign, the alternative
        # ``PYYYY-MM-DDThh:mm:ss`` form) are never read, and every string it
        # is handed reads as a ``timedelta``.
        return cast(timedelta, isodate.parse_duration(text))
    # OverflowError: a length past ``timedelta.max``; ValueError: a digit
    # run past Python's integer-string limit.
    except (OverflowError, ValueError) as exc:
        raise _refuse(
            text, "DUR-04-002", "A duration must fit in a timedelta"
        ) from exc


def parse_duration(value: object) -> timedelta | None:
    """Read *value* as a duration in the restricted ISO 8601 grammar.

    A string is read by the ``P[n]DT[n]H[n]M[n]S`` grammar (DUR-01-001), and a
    ``timedelta`` is kept as it is.  ``None`` is kept as absence, for an
    optional field.

    Raises:
        MalformedDurationError: Naming the value and the rule it breaks, when
            *value* uses a year, month or week unit (DUR-02-002), states no
            unit (``P``, ``PT``, DUR-04-003, DUR-04-004), is any other string
            outside the grammar, a sign included, or is too large for a
            ``timedelta`` (DUR-04-002).  Also when *value* is a negative
            ``timedelta``, whose only spelling is signed, so the field would
            write a string no receiver reads (DUR-04-002), or is any other
            type, a number included: a number carries no unit (DUR-01-002).
    """
    if value is None:
        return None
    if isinstance(value, timedelta):
        if value < timedelta(0):
            raise _refuse(
                value, "DUR-04-002", "A duration must not be negative"
            )
        return value
    if isinstance(value, str):
        return _read(value)
    raise _refuse(
        value,
        "DUR-01-002",
        "A duration must be an ISO 8601 string, not a number or other value",
    )


def format_duration(value: timedelta | None) -> str | None:
    """Write *value* in the grammar :func:`parse_duration` reads.

    The one writer of a duration field's JSON form (DUR-05-002), so every
    field writes what every field reads.  ``isodate`` writes it
    (IMPLTS-02-003) in whole days, never years or months, which pydantic's
    own writer folds 365 days into.  A zero length is written ``PT0S``
    (DUR-03-003), where ``isodate`` would write ``P0D``.
    """
    if value is None:
        return None
    if value == timedelta(0):
        return "PT0S"
    return cast(str, isodate.duration_isoformat(value))


def _write_field(value: object) -> str | None:
    """:func:`format_duration` for a :data:`Duration` field.

    Declines any value that is not a ``timedelta``, so in a union (a
    preview's ``Redactable[Duration]``) pydantic writes a marker by its own
    member, not as a duration.
    """
    if value is not None and not isinstance(value, timedelta):
        raise PydanticSerializationUnexpectedValue(
            f"not a duration: {type(value).__name__}"
        )
    return format_duration(value)


#: The type of a duration field: read by :func:`parse_duration` and written
#: by :func:`format_duration`, so every field that declares it reads and
#: writes the one grammar (DUR-01, DUR-04, DUR-05-002).  A ``type`` alias, not
#: a bare ``Annotated``, so a field's annotation keeps the name and a preview's
#: loose form, derived from it, reads and writes as the full class does.
type Duration = Annotated[
    timedelta,
    BeforeValidator(parse_duration),
    PlainSerializer(_write_field, when_used="json"),
]
