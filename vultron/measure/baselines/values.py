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

"""Each vendor's expected desiderata values from any point of a joint walk.

A case with any number of vendors stands at a :class:`.JointState`, reached by
a history of steps (a :class:`.WalkPrefix` of the case's :class:`.JointModel`).
:func:`desiderata_values` gives, for each vendor and each desideratum, the
exact chance that the desideratum holds if the case is left to chance from
there; :func:`expected_change` gives a step's expected change, the values
after the step minus the values before it, for each vendor.

Each value is taken in the desideratum's own model (ADR-0182, ADR-0234),
never in a walk over the whole case: the case is projected onto that model
for the vendor.

* a one-vendor desideratum, the twelve original ones included, sees the
  vendor as vendor 1, with the case's public state and embargo;
* the two-vendor desideratum ``V_i ≺ F_j`` sees vendor ``i`` as vendor 1 and
  each other vendor ``j`` as vendor 2, once for each ``j``.

So a step by one vendor leaves another vendor's one-vendor values unchanged,
and a step on the case's shared events (public awareness, an exploit, attacks,
the embargo) moves every vendor's values.  A projected step
that emits none of the projection's events is no step there, so it is left out
of the projected history.

A value is conditional on the desideratum's scope, such as an embargo
ending on its own terms, and is ``None`` once no walk can enter it.
:func:`scope_chances` gives the chance the scope is entered, and
:func:`expected_outcomes` combines the two, counting a scope never entered
as met; :func:`outcome_change` is a step's change in it, ``0`` for a
desideratum whose scope the step takes out of reach.  Case advice reads that
change.

At the model's start, every value equals the desideratum's :func:`.baseline`.
The solved tables are kept for the life of the process, so repeated lookups
cost little.
"""

from collections.abc import Iterable, Mapping, Set as AbstractSet
from fractions import Fraction
from functools import cache, lru_cache
from types import MappingProxyType
from typing import NamedTuple, cast

from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.measure.baselines.answers import (
    AnswerState,
    answer_model,
    require_held_row,
)
from vultron.measure.baselines.catalog import (
    Desideratum,
    ModelName,
    Query,
    fits_vendor,
)
from vultron.measure.baselines.consent import WalkEvent
from vultron.measure.baselines.desiderata import (
    CATALOG,
    joint_values,
    solved_over,
)
from vultron.measure.baselines.events import Event
from vultron.measure.baselines.joint import (
    ONE_VENDOR_MODEL,
    TWO_VENDOR_MODEL,
    JointModel,
    JointState,
)
from vultron.measure.baselines.walk import (
    ChanceReading,
    ChanceValues,
    OrderingQuery,
    StepRef,
    WalkPrefix,
    difference,
    take_step,
)

type CasePrefix = WalkPrefix[JointState, Event]
"""Where a case stands in its joint model: its state and the steps that reached it."""


@cache
def answer_values(
    model: ModelName, query: Query
) -> ChanceValues[AnswerState, WalkEvent]:
    """The solved table of *query* over the model *model* names, with the
    Case Owner's open answer to a proposal (:mod:`.answers`), shared.

    Solved over :func:`~.desiderata.solved_over`, as :func:`joint_values` is.
    """
    # The walk's own events extend the joint model's, which the query names:
    # it reads events and never makes one, so it reads the wider walk as is.
    walk_query = cast(OrderingQuery[WalkEvent], query)
    return ChanceValues(answer_model(solved_over(model, query)), walk_query)


type Values = dict[VendorDesideratum, Fraction | None]
"""A value for each vendor's desideratum, ``None`` where it is undefined."""

type Outcomes = dict[VendorDesideratum, Fraction]
"""A chance or an expected outcome for each vendor's desideratum, always defined."""


class VendorDesideratum(NamedTuple):
    """One desideratum, as it applies to one vendor of the case.

    ``vendor`` is the vendor ``i`` it is scored for, numbered as in
    :attr:`.JointState.vendors` (from 1).  ``other`` is the vendor ``j`` of
    the two-vendor desideratum, and ``None`` for every other desideratum.
    """

    desideratum: Desideratum
    vendor: int
    other: int | None = None


def _require_vendors(vendor_count: int) -> None:
    """Raise ``ValueError`` unless a case of *vendor_count* vendors has one."""
    if vendor_count < 1:
        raise ValueError(
            f"a case needs at least one vendor, not {vendor_count}"
        )


