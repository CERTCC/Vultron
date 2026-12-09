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

"""The 2021 report's baselines of its twelve, and their current ones.

The six-event walk reproduces the report's baselines (#6067 AC-3).  No
measure takes chance from it (ADR-0234); the twelve take it from the
one-vendor model, and the page "Judging a Case Against Chance" sets each
2021 baseline beside its current one (#7113).
"""

from fractions import Fraction

import pytest

from vultron.measure.baselines import (
    ORIGINAL,
    Desideratum,
    ModelName,
    baseline,
    baseline_comparisons,
    report_2021_baselines,
)
from vultron.measure.baselines.render import baseline_comparison_table

# docs/includes/tab_exp_freq.md, upper right: the published f_d to 3 places.
PUBLISHED = {
    "DP": 0.037,
    "FP": 0.111,
    "DX": 0.167,
    "DA": 0.187,
    "FX": 0.333,
    "VP": 0.333,
    "FA": 0.375,
    "PX": 0.500,
    "XA": 0.500,
    "PA": 0.667,
    "VX": 0.667,
    "VA": 0.750,
}

EXACT = {
    "DP": Fraction(1, 27),
    "FP": Fraction(1, 9),
    "DX": Fraction(1, 6),
    "DA": Fraction(3, 16),
    "FX": Fraction(1, 3),
    "VP": Fraction(1, 3),
    "FA": Fraction(3, 8),
    "PX": Fraction(1, 2),
    "XA": Fraction(1, 2),
    "PA": Fraction(2, 3),
    "VX": Fraction(2, 3),
    "VA": Fraction(3, 4),
}


def _key(desideratum: Desideratum) -> str:
    (o,) = desideratum.query.orderings
    before, after = o.single
    return f"{before.kind.value}{after.kind.value}"


def test_the_catalog_holds_the_twelve_published_desiderata() -> None:
    assert [_key(d) for d in ORIGINAL] == list(PUBLISHED)


@pytest.mark.parametrize("desideratum", ORIGINAL, ids=_key)
def test_the_walk_reproduces_each_published_baseline(
    desideratum: Desideratum,
) -> None:
    exact = report_2021_baselines()[desideratum]
    assert exact == EXACT[_key(desideratum)]
    # The published table rounds (0.1875 is printed 0.187), so it is matched
    # to within half a unit of its last place.
    assert abs(float(exact) - PUBLISHED[_key(desideratum)]) <= 0.0005 + 1e-12


@pytest.mark.parametrize("desideratum", ORIGINAL, ids=_key)
def test_each_of_the_twelve_takes_chance_from_the_one_vendor_model(
    desideratum: Desideratum,
) -> None:
    """AC-1: no desideratum's baseline comes from the six-event model."""
    assert desideratum.model is ModelName.ONE_VENDOR
    assert frozenset(ModelName) == {ModelName.ONE_VENDOR, ModelName.TWO_VENDOR}


def _two_rarest(baselines: dict[str, Fraction]) -> set[str]:
    ordered = sorted(baselines.values())
    third = ordered[2]
    rarest = {k for k, f in baselines.items() if f < third}
    assert len(rarest) == 2
    return rarest


def test_d_before_p_and_f_before_p_are_the_two_rarest_in_both_models() -> None:
    """AC-4: the comparison page's claim, pinned in each model; the rest of
    the order is not pinned, because it changes between them."""
    comparisons = baseline_comparisons()
    report = {_key(c.desideratum): c.report_2021 for c in comparisons}
    current = {_key(c.desideratum): c.current for c in comparisons}
    assert _two_rarest(report) == {"DP", "FP"}
    assert _two_rarest(current) == {"DP", "FP"}


@pytest.mark.parametrize("desideratum", ORIGINAL, ids=_key)
def test_a_fix_event_makes_a_desideratum_rarer_by_a_fixed_factor(
    desideratum: Desideratum,
) -> None:
    """Of the twelve, those that order F or D are rarer in the one-vendor
    model, by 5/64 when they end at P and by 4/27 when they end at X or A;
    the rest keep their 2021 baseline."""
    key = _key(desideratum)
    report = report_2021_baselines()[desideratum]
    ratio = baseline(desideratum) / report
    if key[0] not in "FD":
        assert ratio == 1
    elif key[1] == "P":
        assert ratio == Fraction(5, 64)
    else:
        assert ratio == Fraction(4, 27)


def test_the_comparison_table_lists_the_twelve_in_the_reports_order() -> None:
    lines = baseline_comparison_table().splitlines()
    assert [line.split(" | ")[0].removeprefix("| ") for line in lines[2:]] == [
        d.notation for d in ORIGINAL
    ]
    assert (
        "| $\\evD \\prec \\evP$ | 0.037 | 1/27 | 0.003 | 5/1728 | 5/64 |"
        in lines
    )


@pytest.mark.spec("CEH-09-002")
def test_a_group_is_restated_over_the_six_events() -> None:
    from vultron.core.states.cs_invariants import CSEvent
    from vultron.measure.baselines import Event, EventKind, FirstOf, ordering
    from vultron.measure.baselines.report_2021 import case_state_query

    group = FirstOf(frozenset({Event(EventKind.F, 1), Event(EventKind.D, 1)}))
    restated = case_state_query(ordering(group, Event(EventKind.P)))
    assert restated == ordering(
        FirstOf(frozenset({CSEvent.F, CSEvent.D})), CSEvent.P
    )
