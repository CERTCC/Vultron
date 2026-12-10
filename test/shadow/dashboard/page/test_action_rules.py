"""The terms-goal rules on the case shadow tool's page, run headless with
Streamlit's ``AppTest`` (#6676 AC-4, ADR-0230).

A hand-built case where the Case Owner rejects the only proposal before the
vendor's fix is ready shows the terms-goal reject rule's bad mark, flagged,
at the point before the rejection, and not where the case stands now.

Spec: SHD-06-003, SHD-06-008, SHD-06-009.
"""

from __future__ import annotations

from collections.abc import Hashable
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from test.measure.history.builders import EMBARGO_2
from test.shadow.dashboard._support import TIMEOUT, rejected_only_proposal
from test.shadow.dashboard.page._support import page_over_file, point_picker
from vultron.config import config_override
from vultron.measure.action_rules import ResultKind
from vultron.shadow.dashboard import view

#: The columns of the rules judged on a terms mark.
_CHECKED = [
    "Vendor",
    "Result",
    "Rule",
    "Roles",
    "Action",
    "Option",
    "Who",
    "Note",
]

#: The columns of the rules with no number.
_UNNUMBERED = ["Vendor", "Result", "Rule", "Roles", "Action", "Why no mark"]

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


#: The case just before its only proposal is rejected, checked against a
#: terms-goal reject rule a Reporter is given, which a Case Owner makes, and
#: the Case Owner's own, with no terms reading.
_MISPLACED_PAGE = """
from test.measure.action_rules.builders import make_rule
from test.shadow.dashboard._support import rejected_only_proposal
from vultron.core.states.em import EM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import PathPreference, RulePattern
from vultron.measure.standing import case_standing
from vultron.shadow.dashboard.page.action_rules import _show_action_rules

rules = [
    make_rule(
        action="em.reject",
        roles=frozenset({role}),
        pattern=RulePattern(em=frozenset({EM.PROPOSED})),
        desiderata=(),
        preference=PathPreference.TERMS,
    )
    for role in (CVDRole.REPORTER, CVDRole.CASE_OWNER)
]
ledger, _ = rejected_only_proposal(rejected=False)
_show_action_rules(case_standing(ledger.case_ledger()), {}, rules=rules)
"""


@pytest.mark.spec("SHD-06-003")
def test_a_misplaced_rule_is_flagged_on_the_page() -> None:
    """A rule naming an option its roles may not make here is flagged: a
    Case Owner rejects a proposal, not a Reporter."""
    at = AppTest.from_string(_MISPLACED_PAGE, default_timeout=TIMEOUT).run()
    assert not at.exception
    results = [r["Result"] for r in _rule_tables(at)["checked"]]
    assert results == [_MISPLACED]
    assert any("1 flagged result:" in str(w.value) for w in at.warning)


@pytest.mark.spec("SHD-06-006")
@pytest.mark.spec("SHD-06-008")
def test_a_rule_with_no_mark_is_shown_apart() -> None:
    """A placed terms-goal rule with no terms reading is listed apart as
    undecided, with why it has no mark."""
    at = AppTest.from_string(_MISPLACED_PAGE, default_timeout=TIMEOUT).run()
    assert not at.exception
    (row,) = _rule_tables(at)["unnumbered"]
    assert row["Result"] == view.UNDECIDED_FLAG
    assert row["Why no mark"]
    (expander,) = [
        e for e in at.expander if str(e.label).startswith("Rules with")
    ]
    assert str(expander.label).endswith("(1)")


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


@pytest.mark.spec("SHD-06-009")
@pytest.mark.spec("SHD-06-003")
def test_rejecting_the_only_proposal_before_a_fix_is_flagged(
    tmp_path: Path,
) -> None:
    """Just before the rejection, the Case Owner's reject rule shows the
    rejection's bad terms mark, flagged as a rule disagreement; where the
    case stands now, past the decision, it is gone: the rules follow the
    picked point."""
    ledger, proposed = rejected_only_proposal()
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
        if "terms goal" in str(r["Why no mark"])
    }
