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

"""The desiderata, each with the joint model it takes chance from, and their baselines.

Each ordering desideratum of the catalog on
``docs/topics/measuring_cvd/what_makes_a_case_go_well.md`` is one
:class:`Desideratum`: its ordering, :class:`Theme`, scoping events, the model
it takes chance from and the :class:`Origin` that first listed it.  Chance
comes from the current model for every desideratum, the 2021 twelve included
(ADR-0234, amending ADR-0182):

* a desideratum about one vendor, the case's shared events or the embargo
  uses the one-vendor joint model, so a desideratum that must hold for every
  vendor is scored per vendor against it;
* the one desideratum that relates two vendors uses the two-vendor model.

The six-event case-state model of the 2021 report gives no desideratum its
baseline; :mod:`~vultron.measure.baselines.report_2021` keeps the report's
baselines for the pages that show the report as written.

:func:`baseline` computes a desideratum's chance frequency exactly, and
:func:`implications` finds every pair in which one desideratum implies another,
by search over the model rather than by argument.
"""

from collections.abc import Hashable, Iterable, Mapping
from enum import StrEnum
from fractions import Fraction
from functools import cache
from types import MappingProxyType
from typing import NamedTuple, assert_never

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines.joint import (
    ONE_VENDOR_MODEL,
    TWO_VENDOR_MODEL,
    Event,
    EventKind,
    JointModel,
    JointState,
)
from vultron.measure.baselines.walk import (
    ChanceValues,
    Ordering,
    OrderingQuery,
    WalkPrefix,
    frequency,
    implies,
)

NEAR_EQUAL_RATIO = Fraction(9, 10)
"""A pair is flagged when the stronger desideratum keeps this share of the weaker's chance.

When one desideratum implies another, the ratio of their baselines is the
chance that a history meeting the weaker also meets the stronger.  At or above
this share, the score's ``1 - f_d`` weights count nearly the same
histories, and so nearly the same skill, twice.
"""


class ModelName(StrEnum):
    """The models a baseline is taken from."""

    ONE_VENDOR = "one vendor"
    TWO_VENDOR = "two vendors"


type Query = OrderingQuery[Event]
"""A query over the joint models' events; an original desideratum's names vendor 1."""


class Theme(StrEnum):
    """The protection a desideratum puts before an exposure (Epic #6989).

    Almost every desideratum orders a protection before one of the exposure
    events ``P``, ``X`` and ``A``; its theme is the protection that comes
    first.  The measures group desiderata by theme alone: the end and
    embargo parts of a score and the docs catalog read it, and no measure
    groups them by :class:`Origin`.  A vendor's scope is every theme, less
    the :data:`CONTESTED` desiderata, with equivalent desiderata counted
    once (:func:`scope_desiderata`).
    """

    #: A fix is ready or deployed before the exposure.
    DEFENSE = "Defense"
    #: A vendor knows of the vul, or has accepted its report, before the
    #: exposure.
    AWARENESS = "Awareness"
    #: The public learns of the vul before exploits and attacks.
    WARNING = "Warning"
    #: An embargo starts, or ends on its own terms, before the exposure.
    EMBARGO = "Embargo"
    #: A vendor handles its report: accepts it before its fix is ready,
    #: learns of the vul before another vendor's fix is ready, and closes it
    #: only once its work is done (ADR-0229).
    HANDLING = "Handling"


class Origin(StrEnum):
    """Where a desideratum was first listed.

    A record for the docs catalog only: no measure reads it, so a scope or a
    score never treats the 2021 twelve as a group (#6990), and every
    desideratum takes chance from the same model whatever its origin
    (ADR-0234).
    """

    #: The twelve of the 2021 report.
    REPORT_2021 = "2021 report"
    #: The desiderata the process models added, over the joint models.
    PROCESS_MODELS = "process models"


class Desideratum(NamedTuple):
    """One ordering desideratum and the model its baseline comes from.

    ``notation`` is the page's LaTeX, using its event macros; ``theme`` is
    the protection it puts first; ``scope`` says which cases or vendors the
    desideratum is measured over, empty when it is every case; ``origin``
    records where it was first listed, for the docs catalog alone.
    """

    notation: str
    theme: Theme
    model: ModelName
    query: Query
    origin: Origin
    scope: str = ""


