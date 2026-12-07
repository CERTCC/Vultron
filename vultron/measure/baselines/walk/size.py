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

"""What a model holds, and what solving it costs."""

from collections.abc import Callable, Hashable
from typing import NamedTuple

from vultron.measure.baselines.walk.model import ChanceModel
from vultron.measure.baselines.walk.solver import (
    _reachable,
    _strongly_connected,
)


def reachable_states[S: Hashable, E: Hashable](
    model: ChanceModel[S, E],
) -> frozenset[S]:
    """Every state a walk on *model* can reach, its start included."""
    return _reachable(model.initial, _next_states(model))


def _next_states[S: Hashable, E: Hashable](
    model: ChanceModel[S, E],
) -> Callable[[S], list[S]]:
    return lambda state: [step.state for step in model.steps(state)]


class ModelSize(NamedTuple):
    """What solving a model costs: its states, its steps, its largest cycle.

    Fields:
        states: The states a walk can reach.
        steps: The allowed steps out of those states.
        largest_cycle: The most states in one strongly connected component
            of the model's states; ``1`` when the model has no cycle.  An
            expected count (:mod:`.counts`) solves one linear system of this
            size at most.  An ordering query solves over states paired with
            what it remembers, so its systems can be larger.
    """

    states: int
    steps: int
    largest_cycle: int


def model_size[S: Hashable, E: Hashable](
    model: ChanceModel[S, E],
) -> ModelSize:
    """The size of *model*, as the walk sees it (:class:`ModelSize`)."""
    states = reachable_states(model)
    components = _strongly_connected(model.initial, _next_states(model))
    return ModelSize(
        states=len(states),
        steps=sum(len(model.steps(state)) for state in states),
        largest_cycle=max(len(c) for c in components),
    )
