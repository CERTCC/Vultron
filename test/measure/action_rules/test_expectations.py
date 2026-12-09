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


"""Each expectation checked against the goal-by-goal judgement at every
valid position of one vendor it matches (ADR-0235, SHD-05-041 to SHD-05-043)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from pydantic import ValidationError

from test.measure.action_rules.builders import (
    ACTION_RULES_GROUP,
    extension_rule,
    make_rule,
)
from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import (
    CONSENT_UNDECIDED,
    FORCED_STEP,
    AuthoredRule,
    ExpectationResult,
    MatchStatus,
    NamedGoal,
    Outcome,
    RulePattern,
    check_expectation,
    check_expectations,
    expectation_results,
    expectations,
    suite_failures,
)
from vultron.measure.action_rules.blind_spots import EMBARGO_BLIND_SPOT
from vultron.measure.action_rules.expectations import (
    ALL_SETTLED,
    NO_DESIDERATUM,
    NO_JOINT_STEP,
    NOT_ALLOWED,
    TERMS_GOAL_CHECK,
    verdict,
)
from vultron.measure.action_rules.verdicts import walk_position, walk_prefixes
from vultron.measure.advice import Mark, Move
from vultron.measure.standing import DesideratumStatus
from vultron.measure.standing.joint import CasePrefix

pytestmark = ACTION_RULES_GROUP

_EXTENSION = (RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE)


def _expectation(found: Callable[[AuthoredRule], bool]) -> AuthoredRule:
    (rule,) = [r for r in expectations() if found(r)]
    return rule


def _prefix_at(rm: RM, cs: CS, em: EM) -> CasePrefix:
    for prefix in walk_prefixes():
        p = walk_position(prefix)
        if (p.rm, p.cs, p.em) == (rm, cs, em):
            return prefix
    raise KeyError((rm, cs, em))


@pytest.mark.spec("SHD-05-042")
def test_no_expectation_fails_without_citing_an_open_blind_spot() -> None:
    """A failure with no cited blind-spot issue fails the suite; there is
    none today, and every cited failure is listed."""
    results = expectation_results()
    assert suite_failures(results) == ()
    cited = [r for r in results if r.outcome is Outcome.BLIND_SPOT]
    assert cited
    assert {r.rule.blind_spot for r in cited} == {EMBARGO_BLIND_SPOT}


@pytest.mark.spec("SHD-05-041")
def test_each_expectation_is_checked_at_every_valid_position_it_matches() -> (
    None
):
    results = expectation_results()
    for rule in expectations():
        mine = [r for r in results if r.rule is rule]
        matched = [
            p
            for p in walk_prefixes()
            if rule.pattern.match(walk_position(p)).status
            is not MatchStatus.UNMATCHED
        ]
        assert [r.position for r in mine] == [
            walk_position(p) for p in matched
        ]


@pytest.mark.spec("SHD-05-042")
@pytest.mark.spec("SHD-05-043")
def test_a_failure_that_cites_an_open_issue_passes_and_is_listed() -> None:
    """The extension rule fails where the chance model cannot see the
    embargo's protection: with its cited issue the result is listed and
    does not fail the suite; with none cited, it fails the suite."""
    rule = extension_rule()
    cited = check_expectation(rule, _prefix_at(*_EXTENSION))
    assert cited is not None
    assert cited.outcome is Outcome.BLIND_SPOT
    assert not cited.fails_the_suite
    assert [g.desideratum for g in cited.failing] == ["D≺P"]
    assert f"#{EMBARGO_BLIND_SPOT}" in cited.label
    assert cited in expectation_results()
    uncited = rule.model_copy(update={"blind_spot": None})
    (failure,) = check_expectations([uncited], [_prefix_at(*_EXTENSION)])
    assert failure.outcome is Outcome.FAILED
    assert suite_failures([failure]) == (failure,)


@pytest.mark.spec("SHD-05-041")
def test_an_expectation_meets_or_raises_each_named_desideratum_in_play() -> (
    None
):
    """Deploying the fix with a report accepted and nothing public raises
    every deployment desideratum it names."""
    rule = _expectation(
        lambda r: (
            r.action == "cs.fix_is_deployed" and r.roles == {CVDRole.VENDOR}
        )
    )
    result = check_expectation(
        rule, _prefix_at(RM.ACCEPTED, CS.VFdpxa, EM.NONE)
    )
    assert result is not None
    assert result.outcome is Outcome.MET
    assert [g.desideratum for g in result.goals] == list(rule.desiderata)
    assert all(g.checked and g.passes for g in result.goals)


@pytest.mark.spec("SHD-05-041")
def test_a_named_desideratum_already_settled_is_shown_and_not_checked() -> (
    None
):
    """Publishing once attacks are seen: ``P≺A`` is already broken, so the
    check reads only ``P≺X``."""
    rule = _expectation(
        lambda r: r.pattern.cs == "Vfdp.." and r.desiderata == ("P≺X", "P≺A")
    )
    result = check_expectation(
        rule, _prefix_at(RM.ACCEPTED, CS.VfdpxA, EM.NONE)
    )
    assert result is not None
    assert result.outcome is Outcome.MET
    settled = [g for g in result.goals if not g.checked]
    assert [g.desideratum for g in settled] == ["P≺A"]
    assert settled[0].before is DesideratumStatus.BROKEN
    assert "(settled)" in settled[0].label


@pytest.mark.parametrize(
    ("reason", "found"),
    [
        (FORCED_STEP, lambda r: r.pattern.cs == "...pX."),
        (NO_DESIDERATUM, lambda r: r.action == "rm.close"),
        (TERMS_GOAL_CHECK, lambda r: r.preference is not None),
        (NO_JOINT_STEP, lambda r: r.action == "cs.fix_is_ready"),
        (ALL_SETTLED, lambda r: r.action == "cs.fix_is_ready"),
    ],
)
@pytest.mark.spec("SHD-05-041")
def test_each_unchecked_result_says_why(
    reason: str, found: Callable[[AuthoredRule], bool]
) -> None:
    unchecked = [
        r
        for r in expectation_results()
        if found(r.rule) and r.outcome is Outcome.NOT_CHECKED
    ]
    assert any(r.reason == reason for r in unchecked)
    assert all(not r.fails_the_suite for r in unchecked)


@pytest.mark.spec("SHD-05-041")
def test_an_option_the_state_machines_do_not_allow_is_not_checked() -> None:
    """A misplaced expectation, whose option the state machines do not allow
    where its pattern matches, is not checked and says so, not that the
    chance model holds no step for it."""
    rule = make_rule(
        pattern=RulePattern(em=frozenset({EM.NONE})), action="cs.fix_is_ready"
    )
    result = check_expectation(rule, _prefix_at(RM.START, CS.vfdpxa, EM.NONE))
    assert result is not None
    assert result.outcome is Outcome.NOT_CHECKED
    assert result.reason == NOT_ALLOWED
    assert not result.fails_the_suite


def _goal(
    move: Move | None, before: DesideratumStatus, *, advances: bool = False
) -> NamedGoal:
    in_play = DesideratumStatus.IN_PLAY
    return NamedGoal(
        desideratum="D≺P",
        before=before,
        state=in_play,
        mark=Mark.UP if move is Move.RAISES else Mark.SAME,
        move=move,
        advances=advances,
    )


@pytest.mark.spec("SHD-05-041")
def test_a_rise_inside_a_zone_does_not_pass_and_a_higher_zone_does() -> None:
    """The check reads zones, as the no-harm test does: a ``+`` inside a
    zone keeps its mark but does not pass."""
    rule = extension_rule()
    in_play = DesideratumStatus.IN_PLAY
    zone_rise = _goal(Move.RAISES, in_play, advances=True)
    assert verdict(rule, [zone_rise]) is Outcome.MET
    assert verdict(rule, [_goal(Move.MEETS, in_play, advances=True)]) is (
        Outcome.MET
    )
    inside = _goal(Move.RAISES, in_play)
    assert verdict(rule, [inside]) is Outcome.BLIND_SPOT
    assert verdict(rule, [_goal(None, in_play)]) is Outcome.BLIND_SPOT
    assert verdict(rule, [_goal(Move.LOWERS, in_play)]) is Outcome.BLIND_SPOT
    uncited = rule.model_copy(update={"blind_spot": None})
    assert verdict(uncited, [inside]) is Outcome.FAILED
    with pytest.raises(ValueError, match="no named desideratum"):
        verdict(rule, [_goal(None, DesideratumStatus.MET)])


@pytest.mark.spec("SHD-05-041")
def test_a_pattern_that_reads_consent_is_undecided_at_a_walk() -> None:
    """A walk of the chance model holds no consent state, so an expectation
    whose pattern reads one is undecided there, says why, and fails no
    suite."""
    rule = make_rule(
        pattern=RulePattern(
            em=frozenset({EM.PROPOSED}),
            proposal=frozenset({EmbargoConsentState.INVITED}),
        ),
        action="em.accept",
    )
    (prefix, *_) = [
        p for p in walk_prefixes() if walk_position(p).em is EM.PROPOSED
    ]
    result = check_expectation(rule, prefix)
    assert result is not None
    assert result.outcome is Outcome.UNDECIDED
    assert result.reason == CONSENT_UNDECIDED
    assert not result.fails_the_suite


def test_a_result_says_why_exactly_when_it_was_not_judged() -> None:
    rule = extension_rule()
    position = walk_position(_prefix_at(*_EXTENSION))
    with pytest.raises(ValidationError, match="says why"):
        ExpectationResult(
            rule=rule, position=position, outcome=Outcome.NOT_CHECKED
        )
    with pytest.raises(ValidationError, match="says why"):
        ExpectationResult(
            rule=rule, position=position, outcome=Outcome.MET, reason="no"
        )
    uncited = rule.model_copy(update={"blind_spot": None})
    with pytest.raises(ValidationError, match="cites an issue"):
        ExpectationResult(
            rule=uncited, position=position, outcome=Outcome.BLIND_SPOT
        )
