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

"""A step graded goal by goal: beaten or not beaten by the options open
before it, with what it gained and lost, and what a trade traded
(ADR-0235).

The verdicts are read on the synthetic cases of
:mod:`test.measure.advice.cases`, the state changes on a judgment built by
hand so that each kind of move is pinned, and the joint point on a recorded
case's ledger.
"""

from fractions import Fraction
from pathlib import Path

import pytest
from pydantic import ValidationError

from test.measure.advice.cases import CASES, Case, step_of
from test.measure.advice.hindsight_cases import _VENDOR
from test.measure.history.builders import (
    VENDOR,
    Ledger,
    seat_vendor,
    status,
)
from vultron.core.states.cs import CS
from vultron.core.states.cs_invariants import CSEvent
from vultron.demo.recordings.layout import recording_path
from vultron.measure.advice.goals import GoalJudgment, Mark, Move, Zone
from vultron.measure.advice.hindsight import (
    BeatingOption,
    GoalChange,
    StepGoals,
    Verdict,
    judged_point,
    point_goals,
    step_goals,
    ungraded_reason,
)
from vultron.measure.advice.judgment import (
    CaseJudgment,
    Group,
    Option,
    OptionJudgment,
    advise_judgments,
    better_on,
    judge_options,
)
from vultron.measure.baselines import (
    PUBLIC_COMPLETION,
    PUBLIC_COMPLETION_EVENTS,
    Event,
    EventKind,
    FirstOf,
    VendorDesideratum,
    ordering,
    scope_desiderata,
)
from vultron.measure.ledger import CaseLedger, read_case_ledgers
from vultron.measure.standing import (
    CasePoint,
    CSOption,
    DesideratumStatus,
    StepOption,
    case_point,
    case_standing,
    joint_step,
)

_S = DesideratumStatus
_KEYS = tuple(VendorDesideratum(d, 1) for d in scope_desiderata()[:8])
_VENDORS = {1: _VENDOR}


def _case(name: str) -> Case:
    (found,) = [c for c in CASES if c.name == name]
    return found


_NO_EMBARGO = _case("ready-unready no-embargo")
_VENDOR_NAMES = {1: "vendor-1", 2: "vendor-2"}


def _goals(name: str, kind: EventKind, vendor: int | None = None) -> StepGoals:
    case = _case(name)
    return step_goals(
        judge_options(case.prefix), case.option(kind, vendor), _VENDOR_NAMES
    )


@pytest.mark.spec("SHD-09-024")
def test_a_step_that_is_a_trade_off_with_another_option_is_not_beaten() -> (
    None
):
    """Publication beside a vendor's fix: each is better on some desideratum,
    so neither beats the other, and the step is not beaten."""
    judgment = judge_options(_NO_EMBARGO.prefix)
    publish = judgment.of(_NO_EMBARGO.option(EventKind.P)).judgment
    fix = judgment.of(_NO_EMBARGO.option(EventKind.F, 2)).judgment
    assert better_on(publish, fix)
    assert better_on(fix, publish)
    goals = _goals(_NO_EMBARGO.name, EventKind.P)
    assert goals.verdict is Verdict.NOT_BEATEN
    assert goals.beaten_by == ()
    assert goals.gained
    assert goals.lost


@pytest.mark.spec("SHD-09-024")
def test_a_step_no_open_option_beats_is_not_beaten_in_every_case() -> None:
    """Every unbeaten option of the advice grades not beaten, and every
    beaten one beaten: the verdict is the advice's own *beats*."""
    for case in CASES:
        judgment = judge_options(case.prefix)
        vendors = {n: f"vendor-{n}" for n in range(1, case.vendor_count + 1)}
        for advised in judgment.options:
            goals = step_goals(judgment, advised.option, vendors)
            beaten = advised.group is Group.BEATEN
            assert (goals.verdict is Verdict.BEATEN) == beaten, case


@pytest.mark.spec("SHD-09-025")
def test_a_beaten_step_names_each_option_that_beats_it_and_where() -> None:
    """A deferral beside a ready fix: each option that beats it is named,
    with its own state change on each desideratum it does better on.  A
    published mitigation or detection meets a defensive desideratum and
    breaks none, so it beats the deferral too (ADR-0228)."""
    judgment = judge_options(_NO_EMBARGO.prefix)
    defer = _NO_EMBARGO.option(EventKind.DEFERRED, 1)
    goals = step_goals(judgment, defer, _VENDOR_NAMES)
    advised = judgment.of(defer)
    assert goals.verdict is Verdict.BEATEN
    assert [b.event for b in goals.beaten_by] == [
        str(step_of(b.option).event) for b in advised.beaten_by
    ]
    assert [b.event for b in goals.beaten_by] == [
        "D_1",
        "F_2",
        "Mpub",
        "Dtpub",
    ]
    for beating, by in zip(goals.beaten_by, advised.beaten_by, strict=True):
        winner = judgment.of(by.option).judgment
        expected = [
            GoalChange.of(g, _VENDOR_NAMES)
            for g in winner.goals
            if g.key in by.better_on
        ]
        assert list(beating.better_on) == expected
        assert beating.option is None


