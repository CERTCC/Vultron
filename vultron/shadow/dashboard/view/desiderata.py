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


"""The Desiderata table: one row per desideratum of a vendor's scope, and
for each scored vendor a status column, each status as an icon and a word,
and a margin column: how long from the desideratum's first event to its
second, by commit stamps, read from
:func:`~vultron.measure.standing.desiderata_margins` and never computed
here.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import timedelta

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice.invite_goals import (
    INVITE_ANSWERED,
    INVITE_TIMED_OUT,
    GoalEventKind,
)
from vultron.measure.baselines import EventKind
from vultron.measure.baselines.consent import ConsentKind
from vultron.measure.history import EventKind as RecordKind
from vultron.measure.standing import (
    DesideratumMargin,
    DesideratumStanding,
    DesideratumStatus,
    MarginForm,
    MissingEntry,
    ParticipantStanding,
    scored_vendors,
)
from vultron.shadow.dashboard.view.labels import (
    EVENT_LABELS,
    Row,
    actor_label,
)

#: Each event a desideratum can order, by name: the six case-state events
#: as :data:`EVENT_LABELS` spells them, the report and embargo events as
#: ``_case_events.md`` and ``what_a_case_records.md`` name them where
#: they do, and the rest as :class:`~vultron.measure.baselines.EventKind`
#: describes them.  Every kind has a name, so a desideratum added to the
#: catalog reads in words with no change here.
DESIDERATUM_EVENT_LABELS: Mapping[EventKind, str] = {
    **{EventKind(e.value): label for e, label in EVENT_LABELS.items()},
    EventKind.INVALIDATED: "Report Invalidation",
    EventKind.VALIDATED: "Report Validation",
    EventKind.DEFERRED: "Report Deferral",
    EventKind.ACCEPTED: "Report Acceptance",
    EventKind.CLOSED: "Report Closure",
    EventKind.EMBARGO_PROPOSED: "Embargo Proposal",
    EventKind.EMBARGO_REJECTED: "Embargo Rejection",
    EventKind.EMBARGO_CANCELLED: "Embargo Proposal Cancelled",
    EventKind.EMBARGO_START: "Embargo Start",
    EventKind.REVISION_PROPOSED: "Embargo Revision Proposal",
    EventKind.REVISION_SETTLED: "Embargo Revision Settled",
    EventKind.EXIT: "Embargo Exit",
    EventKind.EXIT_OWN_TERMS: "Embargo Exit on Its Own Terms",
    EventKind.EXIT_THREAT: "Embargo Exit on a Threat Signal",
    EventKind.EXIT_OTHER: "Other Early Embargo Exit",
    EventKind.MITIGATION: "Mitigation Available",
    EventKind.MITIGATION_PUBLISHED: "Mitigation Published",
    EventKind.DETECTION: "Detection Available",
    EventKind.DETECTION_PUBLISHED: "Detection Published",
    EventKind.FIX_PUBLISHED: "Fix Published",
}

#: The two events of an Invite goal in words: the invitee's answer, agree or
#: decline, and the Invite's timeout at its RSVP deadline (#7043).
INVITE_EVENT_LABELS: Mapping[ConsentKind, str] = {
    INVITE_ANSWERED: "Invite Answered",
    INVITE_TIMED_OUT: "Invite Timed Out",
}

#: A desideratum's status as an icon and a word.
DESIDERATUM_BADGES: Mapping[DesideratumStatus, str] = {
    DesideratumStatus.MET: "✅ met",
    DesideratumStatus.BROKEN: "❌ broken",
    DesideratumStatus.IN_PLAY: "⏳ in play",
    DesideratumStatus.NO_LONGER_APPLIES: "➖ no longer applies",
    DesideratumStatus.UNKNOWN: "❔ unknown",
    DesideratumStatus.UNSCORED: "▫️ not scored",
}


#: Why the Desiderata table has no row for ``V_i ≺ F_j``, which the
#: desiderata page lists.  ``F_i ≺ P``, also outside the scope, is each
#: vendor's ``F ≺ P`` row, so it needs no note.
DESIDERATA_NOTE = (
    "The table leaves out V_i ≺ F_j (every vendor aware before any fix is"
    " ready): case advice does not use it (ADR-0235)."
)


#: What the margin columns measure, and what they do not say.
MARGIN_NOTE = (
    "A margin is the time from a desideratum's first event to its second,"
    " by the case manager's commit stamps, which can differ from"
    " subtracting the claimed times the narrative shows; it is negative"
    " when the second event came first, or when a stamp goes back.  ≥"
    " bounds a margin whose second event is not seen, and ≤ one whose"
    " first event is not seen, each measured to the last entry, or to the"
    " close that cut it off.  —"
    " means neither event is seen, and ? an event the source cannot"
    " observe.  A margin says how long, not whether that was good."
)

#: Each close that can cut a margin's bound off, by name.
CLOSE_LABELS: Mapping[RecordKind, str] = {
    RecordKind.REPORT_CLOSED: "the report close",
    RecordKind.CASE_CLOSED: "the case close",
}

#: The cell of a margin with neither event seen, and of an unknown one.
NOT_SEEN_CELL = "—"
UNKNOWN_CELL = "?"

_MICROSECOND = timedelta(microseconds=1)
_UNITS = (("d", 86_400), ("h", 3_600), ("m", 60), ("s", 1))


def duration_text(length: timedelta) -> str:
    """*length*, 0 or more, in its two largest units: ``2d 3h``, ``5m``.

    Under a minute it reads in seconds to the millisecond, ``1.25s``, as
    commit stamps of one run can be that close.  It is cut, never rounded
    up, so a margin never reads longer than it is.

    Raises:
        ValueError: *length* is negative.
    """
    if length < timedelta(0):
        raise ValueError(f"a duration is 0 or more, not {length}")
    micros = length // _MICROSECOND
    if micros < 60 * 1_000_000:
        millis = micros // 1_000
        whole, part = divmod(millis, 1_000)
        return f"{whole}.{part:03d}".rstrip("0").rstrip(".") + "s"
    seconds = micros // 1_000_000
    parts: list[str] = []
    for unit, size in _UNITS:
        count, seconds = divmod(seconds, size)
        if count or parts:
            parts.append(f"{count}{unit}")
        if len(parts) == 2:
            break
    return " ".join(p for p in parts if not p.startswith("0"))


def signed_text(length: timedelta, *, plus: bool = False) -> str:
    """*length* with its sign: ``−5m``, and ``+5m`` with *plus*.

    A length that reads as ``0s`` takes no sign, so a margin under a
    millisecond never reads as a signed zero.
    """
    text = duration_text(abs(length))
    if text == "0s":
        return text
    if length < timedelta(0):
        return f"−{text}"
    return f"+{text}" if plus else text


#: Marks a margin cell, and heads the page's list, for an event the
#: scoring places where the ledger records none.
MISSING_ENTRY_MARK = "⚠️ expected entry missing"

#: Why the page lists the missing entries: the ledger data, not the
#: measure, is in error.
MISSING_ENTRIES_NOTE = (
    "The ledger is in error: it lacks an entry that another entry implies."
    "  A ledger the protocol writes records the implied event in the same"
    " entry (CSB-13-001).  The status column places each implied event"
    " where it is implied; the margin column reads only recorded events."
)


def missing_entry_text(entry: MissingEntry) -> str:
    """*entry* in words: ``Expected entry missing: Public Awareness
    (implied by Exploit Public at log index 3)``."""
    event = DESIDERATUM_EVENT_LABELS[entry.kind]
    implied_by = EVENT_LABELS[CSEvent(entry.implied_by)]
    return (
        f"Expected entry missing: {event} (implied by {implied_by} at log"
        f" index {entry.log_index})"
    )


def _measured_cell(margin: DesideratumMargin) -> str:
    """*margin*'s length or bound, with the close that cut a bound off."""
    if margin.form is MarginForm.NOT_SEEN:
        return NOT_SEEN_CELL
    if margin.form is MarginForm.UNKNOWN or margin.length is None:
        return UNKNOWN_CELL
    if margin.form is MarginForm.MARGIN:
        return signed_text(margin.length, plus=True)
    relation = "≥" if margin.form is MarginForm.AT_LEAST else "≤"
    cell = f"{relation} {signed_text(margin.length)}"
    if margin.close is not None:
        cell += f", cut off by {CLOSE_LABELS[RecordKind(margin.close.kind)]}"
    return cell


