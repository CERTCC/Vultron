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
"""The reasonable extension of the terms check (VP-14-016, CEH-09-018 to
CEH-09-030).

While some vendor's fix is not ready, an extension that is small, or that a
quorum of participants agreed to, is reasonable: proposing or accepting it is
good and rejecting it bad (``notes/embargo-terms.md`` § "The reasonable
extension").  Each case below has the first embargo, E1, in force for 40
days from its activation, so the default small-extension share of
one-quarter allows 10 days in total.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from fractions import Fraction

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    CM,
    EMBARGO_2,
    OWNER,
    REPORTER,
    VENDOR,
    VENDOR_2,
)
from test.measure.preferences._support import extended_ledger
from test.measure.preferences._terms_support import T0, TermsHistory, day
from vultron.measure import preferences
from vultron.measure.history import case_event_history
from vultron.measure.preferences import (
    EmbargoTermsMark,
    ExtensionShares,
    TermsDecision,
    TermsMark,
    TermsRule,
    path_preferences,
)
from vultron.measure.preferences.reasonable import FirstEmbargo
from vultron.measure.standing import case_standing

P, A, R = TermsDecision.PROPOSE, TermsDecision.ACCEPT, TermsDecision.REJECT
GOOD, BAD, NONE = TermsMark.GOOD, TermsMark.BAD, TermsMark.NO_MARK
E1, E2, E3 = (f"urn:uuid:embargo-{n}" for n in range(1, 4))

_LENGTH = timedelta(days=40)
#: The most a small extension adds at the default share: a quarter of 40.
_QUARTER = timedelta(days=10)
_LATE = "https://example.org/actors/late"


def _in_force(
    *, ready: bool = False, length: timedelta = _LENGTH
) -> tuple[TermsHistory, datetime]:
    """A case with E1 in force for *length* from its activation, the
    vendor's fix ready or not; returns it and E1's end time."""
    case = TermsHistory()
    case.aware()
    if ready:
        case.fixed()
    case.propose(E1, None)
    activated_at = T0 + timedelta(hours=case.next_index)
    end = activated_at + length
    case.start(E1, end)
    return case, end


def _decide(
    case: TermsHistory, decision: TermsDecision, end: datetime
) -> None:
    """Propose E2 ending at *end*, then accept or reject it."""
    case.propose(E2, end)
    if decision is A:
        case.start(E2, end, replaces=E1)
    elif decision is R:
        case.reject(E2)


def _quorum_case(*answers: tuple[str, bool]) -> TermsHistory:
    """E1 in force; the Case Owner, the CASE_MANAGER, the reporter and the
    vendor seated; E2, a large extension, proposed and answered as
    *answers* say."""
    case, end = _in_force()
    case.seat(OWNER, "CASE_OWNER")
    case.seat(CM, "CASE_MANAGER")
    case.seat(REPORTER, "REPORTER")
    case.seat(VENDOR, "VENDOR")
    case.propose(E2, end + timedelta(days=30))
    for actor, agreed in answers:
        case.answer(actor, E2, agreed=agreed)
    return case


_ALL_AGREE = ((REPORTER, True), (VENDOR, True))


# -- the marks (CEH-09-018, CEH-09-019) --------------------------------------


@pytest.mark.spec("CEH-09-018")
@pytest.mark.spec("CEH-09-019")
@pytest.mark.parametrize(
    ("decision", "rule", "expected"),
    [
        (P, TermsRule.EXTENSION, GOOD),
        (A, TermsRule.EXTENSION, GOOD),
        (R, TermsRule.REJECT_EXTENSION, BAD),
    ],
)
def test_a_small_extension_is_good_to_propose_or_accept_and_bad_to_reject(
    decision: TermsDecision, rule: TermsRule, expected: TermsMark
) -> None:
    case, end = _in_force()
    _decide(case, decision, end + timedelta(days=5))
    mark = case.mark(decision, E2)
    assert (mark.small, mark.rule, mark.mark) == (True, rule, expected)


@pytest.mark.spec("CEH-09-018")
@pytest.mark.parametrize("decision", [P, A, R])
def test_an_extension_neither_small_nor_agreed_gets_no_mark(
    decision: TermsDecision,
) -> None:
    case, end = _in_force()
    _decide(case, decision, end + timedelta(days=11))
    mark = case.mark(decision, E2)
    assert (mark.small, mark.quorum_agreed, mark.mark) == (False, False, NONE)


@pytest.mark.spec("CEH-09-018")
@pytest.mark.parametrize("decision", [P, A])
def test_once_every_fix_is_ready_a_small_extension_takes_the_ready_rule(
    decision: TermsDecision,
) -> None:
    """Below the 30-day threshold a ready case's extension gets no mark,
    small or not."""
    case, end = _in_force(ready=True)
    _decide(case, decision, end + timedelta(days=5))
    mark = case.mark(decision, E2)
    assert (mark.small, mark.fixes_ready, mark.mark) == (True, True, NONE)


@pytest.mark.spec("CEH-09-018")
@pytest.mark.parametrize(
    ("decision", "expected"), [(P, BAD), (A, BAD), (R, GOOD)]
)
def test_a_small_extension_past_one_year_stays_bad(
    decision: TermsDecision, expected: TermsMark
) -> None:
    """A 360-day embargo's quarter is 90 days, so 20 more are small, and
    past one year."""
    case, end = _in_force(length=timedelta(days=360))
    _decide(case, decision, end + timedelta(days=20))
    mark = case.mark(decision, E2)
    assert (mark.small, mark.past_one_year, mark.mark) == (
        True,
        True,
        expected,
    )


# -- the small rule (CEH-09-020 to CEH-09-023) -------------------------------


@pytest.mark.spec("CEH-09-020")
def test_an_extension_of_exactly_the_share_is_small_and_no_more() -> None:
    case, end = _in_force()
    case.propose(E2, end + _QUARTER)
    case.propose(E3, end + _QUARTER + timedelta(seconds=1))
    assert case.mark(P, E2).small is True
    assert case.mark(P, E3).small is False


@pytest.mark.spec("CEH-09-020")
def test_a_run_of_extensions_is_counted_in_total() -> None:
    """Two extensions of a quarter each: the second adds half past E1."""
    case, end = _in_force()
    case.propose(E2, end + _QUARTER)
    case.start(E2, end + _QUARTER, replaces=E1)
    case.propose(E3, end + 2 * _QUARTER)
    case.start(E3, end + 2 * _QUARTER, replaces=E2)
    assert case.mark(A, E2).small is True
    second = case.mark(A, E3)
    assert second.added == _QUARTER
    assert (second.small, second.mark) == (False, NONE)


@pytest.mark.spec("CEH-09-020")
def test_after_an_exit_an_extension_is_measured_against_the_first_embargo() -> (
    None
):
    """E1 ends; E3 starts 100 days later; an extension of E3 by one day ends
    far more than a quarter of E1's length past E1's end, so it is not
    small."""
    case, end = _in_force()
    case.exit(E1)
    case.propose(E3, end + timedelta(days=130))
    case.start(E3, end + timedelta(days=130))
    case.propose(E2, end + timedelta(days=131))
    mark = case.mark(P, E2)
    assert (mark.in_force, mark.added) == (E3, timedelta(days=1))
    assert (mark.small, mark.mark) == (False, NONE)


@pytest.mark.spec("CEH-09-021")
def test_the_length_runs_from_the_activation_not_the_proposal() -> None:
    """E1 is proposed on day 0 and activated on day 10, ending on day 50: its
    length is 40 days, so 11 more are not small (50 days would allow 12.5)."""
    case = TermsHistory()
    case.aware()
    case.propose(E1, day(50), committed_at=day(0))
    case.start(E1, day(50), committed_at=day(10))
    case.propose(E2, day(61), committed_at=day(11))
    assert case.mark(P, E2).small is False


@pytest.mark.spec("CEH-09-020")
def test_terms_the_check_cannot_measure_are_not_small() -> None:
    """Terms or a first embargo stating no end time add no time the check
    can read."""
    first = FirstEmbargo(log_index=3, start=day(0), end_time=day(40))
    share = Fraction(1, 4)
    assert first.is_small(day(45), share) is True
    assert first.is_small(None, share) is False
    endless = FirstEmbargo(log_index=3, start=day(0), end_time=None)
    assert endless.is_small(day(45), share) is False
    assert FirstEmbargo.of(TermsHistory().history()) is None


@pytest.mark.spec("CEH-09-022")
def test_a_caller_passes_another_small_extension_share() -> None:
    case, end = _in_force()
    case.shares = ExtensionShares(small_extension_share=Fraction(1, 2))
    case.propose(E2, end + timedelta(days=20))
    mark = case.mark(P, E2)
    assert (mark.small, mark.mark) == (True, GOOD)


@pytest.mark.spec("CEH-09-023")
def test_the_small_extension_share_defaults_to_one_quarter() -> None:
    assert vars(preferences).get("SMALL_EXTENSION_SHARE") == Fraction(1, 4)
    assert ExtensionShares().small_extension_share == Fraction(1, 4)


# -- the quorum rule (VP-14-016, CEH-09-024 to CEH-09-029) -------------------


@pytest.mark.spec("VP-14-016")
@pytest.mark.spec("CEH-09-024")
@pytest.mark.parametrize(
    ("decision", "rule", "expected"),
    [(A, TermsRule.EXTENSION, GOOD), (R, TermsRule.REJECT_EXTENSION, BAD)],
)
def test_a_decision_on_a_quorum_agreed_extension_is_marked(
    decision: TermsDecision, rule: TermsRule, expected: TermsMark
) -> None:
    case = _quorum_case(*_ALL_AGREE)
    if decision is A:
        case.start(E2, case.mark(P, E2).end_time, replaces=E1)
    else:
        case.reject(E2)
    mark = case.mark(decision, E2)
    assert (mark.small, mark.quorum_agreed) == (False, True)
    assert (mark.rule, mark.mark) == (rule, expected)


@pytest.mark.spec("CEH-09-024")
@pytest.mark.parametrize(
    "answers",
    [((REPORTER, True),), ((REPORTER, True), (VENDOR, False))],
    ids=["unanswered", "declined"],
)
def test_an_unanswered_or_declined_row_has_not_agreed(
    answers: tuple[tuple[str, bool], ...],
) -> None:
    case = _quorum_case(*answers)
    case.reject(E2)
    mark = case.mark(R, E2)
    assert (mark.quorum_agreed, mark.mark) == (False, NONE)


@pytest.mark.spec("CEH-09-024")
def test_an_answer_after_the_decision_does_not_count() -> None:
    case = _quorum_case((REPORTER, True))
    case.reject(E2)
    case.answer(VENDOR, E2)
    assert case.mark(R, E2).quorum_agreed is False


@pytest.mark.spec("CEH-09-024")
def test_a_later_answer_replaces_an_earlier_one() -> None:
    """A participant that agreed, then withdrew, has not agreed."""
    case = _quorum_case(*_ALL_AGREE, (VENDOR, False))
    case.reject(E2)
    assert case.mark(R, E2).quorum_agreed is False


@pytest.mark.spec("CEH-09-025")
def test_the_owner_and_a_manager_only_participant_are_not_counted() -> None:
    """Neither answers, and the other two agreeing is a quorum."""
    case = _quorum_case(*_ALL_AGREE)
    case.reject(E2)
    assert case.mark(R, E2).quorum_agreed is True


@pytest.mark.spec("CEH-09-025")
@pytest.mark.parametrize("agreed", [False, True])
def test_a_case_manager_with_another_role_is_counted(agreed: bool) -> None:
    case = _quorum_case(*_ALL_AGREE)
    case.seat(VENDOR_2, "CASE_MANAGER", "VENDOR")
    if agreed:
        case.answer(VENDOR_2, E2)
    case.reject(E2)
    assert case.mark(R, E2).quorum_agreed is agreed


@pytest.mark.spec("CEH-09-025")
def test_an_inert_invitee_and_a_later_participant_are_not_counted() -> None:
    case = _quorum_case(*_ALL_AGREE)
    case.seat(VENDOR_2, "VENDOR", joined=False)
    case.reject(E2)
    case.seat(_LATE, "VENDOR")
    assert case.mark(R, E2).quorum_agreed is True


@pytest.mark.spec("CEH-09-025")
def test_the_roles_at_the_decision_decide_who_is_counted() -> None:
    """The reporter becomes the Case Owner before the decision, so it is not
    counted, and the vendor's agreement alone is a quorum."""
    case = _quorum_case((VENDOR, True))
    case.seat(REPORTER, "CASE_OWNER")
    case.reject(E2)
    assert case.mark(R, E2).quorum_agreed is True


