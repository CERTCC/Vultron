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
"""Action rules that name the terms goal, judged on the terms check's mark
(ADR-0230, SHD-05-033 to SHD-05-038, SHD-06-008)."""

from __future__ import annotations

from typing import Any, NamedTuple

import pytest
from pydantic import ValidationError

from test.measure.action_rules.builders import ACTION_RULES_GROUP, make_rule
from test.measure.preferences._terms_support import TermsHistory, day
from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import (
    FLAGGED,
    NO_TERMS_DECISION,
    TERMS_GOAL,
    VENDOR,
    AuthoredRule,
    MatchStatus,
    PathPreference,
    PointComparison,
    Position,
    ResultKind,
    RulePattern,
    RuleResult,
    TermsReading,
    authored_rules,
    check_position,
    made_from,
    walk_options,
    walk_position,
    walk_prefixes,
)
from vultron.measure.action_rules.pages import authored_table_markdown
from vultron.measure.action_rules.reasons import REJECT_REASON
from vultron.measure.action_rules.walk import every_role_options
from vultron.measure.preferences import (
    TermsDecision,
    TermsMark,
    TermsRule,
    path_preferences,
)
from vultron.measure.standing import AllowedOption

pytestmark = ACTION_RULES_GROUP

_TERMS = PathPreference.TERMS
_OWNER = frozenset({CVDRole.CASE_OWNER})
_P, _A, _R = TermsDecision.PROPOSE, TermsDecision.ACCEPT, TermsDecision.REJECT
E1, E2, E3, E4 = (f"urn:uuid:embargo-{n}" for n in range(1, 5))


def _terms_rule(action: str = "em.reject", **fields: Any) -> AuthoredRule:
    """A Case Owner rule at EM PROPOSED naming the terms goal."""
    base: dict[str, Any] = {
        "action": action,
        "roles": _OWNER,
        "pattern": RulePattern(em=frozenset({EM.PROPOSED})),
        "desiderata": (),
        "preference": _TERMS,
    }
    return make_rule(**(base | fields))


def _reading(case: TermsHistory, after: int) -> TermsReading:
    return TermsReading(
        counts=path_preferences(case.history()).case, after=after
    )


def _only_proposal(*, ready: bool) -> tuple[TermsHistory, int]:
    """A first proposal the Case Owner rejects next, every vendor's fix
    ready or not; the proposal's log index."""
    case = TermsHistory()
    case.aware()
    if ready:
        case.fixed()
    proposed = case.propose(E1, day(30))
    case.reject(E1)
    return case, proposed


_EVERY_ROLE = {VENDOR: frozenset(CVDRole)}
"""The one vendor holds every role, as in the one-vendor walk."""


class _At(NamedTuple):
    """One vendor's position and the options the state machines allow it."""

    position: Position
    options: tuple[AllowedOption, ...]


def _at(rm: RM, cs: CS, em: EM) -> _At:
    """The one vendor at *rm*, *cs* and *em*, holding every role."""
    position = Position(vendor=VENDOR, rm=rm, cs=cs, em=em)
    return _At(position, every_role_options(position))


def _check(
    at: _At,
    rules: list[AuthoredRule],
    terms: TermsReading | None = None,
) -> PointComparison:
    return check_position(at.position, at.options, _EVERY_ROLE, rules, terms)


#: A vendor that accepted the report, before any fix, with an embargo
#: proposed: where the Case Owner's reject rules match.
_PROPOSED = _at(RM.ACCEPTED, CS.Vfdpxa, EM.PROPOSED)


def _results(rule: AuthoredRule, terms: TermsReading) -> list[RuleResult]:
    return list(_check(_PROPOSED, [rule], terms).results)


# --- SHD-05-033: a rule may name a path preference ---


@pytest.mark.spec("SHD-05-033")
def test_a_rule_may_name_the_terms_goal_in_place_of_desiderata() -> None:
    rule = _terms_rule()
    assert rule.preference is _TERMS
    assert rule.terms_decision is _R
    assert not rule.measured
    assert make_rule().terms_decision is None


