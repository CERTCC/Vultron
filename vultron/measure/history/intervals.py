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
"""The interval between two case events, computed on demand (CEH-07).

:func:`case_event_interval` takes two event ends, each an event kind scoped
to a participant for a participant's event, and returns the interval from
whichever came first, by log index, to the other:

* **done** — both events are recorded: ``t(second) − t(first)``;
* **open** — only one is, and no close has cut the other off:
  ``as_of − t(first)``;
* **cut off** — only one is, and a close stopped the other from being
  recorded: ``t(close) − t(first)``, naming the close;
* **unknown** — an end has no time to read on the chosen clock, or its kind
  is one the source cannot observe;

and ``None`` when neither event is recorded.  The query stores nothing,
reads no clock, filters no event by time and judges no interval against a
limit: the event times are the facts, and the reader picks the pair.
"""

from __future__ import annotations

from collections.abc import Sequence, Set as AbstractSet
from datetime import datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, model_validator

from vultron.core.models._helpers import timestamp_serializer
from vultron.measure.history.kinds import (
    CaseEventKind,
    EventKind,
    EventScope,
    scope_of,
)
from vultron.measure.history.model import CaseEvent, GapLabel
from vultron.primitives import NonEmptyString


class IntervalClock(StrEnum):
    """Which of an event's two times an interval reads (CEH-03-008)."""

    #: The commit stamp, from the CASE_MANAGER's one clock (CEH-03-006).
    COMMITTED = "committed"
    #: The claimed time, from each sender's clock (CEH-03-007).
    CLAIMED = "claimed"


class IntervalForm(StrEnum):
    """What an interval's length means (CEH-07-002)."""

    #: Both events are recorded; the length is their distance.
    DONE = "done"
    #: Only one is; the length runs to the as-of time and is a lower bound.
    OPEN = "open"
    #: Only one is, and a close stopped the other from being recorded; the
    #: length runs to that close and is final.
    CUT_OFF = "cut_off"
    #: An end has no time to read; the interval has no length.
    UNKNOWN = "unknown"


class IntervalOrder(StrEnum):
    """Which of the two ends came first, by log index (CEH-07-004)."""

    A_FIRST = "a_first"
    B_FIRST = "b_first"
    #: One ledger entry records both, so neither came first.
    TIE = "tie"


class UnknownReason(StrEnum):
    """Why an interval is unknown (CEH-07-007, CEH-07-009)."""

    #: An end's kind is one the source cannot observe.
    UNOBSERVABLE = "unobservable"
    #: On claimed times, a recorded end's entry states no claimed time.
    NO_CLAIMED_TIME = "no_claimed_time"


class IntervalEnd(BaseModel):
    """One end of an interval: an event kind, scoped to a participant for a
    participant's event (CEH-07-001).

    Fields:
        kind: The event kind; the end is its first occurrence.
        participant: The participant a participant's event belongs to;
            ``None`` exactly when the kind belongs to the case.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: CaseEventKind
    participant: NonEmptyString | None = None

    @model_validator(mode="after")
    def _scoped_to_its_owner(self) -> IntervalEnd:
        """Refuse a participant's kind with no participant, and the reverse."""
        participant_kind = scope_of(self.kind) is EventScope.PARTICIPANT
        if participant_kind and self.participant is None:
            raise ValueError(
                f"a {self.kind} end must name the participant it belongs to"
            )
        if not participant_kind and self.participant is not None:
            raise ValueError(f"a {self.kind} end belongs to the case")
        return self

    def matches(self, event: CaseEvent) -> bool:
        """Whether *event* is an occurrence of this end."""
        return (
            event.kind == self.kind and event.participant == self.participant
        )


