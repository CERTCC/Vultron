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

"""The model the walk runs over, and a walk partway through it.

A :class:`ChanceModel` names a start state and, for each state, the steps
allowed next.  :class:`WalkPrefix` is a walk partway: the state it is in and
what each step so far emitted.
"""

from collections.abc import Hashable, Iterable
from typing import NamedTuple, Protocol

from vultron.errors import VultronInvalidStateTransitionError


class Step[S: Hashable, E: Hashable](NamedTuple):
    """One allowed step: the event it is, the events it also emits, the state it reaches.

    ``also`` holds the events a coupling rule makes occur in the same step,
    such as the threat-signal embargo exit that public awareness forces.
    """

    event: E
    state: S
    also: frozenset[E] = frozenset()

    @property
    def events(self) -> frozenset[E]:
        """Every event this step emits."""
        return self.also | {self.event}


class ChanceModel[S: Hashable, E: Hashable](Protocol):
    """A state graph the indifference walk runs over."""

    @property
    def initial(self) -> S:
        """The state every walk starts in."""
        ...

    def steps(self, state: S) -> tuple[Step[S, E], ...]:
        """The steps allowed from *state*, each to a distinct state.

        An empty tuple marks *state* as one in which the walk ends.  The walk
        asks once per augmented state, so a model whose steps are costly to
        work out memoizes them, as :class:`.JointModel` does.
        """
        ...


def find_step[S: Hashable, E: Hashable](
    model: ChanceModel[S, E], state: S, event: E
) -> Step[S, E]:
    """The one step *event* allowed from *state*.

    Raises:
        VultronInvalidStateTransitionError: the model allows no step *event*
            from *state*, or more than one (as when accepting one of several
            pending embargo proposals can start the embargo as ``ACTIVE`` or
            as ``REVISE``).
    """
    matches = [s for s in model.steps(state) if s.event == event]
    if len(matches) != 1:
        reason = "is not allowed" if not matches else "is ambiguous"
        raise VultronInvalidStateTransitionError(
            f"{event} {reason} from {state}"
        )
    return matches[0]


type StepRef[S: Hashable, E: Hashable] = E | Step[S, E]
"""A step named by its event, or given whole where the event alone is ambiguous."""


def take_step[S: Hashable, E: Hashable](
    model: ChanceModel[S, E], state: S, step_ref: StepRef[S, E]
) -> Step[S, E]:
    """The step *step_ref* names from *state*.

    A :class:`Step` is taken as given once the model allows it from *state*;
    an event is looked up with :func:`find_step`.  Pass the step itself where
    one event allows several, such as an embargo starting as ``ACTIVE`` or as
    ``REVISE``.

    Raises:
        VultronInvalidStateTransitionError: the model allows no such step
            from *state*, or *step_ref* is an event that names more than one.
    """
    if isinstance(step_ref, Step):
        if step_ref not in model.steps(state):
            raise VultronInvalidStateTransitionError(
                f"{step_ref.event} to {step_ref.state} is not allowed from {state}"
            )
        return step_ref
    return find_step(model, state, step_ref)


class WalkPrefix[S: Hashable, E: Hashable](NamedTuple):
    """A walk partway: the state it is in, and what each step taken so far emitted.

    ``history`` holds, in order, the events of each step from the model's
    start to ``state``.  A desideratum's value depends on it as well as on the
    state, because an ordering already met or broken stays so: two walks in
    the same state can have different values.  Events one step emitted are
    one entry, because they are simultaneous.
    """

    state: S
    history: tuple[frozenset[E], ...] = ()

    def then(self, step: Step[S, E]) -> WalkPrefix[S, E]:
        """This prefix extended by *step*."""
        return WalkPrefix(step.state, (*self.history, step.events))


def replay[S: Hashable, E: Hashable](
    model: ChanceModel[S, E], step_refs: Iterable[StepRef[S, E]]
) -> WalkPrefix[S, E]:
    """The prefix reached from the model's start by the steps *step_refs* name, in order.

    Each step is an event, or the :class:`Step` itself where the event alone
    is ambiguous (:func:`take_step`).

    Raises:
        VultronInvalidStateTransitionError: some step is not one allowed
            step from the state reached before it (:func:`take_step`).
    """
    prefix: WalkPrefix[S, E] = WalkPrefix(model.initial)
    for step_ref in step_refs:
        prefix = prefix.then(take_step(model, prefix.state, step_ref))
    return prefix
