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
histories holding its first event (:attr:`Ordering.if_before_occurs`).  The
goal is two desiderata: the vendor's own events, which need its awareness,
and the case's events, scoped to the histories in which the vendor learned
of the vul before the public (:attr:`OrderingQuery.given_orderings`).
"""

from fractions import Fraction

import pytest

import vultron.measure.baselines.implication_search as search_module
from test.measure.baselines.walk_steps import active_start
from vultron.measure.baselines import (
    DEPLOYER_OWN_COMPLETION,
    DEPLOYER_OWN_COMPLETION_EVENTS,
    ONE_VENDOR_MODEL,
    PUBLIC_COMPLETION,
    PUBLIC_COMPLETION_EVENTS,
    VENDOR_LEARNED_FIRST,
    VENDOR_OWN_COMPLETION,
    VENDOR_OWN_COMPLETION_EVENTS,
    Desideratum,
    Event,
    EventKind,
    JointState,
    ModelName,
    Theme,
    VendorDesideratum,
    VendorPath,
    WalkPrefix,
    baseline,
    desiderata_readings,
    implications,
    implies,
    join_queries,
    outcome_change,
    scope_desiderata,
    vendor_desiderata,
)
from vultron.measure.baselines.catalog import Query
from vultron.measure.baselines.defenses import defenses_for
from vultron.measure.baselines.desiderata import joint_model, joint_values
from vultron.measure.baselines.implication_search import _candidates
from vultron.measure.baselines.walk import (
    ChanceValues,
    Ordering,
    OrderingQuery,
    Step,
    find_step,
    frequency,
    left_scope,
    reachable_ends,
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
_OWN = VendorDesideratum(VENDOR_OWN_COMPLETION, 1)
_PUBLIC = VendorDesideratum(PUBLIC_COMPLETION, 1)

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


def _settled(
    prefix: _Prefix, desideratum: Desideratum = PUBLIC_COMPLETION
) -> bool | None:
    return settled_by_history(desideratum.query, prefix.history)


def _table(
    desideratum: Desideratum = PUBLIC_COMPLETION,
) -> ChanceValues[JointState, Event]:
    return joint_values(ModelName.ONE_VENDOR, desideratum.query)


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
# A strict ordering, and a scope of orderings
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-10-006")
@pytest.mark.parametrize(
    ("history", "broken"),
    [
        ((), False),
        (("a",), False),
        (("b",), True),
        (("a", "b"), False),
        (("ab",), True),  # a tie breaks a strict ordering
        (("b", "a"), True),
    ],
    ids=["neither", "a", "b", "a-b", "tie", "b-a"],
)
def test_a_strict_ordering_needs_its_first_event_in_an_earlier_step(
    history: tuple[str, ...], broken: bool
) -> None:
    query = OrderingQuery((Ordering("a", "b", strict=True),))
    steps = [frozenset(step) for step in history]
    assert (settled_by_history(query, steps) is False) is broken


def test_a_scoped_strict_ordering_breaks_on_a_tie_too() -> None:
    query = OrderingQuery(
        (Ordering("a", "b", if_before_occurs=True, strict=True),)
    )
    assert settled_by_history(query, [frozenset("ab")]) is False
    assert settled_by_history(query, [frozenset("b")]) is None


class _Fork:
    """``a`` or ``b`` first, each half the time, then the other.  After
    ``a`` first, ``c`` or the end, each half the time; after ``b`` first,
    always ``c``."""

    initial = "start"

    def steps(self, state: str) -> tuple[Step[str, str], ...]:
        nexts = {
            "start": (Step("a", "a"), Step("b", "b")),
            "a": (Step("b", "a-first"),),
            "b": (Step("a", "b-first"),),
            "a-first": (Step("c", "end"), Step("stop", "end")),
            "b-first": (Step("c", "end"),),
        }
        return nexts.get(state, ())


@pytest.mark.spec("CEH-10-006")
def test_a_scope_of_orderings_conditions_the_chance_on_that_order() -> None:
    """``c ≺ stop`` holds when ``c`` comes: three times in four over every
    walk, and half the time among the walks in which ``a`` came first."""
    model = _Fork()
    goal = Ordering("c", "stop")
    scoped = OrderingQuery((goal,), given_orderings=(Ordering("a", "b"),))
    assert frequency(model, OrderingQuery((goal,))) == Fraction(3, 4)
    assert frequency(model, scoped) == Fraction(1, 2)
    after_b = WalkPrefix("start").then(Step("b", "b"))
    reading = ChanceValues(model, scoped).reading(after_b)
    assert (reading.value, reading.entered, reading.settled) == (None, 0, None)
    assert left_scope(scoped, after_b.history)
    assert not left_scope(scoped, (frozenset("a"),))


@pytest.mark.spec("CEH-10-006")
def test_a_history_outside_the_scope_settles_nothing() -> None:
    """A broken scope ordering takes the query out of scope: the history
    neither meets nor breaks it, whatever its own orderings do."""
    query = OrderingQuery(
        (Ordering("c", "d"),), given_orderings=(Ordering("a", "b"),)
    )
    assert settled_by_history(query, [frozenset("b"), frozenset("d")]) is None
    assert settled_by_history(query, [frozenset("a"), frozenset("d")]) is False
    assert settled_by_history(query, [frozenset("a"), frozenset("c")]) is True
    assert settled_by_history(query, [frozenset("c")]) is None


@pytest.mark.spec("CEH-10-006")
def test_a_break_before_the_scope_is_entered_settles_nothing_yet() -> None:
    """A query ordering broken while a scope ordering is still undecided
    is not yet a break: a later step may leave the scope, and the answer
    never turns from broken to out of scope."""
    query = OrderingQuery(
        (Ordering("c", "d"),), given_orderings=(Ordering("a", "b"),)
    )
    assert settled_by_history(query, [frozenset("d")]) is None
    assert settled_by_history(query, [frozenset("d"), frozenset("b")]) is None
    assert settled_by_history(query, [frozenset("d"), frozenset("a")]) is False


def test_joined_queries_keep_each_scope_after_every_ordering() -> None:
    first = OrderingQuery(
        (Ordering("a", "b"),), given_orderings=(Ordering("x", "y"),)
    )
    second = OrderingQuery((Ordering("c", "d"),), frozenset({"g"}))
    joined = join_queries((first, second))
    assert joined.tracked == (
        Ordering("a", "b"),
        Ordering("c", "d"),
        Ordering("x", "y"),
    )
    assert joined.given == frozenset({"g"})
    assert joined.every == frozenset({0, 1})
    assert joined.scope_indices == frozenset({2})


def test_a_query_implies_itself_with_a_scope_of_orderings() -> None:
    query = PUBLIC_COMPLETION.query
    assert implies(ONE_VENDOR_MODEL, query, query)


def _implies_by_every_end(stronger: Query, weaker: Query) -> bool:
    """Whether *stronger* implies *weaker*, read from every end the full
    walk reaches, each remembering every watched event: the search the
    witness walks and the outcome walk stand in for."""
    model = joint_model(
        ModelName.ONE_VENDOR, defenses_for(stronger.watched | weaker.watched)
    )
    joined = join_queries((stronger, weaker))
    return not any(
        joined.entered(seen, met)
        and stronger.every <= met
        and not joined.every <= met
        for seen, met in reachable_ends(model, joined)
    )


@pytest.mark.spec("CEH-10-006")
@pytest.mark.parametrize(
    "completion",
    [VENDOR_OWN_COMPLETION, DEPLOYER_OWN_COMPLETION, PUBLIC_COMPLETION],
    ids=["own", "deployer-own", "public"],
)
def test_the_implication_search_reads_a_completion_goals_scope(
    completion: Desideratum,
) -> None:
    """The search's witness walks and its outcome walk read the scope of
    orderings and the orderings scoped to their left side as the full
    walk does, so no pair with a completion desideratum is refuted or
    found falsely."""
    for _, query in _candidates():
        for stronger, weaker in (
            (completion.query, query),
            (query, completion.query),
        ):
            assert search_module._implies(
                stronger, weaker
            ) == _implies_by_every_end(stronger, weaker), (stronger, weaker)


def test_the_only_implication_of_a_completion_goal_is_its_own_parts() -> None:
    """A deploying vendor's own goal holds a non-deploying one's, and the
    public part, scoped to the vendor learning first, is implied by none
    and implies none, so the scope keeps both parts."""
    completion = {
        VENDOR_OWN_COMPLETION,
        DEPLOYER_OWN_COMPLETION,
        PUBLIC_COMPLETION,
    }
    pairs = {
        (i.stronger, i.weaker, i.equivalent)
        for i in implications()
        if {i.stronger, i.weaker} & completion
    }
    assert pairs == {(DEPLOYER_OWN_COMPLETION, VENDOR_OWN_COMPLETION, False)}
    for deployer, own in (
        (False, VENDOR_OWN_COMPLETION),
        (True, DEPLOYER_OWN_COMPLETION),
    ):
        held = [d for d in scope_desiderata(deployer) if d in completion]
        assert held == [own, PUBLIC_COMPLETION]


# ---------------------------------------------------------------------------
# The vendor's goal (AC-1)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-13-004")
@pytest.mark.parametrize(
    ("deployer", "own"),
    [(False, VENDOR_OWN_COMPLETION), (True, DEPLOYER_OWN_COMPLETION)],
    ids=["vendor", "vendor-and-deployer"],
)
def test_the_vendors_goal_is_two_end_desiderata_with_one_vendor_baselines(
    deployer: bool, own: Desideratum
) -> None:
    held = scope_desiderata(deployer)
    assert own in held
    assert PUBLIC_COMPLETION in held
    other = (
        DEPLOYER_OWN_COMPLETION
        if own is VENDOR_OWN_COMPLETION
        else (VENDOR_OWN_COMPLETION)
    )
    assert other not in held
    for desideratum in (own, PUBLIC_COMPLETION):
        assert desideratum in scope_parts(deployer).end
        assert desideratum.theme is Theme.HANDLING
        assert desideratum.model is ModelName.ONE_VENDOR
        assert all(
            o.if_before_occurs and o.after == _C
            for o in desideratum.query.orderings
        )


def test_the_completion_baselines() -> None:
    """A deploying vendor's own goal is likelier to break: the walk always
    reaches ``D``, and a close can come before it."""
    assert baseline(VENDOR_OWN_COMPLETION) == Fraction(13, 16)
    assert baseline(DEPLOYER_OWN_COMPLETION) == Fraction(23, 32)
    assert baseline(PUBLIC_COMPLETION) == Fraction(17, 24)


def test_the_completion_events_are_split_by_whether_they_need_the_vendor() -> (
    None
):
    """The vendor's own events need its awareness, so they need no scope
    beyond their occurrence; the case's do not, so their desideratum is
    scoped to the vendor learning first."""
    assert {o.before for o in VENDOR_OWN_COMPLETION.query.orderings} == set(
        VENDOR_OWN_COMPLETION_EVENTS
    )
    assert {o.before for o in DEPLOYER_OWN_COMPLETION.query.orderings} == set(
        DEPLOYER_OWN_COMPLETION_EVENTS
    )
    assert {o.before for o in PUBLIC_COMPLETION.query.orderings} == set(
        PUBLIC_COMPLETION_EVENTS
    )
    assert VENDOR_OWN_COMPLETION.query.given_orderings == ()
    assert PUBLIC_COMPLETION.query.given_orderings == (VENDOR_LEARNED_FIRST,)
    assert Ordering(_V, _P, strict=True) == VENDOR_LEARNED_FIRST


@pytest.mark.spec("CEH-13-003")
def test_neither_a_public_exploit_nor_attacks_is_a_completion_event() -> None:
    events = {*DEPLOYER_OWN_COMPLETION_EVENTS, *PUBLIC_COMPLETION_EVENTS}
    assert not {_X, _A} & events


def test_a_close_after_every_completion_event_meets_the_goal() -> None:
    prefix = _prefix(_EP, _E, _V, _VA, _AC, _F, _EX_OWN, _P, _C)
    assert _settled(prefix) is True
    assert _settled(prefix, VENDOR_OWN_COMPLETION) is True


def test_a_close_before_a_completion_event_that_comes_later_breaks_it() -> (
    None
):
    prefix = _prefix(_V, _VA, _AC, _F, _C, _P)
    assert _settled(prefix) is False


def test_a_close_before_its_fix_breaks_its_own_goal() -> None:
    """The vendor closes with no fix: every walk from there still reaches
    a fix, which breaks the vendor's own goal when it comes."""
    closed = _prefix(_V, _VA, _AC, _C)
    assert _settled(closed, VENDOR_OWN_COMPLETION) is None
    assert _table(VENDOR_OWN_COMPLETION).at(closed) == 0


