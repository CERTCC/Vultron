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


"""The comparison of authored rules with case advice (ADR-0216, SHD-05-010)."""

import copy
from collections.abc import Callable
from typing import Any

import pytest

from test.measure.action_rules.builders import ACTION_RULES_GROUP, make_rule
from test.measure.history.builders import (
    OWNER,
    VENDOR as VENDOR_1,
    VENDOR_2,
    two_vendors_ledger,
)
from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.cs import CS
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules import (
    ANY_ROLE,
    FORCED_STEP,
    NO_STATE_CHANGE,
    NOT_MEASURED,
    OUTLIVE_GOAL,
    AuthoredRule,
    ConsentReading,
    PointComparison,
    ProposalConsent,
    ResultKind,
    RulePattern,
    RuleResult,
    VendorPoint,
    authored_rules,
    case_points,
    compare_point,
    compare_points,
    generated_rules,
    point_at,
    vendor_points,
)
from vultron.measure.action_rules.authored import EMBARGO_BLIND_SPOT
from vultron.measure.advice import Band, Part
from vultron.measure.standing import case_standing

pytestmark = ACTION_RULES_GROUP

_K = ResultKind
_INVITED = EmbargoConsentState.INVITED


def _point(rm: RM, cs: CS, em: EM) -> VendorPoint:
    return point_at(rm, cs, em)


#: The #6492 example: the vendor's report accepted, its fix ready, an
#: embargo active.
_EXTENSION = (RM.ACCEPTED, CS.VFdpxa, EM.ACTIVE)


_rule = make_rule


def _only(comparison: PointComparison, rule: AuthoredRule) -> RuleResult:
    (result,) = [r for r in comparison.results if r.rule == rule]
    return result


# --- SHD-05-010: one result for each matching rule ---


def _agrees() -> AuthoredRule:
    return _rule(
        action="cs.fix_is_deployed",
        roles=frozenset({CVDRole.VENDOR}),
        desiderata=("D≺P", "D≺X"),
    )


def _disagrees() -> AuthoredRule:
    return _rule(
        action="em.propose",
        pattern=RulePattern(em=frozenset({EM.ACTIVE})),
        desiderata=("D≺P",),
    )


def _not_allowed() -> AuthoredRule:
    return _rule(action="cs.fix_is_ready", roles=frozenset({CVDRole.VENDOR}))


def _wrong_role() -> AuthoredRule:
    return _rule(
        action="em.terminate",
        roles=frozenset({CVDRole.REPORTER}),
        pattern=RulePattern(em=frozenset({EM.ACTIVE})),
    )


def _no_state() -> AuthoredRule:
    return _rule(action=Actions.MONITOR_FOR_ATTACKS)


@pytest.mark.spec("SHD-05-010")
@pytest.mark.parametrize(
    ("make", "kind"),
    [
        (_agrees, _K.AGREEMENT),
        (_disagrees, _K.RULE_DISAGREEMENT),
        (_not_allowed, _K.MISPLACED_RULE),
        (_wrong_role, _K.MISPLACED_RULE),
        (_no_state, _K.UNSCORED_RULE),
    ],
    ids=["agreement", "disagreement", "not-allowed", "wrong-role", "unscored"],
)
def test_each_matching_rule_gets_one_result(
    make: Callable[..., Any], kind: ResultKind
) -> None:
    rule = make()
    comparison = compare_point(_point(*_EXTENSION), [rule])
    assert _only(comparison, rule).kind is kind


def test_a_misplaced_rule_says_why() -> None:
    comparison = compare_point(
        _point(*_EXTENSION), [_not_allowed(), _wrong_role()]
    )
    assert "allow no cs.fix_is_ready" in (
        _only(comparison, _not_allowed()).reason or ""
    )
    assert "CASE_OWNER" in (_only(comparison, _wrong_role()).reason or "")


def test_a_fix_before_the_report_is_accepted_is_a_misplaced_rule() -> None:
    """At RM Received the vendor may not make its fix ready (CSB-18-001),
    so a rule to do so is misplaced there and placed once accepted."""
    rule = _not_allowed()
    received = compare_point(_point(RM.RECEIVED, CS.Vfdpxa, EM.NONE), [rule])
    accepted = compare_point(_point(RM.ACCEPTED, CS.Vfdpxa, EM.NONE), [rule])
    assert _only(received, rule).kind is _K.MISPLACED_RULE
    assert _only(accepted, rule).kind is not _K.MISPLACED_RULE


