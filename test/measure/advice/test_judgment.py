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

The comparison is tested on judgments built for each rule; the states,
needed events and asks on the cases of :mod:`test.measure.advice.cases`.
"""

from fractions import Fraction

import pytest

from test.measure.advice.cases import ALL_CASES, CASES, Case, step_of
from test.measure.advice.goal_pathologies import vendor_key
from vultron.measure.advice.goals import GoalJudgment, Mark, Move
from vultron.measure.advice.judgment import (
    Group,
    Option,
    OptionJudgment,
    advise_judgments,
    beats,
    better_on,
    case_desiderata,
    is_neutral,
    is_no_harm,
    judge_option,
    judge_options,
)
from vultron.measure.advice.needed import (
    COORDINATOR,
    NOBODY,
    Ask,
    Concern,
    Controller,
    ControllerKind,
    NeededEvent,
    controller,
    needed_events,
    vendor_controller,
)
from vultron.measure.baselines import (
    ORIGINAL,
    Desideratum,
    Event,
    EventKind,
    VendorDesideratum,
    desiderata_readings,
    scope_desiderata,
)
from vultron.measure.standing import DesideratumStatus

_S = DesideratumStatus
_K = EventKind
_K1, _K2, _K3 = (VendorDesideratum(d, 1) for d in scope_desiderata()[:3])
_HALF = Fraction(1, 2)


def _case(name: str) -> Case:
    (found,) = [c for c in CASES if c.name == name]
    return found


_CASE = _case("ready-unready embargo")
_LABELS: tuple[Option, ...] = _CASE.options[:4]
"""Real options, used as labels for judgments built by hand."""


def _named(notation: str) -> Desideratum:
    (found,) = [d for d in ORIGINAL if d.notation == notation]
    return found


def _met(key: VendorDesideratum) -> GoalJudgment:
    return GoalJudgment(key, _S.MET, _S.IN_PLAY)


def _broken(key: VendorDesideratum) -> GoalJudgment:
    return GoalJudgment(key, _S.BROKEN, _S.IN_PLAY)


def _gone(key: VendorDesideratum) -> GoalJudgment:
    return GoalJudgment(key, _S.NO_LONGER_APPLIES, _S.IN_PLAY)


def _in_play(
    key: VendorDesideratum, likelihood: Fraction, chance: Fraction = _HALF
) -> GoalJudgment:
    return GoalJudgment(key, _S.IN_PLAY, _S.IN_PLAY, likelihood, chance)


def _same(key: VendorDesideratum) -> GoalJudgment:
    return _in_play(key, _HALF)


def _option(label: int, *goals: GoalJudgment) -> OptionJudgment:
    return OptionJudgment(_LABELS[label], goals)


@pytest.mark.spec("SHD-03-002")
@pytest.mark.spec("SHD-03-001")
@pytest.mark.spec("SHD-03-007")
@pytest.mark.parametrize("case", ALL_CASES, ids=str)
def test_each_option_gives_each_desideratum_of_the_case_one_of_the_six_states(
    case: Case,
) -> None:
    judgment = judge_options(case.prefix, case.options)
    assert {step_of(a.option) for a in judgment.options} == set(case.options)
    for advised in judgment.options:
        goals = advised.judgment.goals
        assert [g.key for g in goals] == list(judgment.desiderata)
        for goal in goals:
            assert goal.state in DesideratumStatus
            in_play = goal.state is _S.IN_PLAY
            assert (goal.zone is not None) == in_play
            assert (goal.mark is not None) == in_play


@pytest.mark.spec("SHD-03-001")
@pytest.mark.parametrize("case", CASES, ids=str)
def test_a_vendors_own_fix_changes_no_other_vendors_reading(
    case: Case,
) -> None:
    """Each vendor's desiderata are read on its own projection of the case,
    so a vendor's own fix or deployment changes its own reading and leaves
    every other vendor's reading as it was."""
    desiderata = case_desiderata(len(case.prefix.state.vendors))
    before = desiderata_readings(case.prefix)
    own = [m for m in case.options if m.event.kind in (_K.F, _K.D)]
    assert own
    for option in own:
        after = desiderata_readings(case.prefix.then(option))
        mine = [k for k in desiderata if k.vendor == option.event.vendor]
        others = [k for k in desiderata if k.vendor != option.event.vendor]
        assert others
        assert any(after[k] != before[k] for k in mine), option.event
        assert [after[k] for k in others] == [before[k] for k in others]