def _in_play(
    key: VendorDesideratum, likelihood: Fraction, chance: Fraction
) -> GoalJudgment:
    return GoalJudgment(key, _S.IN_PLAY, _S.IN_PLAY, likelihood, chance)


_HALF, _QUARTER = Fraction(1, 2), Fraction(1, 4)

#: One goal of each kind of move, in key order.
_EVERY_MOVE: tuple[GoalJudgment, ...] = (
    GoalJudgment(_KEYS[0], _S.MET, _S.IN_PLAY),
    _in_play(_KEYS[1], _HALF, _QUARTER),
    GoalJudgment(_KEYS[2], _S.BROKEN, _S.IN_PLAY),
    _in_play(_KEYS[3], _QUARTER, _HALF),
    _in_play(_KEYS[4], Fraction(3, 5), _HALF),
    _in_play(_KEYS[5], Fraction(2, 5), _HALF),
    GoalJudgment(_KEYS[6], _S.NO_LONGER_APPLIES, _S.IN_PLAY),
    _in_play(_KEYS[7], _HALF, _HALF),
)


def _judged(*options: tuple[GoalJudgment, ...]) -> CaseJudgment:
    labels = _NO_EMBARGO.options
    judgments = [
        OptionJudgment(labels[i], goals) for i, goals in enumerate(options)
    ]
    return CaseJudgment(_KEYS, None, advise_judgments(judgments))


@pytest.mark.spec("SHD-09-026")
def test_every_verdict_lists_what_the_step_gained_and_lost() -> None:
    """Met and improved odds are gained; broken and raised risk are lost;
    a rise or fall inside a zone, a desideratum left with no case to
    answer, and one not moved are neither.  A step that gained and lost is
    a trade."""
    judgment = _judged(_EVERY_MOVE, _EVERY_MOVE)
    goals = step_goals(judgment, _NO_EMBARGO.options[0], _VENDORS)
    assert goals.verdict is Verdict.NOT_BEATEN

    def keyed(changes: tuple[GoalChange, ...]) -> list[str]:
        return [c.desideratum for c in changes]

    notation = [k.desideratum.notation for k in _KEYS]
    assert keyed(goals.gained) == [notation[0], notation[1]]
    assert keyed(goals.lost) == [notation[2], notation[3]]
    assert goals.trade
    met, improved = goals.gained
    assert (met.before, met.after, met.after_zone) == (
        _S.IN_PLAY,
        _S.MET,
        None,
    )
    assert (improved.before_zone, improved.after_zone, improved.mark) == (
        Zone.UNLIKELY,
        Zone.TOSS_UP,
        Mark.UP,
    )
    broken, risked = goals.lost
    assert (broken.after, broken.mark) == (_S.BROKEN, None)
    assert (risked.before_zone, risked.after_zone, risked.mark) == (
        Zone.TOSS_UP,
        Zone.UNLIKELY,
        Mark.DOWN,
    )
    assert {c.participant for c in goals.gained} == {_VENDOR}
    assert [c.move for c in goals.gained + goals.lost] == [
        Move.MEETS,
        Move.IMPROVES_ODDS,
        Move.BREAKS,
        Move.RAISES_RISK,
    ]


@pytest.mark.spec("SHD-09-026")
def test_a_change_names_the_same_move_as_its_judgment() -> None:
    """A change built from a judgment reads the same move from its own
    states and zones, for every kind of move: none for a rise or fall inside
    a zone, a desideratum that no longer applies, or one not moved."""
    changes = [GoalChange.of(g, _VENDORS) for g in _EVERY_MOVE]
    assert [c.move for c in changes] == [g.move for g in _EVERY_MOVE]
    assert None in {g.move for g in _EVERY_MOVE}