def vendor_desiderata(
    vendor_count: int, deployers: AbstractSet[int] = frozenset()
) -> tuple[VendorDesideratum, ...]:
    """Every desideratum for each vendor of a case with *vendor_count* vendors.

    Each vendor has every desideratum of the catalog that fits it, the
    two-vendor one once for each other vendor; in a one-vendor case it has
    none.  *deployers* numbers the vendors that also deploy, whose own
    completion goal holds their deployment (:func:`.fits_vendor`).

    Raises:
        ValueError: *vendor_count* is less than one.
    """
    _require_vendors(vendor_count)
    vendors = range(1, vendor_count + 1)
    found: list[VendorDesideratum] = []
    for vendor in vendors:
        for desideratum in CATALOG:
            if not fits_vendor(desideratum, vendor in deployers):
                continue
            if desideratum.model is not ModelName.TWO_VENDOR:
                found.append(VendorDesideratum(desideratum, vendor))
                continue
            found += [
                VendorDesideratum(desideratum, vendor, other)
                for other in vendors
                if other != vendor
            ]
    return tuple(found)


def deployers(state: JointState) -> frozenset[int]:
    """The number of each vendor of *state* that also deploys."""
    return frozenset(
        number
        for number, path in enumerate(state.vendors, start=1)
        if path.deployer
    )


def _renumber(
    events: Iterable[Event], numbering: dict[int, int]
) -> frozenset[Event]:
    """*events* of the vendors *numbering* keys, renumbered, with every case event."""
    return frozenset(
        event._replace(vendor=numbering[event.vendor])
        if event.vendor is not None
        else event
        for event in events
        if event.vendor is None or event.vendor in numbering
    )


def _project_joint(
    prefix: CasePrefix, numbering: dict[int, int]
) -> CasePrefix:
    """*prefix* seen by a joint model holding only the vendors *numbering* keys."""
    state = prefix.state
    kept = sorted(numbering, key=numbering.__getitem__)
    projected = state._replace(
        vendors=tuple(state.vendors[vendor - 1] for vendor in kept)
    )
    history = (_renumber(step, numbering) for step in prefix.history)
    return WalkPrefix(projected, tuple(step for step in history if step))


def _reading(
    key: VendorDesideratum,
    prefix: CasePrefix,
    owner: EmbargoConsentState | None,
) -> ChanceReading:
    """*key*'s reading from *prefix*, projected onto the vendors it names:
    the joint model's, or with the Case Owner's row *owner* held, the answer
    walk's (:mod:`.answers`)."""
    desideratum, vendor, other = key
    numbering = {vendor: 1} if other is None else {vendor: 1, other: 2}
    projected = _project_joint(prefix, numbering)
    if owner is None:
        values = joint_values(desideratum.model, desideratum.query)
        return values.reading(projected)
    return answer_values(desideratum.model, desideratum.query).reading(
        WalkPrefix(AnswerState(projected.state, owner), projected.history)
    )


@lru_cache(maxsize=4096)
def _readings(
    prefix: CasePrefix, owner: EmbargoConsentState | None = None
) -> Mapping[VendorDesideratum, ChanceReading]:
    """Each vendor's reading of each desideratum from *prefix*, with the
    Case Owner's row *owner* for the proposal, or none.

    Kept for the most recent prefixes: an option's advice reads the prefix
    before the option once for each option from it (:func:`outcome_change`).
    """
    keys = vendor_desiderata(
        len(prefix.state.vendors), deployers(prefix.state)
    )
    return MappingProxyType(
        {key: _reading(key, prefix, owner) for key in keys}
    )


def desiderata_readings(
    prefix: CasePrefix, owner: EmbargoConsentState | None = None
) -> Mapping[VendorDesideratum, ChanceReading]:
    """Each vendor's whole reading of each desideratum from *prefix*.

    The conditional value of :func:`desiderata_values`, the scope chance of
    :func:`scope_chances` and the expected outcome of
    :func:`expected_outcomes`, read together (:class:`.ChanceReading`), as
    a desideratum's state is classified from them.

    Args:
        prefix: Where the case stands in its joint model.
        owner: The Case Owner's open or declined row for the proposal of an
            embargo not yet started, which the walk then holds
            (:mod:`.answers`, MSM-07-037); ``None`` for none, the joint
            model's reading.

    Raises:
        ValueError: ``prefix.state`` holds no vendor, or the walk holds no
            row *owner* there (:func:`~.answers.require_held_row`).
        WalkNeverEndsError: a projected walk can circulate forever.
    """
    if owner is None:
        return _readings(prefix)
    require_held_row(prefix.state, owner)
    return _readings(prefix, owner)