@pytest.mark.spec("SHD-03-014")
def test_the_states_after_options_hold_met_broken_in_play_and_no_longer_applies() -> (
    None
):
    """A deployment meets, publication breaks, and an early embargo end leaves
    the own-terms exit desideratum behind, in one real case."""
    judgment = judge_options(_CASE.prefix)
    fix_before_exit = VendorDesideratum(
        next(d for d in scope_desiderata() if "ExOwn$" in d.notation), 2
    )
    deploy = VendorDesideratum(_named(r"$\evD \prec \evP$"), 1)
    fix = VendorDesideratum(_named(r"$\evF \prec \evP$"), 2)

    def state(kind: EventKind, key: VendorDesideratum) -> DesideratumStatus:
        option = next(m for m in _CASE.options if m.event.kind is kind)
        (goal,) = [
            g for g in judgment.of(option).judgment.goals if g.key == key
        ]
        return goal.state

    assert state(_K.D, deploy) is _S.MET
    assert state(_K.P, fix) is _S.BROKEN
    assert state(_K.D, fix) is _S.IN_PLAY
    assert state(_K.EXIT_OTHER, fix_before_exit) is _S.NO_LONGER_APPLIES


def test_judgment_reads_unobservable_desiderata_as_unknown_after_every_option() -> (
    None
):
    from vultron.core.states.cs_invariants import CSEvent

    judgment = judge_options(_CASE.prefix, unobservable=frozenset({CSEvent.A}))
    for advised in judgment.options:
        for goal in advised.judgment.goals:
            orders_a = "evA$" in vendor_key(goal.key).desideratum.notation
            assert (goal.state is _S.UNKNOWN) == orders_a


@pytest.mark.spec("SHD-03-010")
def test_an_option_beats_one_it_ranks_at_least_as_high_as_and_higher_once() -> (
    None
):
    x = _option(0, _met(_K1), _same(_K2))
    y = _option(1, _same(_K1), _same(_K2))
    assert beats(x, y)
    assert not beats(y, x)
    assert better_on(x, y) == (_K1,)
    assert not beats(x, x)


@pytest.mark.spec("SHD-03-010")
def test_options_each_higher_on_some_desideratum_are_a_trade_off() -> None:
    x = _option(0, _met(_K1), _broken(_K2))
    y = _option(1, _same(_K1), _same(_K2))
    assert not beats(x, y)
    assert not beats(y, x)


@pytest.mark.spec("SHD-03-010")
def test_two_likelihoods_in_one_zone_compare_equal() -> None:
    x = _option(0, _in_play(_K1, Fraction(6, 10)), _same(_K2))
    y = _option(1, _in_play(_K1, Fraction(4, 10)), _same(_K2))
    assert not beats(x, y)
    likely = _option(2, _in_play(_K1, Fraction(7, 10)), _same(_K2))
    assert beats(likely, x)


@pytest.mark.spec("SHD-03-010")
def test_broken_and_no_longer_applies_compare_equal() -> None:
    assert not beats(_option(0, _broken(_K1)), _option(1, _gone(_K1)))
    assert not beats(_option(1, _gone(_K1)), _option(0, _broken(_K1)))
    assert beats(
        _option(2, _in_play(_K1, Fraction(1, 10))), _option(0, _gone(_K1))
    )


@pytest.mark.spec("SHD-03-017")
@pytest.mark.parametrize("hidden", [_S.UNKNOWN, _S.UNSCORED])
def test_unknown_and_not_scored_desiderata_change_no_comparison(
    hidden: DesideratumStatus,
) -> None:
    unread = GoalJudgment(_K3, hidden, hidden)
    x = _option(0, _met(_K1), _same(_K2), unread)
    y = _option(1, _same(_K1), _same(_K2), unread)
    assert beats(x, y)
    tied = _option(2, _same(_K1), _same(_K2), unread)
    assert not beats(tied, y)
    assert not beats(y, tied)
    assert better_on(x, y) == (_K1,)


