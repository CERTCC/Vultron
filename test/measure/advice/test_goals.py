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

"""One desideratum after one option: state, zone, mark and rank (ADR-0235)."""

from fractions import Fraction

import pytest

from vultron.measure.advice.goals import (
    GAINING_MOVES,
    LOSING_MOVES,
    GoalJudgment,
    GoalRank,
    Mark,
    Move,
    Zone,
    judge_goal,
    mark,
    zone,
)
from vultron.measure.baselines import (
    ChanceReading,
    VendorDesideratum,
    expected_outcome,
    scope_desiderata,
)
from vultron.measure.standing import DesideratumStatus

_S = DesideratumStatus
_KEY = VendorDesideratum(scope_desiderata()[0], 1)
_THIRD, _TWO_THIRDS = Fraction(1, 3), Fraction(2, 3)
_TINY = Fraction(1, 1000)


def _reading(
    value: Fraction | None,
    entered: Fraction = Fraction(1),
    settled: bool | None = None,
) -> ChanceReading:
    """A reading; *settled* is what the history has already decided."""
    return ChanceReading(
        value, entered, expected_outcome(entered, value), settled
    )


@pytest.mark.spec("SHD-03-008")
@pytest.mark.parametrize(
    ("likelihood", "expected"),
    [
        (Fraction(0), Zone.UNLIKELY),
        (_THIRD - _TINY, Zone.UNLIKELY),
        (_THIRD, Zone.TOSS_UP),
        (Fraction(1, 2), Zone.TOSS_UP),
        (_TWO_THIRDS, Zone.TOSS_UP),
        (_TWO_THIRDS + _TINY, Zone.LIKELY),
        (Fraction(1), Zone.LIKELY),
    ],
)
def test_a_zone_holds_one_third_and_two_thirds_in_the_toss_up(
    likelihood: Fraction, expected: Zone
) -> None:
    assert zone(likelihood) is expected


@pytest.mark.parametrize("likelihood", [Fraction(-1, 10), Fraction(11, 10)])
def test_a_zone_refuses_a_likelihood_outside_zero_to_one(
    likelihood: Fraction,
) -> None:
    with pytest.raises(ValueError, match="likelihood"):
        zone(likelihood)


@pytest.mark.spec("SHD-03-009")
@pytest.mark.parametrize(
    ("likelihood", "chance", "expected"),
    [
        (Fraction(1, 2), Fraction(1, 2), Mark.SAME),
        (Fraction(1, 2) + _TINY, Fraction(1, 2), Mark.UP),
        (Fraction(1, 2) - _TINY, Fraction(1, 2), Mark.DOWN),
        (Fraction(9, 10), Fraction(1, 2), Mark.UP),
        (Fraction(9, 10), Fraction(1, 10), Mark.JUMP_UP),
        (Fraction(1, 10), Fraction(9, 10), Mark.JUMP_DOWN),
        (Fraction(1, 2), Fraction(9, 10), Mark.DOWN),
        (_TWO_THIRDS + _TINY, _THIRD - _TINY, Mark.JUMP_UP),
        (_TWO_THIRDS, _THIRD - _TINY, Mark.UP),
    ],
)
def test_a_mark_is_equal_only_for_no_change_and_jumps_only_across_the_toss_up(
    likelihood: Fraction, chance: Fraction, expected: Mark
) -> None:
    assert mark(likelihood, chance) is expected


@pytest.mark.spec("SHD-03-007")
@pytest.mark.parametrize(
    ("before", "after", "state"),
    [
        (
            _reading(Fraction(1, 2)),
            _reading(Fraction(1), settled=True),
            _S.MET,
        ),
        (
            _reading(Fraction(1, 2)),
            _reading(Fraction(0), settled=False),
            _S.BROKEN,
        ),
        (_reading(Fraction(1, 2)), _reading(Fraction(0)), _S.BROKEN),
        (
            _reading(Fraction(1, 2), Fraction(1, 2)),
            _reading(None, Fraction(0), settled=True),
            _S.MET,
        ),
        (_reading(Fraction(1, 2)), _reading(Fraction(3, 4)), _S.IN_PLAY),
        (
            _reading(Fraction(1, 2), Fraction(1, 2)),
            _reading(None, Fraction(0)),
            _S.NO_LONGER_APPLIES,
        ),
    ],
)
def test_a_scored_desideratum_takes_the_classifiers_state_after_the_option(
    before: ChanceReading, after: ChanceReading, state: DesideratumStatus
) -> None:
    goal = judge_goal(_KEY, before, after)
    assert goal.state is state
    assert goal.before is _S.IN_PLAY
    in_play = state is _S.IN_PLAY
    assert (goal.zone is not None) == in_play
    assert (goal.mark is not None) == in_play


