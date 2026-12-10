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
"""Each ordering desideratum's margin: how long from its first event to its
second, by the CASE_MANAGER's commit stamps.

A desideratum ``σ₁ ≺ σ₂`` has the margin ``t(σ₂) − t(σ₁)``: positive when it
was met, negative when it was broken (``margins_and_intervals.md`` § "A
margin is a signed interval").  :func:`desideratum_margin` reads it from the
interval query (:func:`~vultron.measure.history.case_event_interval`,
CEH-07) and only signs it: the query finds the events, measures the time and
names the close that cut an interval off.  A margin says how long, never
whether that was good; no limit judges it.
"""

from __future__ import annotations

from collections.abc import Sequence, Set as AbstractSet
from datetime import datetime, timedelta
from enum import StrEnum
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines import (
    Desideratum,
    EmbargoEnd,
    Event,
    EventKind,
    scope_desiderata,
)
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    CaseEventInterval,
    CaseEventKind,
    EventKind as RecordKind,
    EventScope,
    IntervalEnd,
    IntervalForm,
    IntervalOrder,
    case_event_interval,
    scope_of,
)
from vultron.measure.scoring import CaseRecord, exit_end
from vultron.measure.sequences import case_state_sequences
from vultron.measure.standing.model import ParticipantStanding
from vultron.primitives import NonEmptyString


class MarginForm(StrEnum):
    """What a desideratum's margin cell says (the Desiderata table's five cell forms)."""

    #: Both events are recorded: the signed margin.
    MARGIN = "margin"
    #: Only the first is: the margin is at least the time since it.
    AT_LEAST = "at_least"
    #: Only the second is, so the desideratum is already broken: the margin
    #: is at most minus the time since it.
    AT_MOST = "at_most"
    #: Neither is recorded.
    NOT_SEEN = "not_seen"
    #: An event is one the source cannot observe.
    UNKNOWN = "unknown"


class MissingEntry(BaseModel):
    """An event the scoring places where the ledger records none: an error
    in the ledger data.

    A recorded event can imply another the ledger must also hold, such as
    an exploit going public, which brings public awareness with it
    (CSB-13-001).  The scoring places the implied event at the recorded one
    (CEH-05-009), but a margin reads only recorded events, so the two
    disagree; this names the gap so they never disagree silently.

    Fields:
        kind: The implied case event, as the desiderata order it.
        log_index: Where the scoring places it: the entry that implies it.
        implied_by: The recorded event at that entry that implies it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: EventKind
    log_index: int = Field(ge=0)
    implied_by: CaseEventKind


class DesideratumMargin(BaseModel):
    """One vendor's margin for one ordering desideratum.

    Fields:
        notation: The desideratum, as the Measuring CVD pages print it.
        form: The signed margin, a bound either way, not seen, or unknown.
        length: The margin, signed by the commit stamps: positive when
            the first event came first, negative when the second did, 0
            when one entry recorded both.  For a bound, the bound itself:
            at least *length*, or at most *length*, which is 0 or less.
            Where a commit stamp goes back between the two entries, or
            between the seen event and the close that cut a bound off, the
            sign follows the stamps and is reported as it is (CLP-15-003).
            ``None`` exactly when the form is not seen or unknown.
        close: The close that cut a bound off, the vendor's report close or
            the case close; the bound is measured to it, not to the as-of
            time.  Set only on a bound.
        interval: The interval query's answer the margin is read from;
            ``None`` exactly when neither event is recorded.
        missing: Each of the desideratum's events the scoring places where
            the ledger records none; the margin still reads the recorded
            events only.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    notation: NonEmptyString
    form: MarginForm
    length: timedelta | None = None
    close: CaseEvent | None = None
    interval: CaseEventInterval | None = None
    missing: tuple[MissingEntry, ...] = ()

    @model_validator(mode="after")
    def _fields_match_form(self) -> DesideratumMargin:
        """Refuse a field missing for, or foreign to, the margin's form."""
        problems: list[str] = []
        measured = self.form in _MEASURED
        if (self.length is not None) != measured:
            needs = "needs a length" if measured else "has no length"
            problems.append(f"a {self.form} margin {needs}")
        if self.close is not None and self.form not in _BOUNDS:
            problems.append("only a bound is cut off by a close")
        if self.form is MarginForm.NOT_SEEN and self.interval is not None:
            problems.append("a margin with neither event seen has no interval")
        if measured and self.interval is None:
            problems.append(f"a {self.form} is read from an interval")
        if problems:
            raise ValueError("; ".join(problems))
        return self


