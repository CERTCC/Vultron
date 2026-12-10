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
"""An action rule: a pattern over one vendor's position, roles, an action and
the desiderata it serves (ADR-0235).

* :class:`Position` is one vendor's position: its RM state, its compound case
  state, the case's EM state, and its consent to the embargo in force and to
  each open proposal.  A reading that holds no consent state says so
  (:attr:`Position.consent` is ``None``).
* :class:`RulePattern` names a set of states for each part, or any state.
  :meth:`RulePattern.match` gives *matched*, *unmatched* or *undecided*: a
  part the reading does not hold is unknown, never false (SHD-05-003).
* :class:`AuthoredRule` holds one pattern, its roles, one action, its reason,
  and the desiderata from the case-advice list that its reason is, if any
  (SHD-05-004), or the path preference it names in their place
  (SHD-05-033).  It makes one :class:`Claim` for each desideratum it names:
  that its action serves it, or that its action breaks it nowhere the rule
  matches (ADR-0229).  A carried-over rule records the ``CS_ACTION_RULES`` pair it
  came from and stays inside it (SHD-05-022, SHD-05-023).

Options are named as :mod:`.options` names them.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from functools import cache
from types import MappingProxyType
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    field_validator,
    model_validator,
)

from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.cs import CS
from vultron.core.states.cs_actions import CS_ACTION_RULES, CSPattern
from vultron.core.states.em import EM, EM_TRANSITIONS, EM_Trigger
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
    consent_trigger_is_legal,
)
from vultron.core.states.rm import (
    RM,
    is_valid_rm_transition,
    rm_transition_trigger,
)
from vultron.enums.roles import CVDRole
from vultron.measure.action_rules.blind_spots import OpenBlindSpot
from vultron.measure.action_rules.goals import TERMS_DECISIONS, PathPreference
from vultron.measure.action_rules.options import (
    DEFENSE_OPTION_EVENTS,
    Machine,
    OptionName,
    machine_of,
    trigger_of,
)
from vultron.measure.baselines import (
    Desideratum,
    scope_desiderata,
)
from vultron.measure.baselines.defenses import AVAILABILITIES
from vultron.measure.preferences import TermsDecision
from vultron.measure.standing.model import ActionName
from vultron.measure.standing.options import CSName
from vultron.primitives import NonEmptyString

#: The EM states with an open proposal, the only ones a terms-goal
#: ``em.propose`` rule matches: it names shorter terms than that proposal's.
SHORTENED: frozenset[EM] = frozenset({EM.PROPOSED, EM.REVISE})

ANY_ROLE: Literal["any"] = "any"
"""The roles of a rule that constrains no role, as the ``None`` entry of
:data:`~vultron.core.states.em.EM_TRIGGER_ROLES` does."""

type Roles = frozenset[CVDRole] | Literal["any"]
"""A rule's roles: a non-empty set of CVD roles, or :data:`ANY_ROLE`."""


def desideratum_name(desideratum: Desideratum) -> str:
    """*desideratum*'s notation without LaTeX: ``F_i≺ExOwn``, ``(F∨M)≺P``."""
    return (
        desideratum.notation.strip("$")
        .replace(r"\ev", "")
        .replace(r" \prec ", "≺")
        .replace(r" \lor ", "∨")
    )


@cache
def case_advice_desiderata() -> Mapping[str, Desideratum]:
    """The case-advice desiderata list, by plain name, in catalog order.

    The desiderata each vendor's scope sums
    (:func:`~vultron.measure.baselines.scope_desiderata`): ``E≺P``
    stands for the three ``E`` desiderata and ``ExOwn≺P`` for the three
    ``ExOwn`` ones.  Computed on first use, as that list is.
    """
    return MappingProxyType(
        {desideratum_name(d): d for d in scope_desiderata()}
    )


