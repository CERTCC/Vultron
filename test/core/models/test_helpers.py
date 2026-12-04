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

"""Regression tests for core/models/_helpers/ — _as_id must live in the
models layer, not use_cases.

Issue #1428: BT import-direction violation — behaviors/ imported _as_id from
use_cases/_helpers, violating the rule that behaviors/ must not import from
use_cases/.
"""

import ast
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone

import pytest

from test.support.act_clock import no_clock
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.core.models._helpers import (
    clock as helpers_clock,
    days_after,
    deadline_from,
    format_timestamp,
    now_utc,
    require_aware,
    require_future_aware,
    stamp_after,
    timestamp_serializer,
)
from vultron.demo.determinism import SteppingClock
from vultron.errors import VultronValidationError

# --- Architecture ratchet ------------------------------------------------


def _imports_from_use_cases(path: str) -> list[str]:
    """Return lines in *path* that import from use_cases."""
    with open(path) as f:
        src = f.read()
    tree = ast.parse(src)
    violations = [
        f"line {node.lineno}: from {node.module} import ..."
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module
        and "use_cases" in node.module
    ]
    return violations


def test_common_py_no_use_cases_import() -> None:
    """common.py must not import _as_id from use_cases._helpers (BT-IDM-02 violation)."""
    path = "vultron/core/behaviors/case/nodes/participant/common.py"
    violations = _imports_from_use_cases(path)
    assert violations == [], (
        f"{path} still imports from use_cases:\n" + "\n".join(violations)
    )


# --- Behavioural correctness -------------------------------------------


def test_as_id_none() -> None:
    from vultron.core.models._helpers import _as_id

    assert _as_id(None) is None


def test_as_id_str() -> None:
    from vultron.core.models._helpers import _as_id

    assert _as_id("urn:uuid:abc") == "urn:uuid:abc"


def test_as_id_object_with_id_() -> None:
    from vultron.core.models._helpers import _as_id

    class Obj:
        id_ = "urn:uuid:xyz"

    assert _as_id(Obj()) == "urn:uuid:xyz"


def test_as_id_object_without_id_() -> None:
    from vultron.core.models._helpers import _as_id

    class Obj:
        def __str__(self) -> str:
            return "fallback"

    assert _as_id(Obj()) == "fallback"


# --- as_utc ---------------------------------------------------------------


def test_as_utc_with_none_returns_none() -> None:
    from vultron.core.models._helpers import as_utc

    assert as_utc(None) is None


def test_as_utc_with_naive_datetime_returns_utc_aware() -> None:
    from datetime import datetime

    from vultron.core.models._helpers import as_utc

    naive = datetime(2026, 1, 1, 12, 0, 0)  # noqa: DTZ001 — deliberately naive
    result = as_utc(naive)
    assert result is not None
    assert result.tzinfo is UTC


def test_as_utc_with_aware_datetime_returns_same() -> None:
    from datetime import datetime

    from vultron.core.models._helpers import as_utc

    aware = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    result = as_utc(aware)
    assert result is not None
    assert result == aware


def test_as_utc_with_datetime_never_returns_none() -> None:
    """as_utc(datetime) MUST NOT return None — parse_published relies on this invariant."""
    from datetime import datetime

    from vultron.core.models._helpers import as_utc

    naive = datetime(2026, 6, 15)  # noqa: DTZ001 — deliberately naive
    aware = datetime(2026, 6, 15, tzinfo=UTC)
    assert as_utc(naive) is not None
    assert as_utc(aware) is not None


# --- parse_published -------------------------------------------------------


def test_parse_published_with_none_returns_none() -> None:
    from vultron.core.models._helpers import parse_published

    assert parse_published(None) is None


def test_parse_published_with_invalid_string_returns_none() -> None:
    from vultron.core.models._helpers import parse_published

    assert parse_published("not-a-date") is None


def test_parse_published_with_non_string_non_datetime_returns_none() -> None:
    from vultron.core.models._helpers import parse_published

    assert parse_published(12345) is None
    assert parse_published(3.14) is None
    assert parse_published([]) is None


def test_parse_published_with_datetime_never_returns_none() -> None:
    """Regression for #3221: datetime input must not return None.

    The dead ``None if aware is None else`` guard misled the type checker into inferring
    that ``parse_published`` could return ``None`` from a ``datetime`` input,
    causing callers to over-guard.
    """
    from datetime import datetime

    from vultron.core.models._helpers import parse_published

    naive = datetime(2026, 6, 15, 12, 0, 0)  # noqa: DTZ001 — deliberately naive
    aware_utc = datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)
    assert parse_published(naive) is not None
    assert parse_published(aware_utc) is not None