class CaseEventInterval(BaseModel):
    """The interval between two ends of the case event history (CEH-07).

    Fields:
        a: The end the caller named first.
        b: The end the caller named second.
        clock: The clock every time of the interval was read on.
        as_of: The as-of time the caller passed, on that clock.
        form: Done, open, cut off or unknown.
        order: Which end came first by log index, or a tie; for an interval
            with one recorded end, that end.
        start: The first occurrence of the end that came first.
        end: The first occurrence of the other end; set exactly when both
            are recorded.
        close: The close that cut the interval off; set exactly when
            :attr:`form` is cut off.
        length: The time from :attr:`start` to the end, the close or the
            as-of time; ``None`` exactly when :attr:`form` is unknown.
        unknown_reason: Why the interval is unknown; set exactly then.
        gaps: Every data-gap label of the events the interval is measured
            between, its start and its end or close, in enumeration order
            (CEH-07-008).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    a: IntervalEnd
    b: IntervalEnd
    clock: IntervalClock
    as_of: datetime
    form: IntervalForm
    order: IntervalOrder
    start: CaseEvent
    end: CaseEvent | None = None
    close: CaseEvent | None = None
    length: timedelta | None = None
    unknown_reason: UnknownReason | None = None
    gaps: tuple[GapLabel, ...] = ()

    #: Every time serializes in the one fixed form (CS-13-007, ADR-0167).
    _serialize_times = timestamp_serializer("as_of")

    @model_validator(mode="after")
    def _fields_match_form(self) -> CaseEventInterval:
        """Refuse a field missing for, or foreign to, the interval's form."""
        problems: list[str] = []
        unknown = self.form is IntervalForm.UNKNOWN
        if (self.length is None) != unknown:
            problems.append("exactly an unknown interval has no length")
        if (self.unknown_reason is None) == unknown:
            problems.append("exactly an unknown interval carries a reason")
        expected = _SHAPES.get(self.form)
        if expected is not None and expected != (
            self.end is not None,
            self.close is not None,
        ):
            problems.append(
                f"a {self.form} interval names "
                f"{'its second event' if expected[0] else 'no second event'} "
                f"and {'its close' if expected[1] else 'no close'}"
            )
        if self.end is not None and self.close is not None:
            problems.append("an interval names a second event or a close")
        if self.order is IntervalOrder.TIE and self.end is None:
            problems.append("a tie needs both ends recorded")
        if self.order is IntervalOrder.TIE and self.length not in (
            None,
            timedelta(0),
        ):
            problems.append("a tie has a length of 0")
        if (
            self.unknown_reason is UnknownReason.NO_CLAIMED_TIME
            and self.clock is not IntervalClock.CLAIMED
        ):
            problems.append(
                "only an interval on claimed times can lack a claimed time"
            )
        if self.as_of.utcoffset() is None:
            problems.append("the as-of time names a time zone")
        problems.extend(self._order_problems())
        problems.extend(self._ends_problems())
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _order_problems(self) -> list[str]:
        """The stated order agrees with the two events' log indexes."""
        if self.end is None:
            return []
        if self.order is IntervalOrder.TIE:
            if self.end.log_index != self.start.log_index:
                return ["a tie is one entry recording both events"]
        elif self.end.log_index <= self.start.log_index:
            return ["the start's entry comes before the end's"]
        return []

    def _ends_problems(self) -> list[str]:
        """The start, end and close are occurrences of what they stand for."""
        first, other = (
            (self.b, self.a)
            if self.order is IntervalOrder.B_FIRST
            else (self.a, self.b)
        )
        problems: list[str] = []
        if not first.matches(self.start):
            problems.append(
                "the start is not an event of the end that came first"
            )
        if self.end is not None and not other.matches(self.end):
            problems.append("the end is not an event of the other end")
        if self.close is not None and not _closes(self.close, other):
            problems.append(
                "the close is not the case close or the report close of "
                "the end it cut off"
            )
        return problems