def test_options_judged_on_different_desiderata_do_not_compare() -> None:
    with pytest.raises(ValueError, match="different desiderata"):
        beats(_option(0, _met(_K1)), _option(1, _met(_K2)))


@pytest.mark.spec("SHD-03-011")
@pytest.mark.parametrize(
    ("goals", "no_harm"),
    [
        ((_met(_K1), _same(_K2)), True),
        ((_in_play(_K1, Fraction(51, 100)), _same(_K2)), False),
        ((_in_play(_K1, Fraction(7, 10), Fraction(6, 10)), _same(_K2)), True),
        ((_met(_K1), _gone(_K2)), True),
        ((_met(_K1), _in_play(_K2, Fraction(49, 100))), True),
        ((_met(_K1), _in_play(_K2, Fraction(8, 10), Fraction(9, 10))), True),
        ((_met(_K1), _in_play(_K2, Fraction(6, 10), Fraction(7, 10))), False),
        ((_met(_K1), _in_play(_K2, Fraction(3, 10), Fraction(4, 10))), False),
        ((_met(_K1), _broken(_K2)), False),
        ((_same(_K1), _same(_K2)), False),
        ((_same(_K1), _gone(_K2)), False),
    ],
)
def test_a_no_harm_option_meets_or_improves_one_and_breaks_or_risks_none(
    goals: tuple[GoalJudgment, ...], no_harm: bool
) -> None:
    """A desideratum that no longer applies is no loss, and no gain.  A move
    inside its zone is neither gain nor harm; a move to another zone is."""
    assert is_no_harm(_option(0, *goals)) is no_harm


@pytest.mark.spec("SHD-03-011")
def test_an_option_that_raises_the_risk_to_any_goal_is_not_no_harm() -> None:
    """Raising the risk to a desideratum, a move to a lower zone, is
    recoverable, unlike breaking it, but the no-harm group still excludes
    it: an option that meets one desideratum and raises the risk to another
    is a trade-off, and gives the second up as raised risk."""
    risked = _in_play(_K2, Fraction(6, 10), Fraction(7, 10))
    option = _option(0, _met(_K1), risked)
    assert risked.move is Move.RAISES_RISK
    assert option.gives_up == (risked,)
    assert not is_no_harm(option)
    (placed,) = advise_judgments([option])
    assert placed.group is Group.TRADE_OFF


@pytest.mark.spec("SHD-03-011")
def test_an_unbeaten_option_whose_only_gain_is_inside_a_zone_is_not_no_harm() -> (
    None
):
    """An option that nothing beats and that is not neutral, since it moves a
    desideratum to no longer applies, but whose only rise stays inside its
    zone, gains nothing: it is a trade-off, not a no-harm option."""
    lifts = _in_play(_K1, Fraction(51, 100))
    option = _option(0, lifts, _gone(_K2))
    assert lifts.mark is Mark.UP
    assert lifts.move is None
    assert option.gains == ()
    assert not is_neutral(option)
    assert not is_no_harm(option)
    (placed,) = advise_judgments([option])
    assert placed.group is Group.TRADE_OFF


@pytest.mark.spec("SHD-03-011")
def test_the_advice_puts_no_harm_options_first_then_trade_offs_then_beaten_ones() -> (
    None
):
    beaten_twice = _option(0, _same(_K1), _same(_K2), _broken(_K3))
    trade_off = _option(1, _same(_K1), _met(_K2), _broken(_K3))
    beaten_once = _option(2, _same(_K1), _same(_K2), _same(_K3))
    no_harm = _option(3, _met(_K1), _same(_K2), _same(_K3))
    placed = advise_judgments([beaten_twice, trade_off, beaten_once, no_harm])
    assert [(a.judgment, a.group) for a in placed] == [
        (no_harm, Group.NO_HARM),
        (trade_off, Group.TRADE_OFF),
        (beaten_twice, Group.BEATEN),
        (beaten_once, Group.BEATEN),
    ]
    by = {a.judgment: a.beaten_by for a in placed}
    assert [(b.option, b.better_on) for b in by[beaten_once]] == [
        (no_harm.option, (_K1,))
    ]
    assert [(b.option, b.better_on) for b in by[beaten_twice]] == [
        (trade_off.option, (_K2,)),
        (beaten_once.option, (_K3,)),
        (no_harm.option, (_K1, _K3)),
    ]
    assert by[no_harm] == ()
    assert by[trade_off] == ()