@pytest.mark.spec("SHD-09-026")
def test_a_step_is_a_trade_only_when_it_both_gained_and_lost() -> None:
    """A step that only gained, or only lost, is no trade; a rise or fall
    inside a zone makes no trade either, since it is neither a gain nor a
    loss."""
    unmoved = (
        _in_play(_KEYS[2], _HALF, _HALF),
        _in_play(_KEYS[3], _HALF, _HALF),
    )
    only_gains = _EVERY_MOVE[:2] + unmoved + _EVERY_MOVE[4:]
    kept = tuple(_in_play(k, _HALF, _HALF) for k in _KEYS[:2])
    only_losses = kept + _EVERY_MOVE[2:]
    for options, gained, lost in (
        (only_gains, 2, 0),
        (only_losses, 0, 2),
    ):
        judgment = _judged(options, options)
        goals = step_goals(judgment, _NO_EMBARGO.options[0], _VENDORS)
        assert (len(goals.gained), len(goals.lost)) == (gained, lost)
        assert not goals.trade


@pytest.mark.spec("SHD-09-026")
def test_a_rise_or_fall_inside_a_zone_is_neither_gained_nor_lost() -> None:
    """An in-zone ``+`` and an in-zone ``−`` show only as their marks: they
    are in neither the advice's gains nor its gives-up, so neither is gained
    or lost, and the step is no trade."""
    unmoved = tuple(_in_play(k, _HALF, _HALF) for k in _KEYS[:4])
    in_zone = unmoved + _EVERY_MOVE[4:]
    taken = OptionJudgment(_NO_EMBARGO.options[0], in_zone)
    assert [g.mark for g in in_zone[4:6]] == [Mark.UP, Mark.DOWN]
    assert [g.move for g in in_zone[4:6]] == [None, None]
    assert (taken.gains, taken.gives_up) == ((), ())
    goals = step_goals(
        _judged(in_zone, in_zone), _NO_EMBARGO.options[0], _VENDORS
    )
    assert (goals.gained, goals.lost) == ((), ())
    assert not goals.trade


@pytest.mark.spec("SHD-09-025")
def test_a_beating_option_names_its_own_state_where_it_does_better() -> None:
    """An option that keeps the desideratum the step broke beats it, and
    names that desideratum with its own state there."""
    kept = list(_EVERY_MOVE)
    kept[2] = _in_play(_KEYS[2], _HALF, _HALF)
    judgment = _judged(_EVERY_MOVE, tuple(kept))
    step, winner = _NO_EMBARGO.options[:2]
    goals = step_goals(judgment, step, _VENDORS)
    (beating,) = goals.beaten_by
    assert beating.event == str(winner.event)
    (where,) = beating.better_on
    assert (where.desideratum, where.after) == (
        _KEYS[2].desideratum.notation,
        _S.IN_PLAY,
    )


def test_a_step_that_was_not_judged_is_refused() -> None:
    judgment = _judged(_EVERY_MOVE)
    with pytest.raises(KeyError):
        step_goals(judgment, _NO_EMBARGO.options[1], _VENDORS)


def test_a_goal_change_of_a_group_ordering_names_each_member() -> None:
    """A goal change names each member of a group on the left, in
    event-kind order: ``(F ∨ D) ≺ P`` names F and D (ADR-0227, #6909)."""
    group = FirstOf(frozenset({Event(EventKind.F, 1), Event(EventKind.D, 1)}))
    template = _KEYS[0].desideratum
    either = template._replace(query=ordering(group, Event(EventKind.P)))
    goal = GoalJudgment(VendorDesideratum(either, 1), _S.MET, _S.IN_PLAY)
    change = GoalChange.of(goal, _VENDOR_NAMES)
    assert change.first == (EventKind.F, EventKind.D)
    assert change.second is EventKind.P


def test_a_goal_change_holds_zones_only_in_play() -> None:
    fields = {
        "desideratum": "D ≺ P",
        "first": (EventKind.D,),
        "second": EventKind.P,
        "each": False,
        "participant": _VENDOR,
        "before": _S.IN_PLAY,
    }
    with pytest.raises(ValidationError, match="both zones and a mark"):
        GoalChange(**fields, after=_S.IN_PLAY, after_zone=Zone.LIKELY)
    with pytest.raises(ValidationError, match="no zone or mark"):
        GoalChange(**fields, after=_S.MET, mark=Mark.UP)


def test_a_beaten_verdict_names_its_options_and_only_it() -> None:
    change = GoalChange(
        desideratum="D ≺ P",
        first=(EventKind.D,),
        second=EventKind.P,
        each=False,
        participant=_VENDOR,
        before=_S.IN_PLAY,
        after=_S.MET,
    )
    beating = BeatingOption(event="D_1", better_on=(change,))
    with pytest.raises(ValidationError, match="does better on one"):
        BeatingOption(event="D_1", better_on=())
    with pytest.raises(ValidationError, match="only it"):
        StepGoals(verdict=Verdict.BEATEN)
    with pytest.raises(ValidationError, match="only it"):
        StepGoals(verdict=Verdict.NOT_BEATEN, beaten_by=(beating,))


