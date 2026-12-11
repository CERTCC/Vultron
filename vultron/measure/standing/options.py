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
"""The options the state machines allow from where a case stands (ADR-0190).

An option is allowed when its own machine's table holds it and the state it
reaches breaks none of the composite invariants that join the machines.
Every RM, CS, EM and PEC rule is read from :mod:`vultron.core.states`,
never restated here:

* **RM** options follow the RM transition table
  (:func:`~vultron.core.states.rm.is_valid_rm_transition`), and the reached
  report-management state must agree with the participant's fix path
  (:func:`~vultron.core.states.composite_state_invariants\
.composite_state_violations`, CSB-18-001).
* **CS** options are one case-state event each, from the compound state
  (:func:`~vultron.core.states.cs_invariants.next_cs_states`, CSB-17), and
  the reached fix path must agree with the report-management state the same
  way.  A public-state option is allowed beside an embargo in force: it ends
  the embargo, it is not refused by it.
* **EM** options follow the one EM table
  (:data:`~vultron.core.states.em.EM_TRANSITIONS`, EMB-18-006), each listed
  for every participant whose roles may make it
  (:func:`~vultron.core.states.em.may_make_em_move`), except a
  option to an embargo in force while the public state rules one out, and a
  proposal of an embargo that could then never start
  (:func:`~vultron.core.states.composite_state_invariants\
.violation_pxa_em_move`, CSB-18-002 to CSB-18-004), the rule the joint
  model's EM steps read too.
* **PEC** options are a participant's answer to its own embargo Invite,
  ``pec.agree`` or ``pec.decline``, listed only for a consent row that is
  ``INVITED`` (:func:`answer_options`, CM-18-003, SHD-03-026).
* **Defense** options publish a mitigation or a detection
  (:class:`~vultron.measure.standing.defense.DefenseTrigger`, ADR-0228),
  listed for each participant that holds the coordinator's controller of
  case advice until that fact is published, as
  :mod:`vultron.measure.standing.defense` reads them.  Neither needs nor
  causes public awareness (CEH-12-009).

Each option is typed by its machine and refuses, at construction, a step its
machine's table does not hold.  An option is named by its machine and its
trigger in that machine (``rm.validate``, ``cs.fix_is_ready``,
``em.propose``, ``defense.publish_mitigation``), never by the wire activity
that would carry it.  An RM or CS option names the participant whose state it
moves, an EM option the participant who can make it, as the EM trigger roles
table says (:data:`~vultron.core.states.em.EM_TRIGGER_ROLES`), and a defense
option a participant with a coordinator's role.  A :class:`CSOption` names
the case-state event it appends, so a measure can score the history the option
would extend (:meth:`CSOption.extend`).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated

from pydantic import BaseModel, ConfigDict, computed_field, model_validator

from vultron.core.states.composite_state_invariants import (
    composite_state_violations,
    violation_pxa_em_move,
)
from vultron.core.states.cs import (
    CS,
    CS_d,
    CS_pxa,
    CS_vf,
    D_Trigger,
    PXA_Trigger,
    VF_Trigger,
)
from vultron.core.states.cs_invariants import (
    CS_EVENT_TO_PXA_TRIGGER,
    CSEvent,
    cs_dimensions,
    cs_transition_event,
    is_valid_cs_transition,
    next_cs_states,
    replay_cs_history,
)
from vultron.core.states.em import (
    EM,
    EM_TRANSITIONS,
    EM_TRIGGER_ROLES,
    EM_Trigger,
    is_em_transition,
    may_make_em_move,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
    consent_after,
    consent_trigger_is_legal,
)
from vultron.core.states.rm import (
    RM,
    RM_Trigger,
    is_valid_rm_transition,
    rm_transition_trigger,
)
from vultron.enums.roles import CVDRole
from vultron.measure.history import BY_NAME
from vultron.measure.standing.defense import DefenseOption
from vultron.primitives import NonEmptyString

#: A compound case state, serialized by its ``vfdpxa`` notation.
CSName = Annotated[CS, BY_NAME]

#: The trigger of each case-state event in its own dimension's machine.
CS_TRIGGERS: dict[CSEvent, VF_Trigger | D_Trigger | PXA_Trigger] = {
    CSEvent.V: VF_Trigger.V,
    CSEvent.F: VF_Trigger.F,
    CSEvent.D: D_Trigger.D,
    **CS_EVENT_TO_PXA_TRIGGER,
}


class RMOption(BaseModel):
    """One report-management option a participant can make from here.

    Fields:
        participant: The participant whose report management moves.
        source: Its report-management state now.
        destination: The state the option reaches.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    source: RM
    destination: RM

    @computed_field
    @property
    def trigger(self) -> RM_Trigger:
        """The RM trigger of the option."""
        return rm_transition_trigger(self.source, self.destination)

    @computed_field
    @property
    def name(self) -> str:
        """The option's name: ``rm.`` and its RM trigger."""
        return f"rm.{self.trigger}"

    @model_validator(mode="after")
    def _is_an_rm_transition(self) -> RMOption:
        if not is_valid_rm_transition(self.source, self.destination):
            raise ValueError(
                f"RM {self.source} -> {self.destination} is not an RM"
                " transition"
            )
        return self


