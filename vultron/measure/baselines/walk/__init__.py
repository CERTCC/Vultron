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

"""The indifference walk, solved exactly as an absorbing Markov chain (ADR-0182).

A :class:`ChanceModel` names a start state and, for each state, the steps
allowed next.  The walk takes each allowed step with equal probability (the
principle of indifference, ``random_walk.md``) and ends in a state with no
step.  A model may hold cycles — an embargo revision proposed and rejected, a
report deferred and accepted again — so a history can be arbitrarily long, and
no enumeration of histories is possible in general.

:func:`frequency` therefore never samples and never enumerates.  It augments
each state with what an :class:`OrderingQuery` needs to remember (which
watched events have occurred, and which orderings have been broken), splits the
augmented graph into strongly connected components, and solves them sink
first: an acyclic component is one average of already-solved values, and a
cycle is a small linear system solved with :class:`fractions.Fraction`.  The
result is the exact chance frequency, not an estimate.

:class:`ChanceValues` keeps that solution for any point a walk can reach, not
only the start: given a :class:`WalkPrefix` (the state a walk is in and the
events of each step that brought it there), it gives the query's exact value
from there, and a step's expected change is the value after the step minus the
value before it.  The table fills on demand and keeps every value it solves,
so repeated lookups cost a dictionary read.

:class:`ExpectedCounts` solves the same chain for a different quantity: the
expected total of counts that the walk adds up step by step, such as embargo
Invites answered.  That is the chance value of a path preference, which is a
count, not an ordering (``vultron.measure.baselines.consent``).

An ordering ``a ≺ b`` reads as ``¬(b ≺ a)`` (ADR-0227): it is broken only
when ``b`` first occurs at a step at which ``a`` has not yet occurred, and is
met otherwise, so a tie, ``a`` without ``b``, and neither all meet it.  Two
events emitted by the same step (public awareness and the embargo exit it
forces) are simultaneous, so a tie breaks neither order.  A left side may be
a :class:`FirstOf` group, which orders its first member.  An event counts at
its first occurrence; a later recurrence (a report accepted again after a
deferral) changes nothing.

The submodules group the walk by concern: :mod:`.model` (the model and a walk
partway), :mod:`.query` (orderings), :mod:`.solver` (the private solution),
:mod:`.chance` (an ordering's chance), :mod:`.bounds` (the best and worst
score a walk can still end with), :mod:`.counts` (expected counts) and
:mod:`.size` (what a model holds).  Import the public names from this package.
"""

from vultron.measure.baselines.walk.bounds import (
    Bounds,
    WeightedQuery,
    outcome_bounds,
)
from vultron.measure.baselines.walk.chance import (
    ChanceReading,
    ChanceValues,
    conditional_value,
    difference,
    expected_outcome,
    frequency,
    implies,
    join_queries,
    left_scope,
    ordering,
    reachable_ends,
    reachable_outcomes,
    settled_by_history,
)
from vultron.measure.baselines.walk.counts import (
    ExpectedCounts,
    expected_counts,
)
from vultron.measure.baselines.walk.model import (
    ChanceModel,
    Step,
    StepRef,
    WalkPrefix,
    find_step,
    replay,
    take_step,
)
from vultron.measure.baselines.walk.query import (
    FirstOf,
    Ordering,
    OrderingQuery,
)
from vultron.measure.baselines.walk.size import (
    ModelSize,
    model_size,
    reachable_states,
)
from vultron.measure.baselines.walk.solver import WalkNeverEndsError

__all__ = [
    "Bounds",
    "WeightedQuery",
    "outcome_bounds",
    "ChanceModel",
    "ChanceReading",
    "ChanceValues",
    "ExpectedCounts",
    "FirstOf",
    "ModelSize",
    "Ordering",
    "OrderingQuery",
    "Step",
    "StepRef",
    "WalkNeverEndsError",
    "WalkPrefix",
    "conditional_value",
    "difference",
    "expected_counts",
    "expected_outcome",
    "find_step",
    "frequency",
    "implies",
    "join_queries",
    "left_scope",
    "model_size",
    "ordering",
    "reachable_ends",
    "reachable_outcomes",
    "reachable_states",
    "replay",
    "settled_by_history",
    "take_step",
]
