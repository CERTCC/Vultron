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

"""The optional defensive events and the desiderata over them (#6909, ADR-0228)."""

from fractions import Fraction

import pytest

from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.measure.baselines import (
    CATALOG,
    CONTESTED,
    DEFENSIVE,
    FIX_FIRST,
    NO_DEFENSES,
    ONE_VENDOR_CORE_MODEL,
    ONE_VENDOR_MODEL,
    OPTIONAL_EVENTS,
    Availability,
    ChanceValues,
    Defense,
    Defenses,
    Desideratum,
    Event,
    EventKind,
    FirstOf,
    JointState,
    ModelName,
    Ordering,
    OrderingQuery,
    Origin,
    Theme,
    VendorPath,
    WalkPrefix,
    baseline,
    desideratum_by_notation,
    frequency,
    implications,
    reachable_states,
    replay,
    scope_desiderata,
    sides,
)
from vultron.measure.baselines.defenses import (
    defense_events,
    defenses_for,
    defenses_of,
)
from vultron.measure.baselines.desiderata import joint_model
from vultron.measure.baselines.implication_search import count_once

K = EventKind


def _state(
    vf: CS_vf = CS_vf.vf,
    pxa: CS_pxa = CS_pxa.pxa,
    defenses: Defenses = NO_DEFENSES,
) -> JointState:
    rm = RM.START if vf is CS_vf.vf else RM.ACCEPTED
    path = VendorPath(rm, vf, CS_d.d, accepted=rm is RM.ACCEPTED)
    return JointState((path,), pxa, EM.NONE, None, defenses)


def _steps(state: JointState) -> dict[Event, frozenset[Event]]:
    """Each step from *state*, by its event, with every event it emits."""
    return {s.event: s.events for s in ONE_VENDOR_MODEL.steps(state)}


def _named(notation: str) -> Desideratum:
    found = desideratum_by_notation(notation)
    assert found in DEFENSIVE
    return found


# ---------------------------------------------------------------------------
# AC-1: the joint models gain the optional events and their couplings
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-12-001")
@pytest.mark.spec("CEH-12-008")
@pytest.mark.parametrize(
    ("available", "published"),
    [
        (K.MITIGATION, K.MITIGATION_PUBLISHED),
        (K.DETECTION, K.DETECTION_PUBLISHED),
    ],
)
def test_a_published_fact_makes_its_available_fact_true(
    available: EventKind, published: EventKind
) -> None:
    start = _steps(_state())
    assert start[Event(published)] == {Event(published), Event(available)}
    assert start[Event(available)] == {Event(available)}
    held = ONE_VENDOR_MODEL.apply(_state(), Event(available))
    # Once available, publishing it emits the published fact alone.
    assert _steps(held)[Event(published)] == {Event(published)}
    public = ONE_VENDOR_MODEL.apply(held, Event(published))
    assert {Event(available), Event(published)}.isdisjoint(_steps(public))


@pytest.mark.spec("CEH-12-001")
@pytest.mark.spec("CEH-12-009")
def test_a_mitigation_or_detection_is_published_before_the_public_is_aware() -> (
    None
):
    """Neither needs ``P``, nor a vendor that knows of the vul: no SHOULD
    constrains the walk."""
    steps = _steps(ONE_VENDOR_MODEL.initial)
    for kind in OPTIONAL_EVENTS - {K.FIX_PUBLISHED}:
        assert Event(kind) in steps
    assert ONE_VENDOR_MODEL.initial.pxa is CS_pxa.pxa


@pytest.mark.spec("CEH-12-001")
@pytest.mark.spec("CEH-12-010")
@pytest.mark.parametrize(
    ("vf", "pxa", "allowed"),
    [
        (CS_vf.Vf, CS_pxa.Pxa, False),
        (CS_vf.VF, CS_pxa.pxa, False),
        (CS_vf.VF, CS_pxa.Pxa, True),
        (CS_vf.VF, CS_pxa.PXa, True),
    ],
)
def test_fix_published_needs_a_fix_and_the_public(
    vf: CS_vf, pxa: CS_pxa, allowed: bool
) -> None:
    assert (Event(K.FIX_PUBLISHED) in _steps(_state(vf, pxa))) is allowed
    published = Defenses(fix_published=True)
    assert Event(K.FIX_PUBLISHED) not in _steps(_state(vf, pxa, published))


