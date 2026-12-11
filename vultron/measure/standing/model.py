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
"""The standing record: where a case stands at its ledger's last entry.

A :class:`StandingRecord` holds, for the case, its EM state and public state
(:class:`CaseStanding`), and for each participant its report-management
state and, for a vendor with a case-state sequence, that sequence, its
compound case state and its scope's score (:class:`ParticipantStanding`).
EM is one state for the case, derived from its embargo register (ADR-0122);
each participant stands in it.

Everything that follows from the states is read from them, never stored
beside them, so it cannot disagree: each desideratum's status is read from
its term in the score, on the vendor's walk
(:mod:`~vultron.measure.standing.desiderata`),
each allowed option from the states and the case's defensive facts
(:mod:`~vultron.measure.standing.options`),
and each CVD action a participant's case state makes possible from the
action rules (:class:`ActionAdvice`, :mod:`~vultron.core.states.cs_actions`).

A ledger with a hole yields no reading at all, only the
:class:`StandingGap` that names the hole: a measure over a history with a
hole is wrong, not imprecise (CEH-02-006).
"""

from __future__ import annotations

from fractions import Fraction
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    model_validator,
)

from vultron.core.scoring.potential_actions import Actions
from vultron.core.states.cs_actions import cs_actions
from vultron.core.states.cs_invariants import (
    CSEvent,
    cs_dimensions,
    replay_cs_history,
)
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole, cvd_roles_named
from vultron.measure.baselines.defenses import Availability
from vultron.measure.history import (
    BY_NAME,
    CaseEventHistory,
    PxaName,
    UnreadableEntry,
    holds_deployer_role,
)
from vultron.measure.ledger import UnusableRow
from vultron.measure.preferences import PathPreferences
from vultron.measure.scoring import ScopeScore, UnscoredScope
from vultron.measure.sequences import (
    CaseStatePrefix,
    UnprojectableParticipant,
)
from vultron.measure.standing.defense import DefenseOption, defense_options
from vultron.measure.standing.desiderata import (
    DesideratumStanding,
    desiderata_standing,
)
from vultron.measure.standing.options import (
    CSName,
    CSOption,
    EMOption,
    RMOption,
    StepOption,
    cs_options,
    em_options,
    rm_options,
)
from vultron.primitives import NonEmptyString


