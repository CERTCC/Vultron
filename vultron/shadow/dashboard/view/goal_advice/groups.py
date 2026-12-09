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


"""The advice's groups and options in one view, picked by whose options
are listed (SHD-03-011, SHD-03-020)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict

from vultron.measure.advice import (
    GROUP_ORDER,
    AdvisedJudgment,
    CaseGoals,
    CaseJudgment,
    GoalJudgment,
    Group,
    OptionJudgment,
)
from vultron.shadow.dashboard.view.goal_advice.naming import Names
from vultron.shadow.dashboard.view.goal_advice.rows import (
    ask_lines,
    goal_rows,
    needed_rows,
)
from vultron.shadow.dashboard.view.goal_advice.text import (
    GIVE_UP_LEADS,
    GROUP_EMPTY,
    GROUP_NOTES,
    GROUP_TITLES,
    NO_CASE_OPTIONS,
    NO_OPTIONS,
    WHOLE_CASE,
)
from vultron.shadow.dashboard.view.labels import Row, actor_label


class GoalOptionView(BaseModel):
    """One open option, as the page lays it out.

    Fields:
        label: Who takes the option, and what it is.
        summary: How many desiderata it gains and gives up, a shared one
            once.
        beaten_by: For a beaten option, each option that beats it and on
            which desiderata.
        gives_up: The desiderata it breaks, then those it raises the risk
            to, each list led by its move: ``breaks Fix Ready before Public
            Awareness (Vendor); raises risk to ...``; empty when none.
        goals: One row per desideratum (:func:`goal_rows`).
        needed: What has to go right (:func:`needed_rows`).
        asks: The ask entries (:func:`ask_lines`).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str
    summary: str
    beaten_by: tuple[str, ...] = ()
    gives_up: str = ""
    goals: tuple[Row, ...]
    needed: tuple[Row, ...] = ()
    asks: tuple[str, ...] = ()


class GoalGroupView(BaseModel):
    """One group of the advice, as the page lays it out.

    Fields:
        group: The group.
        title: Its heading.
        note: What the group means.
        empty: What it says when it holds no option.
        options: Its options, in the advice's order.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    group: Group
    title: str
    note: str
    empty: str
    options: tuple[GoalOptionView, ...] = ()


def _count(goals: Sequence[GoalJudgment], names: Names) -> int:
    return len({names.goals_text((g.key,)) for g in goals})


def _gives_up_text(judgment: OptionJudgment, names: Names) -> str:
    """What *judgment*'s option gives up, in words: the desiderata it breaks,
    then those it raises the risk to, each list led by its move; empty when
    it gives up none.  A fall inside a zone shows only as its mark."""
    parts: list[str] = []
    for move, lead in GIVE_UP_LEADS.items():
        keys = [g.key for g in judgment.gives_up if g.move is move]
        if keys:
            parts.append(f"{lead} {names.goals_text(keys)}")
    return "; ".join(parts)


def _option_view(
    advised: AdvisedJudgment,
    viewer: CaseJudgment,
    names: Names,
    exact: bool,
) -> GoalOptionView:
    judgment = advised.judgment
    gains = _count(judgment.gains, names)
    losses = _count(judgment.gives_up, names)
    return GoalOptionView(
        label=names.option(advised.option),
        summary=f"gains {gains}, gives up {losses}",
        beaten_by=tuple(
            f"Beaten by {names.option(b.option)} on"
            f" {names.goals_text(b.better_on)}."
            for b in advised.beaten_by
        ),
        gives_up=_gives_up_text(judgment, names),
        goals=tuple(goal_rows(judgment, names, exact)),
        needed=tuple(needed_rows(judgment, viewer, names)),
        asks=tuple(ask_lines(judgment, viewer, names)),
    )


def whose_choices(goals: CaseGoals) -> tuple[str | None, ...]:
    """The picker's choices: the whole case, ``None``, then every
    participant of the case (SHD-03-020)."""
    return (None, *goals.seats)


def whose_label(choice: str | None, names: Mapping[str, str]) -> str:
    """The picker's words for *choice*."""
    return WHOLE_CASE if choice is None else actor_label(choice, names)


def no_options_text(choice: str | None) -> str:
    """What the view of *choice* says when it lists no option."""
    return NO_CASE_OPTIONS if choice is None else NO_OPTIONS


def goal_group_views(
    goals: CaseGoals,
    participant: str | None,
    names: Mapping[str, str],
    exact: bool = False,
) -> list[GoalGroupView]:
    """The advice in *participant*'s view, or the whole case's for ``None``,
    group by group in the advice's order (SHD-03-011, SHD-03-020).

    Raises:
        KeyError: *participant* is not a participant of the case.
    """
    viewer = goals.view(participant)
    named = Names(goals, names)
    return [
        GoalGroupView(
            group=group,
            title=GROUP_TITLES[group],
            note=GROUP_NOTES[group],
            empty=GROUP_EMPTY[group],
            options=tuple(
                _option_view(a, viewer, named, exact)
                for a in viewer.group(group)
            ),
        )
        for group in GROUP_ORDER
    ]


__all__ = [
    "GoalGroupView",
    "GoalOptionView",
    "goal_group_views",
    "no_options_text",
    "whose_choices",
    "whose_label",
]
