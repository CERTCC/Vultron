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

"""The case narrative's hindsight marks as rows: icon, note and shade (#6672)."""

from typing import Any

import pytest

from test.shadow.dashboard.view._support import NAMES, VENDOR, narrative_line
from test.shadow.wording import MARK_ICONS
from vultron.core.states.cs import CS
from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.rm import RM
from vultron.measure.advice import (
    BAND_COLOUR_MAPS,
    Band,
    HindsightMark,
    NarrativeMark,
)
from vultron.measure.advice.goals import Mark, Move, Zone
from vultron.measure.advice.hindsight import (
    CONSENT_ONLY,
    DID_AS_WELL,
    NO_STATE_CHANGE,
    BeatingOption,
    GoalChange,
    StepGoals,
    Verdict,
)
from vultron.measure.baselines import EventKind
from vultron.measure.standing import CSOption, DesideratumStatus, RMOption
from vultron.shadow.dashboard import view
from vultron.shadow.dashboard.view import marks

_RM_ACCEPT = RMOption(
    participant=VENDOR, source=RM.VALID, destination=RM.ACCEPTED
)
_PUBLISH = CSOption(
    participant=VENDOR,
    event=CSEvent.P,
    source=CS.Vfdpxa,
    destination=CS.VfdPxa,
)


def _marked(**fields: Any) -> NarrativeMark:
    return NarrativeMark(**{"log_index": 0, **fields})


_SUB_OPTIMAL = _marked(
    mark=HindsightMark.SUB_OPTIMAL,
    option=_RM_ACCEPT,
    band=Band.TRADE_OFF,
    layer=2,
    deepest_layer=3,
    note=DID_AS_WELL,
)


def test_every_hindsight_mark_has_an_icon_of_its_own_shape() -> None:
    """The icons differ in shape, so a mark reads without its shade."""
    assert set(marks.HINDSIGHT_ICONS) == set(HindsightMark)
    assert len(set(marks.HINDSIGHT_ICONS.values())) == len(HindsightMark)
    assert marks.HINDSIGHT_ICONS[HindsightMark.BEST] == "⭐"
    assert marks.HINDSIGHT_ICONS[HindsightMark.CHANCE] == "🎲"
    assert marks.HINDSIGHT_ICONS[HindsightMark.NEUTRAL] == "➖"
    assert marks.HINDSIGHT_ICONS[HindsightMark.NOT_GRADED] == "🔘"


def test_every_mark_label_is_one_of_the_seven_and_none_is_empty() -> None:
    """#6888 AC-1: every line's mark is one of ⭐ 👍 ⚠️ ➖ 👎 🎲 🔘, and no
    label says "not a move"."""
    assert set(marks.HINDSIGHT_ICONS.values()) == MARK_ICONS
    assert all(
        mark.value and "move" not in mark.value for mark in HindsightMark
    )


def test_a_marked_row_carries_its_mark_beside_its_log_index() -> None:
    (row,) = marks.marked_narrative_rows(
        [narrative_line()], NAMES, [_SUB_OPTIMAL]
    )
    assert list(row)[:2] == ["#", marks.HINDSIGHT_COLUMN]
    assert row[marks.HINDSIGHT_COLUMN] == "⚠️ sub-optimal"


def test_a_sub_optimal_line_a_harm_free_option_dominated_says_so() -> None:
    """AC-3: the dominated-by-harm-free note shows on the ⚠️ line."""
    (row,) = marks.marked_narrative_rows(
        [narrative_line()], NAMES, [_SUB_OPTIMAL]
    )
    note = row[marks.HINDSIGHT_NOTE_COLUMN]
    assert note == f"RM Accept (Vendor): {DID_AS_WELL}"


def test_a_case_wide_option_names_no_participant_in_its_note() -> None:
    """A publication moves the case's state, whoever's option it is."""
    mark = _marked(
        mark=HindsightMark.BEST,
        option=_PUBLISH,
        band=Band.HARM_FREE,
        layer=1,
        deepest_layer=1,
    )
    assert marks.mark_note(mark, NAMES) == "CS Public becomes aware"


def test_a_line_that_is_not_graded_says_why() -> None:
    mark = _marked(mark=HindsightMark.NOT_GRADED, note=CONSENT_ONLY)
    (row,) = marks.marked_narrative_rows([narrative_line()], NAMES, [mark])
    assert row[marks.HINDSIGHT_COLUMN] == "🔘 not graded"
    assert row[marks.HINDSIGHT_NOTE_COLUMN] == CONSENT_ONLY