@pytest.mark.spec("CEH-12-002")
@pytest.mark.spec("CEH-12-011")
def test_an_optional_event_never_keeps_a_walk_going() -> None:
    """A walk ends where the other rules end it, with or without the
    optional events, and an ephemeral state takes only the event it needs."""
    every = reachable_states(ONE_VENDOR_MODEL)
    for state in every:
        steps = ONE_VENDOR_MODEL.steps(state)
        optional = [s for s in steps if s.event.kind in OPTIONAL_EVENTS]
        if optional:
            assert len(optional) < len(steps)
            assert not ONE_VENDOR_MODEL.required(state)
    ends = [s for s in every if not ONE_VENDOR_MODEL.steps(s)]
    assert any(s.defenses == NO_DEFENSES for s in ends)
    assert any(s.defenses.mitigation is Availability.PUBLISHED for s in ends)
    # The optional facts add states and leave the rest as they were.
    core = reachable_states(ONE_VENDOR_CORE_MODEL)
    assert {s._replace(defenses=NO_DEFENSES) for s in every} == core


@pytest.mark.spec("CEH-12-002")
@pytest.mark.parametrize(
    "notation",
    [r"$\evF \prec \evP$", r"$\evE \prec \evP$", r"$\evAc_i \prec \evX$"],
)
def test_the_optional_events_change_no_other_baseline(notation: str) -> None:
    query = desideratum_by_notation(notation).query
    assert frequency(ONE_VENDOR_MODEL, query) == frequency(
        ONE_VENDOR_CORE_MODEL, query
    )


@pytest.mark.spec("CEH-12-002")
@pytest.mark.parametrize(
    "desideratum",
    [d for d in CATALOG if d.model is ModelName.ONE_VENDOR],
    ids=lambda d: d.notation,
)
def test_every_baseline_is_the_full_models_value(
    desideratum: Desideratum,
) -> None:
    """Each baseline is solved over only the defenses its query watches;
    the full one-vendor model, every defense in it, gives the same value."""
    query = desideratum.query
    assert frequency(ONE_VENDOR_MODEL, query) == baseline(desideratum)


@pytest.mark.spec("CEH-12-002")
def test_a_query_is_solved_over_only_the_defenses_it_watches() -> None:
    """``(F ∨ M) ≺ P`` watches no detection and no published fix, so the
    model without them gives it the same value, from the start and from a
    point where a detection is already published."""
    query = _named(r"$(\evF \lor \evM) \prec \evP$").query
    assert defenses_for(query.watched) == {Defense.MITIGATION}
    reduced = joint_model(
        ModelName.ONE_VENDOR, frozenset({Defense.MITIGATION})
    )
    full, small = (
        ChanceValues(ONE_VENDOR_MODEL, query),
        ChanceValues(reduced, query),
    )
    prefix = replay(ONE_VENDOR_MODEL, [Event(K.DETECTION_PUBLISHED)])
    for point in (WalkPrefix(ONE_VENDOR_MODEL.initial), prefix):
        assert full.at(point) == small.at(point)


# ---------------------------------------------------------------------------
# AC-2: the ten desiderata, their exact baselines, and the scope
# ---------------------------------------------------------------------------

_BASELINES: dict[str, Fraction] = {
    r"$(\evF \lor \evM) \prec \evP$": Fraction(5407, 10800),
    r"$(\evF \lor \evM) \prec \evX$": Fraction(1253, 1875),
    r"$(\evF \lor \evM) \prec \evA$": Fraction(1003, 1500),
    r"$(\evFpub \lor \evMpub) \prec \evX$": Fraction(144529, 288000),
    r"$(\evFpub \lor \evMpub) \prec \evA$": Fraction(130247, 259200),
    r"$\evDtpub \prec \evA$": Fraction(1, 2),
    r"$\evF \prec \evM$": Fraction(63787, 810000),
    r"$\evF \prec \evDt$": Fraction(63787, 810000),
    r"$\evFpub \prec \evMpub$": Fraction(4472816683, 23328000000),
    r"$\evFpub \prec \evDtpub$": Fraction(4472816683, 23328000000),
}


@pytest.mark.spec("CEH-12-003")
@pytest.mark.spec("CEH-12-004")
@pytest.mark.spec("CEH-12-005")
def test_the_catalog_holds_the_ten_defensive_desiderata() -> None:
    assert [d.notation for d in DEFENSIVE] == list(_BASELINES)


@pytest.mark.spec("CEH-12-003")
@pytest.mark.spec("CEH-12-004")
@pytest.mark.spec("CEH-12-005")
@pytest.mark.parametrize(("notation", "f_d"), _BASELINES.items())
def test_each_defensive_desideratum_has_an_exact_baseline(
    notation: str, f_d: Fraction
) -> None:
    assert baseline(_named(notation)) == f_d


