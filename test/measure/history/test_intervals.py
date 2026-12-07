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

"""The interval between two case events (CEH-07)."""

import ast
import inspect
from collections.abc import Set as AbstractSet
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from test.support.signatures import signature_of
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import (
    CaseEvent,
    CaseEventInterval,
    CaseEventKind,
    EventKind,
    GapLabel,
    IntervalClock,
    IntervalEnd,
    IntervalForm,
    IntervalOrder,
    UnknownReason,
    case_event_interval,
    intervals as intervals_module,
)

VENDOR = "https://example.org/actors/vendor"
VENDOR_2 = "https://example.org/actors/vendor-2"
DEPLOYER = "https://example.org/actors/deployer"

_DAY0 = datetime(2026, 1, 1, tzinfo=UTC)

F = IntervalEnd(kind=CSEvent.F, participant=VENDOR)
A = IntervalEnd(kind=CSEvent.A)
D = IntervalEnd(kind=CSEvent.D, participant=DEPLOYER)
P = IntervalEnd(kind=CSEvent.P)


def _at(hours: float) -> datetime:
    return _DAY0 + timedelta(hours=hours)


def _event(
    kind: CaseEventKind,
    log_index: int,
    *,
    participant: str | None = None,
    claimed_hours: float | None = None,
    gaps: tuple[GapLabel, ...] = (),
) -> CaseEvent:
    """An event at *log_index*, committed *log_index* hours into day 0."""
    return CaseEvent(
        kind=kind,
        participant=participant,
        semantic_type=MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        log_index=log_index,
        committed_at=_at(log_index),
        claimed_at=None if claimed_hours is None else _at(claimed_hours),
        gaps=list(gaps),
    )


def _fix(
    log_index: int,
    *,
    claimed_hours: float | None = None,
    gaps: tuple[GapLabel, ...] = (),
) -> CaseEvent:
    """The vendor's fix-ready event."""
    return _event(
        CSEvent.F,
        log_index,
        participant=VENDOR,
        claimed_hours=claimed_hours,
        gaps=gaps,
    )


def _attack(
    log_index: int,
    *,
    claimed_hours: float | None = None,
    gaps: tuple[GapLabel, ...] = (),
) -> CaseEvent:
    """The case's attacks-observed event."""
    return _event(CSEvent.A, log_index, claimed_hours=claimed_hours, gaps=gaps)


def _report_closed(log_index: int, participant: str = VENDOR) -> CaseEvent:
    return _event(EventKind.REPORT_CLOSED, log_index, participant=participant)


def _case_closed(log_index: int) -> CaseEvent:
    return _event(EventKind.CASE_CLOSED, log_index)


_AS_OF = _at(100)


def _interval(
    events: list[CaseEvent],
    *,
    clock: IntervalClock = IntervalClock.COMMITTED,
    unobservable: AbstractSet[CaseEventKind] = frozenset(),
) -> CaseEventInterval:
    """The ``F ≺ A`` interval of *events*, which must exist."""
    interval = case_event_interval(
        events, F, A, as_of=_AS_OF, clock=clock, unobservable=unobservable
    )
    assert interval is not None
    return interval


# --- CEH-07-001: the ends ----------------------------------------------------


@pytest.mark.spec("CEH-07-001")
def test_each_end_counts_from_its_own_first_occurrence() -> None:
    events = [_fix(2), _fix(5), _attack(7), _attack(9)]
    interval = _interval(events)
    assert interval.start.log_index == 2
    assert interval.end is not None
    assert interval.end.log_index == 7
    assert interval.length == timedelta(hours=5)


@pytest.mark.spec("CEH-07-001")
def test_a_participants_end_reads_only_that_participants_events() -> None:
    events = [
        _event(CSEvent.F, 1, participant=VENDOR_2),
        _fix(4),
        _attack(6),
    ]
    interval = _interval(events)
    assert interval.start.participant == VENDOR
    assert interval.length == timedelta(hours=2)


@pytest.mark.spec("CEH-07-001")
@pytest.mark.parametrize(
    ("kind", "participant"),
    [(CSEvent.F, None), (CSEvent.A, VENDOR), (EventKind.CASE_CLOSED, VENDOR)],
)
def test_an_end_scoped_to_the_wrong_owner_is_refused(
    kind: CaseEventKind, participant: str | None
) -> None:
    with pytest.raises(ValidationError):
        IntervalEnd(kind=kind, participant=participant)