def test_a_line_that_changes_no_state_is_neutral_and_says_why() -> None:
    mark = _marked(mark=HindsightMark.NEUTRAL, note=NO_STATE_CHANGE)
    (row,) = marks.marked_narrative_rows([narrative_line()], NAMES, [mark])
    assert row[marks.HINDSIGHT_COLUMN] == "➖ neutral"
    assert row[marks.HINDSIGHT_NOTE_COLUMN] == NO_STATE_CHANGE


def test_a_marked_row_keeps_every_narrative_column_in_order() -> None:
    mark = _marked(mark=HindsightMark.NEUTRAL, note=NO_STATE_CHANGE)
    (plain,) = view.narrative_rows([narrative_line()], NAMES)
    (row,) = marks.marked_narrative_rows([narrative_line()], NAMES, [mark])
    assert [c for c in row if not c.startswith("Hindsight")] == list(plain)
    assert list(row)[-1] == marks.HINDSIGHT_NOTE_COLUMN


def test_marks_that_are_not_one_per_line_are_refused() -> None:
    with pytest.raises(ValueError, match="one per narrative line"):
        marks.marked_narrative_rows(
            [narrative_line(), narrative_line(log_index=1)],
            NAMES,
            [_SUB_OPTIMAL],
        )


def test_a_shaded_mark_takes_its_layers_shade_on_its_bands_legend() -> None:
    """⭐, 👍 and ⚠️ take the shade their layer has on the legend of the
    advice they were graded by; no other mark is shaded."""
    best = _marked(
        mark=HindsightMark.BEST,
        option=_RM_ACCEPT,
        band=Band.HARM_FREE,
        layer=1,
        deepest_layer=3,
    )
    bad = _marked(
        mark=HindsightMark.BAD, option=_RM_ACCEPT, band=Band.UNHELPFUL
    )
    chance = _marked(mark=HindsightMark.CHANCE, note="by chance")
    shades = marks.mark_shades([best, _SUB_OPTIMAL, bad, chance])
    assert shades == (
        view.band_legend_shades(BAND_COLOUR_MAPS[Band.HARM_FREE], 3)[0],
        view.band_legend_shades(BAND_COLOUR_MAPS[Band.TRADE_OFF], 3)[1],
        None,
        None,
    )


def _change(
    after: DesideratumStatus,
    *,
    before_zone: Zone | None = None,
    after_zone: Zone | None = None,
    mark: Mark | None = None,
) -> GoalChange:
    return GoalChange(
        desideratum=r"$\evF \prec \evP$",
        first=(EventKind.F,),
        second=EventKind.P,
        vendor=VENDOR,
        before=DesideratumStatus.IN_PLAY,
        after=after,
        before_zone=before_zone,
        after_zone=after_zone,
        mark=mark,
    )


_MET = _change(DesideratumStatus.MET)
_RAISED = _change(
    DesideratumStatus.IN_PLAY,
    before_zone=Zone.UNLIKELY,
    after_zone=Zone.LIKELY,
    mark=Mark.JUMP_UP,
)
_RISKED = _change(
    DesideratumStatus.IN_PLAY,
    before_zone=Zone.LIKELY,
    after_zone=Zone.TOSS_UP,
    mark=Mark.DOWN,
)
_INSIDE = _change(
    DesideratumStatus.IN_PLAY,
    before_zone=Zone.TOSS_UP,
    after_zone=Zone.TOSS_UP,
    mark=Mark.UP,
)
_EXPOSED = GoalChange(
    desideratum=r"$\evP \prec \evX$",
    first=(EventKind.P,),
    second=EventKind.X,
    vendor=VENDOR,
    before=DesideratumStatus.IN_PLAY,
    after=DesideratumStatus.BROKEN,
)