def _closes(close: CaseEvent, end: IntervalEnd) -> bool:
    """Whether *close* stops *end* from being recorded (CEH-07-003)."""
    if close.kind is EventKind.CASE_CLOSED:
        return True
    return (
        close.kind is EventKind.REPORT_CLOSED
        and end.participant is not None
        and close.participant == end.participant
    )


#: Whether each known form names its second event and its close; an unknown
#: interval names whichever its ends had.
_SHAPES: dict[IntervalForm, tuple[bool, bool]] = {
    IntervalForm.DONE: (True, False),
    IntervalForm.OPEN: (False, False),
    IntervalForm.CUT_OFF: (False, True),
}


def _first(events: Sequence[CaseEvent], end: IntervalEnd) -> CaseEvent | None:
    """*end*'s first occurrence by log index, or ``None`` when unrecorded."""
    return min(
        (event for event in events if end.matches(event)),
        key=lambda event: event.log_index,
        default=None,
    )


def close_of(
    events: Sequence[CaseEvent], end: IntervalEnd
) -> CaseEvent | None:
    """The first close that stops *end* from being recorded (CEH-07-003).

    A participant's event is stopped by that participant's report close or
    the case close, whichever is first; a case-level event only by the case
    close.
    """
    return min(
        (event for event in events if _closes(event, end)),
        key=lambda event: event.log_index,
        default=None,
    )


def _time(event: CaseEvent, clock: IntervalClock) -> datetime | None:
    """*event*'s time on *clock*, never the other clock's (CEH-03-008)."""
    if clock is IntervalClock.CLAIMED:
        return event.claimed_at
    return event.committed_at


def _gaps(*events: CaseEvent | None) -> tuple[GapLabel, ...]:
    """Every gap label of *events*, once each, in enumeration order."""
    labels = {gap for event in events if event for gap in event.gaps}
    return tuple(gap for gap in GapLabel if gap in labels)


def case_event_interval(
    events: Sequence[CaseEvent],
    a: IntervalEnd,
    b: IntervalEnd,
    *,
    as_of: datetime,
    clock: IntervalClock = IntervalClock.COMMITTED,
    unobservable: AbstractSet[CaseEventKind] = frozenset(),
) -> CaseEventInterval | None:
    """The interval between the first *a* and the first *b* in *events*.

    Read-only, and reads no clock (CEH-07-006).  *events* is the event
    history the reading holds, ``CaseEventHistory.events`` or its prefix
    ending at a past entry; no event in it is filtered by time (CEH-07-005).
    *as_of* is on *clock* and measures an open interval; it is no earlier
    than the entry the history ends at, which the query checks on commit
    stamps.  *unobservable* is the set of event
    kinds the source cannot observe, as ``CaseReading.unobservable_events``
    declares it: an end of such a kind makes the interval unknown
    (CEH-07-009).

    Returns ``None`` when neither end is recorded (CEH-07-002).

    On claimed times an interval is negative when its later time is the
    earlier one: a later entry, or the as-of time, before the start's
    claimed time.  The query reports it as it is.

    Raises:
        ValueError: *a* and *b* are the same end, or *as_of* names no time
            zone or, on commit stamps, is before the commit stamp of the
            history's last entry.
    """
    if a == b:
        raise ValueError(
            f"an interval needs two different ends, not {a} twice"
        )
    _check_as_of(events, as_of, clock)
    first_a, first_b = _first(events, a), _first(events, b)
    if first_a is None and first_b is None:
        return None
    order, start, end, missing = _ordered(a, b, first_a, first_b)
    close = None if missing is None else close_of(events, missing)
    stop = end or close
    if end is not None:
        form = IntervalForm.DONE
    elif close is not None:
        form = IntervalForm.CUT_OFF
    else:
        form = IntervalForm.OPEN
    reason = _unknown_reason(a, b, unobservable, clock, start, stop)
    length = (
        None if reason else _length(form, order, start, stop, as_of, clock)
    )
    return CaseEventInterval(
        a=a,
        b=b,
        clock=clock,
        as_of=as_of,
        form=IntervalForm.UNKNOWN if reason else form,
        order=order,
        start=start,
        end=end,
        close=close,
        length=length,
        unknown_reason=reason,
        gaps=_gaps(start, stop),
    )