def test_a_close_before_an_optional_event_that_never_occurs_meets_it() -> None:
    """No embargo ever starts once the public is aware, so its exit never
    comes: the close before it breaks nothing.  The walk reads it met in
    every future.  The status stays in play: SHD-03-006 reads a desideratum
    met only from its history, and the history has not settled it."""
    prefix = _prefix(_V, _VA, _AC, _F, _P, _C)
    assert _settled(prefix) is None
    at_close = _table().reading(prefix)
    assert at_close.value == 1
    assert desideratum_status(at_close) is DesideratumStatus.IN_PLAY


def test_a_close_while_an_embargo_is_active_breaks_it() -> None:
    """The fix is ready and the vendor closes under the embargo, as it may
    once it announces its close (RMB-14-003): the exit still follows the
    close, so every future breaks the goal."""
    closed = _prefix(_EP, _E, _V, _VA, _AC, _F, _C)
    assert _settled(closed) is None
    assert _table().reading(closed).value == 0
    exited = closed.then(find_step(ONE_VENDOR_MODEL, closed.state, _EX_OWN))
    assert _settled(exited) is False


def test_a_close_before_an_exploit_or_attacks_meets_it() -> None:
    prefix = _prefix(_V, _VA, _AC, _F, _P, _C, _X, _A)
    assert _settled(prefix) is not False


