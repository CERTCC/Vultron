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

"""The pairs in which one desideratum implies another, found by search.

:func:`implications` searches the one-vendor model for every pair of
desiderata in which one implies the other, rather than arguing it, and
:func:`count_once` drops each desideratum equivalent to one listed before
it.  Fixed witness walks refute most pairs before any search
(:func:`_refuted`); no baseline reads them.
"""

from collections.abc import Iterable
from fractions import Fraction
from functools import cache
from typing import NamedTuple

from vultron.measure.baselines.catalog import Desideratum, ModelName, Query
from vultron.measure.baselines.defenses import defenses_for
from vultron.measure.baselines.desiderata import (
    DEFENSIVE,
    EXTENDED,
    ORIGINAL,
    joint_model,
    solved_over,
)
from vultron.measure.baselines.events import Event
from vultron.measure.baselines.joint import ONE_VENDOR_MODEL
from vultron.measure.baselines.walk import frequency, implies, join_queries

NEAR_EQUAL_RATIO = Fraction(9, 10)
"""A pair is flagged when the stronger desideratum keeps this share of the weaker's chance.

When one desideratum implies another, the ratio of their baselines is the
chance that a history meeting the weaker also meets the stronger.  At or above
this share, the score's ``1 - f_d`` weights count nearly the same
histories, and so nearly the same skill, twice.
"""


@cache
def _frequency(model: ModelName, query: Query) -> Fraction:
    """*query*'s chance frequency in *model*, keeping only the number.

    :func:`implications` asks many scoped queries once each, from the start
    only, so their solved tables are not kept.
    """
    return frequency(solved_over(model, query), query)


_WITNESS_WALKS = 256
"""How many walks :func:`_witness_histories` takes to refute implications
cheaply before any is searched for."""

_WITNESS_STEPS = 200
"""The longest witness walk; one that runs longer is dropped."""


def _witness_choice(walk: int, depth: int, count: int) -> int:
    """Which of *count* steps witness walk *walk* takes at step *depth*.

    A fixed integer mix of the two numbers, so every run takes the same
    walks and no walk is drawn at random.
    """
    mixed = (walk * 0x9E3779B1 ^ (depth + 1) * 0x85EBCA77) & 0xFFFFFFFF
    mixed = (mixed ^ (mixed >> 15)) * 0x2C1B3C6D & 0xFFFFFFFF
    return (mixed >> 7) % count


@cache
def _witness_histories() -> tuple[tuple[frozenset[Event], ...], ...]:
    """Complete walks of the one-vendor model, each step's events in order.

    Each walk picks its steps by :func:`_witness_choice`.  A walk is a
    history the model can end in, so one that meets a query and breaks
    another proves the first does not imply the second, with no search
    (:func:`_implies`).  It never proves an implication, and no baseline
    reads it: a baseline is solved exactly.
    """
    found = []
    for walk in range(_WITNESS_WALKS):
        state, history = ONE_VENDOR_MODEL.initial, []
        while (steps := ONE_VENDOR_MODEL.steps(state)) and (
            len(history) < _WITNESS_STEPS
        ):
            step = steps[_witness_choice(walk, len(history), len(steps))]
            history.append(step.events)
            state = step.state
        if not ONE_VENDOR_MODEL.steps(state):
            found.append(tuple(history))
    return tuple(found)


class _Outcome(NamedTuple):
    """What decides a query on one witness walk: the ``given`` events it
    holds, whether it kept every scope ordering, and whether it met every
    ordering (ADR-0227)."""

    given_seen: frozenset[Event]
    scope_held: bool
    met: bool


def _outcome(query: Query, history: tuple[frozenset[Event], ...]) -> _Outcome:
    """*query*'s :class:`_Outcome` on *history*, its scope orderings read as
    the walk reads them (:attr:`~.OrderingQuery.tracked`)."""
    seen: frozenset[Event] = frozenset()
    broken: set[int] = set()
    for emitted in history:
        broken |= {
            i
            for i, o in enumerate(query.tracked)
            if o.broken_by(seen, emitted)
        }
        seen |= emitted
    return _Outcome(
        seen & query.given,
        not broken & query.scope_indices,
        not broken & query.every,
    )