# --- CEH-07-002, CEH-07-004: the forms, in both directions ------------------


@pytest.mark.spec("CEH-07-002")
@pytest.mark.spec("CEH-07-004")
@pytest.mark.spec("CEH-07-015")
@pytest.mark.spec("CEH-07-016")
@pytest.mark.parametrize(
    ("events", "form", "order", "length"),
    [
        pytest.param(
            [_fix(1), _attack(4)],
            IntervalForm.DONE,
            IntervalOrder.A_FIRST,
            timedelta(hours=3),
            id="F first",
        ),
        pytest.param(
            [_attack(2), _fix(7)],
            IntervalForm.DONE,
            IntervalOrder.B_FIRST,
            timedelta(hours=5),
            id="A first",
        ),
        pytest.param(
            [_fix(10)],
            IntervalForm.OPEN,
            IntervalOrder.A_FIRST,
            timedelta(hours=90),
            id="only F",
        ),
        pytest.param(
            [_attack(40)],
            IntervalForm.OPEN,
            IntervalOrder.B_FIRST,
            timedelta(hours=60),
            id="only A",
        ),
        pytest.param(
            [_fix(3), _attack(3)],
            IntervalForm.DONE,
            IntervalOrder.TIE,
            timedelta(0),
            id="tie",
        ),
    ],
)
def test_the_interval_runs_from_whichever_end_came_first(
    events: list[CaseEvent],
    form: IntervalForm,
    order: IntervalOrder,
    length: timedelta,
) -> None:
    interval = _interval(events)
    assert (interval.form, interval.order, interval.length) == (
        form,
        order,
        length,
    )
    assert interval.start is events[0]
    assert interval.close is None


@pytest.mark.spec("CEH-07-012")
def test_with_neither_end_recorded_there_is_no_interval() -> None:
    events = [_event(CSEvent.P, 1), _report_closed(2), _case_closed(3)]
    assert case_event_interval(events, F, A, as_of=_AS_OF) is None


@pytest.mark.spec("CEH-07-016")
def test_a_tie_is_zero_whatever_the_events_clocks_say() -> None:
    # Hand-built ends of one entry whose claimed times disagree still tie.
    events = [_fix(3, claimed_hours=1), _attack(3, claimed_hours=2)]
    interval = _interval(events, clock=IntervalClock.CLAIMED)
    assert (interval.order, interval.length) == (
        IntervalOrder.TIE,
        timedelta(0),
    )


# --- CEH-07-003: the close that cuts off ------------------------------------


@pytest.mark.spec("CEH-07-002")
@pytest.mark.spec("CEH-07-003")
@pytest.mark.spec("CEH-07-011")
def test_a_vendors_f_after_its_own_close_is_cut_off_naming_the_close() -> None:
    close = _report_closed(8)
    interval = _interval([_attack(2), close, _case_closed(20)])
    assert interval.form is IntervalForm.CUT_OFF
    assert interval.order is IntervalOrder.B_FIRST
    assert interval.close == close
    assert interval.length == timedelta(hours=6)


@pytest.mark.spec("CEH-07-003")
def test_the_case_close_cuts_a_participants_event_off_when_it_is_first() -> (
    None
):
    close = _case_closed(5)
    interval = _interval([_attack(2), close, _report_closed(9)])
    assert interval.close == close
    assert interval.length == timedelta(hours=3)


@pytest.mark.spec("CEH-07-003")
def test_another_participants_close_cuts_off_nothing() -> None:
    interval = _interval([_attack(2), _report_closed(4, VENDOR_2)])
    assert interval.form is IntervalForm.OPEN


@pytest.mark.spec("CEH-07-003")
def test_a_after_a_vendors_close_is_open() -> None:
    interval = _interval([_fix(1), _report_closed(3)])
    assert interval.form is IntervalForm.OPEN
    assert interval.length == timedelta(hours=99)


@pytest.mark.spec("CEH-07-003")
def test_a_case_level_event_is_cut_off_by_the_case_close() -> None:
    close = _case_closed(30)
    interval = _interval([_fix(1), _report_closed(3), close])
    assert interval.form is IntervalForm.CUT_OFF
    assert interval.close == close
    assert interval.length == timedelta(hours=29)


