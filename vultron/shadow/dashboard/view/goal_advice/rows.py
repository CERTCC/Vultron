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
    given_text,
)
from vultron.measure.advice.invite_goals import InviteGoal
from vultron.measure.baselines import Desideratum, VendorDesideratum
from vultron.shadow.dashboard.view.desiderata import DESIDERATUM_BADGES
from vultron.shadow.dashboard.view.goal_advice.naming import (
    Names,
    is_shared,
    key_code,
    key_label,
)
from vultron.shadow.dashboard.view.goal_advice.text import (
    CONCERN_LABELS,
    EVERY_VENDOR,
)
from vultron.shadow.dashboard.view.labels import Row


class ShownGoal(NamedTuple):
    """One row of an option's goals: one vendor's judgment, the vendors
    whose copies of a shared desideratum read alike, or one Invite goal of
    its invitee.

    Fields:
        goal: The judgment the row shows, the first of its copies.
        vendors: The vendors the row stands for, by number: the goal's own
            vendor, or each vendor whose copy reads as *goal* does; none
            for an Invite goal, which concerns its invitee.
        every_vendor: Whether it stands for every vendor's copy of a
            shared desideratum, all of which agree.
    """

    goal: GoalJudgment
    vendors: tuple[int, ...]
    every_vendor: bool = False


def _reading(goal: GoalJudgment, exact: bool) -> tuple[object, ...]:
    """What a row shows of *goal*: its state, zone, mark and change, and
    its exact numbers when *exact*."""
    shown = (goal.state, goal.zone, goal.mark, goal.move, goal.premise)
    return (*shown, goal.likelihood, goal.chance) if exact else shown


def shown_goals(
    goals: Sequence[GoalJudgment], exact: bool = False
) -> tuple[ShownGoal, ...]:
    """*goals* as the page lists them: a desideratum of only shared events
    in one row per reading, and best state first (SHD-03-010, SHD-03-022).

    Every vendor's copy of a shared desideratum is the same ordering of the
    same events, read on that vendor's projection of the case.  The copies
    that read alike, by what the row shows (and the exact numbers when
    *exact*), are one row for all of those vendors; a case whose vendors
    all agree has one row.  Unknown and not-scored desiderata, which have
    no rank, come last.  The order is stable inside a rank.
    """
    readings: dict[Desideratum, dict[tuple[object, ...], list[GoalJudgment]]]
    readings = {}
    for goal in goals:
        key = goal.key
        if isinstance(key, VendorDesideratum) and is_shared(key.desideratum):
            alike = readings.setdefault(key.desideratum, {})
            alike.setdefault(_reading(goal, exact), []).append(goal)
    rows: list[ShownGoal] = []
    for goal in goals:
        key = goal.key
        if isinstance(key, InviteGoal):
            rows.append(ShownGoal(goal, ()))
            continue
        shared = readings.get(key.desideratum)
        if shared is None:
            rows.append(ShownGoal(goal, (key.vendor,)))
            continue
        copies = shared[_reading(goal, exact)]
        if goal is copies[0]:
            vendors = tuple(_vendor_of(g) for g in copies)
            rows.append(
                ShownGoal(goal, vendors, every_vendor=len(shared) == 1)
            )
    return tuple(
        sorted(
            rows,
            key=lambda r: 1 if r.goal.rank is None else -int(r.goal.rank),
        )
    )


def _vendor_of(goal: GoalJudgment) -> int:
    """The vendor number of a copy of a shared desideratum."""
    assert isinstance(goal.key, VendorDesideratum), "a copy is a vendor's"
    return goal.key.vendor


def _for_text(shown: ShownGoal, names: Names) -> str:
    """Whom a row stands for: an Invite goal's invitee, every vendor, or
    the vendors it names."""
    if isinstance(shown.goal.key, InviteGoal):
        return names.whom(shown.goal.key)
    if shown.every_vendor:
        return EVERY_VENDOR
    return names.vendors(shown.vendors)


def change_text(goal: GoalJudgment) -> str:
    """What the option does to *goal*: its move, and the premise under which
    it is taken as given to advance it, in full words (ADR-0240)."""
    moved = "" if goal.move is None else goal.move.value
    if goal.premise is None:
        return moved
    given = given_text(goal.premise)
    return given if not moved else f"{moved}; {given}"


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
    for shown in shown_goals(judgment.goals, exact):
        goal = shown.goal
        # The state leads: the rows are sorted by it, and the Desiderata
        # table already leads with "Desideratum".
        row: Row = {
            "State": DESIDERATUM_BADGES[goal.state],
            "Desideratum": key_label(goal.key),
            "For": _for_text(shown, names),
            "Vendors": len(shown.vendors),
            "Events": key_code(goal.key),
            "Zone": "" if goal.zone is None else goal.zone.value,
            "Mark": "" if goal.mark is None else goal.mark.value,
            "Change": change_text(goal),
        }
        if exact:
            row["Likelihood"] = fraction_text(goal.likelihood)
            row["Chance value"] = fraction_text(goal.chance)
        rows.append(row)
    return rows


def _needed_key(needed: NeededEvent) -> tuple[object, ...]:
    goal = needed.goal
    who = (
        goal.desideratum
        if isinstance(goal, VendorDesideratum) and is_shared(goal.desideratum)
        else goal
    )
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
