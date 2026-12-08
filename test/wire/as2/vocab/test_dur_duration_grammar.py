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

"""The restricted ISO 8601 duration grammar, at every duration field (DUR-01,
DUR-02, DUR-04).

A message carries a duration in one of three fields, and each has its own
parser: an embargo policy's durations (``parse_duration``), the AS2
``duration`` of a core object (``CoreObject``), and the AS2 ``duration`` of a
wire object (``as_Object``).  Each test runs every string through all three,
because a receiver reads whichever field the message used.  The cases a
parser gets wrong on ``main`` are strict xfails tracked by #7048.
"""

import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from test.support.objects import make
from vultron.core.models._helpers.clock import deadline_from
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.core.models.report import VulnerabilityReport
from vultron.wire.as2.vocab.base.objects.base import as_Object

_ACTOR = "https://example.org/actors/duration-vendor"

#: One field per duration parser a message can reach.
_PARSE: dict[str, Callable[[str | timedelta], timedelta | None]] = {
    "policy": lambda value: (
        make(
            EmbargoPolicy, attributed_to=_ACTOR, preferred_duration=value
        ).preferred_duration
    ),
    "core-object": lambda value: (
        make(VulnerabilityReport, duration=value).duration
    ),
    "wire-object": lambda value: make(as_Object, duration=value).duration,
}


def _dump(field: str, value: timedelta) -> str:
    """The JSON string *field*'s parser writes for *value*."""
    if field == "policy":
        policy = make(
            EmbargoPolicy, attributed_to=_ACTOR, preferred_duration=value
        )
        return json.loads(policy.model_dump_json(by_alias=True))[
            "preferredDuration"
        ]
    obj: Any = (
        make(VulnerabilityReport, duration=value)
        if field == "core-object"
        else make(as_Object, duration=value)
    )
    return json.loads(obj.model_dump_json(by_alias=True))["duration"]


_FIELDS = sorted(_PARSE)

#: Why each held case fails on ``main``; the test id names the field and
#: the string.
_CALENDAR_GAP = (
    "DUR-04-001: a duration field accepts a year, month or week unit."
    " Tracked by #7048."
)
_MALFORMED_GAP = (
    "DUR-04-002: a duration field accepts a string outside the ISO 8601"
    " duration grammar. Tracked by #7048."
)
_EMPTY_GAP = (
    "DUR-04-003: a duration field reads PT, which states no component,"
    " as zero. Tracked by #7048."
)


#: The P[n]DT[n]H[n]M[n]S form (DUR-01-001): days, then a T and hours,
#: minutes and seconds, each optional but at least one present.
_GRAMMAR = re.compile(
    r"^P(?=\d|T\d)(\d+D)?(T(?=\d)(\d+H)?(\d+M)?(\d+(\.\d+)?S)?)?$"
)


@pytest.mark.spec("DUR-01-001")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize(
    "value",
    [
        timedelta(days=90),
        timedelta(hours=1),
        timedelta(minutes=90),
        timedelta(seconds=45),
        timedelta(days=1, hours=2, minutes=3, seconds=4),
        timedelta(seconds=1.5),
        timedelta(0),
    ],
    ids=str,
)
def test_a_duration_is_written_in_the_iso_8601_form_and_read_back(
    field: str, value: timedelta
) -> None:
    """Each field writes its duration as a ``P[n]DT[n]H[n]M[n]S`` string,
    and reading that string back gives the same length."""
    written = _dump(field, value)

    assert isinstance(written, str)
    assert _GRAMMAR.match(written), written
    assert _PARSE[field](written) == value


@pytest.mark.spec("DUR-01-003")
@pytest.mark.parametrize("field", _FIELDS)
def test_one_day_is_exactly_86400_seconds(field: str) -> None:
    """``P1D`` reads as 86400 seconds, and ``P2D`` as twice that."""
    assert _PARSE[field]("P1D") == timedelta(seconds=86400)
    assert _PARSE[field]("P2D") == timedelta(seconds=2 * 86400)


