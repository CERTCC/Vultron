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
"""Each embargo Invite as an order goal of its invitee: the answer comes
before the timeout (#7043, SHD-03-030 to SHD-03-032)."""

from __future__ import annotations

from fractions import Fraction

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    EMBARGO_2,
    INVITE_DEADLINE,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    invited_proposal_ledger,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
)
from vultron.measure.advice import (
    INVITE_ANSWER_CHANCE,
    CaseGoals,
    Concern,
    GoalJudgment,
    GoalRank,
    InviteGoal,
    Mark,
    Move,
    OptionJudgment,
    Zone,
    beats,
    better_on,
    case_goal_keys,
    case_goals,
    is_neutral,
    is_no_harm,
    judge_invite,
    judge_option,
)
from vultron.measure.advice.hindsight import GoalChange
from vultron.measure.advice.invite_goals import (
    INVITE_GOAL_NOTATION,
    invite_status,
    invite_status_after,
)
from vultron.measure.baselines import (
    SEATED_INVITEE_MODEL,
    STUB_INVITEE_MODEL,
    Event,
    EventKind,
    JointState,
    VendorDesideratum,
    path_counts,
)
from vultron.measure.baselines.consent import ConsentKind
from vultron.measure.baselines.values import (
    CasePrefix,
    case_model,
    deployers,
)
from vultron.measure.baselines.walk import Step
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    EventKind as RecordKind,
    derive_case,
)
from vultron.measure.ledger import LedgerSource
from vultron.measure.preferences import (
    EmbargoInvite,
    InviteEnd,
    case_invites,
)
from vultron.measure.standing import (
    CaseConsent,
    ConsentRow,
    DesideratumStatus,
    PECOption,
    case_point,
    standing_prefix,
)
from vultron.shadow.dashboard.view import goal_advice as gv
from vultron.shadow.dashboard.view.marks import goal_text

_S = DesideratumStatus
_PEC = EmbargoConsentState


def _ledger() -> Ledger:
    """A proposal with the Case Owner, the vendor and the reporter invited:
    the reporter holds no vendor path."""
    ledger = invited_proposal_ledger()
    ledger.invite(REPORTER, EMBARGO_2, INVITE_DEADLINE)
    return ledger


def _goals(ledger: Ledger) -> CaseGoals:
    history, _ = derive_case(ledger.case_ledger())
    return case_goals(case_point(ledger.case_ledger()).record, history)


def _key(goals: CaseGoals, who: str) -> InviteGoal:
    (found,) = [
        k
        for k in goals.desiderata
        if isinstance(k, InviteGoal) and k.participant == who
    ]
    return found


def _on(judgment: OptionJudgment, key: InviteGoal) -> GoalJudgment:
    (found,) = [g for g in judgment.goals if g.key == key]
    return found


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


def _is_answer(judgment: OptionJudgment, who: str) -> bool:
    return (
        isinstance(judgment.option, PECOption)
        and judgment.option.participant == who
    )


@pytest.fixture(scope="module")
def invited() -> CaseGoals:
    return _goals(_ledger())


# --- the chance value ---


@pytest.mark.spec("SHD-03-031")
def test_the_invite_chance_is_both_invitee_models_answered_share() -> None:
    """2/3, a toss-up with both ends included (SHD-03-008)."""
    for model in (SEATED_INVITEE_MODEL, STUB_INVITEE_MODEL):
        assert path_counts(model).answered_share == INVITE_ANSWER_CHANCE
    assert Fraction(2, 3) == INVITE_ANSWER_CHANCE


# --- each Invite read from the history ---


def _event(kind: RecordKind, index: int, **fields: object) -> CaseEvent:
    return CaseEvent.model_validate(
        {
            "kind": kind,
            "semantic_type": MessageSemantics.UPDATE_EMBARGO_CONSENT,
            "log_index": index,
            "committed_at": f"2026-01-01T00:00:{index:02d}+00:00",
            **fields,
        }
    )


def _row(kind: RecordKind, index: int, embargo: str = "e1") -> CaseEvent:
    fields: dict[str, object] = {"participant": VENDOR, "embargo_id": embargo}
    if kind is RecordKind.CONSENT_INVITED:
        fields["rsvp_deadline"] = "2026-02-01T00:00:00+00:00"
    return _event(kind, index, **fields)