@pytest.mark.spec("SHD-03-007")
def test_an_unobservable_desideratum_is_unknown_and_has_no_rank() -> None:
    goal = judge_goal(
        _KEY, _reading(Fraction(1, 2)), _reading(Fraction(1)), unknown=True
    )
    assert goal.state is _S.UNKNOWN
    assert goal.rank is None
    assert goal.zone is None
    assert goal.move is None


@pytest.mark.spec("SHD-03-007")
def test_a_desideratum_with_no_reading_is_not_scored_and_has_no_rank() -> None:
    goal = judge_goal(_KEY, None, None)
    assert goal.state is _S.UNSCORED
    assert goal.rank is None
    assert goal.zone is None
    assert goal.move is None


def test_an_option_is_read_at_both_points_or_neither() -> None:
    with pytest.raises(ValueError, match="both points"):
        judge_goal(_KEY, _reading(Fraction(1, 2)), None)


@pytest.mark.spec("SHD-03-015")
@pytest.mark.spec("SHD-03-016")
def test_an_option_that_only_lowers_the_chance_of_entering_the_scope_marks_equal() -> (
    None
):
    """The likelihood and the chance value are read among the futures that
    enter the scope.  The expected outcome, which counts a never-entered
    scope as met, would read this option as a rise."""
    before = _reading(Fraction(1, 2), Fraction(1))
    after = _reading(Fraction(1, 2), Fraction(1, 2))
    assert after.outcome > before.outcome
    goal = judge_goal(_KEY, before, after)
    assert goal.state is _S.IN_PLAY
    assert goal.likelihood == goal.chance == Fraction(1, 2)
    assert goal.mark is Mark.SAME
    assert goal.move is None


@pytest.mark.spec("SHD-03-010")
def test_the_ranks_put_met_first_and_broken_level_with_no_longer_applies() -> (
    None
):
    def rank(
        state: DesideratumStatus, likelihood: Fraction | None = None
    ) -> GoalRank | None:
        return GoalJudgment(
            _KEY, state, _S.IN_PLAY, likelihood, likelihood
        ).rank

    assert [
        rank(_S.MET),
        rank(_S.IN_PLAY, Fraction(9, 10)),
        rank(_S.IN_PLAY, Fraction(1, 2)),
        rank(_S.IN_PLAY, Fraction(1, 10)),
        rank(_S.BROKEN),
    ] == [
        GoalRank.MET,
        GoalRank.LIKELY,
        GoalRank.TOSS_UP,
        GoalRank.UNLIKELY,
        GoalRank.LOST,
    ]
    assert list(GoalRank) == sorted(GoalRank)
    assert rank(_S.BROKEN) == rank(_S.NO_LONGER_APPLIES) == GoalRank.LOST
    assert rank(_S.UNKNOWN) is None
    assert rank(_S.UNSCORED) is None