@pytest.mark.parametrize(
    ("roles", "misplaced"),
    [
        (frozenset({CVDRole.COORDINATOR}), True),
        (frozenset({CVDRole.VENDOR}), False),
        (ANY_ROLE, False),
    ],
    ids=["coordinator", "vendor", "any-role"],
)
def test_only_the_vendor_moves_its_own_report(
    roles: frozenset[CVDRole] | str, misplaced: bool
) -> None:
    rule = _rule(
        action="rm.close",
        roles=roles,
        pattern=RulePattern(rm=frozenset({RM.ACCEPTED})),
    )
    result = _only(compare_point(_point(*_EXTENSION), [rule]), rule)
    assert (result.kind is _K.MISPLACED_RULE) is misplaced
    if misplaced:
        assert "VENDOR" in (result.reason or "")


def test_whoever_sends_the_report_causes_its_receipt() -> None:
    rule = _rule(
        action="rm.receive",
        roles=frozenset({CVDRole.REPORTER}),
        pattern=RulePattern(rm=frozenset({RM.START})),
    )
    point = _point(RM.START, CS.vfdpxa, EM.NONE)
    result = _only(compare_point(point, [rule]), rule)
    assert result.kind is not _K.MISPLACED_RULE


def test_a_rule_joined_to_an_option_with_no_band_is_unscored_with_why() -> (
    None
):
    """No participant chooses a public exploit, so case advice gives it no
    band; the rule that names it is unscored with case advice's reason."""
    rule = _rule(action="cs.exploit_made_public", desiderata=("X≺A",))
    point = _point(RM.ACCEPTED, CS.VFdPxa, EM.NONE)
    (verdict,) = [
        v for v in point.verdicts if v.option.name == "cs.exploit_made_public"
    ]
    assert verdict.score is None
    result = _only(compare_point(point, [rule]), rule)
    assert result.kind is _K.UNSCORED_RULE
    assert result.reason == verdict.unscored


def test_an_unclaimed_option_is_listed_once_by_its_name() -> None:
    point = _point(*_EXTENSION)
    (harm_free,) = [
        v
        for v in point.verdicts
        if v.score is not None
        and v.score.band is Band.HARM_FREE
        and v.option.name == "cs.fix_is_deployed"
    ]
    doubled = point.model_copy(
        update={"verdicts": (*point.verdicts, harm_free)}
    )
    unclaimed = [
        r.option
        for r in compare_point(doubled, []).results
        if r.kind is _K.UNCLAIMED_OPTION
    ]
    assert unclaimed.count("cs.fix_is_deployed") == 1


def test_a_pec_option_rule_is_unscored() -> None:
    rule = _rule(
        action="pec.agree",
        pattern=RulePattern(proposal=frozenset({_INVITED})),
    )
    point = _point(*_EXTENSION)
    consent = ConsentReading(
        proposals=(ProposalConsent(proposal="p", state=_INVITED),)
    )
    live = VendorPoint(
        position=point.position.model_copy(update={"consent": consent}),
        verdicts=point.verdicts,
    )
    result = _only(compare_point(live, [rule]), rule)
    assert result.kind is _K.UNSCORED_RULE
    assert result.proposal == "p"
    assert "case advice does not score pec.agree" in (result.reason or "")


@pytest.mark.spec("SHD-05-003")
def test_a_rule_undecided_at_a_point_gives_no_result_and_is_listed() -> None:
    rule = _rule(pattern=RulePattern(proposal=frozenset({_INVITED})))
    comparison = compare_point(_point(*_EXTENSION), [rule])
    assert comparison.undecided == (rule,)
    assert all(r.rule != rule for r in comparison.results)


# --- SHD-05-012, SHD-05-014: what a banded result carries ---


@pytest.mark.spec("SHD-05-012")
@pytest.mark.parametrize(
    "make", [_agrees, _disagrees], ids=["agree", "disagree"]
)
def test_a_banded_result_carries_its_deciding_part_and_named_changes(
    make: Callable[..., Any],
) -> None:
    rule = make()
    result = _only(compare_point(_point(*_EXTENSION), [rule]), rule)
    assert result.deciding_part is not None
    assert result.deciding_size is not None
    assert [c.desideratum for c in result.changes] == list(rule.desiderata)


@pytest.mark.spec("SHD-05-014")
def test_the_extension_disagreement_of_6492_carries_its_issue() -> None:
    """An authored rule that serves ``D ≺ P`` by an embargo extension,
    against the unhelpful band case advice gives it (#6492), carries the
    open issue for that blind spot."""
    (extension,) = [
        r
        for r in authored_rules()
        if r.action == "em.propose" and r.pattern.em == {EM.ACTIVE}
    ]
    assert extension.blind_spot == EMBARGO_BLIND_SPOT
    assert "D≺P" in extension.desiderata
    result = _only(
        compare_point(_point(*_EXTENSION), authored_rules()), extension
    )
    assert result.kind is _K.RULE_DISAGREEMENT
    assert result.band is Band.UNHELPFUL
    assert result.deciding_size == 0
    assert result.blind_spot == EMBARGO_BLIND_SPOT


