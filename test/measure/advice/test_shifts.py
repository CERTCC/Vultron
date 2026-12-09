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

"""Each vendor's scope and an option's outcome shift in it (#6450, ADR-0200)."""

from fractions import Fraction

import pytest

from test.measure.advice.cases import CASES, Case
from vultron.errors import VultronInvalidStateTransitionError
from vultron.measure.advice import (
    CHANCE_EVENTS,
    ScopeParts,
    chance_values,
    open_options,
    outcome_shift,
)
from vultron.measure.baselines import (
    CONTESTED,
    EXTENDED,
    ORIGINAL,
    Desideratum,
    Event,
    EventKind,
    Theme,
    baseline,
    desideratum_by_notation,
    expected_outcomes,
    outcome_change,
    scope_chances,
    scope_desiderata,
)

_K = EventKind
_ZERO = ScopeParts(Fraction(0), Fraction(0))


def _named(notation: str) -> Desideratum:
    return desideratum_by_notation(notation)


def _case(name: str) -> Case:
    (found,) = [c for c in CASES if c.name == name]
    return found


def test_a_scope_holds_every_theme_but_the_contested_and_repeated_ones() -> (
    None
):
    scope = set(scope_desiderata())
    assert set(ORIGINAL) <= scope
    assert {d.theme for d in scope} == set(Theme)
    awareness = {d for d in EXTENDED if d.theme is Theme.AWARENESS}
    assert awareness <= scope
    assert not CONTESTED & scope
    # F_i ≺ P is the twelve's F ≺ P for each vendor, already in the scope.
    assert _named(r"$\evF_i \prec \evP$") not in scope


def test_a_scope_counts_each_group_of_equivalent_desiderata_once() -> None:
    scope = set(scope_desiderata())
    assert _named(r"$\evE \prec \evP$") in scope
    assert _named(r"$\evExOwn \prec \evP$") in scope
    assert _named(r"$\evF_i \prec \evExOwn$") in scope
    for dropped in (
        r"$\evE \prec \evX$",
        r"$\evE \prec \evA$",
        r"$\evExOwn \prec \evX$",
        r"$\evExOwn \prec \evA$",
    ):
        assert _named(dropped) not in scope


def test_no_open_option_is_a_chance_event() -> None:
    for case in CASES:
        kinds = {m.event.kind for m in open_options(case.prefix)}
        assert not kinds & CHANCE_EVENTS
        assert _K.P in kinds


def test_a_shift_is_the_chance_value_after_the_option_less_the_one_before() -> (
    None
):
    """The unready vendor's fix keeps every scope in reach, so its shift is
    the plain difference of chance values."""
    case = _case("ready-unready embargo")
    option = case.option(_K.F, 2)
    before = chance_values(case.prefix)
    after = chance_values(case.prefix.then(option))
    assert outcome_shift(case.prefix, option) == tuple(
        ScopeParts(a.end - b.end, a.embargo - b.embargo)
        for a, b in zip(after, before, strict=True)
    )


def test_a_scope_the_option_takes_out_of_reach_adds_no_shift() -> None:
    """Publication rules out an embargo exit on its own terms, which takes
    each vendor's ``F_i ≺ Ex_own`` scope out of reach: that desideratum
    then reads as met, but adds nothing to the option's shift."""
    case = _case("ready-unready embargo")
    option = case.option(_K.P)
    after = case.prefix.then(option)
    change = outcome_change(case.prefix, option)
    before_out, after_out = (
        expected_outcomes(case.prefix),
        expected_outcomes(after),
    )
    entered_before, entered_after = (
        scope_chances(case.prefix),
        scope_chances(after),
    )
    closed = [
        k for k in change if entered_before[k] > 0 and entered_after[k] == 0
    ]
    assert {k.desideratum for k in closed} == {
        _named(r"$\evF_i \prec \evExOwn$")
    }
    for key in closed:
        assert after_out[key] == 1
        assert change[key] == 0
    # The unready vendor's reading rises to met, which the shift leaves out.
    assert any(before_out[key] < 1 for key in closed)
    shift = outcome_shift(case.prefix, option)
    assert all(parts.embargo < 0 for parts in shift)


def test_a_part_weighs_each_desideratum_by_one_less_its_baseline() -> None:
    """Publication now, for the vendor whose fix is ready: it breaks
    ``D ≺ P`` a third of the time, and settles ``P ≺ X`` and ``P ≺ A``,
    each against its chance value.  A fix is published only once P is,
    so it also raises ``(Fpub ∨ Mpub) ≺ X`` and ``(Fpub ∨ Mpub) ≺ A``."""
    case = _case("ready-unready embargo")
    ready = outcome_shift(case.prefix, case.option(_K.P))[0]

    def w(notation: str) -> Fraction:
        return 1 - baseline(_named(notation))

    assert ready.end == (
        -w(r"$\evD \prec \evP$") / 3
        + w(r"$\evP \prec \evX$") / 2
        + w(r"$\evP \prec \evA$") / 3
        + w(r"$(\evFpub \lor \evMpub) \prec \evX$") / 9
        + w(r"$(\evFpub \lor \evMpub) \prec \evA$") / 12
    )


@pytest.mark.parametrize(
    "case", [c for c in CASES if "unaware" in c.readiness], ids=str
)
def test_notifying_a_vendor_raises_only_that_vendors_end_part(
    case: Case,
) -> None:
    vendor = case.readiness.index("unaware") + 1
    shift = outcome_shift(case.prefix, case.option(_K.V, vendor))
    assert shift[vendor - 1].end > 0
    assert all(p.end == 0 for i, p in enumerate(shift, 1) if i != vendor)


@pytest.mark.parametrize("case", CASES, ids=str)
def test_a_vendors_own_fix_changes_no_other_vendors_scope(case: Case) -> None:
    for option in case.options:
        if option.event.kind not in (_K.F, _K.D):
            continue
        vendor = option.event.vendor
        assert vendor is not None
        shift = outcome_shift(case.prefix, option)
        assert shift[vendor - 1].end > 0
        others = [p for i, p in enumerate(shift, 1) if i != vendor]
        assert all(p == _ZERO for p in others), option.event


@pytest.mark.parametrize("case", [c for c in CASES if c.embargo], ids=str)
def test_the_chance_model_gives_an_embargo_revision_no_effect(
    case: Case,
) -> None:
    """The walk cannot see an embargo's protection (#6492)."""
    shift = outcome_shift(case.prefix, case.option(_K.REVISION_PROPOSED))
    assert all(p == _ZERO for p in shift)


def test_ending_an_embargo_on_its_terms_lowers_an_unready_vendors_embargo_part() -> (
    None
):
    """``F_i ≺ Ex_own`` breaks for a vendor with no fix, and outweighs the
    one ``Ex_own`` desideratum the scope counts."""
    case = _case("ready-unready embargo")
    ready, unready = outcome_shift(case.prefix, case.option(_K.EXIT_OWN_TERMS))
    assert ready.embargo > 0
    assert unready.embargo < 0
    assert ready.end == unready.end == 0


def test_an_option_the_case_does_not_allow_is_refused() -> None:
    case = _case("ready-unready embargo")
    with pytest.raises(VultronInvalidStateTransitionError):
        outcome_shift(case.prefix, Event(_K.F, 1))