def _vendor(kind: EventKind, number: int = 1) -> Event:
    return Event(kind, number)


def _case(kind: EventKind) -> Event:
    return Event(kind)


def _one(before: Event, after: Event, given: Iterable[Event] = ()) -> Query:
    return OrderingQuery((Ordering(before, after),), frozenset(given))


_K = EventKind
_V, _F, _D = _vendor(_K.V), _vendor(_K.F), _vendor(_K.D)
_VA, _AC = _vendor(_K.VALIDATED), _vendor(_K.ACCEPTED)
_P, _X, _A = _case(_K.P), _case(_K.X), _case(_K.A)
_E, _EX_OWN = _case(_K.EMBARGO_START), _case(_K.EXIT_OWN_TERMS)
_EX, _C = _case(_K.EXIT), _vendor(_K.CLOSED)

_CS_TO_JOINT: dict[CSEvent, Event] = {
    CSEvent.V: _V,
    CSEvent.F: _F,
    CSEvent.D: _D,
    CSEvent.P: _P,
    CSEvent.X: _X,
    CSEvent.A: _A,
}

_ORIGINAL_ORDER: tuple[tuple[CSEvent, CSEvent, Theme], ...] = tuple(
    (CSEvent(a), CSEvent(b), theme)
    for (a, b), theme in (
        ("DP", Theme.DEFENSE),
        ("FP", Theme.DEFENSE),
        ("DX", Theme.DEFENSE),
        ("DA", Theme.DEFENSE),
        ("FX", Theme.DEFENSE),
        ("VP", Theme.AWARENESS),
        ("FA", Theme.DEFENSE),
        ("PX", Theme.WARNING),
        ("XA", Theme.WARNING),
        ("PA", Theme.WARNING),
        ("VX", Theme.AWARENESS),
        ("VA", Theme.AWARENESS),
    )
)
"""The twelve original desiderata, each with its theme, in the 2021 report's order.

The order is the report's list, which
``docs/includes/twelve_desiderata.md`` prints; it is no ranking of how
desirable each one is.
"""


JOINT_TO_CS: Mapping[Event, CSEvent] = MappingProxyType(
    {v: k for k, v in _CS_TO_JOINT.items()}
)
"""Each of vendor 1's joint-model case-state events, and the case's, as its six-event one."""


def _symbol(event: CSEvent) -> str:
    return rf"\ev{event.value}"


ORIGINAL: tuple[Desideratum, ...] = tuple(
    Desideratum(
        rf"${_symbol(a)} \prec {_symbol(b)}$",
        theme,
        ModelName.ONE_VENDOR,
        _one(_CS_TO_JOINT[a], _CS_TO_JOINT[b]),
        Origin.REPORT_2021,
    )
    for a, b, theme in _ORIGINAL_ORDER
)
"""The twelve original desiderata, each for vendor 1 of the one-vendor model."""

_VALID = "vendors whose report reaches Valid"
_EVERY_VENDOR = "every vendor, each scored alone"


def _extended(
    notation: str,
    theme: Theme,
    query: Query,
    scope: str = "",
    model: ModelName = ModelName.ONE_VENDOR,
) -> Desideratum:
    """A desideratum the process models added (:attr:`Origin.PROCESS_MODELS`)."""
    return Desideratum(
        notation, theme, model, query, Origin.PROCESS_MODELS, scope
    )


_E_ONLY = (
    "every vendor, each scored alone, in cases whose embargo ends on its"
    " own terms"
)

V_I_BEFORE_F_J = _extended(
    r"$\evV_i \prec \evF_j$",
    Theme.HANDLING,
    _one(_vendor(_K.V, 1), _vendor(_K.F, 2), [_vendor(_K.VALIDATED, 1)]),
    "vendor $i$ whose report reaches Valid, and every other vendor $j$",
    ModelName.TWO_VENDOR,
)
"""Every vendor aware before any fix is ready.

Contested, so outside every scope (#6502).
"""