def defense_goals(option: str) -> tuple[str, ...]:
    """The case-advice desiderata the defense option *option* serves, by
    plain name, in catalog order: each whose left side holds the fact it
    publishes, or the available fact it makes true with it (CEH-12-008).

    Raises:
        KeyError: *option* is not a defense option.
    """
    published = DEFENSE_OPTION_EVENTS[option]
    caused = {published} | {
        a.available for a in AVAILABILITIES if a.published is published
    }
    return tuple(
        name
        for name, desideratum in case_advice_desiderata().items()
        if any(
            event.kind in caused
            for ordering in desideratum.query.orderings
            for event in ordering.firsts
        )
    )


class Claim(StrEnum):
    """What a rule claims its action does to one desideratum it names
    (ADR-0235, ADR-0229)."""

    #: The action meets the desideratum or improves its odds.
    SERVES = "serves"
    #: The action neither breaks the desideratum nor raises the risk to it,
    #: wherever the rule matches.
    BREAKS_NONE = "breaks no goal"


class MatchStatus(StrEnum):
    """Whether a rule's pattern matches a position (ADR-0235, SHD-05-003)."""

    MATCHED = "matched"
    UNMATCHED = "unmatched"
    #: A part the pattern constrains is one the reading does not hold.
    UNDECIDED = "undecided"


class ProposalConsent(BaseModel):
    """A vendor's consent to one open embargo proposal.

    Fields:
        proposal: The proposal, by its register entry.
        state: The vendor's consent to it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    proposal: NonEmptyString
    state: EmbargoConsentState


class ConsentReading(BaseModel):
    """A vendor's consent states, from a reading that holds them.

    Fields:
        in_force: Its consent to the embargo in force; ``None`` when no
            embargo is in force.
        proposals: Its consent to each open proposal, in register order.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    in_force: EmbargoConsentState | None = None
    proposals: tuple[ProposalConsent, ...] = ()


class Position(BaseModel):
    """One vendor's position: the states an action rule reads (SHD-05-001).

    Fields:
        vendor: The vendor.
        rm: Its report-management state.
        cs: Its compound case state.
        em: The case's EM state.
        consent: Its consent states; ``None`` when the reading holds no
            consent state, so a rule with a PEC part is undecided here
            (SHD-05-003).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    vendor: NonEmptyString
    rm: RM
    cs: CSName
    em: EM
    consent: ConsentReading | None = None


@cache
def cs_pattern_matches(pattern: str, state: CS) -> bool:
    """Whether the ``vfdpxa`` *pattern* matches *state*
    (:meth:`~vultron.core.states.cs_actions.CSPattern.matches`), kept: the
    expectations check asks it for every rule at every position.

    Raises:
        ValueError: *pattern* is malformed.
    """
    return CSPattern(pattern).matches(state)


def _a_cs_pattern(pattern: str) -> str:
    CSPattern(pattern)
    return pattern


CSPatternText = Annotated[str, AfterValidator(_a_cs_pattern)]
"""A ``vfdpxa`` pattern (:class:`~vultron.core.states.cs_actions.CSPattern`)."""


class PatternMatch(BaseModel):
    """How a pattern matches one position.

    Fields:
        status: Matched, unmatched or undecided.
        proposals: For a matched pattern with a proposal part, each open
            proposal it matches, in register order: the rule matches once
            for each (SHD-05-020).  Empty otherwise.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: MatchStatus
    proposals: tuple[NonEmptyString, ...] = ()


