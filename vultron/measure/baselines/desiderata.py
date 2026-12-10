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

:func:`baseline` computes a desideratum's chance frequency exactly;
:mod:`~vultron.measure.baselines.equivalence` finds which desiderata imply
which, and lists the scope's desiderata each counted once.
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
    the :data:`~vultron.measure.baselines.equivalence.CONTESTED`
    desiderata, with equivalent desiderata counted once
    (:func:`~vultron.measure.baselines.equivalence.scope_desiderata`).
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
    ``deployer`` limits it to the vendors that also deploy (``True``) or to
    those that do not (``False``); ``None``, most desiderata, is every
    vendor (:func:`fits_vendor`).
    """

    notation: str
    theme: Theme
    model: ModelName
    query: Query
    origin: Origin
    scope: str = ""
    deployer: bool | None = None


def fits_vendor(desideratum: Desideratum, deployer: bool) -> bool:
    """Whether *desideratum* is one of a vendor's, given whether the vendor
    also deploys (:attr:`Desideratum.deployer`)."""
    return desideratum.deployer is None or desideratum.deployer is deployer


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

_EVERY_VENDOR = "every vendor, each scored alone"


def _extended(
    notation: str,
    theme: Theme,
    query: Query,
    scope: str = "",
    model: ModelName = ModelName.ONE_VENDOR,
    *,
    deployer: bool | None = None,
) -> Desideratum:
    """A desideratum the process models added (:attr:`Origin.PROCESS_MODELS`)."""
    return Desideratum(
        notation, theme, model, query, Origin.PROCESS_MODELS, scope, deployer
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

VENDOR_OWN_COMPLETION_EVENTS: tuple[Event, ...] = (_F,)
"""The vendor's own completion events that the one-vendor walk scores (ADR-0229).

Its fix ready.  A vendor that also deploys adds its own deployment
(:data:`DEPLOYER_OWN_COMPLETION_EVENTS`): the history reads a vendor's
deployment only while it holds the Deployer role or none (CEH-04-004), and
no walk ends before the model's ``D``, so a vendor that deploys nothing
would break a goal holding ``D`` by every close.  #6918 adds its published
fix.  Each needs the vendor's awareness, so no scope beyond its occurrence
is needed: a vendor that does not know of the vul cannot reach one.
"""

DEPLOYER_OWN_COMPLETION_EVENTS: tuple[Event, ...] = (
    *VENDOR_OWN_COMPLETION_EVENTS,
    _D,
)
"""A deploying vendor's own completion events: its fix ready and its deployment."""

PUBLIC_COMPLETION_EVENTS: tuple[Event, ...] = (_P, _EX)
"""The case's completion events the vendor's walk scores (ADR-0229).

Public awareness and the embargo's exit.  A public exploit and observed
attacks are not completion events.

The model holds one embargo.  Its exit stands for the exit of every embargo
active while the vendor was a participant: an embargo that starts after the
close starts before public awareness, which the walk always reaches, so a
history in which such an exit follows the close already breaks the goal
by ``P``.

Neither event needs the vendor's awareness, but the close does: a vendor
that does not know of the vul cannot close, so in every history in which
the public learns first, the close comes after public awareness by
necessity.  :data:`VENDOR_LEARNED_FIRST` scopes the goal to the histories
in which the vendor learned first, so that necessity earns no credit and
telling an unaware vendor costs the goal nothing.
"""

VENDOR_LEARNED_FIRST: Ordering[Event] = Ordering(_V, _P, strict=True)
"""The vendor learned of the vul in an earlier step than the public did.

Strict, because the history places an implied vendor awareness at the
public awareness that forces it (CEH-05-009): a vendor whose awareness
ties with the public's learned with the public or after it.  The walk
never emits the two in one step.
"""


def completion_query(
    events: Iterable[Event],
    close: Event,
    given_orderings: Iterable[Ordering[Event]] = (),
) -> Query:
    """The completion goal: no event of *events* comes after *close*.

    One ordering ``e ≺ close`` for each completion event, each scoped to
    the histories in which ``e`` occurs (ADR-0229): a close before an
    event that never occurs breaks nothing, and a report never closed
    meets every ordering.  *given_orderings* narrows the scope further
    (:attr:`~.OrderingQuery.given_orderings`).
    """
    return OrderingQuery(
        tuple(Ordering(e, close, if_before_occurs=True) for e in events),
        given_orderings=tuple(given_orderings),
    )


_OWN_SCOPE = (
    "every vendor, each scored alone; only the completion events its"
    " history contains"
)

VENDOR_OWN_COMPLETION = _extended(
    r"$\evF_i \prec \evC_i$",
    Theme.HANDLING,
    completion_query(VENDOR_OWN_COMPLETION_EVENTS, _C),
    f"{_OWN_SCOPE}, for a vendor that does not deploy",
    deployer=False,
)
"""A vendor that does not deploy closes its report only after its own
completion events (ADR-0229).

An end desideratum (ADR-0200's end part), since what it orders is the
close.  :data:`DEPLOYER_OWN_COMPLETION` takes its place for a vendor that
also deploys.
"""

DEPLOYER_OWN_COMPLETION = _extended(
    r"$\evF_i, \evD_i \prec \evC_i$",
    Theme.HANDLING,
    completion_query(DEPLOYER_OWN_COMPLETION_EVENTS, _C),
    f"{_OWN_SCOPE}, for a vendor that also deploys",
    deployer=True,
)
"""A vendor that also deploys closes only after its fix and its deployment."""

PUBLIC_COMPLETION = _extended(
    r"$\evP, \evEx \prec \evC_i$",
    Theme.HANDLING,
    completion_query(PUBLIC_COMPLETION_EVENTS, _C, (VENDOR_LEARNED_FIRST,)),
    f"{_OWN_SCOPE}, in cases where the vendor learned of the vul before the"
    " public",
)
"""The vendor closes only after public awareness and the embargo's exit,
in the cases where it learned of the vul first (ADR-0229).

A history in which the public learned first is outside the scope: neither
credit nor blame.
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
    VENDOR_OWN_COMPLETION,
    DEPLOYER_OWN_COMPLETION,
    PUBLIC_COMPLETION,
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
def frequency_in(model: ModelName, query: Query) -> Fraction:
    """*query*'s chance frequency in *model*, keeping only the number.

    :func:`~vultron.measure.baselines.equivalence.implications` asks many
    scoped queries once each, from the start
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


def ordered_events(
    desideratum: Desideratum,
) -> tuple[tuple[Event, ...], Event]:
    """Each ordering's one first event, and the one event they all precede.

    A desideratum orders one event before another, or, as the completion
    goal does, several events before one shared event (ADR-0229).

    Raises:
        ValueError: an ordering's first side is a group, or the orderings
            precede different events, which one shared event cannot hold.
    """
    pairs = [ordering.single for ordering in desideratum.query.orderings]
    afters = {after for _, after in pairs}
    if len(afters) != 1:
        raise ValueError(
            f"{desideratum.notation} orders its events before"
            f" {len(afters)} different events, not one"
        )
    (after,) = afters
    return tuple(before for before, _ in pairs), after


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
