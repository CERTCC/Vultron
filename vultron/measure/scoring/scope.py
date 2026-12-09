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

"""Each vendor's scope, scored on its one-vendor walk (ADR-0182, ADR-0200, ADR-0234).

A scope is one vendor (ADR-0200): there is no case-wide scope.  Every
desideratum of the scope, the twelve original ones included, takes its
chance from the one-vendor model (ADR-0234), and is scored for every
vendor, on that vendor's one-vendor walk, in one of two parts (ADR-0200):

* **The end part**: the desiderata of every theme but Embargo.
* **The embargo part**: the desiderata of the Embargo theme, ``E`` and
  ``Ex_own`` before ``P``, ``X`` and ``A``, and ``F_i ≺ Ex_own``.

Two desiderata of the catalog are in neither part.  ``F_i ≺ P`` asks the
same query as the twelve's ``F ≺ P``, which the end part counts, and
``V_i ≺ F_j`` is contested (ADR-0200, #6502).

A part counts each group of equivalent desiderata once
(:func:`scope_parts`, through
:func:`~vultron.measure.baselines.scope_desiderata`): an embargo
starts, and ends on its own terms,
only before all of ``P``, ``X`` and ``A``, so ``E ≺ P``, ``E ≺ X`` and
``E ≺ A`` are one desideratum, and so are the three ``Ex_own`` ones
(``judging_against_chance.md`` § "Equivalence and implication").

A desideratum the record has settled is met or not; one it has not is met
with the probability the walk gives it from where the case stands, the way
ADR-0182 scores an incomplete case through its completions.  The case's
record is the walk's history
(:class:`~vultron.measure.baselines.WalkPrefix`), and the chance comes from
the desideratum's solved table
(:meth:`~vultron.measure.baselines.ChanceValues.reading`).  Each term adds
its weight ``1 - f_d`` times its expected outcome
(:func:`~vultron.measure.baselines.expected_outcome`), in which a scope the
case never enters counts as met: a report that never reaches Valid does not
lose the desiderata scoped to Valid reports, because not taking a path that
needs a desideratum is not failing it.  The best and worst count it the same
way, at each end the walk can still reach.

Every walk reads one vendor and the case's events, never another vendor's:
the vendors' events are never combined into one sequence (CEH-05-006).
"""

from collections.abc import Iterable, Sequence
from fractions import Fraction
from functools import cache
from typing import NamedTuple

from vultron.measure.baselines import (
    Desideratum,
    Event,
    JointModel,
    ModelName,
    OrderingQuery,
    Theme,
    WalkPrefix,
    case_model,
    reachable_ends,
    scope_desiderata,
)
from vultron.measure.baselines.desiderata import joint_values, weight
from vultron.measure.baselines.values import CasePrefix
from vultron.measure.scoring.model import (
    ScopeScore,
    TermScore,
    UnscoredScope,
    WalkScore,
)
from vultron.measure.scoring.record import CaseRecord, NotAJointStateError


class ScopeDesiderata(NamedTuple):
    """The desiderata of a vendor's scope, by part, in catalog order."""

    end: tuple[Desideratum, ...]
    """The desiderata of every theme but Embargo, scored in the end part."""
    embargo: tuple[Desideratum, ...]
    """The desiderata of the Embargo theme, ``F_i ≺ Ex_own`` included."""


@cache
def scope_parts() -> ScopeDesiderata:
    """The desiderata a vendor's one-vendor walk scores, by part, each group
    of equivalent ones once.

    Read from :func:`~vultron.measure.baselines.scope_desiderata`, the one
    list case advice and the case shadow tool read too, so the walk scores
    every desideratum of the scope.  The end part holds every theme but
    Embargo; the embargo part, Embargo.

    Raises:
        ValueError: A desideratum of the scope takes chance from a model
            other than the one-vendor one, so its walk cannot score it.
    """
    held = scope_desiderata()
    walked = [d.notation for d in held if d.model is not ModelName.ONE_VENDOR]
    if walked:
        raise ValueError(
            "a vendor's scope scores its desiderata on the one-vendor walk,"
            f" but {', '.join(walked)} takes chance from another model"
        )
    return ScopeDesiderata(
        end=tuple(d for d in held if d.theme is not Theme.EMBARGO),
        embargo=tuple(d for d in held if d.theme is Theme.EMBARGO),
    )


