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
"""The terms check marks each proposal and Case Owner decision (CEH-09).

``notes/embargo-terms.md`` § "The Marks for Each Decision" is the table each
parametrized case below follows, one row and column at a time.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from test.measure.preferences._terms_support import TermsHistory, day
from vultron.measure.preferences import (
    TermsDecision,
    TermsMark,
    TermsRelation,
    TermsRule,
)
from vultron.measure.preferences.terms import one_year_after

P, A, R = TermsDecision.PROPOSE, TermsDecision.ACCEPT, TermsDecision.REJECT
GOOD, BAD, NONE = TermsMark.GOOD, TermsMark.BAD, TermsMark.NO_MARK
E1, E2, E3, E4 = (f"urn:uuid:embargo-{n}" for n in range(1, 5))

#: The end time, in days, each scenario's decided terms state.  The embargo
#: in force, when there is one, ends on day 30.
_ENDS = {
    "first": 30,
    "extension": 70,  # adds 40 days, more than the 30-day threshold
    "shortening": 20,
    "past_one_year": 400,
    "same_end": 30,
}


def _decide(
    scenario: str, decision: TermsDecision, *, ready: bool
) -> TermsHistory:
    """A case whose last event is *decision* on E2, or on E1 for a first
    proposal, with every vendor's fix ready or not."""
    case = TermsHistory()
    case.aware()
    if ready:
        case.fixed()
    target = E1
    if scenario not in ("first", "past_one_year"):
        case.propose(E1, day(30))
        case.start(E1, day(30))
        target = E2
    end = day(_ENDS[scenario])
    case.propose(target, end)
    if decision is A:
        case.start(target, end, replaces=None if target == E1 else E1)
    elif decision is R:
        case.reject(target)
    return case


_ROWS = [
    # scenario, decision, (rule, not-ready mark, ready mark)
    ("first", R, TermsRule.REJECT_ONLY_PROPOSAL, BAD, GOOD),
    ("first", P, TermsRule.FIRST_PROPOSAL, GOOD, NONE),
    ("first", A, TermsRule.FIRST_PROPOSAL, GOOD, NONE),
    # Not ready, an extension that is neither small nor quorum-agreed gets
    # no mark (CEH-09-018); test_reasonable_extension.py marks the others.
    ("extension", P, TermsRule.EXTENSION, NONE, BAD),
    ("extension", A, TermsRule.EXTENSION, NONE, BAD),
    ("extension", R, TermsRule.REJECT_EXTENSION, NONE, GOOD),
    ("shortening", P, TermsRule.SHORTENING, NONE, GOOD),
    ("shortening", A, TermsRule.SHORTENING, NONE, GOOD),
    ("shortening", R, TermsRule.REJECT_SHORTENING, NONE, BAD),
    ("past_one_year", P, TermsRule.PAST_ONE_YEAR, BAD, BAD),
    ("past_one_year", A, TermsRule.PAST_ONE_YEAR, BAD, BAD),
    ("past_one_year", R, TermsRule.REJECT_PAST_ONE_YEAR, GOOD, GOOD),
    ("same_end", P, TermsRule.NOT_LISTED, NONE, NONE),
    ("same_end", A, TermsRule.NOT_LISTED, NONE, NONE),
    ("same_end", R, TermsRule.NOT_LISTED, NONE, NONE),
]


@pytest.mark.spec("CEH-09-001")
@pytest.mark.parametrize("ready", [False, True], ids=["not_ready", "ready"])
@pytest.mark.parametrize(
    ("scenario", "decision", "rule", "not_ready", "is_ready"),
    _ROWS,
    ids=[f"{s}-{d}" for s, d, *_ in _ROWS],
)
def test_each_row_of_the_table_gives_its_mark(
    scenario: str,
    decision: TermsDecision,
    rule: TermsRule,
    not_ready: TermsMark,
    is_ready: TermsMark,
    ready: bool,
) -> None:
    target = E1 if scenario in ("first", "past_one_year") else E2
    mark = _decide(scenario, decision, ready=ready).mark(decision, target)
    assert (mark.rule, mark.mark, mark.fixes_ready) == (
        rule,
        is_ready if ready else not_ready,
        ready,
    )


