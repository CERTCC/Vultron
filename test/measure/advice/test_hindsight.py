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

"""Hindsight marks: each step graded by the options open before it (#6672,
#6888, ADR-0235).

Each mark, the edge-case rules, which option an entry took (the machine
order, the register trigger, the actor's own option) and the mark model's
refusals.  The chance marks are in ``test_hindsight_chance.py``, and the
goal-by-goal judgement of a graded step in ``test_hindsight_beaten.py``.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from test.measure.advice.hindsight_cases import (
    _ACCEPT,
    _ACCEPTED,
    _BEFORE,
    _EMBARGO,
    _EMBARGO_2,
    _EXPLOIT,
    _FIX,
    _OPEN,
    _OWNER,
    _PROPOSE_AGAIN,
    _PUBLISH,
    _START,
    _VENDOR,
    _mark,
    _no_point_wanted,
    _point,
    _scored,
    _state,
    stub_goals,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM, EM_Trigger
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.rm import RM
from vultron.measure.advice import HindsightMark, NarrativeMark, hindsight_mark
from vultron.measure.advice.hindsight import (
    CHANCE_EVENT,
    CONSENT_ONLY,
    KEEPS_EVERY_STATE,
    NO_ADVICE,
    NO_ADVISED_OPTION,
    NO_STATE_CHANGE,
    REGISTER_PROBLEM,
    BeatingOption,
    GoalChange,
    StepGoals,
    Verdict,
    advice_gap,
    no_step,
    owns_state,
    register_trigger,
    ungraded_reason,
)
from vultron.measure.baselines import EventKind
from vultron.measure.history.model import UnreadableEntry
from vultron.measure.ledger import UnusableRow
from vultron.measure.standing import (
    DesideratumStatus,
    EMOption,
    StandingGap,
)

_CHANGE = GoalChange(
    desideratum=r"$\evF \prec \evP$",
    first=EventKind.F,
    second=EventKind.P,
    vendor=_VENDOR,
    before=DesideratumStatus.IN_PLAY,
    after=DesideratumStatus.MET,
)
_BEATEN = StepGoals(
    verdict=Verdict.BEATEN,
    beaten_by=(BeatingOption(event="F_1", option=_FIX, better_on=(_CHANGE,)),),
)


@pytest.mark.spec("SHD-09-024")
def test_a_step_no_open_option_beats_is_not_beaten(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    graded = stub_goals(monkeypatch)
    mark = _mark(_ACCEPTED, _OPEN)
    assert mark.mark is HindsightMark.NOT_BEATEN
    assert mark.option == _ACCEPT
    assert mark.goals is not None
    assert mark.goals.verdict is Verdict.NOT_BEATEN
    assert (mark.log_index, mark.note) == (7, None)
    assert graded == [_ACCEPT]


@pytest.mark.spec("SHD-09-024")
def test_a_step_an_open_option_beats_is_beaten(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_goals(monkeypatch, _BEATEN)
    mark = _mark(_ACCEPTED, _OPEN)
    assert mark.mark is HindsightMark.BEATEN
    assert mark.goals == _BEATEN


@pytest.mark.spec("SHD-09-002")
def test_a_step_is_graded_against_the_open_options_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The options that name a beating option are the open ones: neither
    an option the chance model holds no step for, nor a chance event."""
    listed: list[object] = []

    def judged(_point: object, _taken: object, options: object) -> StepGoals:
        listed.extend(options)  # type: ignore[call-overload]
        return StepGoals(verdict=Verdict.NOT_BEATEN)

    from vultron.measure.advice.hindsight import grade

    monkeypatch.setattr(grade, "point_goals", judged)
    point = _point(
        _scored(_ACCEPT),
        _scored(_FIX, unscored="no vendor"),
        _scored(_EXPLOIT),
        _scored(_PUBLISH),
    )
    _mark(_ACCEPTED, point)
    assert listed == [_ACCEPT, _PUBLISH]


@pytest.mark.spec("SHD-09-009")
def test_an_option_that_keeps_every_state_is_no_change() -> None:
    """An advice-only option: a second proposal while one is open changes the
    register, not the EM state."""
    after = _state(
        register={
            _EMBARGO: EmbargoRegisterStatus.PROPOSED,
            _EMBARGO_2: EmbargoRegisterStatus.PROPOSED,
        }
    )
    mark = _mark(after, _point(_scored(_FIX), _scored(_PROPOSE_AGAIN)))
    assert mark.mark is HindsightMark.NO_CHANGE
    assert (mark.option, mark.note) == (_PROPOSE_AGAIN, KEEPS_EVERY_STATE)
    assert mark.goals is None


