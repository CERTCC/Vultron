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

"""Each extended desideratum has an exact baseline, and implied pairs are listed (#6067)."""

import ast
from fractions import Fraction
from pathlib import Path

import pytest

import vultron.measure.baselines as baselines_package
import vultron.measure.baselines.implication_search as search_module
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines import (
    CATALOG,
    CONTESTED,
    DEFENSIVE,
    DEPLOYER_OWN_COMPLETION,
    EXTENDED,
    NEAR_EQUAL_RATIO,
    ONE_VENDOR_MODEL,
    ORIGINAL,
    VENDOR_OWN_COMPLETION,
    Desideratum,
    Event,
    EventKind,
    ModelName,
    Theme,
    baseline,
    desideratum_by_notation,
    frequency,
    implications,
    implies,
    ordered_cs_events,
    scope_desiderata,
)
from vultron.measure.baselines.defenses import defenses_for
from vultron.measure.baselines.desiderata import joint_model, weight
from vultron.measure.baselines.implication_search import (
    Implication,
    _candidates,
    count_once,
)
from vultron.measure.baselines.render import (
    _exact,
    baseline_table,
    by_theme,
    implication_table,
    original_baseline_table,
)
from vultron.measure.baselines.walk import OrderingQuery

_DOCS = (
    Path(__file__).resolve().parents[3] / "docs" / "topics" / "measuring_cvd"
)


def _named(notation: str) -> Desideratum:
    (found,) = [d for d in EXTENDED if d.notation == notation]
    return found


_CHANCE_ALWAYS_MEETS = frozenset({r"$\evAc_i \prec \evF_i$"})
"""The desiderata whose baseline is 1, so their weight is 0.

The walk makes a fix ready only after the report has passed through
Accepted (ADR-0234), so under ``¬(F_i ≺ Ac_i)`` (ADR-0227) no walk breaks
``Ac_i ≺ F_i``; only a recorded case, which can fix after a deferral, can.
"""


@pytest.mark.parametrize("desideratum", EXTENDED, ids=lambda d: d.notation)
def test_each_extended_desideratum_has_an_exact_baseline(
    desideratum: baselines_package.Desideratum,
) -> None:
    f_d = baseline(desideratum)
    assert isinstance(f_d, Fraction)
    if desideratum.notation in _CHANCE_ALWAYS_MEETS:
        assert f_d == 1
        return
    # A desideratum that chance always meets or never meets measures nothing.
    assert 0 < f_d < 1


def test_only_the_desideratum_relating_two_vendors_uses_two() -> None:
    two = [d for d in EXTENDED if d.model is ModelName.TWO_VENDOR]
    assert [d.notation for d in two] == [r"$\evV_i \prec \evF_j$"]
    assert all(
        d.model is ModelName.ONE_VENDOR for d in EXTENDED if d not in two
    )


def test_the_couplings_move_a_baseline_off_the_six_event_value() -> None:
    # F ≺ P is 1/9 over six events; a fix needing a report that has passed
    # through Accepted makes it rarer by chance.
    assert baseline(_named(r"$\evF_i \prec \evP$")) == Fraction(5, 576)


def test_no_baseline_comes_from_sampling() -> None:
    root = Path(baselines_package.__file__).parent
    for path in root.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            assert not any(
                n.split(".")[0] in {"random", "numpy", "scipy"}
                or n.endswith(".random")
                for n in names
            ), f"{path.name} imports {names}"


def _pairs() -> set[tuple[str, str]]:
    return {(i.stronger.notation, i.weaker.notation) for i in implications()}


@pytest.mark.parametrize(
    ("stronger", "weaker"),
    [
        # judging_against_chance.md § "Equivalence and implication".
        (r"$\evAc_i \prec \evP$", r"$\evV \prec \evP$"),
        (r"$\evAc_i \prec \evP$", r"$\evVa_i \prec \evP$"),
        # The page's compound: in the model ExOwn ≺ P holds whenever ExOwn
        # occurs, so F_i ≺ ExOwn alone implies F_i ≺ P.
        (r"$\evF_i \prec \evExOwn$", r"$\evF_i \prec \evP$"),
    ],
)
def test_the_pages_implications_are_found(stronger: str, weaker: str) -> None:
    assert (stronger, weaker) in _pairs()


