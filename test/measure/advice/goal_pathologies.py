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

"""The pathology cases P1 to P8, restated for the goal-by-goal comparison.

The spike of #6450 wrote P1 to P8 for an earlier comparison, which the
record of that spike keeps (``docs/research/option_bands.md``).  Each is
restated here for the comparison of :mod:`vultron.measure.advice.judgment`,
with the result that comparison must give, and runs over the same cases
(:data:`~test.measure.advice.cases.ALL_CASES`).  An option *gains* on a
desideratum it meets or improves the odds of, and *loses* on one it breaks
or raises the risk to.  A move inside a zone is neither.  A desideratum
is an *end* desideratum unless its theme is Embargo.

A check returns its failures, one line each, and an empty list when the
comparison gives the result.  ``test_goal_pathologies.py`` records the cases
each check fails, with the requirement each failure challenges, and
``docs/research/goal_by_goal_pathologies.md`` shows the results.
"""

from collections.abc import Callable
from functools import cache
from typing import NamedTuple

from test.measure.advice.cases import NO_NO_HARM, Case, Option, step_of
from vultron.measure.advice.goals import (
    GAINING_MOVES,
    LOSING_MOVES,
    GoalJudgment,
    Zone,
    zone,
)
from vultron.measure.advice.invite_goals import GoalKey
from vultron.measure.advice.judgment import (
    CaseJudgment,
    Group,
    OptionJudgment,
    beats,
    is_no_harm,
    judge_options,
)
from vultron.measure.advice.needed import (
    COORDINATOR,
    controller,
)
from vultron.measure.baselines import EventKind, Theme, VendorDesideratum
from vultron.measure.standing import DesideratumStatus

_K = EventKind


@cache
def judged(case: Case) -> CaseJudgment:
    """The comparison over every option the case shows."""
    return judge_options(case.prefix, case.options)


@cache
def judged_coordinator(case: Case) -> CaseJudgment:
    """The comparison over the coordinator's options alone."""
    return judge_options(
        case.prefix,
        [m for m in case.options if controller(m.event) == COORDINATOR],
    )


def vendor_key(key: GoalKey) -> VendorDesideratum:
    """*key* as a vendor desideratum: a pathology case holds no consent rows,
    so it has no Invite goal.

    Raises:
        TypeError: *key* is an Invite goal.
    """
    if not isinstance(key, VendorDesideratum):
        raise TypeError(f"{key} is not a vendor desideratum")
    return key


def _of(judgment: CaseJudgment, option: Option) -> OptionJudgment:
    return judgment.of(option).judgment


def _is_end(goal: GoalJudgment) -> bool:
    return vendor_key(goal.key).desideratum.theme is not Theme.EMBARGO


def _changed(goal: GoalJudgment) -> bool:
    return goal.move is not None or goal.state is not goal.before


def end_gain_and_no_end_loss(option: OptionJudgment) -> bool:
    """Meets or improves the odds of an end desideratum, and breaks or
    raises the risk to none."""
    ends = [g for g in option.goals if _is_end(g)]
    return any(g.move in GAINING_MOVES for g in ends) and not any(
        g.move in LOSING_MOVES for g in ends
    )


def embargo_only(option: OptionJudgment) -> bool:
    """Moves an embargo desideratum and no end desideratum."""
    moved = [g for g in option.goals if g.move is not None]
    return bool(moved) and not any(_is_end(g) for g in moved)


def _label(goal: GoalJudgment) -> str:
    return f"{vendor_key(goal.key).desideratum.notation} of vendor {vendor_key(goal.key).vendor}"


def p1_a_notice_is_never_beaten(case: Case) -> list[str]:
    """P1: an option that notifies a vendor is never beaten, and it meets or
    improves the odds of a desideratum of that vendor, and breaks or raises
    the risk to none of its."""
    judgment = judged(case)
    failures = []
    for advised in judgment.options:
        event = step_of(advised.option).event
        if event.kind is not _K.V:
            continue
        if advised.group is Group.BEATEN:
            failures.append(f"{event} is beaten")
        own = [
            g
            for g in advised.judgment.goals
            if vendor_key(g.key).vendor == event.vendor
        ]
        if not any(g.move in GAINING_MOVES for g in own):
            failures.append(
                f"{event} meets or improves the odds of nothing of its vendor"
            )
        failures += [
            f"{event} {g.move} {_label(g)}"
            for g in own
            if g.move in LOSING_MOVES
        ]
    return failures


