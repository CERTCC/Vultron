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

"""Which desiderata imply which, and the scope list that counts each once.

:func:`implications` finds every pair in which one desideratum implies
another, by search over the one-vendor model rather than by argument;
:func:`count_once` drops each desideratum equivalent to one before it; and
:func:`scope_desiderata` is the one list of the desiderata the measures
score.
"""

from collections.abc import Iterable
from fractions import Fraction
from functools import cache
from typing import NamedTuple

from vultron.measure.baselines.desiderata import (
    EXTENDED,
    NEAR_EQUAL_RATIO,
    ORIGINAL,
    V_I_BEFORE_F_J,
    Desideratum,
    ModelName,
    Query,
    fits_vendor,
    frequency_in,
)
from vultron.measure.baselines.joint import ONE_VENDOR_MODEL
from vultron.measure.baselines.walk import implies, join_queries


def _in_one_vendor_model(desideratum: Desideratum) -> Query | None:
    """*desideratum* over the one-vendor model, or ``None`` if it relates two vendors."""
    if desideratum.model is ModelName.TWO_VENDOR:
        return None
    return desideratum.query


class Implication(NamedTuple):
    """*stronger* implies *weaker*: every history meeting the one meets the other.

    Both frequencies are taken in the one-vendor model among walks in which
    every scoping event of either desideratum occurs, so they compare: their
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
    """*query*, measured over the scope of *scope* too."""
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
    for desideratum in (*EXTENDED, *ORIGINAL):
        query = _in_one_vendor_model(desideratum)
        if query is not None and all(query != q for _, q in found):
            found.append((desideratum, query))
    return found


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
    """
    candidates = _candidates()
    order = {d: i for i, (d, _) in enumerate(candidates)}
    found: list[Implication] = []
    for strong, strong_query in candidates:
        for weak, weak_query in candidates:
            if weak is strong or not implies(
                ONE_VENDOR_MODEL, strong_query, weak_query
            ):
                continue
            equivalent = implies(ONE_VENDOR_MODEL, weak_query, strong_query)
            if equivalent and order[weak] < order[strong]:
                continue
            scope = join_queries((strong_query, weak_query))
            weak_f = frequency_in(
                ModelName.ONE_VENDOR, _scoped(weak_query, scope)
            )
            if weak_f in (0, 1):
                continue
            strong_f = frequency_in(
                ModelName.ONE_VENDOR, _scoped(strong_query, scope)
            )
            found.append(
                Implication(strong, weak, strong_f, weak_f, equivalent)
            )
    return tuple(found)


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
    equivalent = {
        frozenset((i.stronger, i.weaker))
        for i in implications()
        if i.equivalent
    }
    kept: list[Desideratum] = []
    for desideratum in desiderata:
        if all(
            k.query != desideratum.query
            and frozenset((k, desideratum)) not in equivalent
            for k in kept
        ):
            kept.append(desideratum)
    return tuple(kept)


CONTESTED: frozenset[Desideratum] = frozenset({V_I_BEFORE_F_J})
"""The desiderata outside every vendor's scope, because they are contested.

``V_i ≺ F_j`` asks every vendor to be aware before another vendor's fix is
ready, and whether that is desirable is still open (#6502).
"""


@cache
def scope_desiderata(deployer: bool = False) -> tuple[Desideratum, ...]:
    """The desiderata of a vendor's scope, in catalog order, each group of
    equivalent ones once (ADR-0200).

    Every desideratum of every theme but the :data:`CONTESTED` ones, less
    each one equivalent to one before it (:func:`count_once`): ``E ≺ P``
    stands for the three ``E`` desiderata, ``Ex_own ≺ P`` for the three
    ``Ex_own`` ones, and the twelve's ``F ≺ P`` for ``F_i ≺ P``, the same
    ordering for each vendor.  *deployer* is whether the vendor also
    deploys: it keeps the desiderata that fit it
    (:func:`~vultron.measure.baselines.desiderata.fits_vendor`), so a
    deploying vendor's own completion goal holds its deployment.  This is
    the one list of the desiderata the
    measures score: case advice sums it, a vendor's case score scores it,
    and the case shadow tool's Desiderata table shows it, so a desideratum
    added to the catalog reaches all three at once.  Computed on first use:
    finding the equivalent pairs walks the model.
    """
    return count_once(
        d
        for d in (*ORIGINAL, *EXTENDED)
        if d not in CONTESTED and fits_vendor(d, deployer)
    )


def every_scope_desideratum() -> frozenset[Desideratum]:
    """Every desideratum of some vendor's scope, deploying or not."""
    return frozenset(scope_desiderata(False)) | frozenset(
        scope_desiderata(True)
    )