def _length(
    form: IntervalForm,
    order: IntervalOrder,
    start: CaseEvent,
    stop: CaseEvent | None,
    as_of: datetime,
    clock: IntervalClock,
) -> timedelta:
    """The time from *start* to *stop*, or to *as_of* when open.

    A tie is 0 (CEH-07-004).  A close recorded before *start* left the
    other end no time to be recorded in, so the interval is cut off at its
    start: 0, never negative.  An open interval on claimed times is
    negative when the start claims a time after *as_of*; on commit stamps
    :func:`_check_as_of` has ruled that out.
    """
    began = _require_time(start, clock)
    if order is IntervalOrder.TIE:
        return timedelta(0)
    if stop is None:
        return as_of - began
    if form is IntervalForm.CUT_OFF and stop.log_index < start.log_index:
        return timedelta(0)
    return _require_time(stop, clock) - began


def _require_time(event: CaseEvent, clock: IntervalClock) -> datetime:
    """*event*'s time on *clock*; the caller has ruled out a missing one."""
    time = _time(event, clock)
    if time is None:
        raise ValueError(
            f"the event at log index {event.log_index} has no {clock} time"
        )
    return time


def _check_as_of(
    events: Sequence[CaseEvent], as_of: datetime, clock: IntervalClock
) -> None:
    """Refuse an as-of time with no zone, or, on commit stamps, one before
    the last entry the history holds."""
    if as_of.utcoffset() is None:
        raise ValueError(f"as-of time {as_of.isoformat()} names no time zone")
    if clock is IntervalClock.COMMITTED and events:
        last = max(events, key=lambda event: event.log_index)
        if as_of < last.committed_at:
            raise ValueError(
                f"as-of time {as_of.isoformat()} is before the commit stamp "
                f"of the last entry the history holds, at log index "
                f"{last.log_index} ({last.committed_at.isoformat()})"
            )


def _ordered(
    a: IntervalEnd,
    b: IntervalEnd,
    first_a: CaseEvent | None,
    first_b: CaseEvent | None,
) -> tuple[IntervalOrder, CaseEvent, CaseEvent | None, IntervalEnd | None]:
    """Which end came first, its event, the other's event, and the end left
    unrecorded (CEH-07-004)."""
    if first_a is None:
        if first_b is None:
            raise ValueError("neither end is recorded, so no end came first")
        return IntervalOrder.B_FIRST, first_b, None, a
    if first_b is None:
        return IntervalOrder.A_FIRST, first_a, None, b
    if first_a.log_index == first_b.log_index:
        return IntervalOrder.TIE, first_a, first_b, None
    if first_a.log_index < first_b.log_index:
        return IntervalOrder.A_FIRST, first_a, first_b, None
    return IntervalOrder.B_FIRST, first_b, first_a, None


def _unknown_reason(
    a: IntervalEnd,
    b: IntervalEnd,
    unobservable: AbstractSet[CaseEventKind],
    clock: IntervalClock,
    start: CaseEvent,
    stop: CaseEvent | None,
) -> UnknownReason | None:
    """Why the interval has no time to read, or ``None`` when it has one."""
    if a.kind in unobservable or b.kind in unobservable:
        return UnknownReason.UNOBSERVABLE
    ends = [event for event in (start, stop) if event is not None]
    if any(_time(event, clock) is None for event in ends):
        return UnknownReason.NO_CLAIMED_TIME
    return None


__all__ = [
    "CaseEventInterval",
    "IntervalClock",
    "IntervalEnd",
    "IntervalForm",
    "IntervalOrder",
    "UnknownReason",
    "case_event_interval",
    "close_of",
]
