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
    EVERY_DEFENSE,
    ONE_VENDOR_MODEL,
    TWO_VENDOR_MODEL,
    Defense,
    Event,
    EventKind,
    JointModel,
    JointState,
    defenses_for,
)
from vultron.measure.baselines.walk import (
    ChanceValues,
    FirstOf,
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

    #: A defense is in place before the exposure: a fix ready or deployed,
    #: a mitigation, a detection, or one of them published; or a fix comes
    #: before a lesser defense.
    DEFENSE = "Defense"
    #: A vendor knows of the vul, or has accepted its report, before the
    #: exposure.
    AWARENESS = "Awareness"
    #: The public learns of the vul before exploits and attacks.
    WARNING = "Warning"
    #: An embargo starts, or ends on its own terms, before the exposure.
    EMBARGO = "Embargo"
    #: A vendor handles its report: accepts it before its fix is ready, and
    #: learns of the vul before another vendor's fix is ready.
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
    #: The desiderata over the defensive case facts of ADR-0228:
    #: mitigations, detections and published fixes.
    DEFENSIVE_FACTS = "defensive facts"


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


def _one(
    before: Event | FirstOf[Event],
    after: Event,
    given: Iterable[Event] = (),
) -> Query:
    return OrderingQuery((Ordering(before, after),), frozenset(given))


def _first_of(*members: Event) -> FirstOf[Event]:
    return FirstOf(frozenset(members))


_K = EventKind
_V, _F, _D = _vendor(_K.V), _vendor(_K.F), _vendor(_K.D)
_VA, _AC = _vendor(_K.VALIDATED), _vendor(_K.ACCEPTED)
_P, _X, _A = _case(_K.P), _case(_K.X), _case(_K.A)
_E, _EX_OWN = _case(_K.EMBARGO_START), _case(_K.EXIT_OWN_TERMS)
_M, _M_PUB = _case(_K.MITIGATION), _case(_K.MITIGATION_PUBLISHED)
_DT, _DT_PUB = _case(_K.DETECTION), _case(_K.DETECTION_PUBLISHED)
_F_PUB = _case(_K.FIX_PUBLISHED)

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
)
"""The desiderata the process models added, in catalog order."""


def _defensive(notation: str, query: Query) -> Desideratum:
    """A desideratum over the defensive facts (:attr:`Origin.DEFENSIVE_FACTS`)."""
    return Desideratum(
        notation,
        Theme.DEFENSE,
        ModelName.ONE_VENDOR,
        query,
        Origin.DEFENSIVE_FACTS,
    )


_F_OR_M = _first_of(_F, _M)
_F_PUB_OR_M_PUB = _first_of(_F_PUB, _M_PUB)

DEFENSIVE: tuple[Desideratum, ...] = (
    _defensive(r"$(\evF \lor \evM) \prec \evP$", _one(_F_OR_M, _P)),
    _defensive(r"$(\evF \lor \evM) \prec \evX$", _one(_F_OR_M, _X)),
    _defensive(r"$(\evF \lor \evM) \prec \evA$", _one(_F_OR_M, _A)),
    _defensive(
        r"$(\evFpub \lor \evMpub) \prec \evX$", _one(_F_PUB_OR_M_PUB, _X)
    ),
    _defensive(
        r"$(\evFpub \lor \evMpub) \prec \evA$", _one(_F_PUB_OR_M_PUB, _A)
    ),
    _defensive(r"$\evDtpub \prec \evA$", _one(_DT_PUB, _A)),
    _defensive(r"$\evF \prec \evM$", _one(_F, _M)),
    _defensive(r"$\evF \prec \evDt$", _one(_F, _DT)),
    _defensive(r"$\evFpub \prec \evMpub$", _one(_F_PUB, _M_PUB)),
    _defensive(r"$\evFpub \prec \evDtpub$", _one(_F_PUB, _DT_PUB)),
)
"""The desiderata over the defensive facts of ADR-0228, in catalog order.

Mitigation, detection and the published facts are optional events, which
a complete history may never hold (:class:`~.joint.Defenses`), so each is
read as ``¬(b ≺ a)`` (ADR-0227):

* **Fallbacks**: a fix or a mitigation before each exposure, and a
  published fix or a published mitigation before a public exploit and
  attacks.  Each counts beside the fix desideratum it falls back from,
  never in its place, so a fix first earns both and a mitigation alone
  earns only the fallback.
* **Detection**: a published detection before attacks.
* **Fix first**: a fix before a mitigation and before a detection, and a
  published fix before a published mitigation and a published detection.
  A case that never needs a mitigation meets ``F ≺ M``.
"""