@pytest.mark.spec("SHD-03-032")
def test_each_invite_ends_once_by_its_first_answer_or_timeout() -> None:
    """A late answer after a timeout ends nothing; an Invite after a
    timeout opens a new one, and one still waiting is open (EMB-17-003).
    The close's sweep, before the Invite's deadline, times it out
    uncounted (CM-23-014)."""
    history = CaseEventHistory(
        case_id="urn:uuid:case-1",
        source=LedgerSource.COMPLETE_COPY,
        end_confirmed=True,
        events=[
            _row(RecordKind.CONSENT_INVITED, 1),
            _row(RecordKind.CONSENT_AGREED, 2),
            _row(RecordKind.CONSENT_DECLINED, 3),
            _row(RecordKind.CONSENT_INVITED, 4, "e2"),
            _row(RecordKind.CONSENT_TIMED_OUT, 5, "e2"),
            _row(RecordKind.CONSENT_AGREED, 6, "e2"),
            _row(RecordKind.CONSENT_INVITED, 7, "e2"),
            _row(RecordKind.CONSENT_INVITED, 8, "e2"),
            _row(RecordKind.CONSENT_INVITED, 9, "e3"),
            _event(RecordKind.CASE_CLOSED, 10),
            _row(RecordKind.CONSENT_TIMED_OUT, 11, "e3"),
        ],
    )
    assert case_invites(history) == (
        EmbargoInvite(VENDOR, "e1", 1, InviteEnd.ANSWERED),
        EmbargoInvite(VENDOR, "e2", 4, InviteEnd.TIMED_OUT),
        EmbargoInvite(VENDOR, "e2", 7),
        EmbargoInvite(VENDOR, "e3", 9, InviteEnd.CLOSED_OUT),
    )


# --- the four states (AC-2) ---


def _consent(*invites: EmbargoInvite, row: EmbargoConsentState) -> CaseConsent:
    return CaseConsent(
        proposals=("e1",),
        rows=(ConsentRow(REPORTER, "e1", row),),
        invites=invites,
    )


@pytest.mark.parametrize(
    ("end", "row", "expected"),
    [
        (InviteEnd.ANSWERED, _PEC.DECLINED, _S.MET),
        (InviteEnd.TIMED_OUT, _PEC.TIMED_OUT, _S.BROKEN),
        (InviteEnd.CLOSED_OUT, _PEC.TIMED_OUT, _S.NO_LONGER_APPLIES),
        (None, _PEC.INVITED, _S.IN_PLAY),
        (None, _PEC.UNINVITED, _S.NO_LONGER_APPLIES),
    ],
    ids=["answered", "timed-out", "closed-out", "open", "embargo-gone"],
)
@pytest.mark.spec("SHD-03-031")
def test_an_invite_goal_takes_its_state_from_how_the_invite_ended(
    end: InviteEnd | None,
    row: EmbargoConsentState,
    expected: DesideratumStatus,
) -> None:
    """An answer meets it, a timeout at the deadline breaks it, an end that
    leaves it uncounted (the close's timeout, CM-23-014, or an embargo
    gone) makes it no longer apply, and an open Invite is in play."""
    invite = EmbargoInvite(REPORTER, "e1", 3, end)
    consent = _consent(invite, row=row)
    assert invite_status(InviteGoal.of(invite), consent) is expected


def test_an_invite_the_consent_does_not_hold_is_refused() -> None:
    consent = _consent(row=_PEC.INVITED)
    with pytest.raises(ValueError, match="has no Invite"):
        invite_status(InviteGoal(REPORTER, "e1", 3), consent)


