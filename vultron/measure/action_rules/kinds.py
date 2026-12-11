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
SHD-05-040).

* A **good practice** is a rule whose action changes no state the chance
  model holds at any position its pattern matches, such as monitoring for
  attacks, or a publication once the public is aware.  It has a role, a
  reason and a pattern, and is listed beside the open options
  (:func:`matching_practices`, SHD-06-010).
* An **expectation** is a rule whose action changes a state the chance model
  holds at every position its pattern matches.  It is checked against the
  goal-by-goal judgement (:mod:`.expectations`, SHD-05-041).

The chance model holds each vendor's RM state and fix path, the case's
``pxa`` public state and its EM state (ADR-0182), and, for case advice, the
Case Owner's consent row for a proposal (#6677;
:data:`~.options.SCORED_MACHINES`): a PEC option changes state only at EM
``PROPOSED``.
An EM option that keeps the EM state, such as a counter-proposal while one
is open, changes nothing it holds.

The kind is read from the rule alone, from every CS and EM state its
pattern can match, never from a walk: a rule is one kind or the other.  A
rule that would be both is refused (:func:`rule_kind`); the authored table
splits such a rule by its CS part.  :func:`resolve_action` gives the option
a rule's action is at one position.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Sequence
from enum import StrEnum
from functools import cache
from typing import cast

from vultron.core.states.cs import CS
from vultron.core.states.cs_invariants import (
    CSEvent,
    cs_happened_events,
    required_next_cs_events,
)
from vultron.core.states.em import EM, EM_TRANSITIONS, EM_Trigger
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules.authored import authored_rules
from vultron.measure.action_rules.model import (
    AuthoredRule,
    MatchStatus,
    Position,
)
from vultron.measure.action_rules.options import (
    ACTION_OPTIONS,
    CS_OPTION_EVENTS,
    SCORED_MACHINES,
    Machine,
    machine_of,
    trigger_of,
)
from vultron.measure.action_rules.premises import AssertedGoal
from vultron.measure.baselines.answers import HOLDING_EM

NO_STATE_CHANGE = "the action changes no state here"
"""Why a rule whose action changes no state at a position has no option."""

FORCED_STEP = "not measured: this step happens anyway"
"""Why a rule joined to a step the state model forces next is not measured,
such as notifying a vendor that public awareness forces to become aware, or a
publication beside a public exploit and an unaware public (#6676, D19;
SHD-05-030)."""


def action_option(rule: AuthoredRule) -> str | None:
    """The option *rule*'s action is where its event has not happened: the
    option it names, or the one :data:`~.options.ACTION_OPTIONS` gives its
    ``Actions`` member; ``None`` for an action that never changes state."""
    if isinstance(rule.action, str):
        return rule.action
    return ACTION_OPTIONS.get(rule.action)


def resolve_action(
    rule: AuthoredRule, position: Position
) -> tuple[str | None, str | None]:
    """The option *rule*'s action is at *position*, or ``None`` and why it
    changes no state there.

    A rule that names an option is that option.  An action of ``Actions`` is the
    option :data:`~.options.ACTION_OPTIONS` gives it, except where the CS event it
    causes has already happened (SHD-05-024).  Either is joined to no option
    where the state model forces its CS event next, whatever anyone does: the
    step happens anyway, so no judgement can say whether the rule's action
    serves it (#6676, D19; SHD-05-030).  At ``vfdP..`` the vendor becomes
    aware next, notified or not; beside a public exploit the public learns
    of the vul from the exploit, not from a publication.

    A defense option is never forced, and a position holds no defensive
    fact, so it is the option at every position; where the case already
    holds its fact, the expectation check reads that from the walk prefix
    and reports no state change (:mod:`.expectations`).
    """
    option = action_option(rule)
    if option is None:
        return None, NO_STATE_CHANGE
    event = CS_OPTION_EVENTS.get(option)
    if event is None:
        return option, None
    named = isinstance(rule.action, str)
    if not named and event in cs_happened_events(position.cs):
        return None, NO_STATE_CHANGE
    if event in required_next_cs_events(position.cs):
        return None, FORCED_STEP
    return option, None


class RuleKind(StrEnum):
    """What an authored rule is (ADR-0235, SHD-05-040)."""

    GOOD_PRACTICE = "good practice"
    EXPECTATION = "expectation"


def changes_state(rule: AuthoredRule, cs: CS, em: EM) -> bool:
    """Whether *rule*'s action changes a state the chance model holds at a
    position with compound case state *cs* and EM state *em*.

    A CS option changes state where its event has not happened, forced next
    or not: the event moves the chance model's state either way.  An EM
    option changes state where one of its transitions from *em* leaves *em*;
    an RM option always does, and so does a defense option: no pattern reads
    a defensive fact, and a position the walk reaches holds none
    (:func:`~.walk.walk_prefixes`).  A PEC option changes state only at EM
    ``PROPOSED``, where the chance model holds the Case Owner's row
    (:data:`~vultron.measure.baselines.answers.HOLDING_EM`, SHD-03-027).  An
    action of ``Actions`` that is no option never does.
    """
    option = action_option(rule)
    if option is None:
        return False
    machine = machine_of(option)
    if machine not in SCORED_MACHINES:
        return False
    if machine is Machine.EM:
        moves = EM_TRANSITIONS[EM_Trigger(trigger_of(option))]
        return any(source is em and dest is not em for source, dest in moves)
    if machine in (Machine.RM, Machine.DEFENSE):
        return True
    if machine is Machine.PEC:
        return em is HOLDING_EM
    event = CS_OPTION_EVENTS[option]
    named = isinstance(rule.action, str)
    return named or event not in cs_happened_events(cs)


