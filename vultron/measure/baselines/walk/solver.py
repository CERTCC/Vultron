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

"""The exact solution of the walk, as an absorbing Markov chain.

The walk augments each state with what a query must remember, splits the
augmented graph into strongly connected components, and solves them sink
first: an acyclic component is one average of already-solved values, and a
cycle is a small linear system solved with :class:`fractions.Fraction`.
Everything here is private to the walk package.
"""

from collections.abc import Callable, Hashable, Sequence
from fractions import Fraction
from typing import NamedTuple

from vultron.measure.baselines.walk.model import ChanceModel, Step, WalkPrefix
from vultron.measure.baselines.walk.query import Ordering, OrderingQuery


class WalkNeverEndsError(ValueError):
    """A set of states the walk can enter but never leave holds no end state.

    The walk's probability mass would circulate forever, so no frequency is
    defined; the model's rules are missing an exit.
    """


class _Node[S: Hashable, E: Hashable](NamedTuple):
    """A model state, with the watched events seen and the orderings broken so far.

    An ordering ``a ≺ b`` is broken once ``b`` occurs while ``a`` has not
    (ADR-0227), and stays broken; every ordering not broken at an end is met.
    ``broken`` indexes the query's tracked orderings
    (:attr:`~.OrderingQuery.tracked`), its scope's included.
    """

    state: S
    seen: frozenset[E]
    broken: frozenset[int]


def _advance[E: Hashable](
    query: OrderingQuery[E],
    seen: frozenset[E],
    broken: frozenset[int],
    emitted: frozenset[E],
) -> tuple[frozenset[E], frozenset[int]]:
    """The remembered events and broken orderings after a step emitting *emitted*."""
    watched_now = emitted & query.watched
    if not watched_now - seen:
        return seen, broken
    newly_broken = {
        index
        for index, ordering in enumerate(query.tracked)
        if ordering.broken_by(seen, watched_now)
    }
    return seen | watched_now, broken | newly_broken


def _strongly_connected[N: Hashable](
    start: N, successors: Callable[[N], list[N]]
) -> list[list[N]]:
    """Tarjan's components of the graph reachable from *start*, sinks first.

    Iterative, so a long chain of states cannot exhaust the recursion limit.
    """
    index: dict[N, int] = {}
    low: dict[N, int] = {}
    on_stack: set[N] = set()
    stack: list[N] = []
    components: list[list[N]] = []
    counter = 0
    work: list[tuple[N, int]] = [(start, 0)]
    children: dict[N, list[N]] = {}
    while work:
        node, child_index = work.pop()
        if child_index == 0:
            index[node] = low[node] = counter
            counter += 1
            stack.append(node)
            on_stack.add(node)
            children[node] = successors(node)
        kids = children[node]
        if child_index < len(kids):
            work.append((node, child_index + 1))
            child = kids[child_index]
            if child not in index:
                work.append((child, 0))
            elif child in on_stack:
                low[node] = min(low[node], index[child])
            continue
        if low[node] == index[node]:
            component: list[N] = []
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.append(member)
                if member == node:
                    break
            components.append(component)
        if work:
            parent = work[-1][0]
            low[parent] = min(low[parent], low[node])
    return components


def _reachable[N: Hashable](
    start: N, successors: Callable[[N], list[N]]
) -> frozenset[N]:
    """Every node reachable from *start*, *start* included."""
    seen = {start}
    pending = [start]
    while pending:
        for child in successors(pending.pop()):
            if child not in seen:
                seen.add(child)
                pending.append(child)
    return frozenset(seen)


def _solve(
    matrix: list[list[Fraction]], rhs: list[list[Fraction]]
) -> list[list[Fraction]]:
    """Solve ``matrix · x = rhs`` exactly by Gauss–Jordan elimination.

    Raises:
        WalkNeverEndsError: the matrix is singular, which for ``I − P`` on a
            component means the walk cannot leave it.
    """
    size = len(matrix)
    rows = [matrix[i][:] + rhs[i][:] for i in range(size)]
    for col in range(size):
        pivot = next((r for r in range(col, size) if rows[r][col] != 0), None)
        if pivot is None:
            raise WalkNeverEndsError(
                "the walk can enter a set of states it never leaves"
            )
        rows[col], rows[pivot] = rows[pivot], rows[col]
        lead = rows[col][col]
        rows[col] = [value / lead for value in rows[col]]
        for r in range(size):
            factor = rows[r][col]
            if r != col and factor != 0:
                rows[r] = [
                    a - factor * b
                    for a, b in zip(rows[r], rows[col], strict=True)
                ]
    return [row[size:] for row in rows]


