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
"""A participant's answers to its own embargo Invite, judged goal by goal
(#6677, SHD-03-026, SHD-03-027, SHD-03-028, SHD-03-029, SHD-09-016, SHD-09-031)."""

from __future__ import annotations

from fractions import Fraction

import pytest

from test.measure.history.builders import (
    EMBARGO_2,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    invited_proposal_ledger,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
)
from vultron.measure.advice import (
    PREMISE_TEXT,
    CaseGoals,
    Controller,
    ControllerKind,
    GoalJudgment,
    InviteGoal,
    Mark,
    Move,
    OptionJudgment,
    Premise,
    beats,
    case_desiderata,
    case_goals,
    judge_option,
    option_label,
    participant_controller,
)
from vultron.measure.advice.hindsight import (
    CONSENT_ONLY,
    NO_ADVICE,
    HindsightMark,
    NarrativeMark,
    PointBefore,
    RecordedAnswer,
    advice_gap,
    hindsight_mark,
    recorded_answers,
)
from vultron.measure.advice.hindsight.taken import Machine, machine_of
from vultron.measure.advice.premises import D_BEFORE_P, E_BEFORE_P
from vultron.measure.baselines import EventKind, VendorDesideratum
from vultron.measure.history import ReachedState, derive_case
from vultron.measure.standing import (
    CaseConsent,
    ConsentRow,
    DesideratumStatus,
    PECOption,
    StandingGap,
    case_consent,
    case_point,
)

_S = EmbargoConsentState


def _proposed_ledger() -> Ledger:
    return invited_proposal_ledger()


def _goals(ledger: Ledger) -> CaseGoals:
    history, _ = derive_case(ledger.case_ledger())
    return case_goals(case_point(ledger.case_ledger()).record, history)


def _answer(
    goals: CaseGoals, who: str, trigger: PEC_Trigger
) -> OptionJudgment:
    (found,) = [
        j
        for j in goals.judgments
        if isinstance(j.option, PECOption)
        and (j.option.participant, j.option.trigger) == (who, trigger)
    ]
    return found


def _goal(judgment: OptionJudgment, notation: str) -> GoalJudgment:
    (found,) = [
        g
        for g in judgment.goals
        if isinstance(g.key, VendorDesideratum)
        and g.key.desideratum.notation == notation
    ]
    return found


def _invited_at(goals: CaseGoals, who: str) -> int:
    (found,) = [
        k.invited_at
        for k in goals.desiderata
        if isinstance(k, InviteGoal) and k.participant == who
    ]
    return found


@pytest.fixture(scope="module")
def proposed() -> CaseGoals:
    return _goals(_proposed_ledger())


# --- the consent rows a case reads ---


def test_the_case_reads_each_invited_row_of_an_open_proposal() -> None:
    history, _ = derive_case(_proposed_ledger().case_ledger())
    consent = case_consent(history)
    assert consent.proposals == (EMBARGO_2,)
    assert consent.in_force is None
    assert consent.owners == frozenset({OWNER})
    assert consent.rows == (
        ConsentRow(OWNER, EMBARGO_2, _S.INVITED),
        ConsentRow(VENDOR, EMBARGO_2, _S.INVITED),
    )
    assert consent.row(REPORTER, EMBARGO_2) is _S.UNINVITED
    assert consent.owner_row() is _S.INVITED


_ONE = ("e1",)
_TWO = ("e1", "e2")


@pytest.mark.parametrize(
    ("proposals", "rows", "expected"),
    [
        (_ONE, (), None),
        (_ONE, ((OWNER, "e1", _S.INVITED),), _S.INVITED),
        (_ONE, ((OWNER, "e1", _S.DECLINED),), _S.DECLINED),
        (_ONE, ((OWNER, "e1", _S.AGREED),), None),
        (
            _TWO,
            ((OWNER, "e1", _S.DECLINED), (OWNER, "e2", _S.TIMED_OUT)),
            _S.TIMED_OUT,
        ),
        (_TWO, ((OWNER, "e1", _S.DECLINED),), None),
    ],
    ids=[
        "uninvited",
        "invited",
        "declined",
        "agreed",
        "open-first",
        "one-free",
    ],
)
@pytest.mark.spec("SHD-03-027")
def test_the_owner_row_is_held_only_while_no_proposal_is_free_to_start(
    proposals: tuple[str, ...],
    rows: tuple[tuple[str, str, EmbargoConsentState], ...],
    expected: EmbargoConsentState | None,
) -> None:
    """A proposal whose Case Owner row is neither open nor declined can
    start, so the walk then holds no row (MSM-07-037)."""
    consent = CaseConsent(
        proposals=proposals,
        rows=tuple(ConsentRow(*r) for r in rows),
        owners=frozenset({OWNER}),
    )
    assert consent.owner_row() is expected


