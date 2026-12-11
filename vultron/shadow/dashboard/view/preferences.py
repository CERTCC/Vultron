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

"""The case's path preferences in words (ADR-0182): each participant's
embargo Invites, the case's embargo revisions and duration, how long its
embargo outlived each public signal, its embargo breaches, and each report
closure judged against its closer's completion events (ADR-0229).

Every value is read from
:class:`~vultron.measure.preferences.PathPreferences`, never computed here.
A breach belongs to the case: its rows are what each status said about it,
side by side, and nothing here counts a breach against a participant or
picks one account over another (CEH-08-009).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import timedelta
from fractions import Fraction

from vultron.core.models._helpers import format_timestamp
from vultron.core.models.case_reference import CaseReference
from vultron.core.models.public_state_basis import MadePublicBy
from vultron.measure.history import IntervalForm, PublicStateObservation
from vultron.measure.preferences import (
    EMBARGO_OUTLIVE_ALLOWANCE,
    CasePathCounts,
    CloseCompletion,
    CompletionBreak,
    CompletionEventKind,
    DurationUndefined,
    EmbargoBreach,
    EmbargoDuration,
    EmbargoOutlive,
    ParticipantPathCounts,
)
from vultron.shadow.dashboard.view.desiderata import (
    duration_text,
    signed_text,
)
from vultron.shadow.dashboard.view.labels import (
    EVENT_LABELS,
    Row,
    actor_label,
)

#: A cell with no value to show.
NO_VALUE = "—"

#: What the Invites table counts, and what it leaves out.
INVITES_NOTE = (
    "An Invite is counted by how it first ended.  The answered ratio is"
    " over the Invites answered or timed out at their deadline; one the"
    " Case Owner's close timed out first is shown on its own and left out,"
    " since the participant still had time to answer.  — means none was"
    " answered or timed out."
)

#: What the outlive table judges, and against what.
OUTLIVE_NOTE = (
    "The goal is met when the embargo ended within the allowance after the"
    " first status reporting the signal, by commit stamps.  An embargo still"
    " in force, or one a case close cut off, does not meet it, however short"
    " the time.  Share used is the time from the report to the embargo's"
    " end, the close or the last entry over the time the embargo had left"
    " at the report."
)

#: What a breach is, and what the page does not do with it.
BREACHES_NOTE = (
    "A breach belongs to the case: one for each embargo that public"
    " awareness or a public exploit reached while it was in force.  Each row"
    " is one status's account of it, as stated, side by side.  The page"
    " counts no breach against a participant and picks no account over"
    " another."
)

#: What the page says when the case has no breach.
NO_BREACH = (
    "No embargo was in force when the case first observed public awareness"
    " or a public exploit."
)

#: What the page says when no outlive reading exists.
NO_OUTLIVE = (
    "No embargo was in force at the first report of public awareness, a"
    " public exploit or observed attacks."
)

#: Why a case has no embargo-duration ratio, in words.
DURATION_UNDEFINED_TEXT: Mapping[DurationUndefined, str] = {
    DurationUndefined.NO_EMBARGO: "the case had no embargo",
    DurationUndefined.NOT_ENDED: "the embargo has not ended yet",
    DurationUndefined.FIX_PENDING: (
        "a vendor whose report is valid has no fix ready yet, so the last"
        " fix is still to come"
    ),
    DurationUndefined.NO_FIX: "no vendor has a fix ready",
    DurationUndefined.FIXES_BEFORE_EMBARGO: (
        "every fix was ready by the embargo's start"
    ),
}

#: How an outlive reading's embargo stands, by its form.
OUTLIVE_FORM_TEXT: Mapping[IntervalForm, str] = {
    IntervalForm.DONE: "exited",
    IntervalForm.CUT_OFF: "cut off by the case close",
    IntervalForm.OPEN: "still in force",
}

#: The outlive goal's verdict as an icon and a word.
GOAL_BADGES: Mapping[bool, str] = {True: "✅ met", False: "❌ not met"}

#: Who a status says made the information public, for each "who" that
#: names no participant.
MADE_PUBLIC_BY_TEXT: Mapping[MadePublicBy, str] = {
    MadePublicBy.SENDER: "the reporter",
    MadePublicBy.OUTSIDE: "someone outside the case",
    MadePublicBy.UNKNOWN: "not known",
}

#: The reporter cell of a case status that names no author.
NO_AUTHOR = "no author named"

#: Each completion event kind, in words.
COMPLETION_EVENT_TEXT: Mapping[CompletionEventKind, str] = {
    CompletionEventKind.FIX_READY: "fix ready",
    CompletionEventKind.DEPLOYED: "fix deployed",
    CompletionEventKind.VENDOR_AWARE: "vendor aware",
    CompletionEventKind.PUBLIC_AWARENESS: "public awareness",
    CompletionEventKind.EMBARGO_EXIT: "embargo exit",
    CompletionEventKind.FIX_PUBLISHED: "fix published",
    CompletionEventKind.MITIGATION_PUBLISHED: "mitigation published",
    CompletionEventKind.DETECTION_PUBLISHED: "detection published",
}

#: What the report-closure table judges, and what it leaves out.
CLOSURES_NOTE = (
    "Each close is judged against the closer's completion events, by its"
    " roles at the close: it breaks the goal when one of them comes after"
    " it.  Only the events the history holds, or that a recorded event"
    " implies (a fix implies its vendor's awareness), count, so an event"
    " that never came breaks nothing.  A published mitigation or detection"
    " is a completion event of the publisher its reference states, not"
    " of the participant that offered it, and every vendor also waits for"
    " the case's published fix.  The Case Owner's close and that of a"
    " participant who is only the case manager are not judged: theirs is"
    " the full case close, and nothing is recorded after it."
)

#: What the page says when no close is judged.
NO_CLOSURE = (
    "No judged report closure: no participant but the Case Owner or the"
    " case manager has closed its report."
)


def ratio_text(ratio: Fraction) -> str:
    """*ratio* as a decimal to two places, trailing zeros cut: ``1.2``."""
    return f"{float(ratio):.2f}".rstrip("0").rstrip(".")


def percent_text(share: Fraction) -> str:
    """*share* as a whole percentage: ``75%``."""
    return f"{round(float(share) * 100)}%"


def _answered_cell(counts: ParticipantPathCounts) -> str:
    ratio = counts.answered_ratio
    return NO_VALUE if ratio is None else percent_text(ratio)


def invite_rows(
    participants: Sequence[ParticipantPathCounts], names: Mapping[str, str]
) -> list[Row]:
    """One row per participant: its embargo Invites by how each ended, and
    its answered ratio as a percentage, ``33%``."""
    return [
        {
            "Participant": actor_label(p.participant, names),
            "Answered": p.answered,
            "Timed out": p.timed_out,
            "Timed out by the close": p.timed_out_by_close,
            "Answered ratio": _answered_cell(p),
        }
        for p in participants
    ]


def _break_text(found: CompletionBreak, names: Mapping[str, str]) -> str:
    """One completion event after a close: ``fix ready (Vendor), entry 7``."""
    whose = (
        ""
        if found.participant is None
        else f" ({actor_label(found.participant, names)})"
    )
    kind = COMPLETION_EVENT_TEXT[found.kind]
    return f"{kind}{whose}, entry {found.event.log_index}"


def closure_rows(
    closures: Sequence[CloseCompletion], names: Mapping[str, str]
) -> list[Row]:
    """One row per judged close: the closer, its roles, the close's entry,
    whether it met the goal, and each completion event that came after."""
    return [
        {
            "Participant": actor_label(c.participant, names),
            "Roles": ", ".join(c.roles) or NO_VALUE,
            "Closed at entry": c.close.log_index,
            "Goal": GOAL_BADGES[not c.breaks_goal],
            "Broken by": "; ".join(_break_text(b, names) for b in c.breaks)
            or NO_VALUE,
        }
        for c in closures
    ]


def _vendors_text(vendors: Sequence[str], names: Mapping[str, str]) -> str:
    return ", ".join(actor_label(v, names) for v in vendors)


def _duration_times(duration: EmbargoDuration) -> str:
    parts = [
        f"{label} {format_timestamp(when)}"
        for label, when in (
            ("started", duration.start),
            ("ended", duration.end),
            ("last fix ready", duration.last_fix),
        )
        if when is not None
    ]
    return f" (embargo {', '.join(parts)})" if parts else ""


def duration_line(duration: EmbargoDuration, names: Mapping[str, str]) -> str:
    """The embargo duration against the time to the last fix, in words.

    With a ratio: ``Embargo duration over the time to the last fix: 1.2``,
    with the times it is read from.  Without one, the reason.  A vendor with
    no fix is named either way.
    """
    times = _duration_times(duration)
    ratio = duration.ratio
    if ratio is not None:
        line = (
            "Embargo duration over the time to the last fix:"
            f" {ratio_text(ratio)}{times}."
        )
    else:
        assert duration.undefined is not None, "no ratio has a reason"
        reason = DURATION_UNDEFINED_TEXT[duration.undefined]
        line = f"No embargo duration ratio: {reason}{times}."
    if duration.vendors_without_fix:
        vendors = _vendors_text(duration.vendors_without_fix, names)
        line += f"  Vendors with no fix: {vendors}."
    return line


def revisions_line(revisions: int) -> str:
    """``Embargo revised 2 times``, ``1 time`` or ``not revised``."""
    if revisions == 0:
        return "Embargo not revised."
    return f"Embargo revised {revisions} time{'' if revisions == 1 else 's'}."


def default_line(replaced: bool) -> str:
    """Whether a negotiated embargo replaced the default one."""
    if replaced:
        return "A negotiated embargo replaced the default embargo."
    return "The default embargo was not replaced."


def embargo_lines(case: CasePathCounts, names: Mapping[str, str]) -> list[str]:
    """The case's embargo in words: its default, revisions and duration."""
    return [
        default_line(case.default_replaced),
        revisions_line(case.revisions),
        duration_line(case.duration, names),
    ]