@pytest.mark.spec("SHD-03-011")
def test_an_option_that_nothing_beats_and_that_moves_no_desideratum_is_neutral() -> (
    None
):
    """An option that nothing beats and that moves no desideratum to another
    state or zone is neutral, shown after the trade-offs.  A change inside a
    zone, up or down, keeps its mark and moves nothing."""
    still = _option(0, _same(_K1), _same(_K2))
    trade_off = _option(1, _met(_K1), _broken(_K2))
    dips = _option(2, _same(_K1), _in_play(_K2, Fraction(49, 100)))
    lifts = _option(3, _in_play(_K1, Fraction(51, 100)), _same(_K2))
    drops = _option(
        0, _same(_K1), _in_play(_K2, Fraction(6, 10), Fraction(7, 10))
    )
    placed = advise_judgments([still, trade_off, dips, lifts])
    assert [(a.judgment, a.group) for a in placed] == [
        (trade_off, Group.TRADE_OFF),
        (still, Group.NEUTRAL),
        (dips, Group.NEUTRAL),
        (lifts, Group.NEUTRAL),
    ]
    assert dips.goals[1].mark is Mark.DOWN
    assert lifts.goals[0].mark is Mark.UP
    assert all(is_neutral(o) for o in (still, dips, lifts))
    assert not is_neutral(trade_off)
    assert not is_neutral(drops)


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        (Event(_K.F, 2), vendor_controller(2)),
        (Event(_K.D, 1), vendor_controller(1)),
        (Event(_K.ACCEPTED, 3), vendor_controller(3)),
        (Event(_K.V, 2), COORDINATOR),
        (Event(_K.P), COORDINATOR),
        (Event(_K.EXIT_OWN_TERMS), COORDINATOR),
        (Event(_K.X), NOBODY),
        (Event(_K.A), NOBODY),
    ],
)
def test_each_event_has_one_controller(event: Event, expected: object) -> None:
    assert controller(event) == expected


def _deploy() -> OptionJudgment:
    (option,) = [m for m in _CASE.options if m.event == Event(_K.D, 1)]
    return judge_options(_CASE.prefix, [option]).of(option).judgment


@pytest.mark.spec("SHD-03-012")
def test_each_option_lists_what_has_to_go_right_by_controller() -> None:
    """After vendor 1 deploys, vendor 2's fix has to come before publication,
    publication before an exploit, and an exploit before attacks."""
    judgment = _deploy()
    in_play = {g.key for g in judgment.goals if g.state is _S.IN_PLAY}
    assert {n.goal for n in judgment.needed} <= in_play
    fix = VendorDesideratum(_named(r"$\evF \prec \evP$"), 2)
    warn = VendorDesideratum(_named(r"$\evP \prec \evX$"), 1)
    exploit = VendorDesideratum(_named(r"$\evX \prec \evA$"), 1)
    assert NeededEvent(
        fix, Event(_K.F, 2), Event(_K.P), vendor_controller(2)
    ) in (judgment.needed)
    assert NeededEvent(warn, Event(_K.P), Event(_K.X), COORDINATOR) in (
        judgment.needed
    )
    assert NeededEvent(exploit, Event(_K.X), Event(_K.A), NOBODY) in (
        judgment.needed
    )
    met = VendorDesideratum(_named(r"$\evD \prec \evP$"), 1)
    assert all(n.goal != met for n in judgment.needed)
    viewer = vendor_controller(2)
    assert {n.concern(viewer) for n in judgment.needed} == set(Concern)
    nobody = judgment.needed_by(Concern.NOBODY, viewer)
    assert all(n.controller == NOBODY for n in nobody)