@pytest.mark.spec("SHD-05-033")
@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"desiderata": ("D≺P",)}, "a path preference or desiderata"),
        (
            {
                "action": "em.terminate",
                "pattern": RulePattern(em=frozenset({EM.ACTIVE})),
            },
            "the terms check marks no em.terminate",
        ),
        (
            {
                "action": "em.propose",
                "roles": "any",
                "pattern": RulePattern(em=frozenset({EM.ACTIVE})),
            },
            "only EM PROPOSED or REVISE",
        ),
        (
            {"action": "em.propose", "roles": "any", "pattern": RulePattern()},
            "names its EM states",
        ),
        (
            {
                "pattern": RulePattern(
                    em=frozenset({EM.PROPOSED}),
                    proposal=frozenset({EmbargoConsentState.INVITED}),
                )
            },
            "has no PEC part",
        ),
    ],
    ids=[
        "with-desiderata",
        "unmarked-option",
        "propose-active",
        "propose-any-em",
        "pec-part",
    ],
)
def test_a_terms_goal_rule_names_a_decision_the_check_marks(
    fields: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        _terms_rule(**fields)


# --- SHD-05-035 to SHD-05-038: the authored rules' reasons ---


def _embargo_rules(action: str) -> list[AuthoredRule]:
    return [
        r
        for r in authored_rules()
        if r.action == action
        and r.pattern.em is not None
        and r.pattern.em <= {EM.PROPOSED, EM.REVISE}
    ]


@pytest.mark.spec("SHD-05-035")
def test_the_case_owner_reject_rules_name_the_terms_goal() -> None:
    rejects = _embargo_rules("em.reject")
    assert len(rejects) == 2
    for rule in rejects:
        assert rule.preference is _TERMS
        assert rule.reason == REJECT_REASON
        assert TERMS_GOAL in rule.reason


@pytest.mark.spec("SHD-05-036")
def test_the_propose_shorter_rules_name_the_terms_goal() -> None:
    shorter = _embargo_rules("em.propose")
    assert len(shorter) == 2
    for rule in shorter:
        assert rule.preference is _TERMS
        assert "propose shorter terms" in rule.reason
        assert rule.reason.endswith(TERMS_GOAL)


@pytest.mark.spec("SHD-05-037")
@pytest.mark.spec("SHD-05-038")
def test_the_vendor_decline_rule_has_its_own_unscored_reason() -> None:
    declines = _embargo_rules("pec.decline")
    assert len(declines) == 2
    for rule in declines:
        assert rule.preference is None
        assert REJECT_REASON not in rule.reason
        assert TERMS_GOAL not in rule.reason
        assert "until case advice scores consent options" in rule.reason


def test_the_case_owner_accept_rules_keep_their_desiderata() -> None:
    accepts = _embargo_rules("em.accept")
    assert accepts
    assert all(r.preference is None and r.named_desiderata for r in accepts)


# --- SHD-05-034: the terms check judges the rule on the terms mark ---


@pytest.mark.spec("SHD-05-034")
@pytest.mark.spec("SHD-05-039")
@pytest.mark.parametrize(
    ("ready", "kind", "mark"),
    [
        (False, ResultKind.RULE_DISAGREEMENT, TermsMark.BAD),
        (True, ResultKind.AGREEMENT, TermsMark.GOOD),
    ],
    ids=["bad-rejection", "good-rejection"],
)
def test_a_rejection_gives_the_result_its_terms_mark_gives(
    ready: bool, kind: ResultKind, mark: TermsMark
) -> None:
    """Rejecting the only proposal is bad while a fix is not ready, and
    good once every fix is."""
    case, proposed = _only_proposal(ready=ready)
    (result,) = _results(_terms_rule(), _reading(case, proposed))
    assert result.kind is kind
    assert (kind in FLAGGED) is (mark is TermsMark.BAD)
    assert result.terms_mark is not None
    assert result.terms_mark.mark is mark
    assert result.terms_mark.rule is TermsRule.REJECT_ONLY_PROPOSAL
    assert result.proposal == E1
    assert result.reason is None


@pytest.mark.spec("SHD-05-039")
def test_a_decision_with_no_mark_is_unscored_and_says_why() -> None:
    """Rejecting an extension before any fix is ready gets no mark."""
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(30))
    case.start(E1, day(30))
    proposed = case.propose(E2, day(200))
    case.reject(E2)
    rule = _terms_rule(pattern=RulePattern(em=frozenset({EM.REVISE})))
    point = _at(RM.ACCEPTED, CS.Vfdpxa, EM.REVISE)
    (result,) = _check(point, [rule], _reading(case, proposed)).results
    assert result.kind is ResultKind.UNSCORED_RULE
    assert result.terms_mark is not None
    assert (
        result.reason == "the terms check gives it no mark (reject_extension)"
    )


