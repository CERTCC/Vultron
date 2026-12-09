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


"""The goal-by-goal case advice as the page lays it out (ADR-0235).

One picker sets whose options are listed: the whole case's, or one
participant's (SHD-03-020).  Every view judges the options on the whole
case's desiderata.  The options come in the advice's groups: no harm,
trade-offs, neutral, then beaten, each beaten option naming what beats it
and on which desiderata (SHD-03-011).  Each option lists each desideratum's
state, with a zone and a mark for one in play, best state first
(SHD-03-010); and what has to go right, by who must act, with an "ask that
participant to take that action" entry in a participant's view
(SHD-03-012, SHD-03-018).

Each controller of the joint model is named by the participants that hold
it (SHD-03-021), and a desideratum of only shared events is shown once
(SHD-03-022).  Exact likelihoods are shown only on request (SHD-03-023).
Nothing here judges, orders or scores an option: the rows keep the
advice's order.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from fractions import Fraction
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict

from vultron.measure.advice import (
    GROUP_ORDER,
    AdvisedJudgment,
    CaseGoals,
    CaseJudgment,
    Concern,
    Controller,
    GoalJudgment,
    Group,
    NeededEvent,
    OptionJudgment,
    controller,
)
from vultron.measure.advice.judgment import Option
from vultron.measure.baselines import Desideratum, Event, VendorDesideratum
from vultron.shadow.dashboard.view.desiderata import (
    DESIDERATUM_BADGES,
    DESIDERATUM_EVENT_LABELS,
    ordering_code,
    ordering_label,
)
from vultron.shadow.dashboard.view.labels import Row, actor_label

#: The picker's label.
WHOSE_OPTIONS = "Whose options"

#: The picker's choice for the whole case.
WHOLE_CASE = "The whole case"

#: The check box that shows the exact likelihoods.
EXACT_LIKELIHOODS = "Show exact likelihoods"

#: What the section says of every view (SHD-03-007, SHD-03-019).
GOALS_NOTE = (
    "Each option is judged on the whole case's desiderata, whoever's"
    " options are shown.  The whole case lists every open option; a"
    " participant lists only its own."
)

#: Who a desideratum of only shared events is for.
EVERY_VENDOR = "every vendor"

#: Who must act for an event that no participant chooses.
NOBODY_LABEL = "nobody (chance)"

#: Each group's heading.
GROUP_TITLES: Mapping[Group, str] = {
    Group.NO_HARM: "No harm",
    Group.TRADE_OFF: "Trade-offs",
    Group.NEUTRAL: "Neutral",
    Group.BEATEN: "Beaten",
}

#: What each group means, under its heading.
GROUP_NOTES: Mapping[Group, str] = {
    Group.NO_HARM: (
        "Meets or raises a desideratum, breaks none and drops none to a"
        " lower zone."
    ),
    Group.TRADE_OFF: "Gains on some desiderata and gives up others.",
    Group.NEUTRAL: (
        "Leaves every desideratum in its state and zone, though it still"
        " changes the case."
    ),
    Group.BEATEN: "Another open option does at least as well on every desideratum.",
}

#: What each group says when it holds no option.
GROUP_EMPTY: Mapping[Group, str] = {
    Group.NO_HARM: "No open option takes nothing away.",
    Group.TRADE_OFF: "No open option trades one desideratum for another.",
    Group.NEUTRAL: "No open option leaves every desideratum where it is.",
    Group.BEATEN: "No open option is beaten.",
}

#: What a participant's view with no option says.
NO_OPTIONS = "No open option is this participant's to take."

#: What the whole case's view says with no open option.
NO_CASE_OPTIONS = "The case has no open option."

#: What the "What has to go right" table says when nothing is needed.
NOTHING_NEEDED = "Nothing: the option leaves no desideratum in play."

#: What a view says of who controls a needed event.
CONCERN_LABELS: Mapping[Concern, str] = {
    Concern.IN_VIEW: "this participant",
    Concern.OTHER: "another participant",
    Concern.NOBODY: "nobody",
}


def is_shared(desideratum: Desideratum) -> bool:
    """Whether *desideratum* orders and scopes only shared events, such as
    public awareness before an exploit: it concerns every vendor."""
    query = desideratum.query
    events = [e for o in query.orderings for e in (o.before, o.after)]
    return all(e.vendor is None for e in (*events, *query.given))


def goal_label(desideratum: Desideratum) -> str:
    """*desideratum* in words: ``Fix Ready before Public Awareness``."""
    (ordering,) = desideratum.query.orderings
    return ordering_label(ordering.before.kind, ordering.after.kind)


def goal_code(desideratum: Desideratum) -> str:
    """*desideratum* in event letters: ``F ≺ P``."""
    (ordering,) = desideratum.query.orderings
    return ordering_code(ordering.before.kind, ordering.after.kind)


class Names(NamedTuple):
    """How the page names the case's participants and controllers.

    Fields:
        goals: The case's judgments and who holds each controller.
        names: Each actor's display name, by actor id.
    """

    goals: CaseGoals
    names: Mapping[str, str]

    def participant(self, participant: str) -> str:
        """*participant* by its display name."""
        return actor_label(participant, self.names)

    def controller(self, held: Controller) -> str:
        """*held* by the participants that hold it (SHD-03-021): ``Vendor``,
        or ``Owner or Manager``; nobody as :data:`NOBODY_LABEL`, and a
        controller no participant holds by its role, ``coordinator``."""
        if not held.is_participant:
            return NOBODY_LABEL
        holders = self.goals.holders(held)
        if not holders:
            return str(held)
        return " or ".join(self.participant(p) for p in holders)

    def vendor(self, number: int) -> str:
        """Vendor *number* by the participant that is it."""
        return self.participant(self.goals.vendors[number - 1])

    def event(self, event: Event) -> str:
        """*event* in words, with its vendor: ``Fix Ready (Vendor)``."""
        label = DESIDERATUM_EVENT_LABELS[event.kind]
        if event.vendor is None:
            return label
        return f"{label} ({self.vendor(event.vendor)})"

    def option(self, option: Option) -> str:
        """*option* by who takes it and what it is: ``Vendor: Fix Ready``.

        The event's vendor is named too when another participant takes it,
        as a notice to a vendor is the coordinator's:
        ``Owner: Vendor Awareness (Vendor)``.
        """
        event = option.event
        who = self.controller(controller(event))
        what = DESIDERATUM_EVENT_LABELS[event.kind]
        if event.vendor is not None and self.vendor(event.vendor) != who:
            what = self.event(event)
        return f"{who}: {what}"

    def whom(self, key: VendorDesideratum) -> str:
        """Whom *key* is for: its vendor, or :data:`EVERY_VENDOR` for a
        desideratum of only shared events."""
        if is_shared(key.desideratum):
            return EVERY_VENDOR
        return self.vendor(key.vendor)

    def goals_text(self, keys: Sequence[VendorDesideratum]) -> str:
        """*keys* in words, each with whom it is for, a shared desideratum
        once: ``Fix Ready before Public Awareness (Vendor)``."""
        seen: list[str] = []
        for key in keys:
            text = f"{goal_label(key.desideratum)} ({self.whom(key)})"
            if text not in seen:
                seen.append(text)
        return "; ".join(seen)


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


class GoalOptionView(BaseModel):
    """One open option, as the page lays it out.

    Fields:
        label: Who takes the option, and what it is.
        summary: How many desiderata it gains and gives up, a shared one
            once.
        beaten_by: For a beaten option, each option that beats it and on
            which desiderata.
        gives_up: The desiderata it breaks or lowers, in words; empty when
            none.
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
        gives_up=names.goals_text([g.key for g in judgment.gives_up]),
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
    "CONCERN_LABELS",
    "EVERY_VENDOR",
    "EXACT_LIKELIHOODS",
    "GOALS_NOTE",
    "GROUP_EMPTY",
    "GROUP_NOTES",
    "GROUP_TITLES",
    "NOBODY_LABEL",
    "NOTHING_NEEDED",
    "NO_CASE_OPTIONS",
    "NO_OPTIONS",
    "WHOLE_CASE",
    "WHOSE_OPTIONS",
    "GoalGroupView",
    "GoalOptionView",
    "Names",
    "ShownGoal",
    "ask_lines",
    "fraction_text",
    "goal_code",
    "goal_group_views",
    "goal_label",
    "goal_rows",
    "is_shared",
    "needed_rows",
    "no_options_text",
    "shown_goals",
    "whose_choices",
    "whose_label",
]