def test_parse_published_with_naive_datetime_returns_utc() -> None:
    from datetime import datetime

    from vultron.core.models._helpers import parse_published

    naive = datetime(2026, 6, 15, 12, 0, 0)  # noqa: DTZ001 — deliberately naive
    result = parse_published(naive)
    assert result is not None
    assert result.tzinfo is UTC
    assert result.year == 2026
    assert result.month == 6
    assert result.day == 15


def test_parse_published_with_aware_non_utc_converts_to_utc() -> None:
    from datetime import datetime, timedelta, timezone

    from vultron.core.models._helpers import parse_published

    plus5 = timezone(timedelta(hours=5))
    aware_plus5 = datetime(2026, 6, 15, 17, 0, 0, tzinfo=plus5)
    result = parse_published(aware_plus5)
    assert result is not None
    assert result.tzinfo is UTC
    assert result.hour == 12  # 17:00+05:00 → 12:00 UTC


def test_parse_published_with_valid_iso_string_returns_datetime() -> None:
    from datetime import datetime

    from vultron.core.models._helpers import parse_published

    result = parse_published("2026-06-15T12:00:00+00:00")
    assert result is not None
    assert isinstance(result, datetime)
    assert result.tzinfo is UTC


def test_parse_published_with_naive_iso_string_returns_utc() -> None:
    from datetime import datetime

    from vultron.core.models._helpers import parse_published

    result = parse_published("2026-06-15T12:00:00")
    assert result is not None
    assert isinstance(result, datetime)
    assert result.tzinfo is UTC


# --- has_case_statuses ----------------------------------------------------


def test_has_case_statuses_true_when_non_empty() -> None:
    from vultron.core.models.case import VulnerabilityCase, has_case_statuses
    from vultron.core.models.case_status import CaseStatus

    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/x1",
        case_statuses=[
            make(CaseStatus, context="https://example.org/cases/x1")
        ],
    )
    assert has_case_statuses(case) is True


def test_has_case_statuses_false_when_empty() -> None:
    from vultron.core.models.case import VulnerabilityCase, has_case_statuses

    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/x2",
    )
    case.case_statuses = []
    assert has_case_statuses(case) is False


def test_has_case_statuses_true_when_default() -> None:
    """A new case is seeded with one status, since it always has an owner."""
    from vultron.core.models.case import VulnerabilityCase, has_case_statuses

    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_="https://example.org/cases/x3",
    )
    assert has_case_statuses(case) is True


# --- parse_published -------------------------------------------------------


def test_parse_published_returns_utc_datetime_for_valid_datetime_input() -> (
    None
):
    """parse_published(datetime) must return a UTC datetime, never None.

    The dead ``None if aware is None else`` branch at line 78 caused type
    checkers to infer that parse_published can return None for a datetime
    input, prompting unnecessary None-guards in callers.  This test pins the
    non-None contract for the datetime path (Bug #3221).
    """
    from datetime import datetime

    from vultron.core.models._helpers import parse_published

    dt = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)
    result = parse_published(dt)
    assert result is not None
    assert result.tzinfo == UTC
    assert result == dt


def test_parse_published_returns_utc_datetime_for_valid_iso_string() -> None:
    """parse_published(str) must return a UTC datetime for a valid ISO string."""
    from datetime import datetime

    from vultron.core.models._helpers import parse_published

    result = parse_published("2026-01-15T12:00:00+05:30")
    assert result is not None
    assert result.tzinfo == UTC
    assert result == datetime(2026, 1, 15, 6, 30, 0, tzinfo=UTC)


def test_parse_published_returns_none_for_invalid_string() -> None:
    from vultron.core.models._helpers import parse_published

    assert parse_published("not-a-date") is None


def test_parse_published_returns_none_for_non_datetime_type() -> None:
    from vultron.core.models._helpers import parse_published

    assert parse_published(42) is None
    assert parse_published(None) is None


# --- strip_annotated ------------------------------------------------------


def test_strip_annotated_unwraps_non_empty_string_to_str() -> None:
    """``NonEmptyString`` is ``Annotated[str, ...]``; introspection sees ``str``.

    The IRI branch of every reference union is ``NonEmptyString`` (CS-08-001),
    so code that classifies a union branch with ``is str`` must look through
    the wrapper — ``_is_generic_object_ref`` and ``_annotation_branches`` both
    do, via this helper.
    """
    from typing import Annotated

    from pydantic import AfterValidator

    from vultron.core.models._helpers import strip_annotated
    from vultron.primitives import NonEmptyString

    assert strip_annotated(NonEmptyString) is str
    assert strip_annotated(Annotated[int, AfterValidator(abs)]) is int


