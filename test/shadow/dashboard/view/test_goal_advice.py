"""The goal-by-goal case advice as the page lays it out (ADR-0235): the
one picker for whose options, each option's desiderata best state first
with a shared one once, what beats a beaten option, what has to go right,
and the exact likelihoods only on request.

Spec: SHD-03-011, SHD-03-012, SHD-03-018, SHD-03-020 to SHD-03-023.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from test.measure.advice.cases import CASES
from test.measure.history.builders import (
    CM,
    EMBARGO_2,
    OWNER,
    VENDOR,
    VENDOR_2,
    Ledger,
    coordinating_vendor_ledger,
    invited_proposal_ledger,
    seat_unnotified_vendor,
    seat_vendor,
    two_vendors_ledger,
)
from vultron.core.states.participant_embargo_consent import PEC_Trigger
from vultron.measure.advice import (
    COORDINATOR,
    GROUP_ORDER,
    LOSING_MOVES,
    NOBODY,
    TAKEN_AS_GIVEN,
    CaseGoals,
    Concern,
    GoalJudgment,
    Group,
    Move,
    OptionJudgment,
    Premise,
    case_desiderata,
    case_goals,
    given_text,
    vendor_controller,
)
from vultron.measure.baselines import (
    PUBLIC_COMPLETION,
    Desideratum,
    Event,
    EventKind,
    VendorDesideratum,
    scope_desiderata,
)
from vultron.measure.history import derive_case
from vultron.measure.standing import (
    DesideratumStatus,
    PECOption,
    case_standing,
)
from vultron.shadow.dashboard.view import goal_advice as gv
from vultron.shadow.dashboard.view.desiderata import DESIDERATUM_BADGES
from vultron.shadow.dashboard.view.goal_advice.rows import change_text
from vultron.shadow.dashboard.view.goal_advice.text import GIVE_UP_LEADS

NAMES = {OWNER: "Owner", VENDOR: "Vendor A", VENDOR_2: "Vendor B"}
_S = DesideratumStatus


def _goals(ledger: Ledger) -> CaseGoals:
    case = ledger.case_ledger()
    history, _ = derive_case(case)
    return case_goals(case_standing(case), history)


@pytest.fixture(scope="module")
def two_vendors() -> CaseGoals:
    return _goals(two_vendors_ledger())


def _labels(groups: list[gv.GoalGroupView]) -> list[str]:
    return [o.label for g in groups for o in g.options]


def _option(groups: list[gv.GoalGroupView], label: str) -> gv.GoalOptionView:
    (found,) = [o for g in groups for o in g.options if o.label == label]
    return found


@pytest.mark.spec("SHD-03-020")
def test_the_one_picker_offers_the_whole_case_and_every_participant(
    two_vendors: CaseGoals,
) -> None:
    choices = gv.whose_choices(two_vendors)
    assert choices == (None, OWNER, VENDOR, VENDOR_2)
    assert [gv.whose_label(c, NAMES) for c in choices] == [
        gv.WHOLE_CASE,
        "Owner",
        "Vendor A",
        "Vendor B",
    ]


@pytest.mark.spec("SHD-03-019", "SHD-03-020")
def test_the_pick_changes_the_options_and_not_the_desiderata(
    two_vendors: CaseGoals,
) -> None:
    """Vendor B's fix is in its own list and the whole case's, not in
    Vendor A's; every view judges the same desiderata."""
    case = gv.goal_group_views(two_vendors, None, NAMES)
    vendor_a = gv.goal_group_views(two_vendors, VENDOR, NAMES)
    vendor_b = gv.goal_group_views(two_vendors, VENDOR_2, NAMES)
    fix = "Vendor B: Fix Ready"
    assert fix in _labels(case)
    assert fix in _labels(vendor_b)
    assert fix not in _labels(vendor_a)
    assert all(label.startswith("Vendor A: ") for label in _labels(vendor_a))
    assert set(_labels(vendor_a)) < set(_labels(case))
    # Each option reads alike in every view.  Which vendors share a row can
    # differ between options: a published fix needs the vendor's own fix
    # in its projection, so an option may move one vendor's reading of
    # (Fpub ∨ Mpub) ≺ X and not another's (#6909).
    by_option = {
        o.label: frozenset((r["Desideratum"], r["For"]) for r in o.goals)
        for g in case
        for o in g.options
    }
    for groups in (vendor_a, vendor_b):
        for g in groups:
            for o in g.options:
                rows = frozenset((r["Desideratum"], r["For"]) for r in o.goals)
                assert rows == by_option[o.label]
    judged = {
        frozenset(r["Desideratum"] for r in o.goals)
        for groups in (case, vendor_a, vendor_b)
        for g in groups
        for o in g.options
    }
    assert len(judged) == 1