@pytest.mark.spec("CEH-09-015")
def test_an_extension_records_the_time_it_adds() -> None:
    mark = _decide("extension", P, ready=True).mark(P, E2)
    assert mark.relation is TermsRelation.EXTENSION
    assert (mark.in_force, mark.added) == (E1, timedelta(days=40))
    shortening = _decide("shortening", P, ready=True).mark(P, E2)
    assert (shortening.relation, shortening.added) == (
        TermsRelation.SHORTENING,
        None,
    )


@pytest.mark.spec("CEH-09-005")
def test_terms_with_no_end_time_get_no_mark() -> None:
    """Terms stating no end time cannot be compared, so the table names
    no row for them."""
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(30))
    case.start(E1, day(30))
    case.propose(E2, None)
    case.reject(E2)
    for decision in (P, R):
        mark = case.mark(decision, E2)
        assert (mark.relation, mark.rule, mark.mark) == (
            TermsRelation.UNKNOWN,
            TermsRule.NOT_LISTED,
            NONE,
        )


@pytest.mark.spec("CEH-09-014")
def test_unordered_terms_beside_other_open_proposals_get_no_mark() -> None:
    """Terms stating no end time cannot be the earliest-ending of several,
    but the only open proposal is the earliest whatever it states."""
    several = TermsHistory()
    several.aware()
    several.propose(E1, None)
    several.propose(E2, day(30))
    several.reject(E1)
    alone = TermsHistory()
    alone.aware()
    alone.propose(E1, None)
    alone.reject(E1)
    assert several.mark(R, E1).rule is TermsRule.NOT_LISTED
    assert (alone.mark(R, E1).rule, alone.mark(R, E1).mark) == (
        TermsRule.REJECT_ONLY_PROPOSAL,
        BAD,
    )


# -- several open proposals (EP-08-001, EP-08-005) -------------------------


def _three_first_proposals() -> TermsHistory:
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(30))
    case.propose(E2, day(60))
    case.propose(E3, day(400))
    return case


@pytest.mark.spec("CEH-09-013")
def test_accepting_the_earliest_ending_first_proposal_is_a_first_proposal() -> (
    None
):
    case = _three_first_proposals()
    case.start(E1, day(30))
    mark = case.mark(A, E1)
    assert (mark.relation, mark.rule, mark.mark) == (
        TermsRelation.FIRST,
        TermsRule.FIRST_PROPOSAL,
        GOOD,
    )


@pytest.mark.spec("CEH-09-014")
def test_accepting_or_rejecting_a_later_ending_first_proposal_gets_no_mark() -> (
    None
):
    accepted = _three_first_proposals()
    accepted.start(E2, day(60))
    rejected = _three_first_proposals()
    rejected.reject(E2)
    for case, decision in ((accepted, A), (rejected, R)):
        mark = case.mark(decision, E2)
        assert (mark.rule, mark.mark) == (TermsRule.LATER_FIRST_PROPOSAL, NONE)


@pytest.mark.spec("CEH-09-013")
def test_rejecting_the_earliest_ending_of_several_is_rejecting_the_only_one() -> (
    None
):
    case = _three_first_proposals()
    case.reject(E1)
    mark = case.mark(R, E1)
    assert (mark.rule, mark.mark) == (TermsRule.REJECT_ONLY_PROPOSAL, BAD)


@pytest.mark.spec("CEH-09-008")
def test_a_later_ending_first_proposal_past_one_year_keeps_its_mark() -> None:
    accepted = _three_first_proposals()
    accepted.start(E3, day(400))
    rejected = _three_first_proposals()
    rejected.reject(E3)
    assert accepted.mark(A, E3).mark is BAD
    assert rejected.mark(R, E3).mark is GOOD
    assert rejected.mark(R, E3).rule is TermsRule.REJECT_PAST_ONE_YEAR