def test_strip_annotated_leaves_a_bare_type_alone() -> None:
    from vultron.core.models._helpers import strip_annotated

    assert strip_annotated(str) is str
    assert strip_annotated(list[str]) == list[str]
    assert strip_annotated(str | None) == (str | None)


_PINNED = datetime(2026, 5, 4, 12, 0, 0, 987654, tzinfo=UTC)
_TICK = timedelta(microseconds=1)


@pytest.fixture
def _frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        helpers_clock, "datetime", SteppingClock(_PINNED, step=timedelta(0))
    )


@pytest.mark.parametrize("seam", ["datetime", "uuid"])
def test_helpers_package_exposes_no_stale_seam(seam: str) -> None:
    """The clock and id seams live in ``clock`` and ``ids``, not the package.

    ``now_utc`` reads ``datetime`` from ``_helpers.clock`` and
    ``new_object_id`` reads ``uuid`` from ``_helpers.ids``.  Were the package
    to bind either name, a patch of the pre-split ``_helpers.datetime`` or
    ``_helpers.uuid`` seam would succeed and silently change nothing; with
    the name absent, such a patch raises ``AttributeError`` instead.
    """
    import vultron.core.models._helpers as helpers_package

    assert not hasattr(helpers_package, seam)


@pytest.mark.usefixtures("_frozen_clock")
@pytest.mark.spec("CS-13-008")
def test_now_utc_keeps_microseconds() -> None:
    assert now_utc() == _PINNED
    assert now_utc().microsecond == 987654


@pytest.mark.spec("CS-13-007")
@pytest.mark.parametrize(
    ("instant", "expected"),
    [
        (
            datetime(2026, 10, 30, 12, 0, 0, tzinfo=UTC),
            "2026-10-30T12:00:00.000000+00:00",
        ),
        (
            datetime(2026, 10, 30, 12, 0, 0, 120000, tzinfo=UTC),
            "2026-10-30T12:00:00.120000+00:00",
        ),
        (
            datetime(
                2026, 10, 30, 17, 0, 0, tzinfo=timezone(timedelta(hours=5))
            ),
            "2026-10-30T17:00:00.000000+05:00",
        ),
        (
            datetime(2026, 10, 30, 12, 0, 0),  # noqa: DTZ001
            "2026-10-30T12:00:00.000000+00:00",
        ),
        (
            datetime.fromisoformat("2026-10-30T12:00:00Z"),
            "2026-10-30T12:00:00.000000+00:00",
        ),
    ],
    ids=[
        "whole-second",
        "fractional",
        "carried-offset",
        "naive-read-as-utc",
        "carried-z-written-as-plus-zero",
    ],
)
def test_one_instant_serializes_to_one_string(
    instant: datetime, expected: str
) -> None:
    """Six digits whether or not the microseconds are zero; offset kept.

    A carried ``Z`` is written as ``+00:00``: CS-13-005 keeps the offset a
    peer sent as an offset *value*, and ``Z`` and ``+00:00`` are one offset.
    A carried ``+05:00`` is a different offset and keeps its own text.
    """
    assert format_timestamp(instant) == expected
    reparsed = datetime.fromisoformat(expected)
    assert format_timestamp(reparsed) == expected


@pytest.mark.spec("CS-13-007")
@pytest.mark.parametrize("as_any", [False, True], ids=["plain", "as-any"])
def test_timestamp_serializer_leaves_a_non_datetime_member_alone(
    as_any: bool,
) -> None:
    """A union field keeps its other members' own JSON form."""
    from pydantic import BaseModel

    class _Closes(BaseModel):
        closed: datetime | bool | None = None
        _serialize_closed = timestamp_serializer("closed")

    def dump(model: _Closes) -> dict[str, object]:
        return model.model_dump(mode="json", serialize_as_any=as_any)

    whole = datetime(2026, 10, 30, 12, 0, 0, tzinfo=UTC)
    assert dump(_Closes(closed=whole)) == {
        "closed": "2026-10-30T12:00:00.000000+00:00"
    }
    assert dump(_Closes(closed=True)) == {"closed": True}
    assert dump(_Closes()) == {"closed": None}


def test_no_clock_fails_a_clock_read() -> None:
    """The stand-in the purity tests below rely on does catch a read."""
    with no_clock(), pytest.raises(AssertionError, match="read the clock"):
        now_utc()