@pytest.mark.spec("SHD-03-018")
def test_an_ask_names_the_other_participant_and_its_stakes_and_no_score() -> (
    None
):
    judgment = _deploy()
    assert Ask._fields == ("participant", "event", "stakes")
    asks = {
        (a.participant, a.event): a
        for a in judgment.asks(vendor_controller(1))
    }
    fix = asks[(vendor_controller(2), Event(_K.F, 2))]
    assert VendorDesideratum(_named(r"$\evF \prec \evP$"), 2) in fix.stakes
    assert all(vendor_key(key).vendor == 2 for key in fix.stakes)
    assert (COORDINATOR, Event(_K.P)) in asks
    assert all(a.participant != NOBODY for a in asks.values())
    assert all(a.participant != vendor_controller(1) for a in asks.values())
    assert len(asks) == len(judgment.asks(vendor_controller(1)))
    own = {
        (a.participant, a.event) for a in judgment.asks(vendor_controller(2))
    }
    assert (vendor_controller(2), Event(_K.F, 2)) not in own
    assert judgment.asks(None) == ()


@pytest.mark.spec("SHD-03-007")
def test_every_view_judges_every_desideratum_of_the_case() -> None:
    every = case_desiderata(2)
    assert every == tuple(
        VendorDesideratum(d, v) for v in (1, 2) for d in scope_desiderata()
    )
    for viewer in (None, vendor_controller(1), vendor_controller(2)):
        judgment = judge_options(_CASE.prefix, viewer=viewer)
        assert judgment.desiderata == every
        assert all(
            [g.key for g in a.judgment.goals] == list(every)
            for a in judgment.options
        )
    with pytest.raises(ValueError, match="at least one vendor"):
        case_desiderata(0)


@pytest.mark.spec("SHD-03-019")
def test_a_participants_view_lists_only_its_own_options() -> None:
    """Vendor 1's fix is ready and vendor 2's is not: vendor 2's list holds
    vendor 2's fix, vendor 1's list holds no fix, and the whole case's view
    shows that vendor 2 can create its fix."""
    own_fix, other_fix = Event(_K.F, 1), Event(_K.F, 2)
    own = judge_options(_CASE.prefix, viewer=vendor_controller(2))
    other = judge_options(_CASE.prefix, viewer=vendor_controller(1))
    case = judge_options(_CASE.prefix)
    assert other_fix in {step_of(a.option).event for a in own.options}
    assert not {own_fix, other_fix} & {
        step_of(a.option).event for a in other.options
    }
    assert other_fix in {step_of(a.option).event for a in case.options}
    assert own_fix not in {step_of(a.option).event for a in case.options}
    for viewer, judgment in (
        (vendor_controller(2), own),
        (vendor_controller(1), other),
    ):
        assert judgment.options
        assert all(
            controller(step_of(a.option).event) == viewer
            for a in judgment.options
        )
    assert {step_of(a.option) for a in case.options} == set(_CASE.options)


@pytest.mark.spec("SHD-03-019")
def test_the_coordinators_view_lists_only_the_coordinators_options() -> None:
    judgment = judge_options(_CASE.prefix, viewer=COORDINATOR)
    assert judgment.options
    assert all(
        controller(step_of(a.option).event) == COORDINATOR
        for a in judgment.options
    )
    assert {step_of(a.option) for a in judgment.options} == {
        m for m in _CASE.options if controller(m.event) == COORDINATOR
    }


@pytest.mark.spec("SHD-03-018")
def test_the_advice_sorts_needs_and_gives_asks_for_its_own_viewer() -> None:
    """The advice's viewer sorts each option's needed events and gives its
    asks; the whole case's view gives none."""
    (deploy,) = [m for m in _CASE.options if m.event == Event(_K.D, 1)]
    mine = judge_options(_CASE.prefix, [deploy], viewer=vendor_controller(1))
    whole = judge_options(_CASE.prefix, [deploy])
    judgment = mine.of(deploy).judgment
    assert mine.viewer == vendor_controller(1)
    assert mine.asks(deploy) == judgment.asks(vendor_controller(1))
    assert mine.asks(deploy)
    assert mine.needed_by(deploy, Concern.OTHER) == judgment.needed_by(
        Concern.OTHER, vendor_controller(1)
    )
    assert whole.asks(deploy) == ()
    assert whole.needed_by(deploy, Concern.OTHER) == ()


def test_an_option_that_is_no_step_from_the_case_is_refused() -> None:
    other = _case("unready-unready no-embargo").options[0]
    with pytest.raises(ValueError, match="not a step"):
        judge_option(_CASE.prefix, other, case_desiderata(2))