@pytest.mark.spec("CEH-09-026")
def test_with_no_counted_participant_there_is_no_quorum() -> None:
    case, end = _in_force()
    case.seat(OWNER, "CASE_OWNER")
    case.seat(CM, "CASE_MANAGER")
    _decide(case, R, end + timedelta(days=30))
    mark = case.mark(R, E2)
    assert (mark.quorum_agreed, mark.mark) == (False, NONE)


@pytest.mark.spec("VP-14-016")
@pytest.mark.spec("CEH-09-027")
def test_a_caller_passes_another_quorum_share() -> None:
    case = _quorum_case((REPORTER, True))
    case.shares = ExtensionShares(quorum_share=Fraction(1, 2))
    case.reject(E2)
    mark = case.mark(R, E2)
    assert (mark.quorum_agreed, mark.mark) == (True, BAD)


@pytest.mark.spec("CEH-09-027")
def test_a_share_written_as_a_decimal_is_read_exactly() -> None:
    """0.1 is one-tenth, not the binary fraction just over it, so one of
    ten counted participants agreeing is a quorum."""
    read = ExtensionShares.model_validate({"quorum_share": 0.1})
    assert read.quorum_share == Fraction(1, 10)
    case, end = _in_force()
    voters = [f"https://example.org/actors/p{n}" for n in range(10)]
    for voter in voters:
        case.seat(voter, "VENDOR")
    case.propose(E2, end + timedelta(days=30))
    case.answer(voters[0], E2)
    case.shares = ExtensionShares.model_validate({"quorum_share": 0.1})
    case.reject(E2)
    assert case.mark(R, E2).quorum_agreed is True


