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

"""The exact indifference walk on small hand-built models (ADR-0182)."""

from collections.abc import Callable
from fractions import Fraction
from typing import NamedTuple

import pytest

import vultron.measure.baselines.walk.solver as solver_module
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.errors import VultronInvalidStateTransitionError
from vultron.measure.baselines.events import EmbargoEnd, Event, EventKind
from vultron.measure.baselines.joint import (
    ONE_VENDOR_MODEL,
    JointModel,
    JointState,
    VendorPath,
)
from vultron.measure.baselines.walk import (
    ChanceReading,
    ChanceValues,
    ExpectedCounts,
    FirstOf,
    Ordering,
    OrderingQuery,
    Step,
    WalkNeverEndsError,
    WalkPrefix,
    WeightedQuery,
    difference,
    expected_counts,
    expected_outcome,
    find_step,
    frequency,
    implies,
    join_queries,
    model_size,
    ordering,
    outcome_bounds,
    reachable_ends,
    reachable_outcomes,
    reachable_states,
    replay,
    take_step,
)


class _Graph(NamedTuple):
    """A model given as ``state -> ((event, next, also), ...)``."""

    start: str
    edges: dict[str, tuple[tuple[str, str, frozenset[str]], ...]]

    @property
    def initial(self) -> str:
        return self.start

    def steps(self, state: str) -> tuple[Step[str, str], ...]:
        return tuple(
            Step(event, dest, also)
            for event, dest, also in self.edges.get(state, ())
        )


_NONE: frozenset[str] = frozenset()

# From s, a or b first, each with 1/2; then the other.
_FORK = _Graph(
    "s",
    {
        "s": (("a", "A", _NONE), ("b", "B", _NONE)),
        "A": (("b", "end", _NONE),),
        "B": (("a", "end", _NONE),),
    },
)

# From s, either loop back through t, or leave by x; leaving by y needs t.
#   s -> t (loop), s -> x-end ; t -> s (back), t -> y-end
_LOOP = _Graph(
    "s",
    {
        "s": (("go", "t", _NONE), ("x", "done", _NONE)),
        "t": (("back", "s", _NONE), ("y", "done-y", _NONE)),
    },
)


def test_an_acyclic_fork_gives_each_order_half() -> None:
    assert frequency(_FORK, ordering("a", "b")) == Fraction(1, 2)


def test_a_cycle_is_solved_exactly_not_sampled() -> None:
    # p = P(x before y) from s: p = 1/2 + 1/2 * (1/2 * p)  =>  p = 2/3.
    assert frequency(_LOOP, ordering("x", "y")) == Fraction(2, 3)


def test_an_ordering_holds_when_its_later_event_never_comes() -> None:
    # A walk leaving by y never meets x, and y ≺ x holds on it.
    assert frequency(_LOOP, ordering("y", "x")) == Fraction(1, 3)


def test_an_ordering_fails_only_when_its_later_event_comes_first() -> None:
    # back ≺ x breaks only on the walks that leave by x before any loop
    # (1/2); a walk that loops first meets it, and so does one that leaves
    # by y, in which neither occurs (ADR-0227).
    assert frequency(_LOOP, ordering("back", "x")) == Fraction(1, 2)


def test_events_of_one_step_are_simultaneous() -> None:
    model = _Graph("s", {"s": (("a", "end", frozenset({"b"})),)})
    assert frequency(model, ordering("a", "b")) == 1
    assert frequency(model, ordering("b", "a")) == 1


def _history(*steps: frozenset[str]) -> _Graph:
    """The one-walk model whose walk emits *steps*, in order, and ends."""
    edges = {
        f"s{i}": ((min(step), f"s{i + 1}", step - {min(step)}),)
        for i, step in enumerate(steps)
    }
    return _Graph("s0", edges)


def _met(model: _Graph, query: OrderingQuery[str]) -> bool:
    value = frequency(model, query)
    assert value in (0, 1), "a one-walk model meets a query or does not"
    return value == 1