VENDOR_COMPLETION_EVENTS: tuple[Event, ...] = (_F, _P, _EX)
"""The vendor's completion events that the one-vendor walk scores (ADR-0229).

Its fix ready, public awareness and the embargo's exit.  A public exploit
and observed attacks are not completion events.  Extend this tuple to add
one.

The vendor's own deployment is a completion event of its role, but not
one the walk scores.  No walk ends before the model's ``D``, so a vendor
that closes before ``D`` would break the goal in every future; and the
history reads a vendor's deployment only while it holds the Deployer role
or none (CEH-04-004), so a vendor that deploys nothing, which is most
vendors, would break it by every close.  The path preferences judge a
recorded deployment for every closer whose roles include it.

The model holds one embargo.  Its exit stands for the exit of every embargo
active while the vendor was a participant: an embargo that starts after the
close starts before public awareness, which the walk always reaches, so a
history in which such an exit follows the close already breaks the goal
by ``P``.
"""


def completion_query(events: Iterable[Event], close: Event) -> Query:
    """The completion goal: no event of *events* comes after *close*.

    One ordering ``e ≺ close`` for each completion event, each scoped to
    the histories in which ``e`` occurs (ADR-0229): a close before an
    event that never occurs breaks nothing, and a report never closed
    meets every ordering.
    """
    return OrderingQuery(
        tuple(Ordering(e, close, if_before_occurs=True) for e in events)
    )


VENDOR_COMPLETION = _extended(
    r"$\evF_i, \evP, \evEx \prec \evC_i$",
    Theme.HANDLING,
    completion_query(VENDOR_COMPLETION_EVENTS, _C),
    "every vendor, each scored alone; only the completion events its"
    " history contains",
)
"""The vendor closes its report only after its completion events (ADR-0229).

Each of :data:`VENDOR_COMPLETION_EVENTS` that the history contains comes no
later than the vendor's report closure.  An end desideratum (ADR-0200's
end part), since what it orders is the close.
"""

EXTENDED: tuple[Desideratum, ...] = (
    _extended(r"$\evE \prec \evP$", Theme.EMBARGO, _one(_E, _P)),
    _extended(r"$\evE \prec \evX$", Theme.EMBARGO, _one(_E, _X)),
    _extended(r"$\evE \prec \evA$", Theme.EMBARGO, _one(_E, _A)),
    _extended(r"$\evExOwn \prec \evP$", Theme.EMBARGO, _one(_EX_OWN, _P)),
    _extended(r"$\evExOwn \prec \evX$", Theme.EMBARGO, _one(_EX_OWN, _X)),
    _extended(r"$\evExOwn \prec \evA$", Theme.EMBARGO, _one(_EX_OWN, _A)),
    _extended(
        r"$\evF_i \prec \evExOwn$",
        Theme.EMBARGO,
        _one(_F, _EX_OWN, [_EX_OWN]),
        _E_ONLY,
    ),
    _extended(
        r"$\evAc_i \prec \evP$", Theme.AWARENESS, _one(_AC, _P, [_VA]), _VALID
    ),
    _extended(
        r"$\evAc_i \prec \evX$", Theme.AWARENESS, _one(_AC, _X, [_VA]), _VALID
    ),
    _extended(
        r"$\evAc_i \prec \evA$", Theme.AWARENESS, _one(_AC, _A, [_VA]), _VALID
    ),
    _extended(
        r"$\evVa_i \prec \evP$", Theme.AWARENESS, _one(_VA, _P, [_VA]), _VALID
    ),
    _extended(
        r"$\evAc_i \prec \evF_i$", Theme.HANDLING, _one(_AC, _F), _EVERY_VENDOR
    ),
    V_I_BEFORE_F_J,
    _extended(
        r"$\evF_i \prec \evP$", Theme.DEFENSE, _one(_F, _P), _EVERY_VENDOR
    ),
    VENDOR_COMPLETION,
)
"""The desiderata the process models added, in catalog order."""


_CS_KINDS: Mapping[EventKind, CSEvent] = MappingProxyType(
    {event.kind: cs for event, cs in JOINT_TO_CS.items()}
)


def ordered_cs_events(desideratum: Desideratum) -> frozenset[CSEvent]:
    """The case-state events *desideratum* orders, whichever vendor's.

    ``V_i ≺ F_j`` orders V and F; ``Ac_i ≺ P`` orders P alone, since report
    acceptance is no case-state event.  The events that only scope a
    desideratum, such as ``Va_i``, are not ordered by it.
    """
    return frozenset(
        _CS_KINDS[event.kind]
        for ordering in desideratum.query.orderings
        for event in (*ordering.firsts, ordering.after)
        if event.kind in _CS_KINDS
    )


