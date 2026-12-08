"""Tests for embargo register steps and the case's register views (ADR-0122).

AC-1 and AC-2 of #4290: the register is append-only, applies its triggers by
step, and refuses every step that breaks a rule or an invariant.  AC-4 and
AC-5: rejecting one of two proposals keeps EM negotiating, activation records
what it replaced, and a threat signal cancels proposals rather than rejecting
them.
"""

from datetime import timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from test.support.act_clock import ACT_AT
from test.support.embargo_register import (
    activate,
    cancel_on_threat,
    propose,
    reject,
    stand_in,
    terminate,
)
from test.support.objects import make, with_times
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import EmDimension, PxaDimension
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_register import (
    RegisterChange,
    apply_register_step,
    proposal_changes,
    register_step_is_legal,
)
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    ThreatSignal,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import (
    EmbargoRegisterStatus,
    RegisterTrigger,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
)

S = EmbargoRegisterStatus
T = RegisterTrigger
OWNER = "https://example.org/actors/owner"
CASE_ID = "https://example.org/cases/c1"
A, B, C = (f"https://example.org/embargoes/{n}" for n in "abc")


def _entry(embargo_id: str, status: S, **kw: Any) -> EmbargoEvent:
    """A registered embargo *embargo_id* holding *status* (ADR-0202)."""
    if status == S.TERMINATED:
        kw.setdefault("termination", EmbargoTermination.other())
    return EmbargoEvent.model_validate(
        {**stand_in(embargo_id).model_dump(), "status": status, **kw}
    )


def _change(embargo_id: str, trigger: T, **kw: Any) -> RegisterChange:
    if trigger == T.PROPOSE:
        kw.setdefault("embargo", stand_in(embargo_id))
    if trigger == T.ACTIVATE:
        kw.setdefault("start_time", ACT_AT)
    return RegisterChange(embargo_id=embargo_id, trigger=trigger, **kw)


def _terminate(embargo_id: str) -> RegisterChange:
    return _change(
        embargo_id, T.TERMINATE, termination=EmbargoTermination.other()
    )


def _statuses(entries: list[EmbargoEvent]) -> dict[str, S]:
    return {e.id_: e.status for e in entries}


def _case(**kw: Any) -> VulnerabilityCase:
    return make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER, **kw)


# ---------------------------------------------------------------------------
# Steps the register accepts
# ---------------------------------------------------------------------------


def test_propose_appends_a_proposed_entry() -> None:
    after = apply_register_step([], [_change(A, T.PROPOSE)])
    assert _statuses(after) == {A: S.PROPOSED}


def test_activation_supersedes_and_records_what_it_replaced() -> None:
    """AC-5: ACTIVATE and SUPERSEDE are one step, and ``replaces`` is set."""
    before = [_entry(A, S.ACTIVE), _entry(B, S.PROPOSED)]
    after = apply_register_step(
        before, [_change(B, T.ACTIVATE), _change(A, T.SUPERSEDE)]
    )
    assert _statuses(after) == {A: S.SUPERSEDED, B: S.ACTIVE}
    assert after[1].replaces == A
    assert after[0].replaces is None


@pytest.mark.spec("VP-05-003")
def test_an_activated_embargo_starts_at_the_steps_instant() -> None:
    """The entry put in force starts when it was accepted (#6985).

    The embargo it supersedes keeps the start it had, and so does every
    other step.
    """
    before = [_entry(A, S.ACTIVE), _entry(B, S.PROPOSED)]
    accepted_at = ACT_AT + timedelta(days=1)
    after = apply_register_step(
        before,
        [
            _change(B, T.ACTIVATE, start_time=accepted_at),
            _change(A, T.SUPERSEDE),
        ],
    )
    assert after[1].start_time == accepted_at
    assert after[0].start_time == before[0].start_time
    later = apply_register_step(after, [_change(C, T.PROPOSE)])
    assert [e.start_time for e in later[:2]] == [e.start_time for e in after]