def test_the_6492_example_deploys_the_fix_in_agreement() -> None:
    comparison = compare_point(_point(*_EXTENSION), authored_rules())
    deploy = [
        r
        for r in comparison.results
        if r.option == "cs.fix_is_deployed"
        and r.rule is not None
        and r.rule.roles == {CVDRole.VENDOR}
    ]
    assert [r.kind for r in deploy] == [_K.AGREEMENT]


def test_an_agreement_carries_no_blind_spot() -> None:
    rule = _agrees().model_copy(update={"blind_spot": EMBARGO_BLIND_SPOT})
    result = _only(compare_point(_point(*_EXTENSION), [rule]), rule)
    assert result.kind is _K.AGREEMENT
    assert result.blind_spot is None


# --- SHD-05-021: unclaimed options ---


@pytest.mark.spec("SHD-05-021")
def test_a_harm_free_option_no_rule_names_is_unclaimed_and_an_unhelpful_one_is_not() -> (
    None
):
    point = _point(*_EXTENSION)
    bands = {
        v.option.name: v.score.band
        for v in point.verdicts
        if v.score is not None
    }
    assert Band.HARM_FREE in bands.values()
    assert Band.UNHELPFUL in bands.values()
    comparison = compare_point(point, [])
    unclaimed = [r.option or "" for r in comparison.results]
    assert all(r.kind is _K.UNCLAIMED_OPTION for r in comparison.results)
    assert sorted(unclaimed) == sorted(
        n for n, b in bands.items() if b is Band.HARM_FREE
    )


def test_an_option_a_matching_rule_names_is_not_unclaimed() -> None:
    comparison = compare_point(_point(*_EXTENSION), [_agrees()])
    assert "cs.fix_is_deployed" not in {
        r.option for r in comparison.results if r.kind is _K.UNCLAIMED_OPTION
    }


# --- SHD-05-024: an event that has happened makes a no-state action ---


@pytest.mark.spec("SHD-05-024")
def test_a_publication_after_p_is_unscored_and_before_p_joins_the_p_option() -> (
    None
):
    rule = _rule(action=Actions.PUBLISH_VULNERABILITY, desiderata=("P≺X",))
    after = _only(
        compare_point(_point(RM.ACCEPTED, CS.VFdPxa, EM.NONE), [rule]), rule
    )
    assert after.kind is _K.UNSCORED_RULE
    assert after.reason == NO_STATE_CHANGE
    assert after.option is None
    before = _only(compare_point(_point(*_EXTENSION), [rule]), rule)
    assert before.option == "cs.public_becomes_aware"
    assert before.kind in (_K.AGREEMENT, _K.RULE_DISAGREEMENT)


# --- SHD-05-028: a rule that names no desideratum is not measured ---


@pytest.mark.spec("SHD-05-028")
def test_a_rule_naming_no_desideratum_is_unscored_with_its_reason() -> None:
    rule = _disagrees().model_copy(
        update={"desiderata": (), "reason": "Coordination: a test reason"}
    )
    result = _only(compare_point(_point(*_EXTENSION), [rule]), rule)
    assert result.kind is _K.UNSCORED_RULE
    assert result.band is None
    assert NOT_MEASURED in (result.reason or "")
    assert "Coordination: a test reason" in (result.reason or "")


@pytest.mark.spec("SHD-05-028")
def test_an_unmeasured_rule_whose_action_changes_no_state_keeps_its_reason() -> (
    None
):
    """The authored rule to monitor for more attacks once attacks are seen
    names no desideratum (D11): its result says both why it has no band and
    the rule's own reason (D9)."""
    (monitor,) = [
        r
        for r in authored_rules()
        if r.action is Actions.MONITOR_FOR_ADDITIONAL_ATTACKS
    ]
    assert not monitor.measured
    point = _point(RM.ACCEPTED, CS.VFdpxA, EM.NONE)
    result = _only(compare_point(point, [monitor]), monitor)
    assert result.kind is _K.UNSCORED_RULE
    assert NO_STATE_CHANGE in (result.reason or "")
    assert NOT_MEASURED in (result.reason or "")
    assert f"its reason: {monitor.reason}" in (result.reason or "")


