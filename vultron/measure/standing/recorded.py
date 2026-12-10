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
"""The recorded event each event a desideratum or a benchmark profile
reads as, and where a participant's view finds it (CEH-07, ADR-0239).

A desideratum orders the model's events; the case event history records
its own kinds.  :func:`recorded_kind` maps one onto the other, and the
helpers here find an event's first record and whether a close stops it
from being recorded, scoped to a participant for its own events.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines import EmbargoEnd, EventKind
from vultron.measure.history import (
    CaseEvent,
    CaseEventKind,
    EventKind as RecordKind,
    EventScope,
    IntervalEnd,
    close_of,
    scope_of,
)
from vultron.measure.scoring import RECORDED_DEFENSE_EVENTS, exit_end


class RecordedEnd(NamedTuple):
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
_RECORDED: dict[EventKind, RecordedEnd] = {
    **{EventKind(e.value): RecordedEnd(e) for e in CSEvent},
    EventKind.INVALIDATED: RecordedEnd(RecordKind.REPORT_INVALID),
    EventKind.VALIDATED: RecordedEnd(RecordKind.REPORT_VALID),
    EventKind.DEFERRED: RecordedEnd(RecordKind.REPORT_DEFERRED),
    EventKind.ACCEPTED: RecordedEnd(RecordKind.REPORT_ACCEPTED),
    EventKind.CLOSED: RecordedEnd(RecordKind.REPORT_CLOSED),
    EventKind.EMBARGO_START: RecordedEnd(RecordKind.EMBARGO_START),
    EventKind.EXIT: RecordedEnd(RecordKind.EMBARGO_EXIT),
    EventKind.EXIT_OWN_TERMS: RecordedEnd(
        RecordKind.EMBARGO_EXIT, EmbargoEnd.OWN_TERMS
    ),
    EventKind.EXIT_THREAT: RecordedEnd(
        RecordKind.EMBARGO_EXIT, EmbargoEnd.THREAT_SIGNAL
    ),
    EventKind.EXIT_OTHER: RecordedEnd(
        RecordKind.EMBARGO_EXIT, EmbargoEnd.OTHER
    ),
    **{
        kind: RecordedEnd(record)
        for record, kind in RECORDED_DEFENSE_EVENTS.items()
    },
}


#: Each event kind a margin can read: one the case event history records.
RECORDED_KINDS: frozenset[EventKind] = frozenset(_RECORDED)


def recorded_end(kind: EventKind | RecordKind) -> RecordedEnd:
    """The recorded kind *kind* reads as: a desideratum's event by the map
    above, a kind of the history's own as itself.

    Raises:
        ValueError: *kind* has no recorded kind, so no margin is read for a
            desideratum that orders it.
    """
    if isinstance(kind, RecordKind):
        return RecordedEnd(kind)
    try:
        return _RECORDED[kind]
    except KeyError:
        raise ValueError(
            f"the case event history records no event of kind {kind}"
        ) from None


def recorded_kind(kind: EventKind) -> CaseEventKind:
    """The kind of recorded event *kind* reads as; an exit by cause reads as
    an embargo exit.

    Raises:
        ValueError: *kind* has no recorded kind.
    """
    return recorded_end(kind).kind


def interval_end(end: RecordedEnd, participant: str) -> IntervalEnd:
    """*end* as an interval end, scoped to *participant* when it is one of
    the vendor's own events."""
    own = scope_of(end.kind) is EventScope.PARTICIPANT
    return IntervalEnd(kind=end.kind, participant=participant if own else None)


def with_cause(
    events: Sequence[CaseEvent], ends: Sequence[RecordedEnd]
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


def close_index(
    events: Sequence[CaseEvent],
    kind: EventKind | RecordKind,
    participant: str,
) -> int | None:
    """The log index of the first close in *events* that stops an event of
    *kind* from being recorded, or ``None``: *participant*'s report close or
    the case close for one of the participant's own events, the case close
    alone for a case event (CEH-07-003).

    Raises:
        ValueError: *kind* is an event the history does not record.
    """
    close = close_of(events, interval_end(recorded_end(kind), participant))
    return None if close is None else close.log_index


def cut_off(
    events: Sequence[CaseEvent],
    kind: EventKind | RecordKind,
    participant: str,
) -> bool:
    """Whether a close in *events* stops an event of *kind* from being
    recorded (:func:`close_index`).

    Raises:
        ValueError: *kind* is an event the history does not record.
    """
    return close_index(events, kind, participant) is not None


def first_recorded(
    events: Sequence[CaseEvent],
    kind: EventKind | RecordKind,
    participant: str,
) -> int | None:
    """The log index of the first recorded event *kind* reads as, scoped to
    *participant* when it is one of the participant's own events, or
    ``None`` when none is recorded.

    Raises:
        ValueError: *kind* is an event the history does not record.
    """
    return first_recorded_end(events, recorded_end(kind), participant)


def first_recorded_end(
    events: Sequence[CaseEvent], end: RecordedEnd, participant: str
) -> int | None:
    """The log index of the first event *end* reads as, or ``None``."""
    scope = interval_end(end, participant).participant
    for event in events:
        if (
            event.kind == end.kind
            and event.participant == scope
            and (end.cause is None or exit_end(event) is end.cause)
        ):
            return event.log_index
    return None


__all__ = [
    "RECORDED_KINDS",
    "RecordedEnd",
    "close_index",
    "cut_off",
    "first_recorded",
    "first_recorded_end",
    "interval_end",
    "recorded_end",
    "recorded_kind",
    "with_cause",
]