_BOUNDS = frozenset({MarginForm.AT_LEAST, MarginForm.AT_MOST})
_MEASURED = frozenset({MarginForm.MARGIN, *_BOUNDS})


class _End(NamedTuple):
    """The recorded event kind a desideratum's event reads as, and, for an
    embargo exit by cause, the cause its exit must have."""

    kind: CaseEventKind
    cause: EmbargoEnd | None = None


#: The recorded event kind each event a desideratum can order reads as.
#: An exit by cause is an embargo exit whose cause the scoring reads the
#: same way (:func:`~vultron.measure.scoring.exit_end`).  The model's
#: embargo proposal and revision events are EM steps, which the history's
#: one proposal event per register entry does not match one to one, so
#: they have no recorded kind of their own.
_RECORDED: dict[EventKind, _End] = {
    **{EventKind(e.value): _End(e) for e in CSEvent},
    EventKind.INVALIDATED: _End(RecordKind.REPORT_INVALID),
    EventKind.VALIDATED: _End(RecordKind.REPORT_VALID),
    EventKind.DEFERRED: _End(RecordKind.REPORT_DEFERRED),
    EventKind.ACCEPTED: _End(RecordKind.REPORT_ACCEPTED),
    EventKind.CLOSED: _End(RecordKind.REPORT_CLOSED),
    EventKind.EMBARGO_START: _End(RecordKind.EMBARGO_START),
    EventKind.EXIT: _End(RecordKind.EMBARGO_EXIT),
    EventKind.EXIT_OWN_TERMS: _End(
        RecordKind.EMBARGO_EXIT, EmbargoEnd.OWN_TERMS
    ),
    EventKind.EXIT_THREAT: _End(
        RecordKind.EMBARGO_EXIT, EmbargoEnd.THREAT_SIGNAL
    ),
    EventKind.EXIT_OTHER: _End(RecordKind.EMBARGO_EXIT, EmbargoEnd.OTHER),
}


#: The events a ledger the protocol writes records in the entry of the
#: event that implies them: public awareness with an exploit going public
#: (CSB-13-001).
_IMPLIED_IN_ONE_WRITE: tuple[EventKind, ...] = (EventKind.P,)


def _recorded(kind: EventKind) -> _End:
    """The recorded kind *kind* reads as.

    Raises:
        ValueError: *kind* has no recorded kind, so no margin is read for a
            desideratum that orders it.
    """
    try:
        return _RECORDED[kind]
    except KeyError:
        raise ValueError(
            f"the case event history records no event of kind {kind}"
        ) from None


def _interval_end(end: _End, participant: str) -> IntervalEnd:
    """*end* as an interval end, scoped to *participant* when it is one of
    the vendor's own events."""
    own = scope_of(end.kind) is EventScope.PARTICIPANT
    return IntervalEnd(kind=end.kind, participant=participant if own else None)


def _with_cause(
    events: Sequence[CaseEvent], ends: Sequence[_End]
) -> Sequence[CaseEvent]:
    """*events* less each embargo exit of a cause no end of *ends* names.

    An exit by cause is the first embargo exit of that cause, so the exits
    of the other causes are not occurrences of it.  Without such an end the
    events are passed whole.  Two exit ends are one recorded end, which the
    interval query refuses, so no other end loses an exit here.
    """
    causes = {end.cause for end in ends if end.cause is not None}
    if not causes:
        return events
    return [
        event
        for event in events
        if event.kind is not RecordKind.EMBARGO_EXIT
        or exit_end(event) in causes
    ]


