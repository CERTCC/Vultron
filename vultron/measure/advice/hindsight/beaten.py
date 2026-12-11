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

"""A step graded goal by goal: **beaten** or **not beaten** by the options
open just before it, with what it gained and lost (ADR-0235).

:func:`step_goals` reads the goal-by-goal judgment of the options open just
before an entry (:func:`~vultron.measure.advice.judge_options`) and finds the
step the entry took among them.  The step is beaten when an open option beats
it (:func:`~vultron.measure.advice.beats`, SHD-09-024), and each option that
beats it is named with the desiderata on which it does better
(:func:`~vultron.measure.advice.better_on`, SHD-09-025).  Every verdict lists
what the step did to each desideratum of the case, with the judgment's own
moves (SHD-09-026):

* **gained**: the desiderata it met or improved the odds of, a move to a
  higher zone, or is taken as given to advance under a premise (ADR-0240,
  :attr:`~vultron.measure.advice.OptionJudgment.gains`);
* **lost**: the desiderata it broke or raised the risk to, a move to a
  lower zone (:attr:`~vultron.measure.advice.OptionJudgment.gives_up`).

Each change carries its move (:class:`~vultron.measure.advice.Move`), so a
reader tells a desideratum lost for good from one whose odds only fell.

A step that both gained and lost is a **trade** (:attr:`StepGoals.trade`): it
traded what it lost for what it gained.  A rise or fall inside a zone keeps
its ``+`` or ``−`` mark but is neither a gain nor a harm, as for the no-harm
test and *beats* (SHD-03-011), so it is in neither list; nor is a
desideratum the step leaves with no case to answer, which is no loss.

The options compared are every open option of the case's joint model, as
the case advice judges them (:func:`judged_point`), not only the steps that the
standing record's listed options make: a beating option that no listed
option makes is named by its joint event, such as ``F_2``.

Nothing here writes anything (CEH-01-002).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vultron.measure.advice.goals import (
    GoalJudgment,
    Mark,
    Move,
    Zone,
    goal_move,
)
from vultron.measure.advice.invite_goals import (
    INVITE_ANSWERED,
    INVITE_GOAL_NOTATION,
    INVITE_TIMED_OUT,
    GoalEventKind,
    InviteGoal,
)
from vultron.measure.advice.judgment import (
    CaseJudgment,
    Option,
    judge_options,
)
from vultron.measure.advice.options import option_label
from vultron.measure.advice.premises import Premise
from vultron.measure.baselines import sides
from vultron.measure.baselines.values import CasePrefix
from vultron.measure.standing import (
    AllowedOption,
    CaseConsent,
    CasePoint,
    DesideratumStatus,
    NoJointStep,
    PECOption,
    joint_step,
    vendors_by_number,
)
from vultron.primitives import NonEmptyString


class Verdict(StrEnum):
    """Whether an open option beat the step an entry took (SHD-09-024)."""

    NOT_BEATEN = "not beaten"
    BEATEN = "beaten"


class GoalChange(BaseModel):
    """What one step did to one goal: a desideratum, for one vendor, or an
    embargo Invite, for its invitee (:class:`~.invite_goals.InviteGoal`).

    Fields:
        desideratum: The goal's notation.
        first: The event the goal wants first, or each member of the
            group it wants first (CEH-10-002), in event-kind order; or, when
            *each* is set, every event it wants before *second*, as the
            completion goal orders them (ADR-0229).
        second: The event it wants after *first*.
        each: Whether every event of *first* must come before *second*,
            not only the first of them.
        participant: The participant it is judged for: its vendor, or the
            Invite's invitee.
        before: Its state where the case stood, before the step.
        after: Its state after the step.
        before_zone: The zone of its chance value, the likelihood had the
            next step been left to chance; set exactly when *after* is in
            play.
        after_zone: The zone of its likelihood after the step; set exactly
            when *after* is in play.
        mark: The move mark of the likelihood against the chance value; set
            exactly when *after* is in play.
        premise: The premise under which the step is taken as given to
            advance it (:attr:`.GoalJudgment.premise`, ADR-0240), or ``None``.
        embargo_id: The embargo an Invite goal's Invite asks about, which
            tells two Invites of one participant apart; set exactly for an
            Invite goal, whose *second* is the Invite's timeout.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    desideratum: NonEmptyString
    first: tuple[GoalEventKind, ...] = Field(min_length=1)
    second: GoalEventKind
    each: bool
    participant: NonEmptyString
    before: DesideratumStatus
    after: DesideratumStatus
    before_zone: Zone | None = None
    after_zone: Zone | None = None
    mark: Mark | None = None
    premise: Premise | None = None
    embargo_id: NonEmptyString | None = None

    @model_validator(mode="after")
    def _embargo_only_for_an_invite(self) -> GoalChange:
        invite = self.second is INVITE_TIMED_OUT
        if invite != (self.embargo_id is not None):
            raise ValueError(
                "an Invite goal names its embargo, and no other goal does"
            )
        return self

    @model_validator(mode="after")
    def _zones_only_in_play(self) -> GoalChange:
        in_play = self.after is DesideratumStatus.IN_PLAY
        held = (self.before_zone, self.after_zone, self.mark)
        if in_play and None in held:
            raise ValueError(
                "an in-play desideratum has both zones and a mark"
            )
        if not in_play and held != (None, None, None):
            raise ValueError(
                f"a desideratum that is {self.after} has no zone or mark"
            )
        if not in_play and self.premise is not None:
            raise ValueError(
                f"a desideratum that is {self.after} is taken as given"
                " under no premise: only an in-play one has odds left"
            )
        return self

    @classmethod
    def of(cls, goal: GoalJudgment, vendors: Mapping[int, str]) -> GoalChange:
        """*goal* with its vendor named by participant, or an Invite goal
        with its invitee.

        Raises:
            KeyError: *vendors* names no participant for *goal*'s vendor.
            ValueError: as for :func:`~vultron.measure.baselines.sides`.
        """
        key = goal.key
        if isinstance(key, InviteGoal):
            notation = INVITE_GOAL_NOTATION
            kinds: tuple[GoalEventKind, ...] = (INVITE_ANSWERED,)
            last: GoalEventKind = INVITE_TIMED_OUT
            each = False
            participant = key.participant
            embargo: str | None = key.embargo_id
        else:
            first, second, each = sides(key.desideratum)
            notation = key.desideratum.notation
            kinds = tuple(event.kind for event in first)
            last = second.kind
            participant = vendors[key.vendor]
            embargo = None
        return cls(
            desideratum=notation,
            first=kinds,
            second=last,
            each=each,
            participant=participant,
            before=goal.before,
            after=goal.state,
            before_zone=goal.chance_zone,
            after_zone=goal.zone,
            mark=goal.mark,
            premise=goal.premise,
            embargo_id=embargo,
        )

    @property
    def move(self) -> Move | None:
        """Whether the step met, improved the odds of, raised the risk to
        or broke it, read from its states and zones
        (:func:`~vultron.measure.advice.goals.goal_move`); ``None`` for a
        move inside a zone, or none."""
        return goal_move(
            self.before, self.after, self.before_zone, self.after_zone
        )