@pytest.mark.parametrize(
    "trigger", [T.ACTIVATE, T.SUPERSEDE, T.REJECT, T.CANCEL]
)
def test_only_an_activation_carries_a_start(trigger: T) -> None:
    """A start is required on ACTIVATE and refused on any other trigger."""
    start = None if trigger == T.ACTIVATE else ACT_AT
    with pytest.raises(ValidationError, match="start time is required"):
        RegisterChange(embargo_id=A, trigger=trigger, start_time=start)


def test_termination_cancels_every_open_proposal_in_the_same_step() -> None:
    before = [
        _entry(A, S.ACTIVE),
        _entry(B, S.PROPOSED),
        _entry(C, S.PROPOSED),
    ]
    after = apply_register_step(
        before,
        [_terminate(A), _change(B, T.CANCEL), _change(C, T.CANCEL)],
    )
    assert _statuses(after) == {
        A: S.TERMINATED,
        B: S.CANCELLED,
        C: S.CANCELLED,
    }


def test_threat_signal_cancels_proposals_while_none_is_active() -> None:
    after = apply_register_step(
        [_entry(A, S.PROPOSED)], [_change(A, T.CANCEL)], threat_signal=True
    )
    assert _statuses(after) == {A: S.CANCELLED}


def test_entries_are_never_removed() -> None:
    before = [_entry(A, S.PROPOSED), _entry(B, S.PROPOSED)]
    after = apply_register_step(before, [_change(A, T.REJECT)])
    assert [e.id_ for e in after] == [A, B]
    assert _statuses(after) == {A: S.REJECTED, B: S.PROPOSED}


def test_a_step_leaves_its_input_untouched() -> None:
    before = [_entry(A, S.PROPOSED)]
    apply_register_step(before, [_change(A, T.ACTIVATE)])
    assert before == [_entry(A, S.PROPOSED)]


# ---------------------------------------------------------------------------
# Steps the register refuses (AC-2: each refused combination)
# ---------------------------------------------------------------------------

REFUSED: dict[str, tuple[list[EmbargoEvent], list[RegisterChange], str]] = {
    "re-proposing an entry": (
        [_entry(A, S.PROPOSED)],
        [_change(A, T.PROPOSE)],
        "at PROPOSED does not accept trigger 'propose'",
    ),
    "a trigger on an unknown entry": (
        [],
        [_change(A, T.ACTIVATE)],
        "not yet in the register does not accept trigger 'activate'",
    ),
    "a trigger on a final entry": (
        [_entry(A, S.REJECTED)],
        [_change(A, T.ACTIVATE)],
        "at REJECTED does not accept trigger 'activate'",
    ),
    "activating beside an ACTIVE entry (invariant 1)": (
        [_entry(A, S.ACTIVE), _entry(B, S.PROPOSED)],
        [_change(B, T.ACTIVATE)],
        "2 entries are ACTIVE (at most one)",
    ),
    "two activations in one step (invariant 1)": (
        [_entry(A, S.PROPOSED), _entry(B, S.PROPOSED)],
        [_change(A, T.ACTIVATE), _change(B, T.ACTIVATE)],
        "2 entries are ACTIVE (at most one)",
    ),
    "SUPERSEDE with no ACTIVATE": (
        [_entry(A, S.ACTIVE)],
        [_change(A, T.SUPERSEDE)],
        "SUPERSEDE is legal only in the step that activates",
    ),
    "terminating with a proposal left open (invariant 3)": (
        [_entry(A, S.ACTIVE), _entry(B, S.PROPOSED)],
        [_terminate(A)],
        "an entry is PROPOSED while another is TERMINATED",
    ),
    "CANCEL with no TERMINATE and no threat signal": (
        [_entry(A, S.PROPOSED)],
        [_change(A, T.CANCEL)],
        "CANCEL is legal only with a TERMINATE",
    ),
    "any change after TERMINATED (invariant 4)": (
        [_entry(A, S.TERMINATED)],
        [_change(B, T.PROPOSE)],
        "accepts no further change (invariant 4)",
    ),
    "one entry changed twice in a step": (
        [_entry(A, S.PROPOSED)],
        [_change(A, T.ACTIVATE), _change(A, T.REJECT)],
        "more than once",
    ),
    "SUPERSEDE beside a REJECT, not an ACTIVATE": (
        [_entry(A, S.ACTIVE), _entry(B, S.PROPOSED)],
        [_change(B, T.REJECT), _change(A, T.SUPERSEDE)],
        "SUPERSEDE is legal only in the step that activates",
    ),
}