def test_an_option_the_advice_did_not_judge_has_no_place() -> None:
    judgment = judge_options(_CASE.prefix, _CASE.options[:1])
    with pytest.raises(KeyError, match="not a judged option"):
        judgment.of(_CASE.options[1])


def test_a_controller_names_its_kind_and_its_vendor() -> None:
    assert str(vendor_controller(2)) == "vendor 2"
    assert str(COORDINATOR) == "coordinator"
    assert str(NOBODY) == "nobody"


def test_an_option_judged_for_a_vendor_the_case_lacks_is_refused() -> None:
    key = case_desiderata(3)[-1]
    with pytest.raises(ValueError, match="vendor 3 is not a vendor"):
        judge_option(_CASE.prefix, _CASE.options[0], [key])


@pytest.mark.parametrize(
    ("kind", "number"),
    [
        (ControllerKind.VENDOR, None),
        (ControllerKind.VENDOR, 0),
        (ControllerKind.COORDINATOR, 1),
        (ControllerKind.NOBODY, 2),
    ],
)
def test_only_a_vendor_controller_names_a_vendor(
    kind: ControllerKind, number: int | None
) -> None:
    with pytest.raises(ValueError, match="vendor"):
        Controller(kind, number)


def test_a_desideratum_whose_first_event_has_happened_needs_nothing() -> None:
    """Vendor 1's fix is in the history, so ``F ≺ P`` for vendor 1 needs no
    event, whatever state the classifier gives it."""
    fix = VendorDesideratum(_named(r"$\evF \prec \evP$"), 1)
    assert needed_events(fix, _CASE.prefix) == ()
    later = VendorDesideratum(_named(r"$\evF \prec \evP$"), 2)
    assert [n.event for n in needed_events(later, _CASE.prefix)] == [
        Event(_K.F, 2)
    ]


@pytest.mark.spec("CEH-10-004")
def test_a_group_on_the_left_needs_any_one_of_its_members() -> None:
    """``(F ∨ D) ≺ P`` lists each member as an alternative until one has
    happened (ADR-0227): vendor 1's fix is in the history, so it needs
    nothing; vendor 2 needs its fix or its deployment ahead of ``P``."""
    from vultron.measure.baselines import FirstOf, ordering

    template = _named(r"$\evF \prec \evP$")
    group = FirstOf(frozenset({Event(_K.F, 1), Event(_K.D, 1)}))
    either = template._replace(query=ordering(group, Event(_K.P)))
    assert needed_events(VendorDesideratum(either, 1), _CASE.prefix) == ()
    needed = needed_events(VendorDesideratum(either, 2), _CASE.prefix)
    # Each member is asked of its own controller, in a fixed order.
    assert [(n.event, n.controller) for n in needed] == [
        (Event(_K.D, 2), vendor_controller(2)),
        (Event(_K.F, 2), vendor_controller(2)),
    ]
    assert {n.ahead_of for n in needed} == {Event(_K.P)}


def test_the_completion_goal_needs_its_events_only_until_the_close() -> None:
    """Before the close each completion event still to come is needed ahead
    of it; once the vendor has closed, each can only break the goal and its
    never occurring meets it, so nothing is needed (ADR-0229)."""
    from vultron.measure.baselines import (
        ONE_VENDOR_MODEL,
        PUBLIC_COMPLETION,
        VENDOR_OWN_COMPLETION,
        replay,
    )

    own = VendorDesideratum(VENDOR_OWN_COMPLETION, 1)
    goal = VendorDesideratum(PUBLIC_COMPLETION, 1)
    accepted = replay(
        ONE_VENDOR_MODEL,
        [Event(_K.V, 1), Event(_K.VALIDATED, 1), Event(_K.ACCEPTED, 1)],
    )
    needed = needed_events(goal, accepted) + needed_events(own, accepted)
    assert {n.event for n in needed} == {
        Event(_K.F, 1),
        Event(_K.P),
        Event(_K.EXIT),
    }
    assert {n.ahead_of for n in needed} == {Event(_K.CLOSED, 1)}
    closed = replay(
        ONE_VENDOR_MODEL,
        [
            Event(_K.V, 1),
            Event(_K.VALIDATED, 1),
            Event(_K.ACCEPTED, 1),
            Event(_K.CLOSED, 1),
        ],
    )
    assert needed_events(goal, closed) == ()
