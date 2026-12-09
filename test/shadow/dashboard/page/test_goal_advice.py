"""The page's goal-by-goal case advice, run headless with Streamlit's
``AppTest`` (ADR-0235): the one picker for whose options, the groups in
order, each option's tables, and the exact likelihoods on request.

Spec: SHD-03-011, SHD-03-020, SHD-03-023.
"""

from __future__ import annotations

from typing import Any

import pytest
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Selectbox

from test.measure.history.builders import (
    OWNER,
    REPORTER,
    VENDOR,
    VENDOR_2,
    two_vendors_ledger,
)
from test.shadow.dashboard._support import TIMEOUT, texts
from vultron.measure.advice import GROUP_ORDER
from vultron.shadow.dashboard.page.goal_advice import WHOSE_KEY
from vultron.shadow.dashboard.view import goal_advice as gv

_NAMES = {OWNER: "Owner", VENDOR: "Vendor A", VENDOR_2: "Vendor B"}

_PAGE = f"""
from test.measure.history.builders import two_vendors_ledger
from vultron.measure.advice import case_goals
from vultron.measure.history import derive_case
from vultron.measure.standing import case_standing
from vultron.shadow.dashboard.page.goal_advice import _show_goal_advice

ledger = two_vendors_ledger().case_ledger()
history, _ = derive_case(ledger)
goals = case_goals(case_standing(ledger), history)
for draw in range(DRAWS):
    _show_goal_advice(goals, {_NAMES!r}, draw)
"""


def _app(draws: int = 1) -> AppTest:
    at = AppTest.from_string(
        _PAGE.replace("DRAWS", str(draws)), default_timeout=TIMEOUT
    ).run()
    assert not at.exception
    return at


def _whose(at: AppTest, draw: int = 0) -> Selectbox[Any]:
    boxes = [b for b in at.selectbox if b.label == gv.WHOSE_OPTIONS]
    return boxes[draw]


def _option_labels(at: AppTest) -> list[str]:
    return [str(e.label).rsplit(" (", 1)[0] for e in at.expander]


@pytest.fixture(scope="module")
def page() -> AppTest:
    return _app()


@pytest.mark.spec("SHD-03-020")
def test_the_one_picker_offers_the_whole_case_and_every_participant(
    page: AppTest,
) -> None:
    """AC-1: one picker, for whose options, set to the whole case."""
    (picker,) = [b for b in page.selectbox if b.label == gv.WHOSE_OPTIONS]
    assert picker.options == [gv.WHOLE_CASE, "Owner", "Vendor A", "Vendor B"]
    assert picker.value is None
    assert "Case advice, goal by goal" in texts(page.subheader)
    assert gv.GOALS_NOTE in texts(page.caption)


@pytest.mark.spec("SHD-03-019", "SHD-03-020")
def test_picking_a_participant_changes_the_options_shown() -> None:
    """AC-1: picking Vendor A lists only its options; the whole case lists
    Vendor B's fix too."""
    at = _app()
    whole = _option_labels(at)
    assert "Vendor B: Fix Ready" in whole
    _whose(at).select(VENDOR).run()
    assert not at.exception
    mine = _option_labels(at)
    assert mine
    assert all(label.startswith("Vendor A: ") for label in mine)
    assert set(mine) < set(whole)


@pytest.mark.spec("SHD-03-011")
def test_the_groups_come_in_order_each_option_with_its_tables(
    page: AppTest,
) -> None:
    """AC-2, AC-4: the group headings in order; each option shows its
    desiderata and what has to go right."""
    markdowns = texts(page.markdown)
    headings = [f"**{gv.GROUP_TITLES[g]}**" for g in GROUP_ORDER]
    positions = [markdowns.index(h) for h in headings]
    assert positions == sorted(positions)
    assert "**What has to go right**" in markdowns
    first = page.expander[0]
    columns = first.dataframe[0].value.columns.tolist()
    assert columns == [
        "State",
        "Desideratum",
        "For",
        "Vendors",
        "Events",
        "Zone",
        "Mark",
        "Change",
    ]
    beaten = [m for m in markdowns if m.startswith("- Beaten by ")]
    assert beaten


@pytest.mark.spec("SHD-03-018")
def test_a_participants_view_shows_its_asks() -> None:
    """AC-4: an "ask that participant to take that action" entry in a
    participant's view, none in the whole case's."""
    at = _app()
    asks = [m for m in texts(at.markdown) if m.startswith("- Ask ")]
    assert not asks
    _whose(at).select(VENDOR).run()
    asks = [m for m in texts(at.markdown) if m.startswith("- Ask ")]
    assert asks
    assert all("to take that action" in a for a in asks)