@pytest.mark.spec("SHD-03-011")
def test_the_groups_come_in_the_advices_order_with_their_words(
    two_vendors: CaseGoals,
) -> None:
    groups = gv.goal_group_views(two_vendors, None, NAMES)
    assert [g.group for g in groups] == list(GROUP_ORDER)
    assert [g.title for g in groups] == [
        "No harm",
        "Trade-offs",
        "Neutral",
        "Beaten",
    ]
    assert all(g.note and g.empty for g in groups)
    view = two_vendors.view()
    for group in groups:
        assert [o.label for o in group.options] == [
            gv.Names(two_vendors, NAMES).option(a.option)
            for a in view.group(group.group)
        ]


@pytest.mark.spec("SHD-03-010", "SHD-03-022")
def test_each_option_lists_each_desideratum_best_state_first_a_shared_one_once(
    two_vendors: CaseGoals,
) -> None:
    groups = gv.goal_group_views(two_vendors, None, NAMES)
    order = [
        DESIDERATUM_BADGES[s]
        for s in (_S.MET, _S.IN_PLAY, _S.BROKEN, _S.NO_LONGER_APPLIES)
    ]
    for option in (o for g in groups for o in g.options):
        keys = [(r["Desideratum"], r["For"]) for r in option.goals]
        assert len(keys) == len(set(keys))
        shared = [r for r in option.goals if r["For"] == gv.EVERY_VENDOR]
        assert {r["Events"] for r in shared} >= {"P ≺ X", "X ≺ A", "P ≺ A"}
        assert not [
            r
            for r in option.goals
            if r["Events"] == "P ≺ X" and r["For"] != gv.EVERY_VENDOR
        ]
        states = [r["State"] for r in option.goals]
        assert set(states) <= set(order)
        met = [i for i, s in enumerate(states) if s == order[0]]
        played = [i for i, s in enumerate(states) if s == order[1]]
        if met and played:
            assert max(met) < min(played)
        for row in option.goals:
            in_play = row["State"] == order[1]
            assert bool(row["Zone"]) == in_play
            assert bool(row["Mark"]) == in_play
            assert "Likelihood" not in row


@pytest.mark.spec("SHD-03-023")
def test_the_exact_likelihoods_are_shown_only_on_request(
    two_vendors: CaseGoals,
) -> None:
    (plain,) = gv.goal_group_views(two_vendors, None, NAMES)[0].options[:1]
    (exact,) = gv.goal_group_views(two_vendors, None, NAMES, exact=True)[
        0
    ].options[:1]
    assert all("Likelihood" not in r for r in plain.goals)
    for row in exact.goals:
        in_play = row["State"] == DESIDERATUM_BADGES[_S.IN_PLAY]
        assert bool(row["Likelihood"]) == in_play
        assert bool(row["Chance value"]) == in_play
        if in_play:
            Fraction(str(row["Likelihood"]))
            Fraction(str(row["Chance value"]))


def _shared_and_own() -> tuple[Desideratum, Desideratum, Desideratum]:
    (shared,) = [d for d in scope_desiderata() if gv.goal_code(d) == "P ≺ X"]
    (own,) = [d for d in scope_desiderata() if gv.goal_code(d) == "F ≺ P"]
    (deployed,) = [d for d in scope_desiderata() if gv.goal_code(d) == "D ≺ P"]
    return shared, own, deployed


def _in_play(
    desideratum: Desideratum, vendor: int, likelihood: Fraction
) -> GoalJudgment:
    return GoalJudgment(
        VendorDesideratum(desideratum, vendor),
        _S.IN_PLAY,
        _S.IN_PLAY,
        likelihood,
        likelihood,
    )