class RulePattern(BaseModel):
    """A pattern over one vendor's position: a set of states for each part.

    A part left ``None`` matches any state.  An empty set is refused: it
    would match nothing.

    Fields:
        cs: The ``vfdpxa`` pattern over the vendor's compound case state.
        rm: The vendor's report-management states.
        em: The case's EM states.
        in_force: The vendor's consent states to the embargo in force; a
            position with no embargo in force does not match a set.
        proposal: The vendor's consent states to an open proposal; the
            pattern matches once for each open proposal in one of them.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    cs: CSPatternText = "......"
    rm: frozenset[RM] | None = None
    em: frozenset[EM] | None = None
    in_force: frozenset[EmbargoConsentState] | None = None
    proposal: frozenset[EmbargoConsentState] | None = None

    @model_validator(mode="after")
    def _no_empty_part(self) -> RulePattern:
        empty = [
            name
            for name in ("rm", "em", "in_force", "proposal")
            if getattr(self, name) == frozenset()
        ]
        if empty:
            raise ValueError(
                f"a pattern part names at least one state: {', '.join(empty)}"
                " is empty; leave a part out to match any state"
            )
        return self

    @property
    def reads_consent(self) -> bool:
        """Whether the pattern has a PEC part."""
        return self.in_force is not None or self.proposal is not None

    @property
    def label(self) -> str:
        """The pattern as text: its CS part, then each part that names
        states, its states in their enum order: ``VFdpx. · RM ACCEPTED,
        DEFERRED · EM ACTIVE``."""
        parts = [self.cs]
        named: list[tuple[str, frozenset[StrEnum] | None]] = [
            ("RM", self.rm),
            ("EM", self.em),
            ("in-force PEC", self.in_force),
            ("proposal PEC", self.proposal),
        ]
        for title, part in named:
            if part is not None:
                members = type(next(iter(part)))
                states = [m.name for m in members if m in part]
                parts.append(f"{title} {', '.join(states)}")
        return " · ".join(parts)

    def matches_cs(self, state: CS) -> bool:
        """Whether the CS part matches *state*."""
        return cs_pattern_matches(self.cs, state)

    def match(self, position: Position) -> PatternMatch:
        """How the pattern matches *position*.

        A part that fails makes the pattern unmatched, whatever the other
        parts read.  Otherwise a PEC part over a reading with no consent
        state makes it undecided, never matched or unmatched (SHD-05-003).
        """
        if not (
            self.matches_cs(position.cs)
            and (self.rm is None or position.rm in self.rm)
            and (self.em is None or position.em in self.em)
        ):
            return PatternMatch(status=MatchStatus.UNMATCHED)
        if not self.reads_consent:
            return PatternMatch(status=MatchStatus.MATCHED)
        consent = position.consent
        if consent is None:
            return PatternMatch(status=MatchStatus.UNDECIDED)
        if self.in_force is not None and consent.in_force not in self.in_force:
            return PatternMatch(status=MatchStatus.UNMATCHED)
        if self.proposal is None:
            return PatternMatch(status=MatchStatus.MATCHED)
        matched = tuple(
            p.proposal for p in consent.proposals if p.state in self.proposal
        )
        if not matched:
            return PatternMatch(status=MatchStatus.UNMATCHED)
        return PatternMatch(status=MatchStatus.MATCHED, proposals=matched)


class SourcePair(BaseModel):
    """The ``CS_ACTION_RULES`` pattern and action a rule carries over.

    Refused unless ``CS_ACTION_RULES`` holds the pair (SHD-05-022).

    Fields:
        pattern: The source rule's ``vfdpxa`` pattern.
        action: One of the source rule's actions.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pattern: CSPatternText
    action: ActionName

    @model_validator(mode="after")
    def _held_by_cs_action_rules(self) -> SourcePair:
        if (self.pattern, self.action) not in cs_action_pairs():
            raise ValueError(
                f"CS_ACTION_RULES holds no pair {self.pattern}"
                f" {self.action.name}"
            )
        return self


@cache
def cs_action_pairs() -> frozenset[tuple[str, Actions]]:
    """Every pattern and action pair ``CS_ACTION_RULES`` holds."""
    return frozenset(
        (rule.pattern, action)
        for rule in CS_ACTION_RULES
        for action in rule.actions
    )


def _rm_sources(trigger: str) -> frozenset[RM]:
    return frozenset(
        source
        for source in RM
        for dest in RM
        if is_valid_rm_transition(source, dest)
        and rm_transition_trigger(source, dest) == trigger
    )


def _em_sources(trigger: str) -> frozenset[EM]:
    return frozenset(
        source for source, _ in EM_TRANSITIONS[EM_Trigger(trigger)]
    )


def _pec_sources(trigger: str) -> frozenset[EmbargoConsentState]:
    return frozenset(
        state
        for state in EmbargoConsentState
        if consent_trigger_is_legal(state, PEC_Trigger(trigger))
    )


