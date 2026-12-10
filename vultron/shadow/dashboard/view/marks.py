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

"""The case narrative's hindsight marks, as plain rows (#6672).

Each narrative row
(:func:`~vultron.shadow.dashboard.view.narrative.narrative_rows`)
gains its line's hindsight mark beside its log index, as an icon whose shape
reads without colour, and a note naming the option the mark graded and what it
adds.  A best, good or sub-optimal mark also takes the shade its layer has on
its band's legend in the advice it was graded by (:func:`mark_shades`).  A
line whose option has a band also says, goal by goal, whether an option open
before it beat its step, what the step gained and lost, and what a trade
traded for what (:func:`goals_note`, ADR-0235).  No Streamlit call is made
here; the page lays the rows out.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice import BAND_COLOUR_MAPS
from vultron.measure.advice.case import AllowedOption
from vultron.measure.advice.hindsight import (
    BeatingOption,
    GoalChange,
    HindsightMark,
    NarrativeMark,
    StepGoals,
    owns_state,
)
from vultron.measure.history import NarrativeLine
from vultron.shadow.dashboard.view.bands import option_label
from vultron.shadow.dashboard.view.desiderata import ordering_label
from vultron.shadow.dashboard.view.labels import Row, actor_label
from vultron.shadow.dashboard.view.narrative import narrative_rows
from vultron.shadow.dashboard.view.shades import Shade, band_legend_shades

#: Each hindsight mark's icon.  No two share a shape, so a mark reads
#: without its shade, and every line has one (#6888).
HINDSIGHT_ICONS: Mapping[HindsightMark, str] = {
    HindsightMark.BEST: "⭐",
    HindsightMark.GOOD: "👍",
    HindsightMark.SUB_OPTIMAL: "⚠️",
    HindsightMark.NEUTRAL: "➖",
    HindsightMark.BAD: "👎",
    HindsightMark.CHANCE: "🎲",
    HindsightMark.NOT_GRADED: "🔘",
}

#: The narrative column holding each line's hindsight mark.
HINDSIGHT_COLUMN = "Hindsight"

#: The narrative column saying which option a mark graded, and what it adds.
HINDSIGHT_NOTE_COLUMN = "Hindsight note"

#: The narrative column saying, goal by goal, whether an open option beat a
#: line's step, what the step gained and lost, and what a trade traded.
GOALS_COLUMN = "Hindsight goals"


def mark_label(mark: NarrativeMark) -> str:
    """*mark*'s icon and name: ``⭐ best``."""
    return f"{HINDSIGHT_ICONS[mark.mark]} {mark.mark}"


def mark_note(mark: NarrativeMark, names: Mapping[str, str]) -> str:
    """The option *mark* graded, by machine and trigger, with the participant
    whose state it changes, then what the mark adds, such as that a harm-free
    option did as well, or why the line grades nothing.

    A public-state or embargo option names no participant: it changes the
    case's state, the same step whoever made it.
    """
    parts: list[str] = []
    if mark.option is not None:
        parts.append(_option_text(mark.option, names))
    if mark.note is not None:
        parts.append(mark.note)
    return ": ".join(parts)


def _option_text(option: AllowedOption, names: Mapping[str, str]) -> str:
    """*option* by machine and trigger, with the participant whose state it
    changes: ``CS Fix ready (Vendor)``."""
    machine, label = option_label(option)
    text = f"{machine} {label}"
    if owns_state(option):
        text += f" ({actor_label(option.participant, names)})"
    return text


def _state_text(state: str, zone: str | None) -> str:
    return state if zone is None else f"{state}, {zone}"


def goal_text(change: GoalChange, names: Mapping[str, str]) -> str:
    """The desideratum *change* is about, and its vendor, in words: ``Fix
    Ready before Public Awareness for Vendor``."""
    return (
        f"{ordering_label(change.first, change.second)} for"
        f" {actor_label(change.vendor, names)}"
    )


def goal_change_text(change: GoalChange, names: Mapping[str, str]) -> str:
    """One desideratum's state change, in words, led by its move when it
    has one: ``Fix Ready before Public Awareness for Vendor (meets: in play
    → met)``.  An in-play desideratum adds its move mark: ``(improves odds:
    in play, toss-up → in play, likely, +)``; a move inside a zone shows
    only as its mark: ``(in play, toss-up → in play, toss-up, +)``."""
    moved = (
        f"{_state_text(change.before, change.before_zone)} →"
        f" {_state_text(change.after, change.after_zone)}"
    )
    if change.mark is not None:
        moved += f", {change.mark}"
    if change.move is not None:
        moved = f"{change.move}: {moved}"
    return f"{goal_text(change, names)} ({moved})"