#: The refused steps that would leave two entries ``ACTIVE`` (VP-04-002).
_TWO_ACTIVE = {
    "activating beside an ACTIVE entry (invariant 1)",
    "two activations in one step (invariant 1)",
}


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            case,
            id=case,
            marks=(
                [pytest.mark.spec("VP-04-002")] if case in _TWO_ACTIVE else []
            ),
        )
        for case in REFUSED
    ],
)
def test_refused_step_raises(case: str) -> None:
    """Each combination is refused, and by the rule it breaks."""
    before, changes, rule = REFUSED[case]
    with pytest.raises(VultronInvalidStateTransitionError) as excinfo:
        apply_register_step(before, changes)
    assert rule in str(excinfo.value)


@pytest.mark.parametrize("case", list(REFUSED), ids=list(REFUSED))
def test_legality_check_agrees_with_the_refusal(case: str) -> None:
    before, changes, _ = REFUSED[case]
    assert register_step_is_legal(before, changes) is False


def test_legality_check_accepts_a_legal_step_and_writes_nothing() -> None:
    before = [_entry(A, S.PROPOSED)]
    assert register_step_is_legal(before, [_change(A, T.REJECT)]) is True
    assert before == [_entry(A, S.PROPOSED)]


def test_threat_cancel_is_refused_while_an_embargo_is_active() -> None:
    with pytest.raises(VultronInvalidStateTransitionError, match="CANCEL"):
        apply_register_step(
            [_entry(A, S.ACTIVE), _entry(B, S.PROPOSED)],
            [_change(B, T.CANCEL)],
            threat_signal=True,
        )


def test_a_refusal_names_every_rule_the_step_breaks() -> None:
    """EH-07-001: SUPERSEDE without ACTIVATE and CANCEL without TERMINATE."""
    with pytest.raises(VultronInvalidStateTransitionError) as excinfo:
        apply_register_step(
            [_entry(A, S.ACTIVE), _entry(B, S.PROPOSED)],
            [_change(A, T.SUPERSEDE), _change(B, T.CANCEL)],
        )
    message = str(excinfo.value)
    assert "SUPERSEDE is legal only" in message
    assert "CANCEL is legal only" in message


@pytest.mark.parametrize(
    "kw",
    [
        {"trigger": T.TERMINATE},
        {"trigger": T.CANCEL, "termination": EmbargoTermination.other()},
    ],
)
def test_a_termination_belongs_to_terminate_alone(kw: dict) -> None:
    with pytest.raises(ValueError, match="termination"):
        RegisterChange(embargo_id=A, **kw)


@pytest.mark.parametrize(
    ("status", "replaces"),
    [(S.PROPOSED, B), (S.REJECTED, B), (S.CANCELLED, B), (S.ACTIVE, A)],
)
def test_an_entry_refuses_a_replaces_its_status_cannot_carry(
    status: S, replaces: str
) -> None:
    with pytest.raises(ValueError, match="replace"):
        _entry(A, status, replaces=replaces)


# ---------------------------------------------------------------------------
# The case: views, derived EM and its stamped copy
# ---------------------------------------------------------------------------


def test_a_new_case_has_an_empty_register_and_em_none() -> None:
    case = _case()
    assert case.embargo_register == []
    assert case.em_state is EM.NONE
    assert case.active_embargo is None
    assert case.proposed_embargo_ids == []