class CaseStanding(BaseModel):
    """Where the case itself stands at the ledger's last entry.

    Fields:
        em: The case's EM state, derived from its embargo register
            (ADR-0122).  Every participant stands in this one state.
        pxa: The case's public state, as the CASE_MANAGER adopted it.
        unobservable: The case-state events the case's source cannot
            observe, which every reading of the case takes as unknown, never
            as not happened (CRD-02-005).  Empty for a source that observes
            every event, as the Vultron ledger does.
        mitigation: How far a mitigation has come in the case, as its
            history records it (ADR-0228): none, available, or published.
            Required, as the EM state is: a reading always states it.
        detection: How far a detection has come in the case, likewise.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    em: EM
    pxa: PxaName
    unobservable: frozenset[CSEvent] = frozenset()
    mitigation: Availability
    detection: Availability


class ParticipantStanding(BaseModel):
    """Where one participant stands at the ledger's last entry.

    Fields:
        participant: The participant's actor.
        roles: Its case roles, upper-cased and sorted.
        joined: ``False`` while it is an inert invitee.
        rm: Its report-management state.
        case: The case's EM and public state, which every participant stands
            in, and the case-state events its source cannot observe.
        sequence: Its case-state sequence, for a vendor with one: the
            history an allowed :class:`CSOption` extends.
        scope: Its scope, scored on its one-vendor walk
            (:func:`~vultron.measure.scoring.vendor_scope`), or why the walk
            cannot go on from the case; set exactly when *sequence* is.
        unscored: Why it has no case-state sequence, for every other
            participant (CEH-05-007).  Exactly one of *sequence* and
            *unscored* is set.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    roles: tuple[NonEmptyString, ...] = ()
    joined: bool = True
    rm: RM
    case: CaseStanding
    sequence: CaseStatePrefix | None = None
    scope: ScopeScore | UnscoredScope | None = None
    unscored: UnprojectableParticipant | None = None

    @model_validator(mode="after")
    def _scored_or_says_why_not(self) -> ParticipantStanding:
        problems: list[str] = []
        if (self.sequence is None) == (self.unscored is None):
            problems.append(
                "a participant has either a sequence or the reason it has none"
            )
        if (self.sequence is None) != (self.scope is None):
            problems.append(
                "a vendor's scope is scored with its sequence, and an"
                " unscored participant has neither"
            )
        if (
            self.unscored is not None
            and self.unscored.participant != self.participant
        ):
            problems.append(
                f"the reason given is {self.unscored.participant}'s, not"
                f" {self.participant}'s"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @computed_field
    @property
    def case_state(self) -> CSName | None:
        """The compound case state its sequence reaches; ``None`` with no
        sequence."""
        if self.sequence is None:
            return None
        return replay_cs_history(self.sequence)

    @computed_field
    @property
    def desiderata(self) -> tuple[DesideratumStanding, ...]:
        """Each desideratum of its scope met, broken, in play, no longer
        applying, unknown or unscored; none for a participant with no
        score."""
        if self.scope is None:
            return ()
        return desiderata_standing(
            self.scope,
            self.case.unobservable,
            deployer=holds_deployer_role(self.roles),
        )

    @computed_field
    @property
    def rm_options(self) -> tuple[RMOption, ...]:
        """The report-management options allowed from :attr:`rm`."""
        state = self.case_state
        if state is None:
            return rm_options(self.participant, self.rm, None, None)
        vf, d, _ = cs_dimensions(state)
        return rm_options(self.participant, self.rm, vf, d)

    @computed_field
    @property
    def cs_options(self) -> tuple[CSOption, ...]:
        """The case-state events allowed from :attr:`case_state`; none
        without one."""
        state = self.case_state
        if state is None:
            return ()
        return cs_options(self.participant, state, self.rm)

    @computed_field
    @property
    def em_options(self) -> tuple[EMOption, ...]:
        """The EM options its roles allow it to make from the case's EM
        state (:data:`~vultron.core.states.em.EM_TRIGGER_ROLES`)."""
        return em_options(
            self.participant, self.cvd_roles, self.case.em, self.case.pxa
        )

    @computed_field
    @property
    def defense_options(self) -> tuple[DefenseOption, ...]:
        """The publications of a mitigation or a detection its roles allow
        it to make, each until the case has published it
        (:func:`~vultron.measure.standing.options.defense_options`)."""
        return defense_options(
            self.participant,
            self.cvd_roles,
            self.case.mitigation,
            self.case.detection,
        )

    @property
    def cvd_roles(self) -> tuple[CVDRole, ...]:
        """Its :attr:`roles` that name a :class:`CVDRole`."""
        return cvd_roles_named(self.roles)

    @property
    def case_state_prefix(self) -> tuple[CSEvent, ...]:
        """Its case-state history so far, which a :class:`CSOption` extends;
        empty without a sequence."""
        return () if self.sequence is None else self.sequence


class DesideratumChange(BaseModel):
    """One vendor's change in one desideratum's expected outcome.

    Fields:
        vendor: The vendor the desideratum is scored for.
        other_vendor: The second vendor of the two-vendor desideratum
            ``V_i ≺ F_j``; ``None`` for every other desideratum.
        notation: The desideratum as the Measuring CVD pages print it.
        change: The expected outcome after the option minus before it
            (:func:`~vultron.measure.baselines.outcome_change`): positive
            when the option makes the desideratum likelier to be met than
            leaving the case to chance, and ``0`` when the option takes the
            desideratum's scope out of reach.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    vendor: NonEmptyString
    other_vendor: NonEmptyString | None = None
    notation: NonEmptyString
    change: Fraction


class ScoredOption(BaseModel):
    """One allowed option, with each vendor's change in expected outcome.

    Fields:
        option: The option, naming the participant who can make it.
        changes: Each vendor's change in each desideratum's expected
            outcome if the option came next, for an option that changes state
            and names a step of the case's joint model.
        unscored: Why an option that changes state carries no number: the case
            has no vendor, the option moves no vendor's state, or its change
            rests on an event the source cannot observe (CRD-02-005).

    An option that keeps every state, as a second embargo proposal while one is
    open does, is :attr:`advice`: it carries neither a number nor a reason.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    option: StepOption
    changes: tuple[DesideratumChange, ...] | None = None
    unscored: NonEmptyString | None = None

    @computed_field
    @property
    def advice(self) -> bool:
        """Whether the option keeps every state, so it is advice with no
        number."""
        return self.option.source == self.option.destination

    @model_validator(mode="after")
    def _a_number_or_why_not(self) -> ScoredOption:
        if self.advice:
            if self.changes is not None or self.unscored is not None:
                raise ValueError("advice carries no number and no reason")
        elif (self.changes is None) == (self.unscored is None):
            raise ValueError(
                "an option that changes state carries its changes or the"
                " reason it has none"
            )
        return self


#: A CVD action, serialized by its member name.
ActionName = Annotated[Actions, BY_NAME]


class ActionAdvice(BaseModel):
    """One CVD action a participant's case state makes possible.

    The action changes no state, so it is advice with no number: no vendor's
    expected outcome is scored for it.  It is a possibility, never a duty
    (:mod:`~vultron.core.states.cs_actions`).

    Fields:
        participant: The participant whose case state matches the rule.
        action: The action rule's action, such as ``MONITOR_FOR_ATTACKS``.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    action: ActionName


def action_advice(standing: ParticipantStanding) -> tuple[ActionAdvice, ...]:
    """The CVD actions *standing*'s case state makes possible.

    Empty for a participant with no case state: the action rules read a
    compound case state, which only a vendor's sequence has (CEH-05-001).
    """
    state = standing.case_state
    if state is None:
        return ()
    return tuple(
        ActionAdvice(participant=standing.participant, action=action)
        for action in cs_actions(state)
    )


class StandingGap(BaseModel):
    """What keeps a ledger from yielding a standing record (CEH-02-006).

    At least one field is set; each names one kind of hole.

    Fields:
        missing_log_indices: Indices no copy of the ledger supplied.
        conflicting_log_indices: Indices at which the copies disagree.
        unusable_rows: Rows naming the case that could not be placed; any
            may be an entry the ledger lacks.
        unreadable_entries: Entries, or records in one, the history could
            not read, so a state they record may be missing.
        register_problem: Why the embargo register the ledger records holds
            no EM state: it breaks a register invariant.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    missing_log_indices: list[int] = Field(default_factory=list)
    conflicting_log_indices: list[int] = Field(default_factory=list)
    unusable_rows: list[UnusableRow] = Field(default_factory=list)
    unreadable_entries: list[UnreadableEntry] = Field(default_factory=list)
    register_problem: NonEmptyString | None = None

    @model_validator(mode="after")
    def _names_a_hole(self) -> StandingGap:
        if not any(getattr(self, name) for name in type(self).model_fields):
            raise ValueError("a standing gap must name at least one hole")
        return self

    @classmethod
    def of(
        cls, history: CaseEventHistory, register_problem: str | None = None
    ) -> StandingGap | None:
        """The holes in *history*, and *register_problem*; ``None`` with
        none."""
        holes = {
            "missing_log_indices": history.missing_log_indices,
            "conflicting_log_indices": history.conflicting_log_indices,
            "unusable_rows": history.unusable_rows,
            "unreadable_entries": history.unreadable_entries,
            "register_problem": register_problem,
        }
        return cls.model_validate(holes) if any(holes.values()) else None


class StandingRecord(BaseModel):
    """Where one case stands at its ledger's last entry (ADR-0190, level 1).

    Fields:
        case_id: The case.
        end_confirmed: Whether the entries prove nothing follows the last
            one.  ``False`` means the case may have moved on since; the
            record is where it stood at the last entry the input holds.
        gap: The holes that keep the ledger from a reading, or ``None``.
        case: The case's own standing; ``None`` exactly when *gap* is set.
        participants: Each participant's standing, in the order the ledger
            first records each; empty when *gap* is set.
        options: Every participant's allowed options, in participant order,
            each with each vendor's change in expected outcome; empty when
            *gap* is set.
        vendors: The vendors of the case's joint model, notified or not, in
            the order it numbers them from 1: those with a case-state
            sequence in vendor-awareness order, then those not yet notified
            (:func:`~vultron.measure.standing.vendor_numbers`).
        path_preferences: The case's path-preference counts, for every
            participant and for the case (ADR-0182); ``None`` exactly
            when *gap* is set.

    :attr:`action_advice` lists the CVD actions each participant's case
    state makes possible, read from :attr:`participants`.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: NonEmptyString
    end_confirmed: bool
    gap: StandingGap | None = None
    case: CaseStanding | None = None
    participants: list[ParticipantStanding] = Field(default_factory=list)
    options: list[ScoredOption] = Field(default_factory=list)
    vendors: list[NonEmptyString] = Field(default_factory=list)
    path_preferences: PathPreferences | None = None

    @model_validator(mode="after")
    def _a_reading_or_its_gap(self) -> StandingRecord:
        problems: list[str] = []
        if self.gap is not None and (
            self.case
            or self.participants
            or self.options
            or self.vendors
            or self.path_preferences
        ):
            problems.append("a record with a gap holds no reading")
        if self.gap is None and (
            self.case is None or self.path_preferences is None
        ):
            problems.append(
                "a record with no gap holds the case's standing and its"
                " path preferences"
            )
        names = [p.participant for p in self.participants]
        if len(set(names)) != len(names):
            problems.append("a participant is listed more than once")
        if len(set(self.vendors)) != len(self.vendors):
            problems.append("a vendor is listed more than once")
        problems.extend(
            f"vendor {v} is not a participant"
            for v in self.vendors
            if v not in names
        )
        problems.extend(
            f"{p.participant} stands in another case state than the case's"
            for p in self.participants
            if p.case != self.case
        )
        if problems:
            raise ValueError("; ".join(problems))
        return self

    @computed_field
    @property
    def action_advice(self) -> tuple[ActionAdvice, ...]:
        """Each participant's possible CVD actions, in participant order,
        each advice with no number; empty when *gap* is set."""
        return tuple(
            advice
            for standing in self.participants
            for advice in action_advice(standing)
        )

    def for_participant(self, participant: str) -> ParticipantStanding | None:
        """The standing of *participant*, or ``None`` when it has none."""
        for standing in self.participants:
            if standing.participant == participant:
                return standing
        return None