def trade_text(goals: StepGoals, names: Mapping[str, str]) -> str:
    """What a trade traded for what: ``a trade: traded Public Awareness
    before Exploit Public for Vendor for Fix Ready before Public Awareness
    for Vendor``.  Empty for a step that is not a trade
    (:attr:`~vultron.measure.advice.hindsight.StepGoals.trade`)."""
    if not goals.trade:
        return ""

    def named(changes: Sequence[GoalChange]) -> str:
        return "; ".join(goal_text(c, names) for c in changes)

    return f"a trade: traded {named(goals.lost)} for {named(goals.gained)}"


def _beating_text(beating: BeatingOption, names: Mapping[str, str]) -> str:
    """An option that beat the step, and its own state change on each
    desideratum on which it does better."""
    option = (
        beating.event
        if beating.option is None
        else _option_text(beating.option, names)
    )
    better = "; ".join(goal_change_text(c, names) for c in beating.better_on)
    return f"{option}, better on {better}"


def goals_note(mark: NarrativeMark, names: Mapping[str, str]) -> str:
    """*mark*'s goal-by-goal grade, in words: not beaten, or beaten by each
    option that beat it and where; then what the step gained and lost, each
    with its state change; then, for a trade, what it traded for what
    (:func:`trade_text`).  Empty for a line with no such grade: chance, not
    graded, or a line whose option has no band."""
    goals = mark.goals
    if goals is None:
        return ""
    verdict = str(goals.verdict)
    if goals.beaten_by:
        verdict += " by " + " | ".join(
            _beating_text(b, names) for b in goals.beaten_by
        )
    parts = [verdict]
    for heading, changes in (
        ("gained", goals.gained),
        ("lost", goals.lost),
    ):
        listed = "; ".join(goal_change_text(c, names) for c in changes)
        parts.append(f"{heading}: {listed or 'nothing'}")
    traded = trade_text(goals, names)
    if traded:
        parts.append(traded)
    return ". ".join(parts)


def mark_shades(marks: Sequence[NarrativeMark]) -> tuple[Shade | None, ...]:
    """Each mark's shade, in mark order: for a best, good or sub-optimal
    mark, the shade its layer has on its band's legend in the advice it was
    graded by (:func:`~vultron.shadow.dashboard.view.band_legend_shades`);
    ``None`` for every other mark, which no band shades."""
    shades: list[Shade | None] = []
    for mark in marks:
        if (
            mark.band is None
            or mark.layer is None
            or mark.deepest_layer is None
        ):
            shades.append(None)
            continue
        legend = band_legend_shades(
            BAND_COLOUR_MAPS[mark.band], mark.deepest_layer
        )
        shades.append(legend[mark.layer - 1])
    return tuple(shades)


def marked_narrative_rows(
    lines: Sequence[NarrativeLine],
    names: Mapping[str, str],
    marks: Sequence[NarrativeMark],
    unobservable: frozenset[CSEvent] = frozenset(),
) -> list[Row]:
    """:func:`~vultron.shadow.dashboard.view.narrative_rows`, each row with
    its line's hindsight mark beside its log index, and the mark's
    goal-by-goal grade and its note as its last columns.

    Raises:
        ValueError: *marks* are not one per line, in the lines' order.
    """
    if [m.log_index for m in marks] != [line.log_index for line in lines]:
        raise ValueError("the marks are not one per narrative line, in order")
    rows: list[Row] = []
    for row, mark in zip(
        narrative_rows(lines, names, unobservable), marks, strict=True
    ):
        log_index, *rest = row.items()
        rows.append(
            {
                log_index[0]: log_index[1],
                HINDSIGHT_COLUMN: mark_label(mark),
                **dict(rest),
                GOALS_COLUMN: goals_note(mark, names),
                HINDSIGHT_NOTE_COLUMN: mark_note(mark, names),
            }
        )
    return rows


__all__ = [
    "GOALS_COLUMN",
    "HINDSIGHT_COLUMN",
    "HINDSIGHT_ICONS",
    "HINDSIGHT_NOTE_COLUMN",
    "goal_change_text",
    "goal_text",
    "goals_note",
    "mark_label",
    "mark_note",
    "mark_shades",
    "marked_narrative_rows",
    "trade_text",
]
