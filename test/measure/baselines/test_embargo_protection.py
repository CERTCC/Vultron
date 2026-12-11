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

"""Can a chance model see that an active embargo protects the fix desiderata? (#6492)

Each test pins one claim of
``docs/topics/measuring_cvd/embargo_protection_chance.md``.  The page
compares the indifference walk of ADR-0182 with a walk in which an active
embargo makes public awareness less likely, and with the indifference walk
read among the walks in which the embargo is kept.
"""

from fractions import Fraction
from typing import NamedTuple

import pytest

from test.measure.baselines.walk_steps import active_start
from vultron.core.states.cs import CS_d, CS_vf
from vultron.core.states.cs_invariants import (
    CSEvent,
    cs_from_dimensions,
    cs_happened_events,
)
from vultron.core.states.em import EM_EMBARGO_ACTIVE
from vultron.measure.baselines.catalog import Desideratum, ModelName
from vultron.measure.baselines.desiderata import (
    JOINT_TO_CS,
    ORIGINAL,
    baseline,
    desideratum_by_notation,
    joint_model,
    sides,
)
from vultron.measure.baselines.events import Event, EventKind
from vultron.measure.baselines.joint import (
    ONE_VENDOR_MODEL,
    JointModel,
    JointState,
)
from vultron.measure.baselines.walk import (
    ChanceValues,
    Ordering,
    OrderingQuery,
    Step,
    WalkPrefix,
    frequency,
    ordering,
    reachable_states,
    replay,
    take_step,
)

_K = EventKind
_V, _VA, _AC = Event(_K.V, 1), Event(_K.VALIDATED, 1), Event(_K.ACCEPTED, 1)
_F, _D, _P = Event(_K.F, 1), Event(_K.D, 1), Event(_K.P)
_EP, _ER = Event(_K.EMBARGO_PROPOSED), Event(_K.EMBARGO_REJECTED)
_RP, _EX_OWN = Event(_K.REVISION_PROPOSED), Event(_K.EXIT_OWN_TERMS)

#: The steps that change only the embargo.
_EM_KINDS = frozenset(
    {
        _K.EMBARGO_PROPOSED,
        _K.EMBARGO_REJECTED,
        _K.EMBARGO_START,
        _K.REVISION_PROPOSED,
        _K.REVISION_SETTLED,
        _K.EXIT_OWN_TERMS,
        _K.EXIT_OTHER,
    }
)

#: The vendor's report accepted and its fix ready, an embargo proposed.
_FIX_READY = (_V, _VA, _AC, _F, _EP)
#: The vendor's report accepted and its fix not ready, an embargo proposed.
_FIX_NOT_READY = (_V, _VA, _AC, _EP)


class _Tagged(NamedTuple):
    """A joint state, with a copy number that no step reads."""

    state: JointState
    copy: int


class _SlowedPublication:
    """The one-vendor model, with direct publication slowed under an active embargo.

    While the embargo is active, each step other than public awareness is
    given *slowdown* copies, each to the same joint state with a different
    copy number, and public awareness keeps one.  The indifference walk over
    the copies then takes public awareness with one *slowdown*-th of the
    weight of each other step.  The copy number changes no step, so the
    copies of a state have the same future.  An exploit or an attack keeps
    its full weight, so public awareness by way of an exploit is not slowed.
    """

    def __init__(self, slowdown: int) -> None:
        self._slowdown = slowdown

    @property
    def initial(self) -> _Tagged:
        return _Tagged(ONE_VENDOR_MODEL.initial, 0)

    def steps(self, state: _Tagged) -> tuple[Step[_Tagged, Event], ...]:
        active = state.state.em in EM_EMBARGO_ACTIVE
        return tuple(
            Step(step.event, _Tagged(step.state, number), step.also)
            for step in ONE_VENDOR_MODEL.steps(state.state)
            for number in range(
                self._slowdown if active and step.event != _P else 1
            )
        )


def _kept(before: Event, after: Event) -> OrderingQuery[Event]:
    """``before ≺ after``, among the walks in which the embargo ends on its own terms."""
    return OrderingQuery((Ordering(before, after),), frozenset({_EX_OWN}))


