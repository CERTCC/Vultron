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
"""Each terms-goal rule checked on a live case (ADR-0230, SHD-05-034).

A rule that names the terms goal is judged on the terms mark of the decision
it names, made from the point the analyst looks at: a good mark is an
agreement, a bad one a rule disagreement, and no mark, or no such decision,
an unscored rule.  The rule is first placed: a rule whose option the state
machines do not allow at a vendor's position, or whose roles may not make it,
is a misplaced rule, whatever the marks.  A placed rule with no terms
reading gives no result; the check lists it as undecided (SHD-06-008).  A
terms-goal rule has no PEC part, so the case's consent state never leaves
it undecided.

Every other authored rule is a good practice or an expectation
(:mod:`.kinds`): a good practice is listed with a participant's next actions,
and an expectation is checked against the goal-by-goal judgement
(:mod:`.expectations`).  The check changes no rule (SHD-05-013).

A rule's option is for the participant who can make it: an RM or CS option is
the matched vendor's own; an EM option is the one a participant in the rule's
roles can make.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence

from vultron.core.states.em import EM_TRIGGER_ROLES, EM_Trigger
from vultron.core.states.rm import RM_Trigger
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules.kinds import resolve_action
from vultron.measure.action_rules.model import (
    ANY_ROLE,
    AuthoredRule,
    Machine,
    MatchStatus,
    Position,
    machine_of,
    trigger_of,
)
from vultron.measure.action_rules.results import (
    NO_TERMS_DECISION,
    TERMS_KINDS,
    PointComparison,
    ResultKind,
    RuleResult,
)
from vultron.measure.action_rules.terms import TermsReading
from vultron.measure.action_rules.walk import case_positions
from vultron.measure.preferences import TermsDecision, TermsMark
from vultron.measure.standing import AllowedOption, StandingRecord

type _Roles = Mapping[str, frozenset[CVDRole]]


def _its_reason(rule: AuthoredRule) -> str:
    return f"its reason: {rule.reason}"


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


def _bears_on(option: AllowedOption, vendor: str) -> bool:
    """An EM option bears on every vendor; an RM or CS option on the vendor
    whose state it moves."""
    return (
        machine_of(option.name) is Machine.EM or option.participant == vendor
    )


def _maker(
    rule: AuthoredRule,
    option: str,
    position: Position,
    options: Iterable[AllowedOption],
    roles: _Roles,
) -> str | None:
    """The first participant who can make *option* for *rule* at
    *position*: an option of that name that bears on the vendor, and for an
    EM option one whose participant holds one of the rule's roles."""
    for allowed in options:
        if allowed.name != option or not _bears_on(allowed, position.vendor):
            continue
        if machine_of(option) is not Machine.EM or rule.roles == ANY_ROLE:
            return allowed.participant
        if roles[allowed.participant] & rule.roles:
            return allowed.participant
    return None


def _rule_results(
    rule: AuthoredRule,
    decision: TermsDecision,
    position: Position,
    options: Sequence[AllowedOption],
    roles: _Roles,
    proposal: str | None,
    terms: TermsReading | None,
) -> tuple[RuleResult, ...] | None:
    """*rule*'s results at *position*: one for each decision it names made
    from the point, judged on its terms mark; unscored when the case records
    none.  ``None`` for a placed rule with no *terms*: it is undecided
    (SHD-06-008).  The placement checks come first, so a misplaced rule is
    misplaced either way."""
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

    if option is None:
        assert no_state is not None, "an action with no option says why"
        return result(
            ResultKind.UNSCORED_RULE, reason=f"{no_state}; {_its_reason(rule)}"
        )
    refusal = _role_refusal(rule, option)
    if refusal is not None:
        return result(ResultKind.MISPLACED_RULE, reason=refusal)
    participant = _maker(rule, option, position, options, roles)
    if participant is None:
        return result(
            ResultKind.MISPLACED_RULE,
            reason=(
                f"the state machines allow no {option} here for the rule's"
                f" roles ({rule.roles_label})"
            ),
        )
    return _judged_on_terms(rule, decision, terms, participant, result)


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


def check_position(
    position: Position,
    options: Sequence[AllowedOption],
    roles: _Roles,
    rules: Sequence[AuthoredRule],
    terms: TermsReading | None = None,
) -> PointComparison:
    """Each terms-goal rule of *rules* checked at *position*, where the state
    machines allow *options* and *roles* gives each participant's roles.

    A rule is judged on *terms*, the live case's terms marks at the point;
    with none it is undecided (SHD-06-008).  A rule that names no terms
    goal is passed over.  Changes no rule (SHD-05-013).

    Raises:
        KeyError: An EM option's participant is not in *roles*.
    """
    results: list[RuleResult] = []
    undecided: list[AuthoredRule] = []
    for rule in rules:
        decision = rule.terms_decision
        if decision is None:
            continue
        match = rule.pattern.match(position)
        assert match.status is not MatchStatus.UNDECIDED, (
            "a terms-goal rule has no PEC part"
        )
        if match.status is MatchStatus.UNMATCHED:
            continue
        for proposal in match.proposals or (None,):
            found = _rule_results(
                rule, decision, position, options, roles, proposal, terms
            )
            if found is None:
                undecided.append(rule)
                break
            results.extend(found)
    return PointComparison(
        position=position, results=tuple(results), undecided=tuple(undecided)
    )


def check_case(
    record: StandingRecord,
    rules: Sequence[AuthoredRule],
    terms: TermsReading | None = None,
) -> tuple[PointComparison, ...]:
    """:func:`check_position` at each vendor's position in the case *record*
    reads, in vendor order, with the options the record allows.  Empty for
    a record with a gap."""
    roles = {
        p.participant: frozenset(p.cvd_roles) for p in record.participants
    }
    options = tuple(s.option for s in record.options)
    return tuple(
        check_position(position, options, roles, rules, terms)
        for position in case_positions(record)
    )


__all__ = [
    "check_case",
    "check_position",
]