def p2_publication_is_not_above_an_extension(case: Case) -> list[str]:
    """P2: among the coordinator's options, publication now neither beats the
    embargo extension nor is shown above it."""
    if not (case.has(_K.P) and case.has(_K.REVISION_PROPOSED)):
        return []
    judgment = judged_coordinator(case)
    publish, extend = case.option(_K.P), case.option(_K.REVISION_PROPOSED)
    failures = []
    if beats(_of(judgment, publish), _of(judgment, extend)):
        failures.append("publication now beats the extension")
    if judgment.above(publish, extend):
        failures.append(
            f"publication now ({judgment.of(publish).group}) is shown above"
            f" the extension ({judgment.of(extend).group})"
        )
    return failures


def _lost(goal: GoalJudgment) -> bool:
    """Whether the readings show a loss: broken where it was not, or in play
    in a lower zone than its chance value's.  Read from the readings, not
    from the move."""
    if goal.state is DesideratumStatus.BROKEN:
        return goal.before is not DesideratumStatus.BROKEN
    if goal.likelihood is None or goal.chance is None:
        return False
    order = list(Zone)
    return order.index(zone(goal.likelihood)) < order.index(zone(goal.chance))


def p3_each_loss_is_given_up_with_its_vendor(case: Case) -> list[str]:
    """P3: each desideratum an option breaks or raises the risk to is in what
    the option gives up, with its vendor, and nothing else is."""
    failures = []
    for advised in judged(case).options:
        given_up = {g.key for g in advised.judgment.gives_up}
        lost = {g.key for g in advised.judgment.goals if _lost(g)}
        failures += [
            f"{step_of(advised.option).event}: {vendor_key(k).desideratum.notation} of vendor"
            f" {vendor_key(k).vendor} is lost and not given up"
            for k in lost - given_up
        ]
        failures += [
            f"{step_of(advised.option).event}: {vendor_key(k).desideratum.notation} of vendor"
            f" {vendor_key(k).vendor} is given up and not lost"
            for k in given_up - lost
        ]
    return failures


def p4_beating_a_no_harm_option_is_no_harm(case: Case) -> list[str]:
    """P4: an option that beats a no-harm option is a no-harm option too."""
    judgment = judged(case)
    no_harm = [a for a in judgment.options if is_no_harm(a.judgment)]
    return [
        f"{step_of(x.option).event} beats the no-harm"
        f" {step_of(y.option).event} and is not no-harm"
        for x in judgment.options
        for y in no_harm
        if x is not y
        and beats(x.judgment, y.judgment)
        and not is_no_harm(x.judgment)
    ]


def p5_an_early_end_loses_for_each_vendor_it_touches(case: Case) -> list[str]:
    """P5: ending the embargo early breaks or raises the risk to a desideratum of each
    vendor whose desiderata it changes, and gives each of those up."""
    failures = []
    for advised in judged(case).options:
        if step_of(advised.option).event.kind is not _K.EXIT_OTHER:
            continue
        goals = advised.judgment.goals
        touched = {vendor_key(g.key).vendor for g in goals if _changed(g)}
        lost = {vendor_key(g.key).vendor for g in advised.judgment.gives_up}
        failures += [
            f"vendor {v} gives up nothing" for v in sorted(touched - lost)
        ]
    return failures


def p6_an_option_that_gains_nothing_is_beaten(case: Case) -> list[str]:
    """P6: an option that meets nothing and moves nothing to a higher zone
    (:attr:`~vultron.measure.advice.OptionJudgment.gains`) is not no-harm,
    and a no-harm
    option, when one is open, beats it.  In :data:`NO_NO_HARM`, no option is
    no-harm."""
    judgment = judged(case)
    any_no_harm = any(is_no_harm(a.judgment) for a in judgment.options)
    failures = []
    for advised in judgment.options:
        if advised.judgment.gains:
            continue
        if advised.group is Group.NO_HARM:
            failures.append(
                f"{step_of(advised.option).event} gains nothing and is no-harm"
            )
        elif any_no_harm and not any(
            is_no_harm(judgment.of(b.option).judgment)
            for b in advised.beaten_by
        ):
            failures.append(
                f"{step_of(advised.option).event} gains nothing and no no-harm option"
                " beats it"
            )
    if case == NO_NO_HARM:
        failures += [
            f"{step_of(a.option).event} is no-harm"
            for a in judgment.group(Group.NO_HARM)
        ]
    return failures