def test_case_views_read_the_register() -> None:
    case = _case()
    propose(case, A)
    assert (case.em_state, case.proposed_embargo_ids) == (EM.PROPOSED, [A])
    activate(case, A)
    assert (case.em_state, case.active_embargo_id) == (EM.ACTIVE, A)
    propose(case, B)
    assert (case.em_state, case.proposed_embargo_ids) == (EM.REVISE, [B])
    activate(case, B)
    assert case.em_state is EM.ACTIVE
    assert case.registered_embargo(B).replaces == A  # type: ignore[union-attr]
    terminate(case)
    assert case.em_state is EM.EXITED
    assert case.active_embargo is None
    assert _statuses(case.embargo_register) == {
        A: S.SUPERSEDED,
        B: S.TERMINATED,
    }


@pytest.mark.spec("SYNC-19-001")
def test_em_state_without_proposal_sets_aside_one_open_entry() -> None:
    """A proposal's own open entry is not another embargo (#5199)."""
    case = _case()
    assert case.em_state_without_proposal(A) is EM.NONE
    propose(case, A)
    assert case.em_state_without_proposal(A) is EM.NONE
    propose(case, B)
    assert case.em_state_without_proposal(A) is EM.PROPOSED
    activate(case, B)
    assert case.em_state_without_proposal(A) is EM.ACTIVE


@pytest.mark.spec("SYNC-19-001")
def test_em_state_without_proposal_counts_a_decided_entry() -> None:
    """A decided entry is never set aside, so the register stays legal.

    Dropping the ``ACTIVE`` entry beside a ``SUPERSEDED`` one would break
    register invariant 3 and make the derivation raise.
    """
    case = _case()
    activate(case, A)
    activate(case, B)
    assert _statuses(case.embargo_register) == {
        A: S.SUPERSEDED,
        B: S.ACTIVE,
    }
    assert case.em_state_without_proposal(B) is EM.ACTIVE
    assert case.em_state_without_proposal(A) is EM.ACTIVE
    terminate(case)
    assert case.em_state_without_proposal(B) is EM.EXITED


@pytest.mark.parametrize("in_force", [False, True])
def test_rejecting_one_of_two_proposals_keeps_em_negotiating(
    in_force: bool,
) -> None:
    """AC-4: the other proposal is still open, so EM does not leave negotiation."""
    case = _case()
    if in_force:
        propose(case, A)
        activate(case, A)
    propose(case, B)
    propose(case, C)

    reject(case, B)

    assert case.em_state is (EM.REVISE if in_force else EM.PROPOSED)
    assert case.proposed_embargo_ids == [C]


def test_threat_signal_with_no_embargo_in_force_cancels_proposals() -> None:
    """AC-5: the proposals are cancelled, not rejected (EMB-16-001)."""
    case = _case()
    propose(case, A)
    propose(case, B)
    cancel_on_threat(case, A, B)
    assert _statuses(case.embargo_register) == {
        A: S.CANCELLED,
        B: S.CANCELLED,
    }
    assert case.em_state is EM.NONE


def test_threat_signal_with_an_embargo_in_force_terminates_it() -> None:
    case = _case()
    propose(case, A)
    activate(case, A)
    propose(case, B)
    terminate(case, EmbargoTermination.threat([ThreatSignal.P]))
    assert _statuses(case.embargo_register) == {
        A: S.TERMINATED,
        B: S.CANCELLED,
    }
    assert case.em_state is EM.EXITED


def test_a_refused_step_leaves_the_case_untouched() -> None:
    case = _case()
    propose(case, A)
    activate(case, A)
    terminate(case)
    before = case.model_dump()
    with pytest.raises(VultronInvalidStateTransitionError):
        propose(case, B)
    assert case.model_dump() == before


def test_a_proposal_writes_the_rows_of_inline_participants() -> None:
    """An inline participant gains its UNINVITED row with the proposal.

    The case refuses an inline participant missing a row for any register
    entry, and that check runs on assignment too, so the step writes the new
    entry's row before the register is assigned (CM-18-001, ADR-0122).
    """
    participant = make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/p1",
        attributed_to=OWNER,
        context=CASE_ID,
    )
    case = _case(case_participants=[participant])
    propose(case, A)
    held = case.case_participants[0]
    assert isinstance(held, CaseParticipant)
    assert [(r.embargo_id, r.state) for r in held.embargo_consents] == [
        (A, EmbargoConsentState.UNINVITED)
    ]