@pytest.mark.spec("SHD-03-010", "SHD-03-022")
def test_copies_of_a_shared_desideratum_that_differ_keep_a_row_each() -> None:
    """Alike copies are one row for every vendor; the rows go met, in
    play, lost, then unknown; copies that differ get a row per reading,
    each naming the vendors that share it, best reading first."""
    shared, own, deployed = _shared_and_own()
    half, tenth = Fraction(1, 2), Fraction(1, 10)
    alike = (
        _in_play(shared, 1, half),
        _in_play(shared, 2, half),
        GoalJudgment(VendorDesideratum(own, 1), _S.MET, _S.IN_PLAY),
        GoalJudgment(VendorDesideratum(own, 2), _S.UNKNOWN, _S.UNKNOWN),
        GoalJudgment(VendorDesideratum(deployed, 1), _S.BROKEN, _S.IN_PLAY),
    )
    shown = gv.shown_goals(alike)
    assert [(s.goal.key, s.vendors, s.every_vendor) for s in shown] == [
        (VendorDesideratum(own, 1), (1,), False),
        (VendorDesideratum(shared, 1), (1, 2), True),
        (VendorDesideratum(deployed, 1), (1,), False),
        (VendorDesideratum(own, 2), (2,), False),
    ]
    # Vendor 2 reads it unlikely; vendors 1 and 3 read it a toss-up.
    differ = (
        _in_play(shared, 1, half),
        _in_play(shared, 2, tenth),
        _in_play(shared, 3, half),
    )
    assert [(s.vendors, s.every_vendor) for s in gv.shown_goals(differ)] == [
        ((1, 3), False),
        ((2,), False),
    ]


@pytest.mark.spec("SHD-03-022", "SHD-03-023")
def test_a_reading_counts_exact_numbers_only_when_they_are_shown() -> None:
    """Two toss-ups with different exact likelihoods read alike, unless
    the exact numbers are shown."""
    shared, _, _ = _shared_and_own()
    copies = (
        _in_play(shared, 1, Fraction(1, 2)),
        _in_play(shared, 2, Fraction(2, 5)),
    )
    assert [s.vendors for s in gv.shown_goals(copies)] == [(1, 2)]
    assert [s.vendors for s in gv.shown_goals(copies, exact=True)] == [
        (1,),
        (2,),
    ]


@pytest.mark.spec("SHD-03-024")
def test_a_reading_row_counts_its_vendors_and_names_the_first_few() -> None:
    """A row of a shared desideratum says how many vendors share its
    reading, and names them up to the limit."""
    shared, _, _ = _shared_and_own()
    count = gv.NAMED_VENDORS + 3
    vendors = tuple(f"urn:uuid:v{n}" for n in range(1, count + 2))
    names = {v: f"Vendor {n}" for n, v in enumerate(vendors, start=1)}
    goals = CaseGoals("urn:uuid:case-1", vendors=vendors)
    (case,) = [c for c in CASES if c.name == "ready-unready embargo"]
    judgment = OptionJudgment(
        case.options[0],
        (
            *(
                _in_play(shared, n, Fraction(1, 2))
                for n in range(1, count + 1)
            ),
            _in_play(shared, count + 1, Fraction(1, 10)),
        ),
    )
    rows = gv.goal_rows(judgment, gv.Names(goals, names))
    assert [(r["For"], r["Vendors"]) for r in rows] == [
        (
            ", ".join(f"Vendor {n}" for n in range(1, gv.NAMED_VENDORS + 1))
            + " and 3 more",
            count,
        ),
        (f"Vendor {count + 1}", 1),
    ]


@pytest.mark.spec("SHD-03-011")
def test_a_beaten_option_names_what_beats_it_and_where(
    two_vendors: CaseGoals,
) -> None:
    groups = gv.goal_group_views(two_vendors, None, NAMES)
    (beaten,) = [g for g in groups if g.group is Group.BEATEN]
    assert beaten.options
    named = gv.Names(two_vendors, NAMES)
    for option, advised in zip(
        beaten.options, two_vendors.view().group(Group.BEATEN), strict=True
    ):
        assert len(option.beaten_by) == len(advised.beaten_by)
        for line, by in zip(option.beaten_by, advised.beaten_by, strict=True):
            assert line.startswith(f"Beaten by {named.option(by.option)} on ")
            assert named.goals_text(by.better_on) in line
    for group in groups:
        if group.group is not Group.BEATEN:
            assert all(not o.beaten_by for o in group.options)


@pytest.mark.spec("SHD-03-012", "SHD-03-018")
def test_the_whole_case_lists_needs_by_who_must_act_and_asks_no_one(
    two_vendors: CaseGoals,
) -> None:
    groups = gv.goal_group_views(two_vendors, None, NAMES)
    options = [o for g in groups for o in g.options]
    assert any(o.needed for o in options)
    for option in options:
        assert option.asks == ()
        who = [str(r["Who must act"]) for r in option.needed]
        people = [w for w in who if w != gv.NOBODY_LABEL]
        assert who == sorted(people) + [w for w in who if w == gv.NOBODY_LABEL]
        assert all("Up to" not in r for r in option.needed)
        assert set(who) <= {"Owner", "Vendor A", "Vendor B", gv.NOBODY_LABEL}


