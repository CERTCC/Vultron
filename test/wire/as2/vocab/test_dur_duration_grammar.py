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

A message carries a duration in one of four fields: an embargo policy's
durations, the AS2 ``duration`` of a core object (``CoreObject``), the AS2
``duration`` of a wire object (``as_Object``), and the ``duration`` of an
object a preview shows (its loose form, ADR-0217).  All four read it with one
parser, ``parse_duration``.  Each test runs every string through all four,
because a receiver reads whichever field the message used.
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
from vultron.core.models.preview_object import loose_form
from vultron.core.models.redacted import Redacted
from vultron.core.models.report import VulnerabilityReport
from vultron.wire.as2.vocab.base.objects.base import as_Object

_ACTOR = "https://example.org/actors/duration-vendor"

#: One field per duration parser a message can reach.
_PARSE: dict[str, Callable[[object], object]] = {
    "policy": lambda value: (
        make(
            EmbargoPolicy, attributed_to=_ACTOR, preferred_duration=value
        ).preferred_duration
    ),
    "core-object": lambda value: (
        make(VulnerabilityReport, duration=value).duration
    ),
    "wire-object": lambda value: make(as_Object, duration=value).duration,
    "preview": lambda value: (
        (
            loose_form(VulnerabilityReport).model_validate({"duration": value})
        ).duration
    ),
}


def _dump(
    field: str, value: timedelta, *, serialize_as_any: bool = False
) -> str:
    """The JSON string *field*'s parser writes for *value*.

    *serialize_as_any* is how the store and the wire render dump, and it
    skips any serializer that is not a field serializer.
    """
    if field == "policy":
        policy = make(
            EmbargoPolicy, attributed_to=_ACTOR, preferred_duration=value
        )
        return json.loads(
            policy.model_dump_json(
                by_alias=True, serialize_as_any=serialize_as_any
            )
        )["preferredDuration"]
    obj: Any = {
        "core-object": lambda: make(VulnerabilityReport, duration=value),
        "wire-object": lambda: make(as_Object, duration=value),
        "preview": lambda: loose_form(VulnerabilityReport)(duration=value),
    }[field]()
    return json.loads(
        obj.model_dump_json(by_alias=True, serialize_as_any=serialize_as_any)
    )["duration"]


_FIELDS = sorted(_PARSE)

#: The P[n]DT[n]H[n]M[n]S form (DUR-01-001): days, then a T and hours,
#: minutes and seconds, each optional but at least one present.
_GRAMMAR = re.compile(
    r"^P(?=\d|T\d)(\d+D)?(T(?=\d)(\d+H)?(\d+M)?(\d+(\.\d+)?S)?)?$"
)


@pytest.mark.spec("DUR-01-001")
@pytest.mark.parametrize("serialize_as_any", [False, True])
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
        # A year or more, which pydantic's own writer folds into ``P1Y``.
        timedelta(days=365),
        timedelta(days=400),
    ],
    ids=str,
)
def test_a_duration_is_written_in_the_iso_8601_form_and_read_back(
    field: str, value: timedelta, serialize_as_any: bool
) -> None:
    """Each field writes its duration as a ``P[n]DT[n]H[n]M[n]S`` string,
    and reading that string back gives the same length, on every dump
    path."""
    written = _dump(field, value, serialize_as_any=serialize_as_any)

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
    assert isinstance(one_day, timedelta)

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


@pytest.mark.spec("DUR-02-001")
@pytest.mark.spec("DUR-02-002")
@pytest.mark.spec("DUR-04-001")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("value", _CALENDAR_UNITS)
def test_a_year_month_or_week_unit_is_refused(field: str, value: str) -> None:
    """A duration with a year, a date-part month or a week has no fixed
    length, so every field refuses it with a validation error."""
    with pytest.raises(ValidationError):
        _PARSE[field](value)


_MALFORMED = [
    "1D",
    "foo",
    "P1D2H",
    "PT1D",
    "p1d",
    "P1H",
    "P1DT",
    "-P1D",
    "+P1D",
    "",
    " P1D",
    "P1D ",
    # ISO 8601's alternative format, which ``isodate`` also reads.
    "P0000-00-01T00:00:00",
]


@pytest.mark.spec("DUR-04-002")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("value", _MALFORMED)
def test_a_malformed_duration_is_refused(field: str, value: str) -> None:
    """A string outside the ``P[n]DT[n]H[n]M[n]S`` grammar is refused: no
    leading ``P``, units out of order, a day in the time part, an hour in
    the date part, a ``T`` with nothing after it, a sign, surrounding
    space, or ISO 8601's alternative ``PYYYY-MM-DDThh:mm:ss`` form."""
    with pytest.raises(ValidationError):
        _PARSE[field](value)


_EMPTY = ["P", "PT"]


@pytest.mark.spec("DUR-04-003")
@pytest.mark.spec("DUR-04-004")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("value", _EMPTY)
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


@pytest.mark.spec("DUR-01-001")
@pytest.mark.parametrize("field", _FIELDS)
def test_a_fraction_is_read_on_seconds(field: str) -> None:
    """A decimal fraction of a second, the form a ``timedelta`` with
    microseconds is written in, is read back exactly."""
    assert _PARSE[field]("PT0.25S") == timedelta(milliseconds=250)
    assert _PARSE[field]("PT1.000001S") == timedelta(seconds=1, microseconds=1)


@pytest.mark.spec("DUR-01-001")
@pytest.mark.spec("DUR-04-002")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("value", ["P1.5D", "PT1.5H", "PT1.5M", "PT1,5S"])
def test_a_fraction_on_a_unit_other_than_seconds_is_refused(
    field: str, value: str
) -> None:
    """``[n]`` in ``P[n]DT[n]H[n]M[n]S`` is a whole number, except that
    seconds take a decimal fraction written with a point: no writer spells
    a length any other way."""
    with pytest.raises(ValidationError):
        _PARSE[field](value)