def desideratum_margin(
    events: Sequence[CaseEvent],
    desideratum: Desideratum,
    participant: str,
    *,
    as_of: datetime,
    unobservable: AbstractSet[CaseEventKind] = frozenset(),
    missing: Sequence[MissingEntry] = (),
) -> DesideratumMargin:
    """*participant*'s margin for *desideratum* over *events*.

    *events* is the event history the reading holds, or its prefix ending
    at a past entry; *as_of* is the commit stamp an open bound is measured
    to, the last entry's, never a clock read (ADR-0176).  Only recorded
    events count: where the scoring places an event the ledger does not
    record, such as public awareness at an exploit going public, the
    margin still reads that event as not seen.  *unobservable* is
    the set of kinds the source cannot observe: an end of one is unknown,
    seen or not.  *missing* is :func:`missing_entries`' answer for
    *participant*; the margin carries those of its events.  The
    interval is on commit stamps (CEH-07-007).

    A desideratum of several orderings, as the completion goal orders each
    completion event before the close (ADR-0229), has the margin of its
    binding ordering: the smallest signed margin among those measured, so
    the completion goal's is the time from its latest completion event to
    the close.  An ordering whose scope is the histories holding its first
    event reads only its second event as not seen, since the first may
    never occur.  Any unknown ordering makes the margin unknown.

    Raises:
        ValueError: *desideratum* orders an event the history does not
            record, a left side is a group rather than one event, or the
            interval query refuses its ends or *as_of*.
    """
    notation = desideratum.notation
    margins: list[DesideratumMargin] = []
    ends: set[EventKind] = set()
    for ordering in desideratum.query.orderings:
        before, after = ordering.single
        ends |= {before.kind, after.kind}
        margins.append(
            _ordering_margin(
                events,
                notation,
                (before.kind, after.kind),
                participant,
                scoped=ordering.if_before_occurs,
                as_of=as_of,
                unobservable=unobservable,
            )
        )
    own = tuple(entry for entry in missing if entry.kind in ends)
    return _binding(notation, margins).model_copy(update={"missing": own})


def _binding(
    notation: str, margins: Sequence[DesideratumMargin]
) -> DesideratumMargin:
    """The margin of the ordering that binds a desideratum of *margins*.

    An unknown one, if any; else the measured one with the smallest signed
    length, the first of a tie; else not seen.
    """
    unknown = [m for m in margins if m.form is MarginForm.UNKNOWN]
    if unknown:
        return unknown[0]
    measured = [m for m in margins if m.form in _MEASURED]
    if not measured:
        return DesideratumMargin(notation=notation, form=MarginForm.NOT_SEEN)
    return min(
        measured,
        key=lambda m: timedelta.max if m.length is None else m.length,
    )


def _ordering_margin(
    events: Sequence[CaseEvent],
    notation: str,
    kinds: tuple[EventKind, EventKind],
    participant: str,
    *,
    scoped: bool,
    as_of: datetime,
    unobservable: AbstractSet[CaseEventKind],
) -> DesideratumMargin:
    """The margin of one ordering ``kinds[0] ≺ kinds[1]``.

    With *scoped*, a second event without the first is not seen: the
    ordering's scope is the histories holding its first event, so that
    alone settles nothing (ADR-0229).
    """
    first, second = _recorded(kinds[0]), _recorded(kinds[1])
    a, b = (
        _interval_end(first, participant),
        _interval_end(second, participant),
    )
    interval = case_event_interval(
        _with_cause(events, (first, second)),
        a,
        b,
        as_of=as_of,
        unobservable=unobservable,
    )
    if interval is None:
        unseen = {a.kind, b.kind} & unobservable
        return DesideratumMargin(
            notation=notation,
            form=MarginForm.UNKNOWN if unseen else MarginForm.NOT_SEEN,
        )
    margin = _signed(notation, interval)
    if scoped and margin.form is MarginForm.AT_MOST:
        return DesideratumMargin(notation=notation, form=MarginForm.NOT_SEEN)
    return margin


def _first_recorded(
    events: Sequence[CaseEvent], end: _End, participant: str
) -> int | None:
    """The log index of the first event *end* reads as, or ``None``."""
    scope = _interval_end(end, participant).participant
    for event in events:
        if (
            event.kind == end.kind
            and event.participant == scope
            and (end.cause is None or exit_end(event) is end.cause)
        ):
            return event.log_index
    return None