def test_a_measured_rule_whose_action_changes_no_state_says_only_why() -> None:
    result = _only(
        compare_point(_point(*_EXTENSION), [_no_state()]), _no_state()
    )
    assert result.reason == NO_STATE_CHANGE


def test_a_misplaced_rule_is_misplaced_even_with_no_desideratum() -> None:
    rule = _not_allowed().model_copy(update={"desiderata": ()})
    result = _only(compare_point(_point(*_EXTENSION), [rule]), rule)
    assert result.kind is _K.MISPLACED_RULE


# --- SHD-05-030: a rule joined to a forced step is not measured (D19) ---


@pytest.mark.spec("SHD-05-030")
def test_a_publication_where_an_exploit_forces_awareness_is_not_joined() -> (
    None
):
    rule = _rule(action=Actions.PUBLISH_VULNERABILITY, desiderata=("P≺A",))
    point = _point(RM.ACCEPTED, CS.VFdpXa, EM.NONE)
    forced = [v for v in point.verdicts if v.forced]
    assert [v.option.name for v in forced] == ["cs.public_becomes_aware"]
    result = _only(compare_point(point, [rule]), rule)
    assert result.kind is _K.UNSCORED_RULE
    assert result.option is None
    assert result.reason == FORCED_STEP


@pytest.mark.spec("SHD-05-028", "SHD-05-030")
def test_a_forced_step_rule_with_no_desideratum_says_not_measured_once() -> (
    None
):
    rule = _rule(
        action=Actions.PUBLISH_VULNERABILITY, reason="Defense", desiderata=()
    )
    point = _point(RM.ACCEPTED, CS.VFdpXa, EM.NONE)
    result = _only(compare_point(point, [rule]), rule)
    assert result.kind is _K.UNSCORED_RULE
    assert result.reason == f"{FORCED_STEP}; its reason: Defense"


#: The vendor not yet aware while the public is: ``vfdP..`` forces V next.
_PUBLIC_FIRST = (RM.START, CS.vfdPxa, EM.NONE)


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
    fields: dict[str, Actions | frozenset[CVDRole]]
    | dict[str, Actions]
    | dict[str, frozenset[CVDRole] | str],
) -> None:
    """At ``vfdP..`` the vendor becomes aware next whatever anyone does, so
    a rule for that step is not measured, never a rule disagreement."""
    rule = _rule(desiderata=("V≺X",), **fields)
    point = _point(*_PUBLIC_FIRST)
    forced = [v for v in point.verdicts if v.forced]
    assert [v.option.name for v in forced] == ["cs.vendor_becomes_aware"]
    assert all(v.score is not None for v in forced)
    result = _only(compare_point(point, [rule]), rule)
    assert result.kind is _K.UNSCORED_RULE
    assert result.reason == FORCED_STEP
    assert result.band is None


@pytest.mark.spec("SHD-05-030")
def test_no_authored_rule_is_scored_on_a_forced_step() -> None:
    """D19 across the table: no authored rule gets a band on a step its
    position forces, and the ones joined to such a step say why."""
    rules = authored_rules()
    not_measured = 0
    for point in vendor_points():
        forced = {v.option.name for v in point.verdicts if v.forced}
        for result in compare_point(point, rules).results:
            if result.rule is None:
                continue
            assert result.band is None or result.option not in forced
            not_measured += result.reason == FORCED_STEP
    assert not_measured


# --- SHD-05-013: the comparison changes neither table ---


@pytest.mark.spec("SHD-05-013")
def test_the_comparison_changes_neither_table() -> None:
    authored = authored_rules()
    generated = generated_rules()
    before = (copy.deepcopy(authored), copy.deepcopy(generated))
    comparison = compare_point(_point(*_EXTENSION), authored)
    assert any(r.kind is _K.RULE_DISAGREEMENT for r in comparison.results)
    assert (authored_rules(), generated_rules()) == before


# --- SHD-05-002, SHD-05-011: a live case's vendors ---


@pytest.fixture(scope="module")
def two_vendors() -> tuple[VendorPoint, ...]:
    return case_points(case_standing(two_vendors_ledger().case_ledger()))


@pytest.mark.spec("SHD-05-002")
def test_a_coordinator_rule_matches_once_naming_the_matching_vendor(
    two_vendors: tuple[VendorPoint, ...],
) -> None:
    rule = _rule(
        roles=frozenset({CVDRole.COORDINATOR}),
        pattern=RulePattern(cs="VF...."),
        action=Actions.ENCOURAGE_VENDOR_TO_DEPLOY_FIX,
    )
    results = [
        r
        for c in compare_points(two_vendors, [rule])
        for r in c.results
        if r.rule == rule
    ]
    assert [r.vendor for r in results] == [VENDOR_1]