CATALOG: tuple[Desideratum, ...] = (*ORIGINAL, *EXTENDED, *DEFENSIVE)
"""Every desideratum, in catalog order: the twelve, the process models'
and the defensive ones."""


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


_KIND_ORDER: Mapping[EventKind, int] = MappingProxyType(
    {kind: i for i, kind in enumerate(EventKind)}
)


class Sides(NamedTuple):
    """A desideratum's two sides: the events of its left side, and its right.

    ``before`` holds one event, or each member of a group in the order
    :class:`~.joint.EventKind` lists their kinds, so ``(F ∨ M)`` reads
    ``F`` first; the group orders whichever of them comes first
    (CEH-10-002).
    """

    before: tuple[Event, ...]
    after: Event


def sides(desideratum: Desideratum) -> Sides:
    """*desideratum*'s :class:`Sides`.

    Raises:
        ValueError: *desideratum* orders other than one pair of sides, which
            no desideratum of the catalog does.
    """
    orderings = desideratum.query.orderings
    if len(orderings) != 1:
        raise ValueError(
            f"{desideratum.notation} orders {len(orderings)} pairs, not one"
        )
    (ordering,) = orderings
    before = sorted(
        ordering.firsts, key=lambda e: (_KIND_ORDER[e.kind], e.vendor or 0)
    )
    return Sides(tuple(before), ordering.after)


@cache
def joint_model(
    model: ModelName, defenses: frozenset[Defense] = EVERY_DEFENSE
) -> JointModel:
    """The joint model *model* names, with the optional steps of *defenses*.

    With every defense it is :data:`ONE_VENDOR_MODEL` or
    :data:`TWO_VENDOR_MODEL`; with fewer, the same model less the steps of
    the others, which gives every query that watches none of their events
    the same value (:func:`~vultron.measure.baselines.joint.defenses_for`).
    """
    match model:
        case ModelName.ONE_VENDOR:
            vendors = 1
        case ModelName.TWO_VENDOR:
            vendors = 2
        case _:
            assert_never(model)
    if defenses == EVERY_DEFENSE:
        return ONE_VENDOR_MODEL if vendors == 1 else TWO_VENDOR_MODEL
    return JointModel(vendors, defenses)


def _solved_over(model: ModelName, query: Query) -> JointModel:
    """The model *query* is solved over: *model* with the defenses it watches.

    Its value there is its value in the whole model, over fewer states.
    """
    return joint_model(model, defenses_for(query.watched))


@cache
def joint_values(
    model: ModelName, query: Query
) -> ChanceValues[JointState, Event]:
    """The solved table of *query* over the model *model* names, shared.

    Solved over :func:`_solved_over`, which gives the same values as the
    whole model from any point of it.
    """
    return ChanceValues(_solved_over(model, query), query)


@cache
def _frequency(model: ModelName, query: Query) -> Fraction:
    """*query*'s chance frequency in *model*, keeping only the number.

    :func:`implications` asks many scoped queries once each, from the start
    only, so their solved tables are not kept.
    """
    return frequency(_solved_over(model, query), query)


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