@pytest.mark.spec("DUR-01-003")
@pytest.mark.parametrize(
    "start",
    [
        # The day before the US spring-forward change (2026-03-08).
        datetime(2026, 3, 7, 12, 0, tzinfo=ZoneInfo("America/New_York")),
        # The day before the US fall-back change (2026-11-01).
        datetime(2026, 10, 31, 12, 0, tzinfo=ZoneInfo("America/New_York")),
    ],
    ids=["spring-forward", "fall-back"],
)
def test_a_day_across_a_dst_change_is_still_86400_seconds(
    start: datetime,
) -> None:
    """An embargo deadline one day after a start that a daylight-saving
    change follows ends 86400 seconds later, not at the same wall-clock
    time the next day.

    ``deadline_from`` is where every embargo deadline is composed (CS-13-004).
    Python's own aware arithmetic in one zone would keep the wall-clock time
    and so be an hour off; the deadline must not be.
    """
    one_day = _PARSE["policy"]("P1D")
    assert one_day is not None

    end = deadline_from(start, one_day)

    assert end - start == timedelta(seconds=86400)
    assert (end.timestamp() - start.timestamp()) == 86400
    wall_clock_next_day = start + timedelta(days=1)
    assert end != wall_clock_next_day


_ALLOWED = ["P90D", "PT36H", "PT30M", "PT45S", "P1DT2H3M4S", "PT1H30M"]


@pytest.mark.spec("DUR-02-001")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("value", _ALLOWED)
def test_day_hour_minute_and_second_units_are_accepted(
    field: str, value: str
) -> None:
    """Every field reads a duration built from ``D``, ``H``, time-part
    ``M`` and ``S`` only."""
    parsed = _PARSE[field](value)

    assert isinstance(parsed, timedelta)
    assert parsed > timedelta(0)


_CALENDAR_UNITS = ["P1Y", "P2M", "P2W", "P1Y2M", "P1MT1H", "P1WT2H"]
_CALENDAR_GAPS = frozenset(
    {("core-object", value) for value in _CALENDAR_UNITS}
    | {("wire-object", "P2W"), ("wire-object", "P1WT2H")}
)


@pytest.mark.spec("DUR-02-001")
@pytest.mark.spec("DUR-02-002")
@pytest.mark.spec("DUR-04-001")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param(
            field,
            value,
            marks=pytest.mark.xfail(strict=True, reason=_CALENDAR_GAP),
            id=f"{field}-{value}",
        )
        if (field, value) in _CALENDAR_GAPS
        else pytest.param(field, value, id=f"{field}-{value}")
        for field in _FIELDS
        for value in _CALENDAR_UNITS
    ],
)
def test_a_year_month_or_week_unit_is_refused(field: str, value: str) -> None:
    """A duration with a year, a date-part month or a week has no fixed
    length, so every field refuses it with a validation error."""
    with pytest.raises(ValidationError):
        _PARSE[field](value)


_MALFORMED = ["1D", "foo", "P1D2H", "PT1D", "p1d", "P1H", "P1DT", "-P1D", ""]
_MALFORMED_GAPS = frozenset(
    {(field, value) for field in _FIELDS for value in ("P1DT", "-P1D")}
    | {("core-object", "1D")}
)


@pytest.mark.spec("DUR-04-002")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param(
            field,
            value,
            marks=pytest.mark.xfail(strict=True, reason=_MALFORMED_GAP),
            id=f"{field}-{value}",
        )
        if (field, value) in _MALFORMED_GAPS
        else pytest.param(field, value, id=f"{field}-{value}")
        for field in _FIELDS
        for value in _MALFORMED
    ],
)
def test_a_malformed_duration_is_refused(field: str, value: str) -> None:
    """A string outside the ``P[n]DT[n]H[n]M[n]S`` grammar is refused: no
    leading ``P``, units out of order, a day in the time part, an hour in
    the date part, a ``T`` with nothing after it, or a sign."""
    with pytest.raises(ValidationError):
        _PARSE[field](value)


_EMPTY = ["P", "PT"]
_EMPTY_GAPS = frozenset({("policy", "PT"), ("wire-object", "PT")})


@pytest.mark.spec("DUR-04-003")
@pytest.mark.spec("DUR-04-004")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param(
            field,
            value,
            marks=pytest.mark.xfail(strict=True, reason=_EMPTY_GAP),
            id=f"{field}-{value}",
        )
        if (field, value) in _EMPTY_GAPS
        else pytest.param(field, value, id=f"{field}-{value}")
        for field in _FIELDS
        for value in _EMPTY
    ],
)
def test_a_duration_with_no_component_is_refused(
    field: str, value: str
) -> None:
    """``P`` and ``PT`` state no length, so neither is read as zero."""
    with pytest.raises(ValidationError):
        _PARSE[field](value)


@pytest.mark.spec("DUR-04-004")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("value", ["P0D", "PT0S"])
def test_a_zero_length_duration_with_its_component_is_accepted(
    field: str, value: str
) -> None:
    """The rule asks for a component, not for a non-zero length: ``P0D``
    and ``PT0S`` each state one, so each field reads them as zero."""
    assert _PARSE[field](value) == timedelta(0)