@pytest.mark.spec("SHD-05-011")
def test_a_rule_joins_the_band_of_its_own_vendor(
    two_vendors: tuple[VendorPoint, ...],
) -> None:
    rule = _rule(action="cs.public_becomes_aware", desiderata=("P≺X",))
    by_vendor = {
        r.vendor: r
        for c in compare_points(two_vendors, [rule])
        for r in c.results
        if r.rule == rule
    }
    assert by_vendor[VENDOR_1].participant == VENDOR_1
    assert by_vendor[VENDOR_2].participant == VENDOR_2
    assert by_vendor[VENDOR_1].band is Band.HARM_FREE
    assert by_vendor[VENDOR_2].band is Band.UNHELPFUL


@pytest.mark.spec("SHD-05-011")
def test_an_em_option_rule_joins_the_participant_in_its_role(
    two_vendors: tuple[VendorPoint, ...],
) -> None:
    owner_rule = _rule(
        action="em.propose",
        roles=frozenset({CVDRole.CASE_OWNER}),
        pattern=RulePattern(em=frozenset({EM.NONE})),
    )
    vendor_rule = owner_rule.model_copy(
        update={"roles": frozenset({CVDRole.VENDOR})}
    )
    (first, _) = compare_points(two_vendors, [owner_rule, vendor_rule])
    owner, vendor = (_only(first, owner_rule), _only(first, vendor_rule))
    assert owner.participant == OWNER
    assert vendor.participant in (VENDOR_1, VENDOR_2)


@pytest.mark.spec("SHD-05-018")
def test_every_position_of_one_vendor_compares_with_no_misplaced_rule() -> (
    None
):
    """Each authored rule that names an option matches only positions where
    case advice lists that option for the rule's roles."""
    comparisons = compare_points(vendor_points(), authored_rules())
    misplaced = [
        r
        for c in comparisons
        for r in c.results
        if r.kind is _K.MISPLACED_RULE
    ]
    assert misplaced == []
    kinds = {r.kind for c in comparisons for r in c.results}
    assert kinds == set(ResultKind) - {_K.MISPLACED_RULE}


_BANDED = {
    "band": Band.HARM_FREE,
    "deciding_part": Part.END,
    "deciding_size": 1,
    "option": "cs.fix_is_deployed",
}


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        (
            {"kind": _K.UNSCORED_RULE, "reason": "r"},
            "only an unclaimed option has no rule",
        ),
        ({"kind": _K.AGREEMENT, "with_rule": True}, "carry a band"),
        (
            {
                "kind": _K.AGREEMENT,
                "with_rule": True,
                "band": Band.HARM_FREE,
            },
            "names its option and its part",
        ),
        (
            {
                "kind": _K.UNCLAIMED_OPTION,
                **_BANDED,
                "changes": [{"desideratum": "D≺P", "change": 1}],
            },
            "only a banded rule result carries its changes",
        ),
        (
            {"kind": _K.UNCLAIMED_OPTION, **_BANDED, "blind_spot": 6492},
            "only a rule disagreement carries a blind spot",
        ),
        (
            {"kind": _K.MISPLACED_RULE, "with_rule": True},
            "a misplaced or unscored rule says why",
        ),
    ],
    ids=[
        "rule-less",
        "agreement-without-band",
        "band-without-part",
        "unclaimed-with-changes",
        "unclaimed-with-blind-spot",
        "misplaced-without-reason",
    ],
)
def test_a_result_whose_fields_do_not_fit_its_kind_is_refused(
    fields: dict, message: str
) -> None:
    fields = dict(fields)
    if fields.pop("with_rule", False):
        fields["rule"] = _no_state()
    with pytest.raises(ValueError, match=message):
        RuleResult.model_validate({"vendor": "v", **fields})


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
@pytest.mark.spec("SHD-05-028")
def test_the_end_the_embargo_rule_is_unscored_with_the_goal() -> None:
    """The one-vendor model ends an embargo at P, X or A at once, so no
    model position matches the rule; its terms, its CS part and source
    left out, are compared where the embargo is active, and show the goal with no number.
    """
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
    result = _only(compare_point(_point(*_EXTENSION), [rule]), rule)
    assert result.kind is _K.UNSCORED_RULE
    assert result.band is None
    assert result.reason is not None
    assert result.reason.endswith(rule.reason)
    assert rule.reason.endswith(OUTLIVE_GOAL)
