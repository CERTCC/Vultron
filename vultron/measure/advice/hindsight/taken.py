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

"""Which option open before an entry the entry took (#6672).

:func:`taken_option` compares the states the case reached just before and
just after an entry with each option the standing record before it allows,
machine by machine.  The
first machine the entry changed decides, in this order: the public state, a
fix path, the embargo, report management, the defensive facts
(:func:`first_changed`).  An
embargo option is the one whose trigger the embargo register step names, read
through the register's own mapping (:func:`register_trigger`, ADR-0130).  A
published defense is the option whose facts are exactly the defensive facts
the entry records (:meth:`~vultron.measure.standing.DefenseOption.facts`,
ADR-0228).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from enum import IntEnum

from vultron.core.models.embargo_register import em_triggers_of
from vultron.core.states.cs_invariants import (
    CS_EVENT_TO_PXA_TRIGGER,
    CSEvent,
    cs_dimensions,
)
from vultron.core.states.em import EM, EM_Trigger
from vultron.core.states.embargo_register import (
    EmbargoRegisterStatus,
    RegisterTrigger,
    register_trigger_between,
)
from vultron.errors import VultronInvalidStateTransitionError
from vultron.measure.baselines import EventKind
from vultron.measure.history import ReachedParticipant, ReachedState
from vultron.measure.standing import (
    AllowedOption,
    CSOption,
    DefenseOption,
    EMOption,
    PECOption,
    RMOption,
    ScoredOption,
)

#: The case-state events that move the case's public state.
PUBLIC_EVENTS: frozenset[CSEvent] = frozenset(CS_EVENT_TO_PXA_TRIGGER)


def _owner(state: ReachedState, participant: str) -> ReachedParticipant:
    return state.for_participant(participant) or ReachedParticipant(
        participant=participant
    )


def reached_em(state: ReachedState) -> EM | None:
    """The EM state *state*'s embargo register gives, or ``None`` when the
    register is broken and gives none."""
    try:
        return state.em()
    except VultronInvalidStateTransitionError:
        return None


def register_trigger(
    before: Mapping[str, EmbargoRegisterStatus],
    after: Mapping[str, EmbargoRegisterStatus],
) -> EM_Trigger | None:
    """The EM trigger of the register step from *before* to *after*, read
    through the register's own mapping (:func:`em_triggers_of`, ADR-0130).

    ``None`` when the register did not change, or when its change is no one
    EM trigger's step.
    """
    triggers: list[RegisterTrigger] = []
    for embargo, status in after.items():
        was = before.get(embargo)
        if was is status:
            continue
        try:
            triggers.append(register_trigger_between(was, status))
        except VultronInvalidStateTransitionError:
            return None
    if not triggers:
        return None
    em_triggers = em_triggers_of(triggers)
    return em_triggers.pop() if len(em_triggers) == 1 else None


def _pxa_made(
    option: CSOption, before: ReachedState, after: ReachedState
) -> bool:
    _, _, source = cs_dimensions(option.source)
    _, _, destination = cs_dimensions(option.destination)
    return (
        source != destination
        and before.pxa is source
        and after.pxa is destination
    )


def _fix_path_made(
    option: CSOption, before: ReachedState, after: ReachedState
) -> bool:
    vf, d, _ = cs_dimensions(option.source)
    to_vf, to_d, _ = cs_dimensions(option.destination)
    was, now = (_owner(state, option.participant) for state in (before, after))
    return (vf, d) != (to_vf, to_d) and (
        (was.vf, was.d, now.vf, now.d) == (vf, d, to_vf, to_d)
    )


def _em_made(
    option: EMOption, before: ReachedState, after: ReachedState
) -> bool:
    was, now = reached_em(before), reached_em(after)
    trigger = register_trigger(before.embargo_register, after.embargo_register)
    if trigger is None:
        return False
    return (option.source, option.destination, option.trigger) == (
        was,
        now,
        trigger,
    )


def _rm_made(
    option: RMOption, before: ReachedState, after: ReachedState
) -> bool:
    was, now = (_owner(state, option.participant) for state in (before, after))
    return (was.rm, now.rm) == (option.source, option.destination)


def owns_state(option: AllowedOption) -> bool:
    """Whether *option* moves the state of the participant it names: an RM
    option, a case-state event on that participant's fix path, or its answer
    to its own embargo Invite.  A public-state option moves the case's state,
    and an EM option or a published defense names only a participant who may
    make it."""
    return isinstance(option, RMOption | PECOption) or (
        isinstance(option, CSOption) and option.event not in PUBLIC_EVENTS
    )


class Machine(IntEnum):
    """The machines whose change decides an entry's mark, in the order they
    decide it."""

    PUBLIC = 0
    FIX_PATH = 1
    EMBARGO = 2
    REPORT = 3
    DEFENSE = 4
    """The facts a published defense causes: a mitigation or a detection
    made available or published (ADR-0228,
    :data:`~vultron.measure.standing.DEFENSE_OPTION_FACTS`).  A fix
    published is no option's fact, so it is not read here, and an entry
    that records only it changes nothing graded."""
    CONSENT = 5
    """A participant's embargo consent: an entry that changes only this is
    graded by the recorded answer, never by :func:`first_changed`."""


def machine_of(option: AllowedOption) -> Machine:
    """The machine *option* changes."""
    if isinstance(option, CSOption):
        return (
            Machine.PUBLIC
            if option.event in PUBLIC_EVENTS
            else Machine.FIX_PATH
        )
    if isinstance(option, EMOption):
        return Machine.EMBARGO
    if isinstance(option, PECOption):
        return Machine.CONSENT
    if isinstance(option, DefenseOption):
        return Machine.DEFENSE
    return Machine.REPORT


def first_changed(
    before: ReachedState,
    after: ReachedState,
    defenses: frozenset[EventKind] = frozenset(),
) -> Machine | None:
    """The first machine, in deciding order, whose state the entry from
    *before* to *after* changed; ``None`` when it changed none the option
    advice weighs.

    *defenses* are the defensive facts the entry records
    (:func:`~.grade.recorded_defense_facts`): the history records each
    only once, so a later publication of the same kind records none and
    changes nothing."""
    pairs = [
        (_owner(before, now.participant), now) for now in after.participants
    ]
    if before.pxa is not after.pxa:
        return Machine.PUBLIC
    if any((was.vf, was.d) != (now.vf, now.d) for was, now in pairs):
        return Machine.FIX_PATH
    if before.embargo_register != after.embargo_register:
        return Machine.EMBARGO
    if any(was.rm is not now.rm for was, now in pairs):
        return Machine.REPORT
    if defenses:
        return Machine.DEFENSE
    return None


def _made(
    option: AllowedOption,
    before: ReachedState,
    after: ReachedState,
    defenses: frozenset[EventKind],
) -> bool:
    """Whether the entry from *before* to *after*, recording the defensive
    facts *defenses*, made *option*.  A consent answer changes no state
    these read, so none made it; a published defense is made when the entry
    records exactly its facts, so an entry that publishes two defenses at
    once, or makes one available only, made none."""
    if isinstance(option, PECOption):
        return False
    if isinstance(option, DefenseOption):
        return option.facts == defenses
    if isinstance(option, CSOption):
        if machine_of(option) is Machine.PUBLIC:
            return _pxa_made(option, before, after)
        return _fix_path_made(option, before, after)
    if isinstance(option, EMOption):
        return _em_made(option, before, after)
    return _rm_made(option, before, after)


def taken_option(
    options: Iterable[ScoredOption],
    before: ReachedState,
    after: ReachedState,
    actor: str | None,
    ungraded: Callable[[ScoredOption], str | None],
    *,
    own_only: bool = False,
    defenses: frozenset[EventKind] = frozenset(),
) -> ScoredOption | None:
    """The option of *options* that the entry from *before* to *after* made.

    The first machine the entry changed, in deciding order, decides
    (:func:`first_changed`): only an option of that machine is the step, so a
    change no option makes is never passed over for a later machine's.
    Among the options that make it, one that *ungraded* gives no reason for
    comes first, then the acting *actor*'s own: a public-state or embargo
    change is the same joint step whichever participant's option it is, but
    a participant that moves no vendor's state has no step for it.

    With *own_only*, only *actor*'s own options are candidates, so the step
    is never named by another participant's option.  *defenses* are the
    defensive facts the entry records (:func:`first_changed`).

    Returns:
        The option, or ``None`` when no option of *options* makes the change
        the entry made in that machine.
    """
    machine = first_changed(before, after, defenses)
    made = [
        m
        for m in options
        if machine_of(m.option) is machine
        and _made(m.option, before, after, defenses)
        and (not own_only or m.option.participant == actor)
    ]
    if not made:
        return None
    return min(
        made,
        key=lambda m: (
            ungraded(m) is not None,
            m.option.participant != actor,
        ),
    )


__all__ = [
    "PUBLIC_EVENTS",
    "Machine",
    "first_changed",
    "machine_of",
    "owns_state",
    "reached_em",
    "register_trigger",
    "taken_option",
]