@pytest.mark.spec("SHD-09-010")
def test_a_step_that_changes_no_state_is_no_change_and_reads_no_point() -> (
    None
):
    """#6888: an entry that changes no state, such as a note, grades
    nothing, with why on hover."""
    no_point_wanted = _no_point_wanted(
        "an entry that changes nothing reads no point"
    )
    mark = hindsight_mark(3, _BEFORE, _BEFORE, no_point_wanted)
    assert mark.mark is HindsightMark.NO_CHANGE
    assert mark.note == NO_STATE_CHANGE
    assert mark.option is None


@pytest.mark.spec("SHD-09-016")
def test_a_step_that_changes_only_consent_is_not_graded_and_reads_no_point() -> (
    None
):
    """#6888: a consent answer changes a state the advice does not weigh."""
    no_point_wanted = _no_point_wanted(
        "an entry that changes only consent reads no point"
    )
    mark = hindsight_mark(
        3, _BEFORE, _BEFORE, no_point_wanted, changes_consent=True
    )
    assert (mark.mark, mark.note) == (HindsightMark.NOT_GRADED, CONSENT_ONLY)
    assert mark.option is None


def test_a_consent_change_beside_a_graded_change_is_graded_by_the_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only an entry whose one change is consent is not graded for it."""
    stub_goals(monkeypatch)
    mark = _mark(_ACCEPTED, _OPEN, changes_consent=True)
    assert mark.mark is HindsightMark.NOT_BEATEN


@pytest.mark.spec("SHD-09-021")
def test_every_kind_of_line_gets_a_mark_with_its_reason() -> None:
    """#6888 AC-2: a note is no change, a consent answer and the first entry
    that changes a state are not graded with their reasons, and a public
    exploit is chance."""
    no_point_wanted = _no_point_wanted("these lines read no point")
    note = hindsight_mark(1, _BEFORE, _BEFORE, no_point_wanted)
    answer = hindsight_mark(
        2, _BEFORE, _BEFORE, no_point_wanted, changes_consent=True
    )
    first = _mark(_ACCEPTED, None)
    exploit = _mark(_state(pxa=CS_pxa.pXa), _point(_scored(_EXPLOIT)))
    assert [(m.mark, m.note) for m in (note, answer, first, exploit)] == [
        (HindsightMark.NO_CHANGE, NO_STATE_CHANGE),
        (HindsightMark.NOT_GRADED, CONSENT_ONLY),
        (HindsightMark.NOT_GRADED, NO_ADVICE),
        (HindsightMark.CHANCE, CHANCE_EVENT),
    ]


@pytest.mark.spec("SHD-09-019")
def test_the_first_entry_has_no_advice_to_be_graded_by() -> None:
    mark = _mark(_ACCEPTED, None)
    assert (mark.mark, mark.note) == (HindsightMark.NOT_GRADED, NO_ADVICE)


@pytest.mark.spec("SHD-09-019")
def test_an_entry_after_a_missing_entry_has_no_advice_to_be_graded_by() -> (
    None
):
    """#6888: the reason says what is missing."""
    gap = StandingGap(missing_log_indices=[2])
    mark = _mark(_ACCEPTED, _point(gap=gap, judged=None))
    assert (mark.mark, mark.note) == (
        HindsightMark.NOT_GRADED,
        advice_gap(gap),
    )
    assert mark.note == (
        "No case advice is open: in the ledger before this entry, it lacks"
        " the entry at log index 2."
    )


def test_the_gap_reason_names_every_hole() -> None:
    gap = StandingGap(
        missing_log_indices=[2, 3],
        conflicting_log_indices=[5],
        unusable_rows=[
            UnusableRow(path=Path("a.jsonl"), line=4, reason="no log index")
        ],
        unreadable_entries=[UnreadableEntry(log_index=6, reason="no stamp")],
        register_problem="two embargoes are active",
    )
    assert advice_gap(gap) == (
        "No case advice is open: in the ledger before this entry, it lacks"
        " the entries at log index 2, 3; its copies disagree on the entry at"
        " log index 5; a row naming the case could not be placed; the entry"
        " at log index 6 could not be read; its embargo register gives no EM"
        " state."
    )


def test_the_gap_reason_names_each_entry_once_in_order() -> None:
    unreadable = [
        UnreadableEntry(log_index=6, reason="no stamp"),
        UnreadableEntry(log_index=4, reason="no actor"),
        UnreadableEntry(log_index=6, reason="no object"),
    ]
    gap = StandingGap(unreadable_entries=unreadable)
    assert "the entries at log index 4, 6 could not be read" in advice_gap(gap)


