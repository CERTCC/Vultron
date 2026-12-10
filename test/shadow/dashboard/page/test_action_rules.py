"""The action rules on the case shadow tool's page, run headless with
Streamlit's ``AppTest`` (#6676 AC-4).

The rv recording reaches the #6492 extension position (the vendor's report
accepted, its fix ready, an embargo active) just after entry #16, and ends
with the embargo exited and the case public: the page's rules follow the
picked point.

A hand-built case where the Case Owner rejects the only proposal before the
vendor's fix is ready shows the terms-goal reject rule's bad mark, flagged.

Spec: SHD-06-001, SHD-06-003, SHD-06-006, SHD-06-009.
"""

from __future__ import annotations

from collections.abc import Hashable
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from test.measure.history.builders import (
    CM,
    EMBARGO_2,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    embargo,
    participant,
    seat_vendor,
    status,
)
from test.shadow.dashboard._support import RV, TIMEOUT, recording_analysis
from test.shadow.dashboard.page._support import page_over_file, point_picker
from vultron.config import config_override
from vultron.measure.action_rules import ResultKind
from vultron.measure.action_rules.blind_spots import EMBARGO_BLIND_SPOT
from vultron.shadow.analysis import point_analysis
from vultron.shadow.dashboard import view

#: Just after this entry of the rv recording the vendor stands at the
#: #6492 extension position.
_EXTENSION_ENTRY = 16

#: The columns of the rules the bands check.
_CHECKED = [
    "Vendor",
    "Result",
    "Rule",
    "Roles",
    "Action",
    "Option",
    "Who",
    "Deciding part",
    "Named desiderata",
    "Note",
]

#: The columns of the rules with no number.
_UNNUMBERED = ["Vendor", "Result", "Rule", "Roles", "Action", "Why no number"]

_DISAGREEMENT = view.RESULT_FLAGS[ResultKind.RULE_DISAGREEMENT]
_MISPLACED = view.RESULT_FLAGS[ResultKind.MISPLACED_RULE]


def _rule_tables(at: AppTest) -> dict[str, list[dict[Hashable, object]]]:
    """The page's two action-rule tables, each as its rows; empty for one
    drawn empty."""
    found: dict[str, list[dict[Hashable, object]]] = {
        "checked": [],
        "unnumbered": [],
    }
    for frame in at.dataframe:
        columns = frame.value.columns.tolist()
        for name, wanted in (
            ("checked", _CHECKED),
            ("unnumbered", _UNNUMBERED),
        ):
            if columns == wanted:
                found[name] = frame.value.to_dict("records")
    return found


def _expected(log_index: int | None) -> view.RuleRows:
    """The rows the view gives the rv case at *log_index*, or now."""
    analysis = recording_analysis(RV)
    if log_index is not None:
        analysis = point_analysis(analysis, log_index)
    assert analysis.standing is not None
    return view.action_rule_rows(
        view.rule_comparisons(analysis.standing), analysis.actor_names
    )


@pytest.fixture
def rv_page(recordings_app: AppTest) -> AppTest:
    """The page over the rv recording, run."""
    at = recordings_app.run()
    at.selectbox[0].select("rv/case-actor.jsonl").run()
    assert not at.exception
    return at


@pytest.mark.spec("SHD-06-001")
@pytest.mark.spec("SHD-06-003")
def test_the_rules_follow_the_picked_point_and_flag_the_extension(
    rv_page: AppTest,
) -> None:
    """At the extension position the page shows the matching rules beside
    the bands and flags the extension rule's disagreement; where the case stands
    now it shows that point's rules, and the flag is gone."""
    now = _rule_tables(rv_page)
    assert "Action rules" in [str(h.value) for h in rv_page.subheader]
    point_picker(rv_page).select(_EXTENSION_ENTRY).run()
    assert not rv_page.exception
    at_point = _rule_tables(rv_page)
    expected = _expected(_EXTENSION_ENTRY)
    assert at_point["checked"] == [dict(r) for r in expected.checked]
    assert at_point["unnumbered"] == [dict(r) for r in expected.unnumbered]
    (extension,) = [
        r
        for r in at_point["checked"]
        if r["Result"] == _DISAGREEMENT and r["Option"] == "em.propose"
    ]
    assert f"cites blind spot #{EMBARGO_BLIND_SPOT}" in str(extension["Note"])
    assert any(
        str(w.value).startswith(f"{expected.flagged} flagged")
        for w in rv_page.warning
    )
    assert now != at_point
    assert now["checked"] == [dict(r) for r in _expected(None).checked]
    assert _DISAGREEMENT not in {r["Result"] for r in now["checked"]}


@pytest.mark.spec("SHD-06-006")
def test_the_rules_with_no_number_are_shown_apart(rv_page: AppTest) -> None:
    """An unscored rule is listed with why it has no number, never with a
    deciding part."""
    tables = _rule_tables(rv_page)
    assert tables["unnumbered"]
    assert {r["Result"] for r in tables["unnumbered"]} <= {
        view.RESULT_FLAGS[ResultKind.UNSCORED_RULE],
        view.UNDECIDED_FLAG,
    }
    assert all(r["Why no number"] for r in tables["unnumbered"])
    (expander,) = [
        e for e in rv_page.expander if str(e.label).startswith("Rules with")
    ]
    assert str(expander.label).endswith(f"({len(tables['unnumbered'])})")