def margin_cell(margin: DesideratumMargin) -> str:
    """*margin* as its cell: ``+2d 3h``, ``≥ 5m``, ``≤ −1h``, ``—`` or ``?``.

    A bound a close cut off names that close.  A margin one of whose events
    the scoring places where the ledger records none carries
    :data:`MISSING_ENTRY_MARK` and the event.  No cell judges a margin.
    """
    cell = _measured_cell(margin)
    if margin.missing:
        events = ", ".join(
            DESIDERATUM_EVENT_LABELS[entry.kind] for entry in margin.missing
        )
        cell += f" {MISSING_ENTRY_MARK}: {events}"
    return cell


def event_kind_label(kind: GoalEventKind) -> str:
    """*kind* in words: a joint-model event's label, or an Invite goal's
    answer or timeout (:data:`INVITE_EVENT_LABELS`)."""
    if isinstance(kind, EventKind):
        return DESIDERATUM_EVENT_LABELS[kind]
    return INVITE_EVENT_LABELS[kind]


def ordering_label(
    before: Sequence[GoalEventKind], after: GoalEventKind, *, each: bool
) -> str:
    """A goal over *before* and *after*, in words: ``Fix Ready before
    Public Awareness``; for a group, ``Fix Ready or Mitigation Available
    before Public Awareness``; with *each*, every event of *before* ahead
    of *after*, as the completion goal orders them: ``Fix Ready, Deployment
    before Report Closure``; and an Invite goal is ``Invite Answered before
    Invite Timed Out``."""
    joiner = ", " if each else " or "
    first = joiner.join(event_kind_label(kind) for kind in before)
    return f"{first} before {event_kind_label(after)}"