@pytest.mark.spec("CEH-09-013")
def test_each_proposal_joining_open_first_proposals_is_still_good() -> None:
    marks = _three_first_proposals().marks()
    assert [(m.embargo_id, m.mark) for m in marks] == [
        (E1, GOOD),
        (E2, GOOD),
        (E3, BAD),
    ]


def _two_revisions_open(*, ready: bool = True) -> TermsHistory:
    """E1 in force to day 30; revisions E2 (day 70) and E3 (day 90) open."""
    case = TermsHistory()
    case.aware()
    if ready:
        case.fixed()
    case.propose(E1, day(30))
    case.start(E1, day(30))
    case.propose(E2, day(70))
    case.propose(E3, day(90))
    return case


@pytest.mark.spec("CEH-09-006")
def test_only_the_first_rejection_among_open_revisions_is_marked() -> None:
    case = _two_revisions_open()
    case.reject(E2)
    case.reject(E3)
    first, later = case.mark(R, E2), case.mark(R, E3)
    assert (first.rule, first.mark) == (TermsRule.REJECT_EXTENSION, GOOD)
    assert (later.rule, later.mark) == (TermsRule.LATER_REJECTION, NONE)


@pytest.mark.spec("CEH-09-006")
def test_a_revision_proposed_after_the_first_rejection_is_marked_alone() -> (
    None
):
    """It was not open when the first revision was rejected, so it is a
    decision of its own."""
    case = _two_revisions_open()
    case.reject(E2)
    case.propose(E4, day(100))
    case.reject(E3)
    case.reject(E4)
    assert case.mark(R, E3).rule is TermsRule.LATER_REJECTION
    assert (case.mark(R, E4).rule, case.mark(R, E4).mark) == (
        TermsRule.REJECT_EXTENSION,
        GOOD,
    )


@pytest.mark.spec("CEH-09-008")
def test_a_later_rejection_of_terms_past_one_year_is_still_good() -> None:
    case = _two_revisions_open()
    case.propose(E4, day(500))
    case.reject(E2)
    case.reject(E4)
    assert (case.mark(R, E4).rule, case.mark(R, E4).mark) == (
        TermsRule.REJECT_PAST_ONE_YEAR,
        GOOD,
    )


@pytest.mark.spec("CEH-09-004")
def test_each_acceptance_moves_the_embargo_decisions_are_judged_against() -> (
    None
):
    """After E2 (day 70) is accepted, E3 (day 90) adds 20 days, not 60."""
    case = _two_revisions_open()
    case.start(E2, day(70), replaces=E1)
    case.reject(E3)
    mark = case.mark(R, E3)
    assert (mark.in_force, mark.added) == (E2, timedelta(days=20))
    assert (mark.rule, mark.mark) == (TermsRule.REJECT_EXTENSION, NONE)


# -- what a proposal is judged on (CEH-09-002, CEH-09-003) -----------------


def _revised_after(
    seen_before_revision: bool | None,
) -> tuple[TermsHistory, int]:
    """E1 (day 30) is replaced by E2 (day 60); then E3 (day 45) is
    proposed by a proposer that saw only E1, saw E2, or states no
    position."""
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(30))
    seen_e1 = case.start(E1, day(30))
    case.propose(E2, day(60))
    case.start(E2, day(60), replaces=E1)
    seen = None if seen_before_revision is None else seen_e1
    if seen_before_revision is False:
        seen = case.next_index - 1
    return case, case.propose(E3, day(45), seen=seen)


@pytest.mark.spec("CEH-09-003")
def test_a_proposal_is_judged_against_the_embargo_at_its_position() -> None:
    case, index = _revised_after(seen_before_revision=True)
    mark = case.mark(P, E3)
    assert (mark.view_log_index, mark.in_force) == (2, E1)
    assert mark.relation is TermsRelation.EXTENSION
    assert mark.log_index == index