def _happened(state: JointState, event: CSEvent) -> bool:
    """Whether vendor 1's case-state *event* has occurred in *state*."""
    vendor = state.vendors[0]
    return event in cs_happened_events(
        cs_from_dimensions(vendor.vf, vendor.d, state.pxa)
    )


def _open_prefixes(
    model: JointModel, before: CSEvent, after: CSEvent
) -> list[WalkPrefix[JointState, Event]]:
    """A prefix at each reachable state of *model* where vendor 1 has neither event yet.

    The history is empty, which is exact there: the query remembers only
    its ordered events, and neither has occurred.
    """
    return [
        WalkPrefix(state)
        for state in reachable_states(model)
        if not (_happened(state, before) or _happened(state, after))
    ]


def _embargo_changes(
    model: JointModel,
    query: OrderingQuery[Event],
    before: CSEvent,
    after: CSEvent,
) -> list[Fraction | None]:
    """The change of *query* from each embargo step at each open prefix of *model*."""
    values = ChanceValues(model, query)
    return [
        values.change(prefix, step)
        for prefix in _open_prefixes(model, before, after)
        for step in model.steps(prefix.state)
        if step.event.kind in _EM_KINDS
    ]


def test_happened_reads_the_vendor_projection() -> None:
    """The helper the sweep relies on reads each event from the state."""
    prefix = replay(ONE_VENDOR_MODEL, _FIX_READY)
    assert prefix.state.vendors[0].vf is CS_vf.VF
    assert prefix.state.vendors[0].d is CS_d.d
    happened = {e for e in CSEvent if _happened(prefix.state, e)}
    assert happened == {CSEvent.V, CSEvent.F}


@pytest.mark.parametrize(
    "desideratum", ORIGINAL, ids=lambda d: d.notation.strip("$")
)
def test_no_embargo_step_changes_a_case_state_ordering(
    desideratum: Desideratum,
) -> None:
    """Under the indifference walk, every embargo step has a change of zero.

    The embargo never changes which vendor or public steps are allowed, so
    it never changes their chance.
    """
    (before,), after, _ = sides(desideratum)
    changes = _embargo_changes(
        ONE_VENDOR_MODEL,
        desideratum.query,
        JOINT_TO_CS[before],
        JOINT_TO_CS[after],
    )
    assert changes
    assert set(changes) == {0}


def test_no_embargo_step_changes_d_before_p_for_two_vendors() -> None:
    """The two-vendor model gives each embargo step a change of zero in
    ``D_1 ≺ P``.  The query watches no defensive fact, so it is solved over
    the model without them, as the catalog solves it."""
    changes = _embargo_changes(
        joint_model(ModelName.TWO_VENDOR, frozenset()),
        ordering(_D, _P),
        CSEvent.D,
        CSEvent.P,
    )
    assert changes
    assert set(changes) == {0}


def test_d_before_p_takes_its_chance_from_the_model_with_the_embargo() -> None:
    """``D ≺ P`` takes its chance from the one-vendor model, which has the
    embargo, like the other desiderata of the end part (ADR-0234)."""
    assert (
        desideratum_by_notation(r"$\evD \prec \evP$").model
        is ModelName.ONE_VENDOR
    )
    assert (
        desideratum_by_notation(r"$\evAc_i \prec \evP$").model
        is ModelName.ONE_VENDOR
    )