@cache
def _witness_outcomes(query: Query) -> tuple[_Outcome, ...]:
    return tuple(_outcome(query, h) for h in _witness_histories())


def _refuted(stronger: Query, weaker: Query) -> bool:
    """Whether a witness walk meets *stronger* and breaks *weaker* in the
    pair's scope, which proves *stronger* does not imply *weaker*.

    The walk is in the pair's scope when it holds every ``given`` event of
    either and keeps every scope ordering of both.
    """
    given = stronger.given | weaker.given
    return any(
        strong.met
        and not weak.met
        and strong.scope_held
        and weak.scope_held
        and given <= strong.given_seen | weak.given_seen
        for strong, weak in zip(
            _witness_outcomes(stronger), _witness_outcomes(weaker), strict=True
        )
    )


def _implies(stronger: Query, weaker: Query) -> bool:
    """Whether *stronger* implies *weaker* in the one-vendor model.

    A witness walk that refutes it settles it at once (:func:`_refuted`);
    otherwise it is searched over the defenses either watches, which
    reaches the same ends, less the events neither watches.
    """
    if _refuted(stronger, weaker):
        return False
    model = joint_model(
        ModelName.ONE_VENDOR,
        defenses_for(stronger.watched | weaker.watched),
    )
    return implies(model, stronger, weaker)


def _in_one_vendor_model(desideratum: Desideratum) -> Query | None:
    """*desideratum* over the one-vendor model, or ``None`` if it relates two vendors."""
    if desideratum.model is ModelName.TWO_VENDOR:
        return None
    return desideratum.query


class Implication(NamedTuple):
    """*stronger* implies *weaker*: every history meeting the one meets the other.

    Both frequencies are taken in the one-vendor model among walks in the
    scope of both desiderata, every scoping event of either occurring and
    every scope ordering of either holding, so they compare: their
    ratio, :attr:`share`, is the chance that a history meeting the weaker also
    meets the stronger.  They differ from the desiderata's own baselines when
    the scopes or the models differ.
    """

    stronger: Desideratum
    weaker: Desideratum
    stronger_frequency: Fraction
    weaker_frequency: Fraction
    equivalent: bool

    @property
    def share(self) -> Fraction:
        return self.stronger_frequency / self.weaker_frequency

    @property
    def counts_twice(self) -> bool:
        """Whether the weaker adds almost nothing to the stronger (:data:`NEAR_EQUAL_RATIO`)."""
        return self.share >= NEAR_EQUAL_RATIO


def _scoped(query: Query, scope: Query) -> Query:
    """*query*, measured over the scope of *scope* too: its ``given`` events
    and its scope orderings."""
    return query._replace(
        given=query.given | scope.given,
        given_orderings=tuple(
            dict.fromkeys(query.given_orderings + scope.given_orderings)
        ),
    )


def _candidates() -> list[tuple[Desideratum, Query]]:
    """Every desideratum expressible over the one-vendor model, each query once.

    Two desiderata that ask the same query are one candidate, the first
    listed: ``F_i ≺ P`` stands for ``F ≺ P``, which restates it for vendor 1.
    """
    found: list[tuple[Desideratum, Query]] = []
    for desideratum in (*EXTENDED, *ORIGINAL, *DEFENSIVE):
        query = _in_one_vendor_model(desideratum)
        if query is not None and all(query != q for _, q in found):
            found.append((desideratum, query))
    return found


def _scoped_frequency(query: Query, scope: Query) -> Fraction:
    """*query*'s chance frequency in the one-vendor model, among walks in
    the scope of *scope* too."""
    return _frequency(ModelName.ONE_VENDOR, _scoped(query, scope))