@pytest.mark.spec("DUR-04-002")
@pytest.mark.parametrize("field", _FIELDS)
def test_a_negative_duration_is_refused(field: str) -> None:
    """A negative length could only be written with a sign, which the
    grammar refuses, so a field holding one would write a string no
    receiver reads.  It is refused when the object is built."""
    with pytest.raises(ValidationError):
        _PARSE[field](timedelta(days=-1))


@pytest.mark.spec("DUR-01-002")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize("value", [86400, 1.5, True])
def test_a_number_is_refused(field: str, value: object) -> None:
    """A number carries no unit, so it is refused with a validation error,
    never read as seconds and never let through as an unhandled error."""
    with pytest.raises(ValidationError):
        _PARSE[field](value)


@pytest.mark.spec("DUR-04-002")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize(
    "value",
    ["P999999999999999999999999D", "PT" + "9" * 5000 + "S"],
    ids=["past-timedelta-max", "past-int-digit-limit"],
)
def test_an_out_of_range_duration_is_refused(field: str, value: str) -> None:
    """A length too large for a ``timedelta``, or written with more digits
    than Python reads as one integer, is a validation error naming the rule,
    not an unhandled error."""
    with pytest.raises(ValidationError, match="DUR-04-002"):
        _PARSE[field](value)


@pytest.mark.spec("DUR-04-001")
@pytest.mark.spec("DUR-04-002")
@pytest.mark.spec("DUR-04-003")
@pytest.mark.parametrize("field", _FIELDS)
@pytest.mark.parametrize(
    ("value", "rule"),
    [
        ("P2W", "DUR-02-002"),
        ("P1Y", "DUR-02-002"),
        ("P2M", "DUR-02-002"),
        ("PT", "DUR-04-003"),
        ("P1DT", "DUR-04-002"),
        ("-P1D", "DUR-04-002"),
        # A unit letter with no number before it is malformed, not a unit.
        ("PXM", "DUR-04-002"),
        ("PMT1H", "DUR-04-002"),
        # A digit outside ASCII is outside the grammar.
        ("P\u0661D", "DUR-04-002"),
    ],
)
def test_each_field_refuses_with_the_same_reason(
    field: str, value: str, rule: str
) -> None:
    """Every field gives the same reason, naming the string and the rule it
    breaks, so a sender reads one answer whichever field it used."""
    with pytest.raises(ValidationError) as caught:
        _PARSE[field](value)

    assert rule in str(caught.value)
    assert repr(value) in str(caught.value)


@pytest.mark.spec("MV-12-001")
def test_a_preview_keeps_a_redacted_duration_as_a_marker() -> None:
    """A preview's ``duration`` may be withheld: the marker is kept, never
    read as a malformed duration."""
    shown = loose_form(VulnerabilityReport).model_validate(
        {"duration": {"type": "Redacted", "summary": "withheld"}}
    )

    assert isinstance(shown.duration, Redacted)


@pytest.mark.spec("DUR-03-003")
@pytest.mark.parametrize("field", _FIELDS)
def test_a_zero_length_duration_is_written_pt0s(field: str) -> None:
    """Every field writes a zero length one way, ``PT0S``, so equal values
    compare equal as strings."""
    assert _dump(field, timedelta(0)) == "PT0S"


@pytest.mark.spec("DUR-04-001")
@pytest.mark.spec("MV-12-001")
def test_a_preview_reads_each_policy_duration_as_the_policy_does() -> None:
    """A preview of a policy refuses a calendar unit in any of its
    durations, as the policy does (ADR-0217)."""
    with pytest.raises(ValidationError, match="DUR-02-002"):
        loose_form(EmbargoPolicy).model_validate({"preferredDuration": "P1Y"})


@pytest.mark.spec("DUR-05-002")
@pytest.mark.parametrize("serialize_as_any", [False, True])
def test_a_preview_writes_each_policy_duration_in_the_grammar(
    serialize_as_any: bool,
) -> None:
    """A preview of a policy writes its durations as the policy does, in
    whole days, and keeps a withheld one as a marker."""
    shown = loose_form(EmbargoPolicy).model_validate(
        {
            "preferredDuration": timedelta(days=400),
            "minimumDuration": {"type": "Redacted"},
        }
    )

    written = json.loads(
        shown.model_dump_json(by_alias=True, serialize_as_any=serialize_as_any)
    )

    assert written["preferredDuration"] == "P400D"
    assert written["minimumDuration"]["type"] == "Redacted"


@pytest.mark.spec("DUR-01-001")
@pytest.mark.parametrize("field", _FIELDS)
def test_a_fraction_finer_than_a_microsecond_is_rounded(field: str) -> None:
    """A ``timedelta`` holds microseconds, so a finer fraction of a second
    is rounded to the nearest one.  The built reading of a fraction is
    queued with the maintainer (PR #7185), so this pins what is built."""
    assert _PARSE[field]("PT1.0000019S") == timedelta(
        seconds=1, microseconds=2
    )
    assert _PARSE[field]("PT0.0000004S") == timedelta(0)


@pytest.mark.spec("DUR-04-002")
def test_a_refusal_echoes_a_long_value_only_in_part() -> None:
    """A refusal names the value, but a huge one is cut short, so it is not
    copied whole into the response and the log."""
    value = "PT" + "9" * 5000 + "S"

    with pytest.raises(ValidationError, match="DUR-04-002") as caught:
        _PARSE["core-object"](value)

    reason = str(caught.value)
    assert "PT999" in reason
    assert len(reason) < 1000
