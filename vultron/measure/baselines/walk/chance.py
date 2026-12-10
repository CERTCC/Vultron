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

"""The chance that an ordering query holds, from the start or from any point."""

from collections.abc import Hashable, Iterable
from fractions import Fraction
from typing import NamedTuple

from vultron.measure.baselines.walk.model import (
    ChanceModel,
    StepRef,
    WalkPrefix,
    take_step,
)
from vultron.measure.baselines.walk.query import (
    FirstOf,
    Ordering,
    OrderingQuery,
)
from vultron.measure.baselines.walk.solver import (
    _Absorption,
    _advance,
    _AugmentedWalk,
    _OutcomeWalk,
    _reachable,
)


class ChanceReading(NamedTuple):
    """What one query's solved table says from one point of the walk.

    ``value`` is the conditional value: the chance every ordering holds,
    among the walks from there that meet every ``given`` event, and ``None``
    when none can.  ``entered`` is the chance the walk from there meets every
    ``given`` event, the query's scope: ``1`` when ``given`` is empty, and
    ``1`` or ``0`` once the history has settled it.  ``outcome`` is the
    expected outcome, in which a walk that never enters the scope counts as
    meeting the query (:func:`expected_outcome`).  ``settled`` is what the
    history to that point has already decided (:func:`_settled_by_history`):
    ``True`` once it meets every ordering, ``False`` once it breaks one, and
    ``None`` while it has decided neither, or once it has left a scope of
    orderings (:attr:`.OrderingQuery.given_orderings`).  Events cannot be
    undone, so a settled ordering stays settled at every point after it.
    """

    value: Fraction | None
    entered: Fraction
    outcome: Fraction
    settled: bool | None


def _settled_by_history[E: Hashable](
    query: OrderingQuery[E], seen: frozenset[E], broken: frozenset[int]
) -> bool | None:
    """What a history with *seen* watched events and *broken* orderings has
    already decided about *query*.

    ``None`` once it breaks a scope ordering
    (:attr:`.OrderingQuery.given_orderings`): the history has left the
    scope, so it neither meets nor breaks the query.  ``False`` once it
    breaks some ordering while every scope ordering's left side has
    occurred (``None`` while a later step may still leave the scope):
    the ordering's ``after`` came while no event of its left side had
    (ADR-0227), or, for an ordering
    scoped to histories holding its left side, the left side came after
    ``after`` (ADR-0229).  ``True`` once every ordering's left side, and
    every scope ordering's, has occurred, so none can break any more.
    ``None`` otherwise.  It reads the orderings as the walk does
    (:func:`.reachable_ends`), so it agrees with the score.
    """
    if broken & query.scope_indices:
        return None
    if broken:
        # Broken only once in scope: until every scope ordering's left side
        # has occurred, a later step may still take the history out of it.
        in_scope = all(o.firsts & seen for o in query.given_orderings)
        return False if in_scope else None
    if all(ordering.firsts & seen for ordering in query.tracked):
        return True
    return None


def settled_by_history[E: Hashable](
    query: OrderingQuery[E], history: Iterable[frozenset[E]]
) -> bool | None:
    """What *history*, the events of each step in order, has already
    decided about *query*: ``True`` met, ``False`` broken, ``None`` neither.

    The same reading as :attr:`ChanceReading.settled`, without solving any
    value, for a caller that needs only what the history settles.
    """
    return _settled_by_history(query, *_replay(query, history))


def left_scope[E: Hashable](
    query: OrderingQuery[E], history: Iterable[frozenset[E]]
) -> bool:
    """Whether *history* has broken one of *query*'s scope orderings
    (:attr:`.OrderingQuery.given_orderings`), so no later step can bring
    it into the scope."""
    broken = _replay(query, history)[1]
    return bool(broken & query.scope_indices)


def _replay[E: Hashable](
    query: OrderingQuery[E], history: Iterable[frozenset[E]]
) -> tuple[frozenset[E], frozenset[int]]:
    """The watched events seen and tracked orderings broken after *history*."""
    seen: frozenset[E] = frozenset()
    broken: frozenset[int] = frozenset()
    for emitted in history:
        seen, broken = _advance(query, seen, broken, emitted)
    return seen, broken