class _AugmentedWalk[S: Hashable, E: Hashable]:
    """The model's states, each paired with what *query* must remember of the walk so far."""

    def __init__(
        self, model: ChanceModel[S, E], query: OrderingQuery[E]
    ) -> None:
        self._model = model
        self._query = query
        self._successors: dict[_Node[S, E], list[_Node[S, E]]] = {}
        self.start: _Node[S, E] = _Node(
            model.initial, frozenset(), frozenset()
        )

    def met(self, node: _Node[S, E]) -> frozenset[int]:
        """The tracked orderings not broken at *node*: at an end, those met."""
        tracked = frozenset(range(len(self._query.tracked)))
        return tracked - node.broken

    def node(self, prefix: WalkPrefix[S, E]) -> _Node[S, E]:
        """The augmented node a walk is at after *prefix*."""
        seen: frozenset[E] = frozenset()
        broken: frozenset[int] = frozenset()
        for emitted in prefix.history:
            seen, broken = _advance(self._query, seen, broken, emitted)
        return _Node(prefix.state, seen, broken)

    def successors(self, node: _Node[S, E]) -> list[_Node[S, E]]:
        known = self._successors.get(node)
        if known is not None:
            return known
        found: list[_Node[S, E]] = []
        for step in self._model.steps(node.state):
            seen, broken = _advance(
                self._query, node.seen, node.broken, step.events
            )
            found.append(_Node(step.state, seen, broken))
        self._successors[node] = found
        return found


def _decisions[E: Hashable](
    orderings: Sequence[Ordering[E]],
    decided: frozenset[int],
    armed: frozenset[int],
    emitted: frozenset[E],
) -> tuple[list[tuple[int, bool]], frozenset[int]]:
    """The orderings a step emitting *emitted* decides, each with whether it
    is met, and the orderings armed after it.

    An undecided ordering is decided by the first step that emits an event
    of it (:meth:`~.Ordering.decided_by`), and nothing later changes it.
    The one exception is an :attr:`~.Ordering.if_before_occurs` ordering
    whose ``after`` comes first: that step decides nothing, but arms it, and
    its left side later breaks it.  *armed* holds those, and a decided
    ordering leaves it.
    """
    found: list[tuple[int, bool]] = []
    now_armed = set(armed)
    for index, ordering in enumerate(orderings):
        if index in decided:
            continue
        met = ordering.decided_by(emitted, index in armed)
        if met is not None:
            found.append((index, met))
            now_armed.discard(index)
        elif ordering.if_before_occurs and ordering.after in emitted:
            now_armed.add(index)
    return found, frozenset(now_armed)


class _OutcomeNode[S: Hashable, E: Hashable](NamedTuple):
    """A model state, with only what decides a query's outcome at an end.

    An ordering is decided once an event of its left side or its ``after``
    has occurred, and no later event changes it, so an undecided ordering
    has seen none of its events, unless it is armed (:func:`_decisions`).
    The node keeps the ``given`` events seen, the tracked orderings decided,
    armed and broken, and forgets every other event: two walks that differ
    only there end alike.
    """

    state: S
    given_seen: frozenset[E]
    decided: frozenset[int]
    broken: frozenset[int]
    armed: frozenset[int] = frozenset()


class _OutcomeWalk[S: Hashable, E: Hashable]:
    """The model's states, each paired with what decides *query*'s outcome.

    The same ends as :class:`_AugmentedWalk`, met and scoped alike, over far
    fewer nodes when the query holds many orderings, because a decided
    ordering's events are not remembered.  It tracks the scope's orderings
    too (:attr:`~.OrderingQuery.tracked`).
    """

    def __init__(
        self, model: ChanceModel[S, E], query: OrderingQuery[E]
    ) -> None:
        self._model = model
        self._query = query
        self._successors: dict[
            _OutcomeNode[S, E], list[_OutcomeNode[S, E]]
        ] = {}

    def node(self, prefix: WalkPrefix[S, E]) -> _OutcomeNode[S, E]:
        """The node a walk is at after *prefix*."""
        node = _OutcomeNode(
            prefix.state, frozenset(), frozenset(), frozenset()
        )
        for emitted in prefix.history:
            node = self._advance(node, prefix.state, emitted)
        return node

    def _advance(
        self, node: _OutcomeNode[S, E], state: S, emitted: frozenset[E]
    ) -> _OutcomeNode[S, E]:
        query = self._query
        found, armed = _decisions(
            query.tracked, node.decided, node.armed, emitted
        )
        return _OutcomeNode(
            state,
            node.given_seen | (emitted & query.given),
            node.decided | {index for index, _ in found},
            node.broken | {index for index, met in found if not met},
            armed,
        )

    def met(self, node: _OutcomeNode[S, E]) -> frozenset[int]:
        """The tracked orderings not broken at *node*: at an end, those met."""
        return frozenset(range(len(self._query.tracked))) - node.broken

    def successors(self, node: _OutcomeNode[S, E]) -> list[_OutcomeNode[S, E]]:
        known = self._successors.get(node)
        if known is not None:
            return known
        found = [
            self._advance(node, step.state, step.events)
            for step in self._model.steps(node.state)
        ]
        self._successors[node] = found
        return found