@pytest.mark.spec("CEH-09-012")
def test_a_proposal_with_no_position_is_judged_at_its_own_entry() -> None:
    for seen in (None, False):
        case, index = _revised_after(seen_before_revision=seen)
        mark = case.mark(P, E3)
        assert (mark.view_log_index, mark.in_force) == (
            index if seen is None else index - 1,
            E2,
        )
        assert mark.relation is TermsRelation.SHORTENING


@pytest.mark.spec("CEH-09-012")
def test_a_split_position_past_the_tail_is_judged_at_its_own_entry() -> None:
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(30))
    case.start(E1, day(30))
    index = case.propose(E2, day(60), seen=10)
    mark = case.mark(P, E2)
    assert (mark.view_log_index, mark.in_force) == (index, E1)


@pytest.mark.spec("CEH-09-003")
def test_a_proposer_that_held_no_entry_makes_a_first_proposal() -> None:
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(30))
    case.start(E1, day(30))
    case.propose(E2, day(60), seen=-1)
    mark = case.mark(P, E2)
    assert (mark.view_log_index, mark.relation, mark.mark) == (
        -1,
        TermsRelation.FIRST,
        GOOD,
    )


# -- fix readiness (CEH-09-002) --------------------------------------------


@pytest.mark.spec("CEH-09-002")
def test_a_vendor_not_at_vf_leaves_the_fix_not_ready() -> None:
    """A partly fixed vendor stays at ``Vf``, so it has no ``F``: one fixed
    vendor beside it does not make every fix ready."""
    other = "https://example.org/actors/vendor-2"
    case = TermsHistory()
    case.aware()
    case.aware(other)
    case.fixed()
    case.propose(E1, day(30))
    case.reject(E1)
    mark = case.mark(R, E1)
    assert (mark.fixes_ready, mark.mark) == (False, BAD)


@pytest.mark.spec("CEH-09-002")
def test_a_vendor_aware_only_after_the_decision_does_not_change_its_mark() -> (
    None
):
    """Readiness is read as it stands at the decision: a vendor that
    becomes aware later does not reach back."""
    other = "https://example.org/actors/vendor-2"
    case = TermsHistory()
    case.aware()
    case.fixed()
    case.propose(E1, day(30))
    case.reject(E1)
    before = case.marks()
    case.aware(other)
    case.propose(E2, day(40))
    after = case.marks()
    assert after[: len(before)] == before
    assert [(m.fixes_ready, m.mark) for m in before] == [
        (True, NONE),
        (True, GOOD),
    ]
    assert after[-1].fixes_ready is False


@pytest.mark.spec("CEH-09-002")
def test_a_vf_after_the_decision_does_not_change_its_mark() -> None:
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(30))
    case.reject(E1)
    before = case.mark(R, E1)
    case.fixed()
    assert case.mark(R, E1) == before
    assert (before.fixes_ready, before.mark) == (False, BAD)


@pytest.mark.spec("CEH-09-002")
def test_a_proposal_reads_readiness_at_its_position() -> None:
    case = TermsHistory()
    case.aware()
    seen = case.propose(E1, day(30))
    case.start(E1, day(30))
    case.fixed()
    case.propose(E2, day(20), seen=seen)
    case.propose(E3, day(20))
    assert case.mark(P, E2).fixes_ready is False
    assert case.mark(P, E3).fixes_ready is True


@pytest.mark.spec("CEH-09-002")
def test_with_no_vendor_no_fix_is_ready() -> None:
    case = TermsHistory()
    case.propose(E1, day(30))
    assert case.mark(P, E1).fixes_ready is False


# -- the extension threshold (CEH-09-009) ----------------------------------


def _extension_by(added: timedelta) -> TermsHistory:
    case = TermsHistory()
    case.aware()
    case.fixed()
    case.propose(E1, day(30))
    case.start(E1, day(30))
    case.propose(E2, day(30) + added)
    return case


@pytest.mark.spec("CEH-09-017")
def test_the_threshold_defaults_to_30_days() -> None:
    from vultron.measure.preferences import EMBARGO_EXTENSION_THRESHOLD

    assert timedelta(days=30) == EMBARGO_EXTENSION_THRESHOLD