def expected_outcome(entered: Fraction, value: Fraction | None) -> Fraction:
    """``(1 − entered) · 1 + entered · value``: a scope never entered counts as met.

    A case is not marked down for not taking a path that would have put it
    in scope: a desideratum scoped to an embargo that ends on its own terms
    counts as met in a case whose embargo never does.  A ``None`` value
    means the scope is unreachable, so it reads as ``1``.
    """
    held = Fraction(1) if value is None else value
    return (1 - entered) + entered * held


def conditional_value(entered: Fraction, outcome: Fraction) -> Fraction | None:
    """The conditional value an *outcome* of :func:`expected_outcome` holds.

    The inverse of :func:`expected_outcome`: the chance the query holds
    among the walks that enter its scope, with the never-entered share
    ``1 − entered`` taken out of *outcome*; ``None`` when *entered* is ``0``.
    """
    if entered == 0:
        return None
    return 1 - (1 - outcome) / entered


class ChanceValues[S: Hashable, E: Hashable]:
    """The exact value of one query under the indifference walk, from any point.

    The value from a :class:`WalkPrefix` is the chance, from there, that
    every ordering of the query holds, among the walks from there that meet
    every ``given`` event: the query's :func:`frequency` with the walk started
    where the prefix stands.  From the model's start it equals
    :func:`frequency`.

    Values are solved on first lookup and kept, so one instance serves many
    lookups over one model and query cheaply.
    """

    def __init__(
        self, model: ChanceModel[S, E], query: OrderingQuery[E]
    ) -> None:
        self._model = model
        self._query = query

        def scores(seen: frozenset[E], met: frozenset[int]) -> tuple[int, int]:
            return int(query.held(seen, met)), int(query.entered(seen, met))

        self._absorption = _Absorption(model, query, scores)

    @property
    def model(self) -> ChanceModel[S, E]:
        """The model the values are solved over."""
        return self._model

    @property
    def query(self) -> OrderingQuery[E]:
        """The query the values are of."""
        return self._query

    def at(self, prefix: WalkPrefix[S, E]) -> Fraction | None:
        """The query's value from *prefix*, or ``None`` when no walk from there meets ``given``.

        At a state with no allowed step, this is the walk's own outcome:
        ``1`` or ``0``, or ``None`` when ``given`` was not met.

        Raises:
            WalkNeverEndsError: the walk from *prefix* can circulate forever.
        """
        return self.reading(prefix).value

    def reading(self, prefix: WalkPrefix[S, E]) -> ChanceReading:
        """The query's conditional value, scope chance and expected outcome.

        Each is taken from *prefix* (:class:`ChanceReading`).

        Raises:
            WalkNeverEndsError: the walk from *prefix* can circulate forever.
        """
        node = self._absorption.walk.node(prefix)
        held, entered = self._absorption.value(node)
        value = None if entered == 0 else held / entered
        return ChanceReading(
            value,
            entered,
            expected_outcome(entered, value),
            _settled_by_history(self._query, node.seen, node.broken),
        )

    def change(
        self, prefix: WalkPrefix[S, E], step_ref: StepRef[S, E]
    ) -> Fraction | None:
        """The expected change of the step *step_ref* names from *prefix*.

        The value after the step minus the value before it; positive when the
        step makes the query likelier to hold than leaving the case to chance.
        ``None`` when either value is undefined.  *step_ref* is an event, or the
        :class:`Step` itself where the event alone is ambiguous.

        Raises:
            VultronInvalidStateTransitionError: *step_ref* is not one allowed
                step from the prefix's state (:func:`take_step`).
            WalkNeverEndsError: the walk from either prefix can circulate
                forever.
        """
        after = self.at(
            prefix.then(take_step(self._model, prefix.state, step_ref))
        )
        before = self.at(prefix)
        return difference(after, before)


def difference(
    after: Fraction | None, before: Fraction | None
) -> Fraction | None:
    """``after - before``, or ``None`` when either value is undefined."""
    if after is None or before is None:
        return None
    return after - before