class BeatingOption(BaseModel):
    """One open option that beat the step, and where it did better.

    Fields:
        event: The option's event in the case's joint model, such as
            ``F_2``, or a consent answer by its name and participant
            (:func:`~vultron.measure.advice.options.option_label`).
        option: The allowed option of the case advice that makes it, for
            the page to name; ``None`` when no listed option does.
        better_on: Its own state change on each desideratum on which it does
            better than the step, in the order of the case's desiderata.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    event: NonEmptyString
    option: AllowedOption | None = None
    better_on: tuple[GoalChange, ...]

    @model_validator(mode="after")
    def _better_somewhere(self) -> BeatingOption:
        if not self.better_on:
            raise ValueError("an option that beats a step does better on one")
        return self


class StepGoals(BaseModel):
    """A step graded goal by goal against the options open before it.

    Fields:
        verdict: Beaten or not beaten.
        beaten_by: Each open option that beat it, in the advice's order;
            empty exactly when it is not beaten.
        gained: The desiderata it met or improved the odds of, or is taken
            as given to advance under a premise.
        lost: The desiderata it broke or raised the risk to.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: Verdict
    beaten_by: tuple[BeatingOption, ...] = ()
    gained: tuple[GoalChange, ...] = ()
    lost: tuple[GoalChange, ...] = ()

    @model_validator(mode="after")
    def _beaten_names_its_options(self) -> StepGoals:
        if (self.verdict is Verdict.BEATEN) != bool(self.beaten_by):
            raise ValueError(
                "a beaten step names the options that beat it, and only it"
            )
        return self

    @property
    def trade(self) -> bool:
        """Whether the step is a trade: it gained some desiderata and lost
        others, so it traded what it lost for what it gained (SHD-09-026)."""
        return bool(self.gained and self.lost)