@pytest.mark.spec("CEH-09-009")
@pytest.mark.parametrize(
    ("added", "expected"),
    [
        (timedelta(days=30) - timedelta(seconds=1), NONE),
        (timedelta(days=30), NONE),
        (timedelta(days=30) + timedelta(seconds=1), BAD),
    ],
    ids=["just_below", "at", "just_above"],
)
def test_an_extension_is_bad_only_above_the_threshold(
    added: timedelta, expected: TermsMark
) -> None:
    assert _extension_by(added).mark(P, E2).mark is expected


@pytest.mark.spec("CEH-09-016")
def test_a_caller_passes_another_threshold() -> None:
    case = _extension_by(timedelta(days=10))
    assert case.mark(P, E2).mark is NONE
    assert case.mark(P, E2, threshold=timedelta(days=7)).mark is BAD
    with pytest.raises(ValueError, match="negative"):
        case.marks(threshold=timedelta(seconds=-1))


# -- past one year (CEH-09-007, CEH-09-008) ---------------------------------


@pytest.mark.spec("CEH-09-007")
def test_one_year_counts_from_the_decisions_commit_stamp() -> None:
    """Terms past one year when proposed can be within it when accepted."""
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(370), committed_at=day(0))
    case.start(E1, day(370), committed_at=day(10))
    assert (case.mark(P, E1).past_one_year, case.mark(P, E1).mark) == (
        True,
        BAD,
    )
    assert (case.mark(A, E1).past_one_year, case.mark(A, E1).mark) == (
        False,
        GOOD,
    )


@pytest.mark.spec("CEH-09-007")
def test_one_year_is_a_calendar_year() -> None:
    leap = datetime(2028, 2, 29, 12, tzinfo=UTC)
    assert one_year_after(leap) == datetime(2029, 2, 28, 12, tzinfo=UTC)
    assert one_year_after(day(0)) == datetime(2027, 1, 1, tzinfo=UTC)
    case = TermsHistory()
    case.propose(E1, datetime(2027, 1, 1, tzinfo=UTC), committed_at=day(0))
    case.propose(E2, datetime(2027, 1, 1, 1, tzinfo=UTC), committed_at=day(0))
    assert case.mark(P, E1).past_one_year is False
    assert case.mark(P, E2).past_one_year is True


@pytest.mark.spec("CEH-09-010")
def test_terms_past_90_days_are_marked_by_the_table_alone() -> None:
    """No justification is read: a 200-day first proposal is good."""
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(200))
    assert (case.mark(P, E1).rule, case.mark(P, E1).mark) == (
        TermsRule.FIRST_PROPOSAL,
        GOOD,
    )


# -- the walk over the embargo events --------------------------------------


@pytest.mark.spec("CEH-09-004")
def test_after_an_exit_a_proposal_is_a_first_proposal_again() -> None:
    """An exit of an embargo no longer in force changes nothing."""
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(30))
    case.start(E1, day(30))
    case.propose(E2, day(40))
    case.start(E2, day(40), replaces=E1)
    case.exit(E1)
    case.propose(E3, day(50))
    case.exit(E2)
    case.propose(E4, day(60))
    assert case.mark(P, E3).in_force == E2
    assert (case.mark(P, E4).relation, case.mark(P, E4).mark) == (
        TermsRelation.FIRST,
        GOOD,
    )


@pytest.mark.spec("CEH-09-004")
def test_an_acceptance_whose_proposal_the_history_lacks_is_still_judged() -> (
    None
):
    """As a merge missing the proposal leaves it, beside an open one."""
    case = TermsHistory()
    case.aware()
    case.propose(E2, day(60))
    case.start(E1, day(30))
    mark = case.mark(A, E1)
    assert (mark.rule, mark.mark, mark.decided_by) == (
        TermsRule.FIRST_PROPOSAL,
        GOOD,
        None,
    )