@pytest.mark.spec("CEH-10-001")
@pytest.mark.parametrize(
    ("steps", "met"),
    [
        pytest.param(({"a"}, {"b"}), True, id="a-before-b"),
        pytest.param(({"a", "b"},), True, id="same-step"),
        pytest.param(({"a"}, {"c"}), True, id="a-only"),
        pytest.param(({"c"},), True, id="neither"),
        pytest.param(({"b"}, {"a"}), False, id="b-before-a"),
        pytest.param(({"b"},), False, id="b-only"),
    ],
)
def test_a_before_b_holds_unless_b_comes_first(
    steps: tuple[set[str], ...], met: bool
) -> None:
    """CEH-10-001: ``a ≺ b`` reads as ``¬(b ≺ a)``."""
    model = _history(*(frozenset(step) for step in steps))
    assert _met(model, ordering("a", "b")) is met


_FIX_OR_MITIGATION = FirstOf(frozenset({"f", "m"}))


def _credits(model: _Graph) -> int:
    """The credits ``f ≺ p`` and ``(f ∨ m) ≺ p`` give *model*'s one walk."""
    return sum(
        _met(model, ordering(before, "p"))
        for before in ("f", _FIX_OR_MITIGATION)
    )


@pytest.mark.spec("CEH-10-002")
@pytest.mark.parametrize(
    ("steps", "credits"),
    [
        pytest.param(({"f"}, {"p"}), 2, id="fix-first"),
        pytest.param(({"f"}, {"m"}, {"p"}), 2, id="fix-then-mitigation"),
        pytest.param(({"m"}, {"p"}), 1, id="mitigation-only"),
        pytest.param(({"m"}, {"p"}, {"f"}), 1, id="mitigation-then-late-fix"),
        pytest.param(({"p"},), 0, id="neither"),
    ],
)
def test_a_group_on_the_left_orders_its_first_member(
    steps: tuple[set[str], ...], credits: int
) -> None:
    """CEH-10-002: ``(f ∨ m) ≺ p`` keeps a fallback's credit."""
    model = _history(*(frozenset(step) for step in steps))
    assert _credits(model) == credits


@pytest.mark.spec("CEH-10-002")
def test_a_group_is_not_the_conjunction_of_its_members() -> None:
    # A mitigation first and a fix after p meets the group, and breaks the
    # conjunction f ≺ p ∧ m ≺ p, which asks that no member follow p.
    model = _history(frozenset({"m"}), frozenset({"p"}), frozenset({"f"}))
    conjunction = OrderingQuery((Ordering("f", "p"), Ordering("m", "p")))
    assert _met(model, ordering(_FIX_OR_MITIGATION, "p"))
    assert not _met(model, conjunction)


@pytest.mark.spec("CEH-10-004")
def test_the_implication_search_reads_a_tie_as_met() -> None:
    """The implication search reads the ends as the walk scores them: a
    tie meets ``a ≺ b``, so it implies nothing about ``x ≺ b`` when ``b``
    comes with no ``x``.  The strict reading broke the tie, and so found
    the implication vacuously."""
    tie = _history(frozenset({"a", "b"}))
    assert reachable_ends(tie, ordering("a", "b")) == {
        (frozenset({"a", "b"}), frozenset({0}))
    }
    assert not implies(tie, ordering("a", "b"), ordering("x", "b"))


@pytest.mark.spec("CEH-10-004")
def test_the_outcomes_name_the_given_events_seen_and_the_orderings_met() -> (
    None
):
    """Each end of :data:`_FORK` names the ``given`` events it saw, not every
    watched event, beside the orderings it met."""
    query = OrderingQuery(
        (Ordering("a", "b"), Ordering("b", "a")), frozenset({"a"})
    )
    assert reachable_outcomes(_FORK, query) == {
        (frozenset({"a"}), frozenset({0})),
        (frozenset({"a"}), frozenset({1})),
    }
    after_b = WalkPrefix("B", (frozenset({"b"}),))
    assert reachable_outcomes(_FORK, query, after_b) == {
        (frozenset({"a"}), frozenset({1}))
    }