@pytest.mark.spec("SHD-03-012", "SHD-03-018")
def test_a_participants_view_sorts_needs_for_it_and_asks_the_others(
    two_vendors: CaseGoals,
) -> None:
    groups = gv.goal_group_views(two_vendors, VENDOR, NAMES)
    options = [o for g in groups for o in g.options]
    assert any(o.asks for o in options)
    order = list(gv.CONCERN_LABELS.values())
    for option in options:
        up_to = [order.index(str(r["Up to"])) for r in option.needed]
        assert up_to == sorted(up_to)
        for row in option.needed:
            mine = row["Who must act"] == "Vendor A"
            assert (row["Up to"] == gv.CONCERN_LABELS[Concern.IN_VIEW]) == mine
        for line in option.asks:
            assert line.startswith(
                (
                    "Ask Owner to take that action:",
                    "Ask Vendor B to take that action:",
                )
            )
            assert "At stake: " in line
            assert "Vendor A to take" not in line


@pytest.mark.spec("SHD-03-021")
def test_a_controller_is_named_by_the_participants_that_hold_it() -> None:
    """A vendor that owns the case names the coordinator's options, and a
    case with no coordinator names the role."""
    goals = _goals(coordinating_vendor_ledger())
    named = gv.Names(goals, NAMES)
    assert named.controller(COORDINATOR) == "Vendor A"
    assert named.controller(vendor_controller(2)) == "Vendor B"
    labels = _labels(gv.goal_group_views(goals, VENDOR, NAMES))
    assert "Vendor A: Public Awareness" in labels
    assert "Vendor A: Fix Deployed" in labels
    no_coordinator = goals._replace(
        seats={
            VENDOR: frozenset({vendor_controller(1)}),
            VENDOR_2: frozenset(),
        }
    )
    assert (
        gv.Names(no_coordinator, NAMES).controller(COORDINATOR)
        == "coordinator"
    )
    assert gv.Names(goals, NAMES).controller(NOBODY) == gv.NOBODY_LABEL


@pytest.mark.spec("SHD-03-026")
def test_an_answer_to_an_invite_is_named_by_its_participant_and_embargo() -> (
    None
):
    """A participant's answers to its open embargo Invite are listed in its
    view and in the whole case's, each named by the participant and the
    embargo it answers (#6677)."""
    goals = _goals(invited_proposal_ledger())
    whole = _labels(gv.goal_group_views(goals, None, NAMES))
    mine = _labels(gv.goal_group_views(goals, VENDOR, NAMES))
    agree = f"Vendor A: Agree to the embargo ({EMBARGO_2})"
    decline = f"Vendor A: Decline the embargo ({EMBARGO_2})"
    assert {agree, decline} <= set(mine)
    assert {
        agree,
        decline,
        f"Owner: Agree to the embargo ({EMBARGO_2})",
    } <= set(whole)
    assert not [label for label in mine if label.startswith("Owner:")]


@pytest.mark.spec("SHD-03-029")
def test_an_agreement_shows_its_premise_in_full_words() -> None:
    """A goal an agreement is taken as given to advance shows the premise
    in full words, never a short label (ADR-0240); a decline shows none."""
    goals = _goals(invited_proposal_ledger())
    names = gv.Names(goals, NAMES)
    by_trigger = {
        j.option.trigger: j
        for j in goals.judgments
        if isinstance(j.option, PECOption) and j.option.participant == VENDOR
    }
    given = given_text(Premise.EMBARGO_LOWERS_PUBLICATION)
    agreed = [
        r["Change"] for r in gv.goal_rows(by_trigger[PEC_Trigger.AGREE], names)
    ]
    declined = [
        r["Change"]
        for r in gv.goal_rows(by_trigger[PEC_Trigger.DECLINE], names)
    ]
    assert sum(given in str(c) for c in agreed) == 2
    assert not any(TAKEN_AS_GIVEN in str(c) for c in declined)


@pytest.mark.spec("SHD-03-029")
def test_a_walk_move_and_a_premise_are_both_shown() -> None:
    """A goal the walk moves and an option is also taken as given to
    advance shows the walk's move, then the premise in full words."""
    goal = GoalJudgment(
        case_desiderata(1)[0],
        DesideratumStatus.IN_PLAY,
        DesideratumStatus.IN_PLAY,
        likelihood=Fraction(9, 10),
        chance=Fraction(1, 2),
        premise=Premise.EMBARGO_LOWERS_PUBLICATION,
    )
    assert change_text(goal) == (
        f"{Move.IMPROVES_ODDS.value};"
        f" {given_text(Premise.EMBARGO_LOWERS_PUBLICATION)}"
    )
    assert change_text(replace(goal, premise=None)) == Move.IMPROVES_ODDS.value


