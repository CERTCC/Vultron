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

"""The close-case rules claim that they break the vendor's completion goal
nowhere, and the expectation check judges that claim (ADR-0229,
SHD-05-046 to SHD-05-048)."""

from __future__ import annotations

import pytest

from test.measure.action_rules.builders import ACTION_RULES_GROUP, make_rule
from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.rm import RM, RM_CLOSABLE
from vultron.measure.action_rules import (
    AuthoredRule,
    Claim,
    ExpectationResult,
    Outcome,
    RulePattern,
    authored_rules,
    check_expectations,
    expectation_results,
    walk_position,
    walk_prefixes,
)
from vultron.measure.action_rules.close_rules import COMPLETION_GOAL
from vultron.measure.standing import DesideratumStatus

pytestmark = ACTION_RULES_GROUP

_OWN, _PUBLIC = COMPLETION_GOAL


def _close_rules() -> list[AuthoredRule]:
    return [
        r
        for r in authored_rules()
        if r.source is not None and r.source.action is Actions.CLOSE_CASE
    ]


def _any_close() -> AuthoredRule:
    """A close wherever ``rm.close`` exists, whatever the CS state: the
    carried-over rules match only once the work is done, so they cannot
    show a close before it."""
    return make_rule(
        pattern=RulePattern(rm=frozenset(RM_CLOSABLE)),
        action="rm.close",
        desiderata=(),
        breaks_none=COMPLETION_GOAL,
    )


def _closes_at(rm: RM, cs: CS, em: EM) -> list[ExpectationResult]:
    """The check of a close at every walk prefix whose position is *rm*,
    *cs*, *em*: each history that reaches it."""
    prefixes = [
        prefix
        for prefix in walk_prefixes()
        if (
            (position := walk_position(prefix)).rm,
            position.cs,
            position.em,
        )
        == (rm, cs, em)
    ]
    assert prefixes, (rm, cs, em)
    return list(check_expectations([_any_close()], prefixes))


def _goal_states(result: ExpectationResult) -> dict[str, DesideratumStatus]:
    return {g.desideratum: g.state for g in result.goals}


@pytest.mark.spec("SHD-05-048")
@pytest.mark.spec("SHD-05-027")
def test_each_close_rule_claims_it_breaks_the_completion_goal_nowhere() -> (
    None
):
    closes = _close_rules()
    assert [r.pattern.cs for r in closes] == [
        "VFDPXA",
        "VFDPxa",
        "VFDPXa",
        "VFDPxA",
    ]
    for rule in closes:
        assert rule.breaks_none == (_OWN, _PUBLIC)
        assert rule.desiderata == ()
        assert all(c is Claim.BREAKS_NONE for _, c in rule.claims)
    unless = [r.reason.partition("(unless monitoring for ")[2] for r in closes]
    assert unless == ["", "X or A)", "A)", "X)"]


@pytest.mark.spec("SHD-05-048")
@pytest.mark.spec("SHD-05-042")
def test_no_close_rule_breaks_the_completion_goal() -> None:
    """Every close-case rule matches only once the vendor's fix is ready and
    the public is aware, so its close breaks no completion event; where the
    public learned before the vendor, the case's part no longer applies."""
    closes = {id(r) for r in _close_rules()}
    results = [r for r in expectation_results() if id(r.rule) in closes]
    assert results
    assert not [r for r in results if r.outcome is Outcome.FAILED]
    held = [r for r in results if r.outcome is Outcome.MET]
    assert held
    assert {r.label for r in held} == {"broke no goal"}
    public_first = DesideratumStatus.NO_LONGER_APPLIES
    assert any(_goal_states(r)[_PUBLIC] is public_first for r in results)


@pytest.mark.spec("SHD-05-047")
@pytest.mark.parametrize(
    ("at", "broken"),
    [
        # the public aware and the embargo over: only the fix comes after
        ((RM.ACCEPTED, CS.VfdPxa, EM.EXITED), _OWN),
        # the fix ready and no embargo: public awareness comes after
        ((RM.ACCEPTED, CS.VFdpxa, EM.NONE), _PUBLIC),
        # the fix ready under an active embargo: its exit and public
        # awareness come after (the walk ends the embargo at P at once)
        ((RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE), _PUBLIC),
    ],
    ids=["before-fix", "before-public", "before-exit"],
)
def test_a_close_before_a_completion_event_breaks_its_goal(
    at: tuple[RM, CS, EM], broken: str
) -> None:
    for result in _closes_at(*at):
        assert result.outcome is Outcome.FAILED
        assert result.fails_the_suite
        assert [g.desideratum for g in result.failing] == [broken]
        assert _goal_states(result)[broken] is DesideratumStatus.BROKEN
        assert f"{broken} broken or at higher risk" in result.label


@pytest.mark.spec("SHD-05-047")
@pytest.mark.parametrize(
    "at",
    [
        (RM.ACCEPTED, CS.VFdPxa, EM.NONE),
        (RM.ACCEPTED, CS.VFDPxa, EM.NONE),
    ],
    ids=["fix-ready-public-aware", "fix-deployed-public-aware"],
)
def test_a_close_after_every_completion_event_breaks_no_goal(
    at: tuple[RM, CS, EM],
) -> None:
    results = _closes_at(*at)
    assert not [r for r in results if r.outcome is Outcome.FAILED]
    held = [r for r in results if r.outcome is Outcome.MET]
    assert held
    for result in held:
        assert result.failing == ()
        assert result.label == "broke no goal"
        assert DesideratumStatus.BROKEN not in _goal_states(result).values()