def test_only_an_invited_row_has_answers_and_an_answer_moves_its_row() -> None:
    consent = CaseConsent(
        proposals=("e1",),
        rows=(
            ConsentRow(VENDOR, "e1", _S.INVITED),
            ConsentRow(REPORTER, "e1", _S.DECLINED),
        ),
    )
    agree, decline = consent.answers()
    assert (agree.name, decline.name) == ("pec.agree", "pec.decline")
    assert {a.participant for a in consent.answers()} == {VENDOR}
    assert consent.after(decline).row(VENDOR, "e1") is _S.DECLINED
    stale = PECOption(
        participant=REPORTER,
        embargo_id="e1",
        trigger=PEC_Trigger.AGREE,
        source=_S.DECLINED,
    )
    with pytest.raises(ValueError, match="not an open answer"):
        consent.after(stale)


def test_an_answer_option_refuses_a_trigger_that_is_no_answer() -> None:
    with pytest.raises(ValueError, match="no answer to an Invite"):
        PECOption(
            participant=VENDOR,
            embargo_id="e1",
            trigger=PEC_Trigger.TIME_OUT,
            source=_S.INVITED,
        )
    with pytest.raises(ValueError, match="takes no agree"):
        PECOption(
            participant=VENDOR,
            embargo_id="e1",
            trigger=PEC_Trigger.AGREE,
            source=_S.AGREED,
        )


# --- the answers as options (AC-1) ---


@pytest.mark.spec("SHD-03-026")
def test_each_invitee_answer_is_an_open_option_of_its_participant(
    proposed: CaseGoals,
) -> None:
    answers = [
        j.option for j in proposed.judgments if isinstance(j.option, PECOption)
    ]
    assert [(a.participant, a.name) for a in answers] == [
        (OWNER, "pec.agree"),
        (OWNER, "pec.decline"),
        (VENDOR, "pec.agree"),
        (VENDOR, "pec.decline"),
    ]
    vendor_view = proposed.view(VENDOR)
    listed = [
        a.option
        for a in vendor_view.options
        if isinstance(a.option, PECOption)
    ]
    assert {a.participant for a in listed} == {VENDOR}
    assert participant_controller(VENDOR) in proposed.seats[VENDOR]
    assert not proposed.view(REPORTER).options
    for judgment in proposed.judgments:
        assert [g.key for g in judgment.goals] == list(proposed.desiderata)


@pytest.mark.spec("SHD-03-026")
@pytest.mark.spec("SHD-03-027")
def test_an_owner_answer_that_lets_the_embargo_start_raises_an_embargo_goal(
    proposed: CaseGoals,
) -> None:
    """The Case Owner's agreement keeps the proposal free to start, so the
    embargo starting before public awareness rises above its chance value,
    which counts the chance the Case Owner declines; its decline lowers it."""
    agree = _goal(_answer(proposed, OWNER, PEC_Trigger.AGREE), E_BEFORE_P)
    decline = _goal(_answer(proposed, OWNER, PEC_Trigger.DECLINE), E_BEFORE_P)
    assert agree.mark in (Mark.UP, Mark.JUMP_UP)
    assert agree.likelihood is not None
    assert agree.chance is not None
    assert agree.likelihood > agree.chance
    assert decline.mark in (Mark.DOWN, Mark.JUMP_DOWN)


@pytest.mark.spec("SHD-03-029")
def test_any_agreement_beats_a_decline_on_the_embargo_goals(
    proposed: CaseGoals,
) -> None:
    """The maintainer's ranking (2026-12-10): accepting is better than
    declining.  The walk cannot show a vendor's agreement, so it is taken as
    given to advance the embargo and the fix deployed before public under
    ADR-0240's first premise; its decline binds no one and moves nothing."""
    agree = _answer(proposed, VENDOR, PEC_Trigger.AGREE)
    decline = _answer(proposed, VENDOR, PEC_Trigger.DECLINE)
    for notation in E_BEFORE_P, D_BEFORE_P:
        goal = _goal(agree, notation)
        assert goal.premise is Premise.EMBARGO_LOWERS_PUBLICATION
        assert goal.advances
        assert not goal.harms
    own = InviteGoal(VENDOR, EMBARGO_2, _invited_at(proposed, VENDOR))
    assert {
        g.key.desideratum.notation
        for g in agree.gains
        if isinstance(g.key, VendorDesideratum)
    } == {E_BEFORE_P, D_BEFORE_P}
    assert not agree.gives_up
    assert all(g.premise is None for g in decline.goals)
    assert all(g.mark in (None, Mark.SAME) for g in decline.goals)
    assert [g.key for g in decline.gains] == [own]
    assert beats(agree, decline)
    assert not beats(decline, agree)