def _cut_ledger(scenario: str, entries: int, tmp_path: Path) -> CaseLedger:
    lines = recording_path(scenario).read_text(encoding="utf-8").splitlines()
    path = tmp_path / f"{scenario}-{entries}.jsonl"
    path.write_text("\n".join(lines[:entries]) + "\n", encoding="utf-8")
    (ledger,) = read_case_ledgers([path]).cases.values()
    return ledger


def _graded_options(point: CasePoint) -> list[StepOption]:
    """The options open at *point* that are graded goal by goal."""
    return [
        m.option for m in point.record.options if ungraded_reason(m) is None
    ]


@pytest.mark.spec("SHD-09-002")
def test_a_step_is_judged_against_every_option_open_at_its_point(
    tmp_path: Path,
) -> None:
    """The joint point of a recorded case's standing: each listed option's
    verdict is the judgment of every open option there, and an option that
    beats it is named by the listed option that makes it."""
    point = case_point(_cut_ledger("rv", 18, tmp_path))
    judged = judged_point(point)
    assert point.prefix is not None
    assert judged is not None
    listed = _graded_options(point)
    judgment = judge_options(point.prefix)
    first: dict[Option, StepOption] = {}
    for m in listed:
        first.setdefault(joint_step(point.prefix, point.numbers, m), m)
    verdicts = set()
    for option in listed:
        goals = point_goals(judged, option, listed)
        advised = judgment.of(joint_step(point.prefix, point.numbers, option))
        verdicts.add(goals.verdict)
        assert (goals.verdict is Verdict.BEATEN) == (
            advised.group is Group.BEATEN
        )
        for beating, by in zip(
            goals.beaten_by, advised.beaten_by, strict=True
        ):
            assert beating.event == str(step_of(by.option).event)
            assert beating.option == first.get(by.option)
    assert verdicts == set(Verdict)


def test_a_point_with_no_joint_point_judges_no_step(tmp_path: Path) -> None:
    """A ledger with a hole has a gap and no joint point to judge from."""
    lines = recording_path("rv").read_text(encoding="utf-8").splitlines()
    path = tmp_path / "holed.jsonl"
    path.write_text(
        "\n".join(lines[:10] + lines[12:]) + "\n", encoding="utf-8"
    )
    (ledger,) = read_case_ledgers([path]).cases.values()
    point = case_point(ledger)
    assert (point.prefix, point.numbers) == (None, {})
    assert judged_point(point) is None


def test_a_case_the_walk_cannot_place_has_no_joint_point() -> None:
    """A fix ready at RM Received is no state of the walk: the point keeps
    its vendors' numbers but has no joint point, so no step is judged goal
    by goal there, and every option says why it is not scored."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(VENDOR, status("v-F", VENDOR, "RECEIVED", vf="VF"))
    point = case_point(ledger.case_ledger())
    assert point.prefix is None
    assert point.numbers == {VENDOR: 1}
    assert judged_point(point) is None
    assert all(
        m.changes is None
        for m in point.record.options
        if m.option.source != m.option.destination
    )


def test_a_listed_option_with_no_joint_step_names_no_beating_option(
    tmp_path: Path,
) -> None:
    """An option of no vendor names no joint step, so it names no option
    that beats the step: the beating option keeps its event alone."""
    point = case_point(_cut_ledger("rv", 18, tmp_path))
    judged = judged_point(point)
    assert judged is not None
    beaten = next(
        option
        for option in _graded_options(point)
        if point_goals(judged, option, []).beaten_by
    )
    stranger = CSOption(
        participant="https://example.org/actors/stranger",
        event=CSEvent.F,
        source=CS.Vfdpxa,
        destination=CS.VFdpxa,
    )
    goals = point_goals(judged, beaten, [stranger])
    assert all(b.option is None for b in goals.beaten_by)


def test_a_case_point_holds_the_record_its_standing_reads(
    tmp_path: Path,
) -> None:
    ledger = _cut_ledger("rv", 18, tmp_path)
    point = case_point(ledger)
    assert isinstance(point, CasePoint)
    assert point.record == case_standing(ledger)
    assert set(point.numbers) == set(point.record.vendors)


def test_a_goal_change_of_several_orderings_holds_each_first_event() -> None:
    goal = GoalJudgment(
        VendorDesideratum(PUBLIC_COMPLETION, 1), _S.MET, _S.IN_PLAY
    )
    change = GoalChange.of(goal, _VENDOR_NAMES)
    assert change.first == tuple(e.kind for e in PUBLIC_COMPLETION_EVENTS)
    assert change.second is EventKind.CLOSED
    assert change.participant == "vendor-1"
