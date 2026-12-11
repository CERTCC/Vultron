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

import copy
from collections.abc import Callable

import pytest
from pydantic import ValidationError

from test.measure.action_rules.builders import (
    ACTION_RULES_GROUP,
    checking,
    extension_rule,
    is_extension,
    make_rule,
)
from test.measure.history.builders import two_vendors_ledger
from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import (
    CONSENT_UNDECIDED,
    DETECTION_PUBLICATIONS,
    FORCED_STEP,
    MITIGATION_PUBLICATIONS,
    OUTLIVE_GOAL,
    AuthoredRule,
    Claim,
    ExpectationResult,
    MatchStatus,
    NamedGoal,
    Outcome,
    RulePattern,
    authored_rules,
    case_advice_desiderata,
    check_case,
    check_expectation,
    check_expectations,
    covered_results,
    covered_rules,
    expectation_results,
    expectations,
    suite_failures,
    walk,
)
from vultron.measure.action_rules.expectations import (
    ALL_ASSERTED,
    ALL_SETTLED,
    NO_DESIDERATUM,
    NO_JOINT_STEP,
    NOT_ALLOWED,
    TERMS_GOAL_CHECK,
    verdict,
)
from vultron.measure.action_rules.premises import (
    EMBARGO_LOWERS_PUBLICATION,
    MORE_TIME_TO_DEPLOY,
)
from vultron.measure.action_rules.walk import (
    consent_walk_points,
    walk_consent,
    walk_position,
    walk_prefixes,
)
from vultron.measure.advice import Mark, Move
from vultron.measure.baselines import (
    ONE_VENDOR_MODEL,
    Event,
    EventKind,
    FirstOf,
    WalkPrefix,
    ordering,
)
from vultron.measure.standing import DesideratumStatus, case_standing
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
    none today, and no rule of the table cites a blind spot (ADR-0240)."""
    results = expectation_results()
    assert suite_failures(results) == ()
    assert not [r for r in results if r.outcome is Outcome.BLIND_SPOT]
    assert all(r.blind_spot is None for r in authored_rules())


@pytest.mark.spec("SHD-05-041")
@pytest.mark.spec("SHD-05-045")
def test_each_expectation_is_checked_at_every_valid_position_it_matches() -> (
    None
):
    """A rule with a PEC part is read where the vendor is invited to answer
    (#6677); every other rule at each joint position."""
    results = expectation_results()
    plain = [(p, None) for p in walk_prefixes()]
    asked = list(consent_walk_points())
    for rule in expectations():
        mine = [r for r in results if r.rule is rule]
        points = asked if rule.pattern.reads_consent else plain
        positions = [walk_position(p, c) for p, c in points]
        matched = [
            p
            for p in positions
            if rule.pattern.match(p).status is not MatchStatus.UNMATCHED
        ]
        assert [r.position for r in mine] == matched


_DEFENSIVE_PUBLICATIONS = (*MITIGATION_PUBLICATIONS, *DETECTION_PUBLICATIONS)


@pytest.mark.spec("SHD-05-041")
def test_a_defensive_publication_is_checked_by_the_fact_it_causes() -> None:
    """Each rule that publishes a mitigation or a detection is an
    expectation that names desiderata, judged by the fact it causes: none
    reads "names no desideratum" and none fails.  Each is met somewhere,
    but the rule at an exploit with an unaware public, where the model
    offers no optional step, and the detection-for-attacks rule, below
    (ADR-0228)."""
    results = expectation_results()
    rules = [
        r
        for r in expectations()
        if r.carried_action in _DEFENSIVE_PUBLICATIONS
    ]
    assert {r.carried_action for r in rules} == set(_DEFENSIVE_PUBLICATIONS)
    for rule in rules:
        mine = [r for r in results if r.rule is rule]
        assert mine, rule
        assert all(r.reason != NO_DESIDERATUM for r in mine), rule
        assert all(r.outcome is not Outcome.FAILED for r in mine), rule
        if rule.pattern.cs == "...pX.":
            # An exploit with an unaware public requires P next, and no
            # optional step is offered there (CEH-12-011).
            assert {r.reason for r in mine} == {NO_JOINT_STEP}
        elif rule.carried_action is not Actions.PUBLISH_DETECTION_FOR_ATTACKS:
            assert any(r.outcome is Outcome.MET for r in mine), rule


def test_a_detection_once_attacks_are_seen_meets_nothing_left_open() -> None:
    """Dtpub ≺ A is broken once attacks are seen, so the "publish detection
    for attacks" rule names it settled wherever it is checked."""
    (rule,) = [
        r
        for r in expectations()
        if r.carried_action is Actions.PUBLISH_DETECTION_FOR_ATTACKS
    ]
    assert rule.desiderata == ("Dtpub≺A",)
    reasons = {r.reason for r in expectation_results() if r.rule is rule}
    assert reasons == {ALL_SETTLED, NO_JOINT_STEP}


@pytest.mark.spec("SHD-05-042")
@pytest.mark.spec("SHD-05-043")
def test_a_failure_that_cites_an_open_issue_passes_and_is_listed(
    open_blind_spot: int,
) -> None:
    """The extension rule, with ``D≺P`` checked rather than asserted, fails
    where the chance model cannot see the embargo's protection: citing an
    open issue, the result is listed and does not fail the suite; with none
    cited, it fails the suite."""
    rule = checking(extension_rule(), blind_spot=open_blind_spot)
    (cited,) = check_expectations([rule], [_prefix_at(*_EXTENSION)])
    assert cited.outcome is Outcome.BLIND_SPOT
    assert not cited.fails_the_suite
    assert [g.desideratum for g in cited.failing] == ["D≺P"]
    assert f"#{open_blind_spot}" in cited.label
    uncited = checking(extension_rule())
    (failure,) = check_expectations([uncited], [_prefix_at(*_EXTENSION)])
    assert failure.outcome is Outcome.FAILED
    assert suite_failures([cited, failure]) == (failure,)


@pytest.mark.spec("SHD-05-041")
def test_an_expectation_meets_or_raises_each_named_desideratum_in_play() -> (
    None
):
    """Deploying the fix with a report accepted and nothing public raises
    every deployment desideratum it names: a rule the desiderata cover, so
    it is checked from the covered record (SHD-05-044)."""
    (rule,) = [
        c.rule
        for c in covered_rules()
        if c.rule.action == "cs.fix_is_deployed"
        and c.rule.roles == {CVDRole.VENDOR}
    ]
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


@pytest.mark.spec("SHD-05-030")
@pytest.mark.parametrize(
    ("reason", "found"),
    [
        (FORCED_STEP, lambda r: r.pattern.cs == "...pX."),
        (NO_DESIDERATUM, lambda r: r.action == "pec.decline"),
        (TERMS_GOAL_CHECK, lambda r: r.preference is not None),
        (NO_JOINT_STEP, lambda r: r.action == "cs.fix_is_ready"),
        (ALL_SETTLED, lambda r: r.action == "cs.fix_is_deployed"),
        (ALL_ASSERTED, is_extension),
    ],
)
@pytest.mark.spec("SHD-05-041")
def test_each_unchecked_result_says_why(
    reason: str, found: Callable[[AuthoredRule], bool]
) -> None:
    """Each reason, from the authored expectations or the covered rules,
    which the same check checks (SHD-05-044)."""
    unchecked = [
        r
        for r in (*expectation_results(), *covered_results())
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
    move: Move | None, before: DesideratumStatus, mark: Mark = Mark.SAME
) -> NamedGoal:
    in_play = DesideratumStatus.IN_PLAY
    return NamedGoal(
        desideratum="D≺P",
        claim=Claim.SERVES,
        before=before,
        state=in_play,
        mark=mark,
        move=move,
    )


@pytest.mark.spec("SHD-05-041")
def test_a_rise_inside_a_zone_does_not_pass_and_a_higher_zone_does(
    open_blind_spot: int,
) -> None:
    """The check reads zones, as the no-harm test does: a ``+`` inside a
    zone keeps its mark but does not pass."""
    rule = checking(extension_rule(), blind_spot=open_blind_spot)
    in_play = DesideratumStatus.IN_PLAY
    zone_rise = _goal(Move.IMPROVES_ODDS, in_play, Mark.UP)
    assert verdict(rule, [zone_rise]) is Outcome.MET
    assert verdict(rule, [_goal(Move.MEETS, in_play)]) is Outcome.MET
    inside = _goal(None, in_play, Mark.UP)
    assert verdict(rule, [inside]) is Outcome.BLIND_SPOT
    assert verdict(rule, [_goal(None, in_play)]) is Outcome.BLIND_SPOT
    risked = _goal(Move.RAISES_RISK, in_play, Mark.DOWN)
    assert verdict(rule, [risked]) is Outcome.BLIND_SPOT
    uncited = checking(extension_rule())
    assert verdict(uncited, [inside]) is Outcome.FAILED
    with pytest.raises(ValueError, match="no named desideratum"):
        verdict(rule, [_goal(None, DesideratumStatus.MET)])


@pytest.mark.spec("SHD-05-047")
def test_a_fall_inside_a_zone_does_not_fail_a_breaks_no_goal_claim() -> None:
    """A "breaks no goal" claim is read as the no-harm test reads a fall: a
    ``−`` inside a zone keeps its mark and holds; a lower zone or a break
    fails, and a gain holds."""
    rule = make_rule(desiderata=(), breaks_none=("D≺P",))
    in_play = DesideratumStatus.IN_PLAY

    def claimed(move: Move | None, mark: Mark = Mark.SAME) -> NamedGoal:
        goal = _goal(move, in_play, mark)
        return goal.model_copy(update={"claim": Claim.BREAKS_NONE})

    for held in (
        claimed(None),
        claimed(None, Mark.DOWN),
        claimed(Move.MEETS),
        claimed(Move.IMPROVES_ODDS, Mark.UP),
    ):
        assert held.passes
        assert verdict(rule, [held]) is Outcome.MET
    for move in (Move.RAISES_RISK, Move.BREAKS):
        failed = claimed(move, Mark.DOWN)
        assert not failed.passes
        assert verdict(rule, [failed]) is Outcome.FAILED
    served = _goal(None, in_play, Mark.DOWN)
    assert not served.passes, "the same fall fails a serves claim"


@pytest.mark.spec("SHD-05-045")
def test_consent_points_are_only_at_a_proposal_and_hold_the_owners_row() -> (
    None
):
    """The chance model holds the Case Owner's row only for a proposal of
    an embargo not yet started (SHD-03-027), so every consent point is at EM
    ``PROPOSED`` with the vendor invited, and asking for one elsewhere is
    refused."""
    points = consent_walk_points()
    assert points
    assert {prefix.state.em for prefix, _ in points} == {EM.PROPOSED}
    for _, consent in points:
        assert consent.owner_row() is EmbargoConsentState.INVITED
    for em in EM.REVISE, EM.ACTIVE:
        with pytest.raises(ValueError, match="only at EM"):
            walk_consent(em)


@pytest.mark.spec("SHD-05-003", "SHD-05-041")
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
    assert rule.blind_spot is None
    with pytest.raises(ValidationError, match="cites an issue"):
        ExpectationResult(
            rule=rule, position=position, outcome=Outcome.BLIND_SPOT
        )


@pytest.mark.spec("SHD-05-047")
def test_a_result_reads_each_claim_it_held_or_failed(
    open_blind_spot: int,
) -> None:
    """A result names each claim it held, or each desideratum whose claim
    failed, by claim; a met result with no goals reads as met."""
    rule = make_rule(desiderata=("D≺P",), breaks_none=("F_i≺C_i",))
    position = walk_position(_prefix_at(*_EXTENSION))
    in_play = DesideratumStatus.IN_PLAY

    def result(outcome: Outcome, *goals: NamedGoal) -> ExpectationResult:
        return ExpectationResult(
            rule=rule, position=position, outcome=outcome, goals=goals
        )

    served = _goal(Move.MEETS, in_play)
    unbroken = NamedGoal(
        desideratum="F_i≺C_i",
        claim=Claim.BREAKS_NONE,
        before=in_play,
        state=DesideratumStatus.MET,
        move=Move.MEETS,
    )
    both = result(Outcome.MET, served, unbroken)
    assert both.label == "met or improved odds; broke no goal"
    assert result(Outcome.MET).label == "met or improved odds"
    broken = unbroken.model_copy(
        update={"state": DesideratumStatus.BROKEN, "move": Move.BREAKS}
    )
    unserved = _goal(None, in_play)
    failed = result(Outcome.FAILED, unserved, broken)
    assert failed.label == (
        "failed: D≺P not met or improved odds;"
        " F_i≺C_i broken or at higher risk"
    )
    cited = rule.model_copy(update={"blind_spot": open_blind_spot})
    spot = ExpectationResult(
        rule=cited,
        position=position,
        outcome=Outcome.BLIND_SPOT,
        goals=(broken,),
    )
    assert spot.label == (
        f"failed at a blind spot (#{open_blind_spot}):"
        " F_i≺C_i broken or at higher risk"
    )


# --- SHD-05-031: the end-the-embargo rules name the outlive goal ---


def _ends_the_embargo(rule: AuthoredRule) -> bool:
    return rule.source is not None and rule.source.action in (
        Actions.TERMINATE_ANY_EXISTING_EMBARGO,
        Actions.INITIATE_EMBARGO_TERMINATION,
    )


@pytest.mark.spec("SHD-05-031")
@pytest.mark.spec("SHD-05-032")
def test_the_end_the_embargo_rules_name_the_outlive_goal() -> None:
    rules = [r for r in authored_rules() if _ends_the_embargo(r)]
    assert len(rules) == 7
    for rule in rules:
        assert rule.reason.endswith(OUTLIVE_GOAL), rule.reason
        assert rule.desiderata == ()


@pytest.mark.spec("SHD-05-031")
@pytest.mark.spec("SHD-05-032")
def test_the_end_the_embargo_rule_is_not_checked_on_a_desideratum() -> None:
    """The one-vendor model ends an embargo at P, X or A at once, so no
    model position matches the rule; its terms, its CS part and source
    left out, are checked where the embargo is active: it names the goal
    and no desideratum, so no desideratum checks it."""
    (owner_rule,) = [
        r
        for r in authored_rules()
        if _ends_the_embargo(r) and r.pattern.cs == ".....A"
    ]
    rule = owner_rule.model_copy(
        update={
            "pattern": RulePattern(em=owner_rule.pattern.em),
            "source": None,
        }
    )
    result = check_expectation(rule, _prefix_at(*_EXTENSION))
    assert result is not None
    assert (result.outcome, result.reason) == (
        Outcome.NOT_CHECKED,
        NO_DESIDERATUM,
    )
    assert rule.reason.endswith(OUTLIVE_GOAL)


# --- SHD-05-013: the checks change no rule ---


@pytest.mark.spec("SHD-05-013")
def test_the_checks_change_no_authored_rule() -> None:
    """The expectation check over the authored table, and over a table
    whose rules check the desiderata they assert so that it fails, and the
    terms check over a live case, leave every rule they read as it was."""
    authored = authored_rules()
    before = copy.deepcopy(authored)
    check_expectations(authored, walk_prefixes())
    uncited = [checking(r) for r in authored]
    uncited_before = copy.deepcopy(uncited)
    assert suite_failures(check_expectations(uncited, walk_prefixes()))
    check_case(case_standing(two_vendors_ledger().case_ledger()), authored)
    assert (authored, authored_rules()) == (before, before)
    assert uncited == uncited_before


@pytest.mark.spec("CEH-10-004")
def test_a_desideratum_whose_earlier_event_came_is_no_longer_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``a ≺ b`` is met once ``a`` has occurred, so no option changes it;
    a group on the left stays open until a member or ``b`` occurs
    (ADR-0227)."""
    fix, deployed, public = (
        Event(EventKind.F, 1),
        Event(EventKind.D, 1),
        Event(EventKind.P),
    )
    template = next(iter(case_advice_desiderata().values()))
    listed = {
        "F≺P": template._replace(query=ordering(fix, public)),
        "(F∨D)≺P": template._replace(
            query=ordering(FirstOf(frozenset({fix, deployed})), public)
        ),
    }
    monkeypatch.setattr(walk, "case_advice_desiderata", lambda: listed)

    def open_after(*steps: frozenset[Event]) -> tuple[str, ...]:
        return walk.open_desiderata(
            WalkPrefix(ONE_VENDOR_MODEL.initial, steps)
        )

    assert open_after() == ("F≺P", "(F∨D)≺P")
    assert open_after(frozenset({fix})) == ()
    assert open_after(frozenset({deployed})) == ("F≺P",)
    assert open_after(frozenset({public})) == ()


# --- SHD-05-049 to SHD-05-053: a desideratum asserted under a premise ---


def _asserting() -> list[AuthoredRule]:
    return [r for r in expectations() if r.asserted]


@pytest.mark.spec("SHD-05-050")
def test_no_asserted_desideratum_is_checked_at_any_position() -> None:
    """At every position an asserting expectation's pattern matches, no
    desideratum it asserts is among the desiderata its result reads; where
    it checks none, the result is not checked and says that it asserts
    them (ADR-0240)."""
    asserting = _asserting()
    assert asserting
    results = [r for r in expectation_results() if r.rule.asserted]
    assert {id(r.rule) for r in results} == {id(r) for r in asserting}
    all_asserted = 0
    for result in results:
        taken = {a.desideratum for a in result.rule.asserted}
        assert not taken & {g.desideratum for g in result.goals}, result.label
        if not result.rule.desiderata and result.option is not None:
            assert result.outcome is Outcome.NOT_CHECKED
            assert result.reason == ALL_ASSERTED
            all_asserted += 1
    assert all_asserted, "no rule that asserts all it names was reached"


def _embargo_rule(action: str, em: EM) -> AuthoredRule:
    return _expectation(lambda r: r.action == action and r.pattern.em == {em})


@pytest.mark.spec("SHD-05-051")
@pytest.mark.parametrize(
    ("action", "em", "checked", "premises"),
    [
        ("em.propose", EM.NONE, ("E≺P",), (EMBARGO_LOWERS_PUBLICATION,)),
        ("em.accept", EM.PROPOSED, ("E≺P",), (EMBARGO_LOWERS_PUBLICATION,)),
        (
            "em.propose",
            EM.ACTIVE,
            (),
            (EMBARGO_LOWERS_PUBLICATION, MORE_TIME_TO_DEPLOY),
        ),
        (
            "em.accept",
            EM.REVISE,
            (),
            (EMBARGO_LOWERS_PUBLICATION, MORE_TIME_TO_DEPLOY),
        ),
        ("pec.agree", EM.PROPOSED, ("E≺P",), (EMBARGO_LOWERS_PUBLICATION,)),
    ],
)
def test_the_embargo_rules_assert_the_fix_deployed_before_public(
    action: str, em: EM, checked: tuple[str, ...], premises: tuple[str, ...]
) -> None:
    """The proposal and acceptance of an embargo, and the vendor's agreement
    to it, assert ``D≺P`` under the first premise and stay checked on
    ``E≺P``; the proposal and acceptance of a revision assert it under both.
    None of them fails or cites a blind spot."""
    rule = _embargo_rule(action, em)
    assert rule.desiderata == checked
    (goal,) = rule.asserted
    assert (goal.desideratum, goal.premises) == ("D≺P", premises)
    assert rule.blind_spot is None
    results = [r for r in expectation_results() if r.rule is rule]
    assert results
    assert all(
        r.outcome not in (Outcome.FAILED, Outcome.BLIND_SPOT) for r in results
    )
    if checked:
        met = [r for r in results if r.outcome is Outcome.MET]
        assert met
        assert all([g.desideratum for g in r.goals] == ["E≺P"] for r in met)


@pytest.mark.spec("SHD-05-051")
def test_each_embargo_rule_checking_its_assertion_fails() -> None:
    """Checked rather than asserted, ``D≺P`` fails every embargo rule that
    asserts it somewhere: the chance model cannot judge the premise, so the
    assertion is what keeps the suite green, not a passing check."""
    for rule in _asserting():
        failures = suite_failures(
            check_expectations(
                [checking(rule)], walk_prefixes(), consent_walk_points()
            )
        )
        assert failures, rule.pattern.label
        assert all(
            "D≺P" in {g.desideratum for g in f.failing} for f in failures
        )