class AuthoredRule(BaseModel):
    """One authored action rule: a suggested action, and why (ADR-0235,
    SHD-05-004).

    Every rule has a reason.  Where the reason is a desideratum, the rule
    names it, and the rule claims that its action serves it; a reason such
    as situation awareness orders no events, so a rule with only that
    reason names no desideratum and is not checked.  A defense or detection
    rule whose action causes a defensive fact names the desiderata that
    fact serves (ADR-0228).  A rule whose action, done at the right time,
    moves no desideratum, as a close once the work is done, claims instead
    that it breaks the desideratum nowhere it matches (ADR-0229): it names
    it in *breaks_none*.  A rule makes one claim for each desideratum.

    Fields:
        pattern: The positions it matches.
        roles: The CVD roles that may take the action, or :data:`ANY_ROLE`.
        action: An option name, for an action that is an option at every position
            the rule matches (SHD-05-005), or a member of ``Actions``
            (SHD-05-018).
        reason: Why a participant would take the action, in words, with any
            condition that is not a pattern part, such as "unless monitoring
            for X".
        desiderata: The desiderata the action serves, by plain name, from
            the case-advice list (:func:`case_advice_desiderata`); empty when
            the reason is not a desideratum.
        breaks_none: The desiderata the action breaks nowhere the rule
            matches, by plain name, from the same list: it neither breaks
            them nor raises the risk to them.  None is also in
            *desiderata*.
        preference: The path preference the reason names in place of
            desiderata (SHD-05-033); the terms goal suits only an option the
            terms check marks (:data:`.goals.TERMS_DECISIONS`).
        source: The ``CS_ACTION_RULES`` pair it carries over; ``None`` for a
            new rule.
        blind_spot: The open issue of a chance-model blind spot the rule
            stands on: its failed expectations pass the suite
            (SHD-05-042).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    pattern: RulePattern
    roles: Roles
    action: ActionName | OptionName
    reason: NonEmptyString
    desiderata: tuple[NonEmptyString, ...] = ()
    breaks_none: tuple[NonEmptyString, ...] = ()
    preference: PathPreference | None = None
    source: SourcePair | None
    blind_spot: OpenBlindSpot | None = None

    @field_validator("roles", mode="after")
    @classmethod
    def _some_role(cls, roles: Roles) -> Roles:
        if roles != ANY_ROLE and not roles:
            raise ValueError(
                "a rule names at least one role, or any role; the role set"
                " is empty"
            )
        return roles

    @field_validator("desiderata", "breaks_none", mode="after")
    @classmethod
    def _from_the_case_advice_list(
        cls, desiderata: tuple[str, ...]
    ) -> tuple[str, ...]:
        listed = case_advice_desiderata()
        unknown = [d for d in desiderata if d not in listed]
        if unknown:
            raise ValueError(
                f"{', '.join(unknown)} is not in the case-advice desiderata"
                f" list ({', '.join(listed)})"
            )
        if len(set(desiderata)) != len(desiderata):
            raise ValueError("a desideratum is named more than once")
        return desiderata

    @model_validator(mode="after")
    def _fits_its_source_and_its_option(self) -> AuthoredRule:
        problems = self._outside_source()
        both = [d for d in self.breaks_none if d in self.desiderata]
        if both:
            problems.append(
                f"a rule makes one claim per desideratum: {', '.join(both)}"
                " is named as served and as broken nowhere"
            )
        if self.preference is not None and self.claims:
            problems.append("a rule names a path preference or desiderata")
        if self.preference is not None and self.pattern.reads_consent:
            problems.append("a path-preference rule has no PEC part")
        if self.preference is not None and self.terms_decision is None:
            problems.append(f"the terms check marks no {self.action}")
        if self.terms_decision is TermsDecision.PROPOSE and not (
            self.pattern.em and self.pattern.em <= SHORTENED
        ):
            problems.append(
                "a terms-goal em.propose rule proposes shorter terms than an"
                " open proposal, so it matches only EM PROPOSED or REVISE"
            )
        if isinstance(self.action, str):
            problems.extend(self._outside_option(self.action))
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _outside_source(self) -> list[str]:
        """Where the rule's CS part leaves its source pattern
        (SHD-05-023)."""
        if self.source is None:
            return []
        source = self.source.pattern
        wider = [
            state.name
            for state in CS
            if self.pattern.matches_cs(state)
            and not cs_pattern_matches(source, state)
        ]
        if wider:
            return [
                f"{self.pattern.cs} matches {', '.join(wider)}, which its"
                f" source {self.source.pattern} does not: a carried-over rule"
                " is narrowed, never widened"
            ]
        return []

    def _outside_option(self, option: str) -> list[str]:
        """The parts that match states from which *option* does not exist
        (SHD-05-026, SHD-05-027)."""
        machine = machine_of(option)
        trigger = trigger_of(option)
        if machine is Machine.RM:
            return _within("RM", self.pattern.rm, _rm_sources(trigger), option)
        if machine is Machine.EM:
            return _within("EM", self.pattern.em, _em_sources(trigger), option)
        if machine is Machine.PEC:
            sources = _pec_sources(trigger)
            parts = [
                ("in-force PEC", self.pattern.in_force),
                ("proposal PEC", self.pattern.proposal),
            ]
            named = [(label, part) for label, part in parts if part]
            if not named:
                return [f"a rule naming {option} needs a PEC part"]
            return [
                problem
                for label, part in named
                for problem in _within(label, part, sources, option)
            ]
        return []

    @property
    def claims(self) -> tuple[tuple[str, Claim], ...]:
        """Each desideratum the rule names, by plain name, with its claim:
        those it serves, then those it breaks nowhere, each in the order
        named."""
        return tuple((d, Claim.SERVES) for d in self.desiderata) + tuple(
            (d, Claim.BREAKS_NONE) for d in self.breaks_none
        )

    @property
    def measured(self) -> bool:
        """Whether the rule names a desideratum the chance model checks."""
        return bool(self.claims)

    @property
    def terms_decision(self) -> TermsDecision | None:
        """The decision the terms check marks for a terms-goal rule's
        option; ``None`` for any other rule, or an option it does not
        mark."""
        if self.preference is not PathPreference.TERMS:
            return None
        return TERMS_DECISIONS.get(self.option or "")

    @property
    def option(self) -> str | None:
        """The option the rule names, or ``None`` when it names an action of
        ``Actions``."""
        return self.action if isinstance(self.action, str) else None

    @property
    def carried_action(self) -> Actions | None:
        """The ``Actions`` member the rule names, or else the one its source
        pair carries; ``None`` for a new rule that names an option."""
        if isinstance(self.action, Actions):
            return self.action
        return None if self.source is None else self.source.action

    @property
    def action_label(self) -> str:
        """Its action as text: the ``Actions`` member it names or carries
        over, in words, with the option it names in parentheses: ``Create fix
        (cs.fix_is_ready)``, ``Monitor for attacks``, or a new rule's bare
        option name."""
        carried = self.carried_action
        if carried is None:
            assert isinstance(self.action, str), "a rule naming no Actions"
            return self.action
        words = action_words(carried)
        if isinstance(self.action, Actions):
            return words
        return f"{words} ({self.action})"

    @property
    def roles_label(self) -> str:
        """Its roles as text: ``any``, or the roles in ``CVDRole`` order."""
        if self.roles == ANY_ROLE:
            return ANY_ROLE
        return ", ".join(r.name for r in CVDRole if r in self.roles)

    def may_take(self, role: CVDRole | None) -> bool:
        """Whether the rule's roles include *role*; ``None`` is any role,
        which every rule's roles include."""
        return role is None or self.roles == ANY_ROLE or role in self.roles


def action_words(action: Actions) -> str:
    """*action* in words: ``Actions.CREATE_FIX`` is ``Create fix``."""
    return action.name.replace("_", " ").capitalize()


def _within[S: StrEnum](
    label: str, part: frozenset[S] | None, sources: frozenset[S], option: str
) -> list[str]:
    if part is None:
        return [
            f"a rule naming {option} names its {label} states; {option} exists"
            f" only from {', '.join(sorted(sources))}"
        ]
    outside = sorted(part - sources)
    if outside:
        return [f"{option} does not exist from {label} {', '.join(outside)}"]
    return []