def _bounds_by_ends(
    model: _Graph, terms: list[WeightedQuery[str]]
) -> tuple[Fraction, Fraction]:
    """The best and worst score, summed over every reachable end."""
    joined = join_queries(t.query for t in terms)
    scores = []
    for seen, met in reachable_ends(model, joined):
        total, start, scope_start = Fraction(0), 0, len(joined.orderings)
        for term in terms:
            span = set(range(start, start + len(term.query.orderings)))
            count = len(term.query.given_orderings)
            scope = set(range(scope_start, scope_start + count))
            start, scope_start = start + len(span), scope_start + count
            entered = term.query.given <= seen and scope <= met
            if not entered or span <= met:
                total += term.weight
        scores.append(total)
    return max(scores), min(scores)


# Queries the completion goal's readings rest on (ADR-0229): an ordering
# scoped to its left side occurring, a strict one, several such before one
# event, and a scope of orderings.
_SCOPED_QUERIES: tuple[OrderingQuery[str], ...] = (
    OrderingQuery((Ordering("a", "b", if_before_occurs=True),)),
    OrderingQuery((Ordering("a", "b", strict=True),)),
    OrderingQuery((Ordering("a", "b", if_before_occurs=True, strict=True),)),
    OrderingQuery(
        (Ordering("b", "a"),),
        given_orderings=(Ordering("a", "b", strict=True),),
    ),
    OrderingQuery(
        (
            Ordering("a", "x", if_before_occurs=True),
            Ordering("b", "x", if_before_occurs=True),
        ),
        given_orderings=(Ordering("a", "b"),),
    ),
)


@pytest.mark.spec("CEH-10-004")
@pytest.mark.parametrize(
    "model",
    [
        _FORK,
        _LOOP,
        _history(frozenset({"a", "b"})),
        _history(frozenset({"b"}), frozenset({"x"}), frozenset({"a"})),
    ],
    ids=["fork", "loop", "tie", "x-before-a"],
)
def test_the_outcome_bounds_are_the_best_and_worst_end(model: _Graph) -> None:
    """The bounds equal the best and worst score over every reachable end,
    a tie meets its ordering, and a term out of scope counts as met."""
    terms = [
        WeightedQuery(Fraction(1), ordering("a", "b")),
        WeightedQuery(Fraction(2), ordering("b", "a")),
        WeightedQuery(Fraction(4), ordering("x", "y", given={"y"})),
        WeightedQuery(
            Fraction(8),
            OrderingQuery((Ordering(FirstOf(frozenset({"go", "a"})), "x"),)),
        ),
        # Two orderings, judged at the end: met only when both are.
        WeightedQuery(
            Fraction(16),
            OrderingQuery(
                (Ordering("a", "b"), Ordering("x", "y")), frozenset()
            ),
        ),
        *(
            WeightedQuery(Fraction(2 ** (5 + i)), query)
            for i, query in enumerate(_SCOPED_QUERIES)
        ),
    ]
    assert tuple(outcome_bounds(model, terms)) == _bounds_by_ends(model, terms)


@pytest.mark.spec("CEH-10-005")
@pytest.mark.spec("CEH-10-006")
@pytest.mark.parametrize(
    "model",
    [
        _FORK,
        _LOOP,
        _history(frozenset({"a", "b"})),
        _history(frozenset({"b"}), frozenset({"x"}), frozenset({"a"})),
    ],
    ids=["fork", "loop", "tie", "x-before-a"],
)
@pytest.mark.parametrize("query", _SCOPED_QUERIES)
def test_the_outcomes_read_scoped_orderings_as_the_ends_do(
    model: _Graph, query: OrderingQuery[str]
) -> None:
    """The outcome walk, which forgets every decided ordering, reaches the
    ends the full walk does, a scope of orderings and the orderings scoped
    to their left side met and broken alike, so the implication search
    that reads it agrees with the walk's score."""
    by_ends = {
        (seen & query.given, met) for seen, met in reachable_ends(model, query)
    }
    assert reachable_outcomes(model, query) == by_ends