@pytest.mark.spec("CEH-07-013")
def test_a_deployers_d_reported_after_its_close_is_done() -> None:
    # Another sender reports the deployment for the closed deployer.
    events = [
        _event(CSEvent.P, 1),
        _report_closed(4, DEPLOYER),
        _event(CSEvent.D, 9, participant=DEPLOYER),
    ]
    interval = case_event_interval(events, D, P, as_of=_AS_OF)
    assert interval is not None
    assert (interval.form, interval.order, interval.close) == (
        IntervalForm.DONE,
        IntervalOrder.B_FIRST,
        None,
    )
    assert interval.length == timedelta(hours=8)


@pytest.mark.spec("CEH-07-014")
def test_a_close_before_the_recorded_end_cuts_the_interval_off_at_zero() -> (
    None
):
    close = _report_closed(2)
    interval = _interval([close, _attack(6)])
    assert interval.form is IntervalForm.CUT_OFF
    assert interval.close == close
    assert interval.length == timedelta(0)


# --- CEH-07-005, CEH-07-006: the caller's history and as-of time -----------


@pytest.mark.spec("CEH-07-005")
def test_the_query_reads_only_the_history_the_caller_passes() -> None:
    history = [_fix(1), _attack(5)]
    prefix = [e for e in history if e.log_index <= 3]
    assert _interval(history).form is IntervalForm.DONE
    open_ = case_event_interval(prefix, F, A, as_of=_at(3))
    assert open_ is not None
    assert (open_.form, open_.length) == (
        IntervalForm.OPEN,
        timedelta(hours=2),
    )


@pytest.mark.spec("CEH-07-005")
def test_no_event_is_filtered_by_time() -> None:
    # On claimed times the second end claims a time after the as-of time,
    # and it still ends the interval.
    events = [_fix(1, claimed_hours=1), _attack(5, claimed_hours=200)]
    interval = _interval(events, clock=IntervalClock.CLAIMED)
    assert (interval.form, interval.length) == (
        IntervalForm.DONE,
        timedelta(hours=199),
    )


@pytest.mark.spec("CEH-07-006")
def test_an_open_interval_runs_to_the_callers_as_of_time() -> None:
    for as_of in (_at(1), _at(12), _at(10_000)):
        interval = case_event_interval([_fix(1)], F, A, as_of=as_of)
        assert interval is not None
        assert interval.length == as_of - _at(1)
        assert interval.as_of == as_of


