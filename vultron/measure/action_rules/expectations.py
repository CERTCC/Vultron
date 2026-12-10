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
"""Each expectation checked against the goal-by-goal judgement (ADR-0235,
SHD-05-041).

An expectation (:mod:`.kinds`) claims that, at each position its pattern
matches, its option meets or improves the odds of the desiderata it names.
At each valid position of one vendor (:func:`~.walk.walk_prefixes`) that
its pattern matches, or, for a rule with a PEC part, each such position
where the vendor is invited to answer the embargo's terms
(:func:`~.walk.consent_walk_points`, #6677), :func:`check_expectation`
judges its option with :func:`~vultron.measure.advice.judge_option` on
every desideratum of the case, and reads each desideratum the rule names:

* a named desideratum still **in play** where the case stands is checked
  on the rule's claim for it (:class:`~.model.Claim`).  A desideratum the
  rule claims to serve passes when the option meets it or moves it to a
  higher zone (:attr:`~vultron.measure.advice.GoalJudgment.move`, never a
  premise case advice takes as given, ADR-0240), so the check reads zones,
  as *beats* ranks them and the no-harm test reads a fall: a ``+`` inside a
  zone keeps its mark but does not pass.  A desideratum the rule claims to
  break nowhere passes unless the option breaks it or raises the risk to it
  (ADR-0229): a ``−`` inside a zone keeps its mark but does not fail;
* a named desideratum already met, broken or no longer applying there is
  **settled**: no option can move it, so it is shown and not checked.

The result is **met** when the option passes every checked desideratum and
**failed** when it fails one.  A failure of an expectation that cites an open
blind-spot issue (:data:`~.blind_spots.OPEN_BLIND_SPOTS`) is a **blind spot**: it
is listed, and the suite passes (SHD-05-042, SHD-05-043).  The check is **not made**
where the rule's option is the step the state model forces next, where the
state machines allow no such option, where the chance model holds no step
for it, where the rule names no desideratum or names the terms goal, or
where every desideratum it names is settled; and it is **undecided** where
the pattern is (SHD-05-003).

The check changes no rule (SHD-05-013).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from enum import StrEnum
from functools import cache

from pydantic import BaseModel, ConfigDict, model_validator

from vultron.measure.action_rules.kinds import (
    NO_STATE_CHANGE,
    expectations,
    resolve_action,
)
from vultron.measure.action_rules.model import (
    AuthoredRule,
    Claim,
    MatchStatus,
    Position,
    case_advice_desiderata,
)
from vultron.measure.action_rules.options import (
    DEFENSE_OPTION_EVENTS,
)
from vultron.measure.action_rules.results import CONSENT_UNDECIDED
from vultron.measure.action_rules.walk import (
    VENDOR,
    WALK_NUMBERS,
    ConsentPoint,
    consent_walk_points,
    open_desiderata,
    walk_options,
    walk_position,
    walk_prefixes,
)
from vultron.measure.advice import (
    GAINING_MOVES,
    LOSING_MOVES,
    GoalJudgment,
    Mark,
    Move,
    OptionJudgment,
    case_desiderata,
    judge_option,
)
from vultron.measure.advice.judgment import Option
from vultron.measure.baselines import VendorDesideratum, defense_events
from vultron.measure.standing import (
    CaseConsent,
    DesideratumStatus,
    PECOption,
)
from vultron.measure.standing.joint import (
    CasePrefix,
    NoJointStep,
    defense_step,
    joint_step,
)
from vultron.primitives import NonEmptyString

NO_DESIDERATUM = "the rule names no desideratum"
"""Why an expectation that names no desideratum is not checked."""

TERMS_GOAL_CHECK = (
    "the rule names the terms goal, which the terms check judges"
    " (SHD-05-034), not the chance model"
)
"""Why a terms-goal expectation is not checked here."""

ALL_SETTLED = "every desideratum it names is already settled here"
"""Why an expectation whose named desiderata are all settled is not
checked: no option can move them."""

NO_JOINT_STEP = "the chance model holds no step for its option here"
"""Why an expectation whose option the chance model has no step for at a
position is not checked, as a fix from a report never accepted."""

NOT_ALLOWED = "the state machines allow no such option here"
"""Why an expectation whose option the state machines do not allow at a
position its pattern matches is not checked: a misplaced rule, which the
expectations page lists."""

_NUMBER = WALK_NUMBERS[VENDOR]
"""The one vendor's number in the walk."""