@pytest.mark.spec("SHD-03-029")
def test_the_owners_agreement_keeps_the_walks_embargo_goal(
    proposed: CaseGoals,
) -> None:
    """The walk shows the Case Owner's agreement to a proposal on the
    embargo goal (MSM-07-037), so only the fix deployed before public is
    taken as given; the walk's own reading is kept."""
    agree = _answer(proposed, OWNER, PEC_Trigger.AGREE)
    assert _goal(agree, E_BEFORE_P).premise is None
    deployed = _goal(agree, D_BEFORE_P)
    assert deployed.premise is Premise.EMBARGO_LOWERS_PUBLICATION
    decline = _answer(proposed, OWNER, PEC_Trigger.DECLINE)
    assert all(g.premise is None for g in decline.goals)
    assert beats(agree, decline)


def test_a_premise_is_asserted_only_on_a_goal_in_play() -> None:
    key = case_desiderata(1)[0]
    with pytest.raises(ValueError, match="taken as given"):
        GoalJudgment(
            key,
            DesideratumStatus.MET,
            DesideratumStatus.IN_PLAY,
            premise=Premise.EMBARGO_LOWERS_PUBLICATION,
        )
    assert PREMISE_TEXT[Premise.EMBARGO_LOWERS_PUBLICATION].startswith(
        "An embargo makes publication less likely"
    )


@pytest.mark.spec("SHD-03-029")
def test_a_premise_stands_over_a_fall_the_walk_reads_and_keeps_its_zone() -> (
    None
):
    """A goal taken as given advances and is not harmed even where the walk
    reads a fall, and it keeps the walk's lower zone in the comparison."""
    key = case_desiderata(1)[0]
    fell = GoalJudgment(
        key,
        DesideratumStatus.IN_PLAY,
        DesideratumStatus.IN_PLAY,
        likelihood=Fraction(1, 2),
        chance=Fraction(9, 10),
        premise=Premise.EMBARGO_LOWERS_PUBLICATION,
    )
    assert fell.move is Move.RAISES_RISK
    assert fell.advances
    assert not fell.harms
    held = GoalJudgment(
        key,
        DesideratumStatus.IN_PLAY,
        DesideratumStatus.IN_PLAY,
        likelihood=Fraction(9, 10),
        chance=Fraction(9, 10),
    )
    assert fell.compared is not None
    assert held.compared is not None
    assert held.compared > fell.compared


@pytest.mark.spec("SHD-03-028")
def test_no_embargo_start_is_open_while_the_owner_declines() -> None:
    ledger = _proposed_ledger()
    ledger.answer(OWNER, EMBARGO_2, accept=False)
    goals = _goals(ledger)
    assert goals.consent.owner_row() is _S.DECLINED
    events = {
        j.option.event.kind
        for j in goals.judgments
        if not isinstance(j.option, PECOption)
    }
    assert EventKind.EMBARGO_START not in events
    assert EventKind.EMBARGO_REJECTED in events


def test_an_answer_is_labelled_by_its_name_and_participant() -> None:
    option = PECOption(
        participant=VENDOR,
        embargo_id="e1",
        trigger=PEC_Trigger.AGREE,
        source=_S.INVITED,
    )
    assert option_label(option) == f"pec.agree by {VENDOR}"


# --- the answer's hindsight mark (AC-3) ---


def _point_before(ledger: Ledger, count: int) -> PointBefore:
    head = Ledger(entries=ledger.entries[:count])
    return PointBefore.of(case_point(head.case_ledger()))


@pytest.mark.spec("SHD-09-016")
def test_an_owners_own_answer_to_an_open_invite_is_graded() -> None:
    ledger = _proposed_ledger()
    index = ledger.answer(OWNER, EMBARGO_2, accept=True)
    history, _ = derive_case(ledger.case_ledger())
    answers = recorded_answers(history, index)
    assert [(a.participant, a.trigger) for a in answers] == [
        (OWNER, PEC_Trigger.AGREE)
    ]
    point = _point_before(ledger, index)
    mark = hindsight_mark(
        index,
        ReachedState(),
        ReachedState(),
        lambda: point,
        OWNER,
        changes_consent=True,
        answers=answers,
    )
    assert mark.mark in (HindsightMark.NOT_BEATEN, HindsightMark.BEATEN)
    assert isinstance(mark.option, PECOption)
    assert mark.option.participant == OWNER
    assert mark.goals is not None
    assert E_BEFORE_P not in {g.desideratum for g in mark.goals.lost}


