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

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines import (
    Desideratum,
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
    IntervalClock,
    IntervalForm,
    IntervalOrder,
    case_event_interval,
)
from vultron.measure.scoring import CaseRecord
from vultron.measure.sequences import case_state_sequences
from vultron.measure.standing.model import ParticipantStanding
from vultron.measure.standing.recorded import (
    first_recorded_end,
    interval_end,
    recorded_end,
    with_cause,
)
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
    """One vendor's margin between two kinds of case event: an ordering
    desideratum's, or a benchmark profile entry's limit (ADR-0239).

    Fields:
        notation: What the margin is of: the desideratum, as the Measuring
            CVD pages print it, or the profile entry's key.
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


#: The events a ledger the protocol writes records in the entry of the
#: event that implies them: public awareness with an exploit going public
#: (CSB-13-001).
_IMPLIED_IN_ONE_WRITE: tuple[EventKind, ...] = (EventKind.P,)


def event_margin(
    events: Sequence[CaseEvent],
    before: EventKind | RecordKind,
    after: EventKind | RecordKind,
    participant: str,
    *,
    notation: str,
    as_of: datetime,
    clock: IntervalClock = IntervalClock.COMMITTED,
    unobservable: AbstractSet[CaseEventKind] = frozenset(),
) -> DesideratumMargin:
    """*participant*'s margin from *before* to *after* over *events*, the
    signed interval ``t(after) − t(before)`` on *clock*.

    The one reading of a signed margin, which a desideratum's margin and a
    benchmark profile's limit both take (ADR-0239).  *notation* names what the
    margin is of.  *as_of* is on *clock*; only recorded events count, and
    an end of a kind in *unobservable* is unknown, seen or not.

    Raises:
        ValueError: *before* or *after* is an event the history does not
            record, or the interval query refuses the ends or *as_of*.
    """
    first, second = recorded_end(before), recorded_end(after)
    a, b = (
        interval_end(first, participant),
        interval_end(second, participant),
    )
    interval = case_event_interval(
        with_cause(events, (first, second)),
        a,
        b,
        as_of=as_of,
        clock=clock,
        unobservable=unobservable,
    )
    if interval is None:
        unseen = {a.kind, b.kind} & unobservable
        return DesideratumMargin(
            notation=notation,
            form=MarginForm.UNKNOWN if unseen else MarginForm.NOT_SEEN,
        )
    return _signed(notation, interval)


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

    A group on the left counts from its first member (CEH-10-002).  When
    the source cannot observe a member, the margin is unknown, as the
    standing is: that member may have come first (CRD-02-005).  Otherwise
    it counts from the member the history records first.

    A desideratum of several orderings, as the completion goal orders each
    completion event before the close (ADR-0229), has the margin of its
    binding ordering: the smallest signed margin among those measured, so
    the completion goal's is the time from its latest completion event to
    the close.  An ordering whose scope is the histories holding its first
    event reads only its second event as not seen, since the first may
    never occur.  Any unknown ordering makes the margin unknown.  A
    desideratum whose scope of orderings the recorded events break, as
    where the public learned of the vul before the vendor, is not seen:
    it no longer applies, so it has no margin (CEH-10-006).

    Raises:
        ValueError: *desideratum* orders an event the history does not
            record, or the interval query refuses its ends or *as_of*.
    """
    notation = desideratum.notation
    if _left_scope(events, desideratum, participant):
        return DesideratumMargin(notation=notation, form=MarginForm.NOT_SEEN)
    margins: list[DesideratumMargin] = []
    ends: set[EventKind] = set()
    for ordering in desideratum.query.orderings:
        members = _kinds(ordering.firsts)
        ends |= {*members, ordering.after.kind}
        margin = event_margin(
            events,
            _first_member(events, members, participant, unobservable),
            ordering.after.kind,
            participant,
            notation=notation,
            as_of=as_of,
            unobservable=unobservable,
        )
        # A scoped ordering's scope is the histories holding its first
        # event, so its second event alone settles nothing (ADR-0229).
        if ordering.if_before_occurs and margin.form is MarginForm.AT_MOST:
            margin = DesideratumMargin(
                notation=notation, form=MarginForm.NOT_SEEN
            )
        margins.append(margin)
    own = tuple(entry for entry in missing if entry.kind in ends)
    return _binding(notation, margins).model_copy(update={"missing": own})


def _left_scope(
    events: Sequence[CaseEvent], desideratum: Desideratum, participant: str
) -> bool:
    """Whether *events* break one of *desideratum*'s scope orderings: its
    second event is recorded, and its first is not recorded before it, or,
    for a strict ordering, is not recorded in an earlier entry."""
    for ordering in desideratum.query.given_orderings:
        late = first_recorded_end(
            events, recorded_end(ordering.after.kind), participant
        )
        if late is None:
            continue
        found = [
            index
            for kind in _kinds(ordering.firsts)
            if (
                index := first_recorded_end(
                    events, recorded_end(kind), participant
                )
            )
            is not None
        ]
        early = min(found, default=None)
        if (
            early is None
            or early > late
            or (ordering.strict and early == late)
        ):
            return True
    return False


def _kinds(firsts: AbstractSet[Event]) -> list[EventKind]:
    """The kinds of a left side's events, in the order its sides list them
    (:class:`~vultron.measure.baselines.Sides`)."""
    return sorted({e.kind for e in firsts}, key=list(EventKind).index)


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


def _first_member(
    events: Sequence[CaseEvent],
    members: Sequence[EventKind],
    participant: str,
    unobservable: AbstractSet[CaseEventKind],
) -> EventKind:
    """The member of a desideratum's left side its margin counts from.

    The first member the source cannot observe, so the margin is unknown
    as the desideratum's standing is: an unseen member may have come
    before every recorded one (CRD-02-005).  Otherwise the one the history
    records first, or else the first member.  One event is its own first
    member.

    Raises:
        ValueError: a member is an event the history does not record.
    """
    ends = [(kind, recorded_end(kind)) for kind in members]
    hidden = [kind for kind, end in ends if end.kind in unobservable]
    if hidden:
        return hidden[0]
    recorded = [
        (index, kind)
        for kind, end in ends
        if (index := first_recorded_end(events, end, participant)) is not None
    ]
    if recorded:
        return min(recorded, key=lambda found: found[0])[1]
    return members[0]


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
        end = recorded_end(kind)
        if end.kind in unobservable:
            continue
        placed = record.position(Event(kind), (participant,))
        if placed is None:
            continue
        recorded = first_recorded_end(history.events, end, participant)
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
    deployer: bool,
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
    "event_margin",
    "missing_entries",
    "scored_vendors",
]