def test_the_outcome_bounds_of_a_walk_that_never_ends_are_refused() -> None:
    model = _Graph("s", {"s": (("a", "s", _NONE),)})
    with pytest.raises(WalkNeverEndsError):
        outcome_bounds(model, [WeightedQuery(Fraction(1), ordering("a", "b"))])


@pytest.mark.spec("CEH-10-002")
def test_a_group_member_tied_with_the_later_event_meets_it() -> None:
    model = _history(frozenset({"m", "p"}))
    assert _met(model, ordering(_FIX_OR_MITIGATION, "p"))


@pytest.mark.spec("CEH-10-002")
def test_a_group_watches_every_member() -> None:
    query = ordering(_FIX_OR_MITIGATION, "p")
    assert query.watched == {"f", "m", "p"}
    assert query.orderings[0].firsts == {"f", "m"}


@pytest.mark.spec("CEH-10-002")
@pytest.mark.parametrize("members", [frozenset(), frozenset({"f"})])
def test_a_group_of_fewer_than_two_events_is_refused(
    members: frozenset[str],
) -> None:
    with pytest.raises(ValueError, match="two events or more"):
        FirstOf(members)


def test_given_scopes_the_frequency_to_walks_meeting_it() -> None:
    # Among walks where y occurs, x never comes first.
    assert frequency(_LOOP, ordering("x", "y", given=["y"])) == 0
    assert frequency(_LOOP, ordering("go", "y", given=["y"])) == 1


def test_a_given_no_walk_meets_is_refused() -> None:
    with pytest.raises(ValueError, match="no walk"):
        frequency(_FORK, ordering("a", "b", given=["missing"]))


def test_a_walk_that_never_ends_is_refused() -> None:
    model = _Graph(
        "s",
        {
            "s": (("go", "t", _NONE), ("x", "done", _NONE)),
            "t": (("back", "u", _NONE),),
            "u": (("again", "t", _NONE),),
        },
    )
    with pytest.raises(WalkNeverEndsError):
        frequency(model, ordering("x", "go"))


def test_a_conjunction_needs_every_ordering() -> None:
    query = OrderingQuery((Ordering("a", "b"), Ordering("b", "a")))
    assert frequency(_FORK, query) == 0


def test_implies_finds_a_counterexample_or_none() -> None:
    assert implies(_LOOP, ordering("y", "x"), ordering("go", "x"))
    assert not implies(_LOOP, ordering("go", "x"), ordering("y", "x"))


def test_a_state_that_steps_to_itself_is_a_cycle() -> None:
    # From s, stay (back to s) or leave by x, each 1/2: "stay" happens on
    # every walk that stays at least once.
    model = _Graph("s", {"s": (("stay", "s", _NONE), ("x", "end", _NONE))})
    assert frequency(model, ordering("stay", "x")) == Fraction(1, 2)
    assert frequency(model, ordering("x", "stay")) == Fraction(1, 2)


def test_values_from_the_start_are_the_frequency() -> None:
    queries: list[OrderingQuery[str]] = [
        ordering("x", "y"),
        ordering("y", "x"),
        ordering("back", "x"),
    ]
    for query in queries:
        values = ChanceValues(_LOOP, query)
        assert values.at(WalkPrefix("s")) == frequency(_LOOP, query)


def test_a_value_from_inside_a_cycle_is_solved_there() -> None:
    # From t: back to s (then 2/3 as from the start) or y, each 1/2.
    values = ChanceValues(_LOOP, ordering("x", "y"))
    assert values.at(replay(_LOOP, ["go"])) == Fraction(1, 3)