def _history(
    record: CaseRecord, events: Iterable[Event], vendor: str
) -> tuple[frozenset[Event], ...]:
    """*events* the record holds, as the walk's history: one entry per
    position, in order, so events of one ledger entry are simultaneous."""
    by_position: dict[int, set[Event]] = {}
    for event in events:
        position = record.position(event, (vendor,))
        if position is not None:
            by_position.setdefault(position, set()).add(event)
    return tuple(frozenset(by_position[p]) for p in sorted(by_position))


@cache
def _ends(
    model: JointModel, query: OrderingQuery[Event], prefix: CasePrefix
) -> frozenset[tuple[frozenset[Event], frozenset[int]]]:
    return reachable_ends(model, query, prefix)


def _joined(desiderata: Sequence[Desideratum]) -> OrderingQuery[Event]:
    """Every ordering and scoping event of *desiderata*, as one query."""
    return OrderingQuery(
        tuple(o for d in desiderata for o in d.query.orderings),
        frozenset().union(*(d.query.given for d in desiderata)),
    )


def walk_score(
    prefix: CasePrefix,
    desiderata: Sequence[Desideratum],
    vendors: tuple[str, ...],
) -> WalkScore:
    """Score *desiderata* on the one-vendor walk from *prefix*.

    Each term is the desideratum's weight and its expected outcome from
    *prefix*; the best and worst are the sums of the weights met at the
    ends the walk can still reach.  *vendors* names the vendor the terms
    are for.

    Raises:
        ValueError: *desiderata* is empty, so there is no term to score.
    """
    if not desiderata:
        raise ValueError("a walk score needs at least one desideratum")
    joined = _joined(desiderata)
    scored: list[TermScore] = []
    spans: list[tuple[Fraction, frozenset[Event], range]] = []
    start = 0
    for desideratum in desiderata:
        term_weight = weight(desideratum)
        reading = joint_values(
            ModelName.ONE_VENDOR, desideratum.query
        ).reading(prefix)
        scored.append(
            TermScore(
                notation=desideratum.notation,
                theme=desideratum.theme,
                vendors=vendors,
                weight=term_weight,
                met=reading.outcome,
                entered=reading.entered,
                settled=reading.settled,
            )
        )
        count = len(desideratum.query.orderings)
        spans.append(
            (
                term_weight,
                desideratum.query.given,
                range(start, start + count),
            )
        )
        start += count
    outcomes = [
        sum(
            (
                weight
                for weight, given, span in spans
                if not given <= seen or all(i in met for i in span)
            ),
            Fraction(0),
        )
        for seen, met in _ends(case_model(1), joined, prefix)
    ]
    return WalkScore(
        terms=tuple(scored), best=max(outcomes), worst=min(outcomes)
    )


def _walk(
    record: CaseRecord, vendor: str, desiderata: Sequence[Desideratum]
) -> WalkScore:
    """Score *desiderata* for *vendor* on its one-vendor walk from where the
    case stands.

    The case's record is the walk's history, so an ordering it already
    settles stays settled.

    Raises:
        NotAJointStateError: the case stands in no state of the model.
    """
    state = record.state((record.path(vendor),))
    watched = _joined(desiderata).watched
    prefix: CasePrefix = WalkPrefix(state, _history(record, watched, vendor))
    return walk_score(prefix, desiderata, (vendor,))


def vendor_scope(
    record: CaseRecord, vendor: str
) -> ScopeScore | UnscoredScope:
    """*vendor*'s scope, each part on the one-vendor walk from its state, or
    why the case cannot be walked from.

    Raises:
        KeyError: *record* did not read *vendor*.
    """
    record.path(vendor)
    desiderata = scope_parts()
    try:
        return ScopeScore(
            end=_walk(record, vendor, desiderata.end),
            embargo=_walk(record, vendor, desiderata.embargo),
        )
    except NotAJointStateError as exc:
        return UnscoredScope(reason=str(exc))