class CSOption(BaseModel):
    """One case-state event a participant's case can take next.

    Fields:
        participant: The participant whose case state moves.
        event: The case-state event the option appends to the history.
        source: Its compound case state now.
        destination: The compound state the event reaches.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    event: CSEvent
    source: CSName
    destination: CSName

    @computed_field
    @property
    def trigger(self) -> VF_Trigger | D_Trigger | PXA_Trigger:
        """The event's trigger in its own dimension's machine."""
        return CS_TRIGGERS[self.event]

    @computed_field
    @property
    def name(self) -> str:
        """The option's name: ``cs.`` and its dimension trigger."""
        return f"cs.{self.trigger}"

    @model_validator(mode="after")
    def _is_the_events_cs_transition(self) -> CSOption:
        problems: list[str] = []
        if not is_valid_cs_transition(self.source, self.destination):
            problems.append(
                f"CS {self.source.name} -> {self.destination.name} is not a"
                " CS transition"
            )
        if cs_transition_event(self.source, self.destination) != self.event:
            problems.append(
                f"{self.source.name} -> {self.destination.name} is not the"
                f" event {self.event}"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def extend(self, prefix: Iterable[CSEvent | str]) -> tuple[CSEvent, ...]:
        """*prefix* with this option's event appended.

        Raises:
            ValueError: *prefix* does not replay to this option's source state,
                so the option is not one of its next events.
            VultronValidationError, VultronInvalidStateTransitionError:
                *prefix* is not a case-state history prefix.
        """
        events = tuple(CSEvent(event) for event in prefix)
        reached = replay_cs_history(events)
        if reached is not self.source:
            raise ValueError(
                f"{''.join(events)} reaches {reached.name}, not this option's"
                f" source {self.source.name}"
            )
        return (*events, self.event)


class EMOption(BaseModel):
    """One embargo-management option a participant can make for the case.

    Fields:
        participant: The participant who can make the option.
        trigger: The EM trigger of the register step.
        source: The case's EM state now.
        destination: The state the step reaches.  Where the table gives one
            trigger two destinations, which one a step reaches depends on
            the proposals left open (EMB-18-005); both are listed.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    trigger: EM_Trigger
    source: EM
    destination: EM

    @computed_field
    @property
    def role(self) -> CVDRole | None:
        """The case role that may make the option; ``None`` when any
        participant may (:data:`~vultron.core.states.em.EM_TRIGGER_ROLES`)."""
        return EM_TRIGGER_ROLES[self.trigger]

    @computed_field
    @property
    def name(self) -> str:
        """The option's name: ``em.`` and its EM trigger."""
        return f"em.{self.trigger}"

    @model_validator(mode="after")
    def _is_an_em_transition(self) -> EMOption:
        if not is_em_transition(self.trigger, self.source, self.destination):
            raise ValueError(
                f"EM {self.trigger}: {self.source} -> {self.destination} is"
                " not in the EM transition table"
            )
        return self


#: The consent triggers that are a participant's own answer to its Invite.
ANSWER_TRIGGERS: frozenset[PEC_Trigger] = frozenset(
    {PEC_Trigger.AGREE, PEC_Trigger.DECLINE}
)


class PECOption(BaseModel):
    """One participant's answer to its own embargo Invite (#6677).

    The answer sets only whether that participant is bound by the embargo
    (CM-18-001); the Case Owner's decision on the embargo is an EM option.

    Fields:
        participant: The participant whose consent row it answers.
        embargo_id: The embargo register entry the row is for.
        trigger: ``AGREE`` or ``DECLINE``.
        source: The row's state now.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    participant: NonEmptyString
    embargo_id: NonEmptyString
    trigger: PEC_Trigger
    source: EmbargoConsentState

    @computed_field
    @property
    def destination(self) -> EmbargoConsentState:
        """The row's state after the answer."""
        return consent_after(self.source, self.trigger)

    @computed_field
    @property
    def name(self) -> str:
        """The option's name: ``pec.`` and its PEC trigger."""
        return f"pec.{self.trigger}"

    @model_validator(mode="after")
    def _is_an_answer_the_row_takes(self) -> PECOption:
        problems: list[str] = []
        if self.trigger not in ANSWER_TRIGGERS:
            problems.append(
                f"{self.trigger} is no answer to an Invite: an answer agrees"
                " or declines"
            )
        elif not consent_trigger_is_legal(self.source, self.trigger):
            problems.append(
                f"a {self.source} row takes no {self.trigger} (CM-18-003)"
            )
        if problems:
            raise ValueError("; ".join(problems))
        return self


type StepOption = RMOption | CSOption | EMOption | DefenseOption
"""An RM, CS, EM or defense option: one the joint model takes as a step
(:func:`~vultron.measure.standing.joint.joint_step`)."""

type AllowedOption = StepOption | PECOption
"""Any option a participant has: an RM, CS, EM, defense or PEC option."""


def answer_options(
    participant: str, embargo_id: str, row: EmbargoConsentState
) -> tuple[PECOption, ...]:
    """*participant*'s answers to its Invite to *embargo_id*: agree, then
    decline; none unless its row is ``INVITED``.

    Only an Invite asks for an answer: a row the case has not asked about,
    or one already answered, has none listed (CM-18-001), although
    CM-18-003 lets a declined or timed-out row still agree.
    """
    if row is not EmbargoConsentState.INVITED:
        return ()
    return tuple(
        PECOption(
            participant=participant,
            embargo_id=embargo_id,
            trigger=trigger,
            source=row,
        )
        for trigger in (PEC_Trigger.AGREE, PEC_Trigger.DECLINE)
    )


def rm_options(
    participant: str, rm: RM, vf: CS_vf | None, d: CS_d | None
) -> tuple[RMOption, ...]:
    """*participant*'s report-management options allowed from *rm*, in RM order.

    *vf* and *d* are the participant's fix path, or ``None`` when it has no
    case state, which asserts nothing (``composite_state_violations``).
    """
    return tuple(
        RMOption(participant=participant, source=rm, destination=dest)
        for dest in RM
        if is_valid_rm_transition(rm, dest)
        and not composite_state_violations(dest, vf, d)
    )


def cs_options(participant: str, state: CS, rm: RM) -> tuple[CSOption, ...]:
    """*participant*'s case-state events allowed from *state*, in event
    order."""
    found = []
    for dest in next_cs_states(state):
        vf, d, _ = cs_dimensions(dest)
        event = cs_transition_event(state, dest)
        if event is not None and not composite_state_violations(rm, vf, d):
            found.append(
                CSOption(
                    participant=participant,
                    event=event,
                    source=state,
                    destination=dest,
                )
            )
    order = list(CSEvent)
    return tuple(sorted(found, key=lambda option: order.index(option.event)))


def em_options(
    participant: str, roles: Iterable[CVDRole], em: EM, pxa: CS_pxa
) -> tuple[EMOption, ...]:
    """The EM options *participant*, holding *roles*, may make from *em*
    beside the public state *pxa*.

    In table order, then by destination as :class:`EM` orders them.
    """
    held = set(roles)
    order = list(EM)
    return tuple(
        EMOption(
            participant=participant,
            trigger=trigger,
            source=source,
            destination=dest,
        )
        for trigger, steps in EM_TRANSITIONS.items()
        if may_make_em_move(trigger, held)
        for source, dest in sorted(steps, key=lambda s: order.index(s[1]))
        if source is em and violation_pxa_em_move(pxa, trigger, dest) is None
    )
