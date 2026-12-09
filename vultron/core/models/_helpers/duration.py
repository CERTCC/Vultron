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

"""The one reader of a duration: the restricted ISO 8601 grammar (DUR-01,
DUR-02, DUR-04).

Every duration field a message can carry reads its value here: an embargo
policy's durations, the AS2 ``duration`` of a core object and of a wire
object, and the ``duration`` of an object a preview shows.  So each field
refuses the same strings, for the same reason.
"""

import re
from datetime import timedelta
from typing import cast

import isodate

#: ``P[n]DT[n]H[n]M[n]S`` (DUR-01-001): whole days, then a ``T`` and whole
#: hours, whole minutes and seconds with an optional decimal fraction, each
#: optional on its own.  ``_read`` refuses a match that states no unit, or a
#: ``T`` with none after it.
_GRAMMAR = re.compile(
    r"P(?:\d+D)?(?P<time>T(?:\d+H)?(?:\d+M)?(?:\d+(?:\.\d+)?S)?)?"
)

#: A year, a week, or a month in the date part (before any ``T``).
_CALENDAR_UNIT = re.compile(r"^[^T]*[YWM]")


class MalformedDurationError(ValueError):
    """A duration value the restricted ISO 8601 grammar refuses (DUR-04).

    Raised from a ``mode="before"`` validator, so a :class:`ValueError`
    subclass: pydantic converts only ``ValueError`` and ``AssertionError``
    into a ``ValidationError``, and a validator inside a union must raise one
    for pydantic to try the next member (a preview's ``Redacted`` marker).
    """


def _refuse(value: object, rule: str, why: str) -> MalformedDurationError:
    return MalformedDurationError(f"{why} ({rule}): {value!r}")


def _read(text: str) -> timedelta:
    """The length *text* states, or raise naming the rule it breaks."""
    if text.startswith("P") and _CALENDAR_UNIT.match(text):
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
