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

from vultron.core.states.cs import CS_d, CS_vf
from vultron.core.states.cs_invariants import CSEvent, cs_from_dimensions
from vultron.core.states.em import EM, EM_EMBARGO_ACTIVE
from vultron.measure.baselines.desiderata import (
    JOINT_TO_CS,
    ORIGINAL,
    Desideratum,
    ModelName,
)
from vultron.measure.baselines.joint import (
    ONE_VENDOR_MODEL,
    TWO_VENDOR_MODEL,
    Event,
    EventKind,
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
)

_K = EventKind
_V, _VA, _AC = Event(_K.V, 1), Event(_K.VALIDATED, 1), Event(_K.ACCEPTED, 1)
_F, _D, _P = Event(_K.F, 1), Event(_K.D, 1), Event(_K.P)
_E, _EP, _ER = (
    Event(_K.EMBARGO_START),
    Event(_K.EMBARGO_PROPOSED),
    Event(_K.EMBARGO_REJECTED),
)
_RP, _EX_OWN = Event(_K.REVISION_PROPOSED), Event(_K.EXIT_OWN_TERMS)

#: The steps that move the embargo and nothing else.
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
    """The one-vendor model, with public awareness *slowdown* times less likely under an active embargo.

    While the embargo is active, each step other than public awareness is
    given *slowdown* copies, each to the same joint state with a different
    copy number, and public awareness keeps one.  The indifference walk over
    the copies then takes public awareness with one *slowdown*-th of the
    weight of each other step.  The copy number changes no step, so the
    copies of a state have the same future.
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


def _start_active(
    prefix: WalkPrefix[JointState, Event],
) -> Step[JointState, Event]:
    """The step that starts the embargo as ``ACTIVE`` from *prefix*."""
    (step,) = [
        s
        for s in ONE_VENDOR_MODEL.steps(prefix.state)
        if s.event == _E and s.state.em is EM.ACTIVE
    ]
    return step


def _happened(state: JointState, event: CSEvent) -> bool:
    """Whether vendor 1's case-state *event* has occurred in *state*."""
    vendor = state.vendors[0]
    projection = cs_from_dimensions(vendor.vf, vendor.d, state.pxa)
    return projection.name["VFDPXA".index(event.value)].isupper()


def _open_prefixes(
    desideratum: Desideratum,
) -> list[WalkPrefix[JointState, Event]]:
    """A prefix at each reachable one-vendor state where neither ordered event has occurred.

    The history is empty, which is exact there: the query remembers only
    its ordered events, and neither has occurred.
    """
    (order,) = desideratum.query.orderings
    events = (JOINT_TO_CS[order.before], JOINT_TO_CS[order.after])
    return [
        WalkPrefix(state)
        for state in reachable_states(ONE_VENDOR_MODEL)
        if not any(_happened(state, e) for e in events)
    ]


def test_happened_reads_the_vendor_projection() -> None:
    """The helper the sweep relies on reads each event from the state."""
    prefix = replay(ONE_VENDOR_MODEL, _FIX_READY)
    assert prefix.state.vendors[0].vf is CS_vf.VF
    assert prefix.state.vendors[0].d is CS_d.d
    assert _happened(prefix.state, CSEvent.V)
    assert _happened(prefix.state, CSEvent.F)
    assert not _happened(prefix.state, CSEvent.D)
    assert not _happened(prefix.state, CSEvent.P)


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
    values = ChanceValues(ONE_VENDOR_MODEL, desideratum.query)
    checked = 0
    for prefix in _open_prefixes(desideratum):
        for step in ONE_VENDOR_MODEL.steps(prefix.state):
            if step.event.kind in _EM_KINDS:
                checked += 1
                assert values.change(prefix, step) == 0, (prefix, step)
    assert checked > 0


def test_no_embargo_step_changes_d_before_p_for_two_vendors() -> None:
    """The two-vendor model gives each embargo step a change of zero in ``D_1 ≺ P``."""
    values = ChanceValues(TWO_VENDOR_MODEL, ordering(_D, _P))
    checked = 0
    for state in reachable_states(TWO_VENDOR_MODEL):
        if _happened(state, CSEvent.D) or _happened(state, CSEvent.P):
            continue
        for step in TWO_VENDOR_MODEL.steps(state):
            if step.event.kind in _EM_KINDS:
                checked += 1
                assert values.change(WalkPrefix(state), step) == 0, (
                    state,
                    step,
                )
    assert checked > 0


def test_move_advice_reads_d_before_p_from_a_model_with_no_embargo() -> None:
    """``D ≺ P`` takes its chance from the six-event model, which has no embargo."""
    (d_before_p,) = [
        d for d in ORIGINAL if d.query.orderings == (Ordering(_D, _P),)
    ]
    assert d_before_p.model is ModelName.CASE_STATE


@pytest.mark.parametrize(
    ("history", "plain", "kept"),
    [
        (_FIX_READY, Fraction(1, 3), Fraction(4, 9)),
        (_FIX_NOT_READY, Fraction(1, 9), Fraction(1, 6)),
    ],
    ids=["fix ready", "fix not ready"],
)
def test_a_kept_embargo_protects_d_before_p(
    history: tuple[Event, ...], plain: Fraction, kept: Fraction
) -> None:
    """Read among the walks that keep it, an embargo start raises ``D ≺ P``.

    Unread that way, starting the embargo and rejecting it give the same
    value.  The walk keeps the embargo one time in five.
    """
    prefix = replay(ONE_VENDOR_MODEL, history)
    started = prefix.then(_start_active(prefix))
    rejected = prefix.then(
        next(s for s in ONE_VENDOR_MODEL.steps(prefix.state) if s.event == _ER)
    )
    values = ChanceValues(ONE_VENDOR_MODEL, ordering(_D, _P))
    assert values.at(started) == values.at(rejected) == plain

    reading = ChanceValues(ONE_VENDOR_MODEL, _kept(_D, _P)).reading(started)
    assert reading.value == kept
    assert kept > plain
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
    active = prefix.then(_start_active(prefix))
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
    plain_start = _start_active(replay(ONE_VENDOR_MODEL, _FIX_READY))
    start = Step(plain_start.event, _Tagged(plain_start.state, 0))
    values = ChanceValues(model, ordering(_D, _P))
    assert values.change(prefix, start) == Fraction(4, 187)
    assert values.change(prefix, _ER) == Fraction(-4, 561)


@pytest.mark.parametrize(
    ("slowdown", "baseline"),
    [(1, Fraction(2, 115)), (2, Fraction(4, 207)), (4, Fraction(8, 391))],
)
def test_a_slowed_publication_raises_the_kept_embargo_baseline(
    slowdown: int, baseline: Fraction
) -> None:
    """The slower publication is, the likelier ``Ex_own ≺ P`` is by chance.

    The baseline depends on a weight the state model does not give, and
    the desideratum that measures a kept embargo reads it.
    """
    model = _SlowedPublication(slowdown)
    assert frequency(model, ordering(_EX_OWN, _P)) == baseline


def test_a_slowed_publication_leaves_e_before_p_alone() -> None:
    """Before an embargo starts, nothing is slowed, so ``E ≺ P`` keeps its baseline."""
    assert frequency(_SlowedPublication(2), ordering(_E, _P)) == frequency(
        ONE_VENDOR_MODEL, ordering(_E, _P)
    )