def test_a_report_never_closed_meets_it() -> None:
    prefix = _prefix(_V, _VA, _AC, _P, _X, _A)
    assert _settled(prefix) is not False


def test_a_public_aware_before_the_vendor_leaves_the_case_goal() -> None:
    """The public learns before the vendor, so the vendor's close comes
    after public awareness by necessity: the case's completion goal no
    longer applies, and earns the vendor neither credit nor blame."""
    prefix = _prefix(_P)
    reading = _table().reading(prefix)
    assert (reading.value, reading.entered, reading.settled) == (None, 0, None)
    assert desideratum_status(reading) is DesideratumStatus.NO_LONGER_APPLIES
    assert _table(VENDOR_OWN_COMPLETION).reading(prefix).value == Fraction(
        13, 16
    )


# ---------------------------------------------------------------------------
# Telling an unaware vendor costs neither part anything
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "desideratum",
    [VENDOR_OWN_COMPLETION, DEPLOYER_OWN_COMPLETION, PUBLIC_COMPLETION],
    ids=["own", "own-deployer", "public"],
)
def test_a_notice_leaves_each_completion_value_at_its_chance_value(
    desideratum: Desideratum,
) -> None:
    """From the start, the vendor unaware: the value after the notice equals
    the value before it, the chance value."""
    start: _Prefix = WalkPrefix(ONE_VENDOR_MODEL.initial)
    notified = _prefix(_V)
    table = _table(desideratum)
    assert table.at(notified) == table.at(start) == baseline(desideratum)