_MISPLACED_PAGE = """
from test.measure.action_rules.builders import make_rule
from test.measure.history.builders import two_vendors_ledger
from vultron.enums.roles import CVDRole
from vultron.measure.standing import case_standing
from vultron.shadow.dashboard.page.action_rules import _show_action_rules

rule = make_rule(action="cs.fix_is_ready", roles=frozenset({CVDRole.VENDOR}))
_show_action_rules(
    case_standing(two_vendors_ledger().case_ledger()), {}, rules=[rule]
)
"""


@pytest.mark.spec("SHD-06-003")
def test_a_misplaced_rule_is_flagged_on_the_page() -> None:
    """A rule naming an option its vendor may not make here is flagged: the
    first vendor's fix is already ready."""
    at = AppTest.from_string(_MISPLACED_PAGE, default_timeout=TIMEOUT).run()
    assert not at.exception
    results = [r["Result"] for r in _rule_tables(at)["checked"]]
    assert results.count(_MISPLACED) == 1
    assert any("1 flagged result:" in str(w.value) for w in at.warning)


_NO_VENDOR_PAGE = """
from test.measure.history.builders import OWNER, Ledger, participant, status
from vultron.measure.standing import case_standing
from vultron.shadow.dashboard.page.action_rules import _show_action_rules

ledger = Ledger()
ledger.genesis(
    [
        participant(
            OWNER, [status("owner-r", OWNER, "RECEIVED")], roles=("CASE_OWNER",)
        )
    ],
    with_embargo=False,
)
_show_action_rules(case_standing(ledger.case_ledger()), {})
"""


def test_a_case_with_no_vendor_says_so_in_both_tables() -> None:
    """No vendor has a position, so no rule matches: each table says so and
    nothing is flagged."""
    at = AppTest.from_string(_NO_VENDOR_PAGE, default_timeout=TIMEOUT).run()
    assert not at.exception
    captions = [str(c.value) for c in at.caption]
    assert view.NO_CHECKED_RULE in captions
    assert view.NO_UNNUMBERED_RULE in captions
    assert not at.warning


_REJECTED_FILE = "rejected-only-proposal.jsonl"


def _rejected_only_proposal() -> tuple[Ledger, int]:
    """A case with no embargo, a vendor whose fix is not ready, a reporter's
    first proposal, and the Case Owner's rejection of it; the proposal's log
    index."""
    ledger = Ledger()
    ledger.genesis(
        [
            participant(
                CM, [status("cm-r", CM, "RECEIVED")], roles=("CASE_MANAGER",)
            ),
            participant(
                OWNER,
                [status("owner-r", OWNER, "RECEIVED")],
                roles=("CASE_OWNER",),
            ),
            participant(
                REPORTER,
                [status("reporter-a", REPORTER, "ACCEPTED")],
                roles=("REPORTER",),
            ),
        ],
        with_embargo=False,
    )
    seat_vendor(ledger, VENDOR, "Vf")
    proposed = ledger.add(
        "invite_to_embargo_on_case",
        "Invite",
        REPORTER,
        embargo(EMBARGO_2, "2026-03-01T00:00:00+00:00"),
    )
    ledger.add(
        "reject_embargo_proposal_on_case",
        "Update",
        OWNER,
        {**embargo(EMBARGO_2), "status": "REJECTED"},
    )
    return ledger, proposed


@pytest.mark.spec("SHD-06-009")
@pytest.mark.spec("SHD-06-003")
def test_rejecting_the_only_proposal_before_a_fix_is_flagged(
    tmp_path: Path,
) -> None:
    """Just before the rejection, the Case Owner's reject rule sits beside
    the bands with the rejection's bad terms mark, flagged as a rule
    disagreement; where the case stands now, past the decision, it is
    gone."""
    ledger, proposed = _rejected_only_proposal()
    ledger.write_reader_file(tmp_path / _REJECTED_FILE)
    at = page_over_file(tmp_path, _REJECTED_FILE)
    assert not at.exception
    # Publishing now, before any fix or mitigation, breaks (F ∨ M) ≺ P, so
    # the publication rules disagree here; the rejection's is gone (#6909).
    assert _DISAGREEMENT not in {
        r["Result"]
        for r in _rule_tables(at)["checked"]
        if r["Option"] == "em.reject"
    }
    # A rerun reads the ledger directory again.
    with config_override(VULTRON_SHADOW__LEDGER_DIR=str(tmp_path)):
        point_picker(at).select(proposed).run()
    assert not at.exception
    tables = _rule_tables(at)
    (rejection,) = [r for r in tables["checked"] if r["Option"] == "em.reject"]
    assert rejection["Result"] == _DISAGREEMENT
    assert "terms mark bad (reject_only_proposal)" in str(rejection["Note"])
    assert f"for proposal {EMBARGO_2}" in str(rejection["Note"])
    assert any("flagged result" in str(w.value) for w in at.warning)
    assert view.UNDECIDED_FLAG not in {
        r["Result"]
        for r in tables["unnumbered"]
        if "terms goal" in str(r["Why no number"])
    }
