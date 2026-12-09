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

"""The vendor's completion goal over the one-vendor walk (ADR-0229).

Each completion event comes no later than the vendor's close, counting only
the completion events the history contains: an ordering scoped to the
histories holding its first event (:attr:`Ordering.if_before_occurs`).
"""

from fractions import Fraction

import pytest

from test.measure.baselines.walk_steps import active_start
from vultron.measure.baselines import (
    ONE_VENDOR_MODEL,
    VENDOR_COMPLETION,
    VENDOR_COMPLETION_EVENTS,
    Event,
    EventKind,
    JointState,
    ModelName,
    Theme,
    VendorDesideratum,
    WalkPrefix,
    baseline,
    outcome_change,
    scope_desiderata,
)
from vultron.measure.baselines.desiderata import joint_values
from vultron.measure.baselines.walk import (
    Ordering,
    OrderingQuery,
    Step,
    find_step,
    frequency,
    settled_by_history,
)
from vultron.measure.scoring import scope_parts
from vultron.measure.standing import DesideratumStatus, desideratum_status

_K = EventKind
_V, _VA, _AC = Event(_K.V, 1), Event(_K.VALIDATED, 1), Event(_K.ACCEPTED, 1)
_F, _D, _C = Event(_K.F, 1), Event(_K.D, 1), Event(_K.CLOSED, 1)
_P, _X, _A = Event(_K.P), Event(_K.X), Event(_K.A)
_EP, _E = Event(_K.EMBARGO_PROPOSED), Event(_K.EMBARGO_START)
_EX_OWN = Event(_K.EXIT_OWN_TERMS)
_KEY = VendorDesideratum(VENDOR_COMPLETION, 1)

type _Prefix = WalkPrefix[JointState, Event]


class _Chain:
    """``b`` first; then ``a`` or the end, each half the time."""

    initial = 0

    def steps(self, state: int) -> tuple[Step[int, str], ...]:
        if state == 0:
            return (Step("b", 1),)
        if state == 1:
            return (Step("a", 2), Step("stop", 3))
        return ()


def _prefix(*steps: Event) -> _Prefix:
    """The walk after *steps*; an embargo start starts it as ``ACTIVE``."""
    prefix: _Prefix = WalkPrefix(ONE_VENDOR_MODEL.initial)
    for event in steps:
        step = (
            active_start(ONE_VENDOR_MODEL, prefix.state)
            if event == _E
            else find_step(ONE_VENDOR_MODEL, prefix.state, event)
        )
        prefix = prefix.then(step)
    return prefix


def _settled(prefix: _Prefix) -> bool | None:
    return settled_by_history(VENDOR_COMPLETION.query, prefix.history)


# ---------------------------------------------------------------------------
# The scoped ordering
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-10-005")
@pytest.mark.parametrize(
    ("history", "broken"),
    [
        ((), False),  # neither occurs
        (("a",), False),  # the first alone
        (("b",), False),  # the second alone: the first is outside scope
        (("a", "b"), False),  # in order
        (("ab",), False),  # a tie
        (("b", "a"), True),  # the first after the second
    ],
    ids=["neither", "a", "b", "a-b", "tie", "b-a"],
)
def test_a_scoped_ordering_breaks_only_when_its_first_event_comes_after(
    history: tuple[str, ...], broken: bool
) -> None:
    """``a ≺ b`` scoped to histories holding ``a`` is the plain reading with
    a history that never holds ``a`` left out (ADR-0229)."""
    query = OrderingQuery((Ordering("a", "b", if_before_occurs=True),))
    steps = [frozenset(step) for step in history]
    assert (settled_by_history(query, steps) is False) is broken


def test_a_plain_ordering_still_breaks_on_its_second_event_alone() -> None:
    query = OrderingQuery((Ordering("a", "b"),))
    assert settled_by_history(query, [frozenset("b")]) is False


@pytest.mark.spec("CEH-10-005")
def test_a_scoped_ordering_has_the_chance_of_the_first_event_not_following() -> (
    None
):
    """On a chain that takes ``b`` and then may take ``a`` (half the time),
    the plain ordering fails always and the scoped one half the time."""
    model = _Chain()
    plain = OrderingQuery((Ordering("a", "b"),))
    scoped = OrderingQuery((Ordering("a", "b", if_before_occurs=True),))
    assert frequency(model, plain) == 0
    assert frequency(model, scoped) == Fraction(1, 2)