@pytest.mark.spec("CEH-07-006")
def test_the_query_module_reads_no_clock() -> None:
    tree = ast.parse(inspect.getsource(intervals_module))
    clock_reads = {"now", "utcnow", "today", "time", "monotonic"}
    called = {
        node.func.attr
        if isinstance(node.func, ast.Attribute)
        else getattr(node.func, "id", "")
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    }
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in node.names
    } | {
        (node.module or "").split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    assert not called & clock_reads
    assert not imported & {"time", "zoneinfo"}


@pytest.mark.spec("CEH-07-004")
@pytest.mark.spec("CEH-07-007")
def test_an_open_interval_on_claimed_times_can_be_negative() -> None:
    interval = case_event_interval(
        [_fix(5, claimed_hours=5)],
        F,
        A,
        as_of=_at(4),
        clock=IntervalClock.CLAIMED,
    )
    assert interval is not None
    assert interval.form is IntervalForm.OPEN
    assert interval.length == timedelta(hours=-1)


def test_an_interval_between_an_end_and_itself_is_refused() -> None:
    with pytest.raises(ValueError, match="two different ends"):
        case_event_interval([_fix(1)], F, F, as_of=_AS_OF)


@pytest.mark.spec("CEH-07-005")
def test_an_as_of_time_before_the_last_entry_is_refused_on_commit_stamps() -> (
    None
):
    with pytest.raises(ValueError, match="last entry the history holds"):
        case_event_interval([_fix(1), _attack(50)], F, A, as_of=_at(10))


def test_an_as_of_time_with_no_time_zone_is_refused() -> None:
    with pytest.raises(ValueError, match="names no time zone"):
        case_event_interval([_fix(1)], F, A, as_of=_AS_OF.replace(tzinfo=None))


# --- CEH-07-007: the clock ---------------------------------------------------


@pytest.mark.spec("CEH-07-007")
def test_commit_stamps_are_the_default_clock() -> None:
    interval = _interval(
        [_fix(1, claimed_hours=0), _attack(4, claimed_hours=1)]
    )
    assert interval.clock is IntervalClock.COMMITTED
    assert interval.length == timedelta(hours=3)


@pytest.mark.spec("CEH-07-004")
@pytest.mark.spec("CEH-07-007")
def test_a_done_interval_on_claimed_times_can_be_negative() -> None:
    # The later entry claims an earlier time; the query reports it as is.
    interval = _interval(
        [_fix(1, claimed_hours=5), _attack(4, claimed_hours=2)],
        clock=IntervalClock.CLAIMED,
    )
    assert (interval.order, interval.length) == (
        IntervalOrder.A_FIRST,
        timedelta(hours=-3),
    )


@pytest.mark.spec("CEH-07-007")
@pytest.mark.spec("CEH-07-017")
def test_claimed_times_are_read_on_request() -> None:
    interval = _interval(
        [_fix(1, claimed_hours=0), _attack(4, claimed_hours=1)],
        clock=IntervalClock.CLAIMED,
    )
    assert interval.clock is IntervalClock.CLAIMED
    assert interval.length == timedelta(hours=1)


@pytest.mark.spec("CEH-07-017")
@pytest.mark.spec("CEH-07-018")
@pytest.mark.parametrize(
    "events",
    [
        pytest.param([_fix(1, claimed_hours=0), _attack(4)], id="done"),
        pytest.param([_fix(1)], id="open"),
        pytest.param(
            [_attack(1, claimed_hours=0), _report_closed(4)], id="cut off"
        ),
    ],
)
def test_an_end_with_no_claimed_time_makes_a_claimed_interval_unknown(
    events: list[CaseEvent],
) -> None:
    # Never falls back to the end's commit stamp, which would mix clocks.
    interval = _interval(events, clock=IntervalClock.CLAIMED)
    assert interval.form is IntervalForm.UNKNOWN
    assert interval.unknown_reason is UnknownReason.NO_CLAIMED_TIME
    assert interval.length is None


@pytest.mark.spec("CEH-07-007")
@pytest.mark.spec("CEH-07-017")
def test_an_open_interval_on_claimed_times_reads_the_starts_claimed_time() -> (
    None
):
    interval = _interval(
        [_fix(5, claimed_hours=2)], clock=IntervalClock.CLAIMED
    )
    assert interval.length == _AS_OF - _at(2)


# --- CEH-07-008, CEH-07-009: gaps and unobservable events -------------------


@pytest.mark.spec("CEH-07-008")
def test_an_interval_carries_every_gap_label_of_its_ends() -> None:
    events = [
        _fix(1, gaps=(GapLabel.SEATED_AT_CREATION,)),
        _attack(
            3,
            gaps=(
                GapLabel.REPORTED_OUT_OF_BAND,
                GapLabel.STAMPED_AT_ADOPTION,
            ),
        ),
    ]
    assert _interval(events).gaps == (
        GapLabel.SEATED_AT_CREATION,
        GapLabel.STAMPED_AT_ADOPTION,
        GapLabel.REPORTED_OUT_OF_BAND,
    )


@pytest.mark.spec("CEH-07-008")
def test_an_open_interval_carries_its_start_events_gaps() -> None:
    events = [_fix(1, gaps=(GapLabel.SEATED_AT_CREATION,))]
    assert _interval(events).gaps == (GapLabel.SEATED_AT_CREATION,)


@pytest.mark.spec("CEH-07-008")
def test_a_cut_off_interval_carries_its_closes_gaps() -> None:
    close = _event(
        EventKind.CASE_CLOSED, 6, gaps=(GapLabel.STAMPED_WHEN_NEXT_HANDLED,)
    )
    events = [_fix(1, gaps=(GapLabel.SEATED_AT_CREATION,)), close]
    interval = _interval(events)
    assert interval.form is IntervalForm.CUT_OFF
    assert interval.gaps == (
        GapLabel.SEATED_AT_CREATION,
        GapLabel.STAMPED_WHEN_NEXT_HANDLED,
    )


@pytest.mark.spec("CEH-07-009")
@pytest.mark.parametrize(
    "events",
    [
        pytest.param([_fix(1), _attack(3)], id="both recorded"),
        pytest.param([_fix(1)], id="only the observable end"),
    ],
)
def test_an_unobservable_end_makes_the_interval_unknown(
    events: list[CaseEvent],
) -> None:
    unobservable: frozenset[CSEvent] = frozenset({CSEvent.A})
    interval = _interval(events, unobservable=unobservable)
    assert interval.form is IntervalForm.UNKNOWN
    assert interval.unknown_reason is UnknownReason.UNOBSERVABLE
    assert interval.length is None


@pytest.mark.spec("CEH-07-009")
@pytest.mark.spec("CEH-07-012")
def test_with_neither_end_recorded_an_unobservable_end_gives_no_interval() -> (
    None
):
    events = [_event(CSEvent.P, 1)]
    assert (
        case_event_interval(
            events, F, A, as_of=_AS_OF, unobservable=frozenset({CSEvent.A})
        )
        is None
    )


@pytest.mark.spec("CEH-07-009")
def test_an_unobservable_kind_on_neither_end_changes_nothing() -> None:
    interval = _interval([_fix(1), _attack(3)], unobservable={CSEvent.X})
    assert interval.form is IntervalForm.DONE


# --- CEH-07-010: no judgement ------------------------------------------------


@pytest.mark.spec("CEH-07-010")
def test_the_query_takes_no_limit_and_returns_no_verdict() -> None:
    assert list(signature_of(case_event_interval).parameters) == [
        "events",
        "a",
        "b",
        "as_of",
        "clock",
        "unobservable",
    ]
    assert set(CaseEventInterval.model_fields) == {
        "a",
        "b",
        "clock",
        "as_of",
        "form",
        "order",
        "start",
        "end",
        "close",
        "length",
        "unknown_reason",
        "gaps",
    }


# --- the result refuses a misshapen interval -------------------------------


_DONE = [_fix(1), _attack(4)]


@pytest.mark.parametrize(
    ("events", "overrides", "problem"),
    [
        pytest.param(
            _DONE, {"length": None}, "has no length", id="done, no length"
        ),
        pytest.param(
            _DONE,
            {"end": None},
            "names its second event",
            id="done, no second event",
        ),
        pytest.param(
            _DONE,
            {"unknown_reason": UnknownReason.UNOBSERVABLE},
            "carries a reason",
            id="done with a reason",
        ),
        pytest.param(
            _DONE,
            {"form": IntervalForm.CUT_OFF, "end": None},
            "names no second event and its close",
            id="cut off, no close",
        ),
        pytest.param(
            [_fix(1)],
            {"close": _case_closed(5)},
            "names no second event and no close",
            id="open with a close",
        ),
        pytest.param(
            [_attack(1), _report_closed(3)],
            {"end": _fix(5)},
            "a second event or a close",
            id="both an end and a close",
        ),
        pytest.param(
            [_fix(1)],
            {"order": IntervalOrder.TIE},
            "a tie needs both ends",
            id="open tie",
        ),
        pytest.param(
            [_fix(3), _attack(3)],
            {"length": timedelta(hours=1)},
            "a tie has a length of 0",
            id="tie with a length",
        ),
        pytest.param(
            _DONE,
            {"order": IntervalOrder.B_FIRST},
            "the start is not an event of the end that came first",
            id="order disagrees with the start",
        ),
        pytest.param(
            _DONE,
            {"end": _event(CSEvent.X, 4)},
            "the end is not an event of the other end",
            id="end of another kind",
        ),
        pytest.param(
            [_attack(1), _report_closed(3)],
            {"close": _report_closed(3, VENDOR_2)},
            "not the case close or the report close",
            id="another participant's close",
        ),
        pytest.param(
            _DONE,
            {"end": _attack(0)},
            "the start's entry comes before the end's",
            id="end before the start",
        ),
        pytest.param(
            [_fix(3), _attack(3)],
            {"end": _attack(4)},
            "a tie is one entry recording both events",
            id="tie across two entries",
        ),
        pytest.param(
            _DONE,
            {
                "form": IntervalForm.UNKNOWN,
                "length": None,
                "unknown_reason": UnknownReason.NO_CLAIMED_TIME,
            },
            "only an interval on claimed times can lack a claimed time",
            id="no claimed time on commit stamps",
        ),
        pytest.param(
            _DONE,
            {"as_of": _AS_OF.replace(tzinfo=None)},
            "the as-of time names a time zone",
            id="as-of time with no zone",
        ),
    ],
)
def test_a_misshapen_interval_is_refused(
    events: list[CaseEvent], overrides: dict[str, object], problem: str
) -> None:
    fields = {**dict(_interval(events)), **overrides}
    with pytest.raises(ValidationError, match=problem):
        CaseEventInterval.model_validate(fields)