class OptionNotAllowed(LookupError):
    """The state machines allow no option of that name at a walk prefix."""


class Outcome(StrEnum):
    """What checking one expectation at one position gives (SHD-05-041)."""

    MET = "met or improved odds"
    FAILED = "failed"
    #: Failed, and the rule cites an open blind-spot issue (SHD-05-042).
    BLIND_SPOT = "failed at a blind spot"
    NOT_CHECKED = "not checked"
    UNDECIDED = "undecided"


#: The outcomes that need a reason.
_EXPLAINED = frozenset({Outcome.NOT_CHECKED, Outcome.UNDECIDED})


class NamedGoal(BaseModel):
    """One desideratum an expectation names, after its option.

    Fields:
        desideratum: The desideratum, by plain name.
        claim: What the rule claims its option does to it.
        before: Its state where the case stands.
        state: Its state after the option.
        mark: Its move mark; ``None`` unless it is in play after the option.
        move: Whether the option meets, improves the odds of, raises the
            risk to or breaks it; ``None`` for a move inside a zone.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    desideratum: NonEmptyString
    claim: Claim = Claim.SERVES
    before: DesideratumStatus
    state: DesideratumStatus
    mark: Mark | None = None
    move: Move | None = None

    @property
    def checked(self) -> bool:
        """Whether the check reads it: it is in play where the case stands."""
        return self.before is DesideratumStatus.IN_PLAY

    @property
    def passes(self) -> bool:
        """Whether the option does what the rule claims: for a served
        desideratum, it meets it or moves it to a higher zone, and a ``+``
        inside a zone does not pass; for one it breaks nowhere, it neither
        breaks it nor moves it to a lower zone, and a ``−`` inside a zone
        does not fail."""
        if self.claim is Claim.BREAKS_NONE:
            return self.move not in LOSING_MOVES
        return self.move in GAINING_MOVES

    @property
    def label(self) -> str:
        """It as text: ``D≺P in play =``, ``P≺X met (meets)``, ``P≺A broken
        (settled)``."""
        if not self.checked:
            return f"{self.desideratum} {self.before} (settled)"
        mark = f" {self.mark}" if self.mark is not None else ""
        move = f" ({self.move})" if self.move is not None else ""
        return f"{self.desideratum} {self.state}{mark}{move}"


def named_goal(
    name: str, goal: GoalJudgment, claim: Claim = Claim.SERVES
) -> NamedGoal:
    """*goal*, the judgement of the desideratum named *name* with the claim
    *claim*."""
    return NamedGoal(
        desideratum=name,
        claim=claim,
        before=goal.before,
        state=goal.state,
        mark=goal.mark,
        move=goal.move,
    )


class ExpectationResult(BaseModel):
    """One expectation, checked at one position.

    Fields:
        rule: The expectation.
        position: The vendor's position.
        open_desiderata: The case-advice desiderata still open on the
            walk's history, by plain name; the same position can be reached
            with several.
        outcome: Met, failed, a blind spot, not checked or undecided.
        option: The option the rule's action is here, if any.
        goals: Each desideratum the rule names, judged after the option;
            empty when the option was not judged.
        reason: Why it was not checked or is undecided; set exactly then.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule: AuthoredRule
    position: Position
    open_desiderata: tuple[NonEmptyString, ...] = ()
    outcome: Outcome
    option: NonEmptyString | None = None
    goals: tuple[NamedGoal, ...] = ()
    reason: NonEmptyString | None = None

    @model_validator(mode="after")
    def _explained_exactly_when_unjudged(self) -> ExpectationResult:
        if (self.reason is not None) != (self.outcome in _EXPLAINED):
            raise ValueError(
                "a result not checked or undecided says why, and only it does"
            )
        if self.outcome is Outcome.BLIND_SPOT and self.rule.blind_spot is None:
            raise ValueError("a blind-spot result's rule cites an issue")
        return self

    @property
    def fails_the_suite(self) -> bool:
        """Whether the result fails the test suite: a failure whose rule
        cites no open blind-spot issue (SHD-05-042)."""
        return self.outcome is Outcome.FAILED

    @property
    def failing(self) -> tuple[NamedGoal, ...]:
        """The checked desiderata the option does not do what the rule
        claims for: a served one it neither meets nor moves to a higher
        zone, or one it breaks or moves to a lower zone where the rule
        claims it breaks none."""
        return tuple(g for g in self.goals if g.checked and not g.passes)

    @property
    def label(self) -> str:
        """The outcome as text: a met result by the claims it held (``met
        or improved odds``, ``broke no goal``); otherwise with the issue a
        blind spot cites and the desiderata it fails, or the reason:
        ``failed at a blind spot (#7245): D≺P not met or improved odds``,
        ``failed: P, Ex≺C_i broken or at higher risk``."""
        if self.reason is not None:
            return f"{self.outcome}: {self.reason}"
        if self.outcome is Outcome.MET:
            claims = {g.claim for g in self.goals if g.checked}
            held = [_HELD_CLAIM[c] for c in Claim if c in claims]
            return "; ".join(held) or str(self.outcome)
        text = str(self.outcome)
        if self.outcome is Outcome.BLIND_SPOT:
            text = f"{text} (#{self.rule.blind_spot})"
        failures = [
            f"{', '.join(names)} {_FAILED_CLAIM[claim]}"
            for claim in Claim
            if (
                names := [
                    g.desideratum for g in self.failing if g.claim is claim
                ]
            )
        ]
        if failures:
            text = f"{text}: {'; '.join(failures)}"
        return text


