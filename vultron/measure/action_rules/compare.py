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
"""The comparison of authored rules with case advice, position by position
(ADR-0216, SHD-05-010).

For one vendor's position, each authored rule that matches it, and each
verdict at it, :func:`compare_point` gives one result:

* an **agreement**: the rule's option is harm-free for the vendor;
* a **rule disagreement**: the rule's option is unhelpful for the vendor;
* a **misplaced rule**: the state machines do not allow the rule's option
  here, or the rule's roles may not make it;
* an **unscored rule**: the rule's action is allowed but has no band, as a
  CVD action that changes no state, a step the state model forces next, or
  an option case advice does not score;
* an **unclaimed option**: an option harm-free for the vendor that no matching
  rule names.

A rule that names the terms goal (SHD-05-034) is judged on the terms mark
of the decision it names, made from the point, in place of a band: a good
mark is an agreement, a bad one a rule disagreement, and no mark, or no
such decision, an unscored rule.

An unhelpful option that no rule names gives no result.  A rule that is
undecided at the position (ADR-0216, SHD-05-003) gives no result either; the
comparison lists it as undecided.  The comparison resolves nothing and
changes neither table (SHD-05-013).

A rule joins case advice on the option name and on the participant the option is
for (SHD-05-011): an RM or CS option is the matched vendor's own; an EM option is
the one a participant in the rule's roles can make.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence

from vultron.core.states.cs_invariants import (
    cs_happened_events,
    required_next_cs_events,
)
from vultron.core.states.em import EM_TRIGGER_ROLES, EM_Trigger
from vultron.core.states.rm import RM_Trigger
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules.model import (
    ACTION_OPTIONS,
    ANY_ROLE,
    CS_OPTION_EVENTS,
    SCORED_MACHINES,
    AuthoredRule,
    Machine,
    MatchStatus,
    Position,
    machine_of,
    trigger_of,
)
from vultron.measure.action_rules.results import (
    CONSENT_UNDECIDED,
    FORCED_STEP,
    NO_STATE_CHANGE,
    NO_TERMS_DECISION,
    NOT_MEASURED,
    TERMS_KINDS,
    TERMS_UNDECIDED,
    DesideratumShift,
    PointComparison,
    ResultKind,
    RuleResult,
)
from vultron.measure.action_rules.terms import TermsReading
from vultron.measure.action_rules.verdicts import OptionVerdict, VendorPoint
from vultron.measure.advice.bands import Band
from vultron.measure.preferences import (
    TermsDecision,
    TermsMark,
)


def _not_measured(rule: AuthoredRule) -> str:
    """Why a rule that names no desideratum gets no band, with its reason
    (SHD-05-028)."""
    return f"{NOT_MEASURED}; {_its_reason(rule)}"


def _its_reason(rule: AuthoredRule) -> str:
    return f"its reason: {rule.reason}"


def _unscored_reason(rule: AuthoredRule, why: str | None) -> str | None:
    """Why *rule* is unscored: *why*, and for a rule that names no
    desideratum also the rule's reason (SHD-05-028), saying "not measured"
    once where the step is forced (SHD-05-030)."""
    if rule.measured:
        return why
    if why is None:
        return _not_measured(rule)
    if why == FORCED_STEP:
        return f"{why}; {_its_reason(rule)}"
    return f"{why}; {_not_measured(rule)}"


def rule_option(rule: AuthoredRule, position: Position) -> str | None:
    """The option *rule*'s action is at *position*; ``None`` when it changes
    no state there (:func:`resolve_action`)."""
    return resolve_action(rule, position)[0]


def resolve_action(
    rule: AuthoredRule, position: Position
) -> tuple[str | None, str | None]:
    """The option *rule*'s action is at *position*, or ``None`` and why it
    changes no state there.

    A rule that names an option is that option.  An action of ``Actions`` is the
    option :data:`ACTION_OPTIONS` gives it, except where the CS event it causes
    has already happened (SHD-05-024).  Either is joined to no option where
    the state model forces its CS event next, whatever anyone does: the
    step happens anyway, so no band can say whether the rule's action
    serves it (#6676, D19; SHD-05-030).  At ``vfdP..`` the vendor becomes
    aware next, notified or not; beside a public exploit the public learns
    of the vul from the exploit, not from a publication.
    """
    named = isinstance(rule.action, str)
    option = (
        rule.action
        if isinstance(rule.action, str)
        else ACTION_OPTIONS.get(rule.action)
    )
    if option is None:
        return None, NO_STATE_CHANGE
    event = CS_OPTION_EVENTS.get(option)
    if event is None:
        return option, None
    if not named and event in cs_happened_events(position.cs):
        return None, NO_STATE_CHANGE
    if event in required_next_cs_events(position.cs):
        return None, FORCED_STEP
    return option, None


def _role_refusal(rule: AuthoredRule, option: str) -> str | None:
    """Why *rule*'s roles may not make *option*; ``None`` when they may.

    An EM option is made by the role the EM trigger roles table gives it; an
    RM option by the vendor whose report it is, except its receipt, which
    whoever sends the report causes.  A CS option is caused by whoever acts,
    so it constrains no role.
    """
    machine = machine_of(option)
    trigger = trigger_of(option)
    role: CVDRole | None = None
    if machine is Machine.EM:
        role = EM_TRIGGER_ROLES[EM_Trigger(trigger)]
    elif machine is Machine.RM and trigger != RM_Trigger.RECEIVE:
        role = CVDRole.VENDOR
    if role is None or rule.may_take(role):
        return None
    return (
        f"{option} is made by {role.name}, which is not among the rule's"
        f" roles ({rule.roles_label})"
    )


def _joins(rule: AuthoredRule, verdict: OptionVerdict, option: str) -> bool:
    if verdict.option.name != option:
        return False
    if machine_of(option) is not Machine.EM:
        return True
    return rule.roles == ANY_ROLE or bool(verdict.roles & rule.roles)


def _rule_results(
    rule: AuthoredRule,
    point: VendorPoint,
    proposal: str | None,
    terms: TermsReading | None,
) -> tuple[RuleResult, ...] | None:
    """*rule*'s results at *point*: one, or for a terms-goal rule one for
    each decision it names made from the point, judged on its terms mark;
    unscored when the case records none.  ``None`` for a placed terms-goal
    rule with no *terms*: it is undecided (SHD-06-008).  The placement
    checks come first, so a misplaced rule is misplaced either way."""
    position = point.position
    option, no_state = resolve_action(rule, position)

    def result(kind: ResultKind, **fields: object) -> tuple[RuleResult]:
        return (
            RuleResult.model_validate(
                {
                    "kind": kind,
                    "vendor": position.vendor,
                    "rule": rule,
                    "proposal": proposal,
                    "option": option,
                    **fields,
                }
            ),
        )

    def unscored(why: str | None, **fields: object) -> tuple[RuleResult]:
        """An unscored-rule result (:func:`_unscored_reason`)."""
        return result(
            ResultKind.UNSCORED_RULE,
            reason=_unscored_reason(rule, why),
            **fields,
        )

    if option is None:
        return unscored(no_state)
    refusal = _role_refusal(rule, option)
    if refusal is not None:
        return result(ResultKind.MISPLACED_RULE, reason=refusal)
    if machine_of(option) not in SCORED_MACHINES:
        return unscored(f"case advice does not score {option}")
    joined = [v for v in point.verdicts if _joins(rule, v, option)]
    if not joined:
        return result(
            ResultKind.MISPLACED_RULE,
            reason=(
                f"the state machines allow no {option} here for the rule's"
                f" roles ({rule.roles_label})"
            ),
        )
    participant = joined[0].option.participant
    decision = rule.terms_decision
    if decision is not None:
        return _judged_on_terms(rule, decision, terms, participant, result)
    if not rule.measured:
        return unscored(None, participant=participant)
    scored = [v for v in joined if v.score is not None]
    if not scored:
        return unscored(joined[0].unscored, participant=participant)
    verdict = scored[0]
    score = verdict.score
    assert score is not None
    agrees = score.band is Band.HARM_FREE
    return result(
        ResultKind.AGREEMENT if agrees else ResultKind.RULE_DISAGREEMENT,
        participant=verdict.option.participant,
        band=score.band,
        deciding_part=score.deciding_part,
        deciding_size=score.deciding_size,
        changes=tuple(
            DesideratumShift(desideratum=d, change=score.changes[d])
            for d in rule.desiderata
        ),
        blind_spot=None if agrees else rule.blind_spot,
    )


def _judged_on_terms(
    rule: AuthoredRule,
    decision: TermsDecision,
    terms: TermsReading | None,
    participant: str,
    result: Callable[..., tuple[RuleResult]],
) -> tuple[RuleResult, ...] | None:
    """A placed terms-goal rule's results, each built by *result*: one for
    each decision it names made from the point, by its terms mark
    (SHD-05-034, SHD-05-039); unscored when the case records none.
    ``None`` with no *terms*: the rule is undecided (SHD-06-008)."""
    if terms is None:
        return None
    marks = terms.decisions(
        decision, shorter=decision is TermsDecision.PROPOSE
    )
    if not marks:
        return result(
            ResultKind.UNSCORED_RULE,
            participant=participant,
            reason=f"{NO_TERMS_DECISION}; {_its_reason(rule)}",
        )
    return tuple(
        found
        for mark in marks
        for found in result(
            TERMS_KINDS[mark.mark],
            proposal=mark.embargo_id,
            participant=mark.decided_by or participant,
            terms_mark=mark,
            reason=(
                f"the terms check gives it no mark ({mark.rule})"
                if mark.mark is TermsMark.NO_MARK
                else None
            ),
        )
    )


def _unclaimed(point: VendorPoint, claimed: set[str]) -> list[RuleResult]:
    """Each option harm-free for the vendor that no matching rule names, once
    for each option name."""
    found: list[RuleResult] = []
    seen: set[str] = set()
    for verdict in point.verdicts:
        name = verdict.option.name
        score = verdict.score
        if (
            score is None
            or score.band is not Band.HARM_FREE
            or name in claimed
            or name in seen
        ):
            continue
        seen.add(name)
        found.append(
            RuleResult(
                kind=ResultKind.UNCLAIMED_OPTION,
                vendor=point.position.vendor,
                option=name,
                participant=verdict.option.participant,
                band=score.band,
                deciding_part=score.deciding_part,
                deciding_size=score.deciding_size,
            )
        )
    return found


def compare_point(
    point: VendorPoint,
    rules: Sequence[AuthoredRule],
    terms: TermsReading | None = None,
) -> PointComparison:
    """The comparison of *rules* with the verdicts at *point*.

    A terms-goal rule is judged on *terms*, the live case's terms marks at
    the point; with none, as at a point of the one-vendor model, it is
    undecided, though it still claims its option (SHD-06-008).  Changes
    neither *rules* nor the verdicts (SHD-05-013).
    """
    results: list[RuleResult] = []
    undecided: list[AuthoredRule] = []
    claimed: set[str] = set()
    for rule in rules:
        match = rule.pattern.match(point.position)
        if match.status is MatchStatus.UNDECIDED:
            undecided.append(rule)
            continue
        if match.status is MatchStatus.UNMATCHED:
            continue
        option = rule_option(rule, point.position)
        if option is not None:
            claimed.add(option)
        for proposal in match.proposals or (None,):
            found = _rule_results(rule, point, proposal, terms)
            if found is None:
                undecided.append(rule)
                break
            results.extend(found)
    results.extend(_unclaimed(point, claimed))
    return PointComparison(
        position=point.position,
        results=tuple(results),
        undecided=tuple(undecided),
    )


def compare_points(
    points: Iterable[VendorPoint],
    rules: Sequence[AuthoredRule],
    terms: TermsReading | None = None,
) -> tuple[PointComparison, ...]:
    """:func:`compare_point` at each of *points*, in order."""
    return tuple(compare_point(point, rules, terms) for point in points)


def undecided_reason(rule: AuthoredRule) -> str:
    """Why *rule* is undecided: the reading holds no consent state for its
    PEC part (SHD-05-003), or no dates for its terms goal (SHD-06-008)."""
    if rule.pattern.reads_consent:
        return CONSENT_UNDECIDED
    return TERMS_UNDECIDED