# ---------------------------------------------------------------------------
# A vendor that also deploys
# ---------------------------------------------------------------------------


def _deployer_prefix(*steps: Event) -> _Prefix:
    """:func:`_prefix`, its vendor one that also deploys."""
    prefix = _prefix(*steps)
    (path,) = prefix.state.vendors
    state = prefix.state._replace(vendors=(path._replace(deployer=True),))
    return WalkPrefix(state, prefix.history)


def test_a_deploying_vendor_reads_its_deployment_in_its_own_goal() -> None:
    """The fix ready and the vendor closes before deploying: a vendor that
    deploys breaks its own goal by the later deployment; one that does not
    meets its own goal."""
    vendor = _prefix(_V, _VA, _AC, _F, _C)
    deployer = _deployer_prefix(_V, _VA, _AC, _F, _C)
    own = desiderata_readings(vendor)
    assert own[_OWN].settled is True
    deploys = desiderata_readings(deployer)
    key = VendorDesideratum(DEPLOYER_OWN_COMPLETION, 1)
    assert _OWN not in deploys
    assert deploys[key].value == 0
    after = deployer.then(find_step(ONE_VENDOR_MODEL, deployer.state, _D))
    assert settled_by_history(key.desideratum.query, after.history) is False


def test_each_vendor_takes_the_own_goal_that_fits_it() -> None:
    every = vendor_desiderata(2, frozenset({2}))
    own = {(k.desideratum, k.vendor) for k in every}
    assert (VENDOR_OWN_COMPLETION, 1) in own
    assert (DEPLOYER_OWN_COMPLETION, 1) not in own
    assert (DEPLOYER_OWN_COMPLETION, 2) in own
    assert (VENDOR_OWN_COMPLETION, 2) not in own


def test_a_vendor_path_does_not_deploy_by_default() -> None:
    (path,) = ONE_VENDOR_MODEL.initial.vendors
    assert path == VendorPath(path.rm, path.vf, path.d, path.accepted)
    assert path.deployer is False


# ---------------------------------------------------------------------------
# Move advice (AC-3)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-13-004")
def test_closing_while_a_completion_event_is_possible_has_a_negative_shift() -> (
    None
):
    """Accepted with no fix ready and nothing public: the fix and public
    awareness can still come after a close."""
    prefix = _prefix(_V, _VA, _AC)
    changes = outcome_change(prefix, _C)
    assert changes[_OWN] < 0
    assert changes[_PUBLIC] < 0


@pytest.mark.spec("CEH-13-004")
def test_closing_once_every_completion_event_has_occurred_shifts_nothing() -> (
    None
):
    prefix = _prefix(_EP, _E, _V, _VA, _AC, _F, _EX_OWN, _P)
    changes = outcome_change(prefix, _C)
    assert changes[_OWN] == changes[_PUBLIC] == 0
