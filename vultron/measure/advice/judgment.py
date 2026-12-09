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
* a **no-harm** option meets or raises at least one desideratum of the case
  and breaks or lowers none (:func:`is_no_harm`, SHD-03-011);
* the advice shows the options that no option beats first, no-harm
  options before trade-offs, and names for each beaten option the options
  that beat it and the desiderata on which they do better
  (:attr:`CaseJudgment.options`, SHD-03-011).

Each option also says what has to go right (:class:`NeededEvent`,
SHD-03-012): for each desideratum it leaves in play, the event still
needed, with who controls it, and an :class:`Ask` for each one another
participant controls.  An ask carries its stakes and no score.

This module sits beside the bands of ADR-0200 (:mod:`.bands`), which stay
until the new comparison is checked; it reads the joint walk itself, not
the outcome shifts.  It writes nothing (CEH-01-002).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import NamedTuple

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice.goals import (
    GAINING_MOVES,
    LOSING_MOVES,
    GoalJudgment,
    judge_goal,
)
from vultron.measure.advice.shifts import CHANCE_EVENTS, open_options
from vultron.measure.baselines import (
    Event,
    EventKind,
    JointState,
    Step,
    VendorDesideratum,
    desiderata_readings,
    ordered_cs_events,
    scope_desiderata,
)
from vultron.measure.baselines.values import CasePrefix, case_model

type Option = Step[JointState, Event]
"""An open option: one step of the case's joint model."""


class ControllerKind(StrEnum):
    """The three kinds of controller of an event (SHD-03-012)."""

    #: A vendor's own report handling, fix and deployment.
    VENDOR = "vendor"
    #: A step the case's coordinator takes: a notice to a vendor,
    #: publication, or a step of the embargo.
    COORDINATOR = "coordinator"
    #: An event that no participant chooses (:data:`.CHANCE_EVENTS`).
    NOBODY = "nobody"


@dataclass(frozen=True)
class Controller:
    """Who controls an event: one vendor, the coordinator, or nobody.

    *vendor* is set exactly for a vendor, numbered as in
    :attr:`.JointState.vendors`.
    """

    kind: ControllerKind
    vendor: int | None = None

    def __post_init__(self) -> None:
        """Refuse a vendor number on any controller but a vendor
        (ARCH-10-001).

        Raises:
            ValueError: a vendor has no number of 1 up, or another
                controller has one.
        """
        if self.kind is ControllerKind.VENDOR:
            if self.vendor is None or self.vendor < 1:
                raise ValueError("a vendor controller names its vendor from 1")
        elif self.vendor is not None:
            raise ValueError(f"the {self.kind} names no vendor")

    @property
    def is_participant(self) -> bool:
        """Whether a participant controls the event, so it can be asked."""
        return self.kind is not ControllerKind.NOBODY

    def __str__(self) -> str:
        if self.vendor is None:
            return self.kind.value
        return f"{self.kind.value} {self.vendor}"


COORDINATOR = Controller(ControllerKind.COORDINATOR)
"""The case's coordinator."""

NOBODY = Controller(ControllerKind.NOBODY)
"""No participant: a chance event."""


def vendor_controller(number: int) -> Controller:
    """Vendor *number*, numbered as in :attr:`.JointState.vendors`."""
    return Controller(ControllerKind.VENDOR, number)


def controller(event: Event) -> Controller:
    """Who controls *event* in the case's joint model.

    Nobody controls a chance event.  A vendor controls its own events but
    its notice, ``V``, which reaches it from the coordinator; the
    coordinator controls publication and every embargo step.
    """
    if event.kind in CHANCE_EVENTS:
        return NOBODY
    if event.vendor is not None and event.kind is not EventKind.V:
        return vendor_controller(event.vendor)
    return COORDINATOR


class Concern(StrEnum):
    """Who controls a needed event, as the participant in view sees it."""

    IN_VIEW = "the participant in view"
    OTHER = "another participant"
    NOBODY = "nobody"


class NeededEvent(NamedTuple):
    """One event an in-play desideratum still needs, to be met.

    Fields:
        goal: The desideratum and its vendor.
        event: The event that has to happen.
        ahead_of: The event it has to happen before.
        controller: Who controls *event*.
    """

    goal: VendorDesideratum
    event: Event
    ahead_of: Event
    controller: Controller

    def concern(self, viewer: Controller | None) -> Concern:
        """Whom *event* is up to, seen by *viewer*.

        In the whole case's view, *viewer* ``None``, every participant is
        in view, so no event is another participant's.
        """
        if not self.controller.is_participant:
            return Concern.NOBODY
        if viewer is None or viewer == self.controller:
            return Concern.IN_VIEW
        return Concern.OTHER


class Ask(NamedTuple):
    """An "ask that participant to take that action" entry (SHD-03-012).

    Fields:
        participant: The participant to ask.
        event: The action to ask for.
        stakes: The desiderata the action would meet or raise, each with the
            vendor it is for.  The ask has no score of its own.
    """

    participant: Controller
    event: Event
    stakes: tuple[VendorDesideratum, ...]


def _for_vendor(event: Event, number: int) -> Event:
    """A desideratum's vendor-1 *event* as vendor *number*'s."""
    return event if event.vendor is None else event._replace(vendor=number)


def _seen(prefix: CasePrefix) -> frozenset[Event]:
    return frozenset(e for step in prefix.history for e in step)