@pytest.mark.spec("CEH-12-006")
@pytest.mark.spec("CEH-12-013")
def test_every_defensive_desideratum_but_fix_first_is_in_a_vendors_scope() -> (
    None
):
    scope = scope_desiderata()
    assert [d for d in DEFENSIVE if d in scope] == [
        d for d in DEFENSIVE if d not in FIX_FIRST
    ]
    assert len(FIX_FIRST) == 4
    assert set(FIX_FIRST) <= CONTESTED


@pytest.mark.spec("CEH-12-013")
def test_closing_a_report_never_accepted_gains_on_every_fix_first() -> None:
    """Why the four stay out of the scope: a walk that ends sooner holds the
    lesser defense less often, so closing from RM Received, which leaves no
    fix to come, raises the chance each fix-first desideratum is met."""
    start = replay(ONE_VENDOR_MODEL, [Event(K.V, 1)])
    closed = replay(ONE_VENDOR_MODEL, [Event(K.V, 1), Event(K.CLOSED, 1)])
    for desideratum in FIX_FIRST:
        table = ChanceValues(ONE_VENDOR_MODEL, desideratum.query)
        before, after = table.at(start), table.at(closed)
        assert before is not None
        assert after is not None
        assert after > before, desideratum.notation


# ---------------------------------------------------------------------------
# AC-3: the implication search, and counting once
# ---------------------------------------------------------------------------

#: Every pair the implication search finds with a defensive desideratum on
#: either side, as (stronger, weaker).
_DEFENSIVE_PAIRS = {
    (r"$\evF_i \prec \evExOwn$", r"$(\evF \lor \evM) \prec \evP$"),
    (r"$\evF_i \prec \evExOwn$", r"$(\evF \lor \evM) \prec \evX$"),
    (r"$\evF_i \prec \evExOwn$", r"$(\evF \lor \evM) \prec \evA$"),
    (r"$\evF_i \prec \evP$", r"$(\evF \lor \evM) \prec \evP$"),
    (r"$\evF_i \prec \evP$", r"$(\evF \lor \evM) \prec \evX$"),
    (r"$\evD \prec \evP$", r"$(\evF \lor \evM) \prec \evP$"),
    (r"$\evD \prec \evP$", r"$(\evF \lor \evM) \prec \evX$"),
    (r"$\evD \prec \evX$", r"$(\evF \lor \evM) \prec \evX$"),
    (r"$\evD \prec \evA$", r"$(\evF \lor \evM) \prec \evA$"),
    (r"$\evF \prec \evX$", r"$(\evF \lor \evM) \prec \evX$"),
    (r"$\evF \prec \evA$", r"$(\evF \lor \evM) \prec \evA$"),
    (r"$(\evF \lor \evM) \prec \evP$", r"$(\evF \lor \evM) \prec \evX$"),
    (r"$(\evFpub \lor \evMpub) \prec \evX$", r"$(\evF \lor \evM) \prec \evX$"),
    (r"$(\evFpub \lor \evMpub) \prec \evA$", r"$(\evF \lor \evM) \prec \evA$"),
}


@pytest.mark.spec("CEH-12-014")
def test_the_implication_search_reports_each_defensive_pair() -> None:
    defensive = {d.notation for d in DEFENSIVE}
    found = {
        (i.stronger.notation, i.weaker.notation)
        for i in implications()
        if {i.stronger.notation, i.weaker.notation} & defensive
    }
    assert found == _DEFENSIVE_PAIRS
    # A fallback is implied by its original, never the same desideratum.
    assert not any(
        i.equivalent
        for i in implications()
        if {i.stronger.notation, i.weaker.notation} & defensive
    )


@pytest.mark.spec("CEH-12-015")
def test_counting_once_keeps_a_fallback_beside_its_original() -> None:
    """``F ≺ P`` implies ``(F ∨ M) ≺ P`` and is not the same desideratum,
    so both count; ``F ≺ M`` and ``F ≺ Dt`` share a baseline and order
    different events, so both count too."""
    f_p = desideratum_by_notation(r"$\evF \prec \evP$")
    fallback = _named(r"$(\evF \lor \evM) \prec \evP$")
    assert count_once((f_p, fallback)) == (f_p, fallback)
    f_m, f_dt = _named(r"$\evF \prec \evM$"), _named(r"$\evF \prec \evDt$")
    assert count_once((f_m, f_dt)) == (f_m, f_dt)


def _settled(notation: str, steps: list[Event]) -> bool | None:
    """Whether the walk *steps* name has settled *notation* met or broken."""
    query = desideratum_by_notation(notation).query
    prefix = replay(ONE_VENDOR_MODEL, steps)
    return ChanceValues(ONE_VENDOR_MODEL, query).reading(prefix).settled


_TO_FIX = [Event(K.V, 1), Event(K.VALIDATED, 1), Event(K.ACCEPTED, 1)]