@pytest.mark.spec("SHD-05-034")
def test_a_rule_with_no_decision_made_from_the_point_is_unscored() -> None:
    """At the point before the proposal no rejection is made from it."""
    case, proposed = _only_proposal(ready=False)
    (result,) = _results(_terms_rule(), _reading(case, proposed - 1))
    assert result.kind is ResultKind.UNSCORED_RULE
    assert result.terms_mark is None
    assert result.reason is not None
    assert result.reason.startswith(NO_TERMS_DECISION)


@pytest.mark.spec("SHD-05-034")
def test_a_misplaced_terms_goal_rule_is_still_misplaced() -> None:
    """The terms mark judges a rule only where its option is allowed."""
    case, proposed = _only_proposal(ready=False)
    rule = _terms_rule(roles=frozenset({CVDRole.REPORTER}))
    (result,) = _results(rule, _reading(case, proposed))
    assert result.kind is ResultKind.MISPLACED_RULE


@pytest.mark.spec("SHD-05-034")
def test_propose_shorter_terms_is_judged_on_each_shorter_proposal() -> None:
    """Proposals made from the point that end before an open one count;
    a longer one, one stating no end, or one made from another point, does
    not."""
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(30))
    case.start(E1, day(30))
    revision = case.propose(E2, day(60))
    case.propose(E3, day(45), seen=revision)
    case.propose(E4, day(90), seen=revision)
    case.propose("urn:uuid:embargo-5", day(40))
    case.propose("urn:uuid:embargo-6", None, seen=revision)
    rule = _terms_rule(
        action="em.propose",
        roles="any",
        pattern=RulePattern(em=frozenset({EM.REVISE})),
    )
    point = _at(RM.ACCEPTED, CS.Vfdpxa, EM.REVISE)
    judged = list(_check(point, [rule], _reading(case, revision)).results)
    assert [r.proposal for r in judged] == [E3]
    # An extension of the embargo in force, before any fix: no mark.
    assert judged[0].kind is ResultKind.UNSCORED_RULE


# --- the terms reading ---


def test_a_decision_is_made_from_the_point_its_view_names() -> None:
    case = TermsHistory()
    first = case.propose(E1, day(30))
    case.aware()
    late = case.propose(E2, day(20), seen=first)
    rejected = case.reject(E1)
    marks = {
        (m.decision, m.embargo_id): m
        for m in path_preferences(case.history()).case.terms_marks
    }
    assert made_from(marks[(_P, E1)], first - 1)
    assert made_from(marks[(_P, E2)], first)
    assert not made_from(marks[(_P, E2)], late - 1)
    assert made_from(marks[(_R, E1)], rejected - 1)
    assert [m.embargo_id for m in _reading(case, first).decisions(_P)] == [E2]
    reading = _reading(case, late)
    assert [m.embargo_id for m in reading.open_proposals()] == [E1, E2]
    assert [m.embargo_id for m in reading.decisions(_R)] == [E1]
    assert reading.decisions(_A) == ()
    assert _reading(case, rejected).open_proposals()[0].embargo_id == E2