def _joint_model(model: ModelName) -> JointModel:
    """The joint model *model* names."""
    match model:
        case ModelName.ONE_VENDOR:
            return ONE_VENDOR_MODEL
        case ModelName.TWO_VENDOR:
            return TWO_VENDOR_MODEL
        case _:
            assert_never(model)


@cache
def joint_values(
    model: ModelName, query: Query
) -> ChanceValues[JointState, Event]:
    """The solved table of *query* over the model *model* names, shared."""
    return ChanceValues(_joint_model(model), query)


@cache
def _frequency(model: ModelName, query: Query) -> Fraction:
    """*query*'s chance frequency in *model*, keeping only the number.

    :func:`implications` asks many scoped queries once each, from the start
    only, so their solved tables are not kept.
    """
    return frequency(_joint_model(model), query)


def _at_start[S: Hashable, E: Hashable](
    table: ChanceValues[S, E],
) -> Fraction | None:
    return table.at(WalkPrefix(table.model.initial))


def baseline(desideratum: Desideratum) -> Fraction:
    """The exact chance frequency ``f_d`` of *desideratum* in its own model.

    Read from the desideratum's shared solved table, the one that values
    from any later point of the walk come from too.

    Raises:
        ValueError: no walk on the model meets every given event.
    """
    query = desideratum.query
    value = _at_start(joint_values(desideratum.model, query))
    if value is None:
        raise ValueError(
            f"no walk on the {desideratum.model} model meets every given"
            f" event of {query!r}"
        )
    return value


def weight(desideratum: Desideratum) -> Fraction:
    """The weight ``1 - f_d`` a met desideratum adds to a score (ADR-0182).

    The rarer the desideratum is by chance, the more meeting it counts.

    Raises:
        ValueError: as for :func:`baseline`.
    """
    return 1 - baseline(desideratum)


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


def _scoped(query: Query, given: frozenset[Event]) -> Query:
    return OrderingQuery(query.orderings, query.given | given)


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
            given = strong_query.given | weak_query.given
            weak_f = _frequency(
                ModelName.ONE_VENDOR, _scoped(weak_query, given)
            )
            if weak_f in (0, 1):
                continue
            strong_f = _frequency(
                ModelName.ONE_VENDOR, _scoped(strong_query, given)
            )
            found.append(
                Implication(strong, weak, strong_f, weak_f, equivalent)
            )
    return tuple(found)


@cache
def _desiderata_by_notation() -> dict[str, Desideratum]:
    found: dict[str, Desideratum] = {}
    for desideratum in (*ORIGINAL, *EXTENDED):
        if desideratum.notation in found:
            raise ValueError(f"two desiderata print as {desideratum.notation}")
        found[desideratum.notation] = desideratum
    return found


def desideratum_by_notation(notation: str) -> Desideratum:
    """The desideratum of :data:`ORIGINAL` or :data:`EXTENDED` the Measuring
    CVD pages print as *notation*.

    Raises:
        ValueError: No desideratum prints as *notation*.
    """
    try:
        return _desiderata_by_notation()[notation]
    except KeyError:
        raise ValueError(f"no desideratum prints as {notation}") from None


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
def scope_desiderata() -> tuple[Desideratum, ...]:
    """The desiderata of a vendor's scope, in catalog order, each group of
    equivalent ones once (ADR-0200).

    Every desideratum of every theme but the :data:`CONTESTED` ones, less
    each one equivalent to one before it (:func:`count_once`): ``E ≺ P``
    stands for the three ``E`` desiderata, ``Ex_own ≺ P`` for the three
    ``Ex_own`` ones, and the twelve's ``F ≺ P`` for ``F_i ≺ P``, the same
    ordering for each vendor.  This is the one list of the desiderata the
    measures score: case advice sums it, a vendor's case score scores it,
    and the case shadow tool's Desiderata table shows it, so a desideratum
    added to the catalog reaches all three at once.  Computed on first use:
    finding the equivalent pairs walks the model.
    """
    return count_once(d for d in (*ORIGINAL, *EXTENDED) if d not in CONTESTED)