def _outcome(
    query: Query, history: tuple[frozenset[Event], ...]
) -> tuple[frozenset[Event], bool]:
    """The ``given`` events *history* holds, and whether it meets every
    ordering of *query* (ADR-0227)."""
    seen: frozenset[Event] = frozenset()
    met = True
    for emitted in history:
        if any(o.broken_by(seen, emitted) for o in query.orderings):
            met = False
        seen |= emitted
    return seen & query.given, met


@cache
def _witness_outcomes(
    query: Query,
) -> tuple[tuple[frozenset[Event], bool], ...]:
    return tuple(_outcome(query, h) for h in _witness_histories())


def _refuted(stronger: Query, weaker: Query) -> bool:
    """Whether a witness walk meets *stronger* and breaks *weaker* in the
    pair's scope, which proves *stronger* does not imply *weaker*."""
    given = stronger.given | weaker.given
    return any(
        strong_met and not weak_met and given <= strong_seen | weak_seen
        for (strong_seen, strong_met), (weak_seen, weak_met) in zip(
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
    for desideratum in (*EXTENDED, *ORIGINAL, *DEFENSIVE):
        query = _in_one_vendor_model(desideratum)
        if query is not None and all(query != q for _, q in found):
            found.append((desideratum, query))
    return found


def _scoped_frequency(query: Query, given: frozenset[Event]) -> Fraction:
    """*query*'s chance frequency in the one-vendor model, among walks in
    which every event of *given* occurs too."""
    return _frequency(ModelName.ONE_VENDOR, _scoped(query, given))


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
    given = strong.given | weak.given
    weak_f = _scoped_frequency(weak, given)
    if weak_f in (0, 1):
        return None
    strong_f = _scoped_frequency(strong, given)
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
    given = first.given | second.given
    frequency = _scoped_frequency(first, given)
    if frequency in (0, 1) or frequency != _scoped_frequency(second, given):
        return False
    return _implies(first, second)


@cache
def _desiderata_by_notation() -> dict[str, Desideratum]:
    found: dict[str, Desideratum] = {}
    for desideratum in CATALOG:
        if desideratum.notation in found:
            raise ValueError(f"two desiderata print as {desideratum.notation}")
        found[desideratum.notation] = desideratum
    return found


def desideratum_by_notation(notation: str) -> Desideratum:
    """The desideratum of :data:`CATALOG` the Measuring CVD pages print as
    *notation*.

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
    kept: list[Desideratum] = []
    for desideratum in desiderata:
        if all(
            k.query != desideratum.query
            and not _equivalent_desiderata(k, desideratum)
            for k in kept
        ):
            kept.append(desideratum)
    return tuple(kept)


_FIX_FIRST_NOTATIONS = frozenset(
    {
        r"$\evF \prec \evM$",
        r"$\evF \prec \evDt$",
        r"$\evFpub \prec \evMpub$",
        r"$\evFpub \prec \evDtpub$",
    }
)

FIX_FIRST: tuple[Desideratum, ...] = tuple(
    d for d in DEFENSIVE if d.notation in _FIX_FIRST_NOTATIONS
)
"""``F ≺ M``, ``F ≺ Dt``, ``Fpub ≺ Mpub`` and ``Fpub ≺ Dtpub``: a fix before
a lesser defense, in catalog order."""

CONTESTED: frozenset[Desideratum] = frozenset({V_I_BEFORE_F_J, *FIX_FIRST})
"""The desiderata outside every vendor's scope, because they are contested.

``V_i ≺ F_j`` asks every vendor to be aware before another vendor's fix is
ready, and whether that is desirable is still open (#6502).

The :data:`FIX_FIRST` desiderata are met when the lesser defense never
comes, and the chance walk may end without it, more often the sooner it
ends.  So a move that ends the case sooner, such as closing a report
never accepted, gains on all four, and case advice would show it as
harm-free.  They stay out of the scope until that is settled (#7281).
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
    return count_once(d for d in CATALOG if d not in CONTESTED)