def step_goals(
    judgment: CaseJudgment,
    step: Option,
    vendors: Mapping[int, str],
    names: Mapping[Option, AllowedOption] | None = None,
) -> StepGoals:
    """*step*, graded against the options *judgment* judged (SHD-09-024 to
    SHD-09-026).

    Args:
        judgment: The goal-by-goal judgment of the options open just
            before the entry, *step* among them.
        step: The step the entry took.
        vendors: Each vendor's participant, by its number in the joint
            model.
        names: The allowed option that makes each joint step, where the
            case advice lists one.

    Raises:
        KeyError: *step* is not one of the judged options, or *vendors*
            names no participant for a vendor of the case.
    """
    found = names or {}
    advised = judgment.of(step)
    taken = advised.judgment
    winners = {a.option: a.judgment for a in judgment.options}

    def changes(goals: Iterable[GoalJudgment]) -> tuple[GoalChange, ...]:
        return tuple(GoalChange.of(g, vendors) for g in goals)

    beaten_by = tuple(
        BeatingOption(
            event=option_label(b.option),
            option=b.option
            if isinstance(b.option, PECOption)
            else found.get(b.option),
            better_on=changes(
                g for g in winners[b.option].goals if g.key in b.better_on
            ),
        )
        for b in advised.beaten_by
    )
    return StepGoals(
        verdict=Verdict.BEATEN if beaten_by else Verdict.NOT_BEATEN,
        beaten_by=beaten_by,
        gained=changes(taken.gains),
        lost=changes(taken.gives_up),
    )


class JudgedPoint(NamedTuple):
    """Where the case stood before an entry, and the goal-by-goal judgment
    of every option open there, worked out once for every step graded from
    it.

    Fields:
        prefix: The case's point in its joint model.
        numbers: Each vendor's number there, by participant.
        judgment: Every open option there, judged on every desideratum of
            the case (:func:`~vultron.measure.advice.judge_options`).
        consent: The consent rows the options were judged with.
    """

    prefix: CasePrefix
    numbers: dict[str, int]
    judgment: CaseJudgment
    consent: CaseConsent = CaseConsent()


def judged_point(point: CasePoint) -> JudgedPoint | None:
    """*point*'s open options, judged goal by goal (SHD-09-002, SHD-09-024).

    Every open option of the case's joint model, and every answer to an
    open embargo Invite (#6677), is judged on every desideratum of the case
    (SHD-03-010), and a desideratum over an event the case's source cannot
    observe is unknown and left out of every comparison (CRD-02-005).

    Returns:
        The judged point, or ``None`` when *point* has no joint point: its
        ledger has a gap, it has no vendor, or a vendor stands where the
        joint model has no state.
    """
    prefix, case = point.prefix, point.record.case
    if prefix is None or case is None:
        return None
    judgment = judge_options(
        prefix, unobservable=case.unobservable, consent=point.consent
    )
    return JudgedPoint(prefix, point.numbers, judgment, point.consent)


def advised_option(judged: JudgedPoint, option: AllowedOption) -> Option:
    """The option of the case advice that *option* is at *judged*: a
    consent answer itself, or the joint step any other option names
    (:func:`~vultron.measure.standing.joint_step`).

    Raises:
        NoJointStep: *option* names no step of the case's joint model.
    """
    if isinstance(option, PECOption):
        return option
    return joint_step(judged.prefix, judged.numbers, option)


def _named_steps(
    judged: JudgedPoint, options: Iterable[AllowedOption]
) -> dict[Option, AllowedOption]:
    """The first of *options* that makes each joint step from *judged*."""
    named: dict[Option, AllowedOption] = {}
    for option in options:
        try:
            step = advised_option(judged, option)
        except NoJointStep:
            continue
        named.setdefault(step, option)
    return named


def point_goals(
    judged: JudgedPoint,
    taken: AllowedOption,
    listed: Iterable[AllowedOption],
) -> StepGoals:
    """The step *taken* names, graded goal by goal against every option
    open at *judged* (SHD-09-002, SHD-09-024).

    Args:
        judged: Where the case stood just before the entry, with its open
            options judged (:func:`judged_point`).
        taken: The open option the entry made.
        listed: The open options the standing record lists there, which name the
            options that beat the step: the first that makes each joint
            step names it.

    Raises:
        NoJointStep: *taken* names no step of the case's joint model.
    """
    return step_goals(
        judged.judgment,
        advised_option(judged, taken),
        vendors_by_number(judged.numbers),
        _named_steps(judged, listed),
    )


__all__ = [
    "BeatingOption",
    "GoalChange",
    "JudgedPoint",
    "StepGoals",
    "Verdict",
    "advised_option",
    "judged_point",
    "point_goals",
    "step_goals",
]
