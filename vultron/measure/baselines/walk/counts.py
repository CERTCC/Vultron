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

"""The expected totals of counts that a walk adds up step by step."""

from collections.abc import Callable, Hashable
from fractions import Fraction

from vultron.measure.baselines.walk.model import ChanceModel, Step
from vultron.measure.baselines.walk.query import OrderingQuery
from vultron.measure.baselines.walk.solver import _Absorption, _Node


class ExpectedCounts[S: Hashable, E: Hashable]:
    """The expected totals of some counts, added up step by step to the walk's end.

    *counts* scores one step: how much the step adds to each count, such as
    one embargo Invite answered.  The value from a state is the expected
    total each count adds from there until the walk ends, exact under the
    indifference walk.  A step's score depends on the step alone, so the
    expected rest of a walk depends on its state alone, and :meth:`at` takes
    a state, not a :class:`WalkPrefix`: what a prefix has already counted is
    the caller's to add.

    Values are solved on first lookup and kept, as :class:`ChanceValues`
    keeps them.
    """

    def __init__(
        self,
        model: ChanceModel[S, E],
        counts: Callable[[Step[S, E]], tuple[int, ...]],
        width: int,
    ) -> None:
        if width < 1:
            raise ValueError(
                f"expected counts need one count or more, not {width}"
            )
        self._model = model
        no_orderings: OrderingQuery[E] = OrderingQuery(())

        self._absorption = _Absorption(
            model,
            no_orderings,
            lambda _seen, _met: (0,) * width,
            step_values=counts,
        )

    @property
    def model(self) -> ChanceModel[S, E]:
        """The model the counts are solved over."""
        return self._model

    def at(self, state: S) -> tuple[Fraction, ...]:
        """The expected total of each count from *state* to the walk's end.

        Raises:
            WalkNeverEndsError: the walk from *state* can circulate forever.
            ValueError: the step scorer gave a score whose width is not the
                width the counts were made with.
        """
        return self._absorption.value(_Node(state, frozenset(), frozenset()))


def expected_counts[S: Hashable, E: Hashable](
    model: ChanceModel[S, E],
    counts: Callable[[Step[S, E]], tuple[int, ...]],
    width: int,
) -> tuple[Fraction, ...]:
    """The expected total of each count over a whole walk on *model*.

    Raises:
        WalkNeverEndsError: the model lets the walk circulate forever.
        ValueError: *counts* gave a score whose width is not *width*.
    """
    return ExpectedCounts(model, counts, width).at(model.initial)