def test_the_gap_reason_counts_several_unplaced_rows() -> None:
    row = UnusableRow(path=Path("a.jsonl"), line=4, reason="no log index")
    gap = StandingGap(unusable_rows=[row, row.model_copy(update={"line": 5})])
    assert "2 rows naming the case could not be placed" in advice_gap(gap)


@pytest.mark.spec("SHD-09-017")
def test_a_change_no_open_option_makes_is_not_graded() -> None:
    """Report management passing two states in one entry is no one option."""
    mark = _mark(_state(rm=RM.CLOSED), _OPEN)
    assert (mark.mark, mark.note) == (
        HindsightMark.NOT_GRADED,
        NO_ADVISED_OPTION,
    )


@pytest.mark.spec("SHD-09-018")
def test_an_option_the_chance_model_holds_no_step_for_is_not_graded() -> None:
    reason = "the case has no vendor to score an option for"
    mark = _mark(_ACCEPTED, _point(_scored(_ACCEPT, unscored=reason)))
    assert mark.mark is HindsightMark.NOT_GRADED
    assert (mark.option, mark.note) == (_ACCEPT, no_step(reason))


def test_an_open_option_is_graded_before_one_with_no_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two options that make one change: the open one is the step."""
    graded = stub_goals(monkeypatch)
    vendors_start = _START.model_copy(update={"participant": _VENDOR})
    point = _point(
        _scored(_START, unscored="moves no vendor's state"),
        _scored(vendors_start),
    )
    after = _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE})
    mark = _mark(after, point, actor=_OWNER)
    assert (mark.mark, mark.option) == (
        HindsightMark.NOT_BEATEN,
        vendors_start,
    )
    assert graded == [vendors_start]


def test_the_ungraded_reasons_of_an_option() -> None:
    assert ungraded_reason(_scored(_ACCEPT)) is None
    assert ungraded_reason(_scored(_PROPOSE_AGAIN)) == KEEPS_EVERY_STATE
    assert ungraded_reason(_scored(_EXPLOIT)) == CHANCE_EVENT
    assert ungraded_reason(_scored(_FIX, unscored="why")) == "why"


_TERMINATE = EMOption(
    participant=_OWNER,
    trigger=EM_Trigger.TERMINATE,
    source=EM.ACTIVE,
    destination=EM.EXITED,
)


@pytest.mark.spec("SHD-09-003")
def test_an_entry_that_changes_several_machines_is_graded_by_its_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A publication that also ends the embargo is graded as the
    publication: a case-state event drives the embargo, not the reverse."""
    stub_goals(monkeypatch)
    before = _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE})
    after = _state(
        pxa=CS_pxa.Pxa,
        register={_EMBARGO: EmbargoRegisterStatus.TERMINATED},
    )
    mark = _mark(
        after,
        _point(_scored(_PUBLISH), _scored(_TERMINATE)),
        before=before,
        ended_on_own_terms=True,
    )
    assert mark.option == _PUBLISH
    assert mark.mark is HindsightMark.NOT_BEATEN


@pytest.mark.spec("SHD-09-003")
def test_a_first_change_no_option_makes_is_never_passed_over() -> None:
    """The case made public with no publication option listed, beside a
    report-management option that is listed: the public state decides, so
    the line is not graded as the later machine's option."""
    after = _state(rm=RM.ACCEPTED, pxa=CS_pxa.Pxa)
    mark = _mark(after, _point(_scored(_ACCEPT)), ended_on_own_terms=True)
    assert (mark.mark, mark.note) == (
        HindsightMark.NOT_GRADED,
        NO_ADVISED_OPTION,
    )
    assert mark.option is None


@pytest.mark.spec("SHD-09-020")
def test_an_entry_that_breaks_the_embargo_register_says_so() -> None:
    """Two embargoes in force give no EM state, so no EM option is the step."""
    after = _state(
        register={
            _EMBARGO: EmbargoRegisterStatus.ACTIVE,
            _EMBARGO_2: EmbargoRegisterStatus.ACTIVE,
        }
    )
    before = _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE})
    mark = _mark(after, _OPEN, before=before)
    assert (mark.mark, mark.note) == (
        HindsightMark.NOT_GRADED,
        REGISTER_PROBLEM,
    )


def test_an_embargo_change_is_graded_as_the_option_its_register_step_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_goals(monkeypatch)
    after = _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE})
    mark = _mark(after, _point(_scored(_START)), actor=_OWNER)
    assert (mark.mark, mark.option) == (HindsightMark.NOT_BEATEN, _START)