# ---------------------------------------------------------------------------
# The vendor's goal (AC-1)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-11-004")
def test_the_vendors_goal_is_an_end_desideratum_with_a_one_vendor_baseline() -> (
    None
):
    assert VENDOR_COMPLETION in scope_desiderata()
    assert VENDOR_COMPLETION in scope_parts().end
    assert VENDOR_COMPLETION.theme is Theme.HANDLING
    assert VENDOR_COMPLETION.model is ModelName.ONE_VENDOR
    assert baseline(VENDOR_COMPLETION) == Fraction(1663, 2304)
    assert all(
        o.if_before_occurs and o.after == _C
        for o in VENDOR_COMPLETION.query.orderings
    )
    assert {o.before for o in VENDOR_COMPLETION.query.orderings} == set(
        VENDOR_COMPLETION_EVENTS
    )


@pytest.mark.spec("CEH-11-003")
def test_neither_a_public_exploit_nor_attacks_is_a_completion_event() -> None:
    assert not {_X, _A} & set(VENDOR_COMPLETION_EVENTS)


def test_a_close_after_every_completion_event_meets_the_goal() -> None:
    prefix = _prefix(_EP, _E, _V, _VA, _AC, _F, _EX_OWN, _P, _C)
    assert _settled(prefix) is True


def test_a_close_before_a_completion_event_that_comes_later_breaks_it() -> (
    None
):
    prefix = _prefix(_V, _VA, _AC, _F, _C, _P)
    assert _settled(prefix) is False


def test_a_close_before_an_optional_event_that_never_occurs_meets_it() -> None:
    """No embargo ever starts once the public is aware, so its exit never
    comes: the close before it breaks nothing.  The walk reads it met in
    every future.  The status stays in play: SHD-03-006 reads a desideratum
    met only from its history, and the history has not settled it."""
    prefix = _prefix(_V, _VA, _AC, _F, _P, _C)
    assert _settled(prefix) is None
    reading = joint_values(ModelName.ONE_VENDOR, VENDOR_COMPLETION.query)
    at_close = reading.reading(prefix)
    assert at_close.value == 1
    assert desideratum_status(at_close) is DesideratumStatus.IN_PLAY


def test_a_close_while_an_embargo_is_active_breaks_it() -> None:
    """The fix is ready and the vendor closes under the embargo, as it may
    once it announces its close (RMB-14-003): the exit still follows the
    close, so every future breaks the goal."""
    closed = _prefix(_EP, _E, _V, _VA, _AC, _F, _C)
    assert _settled(closed) is None
    reading = joint_values(ModelName.ONE_VENDOR, VENDOR_COMPLETION.query)
    assert reading.reading(closed).value == 0
    exited = closed.then(find_step(ONE_VENDOR_MODEL, closed.state, _EX_OWN))
    assert _settled(exited) is False


def test_a_close_before_an_exploit_or_attacks_meets_it() -> None:
    prefix = _prefix(_V, _VA, _AC, _F, _P, _C, _X, _A)
    assert _settled(prefix) is not False


def test_a_report_never_closed_meets_it() -> None:
    prefix = _prefix(_V, _VA, _AC, _P, _X, _A)
    assert _settled(prefix) is not False


# ---------------------------------------------------------------------------
# Move advice (AC-3)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-11-004")
def test_closing_while_a_completion_event_is_possible_has_a_negative_shift() -> (
    None
):
    """Accepted with no fix ready and nothing public: the fix and public
    awareness can still come after a close."""
    prefix = _prefix(_V, _VA, _AC)
    assert outcome_change(prefix, _C)[_KEY] < 0


@pytest.mark.spec("CEH-11-004")
def test_closing_once_every_completion_event_has_occurred_shifts_nothing() -> (
    None
):
    prefix = _prefix(_EP, _E, _V, _VA, _AC, _F, _EX_OWN, _P)
    assert outcome_change(prefix, _C)[_KEY] == 0


def test_a_deployment_is_not_scored_by_the_walk() -> None:
    """No walk ends before the model's D, and a vendor's deployment is read
    only for a Deployer, so the walk leaves it to the path preferences."""
    assert _D not in VENDOR_COMPLETION_EVENTS
