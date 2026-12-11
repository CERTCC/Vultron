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
"""The carried-over expectations that the desiderata they name already
state, recorded in place of the authored table (SHD-05-006, SHD-05-044)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from test.measure.action_rules.builders import (
    ACTION_RULES_GROUP,
    TEST_BLIND_SPOT,
    checking,
    extension_rule,
    make_rule,
)
from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.cs_actions import CS_ACTION_RULES
from vultron.core.states.em import EM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import (
    AuthoredRule,
    CoveredRule,
    ExpectationResult,
    MatchStatus,
    Outcome,
    RuleKind,
    RulePattern,
    SourcePair,
    authored_rules,
    check_expectations,
    covered_pairs,
    covered_results,
    covered_rules,
    good_practices,
    is_covered,
    matching_practices,
    rule_kind,
    walk_position,
    walk_prefixes,
)
from vultron.measure.action_rules.goals import PathPreference

pytestmark = ACTION_RULES_GROUP

_VEP = ("vfdpx.", Actions.INITIATE_VEP_USGOV)


def _results_of(covered: CoveredRule) -> list[ExpectationResult]:
    return [r for r in covered_results() if r.rule is covered.rule]


@pytest.mark.spec("SHD-05-006")
def test_each_source_pair_is_carried_over_or_covered_less_the_vep_pair() -> (
    None
):
    expected = {
        (rule.pattern, action)
        for rule in CS_ACTION_RULES
        for action in rule.actions
    } - {_VEP}
    carried = {
        (rule.source.pattern, rule.source.action)
        for rule in authored_rules()
        if rule.source is not None
    }
    assert carried | covered_pairs() == expected
    assert _VEP not in carried | covered_pairs()
    assert covered_pairs() - carried, "no pair is covered and not carried"


@pytest.mark.spec("SHD-05-006")
def test_no_covered_rule_is_still_in_the_authored_table() -> None:
    def key(rule: AuthoredRule) -> tuple[object, ...]:
        return (rule.source, rule.pattern, rule.roles, rule.action)

    authored = {key(r) for r in authored_rules()}
    keys = [key(c.rule) for c in covered_rules()]
    assert not authored & set(keys)
    assert len(keys) == len(set(keys))


def _carried_fix(**fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "pattern": RulePattern(cs="Vfd..."),
        "action": "cs.fix_is_ready",
        "source": SourcePair(pattern="Vfd...", action=Actions.CREATE_FIX),
        "desiderata": ("F≺P",),
    }
    base.update(fields)
    return base


@pytest.mark.spec("SHD-05-006")
@pytest.mark.spec("SHD-05-044")
@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"source": None}, "records no CS_ACTION_RULES pair"),
        ({"desiderata": ()}, "names no desideratum"),
        (
            {
                "desiderata": (),
                "preference": PathPreference.TERMS,
                "action": "em.accept",
                "pattern": RulePattern(
                    cs="Vfd...", em=frozenset({EM.PROPOSED})
                ),
            },
            "names a path preference",
        ),
        (
            {"blind_spot": TEST_BLIND_SPOT},
            "cites the open blind-spot issue",
        ),
        (
            {"desiderata": ("D≺X",), "asserted": extension_rule().asserted},
            "asserts a desideratum",
        ),
        (
            {
                "pattern": RulePattern(cs=".....a"),
                "action": Actions.MONITOR_FOR_ATTACKS,
                "source": SourcePair(
                    pattern=".....a", action=Actions.MONITOR_FOR_ATTACKS
                ),
            },
            "is a good practice",
        ),
    ],
    ids=[
        "no-source",
        "no-desideratum",
        "terms-goal",
        "blind-spot",
        "asserted",
        "practice",
    ],
)
@pytest.mark.usefixtures("open_blind_spot")
def test_a_covered_rule_is_a_carried_over_expectation_with_desiderata(
    fields: dict[str, Any], problem: str
) -> None:
    for covered in covered_rules():
        assert covered.rule.source is not None
        assert covered.desiderata
        assert rule_kind(covered.rule) is RuleKind.EXPECTATION
    CoveredRule(rule=make_rule(**_carried_fix()))
    with pytest.raises(ValidationError, match=problem):
        CoveredRule(rule=make_rule(**_carried_fix(**fields)))


@pytest.mark.spec("SHD-05-044")
def test_each_covered_rule_is_covered_by_the_desiderata_it_names() -> None:
    """Each covered rule's option meets, or moves to a higher zone, each
    desideratum it names somewhere, and the rule fails nowhere."""
    assert covered_rules()
    for covered in covered_rules():
        results = _results_of(covered)
        assert results, covered.rule.pattern.label
        assert is_covered(covered.desiderata, results), (
            covered.rule.pattern.label,
            covered.rule.action_label,
        )


@pytest.mark.spec("SHD-05-044")
def test_a_rule_that_fails_or_never_shows_a_desideratum_is_not_covered(
    open_blind_spot: int,
) -> None:
    """A failure at a blind spot breaks the claim; so does a named
    desideratum that no position checks, and a rule naming none."""
    rule = checking(extension_rule(), blind_spot=open_blind_spot)
    failing = check_expectations([rule], walk_prefixes())
    assert any(r.outcome is Outcome.BLIND_SPOT for r in failing)
    assert not is_covered(rule.desiderata, failing)
    covered = covered_rules()[0]
    results = _results_of(covered)
    assert is_covered(covered.desiderata, results)
    assert not is_covered((*covered.desiderata, "D≺P"), results)
    assert not is_covered((), results)
    unchecked = [r for r in results if r.outcome is Outcome.NOT_CHECKED]
    assert unchecked
    assert not is_covered(covered.desiderata, unchecked)


@pytest.mark.spec("SHD-05-044")
def test_a_covered_rule_that_fails_one_position_is_not_covered() -> None:
    """A covered rule cites no blind spot, so its one way to break the
    claim is a plain failure: one is enough, whatever else meets."""
    covered = covered_rules()[0]
    results = _results_of(covered)
    met = next(r for r in results if r.outcome is Outcome.MET)
    failed = met.model_copy(update={"outcome": Outcome.FAILED})
    assert is_covered(covered.desiderata, results)
    assert not is_covered(covered.desiderata, [*results, failed])


@pytest.mark.spec("SHD-05-044")
def test_the_covered_results_come_from_the_expectation_check() -> None:
    rules = [c.rule for c in covered_rules()]
    assert covered_results() == check_expectations(rules, walk_prefixes())


@pytest.mark.spec("SHD-06-010")
def test_the_covered_rules_change_no_next_actions() -> None:
    """With the covered rules passed back in as practices, every role's
    good practices at every valid position of one vendor are the same."""
    every = (*good_practices(), *(c.rule for c in covered_rules()))
    positions = [walk_position(prefix) for prefix in walk_prefixes()]
    for covered in covered_rules():
        assert any(
            covered.rule.pattern.match(p).status is MatchStatus.MATCHED
            and any(covered.rule.may_take(role) for role in CVDRole)
            for p in positions
        ), (
            f"{covered.rule.pattern.label} matches nowhere: nothing to leave out"
        )
    listed = False
    for position in positions:
        for role in CVDRole:
            default = matching_practices(position, [role])
            listed = listed or bool(default)
            assert matching_practices(position, [role], every) == default
    assert listed, "no role has a good practice anywhere: the test is vacuous"