def test_a_graded_step_with_no_joint_point_is_refused() -> None:
    """A point with an open option always has a joint point: an open option
    is scored from one."""
    with pytest.raises(ValueError, match="joint point"):
        _mark(_ACCEPTED, _point(_scored(_ACCEPT), judged=None))


@pytest.mark.parametrize(
    ("before", "after", "trigger"),
    [
        ({}, {_EMBARGO: "PROPOSED"}, EM_Trigger.PROPOSE),
        ({_EMBARGO: "PROPOSED"}, {_EMBARGO: "ACTIVE"}, EM_Trigger.ACCEPT),
        ({_EMBARGO: "PROPOSED"}, {_EMBARGO: "REJECTED"}, EM_Trigger.REJECT),
        ({_EMBARGO: "PROPOSED"}, {_EMBARGO: "CANCELLED"}, EM_Trigger.REJECT),
        (
            {_EMBARGO: "ACTIVE", _EMBARGO_2: "PROPOSED"},
            {_EMBARGO: "TERMINATED", _EMBARGO_2: "CANCELLED"},
            EM_Trigger.TERMINATE,
        ),
        (
            {_EMBARGO: "ACTIVE", _EMBARGO_2: "PROPOSED"},
            {_EMBARGO: "SUPERSEDED", _EMBARGO_2: "ACTIVE"},
            EM_Trigger.ACCEPT,
        ),
        ({_EMBARGO: "ACTIVE"}, {_EMBARGO: "ACTIVE"}, None),
    ],
)
def test_a_register_step_names_its_em_trigger(
    before: dict[str, str], after: dict[str, str], trigger: EM_Trigger | None
) -> None:
    def statuses(register: dict[str, str]) -> dict[str, EmbargoRegisterStatus]:
        return {k: EmbargoRegisterStatus(v) for k, v in register.items()}

    assert register_trigger(statuses(before), statuses(after)) is trigger


def test_only_rm_and_fix_path_options_move_the_participant_they_name() -> None:
    assert owns_state(_ACCEPT)
    assert owns_state(_FIX)
    assert not owns_state(_PUBLISH)
    assert not owns_state(_START)


_NOT_BEATEN = StepGoals(verdict=Verdict.NOT_BEATEN)


@pytest.mark.parametrize(
    "fields",
    [
        {"mark": HindsightMark.NOT_BEATEN, "goals": _NOT_BEATEN},
        {"mark": HindsightMark.NOT_BEATEN, "option": _ACCEPT},
        {
            "mark": HindsightMark.BEATEN,
            "option": _ACCEPT,
            "goals": _NOT_BEATEN,
        },
        {
            "mark": HindsightMark.NOT_BEATEN,
            "option": _ACCEPT,
            "goals": _NOT_BEATEN,
            "note": NO_STATE_CHANGE,
        },
        {"mark": HindsightMark.NO_CHANGE},
        {"mark": HindsightMark.NO_CHANGE, "note": KEEPS_EVERY_STATE},
        {
            "mark": HindsightMark.NO_CHANGE,
            "option": _PROPOSE_AGAIN,
            "note": NO_STATE_CHANGE,
        },
        {"mark": HindsightMark.CHANCE},
        {"mark": HindsightMark.NOT_GRADED, "option": _ACCEPT},
        {
            "mark": HindsightMark.CHANCE,
            "note": CHANCE_EVENT,
            "goals": _NOT_BEATEN,
        },
    ],
    ids=[
        "a not-beaten mark with no option",
        "a not-beaten mark with no verdict",
        "a beaten mark with a not-beaten verdict",
        "a graded mark with a note",
        "a no-change mark that does not say why",
        "a no-change mark with no option for another reason",
        "a no-change option for another reason",
        "a chance mark that does not say why",
        "a not-graded option that does not say why",
        "a chance mark with a verdict",
    ],
)
def test_a_mark_that_does_not_fit_its_kind_is_refused(fields: dict) -> None:
    with pytest.raises(ValidationError):
        NarrativeMark(log_index=0, **fields)


def test_of_two_options_that_make_one_change_the_actors_own_is_graded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An embargo step is the same joint step whoever may make it, so
    either option would do; the acting participant's own is the one named."""
    stub_goals(monkeypatch)
    vendors = _START.model_copy(update={"participant": _VENDOR})
    point = _point(_scored(_START), _scored(vendors))
    after = _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE})
    for actor, option in ((_OWNER, _START), (_VENDOR, vendors)):
        assert _mark(after, point, actor=actor).option == option