# From s, loop with t or leave to u; from u, loop with w or end by y.
#   s <-> t, s -> u ; u <-> w, u -> y-end
_TWO_CYCLES = _Graph(
    "s",
    {
        "s": (("go", "t", _NONE), ("x", "u", _NONE)),
        "t": (("back", "s", _NONE), ("y", "done", _NONE)),
        "u": (("on", "w", _NONE), ("y", "done", _NONE)),
        "w": (("off", "u", _NONE), ("x", "done", _NONE)),
    },
)


def test_solving_from_mid_walk_first_leaves_the_start_value_exact() -> None:
    cases: list[tuple[_Graph, list[str], OrderingQuery[str]]] = [
        (_LOOP, ["go"], ordering("x", "y")),
        (_FORK, ["a"], ordering("a", "b")),
        # u's cycle is solved first; s's cycle then exits into it.
        (_TWO_CYCLES, ["x"], ordering("x", "y")),
    ]
    for model, events, query in cases:
        values = ChanceValues(model, query)
        values.at(replay(model, events))
        assert values.at(WalkPrefix(model.initial)) == frequency(model, query)


def test_a_cycle_whose_exit_was_solved_earlier_reads_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    starts: list[object] = []
    search: Callable[..., list[list[object]]] = (
        solver_module._strongly_connected
    )

    def counting(
        start: object, successors: Callable[[object], list[object]]
    ) -> list[list[object]]:
        components = search(start, successors)
        starts.append(start)
        # The second search stops at the solved u: w, inside u's cycle,
        # is never reached again.
        if len(starts) == 2:
            reached = {
                n.state
                for c in components
                for n in c
                if isinstance(n, solver_module._Node)
            }
            assert "u" in reached
            assert "w" not in reached
        return components

    monkeypatch.setattr(solver_module, "_strongly_connected", counting)
    values = ChanceValues(_TWO_CYCLES, ordering("x", "y"))
    # From u: y ends at once (x met first, so 1), or into w, whose x ends
    # it (1) — every walk from u meets x ≺ y.
    assert values.at(replay(_TWO_CYCLES, ["x"])) == 1
    from_start = values.at(WalkPrefix("s"))
    assert len(starts) == 2  # u first, then s
    assert from_start == frequency(_TWO_CYCLES, ordering("x", "y"))


def test_a_value_reads_what_the_history_already_settled() -> None:
    # Both walks stand at "end"; only the order the history took differs.
    values = ChanceValues(_FORK, ordering("a", "b"))
    assert values.at(replay(_FORK, ["a", "b"])) == 1
    assert values.at(replay(_FORK, ["b", "a"])) == 0
    assert values.at(replay(_FORK, ["a"])) == 1


def test_an_ended_walk_has_its_own_outcome_or_none_outside_its_scope() -> None:
    assert (
        ChanceValues(_LOOP, ordering("x", "y")).at(replay(_LOOP, ["x"])) == 1
    )
    scoped = ChanceValues(_LOOP, ordering("x", "y", given=["y"]))
    assert scoped.at(replay(_LOOP, ["x"])) is None
    assert scoped.at(replay(_LOOP, ["go", "y"])) == 0


def test_a_steps_change_is_the_value_after_minus_the_value_before() -> None:
    values = ChanceValues(_LOOP, ordering("x", "y"))
    start = WalkPrefix("s")
    assert values.change(start, "x") == 1 - Fraction(2, 3)
    assert values.change(start, "go") == Fraction(1, 3) - Fraction(2, 3)


def test_a_change_is_none_where_a_value_is_undefined() -> None:
    scoped = ChanceValues(_LOOP, ordering("x", "y", given=["y"]))
    assert scoped.change(WalkPrefix("s"), "x") is None
    assert difference(Fraction(1), None) is None
    assert difference(None, Fraction(1)) is None