@pytest.mark.spec("SHD-03-023")
def test_the_exact_likelihoods_show_only_on_request() -> None:
    at = _app()
    (box,) = [c for c in at.checkbox if c.label == gv.EXACT_LIKELIHOODS]
    assert box.value is False
    assert "Likelihood" not in at.expander[0].dataframe[0].value.columns
    box.check().run()
    assert not at.exception
    columns = at.expander[0].dataframe[0].value.columns.tolist()
    assert columns[-2:] == ["Likelihood", "Chance value"]


def test_each_draw_of_a_followed_case_keeps_the_pick() -> None:
    """A followed case draws the section once per reading in one run: each
    draw has its own widgets, and a pick made in one holds in every draw
    after the rerun."""
    at = _app(draws=2)
    assert len([b for b in at.selectbox if b.label == gv.WHOSE_OPTIONS]) == 2
    _whose(at, 0).select(VENDOR_2).run()
    assert not at.exception
    assert [_whose(at, d).value for d in (0, 1)] == [VENDOR_2, VENDOR_2]


def test_a_case_with_nothing_to_judge_says_why() -> None:
    at = AppTest.from_string(
        """
from vultron.measure.advice import NO_VENDOR, CaseGoals
from vultron.shadow.dashboard.page.goal_advice import _show_goal_advice

_show_goal_advice(CaseGoals("urn:uuid:case-1", unjudged=NO_VENDOR), {})
_show_goal_advice(None, {})
""",
        default_timeout=TIMEOUT,
    ).run()
    assert not at.exception
    from vultron.measure.advice import NO_VENDOR

    assert NO_VENDOR in texts(at.caption)
    assert not [b for b in at.selectbox if b.label == gv.WHOSE_OPTIONS]


@pytest.mark.parametrize(
    "kept",
    [("urn:uuid:another-case", VENDOR), ("CASE", "https://example.org/x")],
    ids=["another case's pick", "a participant the case does not hold"],
)
def test_a_pick_kept_for_another_case_or_participant_shows_the_whole_case(
    kept: tuple[str, str],
) -> None:
    at = AppTest.from_string(
        _PAGE.replace("DRAWS", "1"), default_timeout=TIMEOUT
    )
    case_id = two_vendors_ledger().case_ledger().case_id
    at.session_state[WHOSE_KEY] = (
        case_id if kept[0] == "CASE" else kept[0],
        kept[1],
    )
    at.run()
    assert not at.exception
    assert _whose(at).value is None


def test_a_participant_with_no_option_says_so() -> None:
    """The reporter controls no option of the joint model."""
    at = AppTest.from_string(
        """
from test.measure.history.builders import VENDOR, Ledger, seat_vendor
from vultron.measure.advice import case_goals
from vultron.measure.history import derive_case
from vultron.measure.standing import case_standing
from vultron.shadow.dashboard.page.goal_advice import _show_goal_advice

ledger = Ledger()
ledger.standard_genesis()
seat_vendor(ledger, VENDOR, "Vf")
case = ledger.case_ledger()
history, _ = derive_case(case)
_show_goal_advice(case_goals(case_standing(case), history), {})
""",
        default_timeout=TIMEOUT,
    ).run()
    assert not at.exception
    _whose(at).select(REPORTER).run()
    assert not at.exception
    assert gv.NO_OPTIONS in texts(at.caption)
    assert not at.expander


def test_an_option_that_leaves_nothing_in_play_says_nothing_is_needed() -> (
    None
):
    """An option whose desiderata are all settled needs nothing."""
    at = AppTest.from_string(
        """
from vultron.measure.advice import CaseGoals, OptionJudgment
from vultron.shadow.dashboard.page.goal_advice import _show_goal_advice
from test.measure.advice.cases import CASES

(case,) = [c for c in CASES if c.name == "ready-unready embargo"]
option = case.options[0]
judged = OptionJudgment(option, ())
goals = CaseGoals("urn:uuid:case-1", (), (judged,), vendors=("v1", "v2"))
_show_goal_advice(goals, {})
""",
        default_timeout=TIMEOUT,
    ).run()
    assert not at.exception
    assert gv.NOTHING_NEEDED in texts(at.caption)