def test_a_refused_step_writes_no_inline_participant_row() -> None:
    """A refused step leaves inline participants without the refused rows."""
    participant = make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/p1",
        attributed_to=OWNER,
        context=CASE_ID,
    )
    case = _case(case_participants=[participant])
    activate(case, A)
    terminate(case)
    with pytest.raises(VultronInvalidStateTransitionError):
        propose(case, B)
    held = case.case_participants[0]
    assert isinstance(held, CaseParticipant)
    assert [r.embargo_id for r in held.embargo_consents] == [A]


def test_a_decided_proposal_leaves_the_relay_index() -> None:
    """EP-08-003: the relay record leaves with the proposal."""
    case = _case()
    propose(case, A)
    propose(case, B)
    case.pending_embargo_proposal_index = {
        A: "urn:invite:a",
        B: "urn:invite:b",
    }
    activate(case, A)
    assert case.pending_embargo_proposal_index == {B: "urn:invite:b"}


def test_every_register_step_stamps_the_current_status() -> None:
    case = _case()
    for step, em in [
        (lambda: propose(case, A), EM.PROPOSED),
        (lambda: activate(case, A), EM.ACTIVE),
        (lambda: propose(case, B), EM.REVISE),
        (lambda: reject(case, B), EM.ACTIVE),
        (lambda: terminate(case), EM.EXITED),
    ]:
        step()
        assert case.current_status.em.state is em


def test_every_register_step_relabels_the_stamped_status() -> None:
    """The stamped copy's label names its new EM, not the old one (#5124)."""
    case = _case()
    for step in [
        lambda: propose(case, A),
        lambda: activate(case, A),
        lambda: propose(case, B),
        lambda: reject(case, B),
        lambda: terminate(case),
    ]:
        step()
        status = case.current_status
        assert status.name == f"{status.em.state.name} {status.pxa.state.name}"


def test_construction_relabels_the_stamped_status() -> None:
    case = _case(
        embargo_register=[_entry(A, S.ACTIVE)],
        case_statuses=[
            make(
                CaseStatus,
                context=CASE_ID,
                attributed_to=OWNER,
                em=EmDimension(state=EM.NONE),
            )
        ],
    )
    assert case.current_status.name == "ACTIVE pxa"


def test_the_em_stamp_keeps_an_explicit_name() -> None:
    """An explicit label wins, as it does at construction (CaseStatus._set_name)."""
    case = _case(
        embargo_register=[_entry(A, S.ACTIVE)],
        case_statuses=[
            make(
                CaseStatus,
                context=CASE_ID,
                attributed_to=OWNER,
                name="chosen",
                em=EmDimension(state=EM.NONE),
            )
        ],
    )
    assert case.current_status.name == "chosen"


def test_an_appended_status_cannot_carry_another_em() -> None:
    case = _case()
    propose(case, A)
    case.add_case_status(
        make(
            CaseStatus,
            context=CASE_ID,
            attributed_to=OWNER,
            em=EmDimension(state=EM.EXITED),
            published=now_utc() + timedelta(seconds=1),
        )
    )
    assert case.current_status.em.state is EM.PROPOSED


def test_append_case_status_refuses_an_em() -> None:
    case = _case()
    with pytest.raises(VultronValidationError, match="register"):
        case.append_case_status(ACT_AT, em=EmDimension(state=EM.ACTIVE))


@pytest.mark.parametrize("keyword", ["pxa_state", "em_state", "no_such_field"])
def test_append_case_status_refuses_an_unknown_keyword(keyword: str) -> None:
    """The retired flat spellings are unknown keywords, not translated (SDO-03-003)."""
    case = _case()
    with pytest.raises(VultronValidationError, match=keyword):
        case.append_case_status(ACT_AT, **{keyword: CS_pxa.Pxa})