def _time_to_end(reading: EmbargoOutlive) -> str:
    """The delta, with ≥ for an open reading, which is a lower bound."""
    text = duration_text(reading.delta)
    return f"≥ {text}" if reading.form is IntervalForm.OPEN else text


def _ended_cell(reading: EmbargoOutlive) -> str:
    text = OUTLIVE_FORM_TEXT[reading.form]
    end = reading.exit or reading.close
    return f"{text} (#{end.log_index})" if end is not None else text


def outlive_rows(readings: Sequence[EmbargoOutlive]) -> list[Row]:
    """One row per outlive reading, in P, X, A order: the time from the
    first report to the embargo's end, the time left at the report, the
    share used, and the goal met or not against the allowance shown."""
    return [
        {
            "Signal": EVENT_LABELS[r.signal],
            "First report": f"#{r.report.log_index}",
            "Embargo": _ended_cell(r),
            "Report to end": _time_to_end(r),
            "Time left at the report": NO_VALUE
            if r.time_left is None
            else signed_text(r.time_left),
            "Share used": NO_VALUE
            if r.share_of_time_left is None
            else percent_text(r.share_of_time_left),
            "Allowance": duration_text(r.allowance),
            "Goal": GOAL_BADGES[r.met],
            "Data gaps": ", ".join(r.gaps) or NO_VALUE,
        }
        for r in readings
    ]