def _pattern_states(rule: AuthoredRule) -> Iterable[tuple[CS, EM]]:
    """Every CS and EM state pair *rule*'s pattern can match."""
    ems = rule.pattern.em if rule.pattern.em is not None else frozenset(EM)
    return ((cs, em) for cs in CS if rule.pattern.matches_cs(cs) for em in ems)


def rule_kind(rule: AuthoredRule) -> RuleKind:
    """Whether *rule* is a good practice or an expectation (SHD-05-040).

    The kind is read from the frozen rule alone, so it is cached: a list of
    next actions asks it of every practice at every position.

    Raises:
        ValueError: *rule*'s action changes a state the chance model holds
            at some state its pattern matches and none at another; split
            the rule by its CS part.
    """
    # A frozen model hashes its fields, though the type checker cannot see it.
    return _rule_kind(cast(Hashable, rule))


@cache
def _rule_kind(key: Hashable) -> RuleKind:
    rule = cast(AuthoredRule, key)
    found = {changes_state(rule, cs, em) for cs, em in _pattern_states(rule)}
    if found == {True, False}:
        raise ValueError(
            f"{rule.pattern.label} {rule.action_label} changes a state the"
            " chance model holds at some states its pattern matches and none"
            " at others: split it by its CS part, so it is a good practice or"
            " an expectation"
        )
    return RuleKind.EXPECTATION if True in found else RuleKind.GOOD_PRACTICE


def of_kind(
    rules: Iterable[AuthoredRule], kind: RuleKind
) -> tuple[AuthoredRule, ...]:
    """The rules of *rules* that are *kind*, in order.

    Raises:
        ValueError: a rule is both kinds (:func:`rule_kind`).
    """
    return tuple(rule for rule in rules if rule_kind(rule) is kind)


@cache
def good_practices() -> tuple[AuthoredRule, ...]:
    """The authored rules that are good practices, in table order."""
    return of_kind(authored_rules(), RuleKind.GOOD_PRACTICE)


@cache
def expectations() -> tuple[AuthoredRule, ...]:
    """The authored rules that are expectations, in table order."""
    return of_kind(authored_rules(), RuleKind.EXPECTATION)


def reads_unobservable(
    rule: AuthoredRule, unobservable: frozenset[CSEvent]
) -> bool:
    """Whether *rule*'s CS part names a letter whose event is in
    *unobservable*: the reading holds that letter as unknown, so the
    pattern is undecided there, never matched (CRD-02-005, SHD-05-003)."""
    return any(
        letter != "." and event in unobservable
        for letter, event in zip(rule.pattern.cs, CSEvent, strict=True)
    )


def applies_to(
    rule: AuthoredRule,
    position: Position,
    roles: frozenset[CVDRole],
    unobservable: frozenset[CSEvent] = frozenset(),
) -> bool:
    """Whether *rule* applies to a participant holding *roles* at
    *position*: its pattern matches there, reads no *unobservable* event,
    and its roles include one of *roles* (SHD-06-010).

    A pattern undecided at *position*, as a PEC part is over a reading with
    no consent state (SHD-05-003), or a CS letter whose event is in
    *unobservable* (CRD-02-005), does not apply: it neither matches nor
    fails to.
    """
    return (
        not reads_unobservable(rule, unobservable)
        and rule.pattern.match(position).status is MatchStatus.MATCHED
        and any(rule.may_take(role) for role in roles)
    )


def matching_practices(
    position: Position,
    roles: Iterable[CVDRole],
    practices: Sequence[AuthoredRule] | None = None,
    unobservable: frozenset[CSEvent] = frozenset(),
) -> tuple[AuthoredRule, ...]:
    """The good practices that match *position* and that a participant
    holding *roles* may take, in table order (SHD-06-010).

    A practice whose pattern is undecided at *position*, as a PEC part is
    over a reading with no consent state (SHD-05-003), or a CS letter whose
    event is in *unobservable* (CRD-02-005), is not listed: it neither
    matches nor fails to.  *practices* defaults to the authored
    table's good practices; an expectation among them is never listed.

    Raises:
        ValueError: a rule of *practices* is both kinds (:func:`rule_kind`).
    """
    held = frozenset(roles)
    table = good_practices() if practices is None else practices
    return tuple(
        rule
        for rule in table
        if rule_kind(rule) is RuleKind.GOOD_PRACTICE
        and applies_to(rule, position, held, unobservable)
    )


def asserted_goals(
    option: str,
    positions: Iterable[Position],
    roles: Iterable[CVDRole],
    rules: Sequence[AuthoredRule] | None = None,
    unobservable: frozenset[CSEvent] = frozenset(),
) -> tuple[AssertedGoal, ...]:
    """The desiderata asserted by each expectation whose action is *option*
    at one of *positions* its pattern matches, and that a participant
    holding *roles* may take, each once, in table order (ADR-0240,
    SHD-05-052).

    An expectation is never listed itself (SHD-06-010): what it asserts is
    shown beside the option it would be checked on.  *rules* defaults to the
    authored table's expectations; a pattern undecided at a position, as for
    :func:`matching_practices`, asserts nothing there.
    """
    held = frozenset(roles)
    table = expectations() if rules is None else rules
    at = tuple(positions)
    taken = (
        goal
        for rule in table
        if rule.asserted
        and any(
            applies_to(rule, position, held, unobservable)
            and resolve_action(rule, position)[0] == option
            for position in at
        )
        for goal in rule.asserted
    )
    return tuple(dict.fromkeys(taken))


__all__ = [
    "applies_to",
    "asserted_goals",
    "FORCED_STEP",
    "NO_STATE_CHANGE",
    "RuleKind",
    "action_option",
    "changes_state",
    "expectations",
    "good_practices",
    "matching_practices",
    "of_kind",
    "reads_unobservable",
    "resolve_action",
    "rule_kind",
]