@pytest.mark.parametrize(
    "value",
    [CS_pxa.Pxa, PxaDimension(state=CS_pxa.Pxa)],
    ids=["bare", "dimension"],
)
def test_append_case_status_sets_the_pxa_dimension(
    value: CS_pxa | PxaDimension,
) -> None:
    case = _case()
    before = case.current_status
    case.append_case_status(ACT_AT, pxa=value)
    assert case.current_status is not before
    assert case.current_status.pxa.state is CS_pxa.Pxa
    assert case.current_status.em.state is before.em.state


def test_append_case_status_bump_wins_over_a_passed_timestamp() -> None:
    """The case context and bumped timestamp are assigned last (CM-29-005).

    A passed ``updated`` is dropped too: the appended status carries no
    ``updated`` (CM-29-006).
    """
    case = _case()
    before = case.current_status
    stale = now_utc() - timedelta(days=1)
    case.append_case_status(
        ACT_AT, published=stale, updated=stale, pxa=CS_pxa.Pxa
    )
    after = case.current_status
    assert after is not before
    assert after.context == case.id_
    assert after.published > before.published > stale
    assert after.updated is None


def test_append_case_status_mints_a_fresh_id() -> None:
    """The appended status is its own entry, not a second copy (#4637)."""
    case = _case()
    before = case.current_status
    case.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
    ids = [
        status.id_ if isinstance(status, CaseStatus) else status
        for status in case.case_statuses
    ]
    assert case.current_status.id_ != before.id_
    assert len(ids) == len(set(ids))


def test_append_case_status_rederives_the_name() -> None:
    """The label names the appended status's own states (#4637)."""
    case = _case()
    case.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
    status = case.current_status
    assert status.name == f"{status.em.state.name} {CS_pxa.Pxa.name}"


def test_append_case_status_keeps_an_explicit_name() -> None:
    case = _case()
    case.append_case_status(ACT_AT, name="chosen", pxa=CS_pxa.Pxa)
    assert case.current_status.name == "chosen"


def test_construction_stamps_the_register_em_onto_the_status() -> None:
    """A received or stored case's status copy never disagrees (ADR-0122)."""
    case = _case(
        embargo_register=[_entry(A, S.ACTIVE)],
        case_statuses=[
            make(
                CaseStatus,
                context=CASE_ID,
                attributed_to=OWNER,
                em=EmDimension(state=EM.NONE),
            )
        ],
    )
    assert case.current_status.em.state is EM.ACTIVE


@pytest.mark.parametrize(
    "entries",
    [
        pytest.param(
            [_entry(A, S.ACTIVE), _entry(B, S.ACTIVE)],
            marks=pytest.mark.spec("VP-04-002"),
        ),
        [_entry(A, S.TERMINATED), _entry(B, S.PROPOSED)],
        [_entry(A, S.PROPOSED), _entry(A, S.PROPOSED)],
        [_entry(B, S.ACTIVE, replaces=A)],
        [
            _entry(C, S.ACTIVE, replaces=B),
            _entry(B, S.SUPERSEDED, replaces=A),
            _entry(A, S.SUPERSEDED, replaces=B),
        ],
    ],
    ids=[
        "two-active",
        "proposed-after-terminated",
        "repeated-id",
        "dangling-replaces",
        "looping-replaces",
    ],
)
def test_construction_refuses_an_impossible_register(
    entries: list[EmbargoEvent],
) -> None:
    with pytest.raises(ValueError, match="embargo register"):
        _case(embargo_register=entries)


def test_a_former_stored_field_is_refused_as_an_unknown_key() -> None:
    """``activeEmbargo`` is no longer a field: ``forbid`` refuses it (ADR-0175)."""
    with pytest.raises(ValidationError) as exc_info:
        VulnerabilityCase.model_validate(
            with_times(
                VulnerabilityCase,
                {"id": CASE_ID, "attributedTo": OWNER, "activeEmbargo": A},
            )
        )
    assert [(e["type"], e["loc"]) for e in exc_info.value.errors()] == [
        ("extra_forbidden", ("activeEmbargo",))
    ]


def _embargo(embargo_id: str = A) -> EmbargoEvent:
    return make(
        EmbargoEvent,
        id_=embargo_id,
        context=CASE_ID,
        end_time=now_utc() + timedelta(days=3),
    )