def allowance_line(allowance: timedelta) -> str:
    """The allowance the outlive goal is judged against."""
    return (
        "The outlive goal is judged against an allowance of"
        f" {duration_text(allowance)}.  `VULTRON_SHADOW__OUTLIVE_ALLOWANCE`"
        " sets it; with none set it is the protocol default,"
        f" {duration_text(EMBARGO_OUTLIVE_ALLOWANCE)}."
    )


def _signals_text(breach: EmbargoBreach) -> str:
    return " and ".join(EVENT_LABELS[s] for s in breach.signals)


def breach_line(breach: EmbargoBreach) -> str:
    """One breach in words: its signals and its first report.

    The embargo is named by when it was breached, never by its opaque id
    (DRPT-03-009); one embargo has one breach, so the first report tells
    breaches apart.
    """
    return (
        f"Breach: {_signals_text(breach)} reached the embargo then in"
        f" force, first reported at #{breach.first_log_index}"
        f" ({format_timestamp(breach.first_reported_at)})."
    )


def made_public_by_text(
    observation: PublicStateObservation, names: Mapping[str, str]
) -> str:
    """Who *observation* says made the information public, as stated."""
    basis = observation.basis
    if basis is None:
        return f"{MADE_PUBLIC_BY_TEXT[MadePublicBy.UNKNOWN]} (no basis stated)"
    if basis.made_public_by is MadePublicBy.PARTICIPANT:
        assert basis.participant is not None, "a PARTICIPANT basis names one"
        return actor_label(basis.participant, names)
    who = observation.made_public_by
    assert who is not None, "a breach perspective is of P or X"
    return MADE_PUBLIC_BY_TEXT[who]


def reference_text(reference: CaseReference) -> str:
    """An evidence reference by its link, with its title when it has one."""
    href = reference.url.href
    title = reference.name or reference.url.name
    return f"{title} <{href}>" if title else href


def perspective_rows(
    breach: EmbargoBreach, names: Mapping[str, str]
) -> list[Row]:
    """One row per perspective of *breach*, in log-index order: who
    reported which signal, who they say made it public, and the summary and
    evidence they gave, as stated."""
    rows: list[Row] = []
    for p in breach.perspectives:
        basis = p.basis
        rows.append(
            {
                "#": p.log_index,
                "Signal": EVENT_LABELS[p.signal],
                "Reported by": NO_AUTHOR
                if p.reporter is None
                else actor_label(p.reporter, names),
                "Made public by, as stated": made_public_by_text(p, names),
                "Summary": basis.summary
                if basis is not None and basis.summary
                else NO_VALUE,
                "Evidence": "; ".join(
                    reference_text(r) for r in basis.evidence
                )
                if basis is not None and basis.evidence
                else NO_VALUE,
                "Committed": format_timestamp(p.committed_at),
            }
        )
    return rows


def evidence_lines(breach: EmbargoBreach) -> list[str]:
    """The breach's evidence, each link once, in the order stated."""
    return [reference_text(r) for r in breach.evidence]


__all__ = [
    "BREACHES_NOTE",
    "DURATION_UNDEFINED_TEXT",
    "GOAL_BADGES",
    "INVITES_NOTE",
    "MADE_PUBLIC_BY_TEXT",
    "NO_AUTHOR",
    "NO_BREACH",
    "NO_OUTLIVE",
    "NO_VALUE",
    "OUTLIVE_FORM_TEXT",
    "OUTLIVE_NOTE",
    "allowance_line",
    "breach_line",
    "default_line",
    "duration_line",
    "embargo_lines",
    "evidence_lines",
    "invite_rows",
    "made_public_by_text",
    "outlive_rows",
    "percent_text",
    "perspective_rows",
    "ratio_text",
    "reference_text",
    "revisions_line",
]