@pytest.mark.parametrize(
    ("history", "rejected_value", "kept_value"),
    [
        (_FIX_READY, Fraction(1, 3), Fraction(4, 9)),
        (_FIX_NOT_READY, Fraction(1, 9), Fraction(1, 6)),
    ],
    ids=["fix ready", "fix not ready"],
)
def test_starting_and_keeping_the_embargo_beats_rejecting_it(
    history: tuple[Event, ...], rejected_value: Fraction, kept_value: Fraction
) -> None:
    """``D ≺ P`` if the embargo starts and is kept, against if it is rejected.

    Without the condition, starting the embargo and rejecting it give the
    same value.  After the start, the walk keeps the embargo one time in five.
    """
    prefix = replay(ONE_VENDOR_MODEL, history)
    started = prefix.then(active_start(ONE_VENDOR_MODEL, prefix.state))
    rejected = prefix.then(take_step(ONE_VENDOR_MODEL, prefix.state, _ER))
    values = ChanceValues(ONE_VENDOR_MODEL, ordering(_D, _P))
    assert values.at(rejected) == rejected_value
    assert values.at(started) == rejected_value

    reading = ChanceValues(ONE_VENDOR_MODEL, _kept(_D, _P)).reading(started)
    assert reading.value == kept_value
    assert reading.entered == Fraction(1, 5)


@pytest.mark.parametrize(
    "query",
    [ordering(_D, _P), _kept(_D, _P), ordering(_F, _P), _kept(_F, _P)],
    ids=["D<P", "D<P kept", "F<P", "F<P kept"],
)
def test_a_revision_buys_nothing_even_when_the_embargo_is_kept(
    query: OrderingQuery[Event],
) -> None:
    """The walk has no clock, so a revision cannot give the vendor more time."""
    prefix = replay(ONE_VENDOR_MODEL, _FIX_NOT_READY)
    active = prefix.then(active_start(ONE_VENDOR_MODEL, prefix.state))
    assert ChanceValues(ONE_VENDOR_MODEL, query).change(active, _RP) == 0


def _slowed_prefix(history: tuple[Event, ...]) -> WalkPrefix[_Tagged, Event]:
    """The slowed walk's prefix after *history*, every copy number 0."""
    plain = replay(ONE_VENDOR_MODEL, history)
    return WalkPrefix(_Tagged(plain.state, 0), plain.history)


def test_a_slowed_publication_credits_the_embargo() -> None:
    """With publication twice as slow under an embargo, an embargo start raises ``D ≺ P``.

    This is the protection the issue asks for, in a model that is not a
    chance baseline.  Rejecting the embargo now lowers ``D ≺ P``.
    """
    model = _SlowedPublication(2)
    prefix = _slowed_prefix(_FIX_READY)
    plain_start = active_start(ONE_VENDOR_MODEL, prefix.state.state)
    start = Step(plain_start.event, _Tagged(plain_start.state, 0))
    values = ChanceValues(model, ordering(_D, _P))
    assert values.change(prefix, start) == Fraction(4, 187)
    assert values.change(prefix, _ER) == Fraction(-4, 561)


_EX_OWN_BEFORE_P = desideratum_by_notation(r"$\evExOwn \prec \evP$")
_E_BEFORE_P = desideratum_by_notation(r"$\evE \prec \evP$")


@pytest.mark.parametrize("desideratum", [_EX_OWN_BEFORE_P, _E_BEFORE_P])
def test_no_slowdown_is_the_indifference_walk(
    desideratum: Desideratum,
) -> None:
    """At a slowdown of one, the slowed walk gives each desideratum its baseline."""
    assert frequency(_SlowedPublication(1), desideratum.query) == baseline(
        desideratum
    )


@pytest.mark.parametrize(
    ("slowdown", "expected"),
    [(1, Fraction(2, 115)), (2, Fraction(4, 207)), (4, Fraction(8, 391))],
)
def test_a_slowed_publication_raises_the_kept_embargo_baseline(
    slowdown: int, expected: Fraction
) -> None:
    """The slower publication is, the likelier ``Ex_own ≺ P`` is by chance.

    The baseline depends on a weight the state model does not give, and
    the desideratum that measures a kept embargo reads it.
    """
    model = _SlowedPublication(slowdown)
    assert frequency(model, _EX_OWN_BEFORE_P.query) == expected


@pytest.mark.parametrize("slowdown", [1, 2, 4])
def test_a_slowed_publication_leaves_e_before_p_alone(slowdown: int) -> None:
    """Before an embargo starts, nothing is slowed, so ``E ≺ P`` keeps its baseline."""
    model = _SlowedPublication(slowdown)
    assert frequency(model, _E_BEFORE_P.query) == Fraction(2, 23)