@pytest.mark.spec("CM-29-005")
@pytest.mark.parametrize(
    "latest",
    [None, _PINNED - _TICK],
    ids=["no-latest", "latest-earlier"],
)
def test_stamp_after_returns_the_act_instant_when_it_is_later(
    latest: datetime | None,
) -> None:
    with no_clock():
        assert stamp_after(_PINNED, latest) == _PINNED


@pytest.mark.spec("CM-29-005")
@pytest.mark.parametrize(
    "latest",
    [_PINNED, _PINNED + timedelta(seconds=5, microseconds=400)],
    ids=["same-act", "peer-clock-ahead"],
)
def test_stamp_after_bumps_one_microsecond_past_latest(
    latest: datetime,
) -> None:
    with no_clock():
        result = stamp_after(_PINNED, latest)
    assert result == latest + _TICK
    assert result > latest


def test_stamp_after_returns_a_bump_in_utc_for_a_peer_offset() -> None:
    plus_five = timezone(timedelta(hours=5))
    latest = (_PINNED + timedelta(seconds=2)).astimezone(plus_five)
    with no_clock():
        result = stamp_after(_PINNED, latest)
    assert result == _PINNED + timedelta(seconds=2) + _TICK
    assert result.utcoffset() == timedelta(0)


def test_stamp_after_returns_an_offset_instant_in_utc() -> None:
    plus_five = timezone(timedelta(hours=5))
    with no_clock():
        result = stamp_after(_PINNED.astimezone(plus_five), None)
    assert result == _PINNED
    assert result.utcoffset() == timedelta(0)


@pytest.mark.spec("CS-13-004")
@pytest.mark.parametrize(
    "at",
    [_PINNED, _PINNED.astimezone(timezone(timedelta(hours=-7)))],
    ids=["utc", "offset"],
)
def test_deadline_is_the_act_instant_plus_the_duration(at: datetime) -> None:
    """The deadline is *at* plus the duration, in UTC, read from no clock."""
    with no_clock():
        end = deadline_from(at, timedelta(hours=36))
        in_days = days_after(at, 30)
    assert end == _PINNED + timedelta(hours=36)
    assert in_days == _PINNED + timedelta(days=30)
    assert end.utcoffset() == timedelta(0)
    assert in_days.utcoffset() == timedelta(0)


@pytest.mark.spec("CS-13-004")
@pytest.mark.parametrize(
    "helper",
    [
        lambda at: stamp_after(at, None),
        lambda at: deadline_from(at, timedelta(days=1)),
        lambda at: days_after(at, 1),
    ],
    ids=["stamp_after", "deadline_from", "days_after"],
)
def test_the_time_helpers_refuse_a_naive_instant(
    helper: Callable[[datetime], datetime],
) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        helper(_PINNED.replace(tzinfo=None))


@pytest.mark.spec("CS-13-002")
def test_require_future_aware_judges_against_the_instant_it_is_given() -> None:
    """Strictly after *at*, read from no clock (ADR-0176)."""
    after = _PINNED + timedelta(microseconds=1)
    with no_clock():
        assert require_future_aware(after, at=_PINNED) == after
        assert require_future_aware(None, at=_PINNED) is None
        for not_after in (_PINNED, _PINNED - timedelta(days=1)):
            with pytest.raises(
                VultronValidationError, match="must be in the future"
            ):
                require_future_aware(not_after, at=_PINNED)
        with pytest.raises(VultronValidationError, match="timezone-aware"):
            require_future_aware(after.replace(tzinfo=None), at=_PINNED)


def test_require_aware_checks_only_the_offset() -> None:
    """A request body's check: a past instant passes, a naive one does not."""
    past = _PINNED - timedelta(days=365)
    with no_clock():
        assert require_aware(past) == past
        assert require_aware(None) is None
        with pytest.raises(
            ValueError, match="end_time must be timezone-aware"
        ):
            require_aware(past.replace(tzinfo=None))


# CS-13-002 (time enters only through the act clock) is checked by
# test/architecture/test_clock_reads_at_act_edge.py (ADR-0176).


@pytest.mark.spec("DUR-06-004")
def test_an_interval_composed_from_an_instant_is_in_utc() -> None:
    """``days_after`` adds the interval to a UTC instant, never to a
    local-zone one, so the end it returns carries a zero offset even from an
    instant given at another offset."""
    at = _PINNED.astimezone(timezone(timedelta(hours=5)))
    end = days_after(at, 30)
    assert end.utcoffset() == timedelta(0)
    assert end.tzinfo is UTC or end.tzinfo == UTC