@pytest.mark.spec("SHD-09-031")
def test_a_consent_entry_no_open_answer_makes_is_not_graded() -> None:
    """An answer sent by another actor than its participant, and an
    invitation, record no participant's own answer to an open Invite."""
    ledger = _proposed_ledger()
    index = ledger.answer(OWNER, EMBARGO_2, accept=True)
    history, _ = derive_case(ledger.case_ledger())
    point = _point_before(ledger, index)
    by_other = hindsight_mark(
        index,
        ReachedState(),
        ReachedState(),
        lambda: point,
        VENDOR,
        changes_consent=True,
        answers=recorded_answers(history, index),
    )
    invitation = hindsight_mark(
        index - 1,
        ReachedState(),
        ReachedState(),
        lambda: point,
        OWNER,
        changes_consent=True,
        answers=recorded_answers(history, index - 1),
    )
    for mark in by_other, invitation:
        assert (mark.mark, mark.note) == (
            HindsightMark.NOT_GRADED,
            CONSENT_ONLY,
        )


def _consent_mark(
    point: PointBefore | None,
    actor: str,
    answers: tuple[RecordedAnswer, ...],
) -> NarrativeMark:
    return hindsight_mark(
        7,
        ReachedState(),
        ReachedState(),
        lambda: point,
        actor,
        changes_consent=True,
        answers=answers,
    )


@pytest.mark.spec("SHD-09-031")
def test_a_consent_entry_with_two_answers_or_a_closed_row_is_not_graded() -> (
    None
):
    """An entry recording two answers is no single option; an own answer to
    a row that was not open before it (here, before the Invite) answers no
    open Invite."""
    ledger = _proposed_ledger()
    index = ledger.answer(OWNER, EMBARGO_2, accept=True)
    before = _point_before(ledger, index)
    agree = RecordedAnswer(OWNER, EMBARGO_2, PEC_Trigger.AGREE)
    both = (agree, RecordedAnswer(VENDOR, EMBARGO_2, PEC_Trigger.AGREE))
    two = _consent_mark(before, OWNER, both)
    # Before the Case Owner's Invite: the proposal is open, its row is not.
    uninvited = _point_before(ledger, index - 2)
    assert uninvited.judged is not None
    closed = _consent_mark(uninvited, OWNER, (agree,))
    for mark in two, closed:
        assert (mark.mark, mark.note) == (
            HindsightMark.NOT_GRADED,
            CONSENT_ONLY,
        )


@pytest.mark.spec("SHD-09-019")
def test_an_answer_with_no_advice_before_it_says_why_it_is_not_graded() -> (
    None
):
    """A gap before the answer names the gap; no point, or no joint point,
    before it is no advice."""
    agree = (RecordedAnswer(OWNER, EMBARGO_2, PEC_Trigger.AGREE),)
    gap = StandingGap(missing_log_indices=[3])
    gapped = _consent_mark(PointBefore((), gap, None), OWNER, agree)
    assert (gapped.mark, gapped.note) == (
        HindsightMark.NOT_GRADED,
        advice_gap(gap),
    )
    for point in None, PointBefore((), None, None):
        mark = _consent_mark(point, OWNER, agree)
        assert (mark.mark, mark.note) == (HindsightMark.NOT_GRADED, NO_ADVICE)


def test_an_answer_changes_the_consent_machine() -> None:
    option = PECOption(
        participant=VENDOR,
        embargo_id="e1",
        trigger=PEC_Trigger.AGREE,
        source=_S.INVITED,
    )
    assert machine_of(option) is Machine.CONSENT


def test_a_participant_controller_names_its_participant_and_no_other() -> None:
    with pytest.raises(ValueError, match="participant's controller names"):
        Controller(ControllerKind.PARTICIPANT)
    with pytest.raises(ValueError, match="names no participant"):
        Controller(ControllerKind.NOBODY, participant=VENDOR)
    assert str(participant_controller(VENDOR)) == VENDOR


def test_judging_an_answer_that_is_not_open_is_refused(
    proposed: CaseGoals,
) -> None:
    point = case_point(_proposed_ledger().case_ledger())
    assert point.prefix is not None
    stale = PECOption(
        participant=REPORTER,
        embargo_id=EMBARGO_2,
        trigger=PEC_Trigger.AGREE,
        source=_S.INVITED,
    )
    with pytest.raises(ValueError, match="not an open answer here"):
        judge_option(
            point.prefix, stale, proposed.desiderata, consent=point.consent
        )
    with pytest.raises(ValueError, match="not an open answer here"):
        judge_option(point.prefix, stale, proposed.desiderata)