def test_a_notice_names_the_vendor_it_reaches() -> None:
    """A notice is the coordinator's to send, so its label names the
    vendor it reaches; the case manager and the owner both hold the
    coordinator."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    seat_unnotified_vendor(ledger, VENDOR_2)
    goals = _goals(ledger)
    named = gv.Names(goals, {**NAMES, CM: "Manager"})
    (notice,) = [
        j.option
        for j in goals.judgments
        if not isinstance(j.option, PECOption)
        and j.option.event == Event(EventKind.V, 2)
    ]
    assert goals.holders(COORDINATOR) == (CM, OWNER)
    assert named.option(notice) == (
        "Manager or Owner: Vendor Awareness (Vendor B)"
    )
    assert named.event(Event(EventKind.F, 2)) == "Fix Ready (Vendor B)"
    assert named.event(Event(EventKind.P)) == "Public Awareness"


def test_a_view_with_no_option_says_whose() -> None:
    assert gv.no_options_text(None) == gv.NO_CASE_OPTIONS
    assert gv.no_options_text(VENDOR) == gv.NO_OPTIONS


def test_the_gives_up_line_has_a_lead_for_every_losing_move() -> None:
    """Every move an option gives up by leads its part of the "gives up"
    line, so no desideratum it gives up drops out of the text."""
    assert set(GIVE_UP_LEADS) == LOSING_MOVES


def test_each_option_sums_up_what_it_gains_and_gives_up(
    two_vendors: CaseGoals,
) -> None:
    """The summary counts a shared desideratum once, and the "gives up"
    text names the desiderata it breaks, then those it raises the risk to,
    each list led by its move."""
    named = gv.Names(two_vendors, NAMES)
    groups = gv.goal_group_views(two_vendors, None, NAMES)
    view = two_vendors.view()
    for group in groups:
        for option, advised in zip(
            group.options, view.group(group.group), strict=True
        ):
            judgment = advised.judgment
            gains = {named.goals_text((g.key,)) for g in judgment.gains}
            losses = [g.key for g in judgment.gives_up]
            assert option.summary == (
                f"gains {len(gains)}, gives up {len({named.goals_text((k,)) for k in losses})}"
            )
            led = [
                f"{lead} {named.goals_text(keys)}"
                for move, lead in (
                    (Move.BREAKS, "breaks"),
                    (Move.RAISES_RISK, "raises risk to"),
                )
                if (
                    keys := [
                        g.key for g in judgment.gives_up if g.move is move
                    ]
                )
            ]
            assert option.gives_up == "; ".join(led)
    publish = _option(groups, "Owner: Public Awareness")
    assert publish.gives_up.startswith(
        "breaks Fix Deployed before Public Awareness (Vendor A); "
    )
    assert "Fix Ready before Public Awareness (Vendor B)" in publish.gives_up
    proposal = _option(groups, "Owner: Embargo Proposal")
    assert proposal.gives_up == (
        "raises risk to Fix Ready before Embargo Exit on Its Own Terms"
        " (Vendor B)"
    )


def test_a_row_says_its_move_and_an_in_zone_move_shows_only_its_mark(
    two_vendors: CaseGoals,
) -> None:
    """A row's change says "meets" or "breaks" for good, and "improves
    odds" or "raises risk" for a move to another zone.  A rise or fall
    inside a zone shows only as its mark: the row's change is empty, and
    the option neither gains nor gives it up."""
    groups = gv.goal_group_views(two_vendors, None, NAMES)
    changes = {
        row["Change"] for g in groups for o in g.options for row in o.goals
    }
    assert changes == {"", "meets", "breaks", "improves odds", "raises risk"}
    proposal = _option(groups, "Owner: Embargo Proposal")
    (inside,) = [
        row
        for row in proposal.goals
        if row["Desideratum"]
        == "Embargo Exit on Its Own Terms before Public Awareness"
    ]
    assert (inside["Zone"], inside["Mark"], inside["Change"]) == (
        "unlikely",
        "+",
        "",
    )
    assert proposal.summary == "gains 1, gives up 1"
    assert "Embargo Exit on Its Own Terms before Public" not in (
        proposal.gives_up
    )


def test_a_goal_of_several_orderings_names_each_first_event() -> None:
    assert gv.goal_label(PUBLIC_COMPLETION) == (
        "Public Awareness, Embargo Exit before Report Closure"
    )
    assert gv.goal_code(PUBLIC_COMPLETION) == "P, Ex ≺ C"