#: Each pair whose stronger side is one of the twelve original desiderata,
#: with both frequencies in the one-vendor model.  The twelve are either side
#: of a pair like any other desideratum (#6990): "there's nothing magic about
#: the first twelve that makes them somehow different than the rest".
_ORIGINAL_STRONGER: dict[tuple[str, str], tuple[Fraction, Fraction]] = {
    (r"$\evD \prec \evP$", r"$\evAc_i \prec \evP$"): (
        Fraction(5, 1728),
        Fraction(5, 192),
    ),
    (r"$\evD \prec \evP$", r"$\evAc_i \prec \evX$"): (
        Fraction(5, 1728),
        Fraction(8, 81),
    ),
    (r"$\evD \prec \evP$", r"$\evVa_i \prec \evP$"): (
        Fraction(5, 1728),
        Fraction(1, 12),
    ),
    (r"$\evD \prec \evP$", r"$\evF_i \prec \evP$"): (
        Fraction(5, 1728),
        Fraction(5, 576),
    ),
    (r"$\evD \prec \evP$", r"$\evD \prec \evX$"): (
        Fraction(5, 1728),
        Fraction(2, 81),
    ),
    (r"$\evD \prec \evP$", r"$\evF \prec \evX$"): (
        Fraction(5, 1728),
        Fraction(4, 81),
    ),
    (r"$\evD \prec \evP$", r"$\evV \prec \evP$"): (
        Fraction(5, 1728),
        Fraction(1, 3),
    ),
    (r"$\evD \prec \evP$", r"$\evV \prec \evX$"): (
        Fraction(5, 1728),
        Fraction(2, 3),
    ),
    (r"$\evD \prec \evX$", r"$\evAc_i \prec \evX$"): (
        Fraction(2, 81),
        Fraction(8, 81),
    ),
    (r"$\evD \prec \evX$", r"$\evF \prec \evX$"): (
        Fraction(2, 81),
        Fraction(4, 81),
    ),
    (r"$\evD \prec \evX$", r"$\evV \prec \evX$"): (
        Fraction(2, 81),
        Fraction(2, 3),
    ),
    (r"$\evD \prec \evA$", r"$\evAc_i \prec \evA$"): (
        Fraction(1, 36),
        Fraction(1, 9),
    ),
    (r"$\evD \prec \evA$", r"$\evF \prec \evA$"): (
        Fraction(1, 36),
        Fraction(1, 18),
    ),
    (r"$\evD \prec \evA$", r"$\evV \prec \evA$"): (
        Fraction(1, 36),
        Fraction(3, 4),
    ),
    (r"$\evF \prec \evX$", r"$\evAc_i \prec \evX$"): (
        Fraction(4, 81),
        Fraction(8, 81),
    ),
    (r"$\evF \prec \evX$", r"$\evV \prec \evX$"): (
        Fraction(4, 81),
        Fraction(2, 3),
    ),
    (r"$\evV \prec \evP$", r"$\evV \prec \evX$"): (
        Fraction(1, 3),
        Fraction(2, 3),
    ),
    (r"$\evF \prec \evA$", r"$\evAc_i \prec \evA$"): (
        Fraction(1, 18),
        Fraction(1, 9),
    ),
    (r"$\evF \prec \evA$", r"$\evV \prec \evA$"): (
        Fraction(1, 18),
        Fraction(3, 4),
    ),
    (r"$\evP \prec \evX$", r"$\evV \prec \evX$"): (
        Fraction(1, 2),
        Fraction(2, 3),
    ),
    (r"$\evX \prec \evA$", r"$\evP \prec \evA$"): (
        Fraction(1, 2),
        Fraction(2, 3),
    ),
    (r"$\evX \prec \evA$", r"$\evV \prec \evA$"): (
        Fraction(1, 2),
        Fraction(3, 4),
    ),
    (r"$\evP \prec \evA$", r"$\evV \prec \evA$"): (
        Fraction(2, 3),
        Fraction(3, 4),
    ),
}


def test_an_original_desideratum_is_the_stronger_side_like_any_other() -> None:
    found = {
        (i.stronger.notation, i.weaker.notation): (
            i.stronger_frequency,
            i.weaker_frequency,
        )
        for i in implications()
        # The defensive pairs are pinned in test_defensive.py.
        if i.stronger in ORIGINAL and i.weaker not in DEFENSIVE
    }
    assert found == _ORIGINAL_STRONGER