def frequency[S: Hashable, E: Hashable](
    model: ChanceModel[S, E], query: OrderingQuery[E]
) -> Fraction:
    """The exact chance frequency of *query* under the indifference walk on *model*.

    The probability that every ordering holds in the scope, divided by the
    probability that the walk enters the scope.

    Raises:
        WalkNeverEndsError: the model lets the walk circulate forever.
        ValueError: no walk on *model* meets ``given``, so the frequency is
            undefined.
    """
    value = ChanceValues(model, query).at(WalkPrefix(model.initial))
    if value is None:
        raise ValueError(
            f"no walk on the model meets every given event of {query!r}"
        )
    return value


def ordering[E: Hashable](
    before: E | FirstOf[E], after: E, given: Iterable[E] = ()
) -> OrderingQuery[E]:
    """The query for the single ordering ``before ≺ after`` (ADR-0227)."""
    return OrderingQuery((Ordering(before, after),), frozenset(given))


def reachable_ends[S: Hashable, E: Hashable](
    model: ChanceModel[S, E],
    query: OrderingQuery[E],
    prefix: WalkPrefix[S, E] | None = None,
) -> frozenset[tuple[frozenset[E], frozenset[int]]]:
    """What *query* remembers at each end the walk can still reach.

    Each member is one reachable end's watched events seen and indices into
    ``query.tracked`` met, the walk taken from *prefix*, or from the
    model's start when it is ``None``.  The scope is not applied: an end
    outside it is listed too (:meth:`.OrderingQuery.entered` tells), so a
    caller can tell a scope never entered from an ordering broken.  Every finite
    history of the walk has positive probability, so an end is reachable
    exactly when some history reaches it, and the search needs no
    probabilities.
    """
    walk = _AugmentedWalk(model, query)
    start = walk.start if prefix is None else walk.node(prefix)
    return frozenset(
        (node.seen, walk.met(node))
        for node in _reachable(start, walk.successors)
        if not walk.successors(node)
    )


def reachable_outcomes[S: Hashable, E: Hashable](
    model: ChanceModel[S, E],
    query: OrderingQuery[E],
    prefix: WalkPrefix[S, E] | None = None,
) -> frozenset[tuple[frozenset[E], frozenset[int]]]:
    """What decides *query* at each end the walk can still reach.

    As :func:`reachable_ends`, but each end names only the ``given`` events
    it saw, beside the tracked orderings it met (the scope's included,
    :attr:`.OrderingQuery.tracked`), so :meth:`.OrderingQuery.entered`
    reads it as it reads an end of :func:`reachable_ends`.  A query of
    many orderings has far fewer such outcomes than ends that each
    remember every watched event, so a caller that reads only the scope
    and the orderings met searches over far fewer states.
    """
    walk = _OutcomeWalk(model, query)
    start = (
        walk.node(WalkPrefix(model.initial))
        if prefix is None
        else walk.node(prefix)
    )
    return frozenset(
        (node.given_seen, walk.met(node))
        for node in _reachable(start, walk.successors)
        if not walk.successors(node)
    )


def implies[S: Hashable, E: Hashable](
    model: ChanceModel[S, E],
    stronger: OrderingQuery[E],
    weaker: OrderingQuery[E],
) -> bool:
    """Whether every walk on *model* that meets *stronger* also meets *weaker*.

    Both are judged among walks in the scope of both.  This is a search
    for one reachable end that meets *stronger* and fails *weaker*
    (:func:`reachable_outcomes`); it holds exactly when the chance frequency
    of *stronger* and of the two together are equal.
    """
    joined = join_queries((stronger, weaker))
    return not any(
        joined.entered(seen, met)
        and stronger.every <= met
        and not joined.every <= met
        for seen, met in reachable_outcomes(model, joined)
    )


def join_queries[E: Hashable](
    queries: Iterable[OrderingQuery[E]],
) -> OrderingQuery[E]:
    """Every ordering and every scope of *queries*, as one query.

    The orderings keep the order of *queries*, so the first query's are the
    first indices of the joined one, the second's follow, and so on; the
    scope orderings come after them all (:attr:`.OrderingQuery.tracked`).
    """
    listed = tuple(queries)
    return OrderingQuery(
        tuple(o for q in listed for o in q.orderings),
        frozenset().union(*(q.given for q in listed)),
        tuple(o for q in listed for o in q.given_orderings),
    )