class _Absorption[S: Hashable, E: Hashable]:
    """Expected values of the walk from any node, each exact, solved on demand.

    *terminal_values* scores an ended walk from its remembered events and met
    orderings.  *step_values*, when given, scores each step the walk takes,
    and the walk adds those scores up on its way to the end.  A node's value
    is the probability-weighted sum, over every way the walk can go on from
    it, of the step scores it adds and the score of the end it reaches.
    """

    def __init__(
        self,
        model: ChanceModel[S, E],
        query: OrderingQuery[E],
        terminal_values: Callable[
            [frozenset[E], frozenset[int]], tuple[int, ...]
        ],
        step_values: Callable[[Step[S, E]], tuple[int, ...]] | None = None,
    ) -> None:
        self.walk = _AugmentedWalk(model, query)
        self._model = model
        self._terminal_values = terminal_values
        self._step_values = step_values
        self._width = len(terminal_values(frozenset(), frozenset()))
        self._value: dict[_Node[S, E], tuple[Fraction, ...]] = {}

    def _mean_step_value(self, node: _Node[S, E]) -> tuple[Fraction, ...]:
        """The expected score of the next step from *node*; zero with no scorer."""
        if self._step_values is None:
            return (Fraction(0),) * self._width
        steps = self._model.steps(node.state)
        share = Fraction(1, len(steps))
        scores = [self._step_values(step) for step in steps]
        for step, score in zip(steps, scores, strict=True):
            if len(score) != self._width:
                raise ValueError(
                    f"the step scorer gave {len(score)} counts for"
                    f" {step.event}, not {self._width}"
                )
        return tuple(
            share * sum(score[k] for score in scores)
            for k in range(self._width)
        )

    def value(self, node: _Node[S, E]) -> tuple[Fraction, ...]:
        """The expected values of the walk from *node*: the step scores it
        adds on its way, plus the score of the end it reaches."""
        known = self._value.get(node)
        if known is None:
            self._solve_from(node)
            known = self._value[node]
        return known

    def _solve_from(self, start: _Node[S, E]) -> None:
        """Solve every node reachable from *start* that is not solved yet.

        A solved node is a sink to the component search: every node it
        reaches is solved too, so no unsolved node shares its component.
        """
        value = self._value
        successors = self.walk.successors

        def unsolved_successors(node: _Node[S, E]) -> list[_Node[S, E]]:
            return [] if node in value else successors(node)

        for component in _strongly_connected(start, unsolved_successors):
            first = component[0]
            if first in value:
                continue
            if len(component) > 1 or first in successors(first):
                self._solve_cycle(component)
            else:
                self._solve_acyclic(first)

    def _solve_acyclic(self, node: _Node[S, E]) -> None:
        """One average of already-solved values, or an ended walk's own score."""
        nexts = self.walk.successors(node)
        if not nexts:
            met = self.walk.met(node)
            self._value[node] = tuple(
                Fraction(v) for v in self._terminal_values(node.seen, met)
            )
            return
        share = Fraction(1, len(nexts))
        reward = self._mean_step_value(node)
        self._value[node] = tuple(
            reward[k]
            + share * sum((self._value[n][k] for n in nexts), Fraction(0))
            for k in range(self._width)
        )

    def _solve_cycle(self, component: list[_Node[S, E]]) -> None:
        """A small linear system over the component, the rest already solved."""
        value, width = self._value, self._width
        order = {node: i for i, node in enumerate(component)}
        matrix = [[Fraction(0)] * len(component) for _ in component]
        rhs = [[Fraction(0)] * width for _ in component]
        for node, row in order.items():
            nexts = self.walk.successors(node)
            matrix[row][row] += 1
            share = Fraction(1, len(nexts))
            rhs[row] = list(self._mean_step_value(node))
            for n in nexts:
                if n in order:
                    matrix[row][order[n]] -= share
                else:
                    for k in range(width):
                        rhs[row][k] += share * value[n][k]
        for node, solved in zip(component, _solve(matrix, rhs), strict=True):
            value[node] = tuple(solved)