@pytest.mark.spec("VP-14-016")
@pytest.mark.spec("CEH-09-028")
def test_the_quorum_share_defaults_to_every_counted_participant() -> None:
    assert vars(preferences).get("EXTENSION_QUORUM_SHARE") == Fraction(1)
    assert ExtensionShares().quorum_share == Fraction(1)


@pytest.mark.spec("CEH-09-029")
def test_a_proposal_is_reasonable_only_when_it_is_small() -> None:
    """The proposal of an extension everyone later agrees to gets no mark;
    the Case Owner's acceptance of it is good."""
    case = _quorum_case(*_ALL_AGREE)
    proposal = case.mark(P, E2)
    case.start(E2, proposal.end_time, replaces=E1)
    assert (proposal.quorum_agreed, proposal.mark) == (False, NONE)
    assert case.mark(A, E2).mark is GOOD


@pytest.mark.spec("CEH-09-027")
@pytest.mark.parametrize(
    "shares",
    [
        {"small_extension_share": Fraction(-1, 4)},
        {"quorum_share": Fraction(0)},
        {"quorum_share": Fraction(3, 2)},
    ],
    ids=["negative_small_share", "zero_quorum", "quorum_past_one"],
)
def test_a_share_out_of_range_is_refused(shares: dict[str, Fraction]) -> None:
    with pytest.raises(ValidationError):
        ExtensionShares.model_validate(shares)


# -- the shares reach the check through a measure run (CEH-09-030) -----------


_HALF = ExtensionShares(small_extension_share=Fraction(1, 2))


def _acceptance(marks: list[EmbargoTermsMark]) -> TermsMark:
    (mark,) = [
        m for m in marks if (m.decision, m.embargo_id) == (A, EMBARGO_2)
    ]
    return mark.mark


@pytest.mark.spec("CEH-09-030")
def test_path_preferences_and_the_standing_pass_the_shares_on() -> None:
    """A one-day extension of a three-day embargo is not small at a quarter
    and is at a half."""
    ledger = extended_ledger()
    history = case_event_history(ledger.case_ledger())
    assert _acceptance(path_preferences(history).case.terms_marks) is NONE
    half = path_preferences(history, extension_shares=_HALF)
    assert _acceptance(half.case.terms_marks) is GOOD
    standing = case_standing(ledger.case_ledger(), extension_shares=_HALF)
    assert standing.path_preferences is not None
    assert _acceptance(standing.path_preferences.case.terms_marks) is GOOD