@pytest.mark.spec("SHD-03-031")
def test_only_the_invitees_answer_or_a_lost_embargo_moves_it(
    invited: CaseGoals,
) -> None:
    """Each answer of the invitee meets its goal; another participant's
    answer and a step that keeps the embargo leave it in play; a step that
    leaves no embargo proposed or in force makes it no longer apply."""
    key = _key(invited, REPORTER)
    for judgment in invited.judgments:
        goal = _on(judgment, key)
        assert goal.before is _S.IN_PLAY
        option = judgment.option
        if _is_answer(judgment, REPORTER):
            assert goal.state is _S.MET
            assert goal.move is Move.MEETS
        elif isinstance(option, PECOption) or option.state.em not in (
            EM.NONE,
            EM.EXITED,
        ):
            assert goal.state is _S.IN_PLAY
        else:
            assert goal.state is _S.NO_LONGER_APPLIES
            assert goal.move is None
            assert not goal.harms
    rejected = [
        j
        for j in invited.judgments
        if not isinstance(j.option, PECOption)
        and j.option.event.kind is EventKind.EMBARGO_REJECTED
    ]
    assert rejected
    assert _on(rejected[0], key).state is _S.NO_LONGER_APPLIES


@pytest.mark.spec("SHD-03-031")
def test_an_open_invite_is_in_play_at_two_thirds_marked_equal(
    invited: CaseGoals,
) -> None:
    key = _key(invited, REPORTER)
    left_open = [
        g for j in invited.judgments if (g := _on(j, key)).state is _S.IN_PLAY
    ]
    assert left_open
    for goal in left_open:
        assert goal.likelihood == goal.chance == Fraction(2, 3)
        assert goal.zone is Zone.TOSS_UP
        assert goal.mark is Mark.SAME
        assert goal.rank is GoalRank.TOSS_UP


@pytest.mark.parametrize(
    ("act", "expected"),
    [("answer", _S.MET), ("time_out", _S.BROKEN)],
)
@pytest.mark.spec("SHD-03-031")
def test_an_invite_ended_in_the_history_reads_alike_after_every_option(
    act: str, expected: DesideratumStatus
) -> None:
    ledger = _ledger()
    if act == "answer":
        ledger.answer(REPORTER, EMBARGO_2, accept=False)
    else:
        ledger.time_out(REPORTER, EMBARGO_2)
    goals = _goals(ledger)
    key = _key(goals, REPORTER)
    assert not any(_is_answer(j, REPORTER) for j in goals.judgments)
    for judgment in goals.judgments:
        goal = _on(judgment, key)
        assert (goal.before, goal.state) == (expected, expected)


@pytest.mark.spec("SHD-03-031")
def test_an_invite_whose_proposal_was_rejected_no_longer_applies() -> None:
    ledger = _ledger()
    ledger.add(
        "reject_embargo_proposal_on_case",
        "Update",
        OWNER,
        {"id": EMBARGO_2, "type": "EmbargoEvent", "status": "REJECTED"},
    )
    goals = _goals(ledger)
    assert EMBARGO_2 not in goals.consent.proposals
    key = _key(goals, REPORTER)
    for judgment in goals.judgments:
        goal = _on(judgment, key)
        assert (goal.before, goal.state) == (
            _S.NO_LONGER_APPLIES,
            _S.NO_LONGER_APPLIES,
        )


def _prefix(ledger: Ledger) -> CasePrefix:
    history, _ = derive_case(ledger.case_ledger())
    prefix = standing_prefix(case_point(ledger.case_ledger()).record, history)
    assert prefix is not None
    return prefix


def test_an_invite_goal_is_not_judged_without_consent_rows(
    invited: CaseGoals,
) -> None:
    key = _key(invited, REPORTER)
    option = invited.judgments[0].option
    with pytest.raises(ValueError, match="no consent rows"):
        judge_option(_prefix(_ledger()), option, (key,), consent=None)


# --- the ranking: agree, then decline, then no answer ---


@pytest.mark.spec("SHD-03-030")
@pytest.mark.spec("SHD-03-029")
def test_for_an_invitee_agree_beats_decline_and_any_answer_beats_none(
    invited: CaseGoals,
) -> None:
    """The maintainer's ranking (2026-12-10): an answer in time is good
    whatever it says, and accepting is better still.  Both answers meet the
    goal; the agreement is also taken as given to advance the embargo goals
    (SHD-03-029), so it beats the decline; and no option that leaves the
    Invite unanswered beats an answer, while the answer ranks above it on
    the invitee's goal."""
    key = _key(invited, REPORTER)
    agree = _answer(invited, REPORTER, PEC_Trigger.AGREE)
    decline = _answer(invited, REPORTER, PEC_Trigger.DECLINE)
    assert _on(agree, key).state is _on(decline, key).state is _S.MET
    assert beats(agree, decline)
    assert not beats(decline, agree)
    others = [j for j in invited.judgments if not _is_answer(j, REPORTER)]
    assert any(beats(decline, j) for j in others)
    for other in others:
        assert key in better_on(decline, other)
        assert not beats(other, decline)
        assert not beats(other, agree)
    view = invited.view(REPORTER)
    assert [a.option for a in view.options] == [agree.option, decline.option]
    assert view.of(decline.option).beaten_by[0].option == agree.option