def test_values_are_kept_between_lookups(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    searches: list[object] = []
    search: Callable[..., list[list[object]]] = (
        solver_module._strongly_connected
    )

    def counting(
        start: object, successors: Callable[[object], list[object]]
    ) -> list[list[object]]:
        searches.append(start)
        return search(start, successors)

    monkeypatch.setattr(solver_module, "_strongly_connected", counting)
    values = ChanceValues(_LOOP, ordering("x", "y"))
    values.at(WalkPrefix("s"))
    # t is reachable from s, so it was solved with it.
    assert values.at(replay(_LOOP, ["go"])) == Fraction(1, 3)
    values.at(WalkPrefix("s"))
    assert len(searches) == 1


def test_a_step_not_allowed_is_refused() -> None:
    with pytest.raises(
        VultronInvalidStateTransitionError, match="not allowed"
    ):
        find_step(_FORK, "s", "missing")
    with pytest.raises(
        VultronInvalidStateTransitionError, match="not allowed"
    ):
        ChanceValues(_FORK, ordering("a", "b")).change(WalkPrefix("A"), "a")


def test_a_step_named_twice_is_refused_as_ambiguous() -> None:
    model = _Graph("s", {"s": (("a", "t", _NONE), ("a", "u", _NONE))})
    with pytest.raises(VultronInvalidStateTransitionError, match="ambiguous"):
        replay(model, ["a"])


def test_a_prefix_records_each_steps_events_together() -> None:
    model = _Graph("s", {"s": (("a", "end", frozenset({"b"})),)})
    prefix = replay(model, ["a"])
    assert prefix == WalkPrefix("end", (frozenset({"a", "b"}),))
    assert ChanceValues(model, ordering("a", "b")).at(prefix) == 1
    assert ChanceValues(model, ordering("b", "a")).at(prefix) == 1


def test_a_step_given_whole_picks_one_of_an_ambiguous_event() -> None:
    model = _Graph("s", {"s": (("a", "t", _NONE), ("a", "u", _NONE))})
    to_u = Step("a", "u")
    assert take_step(model, "s", to_u) is to_u
    assert replay(model, [to_u]) == WalkPrefix("u", (frozenset({"a"}),))
    values = ChanceValues(model, ordering("a", "b"))
    assert values.change(WalkPrefix("s"), to_u) == 0


def test_a_step_given_whole_must_be_allowed() -> None:
    with pytest.raises(
        VultronInvalidStateTransitionError, match="not allowed"
    ):
        take_step(_FORK, "s", Step("a", "B"))


def test_a_reading_gives_the_scope_chance_and_the_expected_outcome() -> None:
    # Scoped to y.  From s: go to t or x (no y), each 1/2; from t: back to s
    # or y, each 1/2.  So P(y | s) = 1/2 · P(y | t) and P(y | t) =
    # 1/2 · P(y | s) + 1/2, giving 1/3 from s and 2/3 from t.  x never
    # precedes y on a walk that meets y, so the conditional value is 0, and
    # the expected outcome is 1 - entered: 2/3 from s, 1/3 from t.
    values = ChanceValues(_LOOP, ordering("x", "y", given=["y"]))
    start = values.reading(WalkPrefix("s"))
    assert start == ChanceReading(
        Fraction(0), Fraction(1, 3), Fraction(2, 3), None
    )
    mid = values.reading(replay(_LOOP, ["go"]))
    assert mid == ChanceReading(
        Fraction(0), Fraction(2, 3), Fraction(1, 3), None
    )
    assert values.at(WalkPrefix("s")) == start.value


def test_a_reading_says_what_the_history_has_already_settled() -> None:
    """x before y is met once x occurs first, broken once y does, and
    undecided while neither has; events cannot be undone, so either
    verdict holds at every later point."""
    values = ChanceValues(_LOOP, ordering("x", "y"))
    assert values.reading(WalkPrefix("s")).settled is None
    assert values.reading(replay(_LOOP, ["go"])).settled is None
    assert values.reading(replay(_LOOP, ["x"])).settled is True
    assert values.reading(replay(_LOOP, ["go", "y"])).settled is False


@pytest.mark.parametrize(("before", "after"), [("a", "b"), ("b", "a")])
def test_a_reading_settles_events_of_one_step_as_met(
    before: str, after: str
) -> None:
    """Events of one step are simultaneous, so neither came first: the
    history meets either order (ADR-0227), as the walk scores it."""
    model = _Graph("s", {"s": (("a", "end", frozenset({"b"})),)})
    values = ChanceValues(model, ordering(before, after))
    assert values.reading(replay(model, ["a"])).settled is True


@pytest.mark.spec("CEH-10-002")
@pytest.mark.parametrize(
    ("steps", "settled"),
    [
        pytest.param(("m",), True, id="one-member-first"),
        pytest.param(("p",), False, id="p-before-any-member"),
        pytest.param(("c",), None, id="neither"),
    ],
)
def test_a_reading_settles_a_group_by_its_first_member(
    steps: tuple[str, ...], settled: bool | None
) -> None:
    """``(f ∨ m) ≺ p`` is settled met once any member has come, and
    broken once ``p`` comes while none has."""
    model = _Graph(
        "s",
        {
            "s": (
                ("m", "end", _NONE),
                ("p", "end", _NONE),
                ("c", "end", _NONE),
            )
        },
    )
    values = ChanceValues(model, ordering(_FIX_OR_MITIGATION, "p"))
    assert values.reading(replay(model, list(steps))).settled is settled


def test_a_reading_of_several_orderings_is_settled_only_by_all_of_them() -> (
    None
):
    """Met needs every ordering met; one broken ordering breaks them all."""
    query = OrderingQuery(
        (Ordering("x", "y"), Ordering("go", "y")), frozenset()
    )
    values = ChanceValues(_LOOP, query)
    # go is met before y; x is still to come, so neither verdict yet.
    assert values.reading(replay(_LOOP, ["go"])).settled is None
    # y came before x: x ≺ y is broken, though go ≺ y is met.
    assert values.reading(replay(_LOOP, ["go", "y"])).settled is False
    both = OrderingQuery((Ordering("go", "y"), Ordering("go", "x")))
    assert (
        ChanceValues(_LOOP, both)
        .reading(replay(_LOOP, ["go", "back", "x"]))
        .settled
        is True
    )


def test_a_scope_the_walk_can_no_longer_enter_counts_as_met() -> None:
    values = ChanceValues(_LOOP, ordering("x", "y", given=["y"]))
    ended = values.reading(replay(_LOOP, ["x"]))
    assert ended == ChanceReading(None, Fraction(0), Fraction(1), True)
    unscoped = ChanceValues(_LOOP, ordering("x", "y"))
    assert unscoped.reading(WalkPrefix("s")).entered == 1


def test_an_expected_outcome_weighs_the_value_by_the_scope_chance() -> None:
    assert expected_outcome(Fraction(1, 4), Fraction(1, 2)) == Fraction(7, 8)
    assert expected_outcome(Fraction(0), None) == 1
    assert expected_outcome(Fraction(1), Fraction(0)) == 0


# ---------------------------------------------------------------------------
# The ends the walk can still reach
# ---------------------------------------------------------------------------


def _end_states() -> tuple[JointModel, JointState, JointState, Event, Event]:
    done = VendorPath(RM.CLOSED, CS_vf.VF, CS_d.D, accepted=True)
    active = JointState((done,), CS_pxa.pxa, EM.ACTIVE)
    ended = JointState(
        (done,), CS_pxa.PXA, EM.EXITED, EmbargoEnd.THREAT_SIGNAL
    )
    ex_own, p = Event(EventKind.EXIT_OWN_TERMS), Event(EventKind.P)
    return ONE_VENDOR_MODEL, active, ended, ex_own, p


def test_the_reachable_ends_are_found_from_a_prefix() -> None:
    model, active, ended, ex_own, p = _end_states()
    query = ordering(ex_own, p)
    met_sets = {
        met for _, met in reachable_ends(model, query, WalkPrefix(active))
    }
    assert met_sets == {frozenset(), frozenset({0})}
    after_p = WalkPrefix(ended, (frozenset({p}),))
    assert {met for _, met in reachable_ends(model, query, after_p)} == {
        frozenset()
    }


def test_a_reachable_end_outside_the_scope_is_listed_with_what_it_saw() -> (
    None
):
    """``given`` is not applied: the caller tells a scope never entered
    from an ordering broken."""
    model, _, ended, ex_own, p = _end_states()
    ends = reachable_ends(
        model, ordering(p, p, given=[ex_own]), WalkPrefix(ended)
    )
    assert ends
    assert all(ex_own not in seen for seen, _ in ends)


def test_reachable_ends_from_the_start_decide_implies() -> None:
    model, _, _, ex_own, p = _end_states()
    assert implies(model, ordering(ex_own, p), ordering(ex_own, p))
    assert not implies(model, ordering(p, ex_own), ordering(ex_own, p))


def _count_of(*names: str) -> Callable[[Step[str, str]], tuple[int, ...]]:
    """One count per name: 1 for a step whose event is that name."""
    return lambda step: tuple(int(step.event == name) for name in names)


def test_an_expected_count_is_solved_exactly_through_a_cycle() -> None:
    # g = E[go] from s: g = 1/2 (1 + g_t), g_t = 1/2 g  =>  g = 2/3.
    # b = E[back] from s: b = 1/2 b_t, b_t = 1/2 (1 + b)  =>  b = 1/3.
    assert expected_counts(_LOOP, _count_of("go"), width=1) == (
        Fraction(2, 3),
    )
    assert expected_counts(_LOOP, _count_of("go", "back"), width=2) == (
        Fraction(2, 3),
        Fraction(1, 3),
    )


def test_an_expected_count_from_a_state_is_the_rest_of_the_walk() -> None:
    values = ExpectedCounts(_LOOP, _count_of("go"), width=1)
    assert values.at("t") == (Fraction(1, 3),)
    assert values.at("done") == (Fraction(0),)
    assert values.model is _LOOP


def test_an_acyclic_expected_count_adds_each_branch_once() -> None:
    # Every walk on the fork takes a and b once each.
    assert expected_counts(_FORK, _count_of("a", "b"), width=2) == (
        Fraction(1),
        Fraction(1),
    )


def test_expected_counts_need_a_count() -> None:
    with pytest.raises(ValueError, match="one count or more"):
        ExpectedCounts(_FORK, _count_of(), width=0)


def test_expected_counts_refuse_a_walk_that_never_ends() -> None:
    model = _Graph(
        "s",
        {
            "s": (("go", "t", _NONE), ("x", "done", _NONE)),
            "t": (("back", "u", _NONE),),
            "u": (("again", "t", _NONE),),
        },
    )
    with pytest.raises(WalkNeverEndsError):
        expected_counts(model, _count_of("go"), width=1)


def test_a_model_size_counts_its_states_steps_and_largest_cycle() -> None:
    assert reachable_states(_LOOP) == {"s", "t", "done", "done-y"}
    size = model_size(_LOOP)
    assert (size.states, size.steps, size.largest_cycle) == (4, 4, 2)
    assert model_size(_FORK).largest_cycle == 1


@pytest.mark.parametrize("scores", [(1, 0), ()], ids=["more", "fewer"])
def test_expected_counts_refuse_a_scorer_of_the_wrong_width(
    scores: tuple[int, ...],
) -> None:
    with pytest.raises(ValueError, match="not 1"):
        expected_counts(_LOOP, lambda _step: scores, width=1)