def ordering_code(
    before: Sequence[GoalEventKind], after: GoalEventKind, *, each: bool
) -> str:
    """An ordering in event letters: ``F ≺ P``; ``(F ∨ M) ≺ P`` for a
    group; and ``F, D ≺ C`` with *each*."""
    if each:
        return f"{', '.join(kind.value for kind in before)} ≺ {after.value}"
    first = " ∨ ".join(kind.value for kind in before)
    if len(before) > 1:
        first = f"({first})"
    return f"{first} ≺ {after.value}"


def desideratum_label(desideratum: DesideratumStanding) -> str:
    """The desideratum in words: ``Fix Ready before Public Awareness``."""
    return ordering_label(
        desideratum.before, desideratum.after, each=desideratum.each
    )


def desideratum_code(desideratum: DesideratumStanding) -> str:
    """The desideratum in event letters: ``F ≺ P``."""
    return ordering_code(
        desideratum.before, desideratum.after, each=desideratum.each
    )


def _margin_column(column: str) -> str:
    return f"{column} margin"


def _vendor_columns(
    scored: Sequence[ParticipantStanding], names: Mapping[str, str]
) -> list[str]:
    """One status column name per scored vendor, never one another's or a
    fixed one; its margin column is :func:`_margin_column` of it.

    A vendor's short label names its column.  A label two vendors share,
    or that a fixed column or another vendor's margin column already uses,
    takes the vendor's actor id as well, so no vendor's column overwrites
    another's.
    """
    labels = [actor_label(p.participant, names) for p in scored]
    taken = (
        Counter(labels)
        + Counter(_margin_column(label) for label in labels)
        + Counter(_DESIDERATA_COLUMNS)
    )
    return [
        label
        if taken[label] == 1 and taken[_margin_column(label)] == 1
        else f"{label} ({p.participant})"
        for label, p in zip(labels, scored, strict=True)
    ]


#: The desiderata table's own columns, before one column per vendor.
_DESIDERATA_COLUMNS = ("Desideratum", "Events")


def _scored_margins(
    scored: Sequence[ParticipantStanding],
    margins: Mapping[str, Sequence[DesideratumMargin]],
) -> list[Sequence[DesideratumMargin]]:
    """Each scored vendor's margins, one per desideratum of its standing.

    Raises:
        ValueError: A scored vendor has no margins, or margins for other
            desiderata than its standing's.
    """
    found: list[Sequence[DesideratumMargin]] = []
    for p in scored:
        own = margins.get(p.participant)
        if own is None or [m.notation for m in own] != [
            d.notation for d in p.desiderata
        ]:
            raise ValueError(
                f"vendor {p.participant} has no margin for each desideratum"
                " of its standing"
            )
        found.append(own)
    return found


def desiderata_rows(
    participants: Sequence[ParticipantStanding],
    names: Mapping[str, str],
    margins: Mapping[str, Sequence[DesideratumMargin]],
) -> list[Row]:
    """One row per desideratum of a vendor's scope, a status column and a
    margin column per scored vendor.

    The rows are the desiderata case advice sums, in catalog order, each
    group of equivalent ones once under its first
    (:func:`~vultron.measure.baselines.scope_desiderata`), so a desideratum
    added to that list gets a row with no change here.  *margins* holds
    each scored vendor's margins by actor id, as
    :attr:`~vultron.shadow.analysis.CaseAnalysis.margins` does.

    Raises:
        ValueError: A scored vendor has no margin for each desideratum of
            its standing.
    """
    scored = scored_vendors(participants)
    if not scored:
        return []
    columns = _vendor_columns(scored, names)
    vendor_margins = _scored_margins(scored, margins)
    rows: list[Row] = []
    for position, desideratum in enumerate(scored[0].desiderata):
        row: Row = dict(
            zip(
                _DESIDERATA_COLUMNS,
                (
                    desideratum_label(desideratum),
                    desideratum_code(desideratum),
                ),
                strict=True,
            )
        )
        for column, p, own in zip(
            columns, scored, vendor_margins, strict=True
        ):
            row[column] = DESIDERATUM_BADGES[p.desiderata[position].status]
            row[_margin_column(column)] = margin_cell(own[position])
        rows.append(row)
    return rows


__all__ = [
    "CLOSE_LABELS",
    "DESIDERATA_NOTE",
    "DESIDERATUM_BADGES",
    "DESIDERATUM_EVENT_LABELS",
    "INVITE_EVENT_LABELS",
    "event_kind_label",
    "MARGIN_NOTE",
    "MISSING_ENTRIES_NOTE",
    "MISSING_ENTRY_MARK",
    "NOT_SEEN_CELL",
    "UNKNOWN_CELL",
    "desiderata_rows",
    "desideratum_code",
    "desideratum_label",
    "ordering_label",
    "duration_text",
    "margin_cell",
    "missing_entry_text",
    "ordering_code",
    "signed_text",
]
