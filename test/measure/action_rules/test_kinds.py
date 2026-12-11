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


"""Each authored rule is a good practice or an expectation (ADR-0235,
SHD-05-040), and the good practices that match a position (SHD-06-010)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from test.measure.action_rules.builders import ACTION_RULES_GROUP, make_rule
from test.measure.advice.cases import then_event
from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.cs import CS
from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import (
    FORCED_STEP,
    NO_STATE_CHANGE,
    OPEN_BLIND_SPOTS,
    AuthoredRule,
    ConsentReading,
    Machine,
    MatchStatus,
    Position,
    ProposalConsent,
    RuleKind,
    RulePattern,
    SourcePair,
    asserted_goals,
    authored_rules,
    changes_state,
    expectations,
    good_practices,
    machine_of,
    matching_practices,
    reads_unobservable,
    resolve_action,
    rule_kind,
)
from vultron.measure.action_rules.expectations import (
    OptionNotAllowed,
    Outcome,
    check_expectation,
    walk_step,
)
from vultron.measure.action_rules.premises import (
    EMBARGO_LOWERS_PUBLICATION,
    MORE_TIME_TO_DEPLOY,
    asserted,
)
from vultron.measure.action_rules.walk import (
    walk_options,
    walk_position,
    walk_prefixes,
)
from vultron.measure.baselines import Event, EventKind
from vultron.measure.standing import PECOption
from vultron.measure.standing.joint import CasePrefix, NoJointStep

pytestmark = ACTION_RULES_GROUP


def _changes_a_held_state(rule: AuthoredRule, prefix: CasePrefix) -> bool:
    """Whether *rule*'s action, at the walk *prefix*, is a step of the chance
    model: an option there that the joint model holds a step for."""
    option, _ = resolve_action(rule, walk_position(prefix))
    if option is None:
        return False
    try:
        walk_step(prefix, option)
    except OptionNotAllowed, NoJointStep:
        return False
    return True


def _matched(rule: AuthoredRule) -> list[CasePrefix]:
    return [
        p
        for p in walk_prefixes()
        if rule.pattern.match(walk_position(p)).status is MatchStatus.MATCHED
    ]


@pytest.mark.spec("SHD-05-040")
def test_every_authored_rule_is_a_good_practice_or_an_expectation() -> None:
    rules = authored_rules()
    kinds = [rule_kind(rule) for rule in rules]
    assert set(kinds) == set(RuleKind)
    practices, checks = good_practices(), expectations()
    assert len(practices) + len(checks) == len(rules)
    assert not {id(r) for r in practices} & {id(r) for r in checks}
    assert [r for r in rules if r in practices or r in checks] == list(rules)


@pytest.mark.spec("SHD-05-040")
def test_no_good_practice_changes_a_state_the_chance_model_holds() -> None:
    """At every valid position of one vendor a good practice matches, its
    action is no step of the chance model: it causes no event, or the model
    holds no step for it, as for a consent answer or a counter-proposal."""
    checked = 0
    for rule in good_practices():
        for prefix in _matched(rule):
            checked += 1
            assert not _changes_a_held_state(rule, prefix), (
                f"{rule.pattern.label} {rule.action_label} changes a state at"
                f" {walk_position(prefix)}"
            )
    assert checked > 0


@pytest.mark.spec("SHD-05-040")
def test_an_expectation_changes_a_state_at_every_position_a_walk_reaches() -> (
    None
):
    """At every valid position of one vendor an expectation matches, its
    action changes a state the chance model holds: it is a step of the
    chance model, the step the state model forces next, or an option the
    chance model holds no step for there (a fix from a report never
    accepted); never an action that changes no state."""
    checked = 0
    for rule in expectations():
        for prefix in _matched(rule):
            checked += 1
            position = walk_position(prefix)
            label = f"{rule.pattern.label} {rule.action_label} at {position}"
            assert changes_state(rule, position.cs, position.em), label
            assert resolve_action(rule, position)[1] != NO_STATE_CHANGE, label
    assert checked > 0
    assert any(
        _changes_a_held_state(rule, prefix)
        for rule in expectations()
        for prefix in _matched(rule)
    )


def _carried(cs: str, action: Actions, **fields: object) -> AuthoredRule:
    return make_rule(
        pattern=RulePattern(cs=cs),
        action=action,
        desiderata=(),
        source=SourcePair(pattern=".....A", action=action),
        **fields,
    )


@pytest.mark.spec("SHD-05-040")
def test_a_rule_that_would_be_both_kinds_is_refused() -> None:
    """A publication before and after P is an option at one and changes
    no state at the other, so its rule names no kind until it is split."""
    both = _carried(".....A", Actions.PUBLISH_VULNERABILITY)
    with pytest.raises(ValueError, match="split it by its CS part"):
        rule_kind(both)
    before = _carried("...p.A", Actions.PUBLISH_VULNERABILITY)
    after = _carried("...P.A", Actions.PUBLISH_VULNERABILITY)
    assert rule_kind(before) is RuleKind.EXPECTATION
    assert rule_kind(after) is RuleKind.GOOD_PRACTICE


@pytest.mark.parametrize(
    ("action", "pattern", "cs", "em", "expected"),
    [
        (
            Actions.MONITOR_FOR_ATTACKS,
            RulePattern(),
            CS.vfdpxa,
            EM.NONE,
            False,
        ),
        (
            "cs.fix_is_ready",
            RulePattern(cs="Vfd..."),
            CS.Vfdpxa,
            EM.NONE,
            True,
        ),
        (
            Actions.PUBLISH_VULNERABILITY,
            RulePattern(cs="...P.."),
            CS.VfdPxa,
            EM.NONE,
            False,
        ),
        (
            "em.propose",
            RulePattern(em=frozenset({EM.PROPOSED})),
            CS.Vfdpxa,
            EM.PROPOSED,
            False,
        ),
        (
            "em.propose",
            RulePattern(em=frozenset({EM.ACTIVE})),
            CS.Vfdpxa,
            EM.ACTIVE,
            True,
        ),
        (
            "pec.agree",
            RulePattern(
                em=frozenset({EM.PROPOSED}),
                proposal=frozenset({EmbargoConsentState.INVITED}),
            ),
            CS.Vfdpxa,
            EM.PROPOSED,
            True,
        ),
        (
            "pec.agree",
            RulePattern(proposal=frozenset({EmbargoConsentState.INVITED})),
            CS.Vfdpxa,
            EM.NONE,
            False,
        ),
        (
            "pec.agree",
            RulePattern(
                em=frozenset({EM.REVISE}),
                proposal=frozenset({EmbargoConsentState.INVITED}),
            ),
            CS.Vfdpxa,
            EM.REVISE,
            False,
        ),
        (
            "rm.close",
            RulePattern(rm=frozenset({RM.ACCEPTED})),
            CS.VFDPXA,
            EM.EXITED,
            True,
        ),
    ],
)
@pytest.mark.spec("SHD-05-040")
def test_an_action_changes_state_only_where_the_chance_model_holds_it(
    action: Actions | str,
    pattern: RulePattern,
    cs: CS,
    em: EM,
    expected: bool,
) -> None:
    """The chance model holds RM, CS and EM, and the Case Owner's row only
    for a proposal of an embargo not yet started (#6677): an answer to a
    revision changes nothing it holds.  A counter-proposal while one is open
    keeps the EM state."""
    rule = make_rule(pattern=pattern, action=action, desiderata=())
    assert changes_state(rule, cs, em) is expected


@pytest.mark.spec("SHD-05-042")
def test_a_rule_cites_only_an_open_blind_spot_issue(
    open_blind_spot: int,
) -> None:
    assert make_rule(blind_spot=open_blind_spot).blind_spot == open_blind_spot
    with pytest.raises(ValidationError, match="not an open blind-spot issue"):
        make_rule(blind_spot=open_blind_spot + 1)


@pytest.mark.spec("SHD-05-042")
def test_no_blind_spot_is_open_so_a_rule_cites_none() -> None:
    """The embargo's protection is a premise the rules assert, not a blind
    spot they cite (ADR-0240), so no blind-spot issue is open today."""
    assert dict(OPEN_BLIND_SPOTS) == {}
    with pytest.raises(ValidationError, match="none is open"):
        make_rule(blind_spot=7245)


_PUBLIC = Position(vendor="v", rm=RM.ACCEPTED, cs=CS.VfdPxa, em=EM.NONE)


@pytest.mark.spec("SHD-06-010")
def test_the_matching_practices_follow_the_position_and_the_roles() -> None:
    vendor = matching_practices(_PUBLIC, {CVDRole.VENDOR})
    reporter = matching_practices(_PUBLIC, {CVDRole.REPORTER})
    assert vendor
    assert all(rule_kind(r) is RuleKind.GOOD_PRACTICE for r in vendor)
    assert all(
        r.pattern.match(_PUBLIC).status is MatchStatus.MATCHED for r in vendor
    )
    assert all(r.may_take(CVDRole.VENDOR) for r in vendor)
    only_others = [r for r in reporter if not r.may_take(CVDRole.VENDOR)]
    assert only_others, "a non-vendor practice matches at a public position"
    assert not set(map(id, only_others)) & set(map(id, vendor))
    assert matching_practices(_PUBLIC, ()) == ()


@pytest.mark.spec("SHD-06-010")
def test_a_practice_whose_pattern_is_undecided_is_not_listed() -> None:
    """A practice that reads PEC is listed neither way over a reading with
    no consent state, and listed over one that holds the vendor's
    invitation.  The authored consent answers are expectations now (#6677),
    so the practice here is built for the test."""
    practice = make_rule(
        pattern=RulePattern(
            em=frozenset({EM.PROPOSED}),
            proposal=frozenset({EmbargoConsentState.INVITED}),
        ),
        action=Actions.MONITOR_FOR_ATTACKS,
        desiderata=(),
    )
    assert rule_kind(practice) is RuleKind.GOOD_PRACTICE
    proposed = Position(
        vendor="v", rm=RM.ACCEPTED, cs=CS.Vfdpxa, em=EM.PROPOSED
    )
    invited = proposed.model_copy(
        update={
            "consent": ConsentReading(
                proposals=(
                    ProposalConsent(
                        proposal="e1", state=EmbargoConsentState.INVITED
                    ),
                )
            )
        }
    )
    roles = {CVDRole.VENDOR}
    assert matching_practices(proposed, roles, [practice]) == ()
    assert matching_practices(invited, roles, [practice]) == (practice,)
    assert not [
        r
        for r in matching_practices(invited, roles)
        if r.pattern.reads_consent
    ]


@pytest.mark.spec("SHD-06-010")
def test_a_practice_that_reads_an_unobservable_event_is_not_listed() -> None:
    """Monitoring for attacks reads ``a``: where the source cannot observe
    attacks, the letter is unknown, so the practice is undecided, never
    matched (CRD-02-005)."""
    position = Position(vendor="v", rm=RM.ACCEPTED, cs=CS.VfdPxa, em=EM.NONE)
    roles = {CVDRole.VENDOR}
    monitor = [
        r
        for r in matching_practices(position, roles)
        if r.action is Actions.MONITOR_FOR_ATTACKS
    ]
    assert monitor
    assert reads_unobservable(monitor[0], frozenset({CSEvent.A}))
    assert not reads_unobservable(monitor[0], frozenset({CSEvent.D}))
    hidden = matching_practices(
        position, roles, unobservable=frozenset({CSEvent.A})
    )
    assert not [r for r in hidden if r.action is Actions.MONITOR_FOR_ATTACKS]
    assert hidden


# --- SHD-05-024: an event that has happened makes a no-state action ---

_EXTENSION = Position(
    vendor="https://example.org/actors/vendor",
    rm=RM.ACCEPTED,
    cs=CS.VFdpxa,
    em=EM.ACTIVE,
)


def _at(cs: CS, em: EM = EM.NONE) -> Position:
    return _EXTENSION.model_copy(update={"cs": cs, "em": em})


@pytest.mark.spec("SHD-05-024")
def test_a_publication_after_p_changes_no_state_and_before_p_is_the_p_option() -> (
    None
):
    rule = make_rule(action=Actions.PUBLISH_VULNERABILITY, desiderata=("P≺X",))
    assert resolve_action(rule, _at(CS.VFdPxa)) == (None, NO_STATE_CHANGE)
    assert resolve_action(rule, _EXTENSION) == (
        "cs.public_becomes_aware",
        None,
    )


def _walk_prefix_at(cs: CS) -> CasePrefix:
    (found, *_) = [p for p in walk_prefixes() if walk_position(p).cs is cs]
    return found


@pytest.mark.spec("SHD-05-024")
def test_a_defensive_publication_after_p_still_causes_its_own_fact() -> None:
    """SHD-05-024 holds per fact: once P has happened, publishing a
    mitigation is still the option that causes mitigation published."""
    rule = make_rule(
        action=Actions.PUBLISH_MITIGATION, desiderata=("(F∨M)≺X",)
    )
    assert resolve_action(rule, _at(CS.VfdPxa)) == (
        "defense.publish_mitigation",
        None,
    )
    step = walk_step(_walk_prefix_at(CS.VfdPxa), "defense.publish_mitigation")
    assert not isinstance(step, PECOption)
    assert step.event == Event(EventKind.MITIGATION_PUBLISHED)
    assert Event(EventKind.MITIGATION) in step.events


@pytest.mark.spec("SHD-05-024")
def test_a_later_publication_of_the_same_kind_changes_no_state() -> None:
    """Once a mitigation is published, publishing one again changes no
    state, while a detection's first publication still does."""
    published = then_event(
        _walk_prefix_at(CS.VfdPxa), EventKind.MITIGATION_PUBLISHED
    )
    with pytest.raises(NoJointStep):
        walk_step(published, "defense.publish_mitigation")
    again = make_rule(
        action=Actions.PUBLISH_MITIGATION,
        pattern=RulePattern(cs="VfdP.."),
        desiderata=("(F∨M)≺X",),
    )
    result = check_expectation(again, published)
    assert result is not None
    assert result.outcome is Outcome.NOT_CHECKED
    assert result.reason == NO_STATE_CHANGE
    detection = walk_step(published, "defense.publish_detection")
    assert not isinstance(detection, PECOption)
    assert detection.event == Event(EventKind.DETECTION_PUBLISHED)


# --- SHD-05-030: a rule joined to a forced step is not measured (D19) ---


@pytest.mark.spec("SHD-05-030")
def test_a_publication_where_an_exploit_forces_awareness_is_not_joined() -> (
    None
):
    rule = make_rule(action=Actions.PUBLISH_VULNERABILITY, desiderata=("P≺A",))
    assert resolve_action(rule, _at(CS.VFdpXa)) == (None, FORCED_STEP)


@pytest.mark.spec("SHD-05-030")
@pytest.mark.parametrize(
    "fields",
    [
        {
            "action": "cs.vendor_becomes_aware",
            "roles": frozenset({CVDRole.VENDOR}),
        },
        {
            "action": Actions.NOTIFY_VENDOR,
            "roles": frozenset({CVDRole.REPORTER}),
        },
        {"action": Actions.PAY_ATTENTION_TO_PUBLIC_REPORTS},
    ],
    ids=["named-option", "notify-vendor", "pay-attention"],
)
def test_a_rule_joined_to_a_step_the_model_forces_is_not_measured(
    fields: dict[str, object],
) -> None:
    """At ``vfdP..`` the vendor becomes aware next whatever anyone does, so
    a rule for that step is joined to no option."""
    rule = make_rule(desiderata=("V≺X",), **fields)
    position = Position(
        vendor=_EXTENSION.vendor, rm=RM.START, cs=CS.vfdPxa, em=EM.NONE
    )
    assert resolve_action(rule, position) == (None, FORCED_STEP)


# --- SHD-05-005: an option a rule names is one the case can open ---


@pytest.mark.spec("SHD-05-005")
def test_each_authored_option_is_an_option_case_advice_can_list() -> None:
    listed = {o.name for p in walk_prefixes() for o in walk_options(p)}
    for rule in authored_rules():
        option = rule.option
        if option is None:
            continue
        if machine_of(option) is Machine.PEC:
            # Case advice has no PEC options yet (#6677): named by its trigger.
            continue
        assert option in listed, rule


# --- SHD-05-052: what the expectations on an option assert ---


def _embargo_at(em: EM, cs: CS = CS.VFdpxa) -> Position:
    return Position(vendor="v", rm=RM.ACCEPTED, cs=cs, em=em)


_ANYONE = frozenset({CVDRole.VENDOR})
_OWNER_ONLY = frozenset({CVDRole.CASE_OWNER})
_STARTS = (asserted("D≺P", EMBARGO_LOWERS_PUBLICATION),)
_EXTENDS = (asserted("D≺P", EMBARGO_LOWERS_PUBLICATION, MORE_TIME_TO_DEPLOY),)


@pytest.mark.spec("SHD-05-052")
@pytest.mark.parametrize(
    ("option", "em", "roles", "expected"),
    [
        ("em.propose", EM.NONE, _ANYONE, _STARTS),
        ("em.accept", EM.PROPOSED, _OWNER_ONLY, _STARTS),
        ("em.propose", EM.ACTIVE, _ANYONE, _EXTENDS),
        ("em.accept", EM.REVISE, _OWNER_ONLY, _EXTENDS),
        ("em.accept", EM.REVISE, _ANYONE, ()),
        ("em.accept", EM.NONE, _OWNER_ONLY, ()),
        ("cs.fix_is_deployed", EM.NONE, _ANYONE, ()),
    ],
    ids=[
        "propose",
        "accept",
        "propose-revision",
        "accept-revision",
        "role-may-not-take",
        "other-option",
        "no-asserting-rule",
    ],
)
def test_an_option_carries_what_its_expectations_assert(
    option: str,
    em: EM,
    roles: frozenset[CVDRole],
    expected: tuple[object, ...],
) -> None:
    """Each embargo option carries the assertion of the expectation on it,
    for a participant whose roles may take it; any other option carries
    none."""
    assert asserted_goals(option, [_embargo_at(em)], roles) == expected


@pytest.mark.spec("SHD-05-052")
def test_an_unmatched_or_unobservable_pattern_asserts_nothing() -> None:
    """Once the public is aware the embargo patterns do not match, and where
    the source cannot observe public awareness they are undecided: neither
    asserts anything."""
    assert (
        asserted_goals(
            "em.propose", [_embargo_at(EM.NONE, CS.VFdPxa)], _ANYONE
        )
        == ()
    )
    unseen = frozenset({CSEvent.P})
    assert (
        asserted_goals(
            "em.propose", [_embargo_at(EM.NONE)], _ANYONE, unobservable=unseen
        )
        == ()
    )
    assert asserted_goals("em.propose", [], _ANYONE) == ()


@pytest.mark.spec("SHD-05-052")
def test_each_assertion_is_given_once_from_the_rules_passed() -> None:
    """Several matching positions, or the same rule twice, give each
    assertion once; *rules* replaces the authored expectations, and a rule
    that asserts nothing adds nothing."""
    (propose,) = [
        r
        for r in expectations()
        if r.action == "em.propose" and r.pattern.em == {EM.NONE}
    ]
    twice = [_embargo_at(EM.NONE), _embargo_at(EM.NONE, CS.Vfdpxa)]
    assert asserted_goals("em.propose", twice, _ANYONE) == _STARTS
    assert (
        asserted_goals("em.propose", twice, _ANYONE, [propose, propose])
        == _STARTS
    )
    plain = propose.model_copy(update={"asserted": ()})
    assert asserted_goals("em.propose", twice, _ANYONE, [plain]) == ()
    assert asserted_goals("em.propose", twice, _ANYONE, []) == ()
