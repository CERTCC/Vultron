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

"""Case advice that judges each open option goal by goal (ADR-0235).

:func:`judge_options` reads, for each open option and each desideratum of
the case, the :class:`~vultron.measure.advice.goals.GoalJudgment` after it,
and compares the options desideratum by desideratum.  Every view judges the
whole case's desiderata; a view picks only whose options are listed:

* option X **beats** option Y when it ranks at least as high as Y on every
  desideratum of the case and higher on one (:func:`beats`, SHD-03-010);
* a **no-harm** option meets at least one desideratum of the case or
  improves its odds, a move to a higher zone, and breaks none and raises
  the risk to none, a move to a lower zone (:func:`is_no_harm`,
  SHD-03-011);
* the advice shows the options that no option beats first, no-harm
  options before trade-offs and trade-offs before neutral options, which
  change nothing the advice judges, and names for each beaten option the options
  that beat it and the desiderata on which they do better
  (:attr:`CaseJudgment.options`, SHD-03-011).

Each option also says what has to go right
(:class:`~vultron.measure.advice.needed.NeededEvent`, SHD-03-012): for each
desideratum it leaves in play, the event still needed, with who controls it
(:mod:`.needed`), and an :class:`~vultron.measure.advice.needed.Ask` for each
one another participant controls.  An ask carries its stakes and no score.

An option is a step of the joint model or a participant's answer to its
own embargo Invite (:class:`~vultron.measure.standing.PECOption`,
SHD-03-026).  An answer moves no joint state: it is judged by the readings
of the answer walk, which holds the Case Owner's row for a proposal and
refuses the embargo's start while that row is declined
(:mod:`vultron.measure.baselines.answers`, SHD-03-027).

It reads the joint walk itself, and writes nothing (CEH-01-002).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from enum import StrEnum
from typing import NamedTuple

from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.measure.advice.goals import GoalJudgment, judge_goal
from vultron.measure.advice.needed import (
    Ask,
    Concern,
    Controller,
    NeededEvent,
    Viewer,
    holds,
    needed_events,
    option_controller,
)
from vultron.measure.advice.options import (
    Option,
    joint_options,
    open_options,
    option_label,
    owner_row,
)
from vultron.measure.baselines import (
    Event,
    VendorDesideratum,
    desiderata_readings,
    ordered_cs_events,
    scope_desiderata,
)
from vultron.measure.baselines.answers import follow
from vultron.measure.baselines.values import CasePrefix
from vultron.measure.standing.consent import CaseConsent
from vultron.measure.standing.options import PECOption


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
        desideratum it is needed for as its stakes, in the order the
        needed events first name it.
        """
        stakes: dict[tuple[Controller, Event], list[VendorDesideratum]] = {}
        for needed in self.needed_by(Concern.OTHER, viewer):
            found = stakes.setdefault((needed.controller, needed.event), [])
            if needed.goal not in found:
                found.append(needed.goal)
        return tuple(
            Ask(participant, event, tuple(goals))
            for (participant, event), goals in stakes.items()
        )


def _ranks(judgment: OptionJudgment) -> dict[VendorDesideratum, int]:
    return {g.key: g.rank for g in judgment.goals if g.rank is not None}


def better_on(
    x: OptionJudgment, y: OptionJudgment
) -> tuple[VendorDesideratum, ...]:
    """The desiderata on which *x* ranks above *y*.

    Only a desideratum ranked in both counts: an unknown or not-scored one
    changes no comparison.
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
    nor harm, so the no-harm test reads zones, as :func:`beats` does.
    """
    return bool(judgment.gains) and not judgment.gives_up


def is_neutral(judgment: OptionJudgment) -> bool:
    """Whether the option moves no desideratum of the case to another state
    or zone (:attr:`.GoalJudgment.moves`, SHD-03-011).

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
    """One option that beats another, and where it does better."""

    option: Option
    better_on: tuple[VendorDesideratum, ...]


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
        desiderata: Every desideratum of the case, each with its vendor, in
            the order every option's goals list them.
        viewer: The participant whose view it is, by the controllers it
            holds: its options are listed, the needed events are sorted for
            it and the asks come from it; ``None`` for the whole case.
        options: Each option's place, no-harm options first, then the
            trade-offs, then the neutral options, then the beaten ones; in
            the order the options were given inside each group.
    """

    desiderata: tuple[VendorDesideratum, ...]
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


def case_desiderata(vendor_count: int) -> tuple[VendorDesideratum, ...]:
    """Every desideratum the case is judged on: each scope desideratum of
    each vendor, vendor 1 first
    (:func:`~vultron.measure.baselines.scope_desiderata`).

    Every view judges the whole case's desiderata; a view picks only whose
    options are listed.

    Raises:
        ValueError: *vendor_count* is less than one.
    """
    if vendor_count < 1:
        raise ValueError(
            f"a case needs at least one vendor, not {vendor_count}"
        )
    return tuple(
        VendorDesideratum(d, number)
        for number in range(1, vendor_count + 1)
        for d in scope_desiderata()
    )


def _after(
    prefix: CasePrefix, option: Option, consent: CaseConsent | None
) -> tuple[CasePrefix, EmbargoConsentState | None]:
    """Where *option* takes the case from *prefix*: its point in the joint
    model, and the Case Owner's row the chance model then holds.

    A consent answer adds no joint event: it changes only that row, when it
    is the Case Owner's answer to the proposal (:mod:`.options`).

    Raises:
        ValueError: *option* is not open from *prefix* with *consent*.
    """
    row = owner_row(prefix, consent)
    if isinstance(option, PECOption):
        if consent is None or option not in consent.answers():
            raise ValueError(
                f"{option_label(option)} is not an open answer here"
            )
        return prefix, owner_row(prefix, consent.after(option))
    if option not in joint_options(prefix, row):
        raise ValueError(
            f"{option_label(option)} is not a step from the case's state"
        )
    return prefix.then(option), follow(row, option.state).owner