def test_each_listed_implication_holds_by_its_frequencies() -> None:
    queries = dict((d.notation, q) for d, q in _candidates())
    assert implications()
    for item in implications():
        strong = queries[item.stronger.notation]
        weak = queries[item.weaker.notation]
        both = OrderingQuery(
            strong.orderings + weak.orderings, strong.given | weak.given
        )
        alone = OrderingQuery(strong.orderings, strong.given | weak.given)
        # Over only the defenses either watches, as the search solves it.
        model = joint_model(
            ModelName.ONE_VENDOR, defenses_for(strong.watched | weak.watched)
        )
        assert frequency(model, both) == frequency(model, alone)


def test_a_non_implication_is_not_listed() -> None:
    pairs = _pairs()
    assert (r"$\evAc_i \prec \evA$", r"$\evAc_i \prec \evP$") not in pairs
    assert (r"$\evE \prec \evP$", r"$\evExOwn \prec \evP$") not in pairs


@pytest.mark.parametrize("signal", ["X", "A"])
def test_the_threat_signals_make_three_embargo_desiderata_one(
    signal: str,
) -> None:
    # No embargo is active beside P, X or A (CSB-18-002 to CSB-18-004), so an
    # embargo that starts, or ends on its own terms, does so before all three.
    flagged = {
        (i.stronger.notation, i.weaker.notation)
        for i in implications()
        if i.equivalent and i.counts_twice
    }
    for event in (r"\evE", r"\evExOwn"):
        assert (
            rf"${event} \prec \evP$",
            rf"${event} \prec \ev{signal}$",
        ) in flagged


def test_only_the_equivalent_pairs_count_twice() -> None:
    flagged = [i for i in implications() if i.counts_twice]
    assert flagged
    assert all(i.equivalent and i.share == 1 for i in flagged)
    # Every strict implication stays under the threshold; the closest is
    # P ≺ A implying V ≺ A, at 8/9.
    strict = [i.share for i in implications() if not i.equivalent]
    assert max(strict) < NEAR_EQUAL_RATIO


def test_a_weight_is_one_less_the_baseline() -> None:
    for desideratum in EXTENDED:
        assert weight(desideratum) == 1 - baseline(desideratum)


def test_counting_once_keeps_the_first_of_each_equivalent_group() -> None:
    kept = [d.notation for d in count_once(EXTENDED)]
    for event in (r"\evE", r"\evExOwn"):
        assert rf"${event} \prec \evP$" in kept
        assert rf"${event} \prec \evX$" not in kept
        assert rf"${event} \prec \evA$" not in kept
    assert len(kept) == len(EXTENDED) - 4
    # The order given decides which one stands for its group.
    later_first = count_once(reversed(EXTENDED))
    assert r"$\evE \prec \evA$" in [d.notation for d in later_first]


def test_a_vendors_scope_is_the_catalog_less_the_contested_and_repeats() -> (
    None
):
    """The one list case advice, the case scores and the case shadow tool
    read (#6669): the twelve, then the extended desiderata in catalog order,
    with no contested one and each equivalent group under its first."""
    scope = scope_desiderata()
    assert scope[: len(ORIGINAL)] == ORIGINAL
    assert scope == count_once(
        d
        for d in CATALOG
        if d not in CONTESTED and d is not DEPLOYER_OWN_COMPLETION
    )
    assert not CONTESTED & set(scope)
    # The same scope the multi-party group's removal gave (#6990 AC-2).
    assert [d.notation for d in scope[len(ORIGINAL) :]] == [
        r"$\evE \prec \evP$",
        r"$\evExOwn \prec \evP$",
        r"$\evF_i \prec \evExOwn$",
        r"$\evAc_i \prec \evP$",
        r"$\evAc_i \prec \evX$",
        r"$\evAc_i \prec \evA$",
        r"$\evVa_i \prec \evP$",
        r"$\evAc_i \prec \evF_i$",
        r"$\evF_i \prec \evC_i$",
        r"$\evP, \evEx \prec \evC_i$",
        # The defensive six outside the contested fix-first four (#7281).
        r"$(\evF \lor \evM) \prec \evP$",
        r"$(\evF \lor \evM) \prec \evX$",
        r"$(\evF \lor \evM) \prec \evA$",
        r"$(\evFpub \lor \evMpub) \prec \evX$",
        r"$(\evFpub \lor \evMpub) \prec \evA$",
        r"$\evDtpub \prec \evA$",
    ]
    deploying = scope_desiderata(deployer=True)
    assert [d is DEPLOYER_OWN_COMPLETION for d in deploying] == [
        d is VENDOR_OWN_COMPLETION for d in scope
    ]