def _implying_event(history: CaseEventHistory, log_index: int) -> CaseEvent:
    """The event recorded at *log_index* that implies an event placed
    there: a case-state event, which is the only kind the scoring places
    another event at.

    Raises:
        ValueError: The entry at *log_index* records no case-state event.
    """
    for event in history.events:
        if event.log_index == log_index and isinstance(event.kind, CSEvent):
            return event
    raise ValueError(
        f"the entry at log index {log_index} records no case-state event"
    )


def missing_entries(
    history: CaseEventHistory,
    participant: str,
    *,
    unobservable: AbstractSet[CaseEventKind] = frozenset(),
) -> tuple[MissingEntry, ...]:
    """Each event the scoring places before the ledger records it, or
    where it records none, of those a ledger the protocol writes records
    with the event that implies them.

    Only public awareness is such an event: an exploit going public brings
    it in the same write (CSB-13-001), and the scoring places it there
    (CEH-05-009), so a ledger that lacks it there is in error.  The
    scoring's other placements are not checked: an embargo exit at a
    public event (CSB-18-002) and a vendor's forced awareness have no rule
    that puts them in the entry they are placed at, so their absence there
    is no error.  An event the source cannot observe is never
    missing: the source cannot record it.

    Raises:
        KeyError: *participant* has no case-state sequence to score.
    """
    record = CaseRecord(history, case_state_sequences(history).sequences)
    found: list[MissingEntry] = []
    for kind in _IMPLIED_IN_ONE_WRITE:
        end = _RECORDED[kind]
        if end.kind in unobservable:
            continue
        placed = record.position(Event(kind), (participant,))
        if placed is None:
            continue
        recorded = _first_recorded(history.events, end, participant)
        if recorded is not None and recorded <= placed:
            continue
        found.append(
            MissingEntry(
                kind=kind,
                log_index=placed,
                implied_by=_implying_event(history, placed).kind,
            )
        )
    return tuple(found)


def _signed(notation: str, interval: CaseEventInterval) -> DesideratumMargin:
    """*interval*, which runs from whichever end came first, signed as a
    margin of the desideratum whose first event is its end *a*."""
    if interval.form is IntervalForm.UNKNOWN or interval.length is None:
        return DesideratumMargin(
            notation=notation, form=MarginForm.UNKNOWN, interval=interval
        )
    a_first = interval.order is not IntervalOrder.B_FIRST
    length = interval.length if a_first else -interval.length
    if interval.form is IntervalForm.DONE:
        form = MarginForm.MARGIN
    else:
        form = MarginForm.AT_LEAST if a_first else MarginForm.AT_MOST
    return DesideratumMargin(
        notation=notation,
        form=form,
        length=length,
        close=interval.close,
        interval=interval,
    )


def scored_vendors(
    participants: Sequence[ParticipantStanding],
) -> list[ParticipantStanding]:
    """The participants with a desiderata standing, the scored vendors, in
    order: the ones the Desiderata table has columns for."""
    return [p for p in participants if p.desiderata]


def desiderata_margins(
    events: Sequence[CaseEvent],
    participant: str,
    *,
    as_of: datetime,
    unobservable: AbstractSet[CaseEventKind] = frozenset(),
    missing: Sequence[MissingEntry] = (),
    deployer: bool = False,
) -> tuple[DesideratumMargin, ...]:
    """*participant*'s margin for each desideratum of a vendor's scope, in
    the order of :func:`~vultron.measure.baselines.scope_desiderata`, the
    order of the vendor's desiderata standing; *missing* is
    :func:`missing_entries`' answer for *participant*, and *deployer*
    whether it also deploys."""
    return tuple(
        desideratum_margin(
            events,
            desideratum,
            participant,
            as_of=as_of,
            unobservable=unobservable,
            missing=missing,
        )
        for desideratum in scope_desiderata(deployer)
    )


__all__ = [
    "DesideratumMargin",
    "MarginForm",
    "MissingEntry",
    "desiderata_margins",
    "desideratum_margin",
    "missing_entries",
    "scored_vendors",
]