def judge_option(
    prefix: CasePrefix,
    option: Option,
    desiderata: Sequence[VendorDesideratum],
    unobservable: frozenset[CSEvent] = frozenset(),
    consent: CaseConsent | None = None,
) -> OptionJudgment:
    """*option*, judged on each of *desiderata* (SHD-03-007).

    Each state is the classifier's at *prefix* extended by *option*.  With
    *consent*, the chance model holds the Case Owner's open or declined row
    for a proposal (:func:`~.options.owner_row`), before the option and
    after it, and a participant's answer to its Invite is an option; an
    answer that is not the Case Owner's to the proposal leaves every
    desideratum as it was.

    Raises:
        ValueError: *option* is not open from ``prefix.state``, or
            *desiderata* names a vendor the case does not hold.
    """
    after, after_row = _after(prefix, option, consent)
    before_readings = desiderata_readings(prefix, owner_row(prefix, consent))
    after_readings = desiderata_readings(after, after_row)
    goals = []
    needed: list[NeededEvent] = []
    for key in desiderata:
        if key not in before_readings:
            raise ValueError(
                f"vendor {key.vendor} is not a vendor of the case"
            )
        goal = judge_goal(
            key,
            before_readings[key],
            after_readings[key],
            unknown=bool(ordered_cs_events(key.desideratum) & unobservable),
        )
        goals.append(goal)
        if goal.zone is not None:
            needed += needed_events(key, after)
    return OptionJudgment(option, tuple(goals), tuple(needed))


def controls(viewer: Viewer | None, option: Option) -> bool:
    """Whether *viewer* controls *option*; the whole case's view, *viewer*
    ``None``, controls every one (SHD-03-019)."""
    return holds(viewer, option_controller(option))


def compare_judgments(
    desiderata: Sequence[VendorDesideratum],
    judgments: Iterable[OptionJudgment],
    viewer: Viewer | None = None,
) -> CaseJudgment:
    """*viewer*'s advice over *judgments*, each in its group (SHD-03-011).

    Raises:
        ValueError: a judgment is not on *desiderata*.
    """
    keys = list(desiderata)
    found = list(judgments)
    for judgment in found:
        if [g.key for g in judgment.goals] != keys:
            raise ValueError(
                f"{option_label(judgment.option)} is not judged on the case's"
                " desiderata"
            )
    return CaseJudgment(tuple(keys), viewer, advise_judgments(found))


def view_judgments(
    desiderata: Sequence[VendorDesideratum],
    judgments: Iterable[OptionJudgment],
    viewer: Viewer | None = None,
) -> CaseJudgment:
    """*viewer*'s advice over those of *judgments* it controls
    (SHD-03-019), compared among themselves (:func:`compare_judgments`).

    The options are judged once, on the whole case's *desiderata*, for
    every view: a view picks only whose options are listed.

    Raises:
        ValueError: a judgment is not on *desiderata*.
    """
    return compare_judgments(
        desiderata,
        (j for j in judgments if controls(viewer, j.option)),
        viewer,
    )


def judge_each(
    prefix: CasePrefix,
    options: Iterable[Option],
    unobservable: frozenset[CSEvent] = frozenset(),
    consent: CaseConsent | None = None,
) -> tuple[tuple[VendorDesideratum, ...], tuple[OptionJudgment, ...]]:
    """Every desideratum of the case, and each of *options* judged on them
    from *prefix* with *consent* (:func:`judge_option`).

    Raises:
        ValueError: an option is not open from ``prefix.state``.
    """
    desiderata = case_desiderata(len(prefix.state.vendors))
    return desiderata, tuple(
        judge_option(prefix, m, desiderata, unobservable, consent)
        for m in options
    )


def judge_options(
    prefix: CasePrefix,
    options: Iterable[Option] | None = None,
    *,
    viewer: Viewer | None = None,
    unobservable: frozenset[CSEvent] = frozenset(),
    consent: CaseConsent | None = None,
) -> CaseJudgment:
    """The goal-by-goal advice over *options* from *prefix* (ADR-0235).

    Every option is judged on every desideratum of the case
    (:func:`case_desiderata`), whoever's view it is.

    Args:
        prefix: Where the case stands in its joint model.
        options: The options to judge and compare.  When ``None``, every
            open option (:func:`~vultron.measure.advice.open_options`) that
            *viewer* controls, or every open option in the whole case's view.
        viewer: The participant whose view it is, by the controllers it
            holds: the needed events are sorted for it, and the asks come
            from it.  ``None`` is the whole case's view.
        unobservable: The case-state events the case's source cannot
            observe: each desideratum that orders one is unknown
            (CRD-02-005), shown and left out of every comparison.
        consent: The case's consent rows: each answer to an open Invite is
            an option, and the Case Owner's row for a proposal is held by
            the chance model (:func:`judge_option`); ``None`` for none.

    Raises:
        ValueError: an option is not open from ``prefix.state``.
    """
    if options is not None:
        found = tuple(options)
    else:
        found = tuple(
            m for m in open_options(prefix, consent) if controls(viewer, m)
        )
    return compare_judgments(
        *judge_each(prefix, found, unobservable, consent), viewer
    )
