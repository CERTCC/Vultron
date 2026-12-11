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

"""How case advice compares judged options goal by goal (ADR-0235).

:class:`OptionJudgment` holds one option's judgment on each goal of the
case.  Option X **beats** option Y when it ranks at least as high as Y on
every goal and higher on one (:func:`beats`, SHD-03-010); the advice puts
each option in its :class:`Group` (:func:`advise_judgments`, SHD-03-011).
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import NamedTuple

from vultron.measure.advice.goals import CompareRank, GoalJudgment
from vultron.measure.advice.invite_goals import GoalEvent, GoalKey
from vultron.measure.advice.needed import (
    Ask,
    Concern,
    Controller,
    NeededEvent,
    Viewer,
)
from vultron.measure.advice.options import Option, option_label


class OptionJudgment(NamedTuple):
    """One open option, judged on each desideratum of the case.

    Fields:
        option: The option.
        goals: Its judgment on each desideratum of the case, in
            :func:`case_desiderata` order.
        needed: For each desideratum it leaves in play, the events still
            needed, in the order of *goals*.
    """

    option: Option
    goals: tuple[GoalJudgment, ...]
    needed: tuple[NeededEvent, ...] = ()

    @property
    def gains(self) -> tuple[GoalJudgment, ...]:
        """The desiderata it meets or improves the odds of
        (:attr:`.GoalJudgment.advances`).

        A rise inside a zone shows only as its ``+`` mark.
        """
        return tuple(g for g in self.goals if g.advances)

    @property
    def gives_up(self) -> tuple[GoalJudgment, ...]:
        """The desiderata it breaks or raises the risk to
        (:attr:`.GoalJudgment.harms`).

        A fall inside a zone shows only as its ``−`` mark.
        """
        return tuple(g for g in self.goals if g.harms)

    def needed_by(
        self, concern: Concern, viewer: Viewer | None
    ) -> tuple[NeededEvent, ...]:
        """The needed events that are up to *concern*, seen by *viewer*."""
        return tuple(n for n in self.needed if n.concern(viewer) is concern)

    def asks(self, viewer: Viewer | None) -> tuple[Ask, ...]:
        """One :class:`Ask` for each event another participant controls.

        Each names the participant and the action once, with every
        goal it is needed for as its stakes, in the order the needed
        events first name it.
        """
        stakes: dict[tuple[Controller, GoalEvent], list[GoalKey]] = {}
        for needed in self.needed_by(Concern.OTHER, viewer):
            found = stakes.setdefault((needed.controller, needed.event), [])
            if needed.goal not in found:
                found.append(needed.goal)
        return tuple(
            Ask(participant, event, tuple(goals))
            for (participant, event), goals in stakes.items()
        )


def _ranks(judgment: OptionJudgment) -> dict[GoalKey, CompareRank]:
    return {g.key: c for g in judgment.goals if (c := g.compared) is not None}


def better_on(x: OptionJudgment, y: OptionJudgment) -> tuple[GoalKey, ...]:
    """The goals on which *x* ranks above *y*: desiderata of a vendor and
    Invite goals of an invitee alike.

    Only a goal ranked in both counts: an unknown or not-scored one changes
    no comparison.
    """
    ys = _ranks(y)
    return tuple(
        key for key, rank in _ranks(x).items() if key in ys and rank > ys[key]
    )


def beats(x: OptionJudgment, y: OptionJudgment) -> bool:
    """Whether *x* beats *y* (SHD-03-010).

    *x* ranks at least as high as *y* on every desideratum judged and
    higher on one.  Two options that are each higher on some desideratum
    do not beat each other: they are a trade-off.  An unknown or
    not-scored desideratum is left out.

    Raises:
        ValueError: *x* and *y* are judged on different desiderata.
    """
    if [g.key for g in x.goals] != [g.key for g in y.goals]:
        raise ValueError(
            "options judged on different desiderata do not compare"
        )
    xs, ys = _ranks(x), _ranks(y)
    shared = xs.keys() & ys.keys()
    return all(xs[k] >= ys[k] for k in shared) and any(
        xs[k] > ys[k] for k in shared
    )


def is_no_harm(judgment: OptionJudgment) -> bool:
    """Whether the option meets a desideratum of the case or improves its
    odds, and breaks none and raises the risk to none (SHD-03-011).

    A move inside a zone keeps its ``+`` or ``−`` mark but is neither gain
    nor harm, so the no-harm test reads zones, as :func:`beats` does; a
    desideratum taken as given under a premise is a gain (ADR-0240).
    """
    return bool(judgment.gains) and not judgment.gives_up


def is_neutral(judgment: OptionJudgment) -> bool:
    """Whether the option moves no desideratum to another state or zone, nor
    is taken as given to advance one (:attr:`.GoalJudgment.moves`, SHD-03-011).

    It changes nothing the advice judges; it may still change the case, and
    a ``+`` or ``−`` mark inside a zone still shows.
    """
    return not any(g.moves for g in judgment.goals)


class Group(StrEnum):
    """Where an option comes in the advice, first to last (SHD-03-011)."""

    NO_HARM = "no harm"
    TRADE_OFF = "trade-off"
    #: An option that nothing beats and that moves no desideratum to another
    #: state or zone: it changes nothing the advice judges, though it still
    #: changes the case.
    NEUTRAL = "neutral"
    BEATEN = "beaten"


GROUP_ORDER: tuple[Group, ...] = (
    Group.NO_HARM,
    Group.TRADE_OFF,
    Group.NEUTRAL,
    Group.BEATEN,
)
"""The order the advice shows the groups in."""


class BeatenBy(NamedTuple):
    """One option that beats another, and the goals where it does better."""

    option: Option
    better_on: tuple[GoalKey, ...]


class AdvisedJudgment(NamedTuple):
    """One option's place in the advice.

    Fields:
        judgment: The option and its judgment on each desideratum.
        group: No harm, trade-off or neutral among the options nothing
            beats, or beaten.
        beaten_by: Each option that beats it, with the desiderata it does
            better on; empty unless *group* is beaten.
    """

    judgment: OptionJudgment
    group: Group
    beaten_by: tuple[BeatenBy, ...] = ()

    @property
    def option(self) -> Option:
        """The option."""
        return self.judgment.option


class CaseJudgment(NamedTuple):
    """The goal-by-goal advice over one case's open options (ADR-0235).

    Fields:
        desiderata: Every goal of the case: each desideratum with its
            vendor, then each embargo Invite with its invitee, in the order
            every option's goals list them.
        viewer: The participant whose view it is, by the controllers it
            holds: its options are listed, the needed events are sorted for
            it and the asks come from it; ``None`` for the whole case.
        options: Each option's place, no-harm options first, then the
            trade-offs, then the neutral options, then the beaten ones; in
            the order the options were given inside each group.
    """

    desiderata: tuple[GoalKey, ...]
    viewer: Viewer | None
    options: tuple[AdvisedJudgment, ...]

    def of(self, option: Option) -> AdvisedJudgment:
        """*option*'s place in the advice.

        Raises:
            KeyError: *option* is not one of the judged options.
        """
        for found in self.options:
            if found.option == option:
                return found
        raise KeyError(f"{option_label(option)} is not a judged option")

    def group(self, group: Group) -> tuple[AdvisedJudgment, ...]:
        """The options of *group*, in the advice's order."""
        return tuple(a for a in self.options if a.group is group)

    def above(self, x: Option, y: Option) -> bool:
        """Whether the advice shows *x* in a group before *y*'s."""
        order = GROUP_ORDER.index
        return order(self.of(x).group) < order(self.of(y).group)

    def needed_by(
        self, option: Option, concern: Concern
    ) -> tuple[NeededEvent, ...]:
        """*option*'s needed events that are up to *concern*, seen by this
        advice's viewer (SHD-03-012).

        Raises:
            KeyError: *option* is not one of the judged options.
        """
        return self.of(option).judgment.needed_by(concern, self.viewer)

    def asks(self, option: Option) -> tuple[Ask, ...]:
        """*option*'s asks, from this advice's viewer (SHD-03-018).

        The whole case's view gives none: every participant is in it.

        Raises:
            KeyError: *option* is not one of the judged options.
        """
        return self.of(option).judgment.asks(self.viewer)


def advise_judgments(
    judgments: Sequence[OptionJudgment],
) -> tuple[AdvisedJudgment, ...]:
    """Each of *judgments* in its group, in group order (SHD-03-011)."""
    placed: list[AdvisedJudgment] = []
    for judgment in judgments:
        winners = tuple(
            BeatenBy(other.option, better_on(other, judgment))
            for other in judgments
            if other is not judgment and beats(other, judgment)
        )
        if winners:
            group = Group.BEATEN
        elif is_neutral(judgment):
            group = Group.NEUTRAL
        elif is_no_harm(judgment):
            group = Group.NO_HARM
        else:
            group = Group.TRADE_OFF
        placed.append(AdvisedJudgment(judgment, group, winners))
    return tuple(
        a for group in GROUP_ORDER for a in placed if a.group is group
    )