def desiderata_values(prefix: CasePrefix) -> Values:
    """Each vendor's exact expected value of each desideratum from *prefix*.

    The vendors are those of ``prefix.state``.  A value is the chance that
    the desideratum holds for that vendor if the case is left to chance from
    *prefix*, among the walks that meet its scope; it is ``None`` when no
    walk from there meets the scope, such as ``F_i ≺ ExOwn`` once the vul
    is public and no embargo can end on its own terms.  At a state with no
    allowed step, each value is the case's own outcome.

    The history is taken as given, not replayed against the state: a caller
    that holds only the steps uses :func:`.replay` or
    :meth:`.WalkPrefix.then` to build the prefix.

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
        WalkNeverEndsError: a projected walk can circulate forever.
    """
    return {key: r.value for key, r in _readings(prefix).items()}


def scope_chances(prefix: CasePrefix) -> Outcomes:
    """Each vendor's chance, from *prefix*, that each desideratum's scope is entered.

    The chance that every ``given`` event of the desideratum occurs for that
    vendor if the case is left to chance from *prefix*: ``1`` for a
    desideratum with no scope, and ``1`` or ``0`` once the history has
    settled it.

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
        WalkNeverEndsError: a projected walk can circulate forever.
    """
    return {key: r.entered for key, r in _readings(prefix).items()}


def expected_outcomes(prefix: CasePrefix) -> Outcomes:
    """Each vendor's expected outcome of each desideratum from *prefix*.

    The chance the scope is never entered, counted as met, plus the chance
    it is entered times the conditional value (:func:`.expected_outcome`):
    a case is not marked down for not taking a path that would have put a
    desideratum in scope.  So ``F_i ≺ ExOwn`` in a case whose embargo can
    no longer end on its own terms reads ``1``, where
    :func:`desiderata_values` reads ``None``.  This is the reading an option's
    advice is scored on; call it rather than combining
    :func:`scope_chances` and :func:`desiderata_values` by hand.

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
        WalkNeverEndsError: a projected walk can circulate forever.
    """
    return {key: r.outcome for key, r in _readings(prefix).items()}


@cache
def case_model(vendor_count: int) -> JointModel:
    """The joint model a case of *vendor_count* vendors steps through.

    Only its steps from a given state are read, never a walk over it.

    Raises:
        ValueError: *vendor_count* is less than one.
    """
    _require_vendors(vendor_count)
    shared = {1: ONE_VENDOR_MODEL, 2: TWO_VENDOR_MODEL}
    return shared.get(vendor_count) or JointModel(vendor_count)


def _after(
    prefix: CasePrefix, step_ref: StepRef[JointState, Event]
) -> CasePrefix:
    """*prefix* extended by the step *step_ref* names in the case's joint model."""
    model = case_model(len(prefix.state.vendors))
    return prefix.then(take_step(model, prefix.state, step_ref))


def expected_change(
    prefix: CasePrefix, step_ref: StepRef[JointState, Event]
) -> Values:
    """Each vendor's expected change in each desideratum from the step *step_ref* names.

    The value after the step minus the value before it
    (:func:`desiderata_values`): positive when the step makes the
    desideratum likelier to hold than leaving the case to chance from
    *prefix*.  ``None`` where either value is undefined.  *step_ref* is an
    event, or the :class:`.Step` itself where the event alone is ambiguous,
    as accepting an embargo proposal is (it can start the embargo as
    ``ACTIVE`` or as ``REVISE``).

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
        VultronInvalidStateTransitionError: *step_ref* is not one allowed step
            from the prefix's state in the case's joint model, or is an
            event that names more than one (:func:`.take_step`).
    """
    after = desiderata_values(_after(prefix, step_ref))
    before = desiderata_values(prefix)
    return {key: difference(after[key], before[key]) for key in before}


def outcome_change(
    prefix: CasePrefix, step_ref: StepRef[JointState, Event]
) -> Outcomes:
    """Each vendor's change in expected outcome from the step *step_ref* names.

    The :func:`expected_outcomes` after the step minus those before it,
    never ``None``.  A step that takes a desideratum's scope out of reach,
    so the chance it is entered is above ``0`` before the step and ``0``
    after it, changes that desideratum by ``0``: the step neither gains by
    leaving the scope nor harms by it.  Case advice reads this change; a
    case's score still counts a scope never entered as met.

    Raises:
        ValueError: ``prefix.state`` holds no vendor.
        VultronInvalidStateTransitionError: as for :func:`expected_change`.
    """
    after = _readings(_after(prefix, step_ref))
    before = _readings(prefix)
    return {key: _change(before[key], after[key]) for key in before}


def _change(before: ChanceReading, after: ChanceReading) -> Fraction:
    """One desideratum's change in expected outcome across one step; ``0``
    when the step is what takes its scope out of reach."""
    if before.entered > 0 and after.entered == 0:
        return Fraction(0)
    return after.outcome - before.outcome