@pytest.mark.spec("SHD-03-030")
@pytest.mark.spec("SHD-03-011")
def test_a_decline_is_no_harm_and_rejecting_the_proposal_ranks_lower(
    invited: CaseGoals,
) -> None:
    """Two results of the comparison, which ranks broken and no longer
    applies equal (SHD-03-010).  A non-owner's decline meets its own Invite goal and
    moves nothing else, so it is a no-harm option, not a neutral one.
    Rejecting the proposal makes every open Invite goal of it no longer
    apply: no harm to any of them, but each ranks below an option that
    leaves the Invite open."""
    key = _key(invited, REPORTER)
    decline = _answer(invited, REPORTER, PEC_Trigger.DECLINE)
    assert [g.key for g in decline.gains] == [key]
    assert is_no_harm(decline)
    assert not is_neutral(decline)
    first = invited.judgments[0]
    open_keys = [
        k
        for k in invited.desiderata
        if isinstance(k, InviteGoal) and _on(first, k).before is _S.IN_PLAY
    ]
    assert key in open_keys
    rejected = [
        j
        for j in invited.judgments
        if not isinstance(j.option, PECOption)
        and j.option.event.kind is EventKind.EMBARGO_REJECTED
    ]
    kept = [
        j
        for j in invited.judgments
        if all(_on(j, k).state is _S.IN_PLAY for k in open_keys)
    ]
    assert rejected
    assert kept
    for reject in rejected:
        for k in open_keys:
            goal = _on(reject, k)
            assert goal.state is _S.NO_LONGER_APPLIES
            assert goal.rank is GoalRank.LOST
            assert not goal.harms
        assert not any(isinstance(g.key, InviteGoal) for g in reject.gives_up)
        for other in kept:
            assert set(open_keys) <= set(better_on(other, reject))


@pytest.mark.spec("SHD-03-030")
def test_every_invite_of_the_case_is_a_goal_of_every_view(
    invited: CaseGoals,
) -> None:
    keys = [k for k in invited.desiderata if isinstance(k, InviteGoal)]
    assert {k.participant for k in keys} == {OWNER, VENDOR, REPORTER}
    state = _prefix(_ledger()).state
    assert list(invited.desiderata) == list(
        case_goal_keys(len(invited.vendors), invited.consent, deployers(state))
    )
    for judgment in invited.judgments:
        assert [g.key for g in judgment.goals] == list(invited.desiderata)


@pytest.mark.spec("SHD-03-012")
def test_an_open_invite_needs_its_invitees_answer_and_others_ask_for_it(
    invited: CaseGoals,
) -> None:
    key = _key(invited, REPORTER)
    other = _answer(invited, VENDOR, PEC_Trigger.DECLINE)
    (needed,) = [n for n in other.needed if n.goal == key]
    assert needed.controller.participant == REPORTER
    vendor_view = invited.view(VENDOR)
    assert needed.concern(vendor_view.viewer) is Concern.OTHER
    asks = [a for a in vendor_view.asks(other.option) if key in a.stakes]
    assert [a.participant.participant for a in asks] == [REPORTER]


def test_judge_invite_holds_no_odds_on_a_settled_goal() -> None:
    invite = EmbargoInvite(REPORTER, "e1", 3, InviteEnd.ANSWERED)
    consent = _consent(invite, row=_PEC.AGREED)
    answer = PECOption(
        participant=VENDOR,
        embargo_id="e1",
        trigger=PEC_Trigger.AGREE,
        source=_PEC.INVITED,
    )
    goal = judge_invite(InviteGoal.of(invite), answer, consent)
    assert (goal.state, goal.likelihood, goal.chance) == (_S.MET, None, None)
    assert invite_status_after(InviteGoal.of(invite), _S.MET, answer) is _S.MET


# --- the shadow tool (AC-3) ---


