"""The terms-goal rules as rows, each judged on its terms mark (#6676 AC-4,
ADR-0230).

The case is the one whose Case Owner rejects its only proposal before the
vendor's fix is ready, read just before the rejection.

Spec: SHD-06-008, SHD-06-009, SHD-06-012.
"""

from typing import Any

import pytest

from test.measure.action_rules.builders import make_rule
from test.measure.history.builders import (
    EMBARGO_2,
    VENDOR as BUILT_VENDOR,
)
from test.shadow.dashboard._support import rejected_only_proposal
from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import (
    NO_TERMS_DECISION,
    TERMS_UNDECIDED,
    AuthoredRule,
    PathPreference,
    PointComparison,
    Position,
    ResultKind,
    RulePattern,
    RuleResult,
    TermsReading,
    authored_rules,
)
from vultron.measure.standing import StandingRecord, case_standing
from vultron.shadow.dashboard import view
from vultron.shadow.dashboard.view.action_rules import RuleRows

_NAMES = {BUILT_VENDOR: "Vendor One"}


class _Case:
    """The case just before the rejection, and the terms marks read there
    from the whole case, with and without the rejection."""

    def __init__(self) -> None:
        before, proposed = rejected_only_proposal(rejected=False)
        whole, _ = rejected_only_proposal()
        self.standing = case_standing(before.case_ledger())
        self.rejected = view.terms_at(
            case_standing(whole.case_ledger()), proposed
        )
        self.unrejected = view.terms_at(self.standing, proposed)


@pytest.fixture(scope="module")
def case() -> _Case:
    return _Case()


def _reject(role: CVDRole = CVDRole.CASE_OWNER) -> AuthoredRule:
    """A terms-goal rule that *role* rejects a proposal at EM PROPOSED."""
    return make_rule(
        action="em.reject",
        roles=frozenset({role}),
        pattern=RulePattern(em=frozenset({EM.PROPOSED})),
        desiderata=(),
        preference=PathPreference.TERMS,
    )


def _rows(
    standing: StandingRecord, terms: TermsReading | None, *rules: Any
) -> RuleRows:
    table = list(rules)
    return view.action_rule_rows(
        view.rule_comparisons(standing, table, terms), _NAMES, table
    )


@pytest.mark.spec("SHD-06-009")
@pytest.mark.spec("SHD-06-012")
def test_a_rule_whose_decision_has_a_bad_mark_is_a_flagged_disagreement(
    case: _Case,
) -> None:
    (row,) = _rows(case.standing, case.rejected, _reject()).checked
    assert row["Result"] == view.RESULT_FLAGS[ResultKind.RULE_DISAGREEMENT]
    assert row["Rule"] == "Rule 1"
    assert row["Option"] == "em.reject"
    assert "terms mark bad (reject_only_proposal)" in str(row["Note"])
    assert f"for proposal {EMBARGO_2}" in str(row["Note"])


@pytest.mark.spec("SHD-06-012")
def test_one_flagged_result_reads_in_the_singular(case: _Case) -> None:
    rows = _rows(case.standing, case.rejected, _reject())
    assert rows.flagged == 1
    note = view.flagged_note(rows)
    assert note is not None
    assert note.startswith("1 flagged result:")


@pytest.mark.spec("SHD-06-012")
def test_a_rule_disagreement_and_a_misplaced_rule_are_flagged(
    case: _Case,
) -> None:
    """A Reporter's rule to reject is misplaced: a Case Owner rejects."""
    rows = _rows(
        case.standing, case.rejected, _reject(), _reject(CVDRole.REPORTER)
    )
    flags = [r["Result"] for r in rows.checked]
    assert flags == [
        view.RESULT_FLAGS[ResultKind.RULE_DISAGREEMENT],
        view.RESULT_FLAGS[ResultKind.MISPLACED_RULE],
    ]
    assert rows.flagged == 2
    note = view.flagged_note(rows)
    assert note is not None
    assert note.startswith("2 flagged results")
    assert all(str(f).startswith("⚠️") for f in flags)