def test_counting_once_takes_one_query_asked_twice_as_one() -> None:
    """``F ≺ P`` and ``F_i ≺ P`` ask the same query, so the first stands for
    both."""
    f_p = desideratum_by_notation(r"$\evF \prec \evP$")
    f_i_p = desideratum_by_notation(r"$\evF_i \prec \evP$")
    assert f_p.query == f_i_p.query
    assert count_once((f_p, f_i_p)) == (f_p,)
    assert count_once((f_i_p, f_p)) == (f_i_p,)


def test_a_stronger_frequency_never_exceeds_the_weaker() -> None:
    for item in implications():
        assert item.stronger_frequency <= item.weaker_frequency


def _implication(stronger: str, weaker: str) -> Implication:
    (item,) = [
        i
        for i in implications()
        if (i.stronger.notation, i.weaker.notation) == (stronger, weaker)
    ]
    return item


def test_the_frequencies_are_taken_in_the_scope_of_both() -> None:
    # F_i ≺ ExOwn is scoped to cases whose embargo ends on its own terms, so
    # V ≺ P is taken there too.  Such an embargo ends before P, and a vendor
    # is aware once an embargo starts, so there V ≺ P rises above its own
    # baseline of 1/3.
    item = _implication(r"$\evF_i \prec \evExOwn$", r"$\evV \prec \evP$")
    assert baseline(item.weaker) == Fraction(1, 3)
    assert item.stronger_frequency == baseline(item.stronger)
    assert item.weaker_frequency == Fraction(191, 306)
    assert item.share == Fraction(1527422338, 115629855383)


@pytest.mark.spec("SHD-03-025")
def test_the_report_handling_desiderata_hold_for_every_report() -> None:
    """#7204: every report is held to the four report-handling desiderata,
    valid or not, so each carries no scope and its baseline is its chance
    over every walk, half its chance among reports that reach Valid."""
    expected = {
        r"$\evAc_i \prec \evP$": Fraction(5, 192),
        r"$\evAc_i \prec \evX$": Fraction(8, 81),
        r"$\evAc_i \prec \evA$": Fraction(1, 9),
        r"$\evVa_i \prec \evP$": Fraction(1, 12),
    }
    validated = Event(EventKind.VALIDATED, 1)
    for notation, chance in expected.items():
        desideratum = _named(notation)
        assert desideratum.query.given == frozenset(), notation
        assert desideratum.scope == "every vendor, each scored alone"
        assert baseline(desideratum) == chance, notation
        among_valid = OrderingQuery(
            desideratum.query.orderings, frozenset({validated})
        )
        assert frequency(ONE_VENDOR_MODEL, among_valid) == 2 * chance


def test_the_frequencies_are_taken_in_the_one_vendor_model() -> None:
    # F ≺ X is an original desideratum (1/3 in the 2021 report's six-event
    # model); in the one-vendor model, its own model now, it is 4/81.
    item = _implication(r"$\evF_i \prec \evP$", r"$\evF \prec \evX$")
    assert baseline(item.weaker) == Fraction(4, 81)
    assert item.weaker_frequency == Fraction(4, 81)
    assert item.share == Fraction(5, 576) / Fraction(4, 81)


def test_a_pair_whose_weaker_never_holds_in_scope_is_left_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No share is defined when the weaker never holds; such a pair is skipped
    # rather than divided by zero.
    monkeypatch.setattr(search_module, "_frequency", lambda *_: Fraction(0))
    assert search_module.implications.__wrapped__() == ()


def test_an_equivalent_pair_is_listed_once() -> None:
    """The candidate listed first is the stronger side of an equivalent pair."""
    pairs = _pairs()
    assert (r"$\evE \prec \evP$", r"$\evE \prec \evX$") in pairs
    assert (r"$\evE \prec \evX$", r"$\evE \prec \evP$") not in pairs
    equivalent = [i for i in implications() if i.equivalent]
    listed = [frozenset((i.stronger, i.weaker)) for i in equivalent]
    assert len(listed) == len(set(listed))
    order = [d for d, _ in _candidates()]
    for i in equivalent:
        assert order.index(i.stronger) < order.index(i.weaker)


def test_a_pair_whose_weaker_always_holds_in_scope_is_left_out() -> None:
    # Among cases whose embargo ends on its own terms an embargo always
    # started, so F_i ≺ ExOwn implying E ≺ P says nothing about skill.
    queries = dict((d.notation, q) for d, q in _candidates())
    strong = queries[r"$\evF_i \prec \evExOwn$"]
    weak = queries[r"$\evE \prec \evP$"]
    assert implies(ONE_VENDOR_MODEL, strong, weak)
    assert (r"$\evF_i \prec \evExOwn$", r"$\evE \prec \evP$") not in _pairs()


