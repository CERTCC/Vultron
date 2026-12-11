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

"""The best and the worst a walk can still end with, over weighted queries.

A score adds the weight of each query its history meets, and counts a query
whose ``given`` events never all occur as met (ADR-0182).  The best and the
worst score over the ends a walk can still reach are a longest and a shortest
path, so :func:`outcome_bounds` finds them without listing the ends.

An ordering is decided at the first step that emits an event of its left
side or its ``after``, and nothing later changes it (ADR-0227).  So a query
of one ordering and no ``given`` adds its weight at the step that decides it
met, and the walk need not remember it after that.  Only a query that holds
a ``given`` or more than one ordering is judged at the end, from the
orderings of it the walk broke and the ``given`` events it saw; so is one
whose scope holds orderings (:attr:`~.query.OrderingQuery.given_orderings`),
which the walk tracks beside its own.  A step that
decides an ordering is never part of a cycle, so a cycle adds nothing, and
each strongly connected component is solved once, sinks first.
"""

from collections.abc import Hashable, Sequence
from fractions import Fraction
from typing import NamedTuple

from vultron.measure.baselines.walk.model import ChanceModel, WalkPrefix
from vultron.measure.baselines.walk.query import OrderingQuery
from vultron.measure.baselines.walk.solver import (
    WalkNeverEndsError,
    _decisions,
    _strongly_connected,
)


class WeightedQuery[E: Hashable](NamedTuple):
    """One term of a score: a query, and the weight it adds once met."""

    weight: Fraction
    query: OrderingQuery[E]


class Bounds(NamedTuple):
    """The best and the worst score of the ends a walk can still reach."""

    best: Fraction
    worst: Fraction


class _Node[S: Hashable, E: Hashable](NamedTuple):
    """A state, the orderings decided, the ``given`` events seen, the
    orderings broken of the terms judged at the end, and the orderings
    armed (:func:`~.solver._decisions`)."""

    state: S
    decided: frozenset[int]
    given_seen: frozenset[E]
    broken: frozenset[int]
    armed: frozenset[int] = frozenset()


class _Term[E: Hashable](NamedTuple):
    weight: Fraction
    given: frozenset[E]
    orderings: range
    scope: range
    at_end: bool


class _BoundsWalk[S: Hashable, E: Hashable]:
    """The model's states, paired with what the terms' outcome still needs."""

    def __init__(
        self,
        model: ChanceModel[S, E],
        terms: Sequence[WeightedQuery[E]],
    ) -> None:
        self._model = model
        self._orderings = [o for t in terms for o in t.query.tracked]
        self._given: frozenset[E] = frozenset().union(
            *(t.query.given for t in terms)
        )
        self._terms: list[_Term[E]] = []
        self._term_of: dict[int, int] = {}
        start = 0
        for number, term in enumerate(terms):
            query = term.query
            count = len(query.orderings)
            span = range(start, start + count)
            scope = range(span.stop, span.stop + len(query.given_orderings))
            at_end = bool(query.given or query.given_orderings) or count != 1
            self._terms.append(
                _Term(term.weight, query.given, span, scope, at_end)
            )
            for index in range(span.start, scope.stop):
                self._term_of[index] = number
            start = scope.stop
        self._successors: dict[
            _Node[S, E], list[tuple[Fraction, _Node[S, E]]]
        ] = {}

    def advance(
        self, node: _Node[S, E], state: S, emitted: frozenset[E]
    ) -> tuple[Fraction, _Node[S, E]]:
        """The node after a step emitting *emitted* into *state*, and the
        weight of the terms that step decides met."""
        found, armed = _decisions(
            self._orderings, node.decided, node.armed, emitted
        )
        broken = set(node.broken)
        reward = Fraction(0)
        for index, met in found:
            term = self._terms[self._term_of[index]]
            if term.at_end:
                if not met:
                    broken.add(index)
            elif met:
                reward += term.weight
        node = _Node(
            state,
            node.decided | {index for index, _ in found},
            node.given_seen | (emitted & self._given),
            frozenset(broken),
            armed,
        )
        return reward, node

    def start(self, prefix: WalkPrefix[S, E]) -> tuple[Fraction, _Node[S, E]]:
        """The node a walk is at after *prefix*, and what its history has
        already added."""
        node: _Node[S, E] = _Node(
            prefix.state, frozenset(), frozenset(), frozenset()
        )
        banked = Fraction(0)
        for emitted in prefix.history:
            reward, node = self.advance(node, prefix.state, emitted)
            banked += reward
        return banked, node

    def successors(
        self, node: _Node[S, E]
    ) -> list[tuple[Fraction, _Node[S, E]]]:
        known = self._successors.get(node)
        if known is None:
            known = self._successors[node] = [
                self.advance(node, step.state, step.events)
                for step in self._model.steps(node.state)
            ]
        return known

    def at_end(self, node: _Node[S, E]) -> Fraction:
        """What an ended walk at *node* adds: each undecided term of one
        ordering is met, and each term judged at the end counts unless its
        scope was entered and it broke an ordering."""
        total = Fraction(0)
        for term in self._terms:
            if term.at_end:
                entered = term.given <= node.given_seen and not (
                    node.broken & set(term.scope)
                )
                if not entered or not node.broken & set(term.orderings):
                    total += term.weight
            elif term.orderings.start not in node.decided:
                total += term.weight
        return total


def _component_bounds[S: Hashable, E: Hashable](
    walk: _BoundsWalk[S, E],
    component: Sequence[_Node[S, E]],
    best: dict[_Node[S, E], Fraction],
    worst: dict[_Node[S, E], Fraction],
) -> tuple[Fraction, Fraction]:
    """The best and worst of one component, every node it leads to solved.

    Every node of a component reaches every other at no gain, since a step
    that decides an ordering never returns, so the component's bounds are
    those of its best and worst way out, or of an end inside it.

    Raises:
        WalkNeverEndsError: the component has no way out and no end.
    """
    members = set(component)
    exits: list[tuple[Fraction, Fraction]] = []
    for node in component:
        nexts = walk.successors(node)
        if not nexts:
            end = walk.at_end(node)
            exits.append((end, end))
        for reward, after in nexts:
            if after not in members:
                exits.append((reward + best[after], reward + worst[after]))
    if not exits:
        raise WalkNeverEndsError(
            "the walk can enter a set of states it never leaves"
        )
    return max(e[0] for e in exits), min(e[1] for e in exits)


def outcome_bounds[S: Hashable, E: Hashable](
    model: ChanceModel[S, E],
    terms: Sequence[WeightedQuery[E]],
    prefix: WalkPrefix[S, E] | None = None,
) -> Bounds:
    """The best and the worst sum of *terms*' weights met at the ends the
    walk can reach from *prefix*, or from the model's start.

    A term counts when its history meets every ordering of its query, or
    when its ``given`` events do not all occur.  The same bounds as summing
    over every end of :func:`~.chance.reachable_ends`, over far fewer
    states when there are many terms.

    Raises:
        WalkNeverEndsError: the walk can circulate forever.
    """
    walk = _BoundsWalk(model, terms)
    banked, start = walk.start(
        WalkPrefix(model.initial) if prefix is None else prefix
    )
    best: dict[_Node[S, E], Fraction] = {}
    worst: dict[_Node[S, E], Fraction] = {}

    def nexts(node: _Node[S, E]) -> list[_Node[S, E]]:
        return [n for _, n in walk.successors(node)]

    for component in _strongly_connected(start, nexts):
        high, low = _component_bounds(walk, component, best, worst)
        for node in component:
            best[node], worst[node] = high, low
    return Bounds(banked + best[start], banked + worst[start])