@pytest.mark.spec("CEH-12-003")
@pytest.mark.parametrize(
    ("steps", "credits"),
    [
        pytest.param([*_TO_FIX, Event(K.F, 1), Event(K.P)], 2, id="fix-first"),
        pytest.param(
            [*_TO_FIX, Event(K.MITIGATION), Event(K.P), Event(K.F, 1)],
            1,
            id="mitigation-only",
        ),
        pytest.param([*_TO_FIX, Event(K.P), Event(K.F, 1)], 0, id="neither"),
    ],
)
def test_a_fix_first_earns_the_original_and_its_fallback(
    steps: list[Event], credits: int
) -> None:
    """A fix first earns ``F ≺ P`` and ``(F ∨ M) ≺ P``, a mitigation
    only the fallback, and neither nothing (ADR-0228)."""
    met = [
        _settled(notation, steps)
        for notation in (
            r"$\evF \prec \evP$",
            r"$(\evF \lor \evM) \prec \evP$",
        )
    ]
    assert met.count(True) == credits
    assert met.count(False) == 2 - credits


# ---------------------------------------------------------------------------
# AC-4: a fix that comes with no mitigation ever meets F ≺ M
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-12-012")
def test_a_fix_with_no_mitigation_ever_meets_fix_first() -> None:
    """A complete history in which the fix comes and no mitigation, no
    detection and no published fact ever does."""
    after_fix = [Event(K.P), Event(K.X), Event(K.A), Event(K.D, 1)]
    prefix = replay(
        ONE_VENDOR_MODEL,
        [*_TO_FIX, Event(K.F, 1), *after_fix, Event(K.CLOSED, 1)],
    )
    assert not ONE_VENDOR_MODEL.steps(prefix.state)
    seen = {e for step in prefix.history for e in step}
    assert Event(K.F, 1) in seen
    assert not {e.kind for e in seen} & OPTIONAL_EVENTS
    query = _named(r"$\evF \prec \evM$").query
    assert ChanceValues(ONE_VENDOR_MODEL, query).at(prefix) == 1


def test_a_desideratum_of_two_orderings_with_two_seconds_has_no_sides() -> (
    None
):
    """A standing, a margin and a goal name one right side, so a query of
    two orderings before different events is refused, not read in part."""
    both = Desideratum(
        notation="two orderings",
        theme=Theme.DEFENSE,
        origin=Origin.DEFENSIVE_FACTS,
        model=ModelName.ONE_VENDOR,
        query=OrderingQuery(
            (
                Ordering(Event(K.F, 1), Event(K.P)),
                Ordering(Event(K.MITIGATION), Event(K.X)),
            ),
            frozenset(),
        ),
    )
    with pytest.raises(ValueError, match="different events"):
        sides(both)
    (before,), after, each = sides(_named(r"$\evDtpub \prec \evA$"))
    assert (before, after, each) == (
        Event(K.DETECTION_PUBLISHED),
        Event(K.A),
        False,
    )
    fallback, _, each = sides(_named(r"$(\evF \lor \evM) \prec \evP$"))
    assert (fallback, each) == ((Event(K.F, 1), Event(K.MITIGATION)), False)


def test_several_orderings_with_a_group_on_the_left_have_no_sides() -> None:
    """Several orderings before one event list one first event each, so a
    group among them, whose first member alone is ordered, is refused."""
    grouped = Desideratum(
        notation="a group among several",
        theme=Theme.DEFENSE,
        origin=Origin.DEFENSIVE_FACTS,
        model=ModelName.ONE_VENDOR,
        query=OrderingQuery(
            (
                Ordering(Event(K.F, 1), Event(K.P)),
                Ordering(
                    FirstOf(frozenset({Event(K.MITIGATION), Event(K.D, 1)})),
                    Event(K.P),
                ),
            ),
            frozenset(),
        ),
    )
    with pytest.raises(ValueError, match="first of a group"):
        sides(grouped)


@pytest.mark.parametrize(
    "seen",
    [
        frozenset(),
        frozenset({K.MITIGATION}),
        frozenset({K.MITIGATION, K.MITIGATION_PUBLISHED}),
        frozenset({K.DETECTION, K.DETECTION_PUBLISHED, K.FIX_PUBLISHED}),
        OPTIONAL_EVENTS,
    ],
    ids=["none", "m", "mpub", "dtpub-fpub", "all"],
)
def test_the_events_a_case_has_had_are_the_inverse_of_its_facts(
    seen: frozenset[EventKind],
) -> None:
    """A published fact has had its available fact too (CEH-12-008)."""
    assert defense_events(defenses_of(seen)) == seen
    assert defense_events(NO_DEFENSES) == frozenset()