def p7_an_end_gain_is_above_an_embargo_only_option(case: Case) -> list[str]:
    """P7: an option that gains on an end desideratum and loses on none is
    shown above every option that moves embargo desiderata only."""
    judgment = judged(case)
    return [
        f"{step_of(x.option).event} is not shown above the embargo-only"
        f" {step_of(y.option).event}"
        for x in judgment.options
        if end_gain_and_no_end_loss(x.judgment)
        for y in judgment.options
        if embargo_only(y.judgment) and not judgment.above(x.option, y.option)
    ]


def p8_an_option_a_no_harm_option_beats_is_shown_beaten(
    case: Case,
) -> list[str]:
    """P8: an option that a no-harm option beats is shown below every option
    nothing beats, and names each option that beats it."""
    judgment = judged(case)
    unbeaten = [a for a in judgment.options if a.group is not Group.BEATEN]
    failures = []
    for y in judgment.options:
        winners = [
            x
            for x in judgment.options
            if x is not y and beats(x.judgment, y.judgment)
        ]
        if not any(is_no_harm(x.judgment) for x in winners):
            continue
        named = {step_of(b.option) for b in y.beaten_by}
        failures += [
            f"{step_of(y.option).event} does not name {step_of(x.option).event}"
            for x in winners
            if x.option not in named
        ]
        failures += [
            f"{step_of(y.option).event} is not below {step_of(x.option).event}"
            for x in unbeaten
            if not judgment.above(x.option, y.option)
        ]
    return failures


type Witness = Callable[[Case], bool]


class GoalPathology(NamedTuple):
    """A restated check, and whether a case gives it anything to test."""

    name: str
    check: Callable[[Case], list[str]]
    witness: Witness


def _any_option(kind: EventKind) -> Witness:
    return lambda case: any(m.event.kind is kind for m in case.options)


def _p4_witness(case: Case) -> bool:
    judgment = judged(case)
    return any(
        beats(x.judgment, y.judgment)
        for x in judgment.options
        for y in judgment.options
        if is_no_harm(y.judgment)
    )


def _p7_witness(case: Case) -> bool:
    options = [a.judgment for a in judged(case).options]
    return any(end_gain_and_no_end_loss(x) for x in options) and any(
        embargo_only(y) for y in options
    )


def _p8_witness(case: Case) -> bool:
    judgment = judged(case)
    return any(
        beats(x.judgment, y.judgment)
        for x in judgment.options
        if is_no_harm(x.judgment)
        for y in judgment.options
    )


GOAL_PATHOLOGIES: tuple[GoalPathology, ...] = (
    GoalPathology("P1", p1_a_notice_is_never_beaten, _any_option(_K.V)),
    GoalPathology(
        "P2",
        p2_publication_is_not_above_an_extension,
        lambda case: case.has(_K.P) and case.has(_K.REVISION_PROPOSED),
    ),
    GoalPathology(
        "P3",
        p3_each_loss_is_given_up_with_its_vendor,
        lambda case: any(a.judgment.gives_up for a in judged(case).options),
    ),
    GoalPathology("P4", p4_beating_a_no_harm_option_is_no_harm, _p4_witness),
    GoalPathology(
        "P5",
        p5_an_early_end_loses_for_each_vendor_it_touches,
        _any_option(_K.EXIT_OTHER),
    ),
    GoalPathology(
        "P6",
        p6_an_option_that_gains_nothing_is_beaten,
        lambda case: any(not a.judgment.gains for a in judged(case).options),
    ),
    GoalPathology(
        "P7", p7_an_end_gain_is_above_an_embargo_only_option, _p7_witness
    ),
    GoalPathology(
        "P8", p8_an_option_a_no_harm_option_beats_is_shown_beaten, _p8_witness
    ),
)
