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


"""The comparison over every valid position of one vendor, rule by rule
(SHD-06-004; ADR-0216; #6676 AC-5)."""

from functools import cache

import pytest
from pydantic import ValidationError

from test.measure.action_rules.builders import ACTION_RULES_GROUP
from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.measure.action_rules import (
    PositionKey,
    ResultKind,
    RulePattern,
    authored_rules,
    compare_point,
    rule_number,
    vendor_points,
)
from vultron.measure.action_rules.authored import EMBARGO_BLIND_SPOT
from vultron.measure.action_rules.model import AuthoredRule
from vultron.measure.action_rules.report import (
    NO_RESULT,
    UNDECIDED,
    ComparisonReport,
    ConditionalOutcome,
    Outcome,
    OutcomeBranch,
    RuleReport,
    comparison_report,
)
from vultron.measure.action_rules.verdicts import VendorPoint

pytestmark = ACTION_RULES_GROUP

_EXTENSION = PositionKey(RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE)


@cache
def _report() -> ComparisonReport:
    return comparison_report()


def _extends(rule: AuthoredRule) -> bool:
    """Whether *rule* is the extension rule: a proposal while an embargo is
    active (#6492)."""
    return rule.action == "em.propose" and rule.pattern.em == {EM.ACTIVE}


def _key(point: VendorPoint) -> PositionKey:
    p = point.position
    return PositionKey(p.rm, p.cs, p.em)


def _covers(pattern: RulePattern, key: PositionKey) -> bool:
    return (
        pattern.matches_cs(key.cs)
        and (pattern.rm is None or key.rm in pattern.rm)
        and (pattern.em is None or key.em in pattern.em)
    )


def _stated(report: RuleReport, key: PositionKey) -> set[Outcome]:
    """Every outcome *report* states at *key*: a span's that covers it, or
    each branch of its conditional there."""
    found = {
        s.outcome
        for s in report.spans
        if any(_covers(p, key) for p in s.patterns)
    }
    for conditional in report.conditionals:
        if conditional.position == key:
            found |= {b.outcome for b in conditional.branches}
    return found


@cache
def _results() -> dict[int, dict[PositionKey, set[Outcome]]]:
    """Each rule's outcomes at each position, over every history there."""
    rules = authored_rules()
    found: dict[int, dict[PositionKey, set[Outcome]]] = {}
    for point in vendor_points():
        key = _key(point)
        comparison = compare_point(point, rules)
        for result in comparison.results:
            if result.rule is None:
                continue
            outcome = Outcome(
                kind=result.kind,
                reason=result.reason,
                blind_spot=result.blind_spot,
            )
            number = rule_number(result.rule, rules)
            found.setdefault(number, {}).setdefault(key, set()).add(outcome)
        for rule in comparison.undecided:
            found.setdefault(rule_number(rule, rules), {}).setdefault(
                key, set()
            ).add(Outcome(kind=UNDECIDED))
    return found


@pytest.mark.spec("SHD-06-004")
def test_the_report_states_every_rules_result_at_every_valid_position() -> (
    None
):
    """At each position, one span states a rule's one outcome there, or
    one conditional states its several; a rule that does not match there
    has no stated outcome."""
    keys = list(dict.fromkeys(_key(p) for p in vendor_points()))
    reports = {r.number: r for r in _report().rules}
    assert set(reports) == set(_results())
    for number, report in reports.items():
        results = _results()[number]
        for key in keys:
            spans = [
                s
                for s in report.spans
                if any(_covers(p, key) for p in s.patterns)
            ]
            here = [c for c in report.conditionals if c.position == key]
            got = results.get(key, set())
            if len(got) == 1:
                assert [s.outcome for s in spans] == list(got)
                assert here == []
            elif got:
                assert spans == []
                (conditional,) = here
                assert {b.outcome for b in conditional.branches} == got
            else:
                assert spans == []
                assert here == []


def test_the_extension_rule_disagrees_and_cites_its_blind_spot() -> None:
    (report,) = [r for r in _report().rules if _extends(r.rule)]
    assert report.flagged
    stated = _stated(report, _EXTENSION)
    assert [o.kind for o in stated] == [ResultKind.RULE_DISAGREEMENT]
    assert f"#{EMBARGO_BLIND_SPOT}" in next(iter(stated)).label


