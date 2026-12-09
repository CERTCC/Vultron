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


"""The rows of one option: its desiderata, what has to go right, and the
asks (SHD-03-010, SHD-03-012, SHD-03-018, SHD-03-022, SHD-03-023).

Nothing here judges, orders or scores an option: the rows keep the
advice's order.
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction
from typing import NamedTuple

from vultron.measure.advice import (
    CaseJudgment,
    Concern,
    GoalJudgment,
    NeededEvent,
    OptionJudgment,
)
from vultron.measure.baselines import Desideratum
from vultron.shadow.dashboard.view.desiderata import DESIDERATUM_BADGES
from vultron.shadow.dashboard.view.goal_advice.naming import (
    Names,
    goal_code,
    goal_label,
    is_shared,
)
from vultron.shadow.dashboard.view.goal_advice.text import (
    CONCERN_LABELS,
    EVERY_VENDOR,
)
from vultron.shadow.dashboard.view.labels import Row


class ShownGoal(NamedTuple):
    """One row of an option's desiderata: one vendor's judgment, or a shared
    desideratum's once for every vendor.

    Fields:
        goal: The judgment the row shows.
        every_vendor: Whether it stands for every vendor's copy of a
            shared desideratum, all of which agree.
    """

    goal: GoalJudgment
    every_vendor: bool = False


def _reading(goal: GoalJudgment) -> tuple[object, ...]:
    return (goal.state, goal.before, goal.likelihood, goal.chance)


def shown_goals(goals: Sequence[GoalJudgment]) -> tuple[ShownGoal, ...]:
    """*goals* as the page lists them: a desideratum of only shared events
    once, when every vendor's copy of it reads alike, and best state first
    (SHD-03-010, SHD-03-022).

    Every vendor's copy of a shared desideratum is the same ordering of the
    same events, read on that vendor's projection of the case.  The copies
    that read alike are one row; copies that differ keep a row each, so no
    vendor's reading is hidden.  Unknown and not-scored desiderata, which
    have no rank, come last.  The order is stable inside a rank.
    """
    copies: dict[Desideratum, list[GoalJudgment]] = {}
    for goal in goals:
        if is_shared(goal.key.desideratum):
            copies.setdefault(goal.key.desideratum, []).append(goal)
    rows: list[ShownGoal] = []
    for goal in goals:
        shared = copies.get(goal.key.desideratum)
        if shared is None:
            rows.append(ShownGoal(goal))
        elif len({_reading(g) for g in shared}) == 1:
            if goal is shared[0]:
                rows.append(ShownGoal(goal, every_vendor=True))
        else:
            rows.append(ShownGoal(goal))
    return tuple(
        sorted(
            rows,
            key=lambda r: 1 if r.goal.rank is None else -int(r.goal.rank),
        )
    )


def fraction_text(value: Fraction | None) -> str:
    """*value* as an exact fraction, ``1/3``; empty for none."""
    return "" if value is None else str(value)


def goal_rows(
    judgment: OptionJudgment, names: Names, exact: bool = False
) -> list[Row]:
    """One row per desideratum of *judgment*, as :func:`shown_goals` lists
    them: its state, its zone and mark when in play, and what the option
    does to it.  *exact* adds each in-play desideratum's likelihood and
    chance value as fractions (SHD-03-023)."""
    rows: list[Row] = []
    for shown in shown_goals(judgment.goals):
        goal = shown.goal
        # The state leads: the rows are sorted by it, and the Desiderata
        # table already leads with "Desideratum".
        row: Row = {
            "State": DESIDERATUM_BADGES[goal.state],
            "Desideratum": goal_label(goal.key.desideratum),
            "For": EVERY_VENDOR
            if shown.every_vendor
            else names.vendor(goal.key.vendor),
            "Events": goal_code(goal.key.desideratum),
            "Zone": "" if goal.zone is None else goal.zone.value,
            "Mark": "" if goal.mark is None else goal.mark.value,
            "Change": "" if goal.move is None else goal.move.value,
        }
        if exact:
            row["Likelihood"] = fraction_text(goal.likelihood)
            row["Chance value"] = fraction_text(goal.chance)
        rows.append(row)
    return rows


def _needed_key(needed: NeededEvent) -> tuple[object, ...]:
    goal = needed.goal
    who = goal.desideratum if is_shared(goal.desideratum) else goal
    return (who, needed.event, needed.ahead_of)


def needed_rows(
    judgment: OptionJudgment, viewer: CaseJudgment, names: Names
) -> list[Row]:
    """What has to go right after *judgment*'s option: one row per event an
    in-play desideratum still needs, by who must act (SHD-03-012).

    The whole case's view sorts the rows by who must act, nobody last; a
    participant's view sorts them by whom they are up to: this participant,
    another participant, then nobody.  A shared desideratum's needs are
    listed once.
    """
    seen: set[tuple[object, ...]] = set()
    found: list[NeededEvent] = []
    for needed in judgment.needed:
        key = _needed_key(needed)
        if key not in seen:
            seen.add(key)
            found.append(needed)
    whole = viewer.viewer is None
    order = list(Concern)

    def rank(needed: NeededEvent) -> tuple[int, str]:
        concern = needed.concern(viewer.viewer)
        if whole:
            return (
                concern is Concern.NOBODY,
                names.controller(needed.controller),
            )
        return (order.index(concern), "")

    rows: list[Row] = []
    for needed in sorted(found, key=rank):
        row: Row = {
            "Who must act": names.controller(needed.controller),
            "Needed": names.event(needed.event),
            "Before": names.event(needed.ahead_of),
            "For": names.goals_text((needed.goal,)),
        }
        if not whole:
            row["Up to"] = CONCERN_LABELS[needed.concern(viewer.viewer)]
        rows.append(row)
    return rows


def ask_lines(
    judgment: OptionJudgment, viewer: CaseJudgment, names: Names
) -> list[str]:
    """One "ask that participant to take that action" entry per action
    another participant controls, with its stakes and no score
    (SHD-03-018); none in the whole case's view."""
    return [
        f"Ask {names.controller(ask.participant)} to take that action:"
        f" {names.event(ask.event)}.  At stake: {names.goals_text(ask.stakes)}."
        for ask in judgment.asks(viewer.viewer)
    ]


__all__ = [
    "ShownGoal",
    "ask_lines",
    "fraction_text",
    "goal_rows",
    "needed_rows",
    "shown_goals",
]