def _pair(strong: Query, weak: Query) -> tuple[Fraction, Fraction] | None:
    """*strong*'s and *weak*'s frequencies in the pair's scope, when
    *strong* can imply *weak*; ``None`` when it cannot or the pair says
    nothing.

    The pair says nothing when *weak* always or never holds in the scope
    (:func:`implications`).  A query more likely than another cannot imply
    it, so only a pair whose stronger is at most as likely is searched for
    (:func:`_implies`).  These are frequencies the search would need anyway,
    and each is solved once.
    """
    scope = join_queries((strong, weak))
    weak_f = _scoped_frequency(weak, scope)
    if weak_f in (0, 1):
        return None
    strong_f = _scoped_frequency(strong, scope)
    if strong_f > weak_f or not _implies(strong, weak):
        return None
    return strong_f, weak_f


@cache
def implications() -> tuple[Implication, ...]:
    """Every pair in which one desideratum implies another.

    Every desideratum that can be stated over the one-vendor model may be
    either side of a pair.  A pair
    is left out when the weaker always holds within the pair's scope,
    because it then implies nothing about skill, or never holds there,
    because then neither does the stronger and no share is defined.  An
    equivalent pair is listed once, with the one listed first in
    :func:`_candidates` as the stronger.  The two-vendor desideratum has no
    partner in its model.

    One query that implies another and is as likely holds in the same
    histories, because every history the walk can end in has a chance
    above 0, so two equal frequencies mark the pair equivalent with no
    second search.
    """
    candidates = _candidates()
    order = {d: i for i, (d, _) in enumerate(candidates)}
    found: list[Implication] = []
    for strong, strong_query in candidates:
        for weak, weak_query in candidates:
            if weak is strong:
                continue
            pair = _pair(strong_query, weak_query)
            if pair is None:
                continue
            strong_f, weak_f = pair
            equivalent = strong_f == weak_f
            if equivalent and order[weak] < order[strong]:
                continue
            found.append(
                Implication(strong, weak, strong_f, weak_f, equivalent)
            )
    return tuple(found)


def _equivalent_desiderata(first: Desideratum, second: Desideratum) -> bool:
    """Whether *first* and *second* are equivalent over the one-vendor model;
    never when either relates two vendors."""
    one, other = _in_one_vendor_model(first), _in_one_vendor_model(second)
    if one is None or other is None:
        return False
    return _equivalent(one, other)


@cache
def _equivalent(first: Query, second: Query) -> bool:
    """Whether *first* and *second* hold in the same histories, as
    :func:`implications` marks a pair equivalent.

    Only a pair as likely as each other in their scope is searched for.
    """
    scope = join_queries((first, second))
    frequency = _scoped_frequency(first, scope)
    if frequency in (0, 1) or frequency != _scoped_frequency(second, scope):
        return False
    return _implies(first, second)


def count_once(desiderata: Iterable[Desideratum]) -> tuple[Desideratum, ...]:
    """*desiderata* less each one equivalent to one listed before it.

    Equivalent desiderata hold in exactly the same histories
    (:func:`implications`): an embargo starts, and ends on its own terms,
    only before all of ``P``, ``X`` and ``A``, so ``E ≺ P``, ``E ≺ X`` and
    ``E ≺ A`` are one desideratum, and so are the three ``Ex_own`` ones
    (``judging_against_chance.md`` § "Equivalence and
    implication").  A sum that adds each of them adds the same skill three
    times.  Two desiderata that ask the same query are equivalent too: the
    twelve's ``F ≺ P`` and ``F_i ≺ P`` order the same two events for the
    same vendor, and :func:`implications` takes them as one.  The
    first of each group, in the order given, is kept.
    """
    kept: list[Desideratum] = []
    for desideratum in desiderata:
        if all(
            k.query != desideratum.query
            and not _equivalent_desiderata(k, desideratum)
            for k in kept
        ):
            kept.append(desideratum)
    return tuple(kept)