@pytest.mark.spec("SHD-05-029")
def test_a_history_dependent_result_is_stated_as_conditions() -> None:
    """D6: where a rule agrees on one history and disagrees on another, the
    report states both, each with the desiderata that give it."""
    conditionals = [
        c
        for r in _report().rules
        for c in r.conditionals
        if {b.outcome.kind for b in c.branches}
        == {ResultKind.AGREEMENT, ResultKind.RULE_DISAGREEMENT}
    ]
    assert conditionals
    for conditional in conditionals:
        assert conditional.flagged
        for branch in conditional.branches:
            assert branch.open or branch.settled
            assert str(branch.outcome.kind) in branch.caveat


@pytest.mark.spec("SHD-06-007")
def test_a_rule_with_a_pec_part_is_undecided_everywhere() -> None:
    pec = [r for r in _report().rules if r.rule.pattern.reads_consent]
    assert pec
    for report in pec:
        assert [s.outcome.kind for s in report.spans] == [UNDECIDED]
        assert report.conditionals == ()


def _unclaimed_where() -> dict[str, dict[PositionKey, set[bool]]]:
    """For each scored option, at each position, whether it is unclaimed on
    each history there."""
    found: dict[str, dict[PositionKey, set[bool]]] = {}
    for point in vendor_points():
        key = _key(point)
        unclaimed = {
            r.option
            for r in compare_point(point, authored_rules()).results
            if r.kind is ResultKind.UNCLAIMED_OPTION
        }
        for verdict in point.verdicts:
            if verdict.score is None:
                continue
            name = verdict.option.name
            found.setdefault(name, {}).setdefault(key, set()).add(
                name in unclaimed
            )
    return found


@pytest.mark.spec("SHD-06-007")
def test_the_unclaimed_options_are_stated_exactly_where_they_are_unclaimed() -> (
    None
):
    """Each option unclaimed somewhere is reported, and no other; its
    patterns cover the positions where it is unclaimed on every history and
    no other, and its conditionals are the positions where it is unclaimed
    on some histories only."""
    where = _unclaimed_where()
    keys = list(dict.fromkeys(_key(p) for p in vendor_points()))
    unclaimed = {u.option: u for u in _report().unclaimed}
    assert set(unclaimed) == {
        option
        for option, positions in where.items()
        if any(True in found for found in positions.values())
    }
    for option, report in unclaimed.items():
        positions = where[option]
        for key in keys:
            found = positions.get(key, set())
            covered = any(_covers(p, key) for p in report.patterns)
            conditional = any(c.position == key for c in report.conditionals)
            assert covered is (found == {True}), (option, key)
            assert conditional is (found == {True, False}), (option, key)


def test_an_option_unclaimed_on_some_histories_only_says_when() -> None:
    conditionals = [c for u in _report().unclaimed for c in u.conditionals]
    assert conditionals
    for conditional in conditionals:
        kinds = [b.outcome.kind for b in conditional.branches]
        assert kinds == [ResultKind.UNCLAIMED_OPTION, NO_RESULT]


def test_an_outcome_label_names_its_blind_spot_and_reason() -> None:
    outcome = Outcome(
        kind=ResultKind.RULE_DISAGREEMENT, blind_spot=6492, reason="why"
    )
    assert outcome.label == "rule disagreement (blind spot #6492): why"
    assert outcome.flagged
    assert not Outcome(kind=UNDECIDED).flagged


def test_a_conditional_outcome_needs_two_branches() -> None:
    branch = OutcomeBranch(outcome=Outcome(kind=UNDECIDED), open=("D≺P",))
    with pytest.raises(ValidationError):
        ConditionalOutcome(position=_EXTENSION, branches=(branch,))


def test_the_report_over_given_points_and_rules_reads_only_them() -> None:
    """Given the extension position's points and the #6492 rule alone, the
    report states that rule's disagreement there and nothing else."""
    (rule,) = [r for r in authored_rules() if _extends(r)]
    points = [p for p in vendor_points() if _key(p) == _EXTENSION]
    report = comparison_report(points, [rule])
    (only,) = report.rules
    assert only.number == 1
    assert only.rule == rule
    (span,) = only.spans
    assert span.outcome.kind is ResultKind.RULE_DISAGREEMENT
    assert all(_covers(p, _EXTENSION) for p in span.patterns)
    assert only.conditionals == ()