_HELD_CLAIM: dict[Claim, str] = {
    Claim.SERVES: str(Outcome.MET),
    Claim.BREAKS_NONE: "broke no goal",
}
"""How a held claim reads on the expectations page."""

_FAILED_CLAIM: dict[Claim, str] = {
    Claim.SERVES: "not met or improved odds",
    Claim.BREAKS_NONE: "broken or at higher risk",
}
"""How a failed claim reads on the expectations page."""


def judged_goals(
    rule: AuthoredRule, judgment: OptionJudgment
) -> tuple[NamedGoal, ...]:
    """Each desideratum *rule* names, with its claim, from *judgment* of its
    option, for the one vendor.

    Raises:
        KeyError: *judgment* does not judge a desideratum the rule names.
    """
    listed = case_advice_desiderata()
    goals = {g.key: g for g in judgment.goals}
    return tuple(
        named_goal(n, goals[VendorDesideratum(listed[n], _NUMBER)], claim)
        for n, claim in rule.claims
    )


def verdict(rule: AuthoredRule, goals: Sequence[NamedGoal]) -> Outcome:
    """The outcome *goals*, the desiderata *rule* names, give it: met when
    every checked one passes its claim, a blind spot or failed when one
    does not.

    Raises:
        ValueError: none of *goals* is checked.
    """
    checked = [g for g in goals if g.checked]
    if not checked:
        raise ValueError("no named desideratum is in play to check")
    if all(g.passes for g in checked):
        return Outcome.MET
    return Outcome.BLIND_SPOT if rule.blind_spot else Outcome.FAILED


def walk_step(
    prefix: CasePrefix, option: str, consent: CaseConsent | None = None
) -> Option:
    """The case-advice option of the walk's option named *option* at
    *prefix*, with the consent rows *consent*: its joint step, or the
    vendor's answer to its open Invite itself.

    A defense option is the step that causes its defensive fact, which the
    state machines never refuse: an optional step needs only the joint
    model (ADR-0228).

    Raises:
        OptionNotAllowed: the walk allows no such option.
        NoJointStep: the chance model holds no step for it.
    """
    fact = DEFENSE_OPTION_EVENTS.get(option)
    if fact is not None:
        return defense_step(prefix, fact)
    for allowed in walk_options(prefix, consent):
        if allowed.name == option:
            if isinstance(allowed, PECOption):
                return allowed
            return joint_step(prefix, dict(WALK_NUMBERS), allowed)
    raise OptionNotAllowed(f"the state machines allow no {option} here")


def _resolve_at(
    rule: AuthoredRule, prefix: CasePrefix, position: Position
) -> tuple[str | None, str | None]:
    """The option *rule*'s action is at *position*, *prefix*'s, or ``None``
    and why (:func:`~.kinds.resolve_action`): a defense option whose fact
    *prefix* already holds changes no state there (SHD-05-024)."""
    option, why = resolve_action(rule, position)
    fact = None if option is None else DEFENSE_OPTION_EVENTS.get(option)
    if fact is not None and fact in defense_events(prefix.state.defenses):
        return None, NO_STATE_CHANGE
    return option, why