@pytest.mark.spec("SHD-09-026")
def test_a_goal_change_reads_as_its_desideratum_vendor_and_states() -> None:
    """Each change leads with its move: "meets" and "breaks" for good,
    "improves odds" and "raises risk" for a move to another zone.  A move
    inside a zone shows only as its mark."""
    changes = (_MET, _RAISED, _RISKED, _EXPOSED, _INSIDE)
    assert [c.move for c in changes] == [
        Move.MEETS,
        Move.IMPROVES_ODDS,
        Move.RAISES_RISK,
        Move.BREAKS,
        None,
    ]
    assert view.goal_change_text(_MET, NAMES) == (
        "Fix Ready before Public Awareness for Vendor (meets: in play → met)"
    )
    assert view.goal_change_text(_RAISED, NAMES) == (
        "Fix Ready before Public Awareness for Vendor"
        " (improves odds: in play, unlikely → in play, likely, ++)"
    )
    assert view.goal_change_text(_RISKED, NAMES) == (
        "Fix Ready before Public Awareness for Vendor"
        " (raises risk: in play, likely → in play, toss-up, −)"
    )
    assert view.goal_change_text(_EXPOSED, NAMES) == (
        "Public Awareness before Exploit Public for Vendor"
        " (breaks: in play → broken)"
    )
    assert view.goal_change_text(_INSIDE, NAMES) == (
        "Fix Ready before Public Awareness for Vendor"
        " (in play, toss-up → in play, toss-up, +)"
    )


@pytest.mark.spec("SHD-09-026")
def test_a_not_beaten_line_lists_what_its_step_gained_and_lost() -> None:
    """A step that only gained is no trade, so no trade is named."""
    mark = _marked(
        mark=HindsightMark.BEST,
        option=_RM_ACCEPT,
        band=Band.HARM_FREE,
        layer=1,
        deepest_layer=1,
        goals=StepGoals(verdict=Verdict.NOT_BEATEN, gained=(_MET, _RAISED)),
    )
    (row,) = marks.marked_narrative_rows([narrative_line()], NAMES, [mark])
    assert row[view.GOALS_COLUMN] == (
        "not beaten. gained: Fix Ready before Public Awareness for Vendor"
        " (meets: in play → met); Fix Ready before Public Awareness for"
        " Vendor (improves odds: in play, unlikely → in play, likely, ++)."
        " lost: nothing"
    )


@pytest.mark.spec("SHD-09-026")
def test_a_trade_says_what_it_traded_for_what() -> None:
    """A step that gained one desideratum and lost another is a trade: its
    note lists both with their state changes, then names the trade."""
    mark = _marked(
        mark=HindsightMark.GOOD,
        option=_RM_ACCEPT,
        band=Band.TRADE_OFF,
        layer=1,
        deepest_layer=1,
        goals=StepGoals(
            verdict=Verdict.NOT_BEATEN, gained=(_MET,), lost=(_EXPOSED,)
        ),
    )
    assert view.goals_note(mark, NAMES) == (
        "not beaten. gained: Fix Ready before Public Awareness for Vendor"
        " (meets: in play → met). lost: Public Awareness before Exploit"
        " Public for Vendor (breaks: in play → broken). a trade: traded Public"
        " Awareness before Exploit Public for Vendor for Fix Ready before"
        " Public Awareness for Vendor"
    )


@pytest.mark.spec("SHD-09-025")
def test_a_beaten_line_names_each_option_that_beat_it_and_where() -> None:
    """A beating option a listed option makes reads as that option; one no
    listed option makes reads as its joint event."""
    goals = StepGoals(
        verdict=Verdict.BEATEN,
        beaten_by=(
            BeatingOption(event="P", option=_PUBLISH, better_on=(_MET,)),
            BeatingOption(event="F_1", better_on=(_RAISED,)),
        ),
    )
    mark = _marked(
        mark=HindsightMark.BAD,
        option=_RM_ACCEPT,
        band=Band.UNHELPFUL,
        goals=goals,
    )
    assert view.goals_note(mark, NAMES) == (
        "beaten by CS Public becomes aware, better on Fix Ready before"
        " Public Awareness for Vendor (meets: in play → met) | F_1, better on"
        " Fix Ready before Public Awareness for Vendor (improves odds: in"
        " play, unlikely → in play, likely, ++). gained: nothing. lost: nothing"
    )


def test_a_line_with_no_goal_by_goal_grade_shows_none() -> None:
    mark = _marked(mark=HindsightMark.CHANCE, note="by chance")
    assert view.goals_note(mark, NAMES) == ""


def test_only_a_line_whose_option_has_a_band_is_graded_goal_by_goal() -> None:
    with pytest.raises(ValueError, match="graded goal by goal"):
        _marked(
            mark=HindsightMark.NEUTRAL,
            option=_RM_ACCEPT,
            goals=StepGoals(verdict=Verdict.NOT_BEATEN),
        )