@pytest.mark.parametrize(
    ("goal", "move"),
    [
        (GoalJudgment(_KEY, _S.MET, _S.IN_PLAY), Move.MEETS),
        (GoalJudgment(_KEY, _S.MET, _S.MET), None),
        (GoalJudgment(_KEY, _S.BROKEN, _S.IN_PLAY), Move.BREAKS),
        (GoalJudgment(_KEY, _S.BROKEN, _S.BROKEN), None),
        (GoalJudgment(_KEY, _S.NO_LONGER_APPLIES, _S.IN_PLAY), None),
        (
            GoalJudgment(
                _KEY,
                _S.IN_PLAY,
                _S.IN_PLAY,
                Fraction(1, 2) + _TINY,
                Fraction(1, 2),
            ),
            None,
        ),
        (
            GoalJudgment(
                _KEY,
                _S.IN_PLAY,
                _S.IN_PLAY,
                Fraction(1, 2) - _TINY,
                Fraction(1, 2),
            ),
            None,
        ),
        (
            GoalJudgment(
                _KEY,
                _S.IN_PLAY,
                _S.IN_PLAY,
                Fraction(2, 3) + _TINY,
                Fraction(2, 3),
            ),
            Move.IMPROVES_ODDS,
        ),
        (
            GoalJudgment(
                _KEY,
                _S.IN_PLAY,
                _S.IN_PLAY,
                Fraction(1, 3) - _TINY,
                Fraction(1, 3),
            ),
            Move.RAISES_RISK,
        ),
        (
            GoalJudgment(
                _KEY, _S.IN_PLAY, _S.IN_PLAY, Fraction(1, 2), Fraction(1, 2)
            ),
            None,
        ),
    ],
)
def test_an_option_meets_improves_odds_raises_risk_or_breaks_by_zone(
    goal: GoalJudgment, move: Move | None
) -> None:
    """Meets and breaks are for good; improves odds and raises risk are a
    move to a higher or lower zone.  A rise or fall inside a zone, however
    small, is no move: it shows only as its mark.  A desideratum that no
    longer applies is not a loss."""
    assert goal.move is move
    assert goal.advances is (move in GAINING_MOVES)
    assert goal.harms is (move in LOSING_MOVES)


@pytest.mark.parametrize(
    ("goal", "advances"),
    [
        (GoalJudgment(_KEY, _S.MET, _S.IN_PLAY), True),
        (GoalJudgment(_KEY, _S.MET, _S.MET), False),
        (GoalJudgment(_KEY, _S.BROKEN, _S.IN_PLAY), False),
        (
            GoalJudgment(
                _KEY,
                _S.IN_PLAY,
                _S.IN_PLAY,
                Fraction(1, 2) + _TINY,
                Fraction(1, 2),
            ),
            False,
        ),
        (
            GoalJudgment(
                _KEY,
                _S.IN_PLAY,
                _S.IN_PLAY,
                Fraction(2, 3) + _TINY,
                Fraction(2, 3),
            ),
            True,
        ),
        (
            GoalJudgment(
                _KEY,
                _S.IN_PLAY,
                _S.IN_PLAY,
                Fraction(1, 3) - _TINY,
                Fraction(1, 3),
            ),
            False,
        ),
    ],
)
def test_an_option_advances_a_desideratum_only_by_meeting_it_or_a_higher_zone(
    goal: GoalJudgment, advances: bool
) -> None:
    """A rise inside a zone keeps its ``+`` mark but advances nothing, as a
    fall inside a zone is no harm."""
    assert goal.advances is advances


def test_an_in_play_state_with_no_future_in_scope_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The judgment reads a likelihood only where the classifier says in
    play; a classifier that put a desideratum in play with no future in its
    scope would leave nothing to read."""
    from vultron.measure.advice import goals

    monkeypatch.setattr(goals, "desideratum_status", lambda _: _S.IN_PLAY)
    gone = _reading(None, Fraction(0))
    with pytest.raises(ValueError, match="no future that enters its scope"):
        judge_goal(_KEY, gone, gone)


@pytest.mark.parametrize(
    ("state", "likelihood", "chance"),
    [
        (_S.IN_PLAY, None, Fraction(1, 2)),
        (_S.IN_PLAY, Fraction(1, 2), None),
        (_S.IN_PLAY, Fraction(3, 2), Fraction(1, 2)),
        (_S.MET, Fraction(1), Fraction(1, 2)),
        (_S.BROKEN, None, Fraction(1, 2)),
    ],
)
def test_a_likelihood_is_held_exactly_by_an_in_play_desideratum(
    state: DesideratumStatus,
    likelihood: Fraction | None,
    chance: Fraction | None,
) -> None:
    with pytest.raises(ValueError, match="likelihood"):
        GoalJudgment(_KEY, state, _S.IN_PLAY, likelihood, chance)