def check_expectation(
    rule: AuthoredRule,
    prefix: CasePrefix,
    consent: CaseConsent | None = None,
) -> ExpectationResult | None:
    """*rule* checked at *prefix*, a walk of the one-vendor model, with the
    vendor's consent rows *consent* (:func:`~.walk.walk_consent`), or none;
    ``None`` where its pattern does not match.

    Raises:
        ValueError: *prefix* holds more than one vendor.
    """
    position = walk_position(prefix, consent)
    match = rule.pattern.match(position)
    if match.status is MatchStatus.UNMATCHED:
        return None
    fields: dict[str, object] = {
        "rule": rule,
        "position": position,
        "open_desiderata": open_desiderata(prefix),
    }

    def unjudged(
        outcome: Outcome, reason: str, **more: object
    ) -> ExpectationResult:
        return ExpectationResult.model_validate(
            {**fields, "outcome": outcome, "reason": reason, **more}
        )

    if match.status is MatchStatus.UNDECIDED:
        return unjudged(Outcome.UNDECIDED, CONSENT_UNDECIDED)
    option, why = _resolve_at(rule, prefix, position)
    if option is None:
        assert why is not None, "an action with no option says why"
        return unjudged(Outcome.NOT_CHECKED, why)
    if rule.preference is not None:
        return unjudged(Outcome.NOT_CHECKED, TERMS_GOAL_CHECK, option=option)
    if not rule.measured:
        return unjudged(Outcome.NOT_CHECKED, NO_DESIDERATUM, option=option)
    try:
        step = walk_step(prefix, option, consent)
    except OptionNotAllowed:
        return unjudged(Outcome.NOT_CHECKED, NOT_ALLOWED, option=option)
    except NoJointStep:
        return unjudged(Outcome.NOT_CHECKED, NO_JOINT_STEP, option=option)
    judgment = judge_option(
        prefix, step, case_desiderata(_NUMBER), consent=consent
    )
    goals = judged_goals(rule, judgment)
    if not any(g.checked for g in goals):
        return unjudged(
            Outcome.NOT_CHECKED, ALL_SETTLED, option=option, goals=goals
        )
    return ExpectationResult.model_validate(
        {
            **fields,
            "outcome": verdict(rule, goals),
            "option": option,
            "goals": goals,
        }
    )


def check_expectations(
    rules: Iterable[AuthoredRule],
    prefixes: Iterable[CasePrefix],
    consent_points: Iterable[ConsentPoint] | None = None,
) -> tuple[ExpectationResult, ...]:
    """Each of *rules* checked at each of *prefixes* its pattern matches,
    rule by rule, each rule's results in the order of *prefixes*.

    With *consent_points*, a rule with a PEC part is checked at those
    instead, the points that hold the vendor's consent rows.
    """
    walks = tuple(prefixes)
    asked = None if consent_points is None else tuple(consent_points)
    plain: tuple[ConsentPoint | tuple[CasePrefix, None], ...] = tuple(
        (prefix, None) for prefix in walks
    )
    return tuple(
        result
        for rule in rules
        for prefix, consent in (
            asked
            if asked is not None and rule.pattern.reads_consent
            else plain
        )
        if (result := check_expectation(rule, prefix, consent)) is not None
    )


@cache
def expectation_results() -> tuple[ExpectationResult, ...]:
    """Every authored expectation checked at every valid position of one
    vendor that its pattern matches (SHD-05-041); a rule with a PEC part at
    each such position where the vendor is invited to answer
    (:func:`~.walk.consent_walk_points`, #6677)."""
    return check_expectations(
        expectations(), walk_prefixes(), consent_walk_points()
    )


def suite_failures(
    results: Iterable[ExpectationResult],
) -> tuple[ExpectationResult, ...]:
    """The results of *results* that fail the test suite: each failure
    whose rule cites no open blind-spot issue (SHD-05-042)."""
    return tuple(r for r in results if r.fails_the_suite)


__all__ = [
    "ALL_SETTLED",
    "NO_DESIDERATUM",
    "NO_JOINT_STEP",
    "NOT_ALLOWED",
    "TERMS_GOAL_CHECK",
    "ExpectationResult",
    "NamedGoal",
    "OptionNotAllowed",
    "Outcome",
    "check_expectation",
    "check_expectations",
    "expectation_results",
    "judged_goals",
    "named_goal",
    "suite_failures",
    "verdict",
    "walk_step",
]