def test_the_tables_print_every_desideratum() -> None:
    table = baseline_table()
    for d in CATALOG:
        assert d.notation in table
    assert table.count("\n") == len(CATALOG) + 2
    assert original_baseline_table().count("\n") == 12 + 2
    assert implication_table().count("\n") == len(implications()) + 2


def test_the_baseline_table_prints_one_list_by_theme() -> None:
    """The twelve original desiderata are rows of the one table, in their
    themes, never a block of their own."""
    rows = [
        line for line in baseline_table().splitlines() if line.startswith("| ")
    ][1:]
    assert [row.split(" | ")[1] for row in rows] == [
        d.notation for d in by_theme()
    ]
    themes = [d.theme for d in by_theme()]
    assert themes == sorted(themes, key=list(Theme).index)
    assert len(by_theme()) == len(CATALOG)
    # F ≺ P and F_i ≺ P order the same events in the same model, so the
    # table shows one baseline for both (ADR-0234).
    table = baseline_table()
    assert (
        "| Defense | $\\evF \\prec \\evP$ | every case | one vendor" in table
    )
    assert "six-event" not in table
    assert baseline(desideratum_by_notation(r"$\evF \prec \evP$")) == baseline(
        desideratum_by_notation(r"$\evF_i \prec \evP$")
    )


@pytest.mark.parametrize(
    ("page", "renderer"),
    [
        ("judging_against_chance.md", "baseline_table"),
        ("judging_against_chance.md", "implication_table"),
        ("random_walk.md", "original_baseline_table"),
        ("judging_against_chance.md", "baseline_comparison_table"),
        ("path_preference_chance.md", "consent_model_table"),
    ],
)
def test_the_pages_print_the_computed_tables(page: str, renderer: str) -> None:
    text = (_DOCS / page).read_text(encoding="utf-8")
    assert f"print({renderer}())" in text


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (Fraction(1), "1"),
        (Fraction(2, 23), "2/23"),
        (Fraction(1, 10_007), "—"),
    ],
)
def test_a_baseline_prints_as_a_fraction_only_when_short(
    value: Fraction, shown: str
) -> None:
    assert _exact(value) == shown


def _by_notation(notation: str) -> Desideratum:
    (found,) = [d for d in (*ORIGINAL, *EXTENDED) if d.notation == notation]
    return found


@pytest.mark.parametrize(
    ("notation", "events"),
    [
        (r"$\evD \prec \evP$", {CSEvent.D, CSEvent.P}),
        (r"$\evV_i \prec \evF_j$", {CSEvent.V, CSEvent.F}),
        (r"$\evAc_i \prec \evP$", {CSEvent.P}),
        (r"$\evE \prec \evX$", {CSEvent.X}),
    ],
)
def test_a_desideratum_orders_the_case_state_events_its_ordering_names(
    notation: str, events: set[CSEvent]
) -> None:
    assert ordered_cs_events(_by_notation(notation)) == events


@pytest.mark.spec("CEH-10-004")
def test_a_tie_in_the_walk_meets_both_orders() -> None:
    """A one-vendor step that emits two events, such as public awareness and
    the threat-signal exit it forces, meets each order of the two in the
    solved table that baselines, case scores and case advice read."""
    from collections import deque

    from vultron.measure.baselines import WalkPrefix, ordering
    from vultron.measure.baselines.desiderata import joint_values

    start = WalkPrefix(ONE_VENDOR_MODEL.initial)
    pending, seen = deque([start]), {start.state}
    while pending:
        prefix = pending.popleft()
        tied = [s for s in ONE_VENDOR_MODEL.steps(prefix.state) if s.also]
        if tied:
            step = tied[0]
            break
        for s in ONE_VENDOR_MODEL.steps(prefix.state):
            if s.state not in seen:
                seen.add(s.state)
                pending.append(prefix.then(s))
    else:
        pytest.fail("the one-vendor model has no step emitting two events")
    after = prefix.then(step)
    (other, *_) = sorted(step.also, key=str)
    for before, later in ((step.event, other), (other, step.event)):
        table = joint_values(ModelName.ONE_VENDOR, ordering(before, later))
        assert table.at(after) == 1, (before, later)