def needed_events(
    goal: VendorDesideratum, after: CasePrefix
) -> tuple[NeededEvent, ...]:
    """What *goal*'s ordering still needs from *after*, where an option
    leaves it in play.

    Its first event, unless the history already holds it, has to happen
    ahead of its second.  A desideratum whose first event has happened is
    in play only until its scope is settled, and needs nothing.
    """
    found = []
    for ordering in goal.desideratum.query.orderings:
        first = _for_vendor(ordering.before, goal.vendor)
        if first in _seen(after):
            continue
        second = _for_vendor(ordering.after, goal.vendor)
        found.append(NeededEvent(goal, first, second, controller(first)))
    return tuple(found)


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
        """The desiderata it meets or raises."""
        return tuple(g for g in self.goals if g.move in GAINING_MOVES)

    @property
    def gives_up(self) -> tuple[GoalJudgment, ...]:
        """The desiderata it breaks or lowers."""
        return tuple(g for g in self.goals if g.move in LOSING_MOVES)

    def needed_by(
        self, concern: Concern, viewer: Controller | None
    ) -> tuple[NeededEvent, ...]:
        """The needed events that are up to *concern*, seen by *viewer*."""
        return tuple(n for n in self.needed if n.concern(viewer) is concern)

    def asks(self, viewer: Controller | None) -> tuple[Ask, ...]:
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
    """Whether the option meets or raises a desideratum it is judged on and breaks
    or lowers none (SHD-03-011)."""
    return bool(judgment.gains) and not judgment.gives_up


class Group(StrEnum):
    """Where an option comes in the advice, first to last (SHD-03-011)."""

    NO_HARM = "no harm"
    TRADE_OFF = "trade-off"
    BEATEN = "beaten"


GROUP_ORDER: tuple[Group, ...] = (Group.NO_HARM, Group.TRADE_OFF, Group.BEATEN)
"""The order the advice shows the groups in."""


class BeatenBy(NamedTuple):
    """One option that beats another, and where it does better."""

    option: Option
    better_on: tuple[VendorDesideratum, ...]


class AdvisedJudgment(NamedTuple):
    """One option's place in the advice.

    Fields:
        judgment: The option and its judgment on each desideratum.
        group: No harm or trade-off among the options nothing beats, or
            beaten.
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
        viewer: The participant whose view the needed events are sorted
            for; ``None`` for the whole case.
        options: Each option's place, no-harm options first, then the other
            options nothing beats, then the beaten ones; in the order the
            options were given inside each group.
    """

    desiderata: tuple[VendorDesideratum, ...]
    viewer: Controller | None
    options: tuple[AdvisedJudgment, ...]

    def of(self, option: Option) -> AdvisedJudgment:
        """*option*'s place in the advice.

        Raises:
            KeyError: *option* is not one of the judged options.
        """
        for found in self.options:
            if found.option == option:
                return found
        raise KeyError(f"{option.event} is not a judged option")

    def group(self, group: Group) -> tuple[AdvisedJudgment, ...]:
        """The options of *group*, in the advice's order."""
        return tuple(a for a in self.options if a.group is group)

    def above(self, x: Option, y: Option) -> bool:
        """Whether the advice shows *x* in a group before *y*'s."""
        order = GROUP_ORDER.index
        return order(self.of(x).group) < order(self.of(y).group)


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


def judge_option(
    prefix: CasePrefix,
    option: Option,
    desiderata: Sequence[VendorDesideratum],
    unobservable: frozenset[CSEvent] = frozenset(),
) -> OptionJudgment:
    """*option*, judged on each of *desiderata* (SHD-03-007).

    Each state is the classifier's at *prefix* extended by *option*.

    Raises:
        ValueError: *option* is not a step from ``prefix.state``, or
            *desiderata* names a vendor the case does not hold.
    """
    if option not in case_model(len(prefix.state.vendors)).steps(prefix.state):
        raise ValueError(f"{option.event} is not a step from the case's state")
    after = prefix.then(option)
    before_readings = desiderata_readings(prefix)
    after_readings = desiderata_readings(after)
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


def judge_options(
    prefix: CasePrefix,
    options: Iterable[Option] | None = None,
    *,
    viewer: Controller | None = None,
    unobservable: frozenset[CSEvent] = frozenset(),
) -> CaseJudgment:
    """The goal-by-goal advice over *options* from *prefix* (ADR-0235).

    Every option is judged on every desideratum of the case
    (:func:`case_desiderata`), whoever's view it is.

    Args:
        prefix: Where the case stands in its joint model.
        options: The options to judge and compare.  When ``None``, every
            open option (:func:`~vultron.measure.advice.open_options`) that
            *viewer* controls, or every open option in the whole case's view.
        viewer: The participant whose view it is: the needed events are
            sorted for it, and the asks come from it.  ``None`` is the whole
            case's view.
        unobservable: The case-state events the case's source cannot
            observe: each desideratum that orders one is unknown
            (CRD-02-005), shown and left out of every comparison.

    Raises:
        ValueError: an option is not a step from ``prefix.state``.
    """
    if options is not None:
        found = tuple(options)
    else:
        found = tuple(
            m
            for m in open_options(prefix)
            if viewer is None or controller(m.event) == viewer
        )
    desiderata = case_desiderata(len(prefix.state.vendors))
    judgments = [
        judge_option(prefix, m, desiderata, unobservable) for m in found
    ]
    return CaseJudgment(desiderata, viewer, advise_judgments(judgments))