def test_the_active_view_returns_the_registered_embargo() -> None:
    embargo = _embargo()
    case = _case()
    propose(case, embargo)
    activate(case, A)
    active = case.active_embargo
    assert active is not None
    assert (active.id_, active.end_time, active.status) == (
        A,
        embargo.end_time,
        S.ACTIVE,
    )
    assert case.active_embargo_id == A


# ---------------------------------------------------------------------------
# An embargo stores its own status, revision link and termination (ADR-0202)
# ---------------------------------------------------------------------------


@pytest.mark.spec("EMB-13-010")
def test_an_embargo_starts_proposed_with_no_replaces_or_termination() -> None:
    embargo = _embargo()
    assert (embargo.status, embargo.replaces, embargo.termination) == (
        S.PROPOSED,
        None,
        None,
    )


@pytest.mark.spec("EMB-13-010")
@pytest.mark.parametrize("status", [s for s in S if s != S.TERMINATED])
def test_an_embargo_stores_its_termination_only_when_terminated(
    status: S,
) -> None:
    with pytest.raises(ValueError, match="termination"):
        _entry(A, status, termination=EmbargoTermination.other())


@pytest.mark.spec("EMB-13-010")
def test_a_terminated_embargo_requires_its_termination() -> None:
    with pytest.raises(ValueError, match="termination"):
        _entry(A, S.TERMINATED, termination=None)


@pytest.mark.parametrize("status", [S.ACTIVE, S.SUPERSEDED, S.TERMINATED])
def test_an_embargo_that_was_active_may_name_what_it_replaced(
    status: S,
) -> None:
    assert _entry(A, status, replaces=B).replaces == B


def test_proposing_sets_the_embargos_state_whatever_it_claims() -> None:
    """The register, not the carried object, gives a new embargo its state."""
    claimed = _entry(A, S.TERMINATED, replaces=B)
    (proposed,) = apply_register_step([], proposal_changes(claimed))
    assert (proposed.status, proposed.replaces, proposed.termination) == (
        S.PROPOSED,
        None,
        None,
    )
    assert claimed.status is S.TERMINATED


def test_a_step_stores_the_termination_on_the_terminated_embargo() -> None:
    termination = EmbargoTermination.threat([ThreatSignal.X])
    case = _case()
    activate(case, A)
    terminate(case, termination)
    terminated = case.registered_embargo(A)
    assert terminated is not None
    assert (terminated.status, terminated.termination) == (
        S.TERMINATED,
        termination,
    )
    assert case.embargo_termination == termination


def test_a_proposal_must_carry_its_embargo() -> None:
    with pytest.raises(ValueError, match="embargo object"):
        RegisterChange(embargo_id=A, trigger=T.PROPOSE)


@pytest.mark.parametrize("trigger", [t for t in T if t != T.PROPOSE])
def test_only_a_proposal_carries_an_embargo(trigger: T) -> None:
    termination = (
        EmbargoTermination.other() if trigger == T.TERMINATE else None
    )
    with pytest.raises(ValueError, match="embargo object"):
        RegisterChange(
            embargo_id=A,
            trigger=trigger,
            embargo=stand_in(A),
            termination=termination,
        )


def test_a_proposal_carries_the_embargo_under_its_own_id() -> None:
    with pytest.raises(ValueError, match="its own id"):
        RegisterChange(embargo_id=A, trigger=T.PROPOSE, embargo=stand_in(B))


def test_the_register_round_trips_through_its_wire_spelling() -> None:
    case = _case()
    propose(case, A)
    activate(case, A)
    propose(case, B)
    activate(case, B)
    dumped = case.model_dump(mode="json", by_alias=True)
    registered = dumped["embargoRegister"][1]
    assert (
        registered["id"],
        registered["status"],
        registered["replaces"],
    ) == (
        B,
        "ACTIVE",
        A,
    )
    assert "embargo" not in registered
    restored = VulnerabilityCase.model_validate(
        with_times(VulnerabilityCase, dumped)
    )
    assert restored.embargo_register == case.embargo_register
    assert restored.em_state is EM.ACTIVE
