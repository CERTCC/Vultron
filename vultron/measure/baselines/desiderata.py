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

:func:`baseline` computes a desideratum's chance frequency exactly.
:mod:`~vultron.measure.baselines.implication_search` finds the pairs in which one
desideratum implies another, and
:mod:`~vultron.measure.baselines.vendor_scope` lists a vendor's scope.
"""

from collections.abc import Hashable, Iterable, Mapping
from enum import StrEnum
from fractions import Fraction
from functools import cache
from types import MappingProxyType
from typing import NamedTuple, assert_never

from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines.defenses import (
    EVERY_DEFENSE,
    Defense,
    defenses_for,
)
from vultron.measure.baselines.events import Event, EventKind
from vultron.measure.baselines.joint import (
    ONE_VENDOR_MODEL,
    TWO_VENDOR_MODEL,
    JointModel,
    JointState,
)
from vultron.measure.baselines.walk import (
    ChanceValues,
    FirstOf,
    Ordering,
    OrderingQuery,
    WalkPrefix,
)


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
        r"$\evAc_i \prec \evP$", Theme.AWARENESS, _one(_AC, _P), _EVERY_VENDOR
    ),
    _extended(
        r"$\evAc_i \prec \evX$", Theme.AWARENESS, _one(_AC, _X), _EVERY_VENDOR
    ),
    _extended(
        r"$\evAc_i \prec \evA$", Theme.AWARENESS, _one(_AC, _A), _EVERY_VENDOR
    ),
    _extended(
        r"$\evVa_i \prec \evP$", Theme.AWARENESS, _one(_VA, _P), _EVERY_VENDOR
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
    the same value (:func:`~vultron.measure.baselines.defenses.defenses_for`).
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


def solved_over(model: ModelName, query: Query) -> JointModel:
    """The model *query* is solved over: *model* with the defenses it watches.

    Its value there is its value in the whole model, over fewer states.
    """
    return joint_model(model, defenses_for(query.watched))


@cache
def joint_values(
    model: ModelName, query: Query
) -> ChanceValues[JointState, Event]:
    """The solved table of *query* over the model *model* names, shared.

    Solved over :func:`solved_over`, which gives the same values as the
    whole model from any point of it.
    """
    return ChanceValues(solved_over(model, query), query)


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