# --- SHD-06-008: a position with no dates leaves the rule undecided ---


@pytest.mark.spec("SHD-06-008")
def test_a_terms_goal_rule_is_undecided_where_no_dates_are_read() -> None:
    """A position of the one-vendor walk holds no dates, so each terms-goal
    rule that matches there is undecided unless it is misplaced, and every
    other rule is passed over."""
    rules = authored_rules()
    goals = [r for r in rules if r.preference is _TERMS]
    assert goals
    seen_undecided = set()
    for prefix in walk_prefixes():
        position = walk_position(prefix)
        comparison = check_position(
            position, walk_options(prefix), _EVERY_ROLE, rules
        )
        assert all(
            r.kind is ResultKind.MISPLACED_RULE for r in comparison.results
        )
        misplaced = [id(r.rule) for r in comparison.results]
        undecided = [id(r) for r in comparison.undecided]
        matched = [
            id(r)
            for r in goals
            if r.pattern.match(position).status is MatchStatus.MATCHED
        ]
        assert sorted(misplaced + undecided) == sorted(matched)
        seen_undecided |= set(undecided)
    assert seen_undecided == {id(r) for r in goals}


def test_the_authored_table_names_the_terms_goal() -> None:
    table = authored_table_markdown(authored_rules())
    assert table.count("| the terms goal |") == 4


# --- a result's fields fit a terms mark ---


def test_a_terms_mark_gives_the_result_its_kind() -> None:
    case, proposed = _only_proposal(ready=False)
    (result,) = _results(_terms_rule(), _reading(case, proposed))
    with pytest.raises(ValidationError, match="gives the result its kind"):
        RuleResult.model_validate(
            dict(result) | {"kind": ResultKind.AGREEMENT}
        )
    with pytest.raises(ValidationError, match="carry a terms mark"):
        RuleResult.model_validate(dict(result) | {"terms_mark": None})


@pytest.mark.spec("SHD-05-034")
def test_an_acceptance_made_from_the_point_is_judged_and_closes_its_proposal() -> (
    None
):
    """The Case Owner's acceptance is the decision an em.accept rule names
    at the point before it; once accepted, a proposal is no longer open, so
    a proposal shorter than it alone is not "shorter terms"."""
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(100))
    before = case.start(E1, day(100)) - 1
    accepted = _reading(case, before).decisions(_A)
    assert [(m.decision, m.embargo_id, m.mark) for m in accepted] == [
        (_A, E1, TermsMark.GOOD)
    ]
    revision = case.propose(E2, day(60))
    case.propose(E3, day(45), seen=revision)
    case.propose(E4, day(80), seen=revision)
    reading = _reading(case, revision)
    assert [m.embargo_id for m in reading.open_proposals()] == [E2]
    shorter = reading.decisions(_P, shorter=True)
    assert [m.embargo_id for m in shorter] == [E3]


@pytest.mark.spec("SHD-06-008")
@pytest.mark.parametrize(
    ("roles", "point"),
    [
        (frozenset({CVDRole.REPORTER}), _PROPOSED),
        (_OWNER, _At(_PROPOSED.position, ())),
    ],
    ids=["role-refused", "no-allowed-option"],
)
def test_a_misplaced_terms_goal_rule_is_misplaced_with_no_reading(
    roles: frozenset[CVDRole], point: _At
) -> None:
    """The placement checks come before the missing dates: a rule its roles
    may not make, or one the machines allow no option for, is misplaced,
    not undecided."""
    rule = _terms_rule(roles=roles)
    comparison = _check(point, [rule])
    assert comparison.undecided == ()
    (result,) = comparison.results
    assert result.kind is ResultKind.MISPLACED_RULE