def test_a_rule_that_does_not_match_gives_no_row_and_no_warning(
    case: _Case,
) -> None:
    active = _reject().model_copy(
        update={"pattern": RulePattern(em=frozenset({EM.ACTIVE}))}
    )
    rows = _rows(case.standing, case.rejected, active)
    assert (rows.checked, rows.unnumbered, rows.flagged) == ((), (), 0)
    assert view.flagged_note(rows) is None


@pytest.mark.spec("SHD-06-006")
@pytest.mark.spec("SHD-06-009")
def test_a_rule_whose_decision_was_not_made_has_no_mark_and_says_why(
    case: _Case,
) -> None:
    rows = _rows(case.standing, case.unrejected, _reject())
    assert rows.checked == ()
    assert rows.flagged == 0
    (row,) = rows.unnumbered
    assert row["Result"] == view.RESULT_FLAGS[ResultKind.UNSCORED_RULE]
    assert str(row["Why no mark"]).startswith(NO_TERMS_DECISION)


@pytest.mark.spec("SHD-06-006")
@pytest.mark.spec("SHD-06-008")
def test_a_rule_with_no_terms_reading_is_undecided(case: _Case) -> None:
    rows = _rows(case.standing, None, _reject())
    assert rows.checked == ()
    (row,) = rows.unnumbered
    assert (row["Result"], row["Why no mark"]) == (
        view.UNDECIDED_FLAG,
        TERMS_UNDECIDED,
    )


def test_a_rule_that_names_no_terms_goal_is_passed_over(case: _Case) -> None:
    """A good practice or an expectation is not judged here (ADR-0235)."""
    practice = make_rule(action="cs.fix_is_ready")
    rows = _rows(case.standing, case.rejected, practice)
    assert (rows.checked, rows.unnumbered) == ((), ())


def test_the_rows_number_the_authored_table_by_default(case: _Case) -> None:
    rows = view.action_rule_rows(
        view.rule_comparisons(case.standing, terms=case.rejected), _NAMES
    )
    numbered = [*rows.checked, *rows.unnumbered]
    assert numbered
    table = authored_rules()
    for row in numbered:
        rule = table[int(str(row["Rule"]).removeprefix("Rule ")) - 1]
        assert rule.terms_decision is not None
        assert (row["Roles"], row["Action"]) == (
            rule.roles_label,
            rule.action_label,
        )


def test_a_rule_outside_the_numbering_table_is_refused(case: _Case) -> None:
    comparisons = view.rule_comparisons(
        case.standing, [_reject()], case.rejected
    )
    with pytest.raises(
        ValueError, match="the rule is not one of the numbered table's rules"
    ):
        view.action_rule_rows(comparisons, _NAMES, [])


def test_a_result_judged_on_one_proposal_names_it() -> None:
    """A result judged on one proposal's terms mark names the proposal in
    its row."""
    rule = _reject(CVDRole.VENDOR)
    result = RuleResult(
        kind=ResultKind.MISPLACED_RULE,
        vendor=BUILT_VENDOR,
        rule=rule,
        proposal="urn:uuid:proposal-1",
        option="em.reject",
        reason="em.reject is made by CASE_OWNER",
    )
    comparison = PointComparison(
        position=Position(
            vendor=BUILT_VENDOR, rm=RM.ACCEPTED, cs=CS.VFdpxa, em=EM.PROPOSED
        ),
        results=(result,),
    )
    (row,) = view.action_rule_rows([comparison], _NAMES, [rule]).checked
    assert row["Note"] == (
        "for proposal urn:uuid:proposal-1; em.reject is made by CASE_OWNER"
    )


@pytest.mark.spec("SHD-06-009")
def test_the_terms_reading_is_the_whole_cases_at_the_point(
    case: _Case,
) -> None:
    """The terms-goal rules read the whole case's marks; a record with no
    path preferences, as one with a gap, gives none."""
    standing = case.standing
    assert standing.path_preferences is not None
    reading = view.terms_at(standing, 3)
    assert reading is not None
    assert reading.after == 3
    assert reading.counts == standing.path_preferences.case
    gapped = standing.model_copy(update={"path_preferences": None})
    assert view.terms_at(gapped, 3) is None