NAMES = {OWNER: "Owner", VENDOR: "Vendor", REPORTER: "Reporter"}


@pytest.mark.spec("SHD-03-030")
def test_the_shadow_shows_a_reporters_invite_goal_in_its_own_view(
    invited: CaseGoals,
) -> None:
    """The picker names the reporter, which holds no vendor path: its view
    lists its two answers, each judged on its answered-Invite goal."""
    groups = gv.goal_group_views(invited, REPORTER, NAMES)
    options = [o for g in groups for o in g.options]
    assert [o.label for o in options] == [
        f"Reporter: Agree to the embargo ({EMBARGO_2})",
        f"Reporter: Decline the embargo ({EMBARGO_2})",
    ]
    for option in options:
        rows = [
            r
            for r in option.goals
            if r["Desideratum"]
            == f"Invite Answered before Invite Timed Out: {EMBARGO_2}"
            and r["For"] == "Reporter"
        ]
        assert len(rows) == 1
        assert rows[0]["Events"] == "Ia ≺ It"
        assert rows[0]["Vendors"] == ""
        assert rows[0]["Change"] == "meets"
    (decline,) = [o for o in options if "Decline" in o.label]
    assert len(decline.beaten_by) == 1
    assert decline.beaten_by[0].startswith(
        f"Beaten by Reporter: Agree to the embargo ({EMBARGO_2}) on"
    )
    vendor_groups = gv.goal_group_views(invited, VENDOR, NAMES)
    asks = [a for g in vendor_groups for o in g.options for a in o.asks]
    assert any(
        a.startswith(
            "Ask Reporter to take that action: Invite Answered (Reporter)."
        )
        for a in asks
    )


def _settled_revision() -> Step[JointState, Event]:
    """A settled revision in the one-vendor joint model: one step for its
    activation and its rejection alike."""
    model = case_model(1)
    seen: set[JointState] = set()
    frontier = [model.initial]
    while frontier:
        state = frontier.pop()
        for step in model.steps(state):
            if step.event.kind is EventKind.REVISION_SETTLED:
                return step
            if step.state not in seen:
                seen.add(step.state)
                frontier.append(step.state)
    raise AssertionError("the joint model settles no revision")


@pytest.mark.spec("SHD-03-031")
def test_a_settled_revision_leaves_an_open_invite_in_play() -> None:
    """The joint model cannot tell an activated revision from a rejected
    one, so the Invite stays open; an exit ends it uncounted."""
    key = InviteGoal(REPORTER, "e1", 3)
    settled = _settled_revision()
    assert settled.state.em is EM.ACTIVE
    assert invite_status_after(key, _S.IN_PLAY, settled) is _S.IN_PLAY
    model = case_model(1)
    (exit_,) = [
        s
        for s in model.steps(settled.state)
        if s.event.kind is EventKind.EXIT_OTHER
    ]
    assert exit_.state.em is EM.EXITED
    assert invite_status_after(key, _S.IN_PLAY, exit_) is _S.NO_LONGER_APPLIES


# --- the hindsight mark's words ---


@pytest.mark.spec("SHD-09-025")
def test_a_hindsight_change_names_an_invite_goal_and_its_embargo(
    invited: CaseGoals,
) -> None:
    key = _key(invited, REPORTER)
    agree = _answer(invited, REPORTER, PEC_Trigger.AGREE)
    change = GoalChange.of(_on(agree, key), {1: VENDOR})
    assert change.desideratum == INVITE_GOAL_NOTATION
    assert (change.first, change.second) == (
        (ConsentKind.ANSWERED,),
        ConsentKind.TIMED_OUT,
    )
    assert (change.participant, change.embargo_id) == (REPORTER, EMBARGO_2)
    assert change.move is Move.MEETS
    assert goal_text(change, NAMES) == (
        f"Invite Answered before Invite Timed Out: {EMBARGO_2} for Reporter"
    )
    vendor_goal = next(
        g for g in agree.goals if isinstance(g.key, VendorDesideratum)
    )
    assert GoalChange.of(vendor_goal, {1: VENDOR}).embargo_id is None
    with pytest.raises(ValidationError, match="names its embargo"):
        GoalChange.model_validate(change.model_dump() | {"embargo_id": None})
