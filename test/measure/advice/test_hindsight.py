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

"""Hindsight marks: each step graded by the advice open before it (#6672,
#6888).

Each mark of the table, the edge-case rules, which option an entry took (the
machine order, the register trigger, the actor's own option) and the mark
model's refusals.  The chance marks are in ``test_hindsight_chance.py``.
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
    _OWNER,
    _PROPOSE_AGAIN,
    _PUBLISH,
    _START,
    _TOP_HARM_FREE,
    _VENDOR,
    _advice,
    _advised,
    _mark,
    _no_advice_wanted,
    _state,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM, EM_Trigger
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.rm import RM
from vultron.measure.advice import (
    CHANCE_EVENT,
    KEEPS_EVERY_STATE,
    Band,
    CaseAdvice,
    HindsightMark,
    NarrativeMark,
    hindsight_mark,
)
from vultron.measure.advice.case import UnbandedOption
from vultron.measure.advice.hindsight import (
    CONSENT_ONLY,
    DID_AS_WELL,
    NO_ADVICE,
    NO_ADVISED_OPTION,
    NO_STATE_CHANGE,
    REGISTER_PROBLEM,
    advice_gap,
    no_band,
    owns_state,
    register_trigger,
)
from vultron.measure.history.model import UnreadableEntry
from vultron.measure.ledger import UnusableRow
from vultron.measure.standing import (
    EMOption,
    StandingGap,
)


def test_a_layer_1_option_of_the_first_band_with_options_is_best() -> None:
    advised = _advised(_ACCEPT, [(1, 0), (1, 0)], layer=1, top=True)
    mark = _mark(_ACCEPTED, _advice(advised, _TOP_HARM_FREE))
    assert mark.mark is HindsightMark.BEST
    assert (mark.option, mark.band, mark.layer) == (
        _ACCEPT,
        Band.HARM_FREE,
        1,
    )
    assert mark.log_index == 7
    assert mark.note is None


def test_a_harm_free_option_that_is_not_best_is_good() -> None:
    advised = _advised(_ACCEPT, [(1, 0), (0, 0)], layer=2)
    best = _advised(_FIX, [(2, 0), (1, 0)], layer=1, top=True)
    mark = _mark(_ACCEPTED, _advice(advised, best))
    assert mark.mark is HindsightMark.GOOD
    assert (mark.layer, mark.deepest_layer) == (2, 2)


def test_a_trade_off_option_with_no_harm_free_option_open_is_best() -> None:
    """The first edge-case rule: the trade-off band is then the first band
    holding any option, so its layer-1 options are best."""
    advised = _advised(_ACCEPT, [(1, 0), (-1, 0)], layer=1, top=True)
    other = _advised(_FIX, [(-1, 0), (1, 0)], layer=1, top=True)
    advice = _advice(advised, other)
    assert not advice.band(Band.HARM_FREE).options
    mark = _mark(_ACCEPTED, advice)
    assert mark.mark is HindsightMark.BEST
    assert mark.band is Band.TRADE_OFF


def test_a_layer_1_trade_off_option_beside_a_harm_free_one_is_sub_optimal() -> (
    None
):
    """No option dominates it, but the harm-free band holds options: it is top,
    not best."""
    advised = _advised(_ACCEPT, [(2, 0), (-1, 0)], layer=1, top=True)
    mark = _mark(_ACCEPTED, _advice(advised, _TOP_HARM_FREE))
    assert mark.mark is HindsightMark.SUB_OPTIMAL
    assert mark.note is None


def test_a_sub_optimal_option_a_harm_free_option_dominated_says_one_did_as_well() -> (
    None
):
    """The second edge-case rule."""
    harm_free = _advised(_FIX, [(1, 0), (0, 0)], layer=1, top=True)
    advised = _advised(_ACCEPT, [(1, 0), (-1, 0)], layer=2, dominated=True)
    mark = _mark(_ACCEPTED, _advice(advised, harm_free))
    assert mark.mark is HindsightMark.SUB_OPTIMAL
    assert mark.note == DID_AS_WELL


def test_an_unhelpful_option_with_every_part_zero_is_neutral() -> None:
    advised = _advised(_ACCEPT, [(0, 0), (0, 0)], layer=None)
    mark = _mark(_ACCEPTED, _advice(advised, _TOP_HARM_FREE))
    assert mark.mark is HindsightMark.NEUTRAL
    assert (mark.band, mark.layer) == (Band.UNHELPFUL, None)


@pytest.mark.parametrize(
    "parts",
    [[(-1, 0), (0, 0)], [(0, 0), (0, -1)]],
    ids=["an end part", "an embargo part"],
)
def test_an_unhelpful_option_with_a_vendors_part_negative_is_bad(
    parts: list[tuple[int, int]],
) -> None:
    advised = _advised(_ACCEPT, parts, layer=None)
    mark = _mark(_ACCEPTED, _advice(advised, _TOP_HARM_FREE))
    assert mark.mark is HindsightMark.BAD
    assert mark.band is Band.UNHELPFUL


def test_an_option_that_keeps_every_state_is_neutral() -> None:
    """An advice-only option: a second proposal while one is open changes the
    register, not the EM state."""
    advice = _advice(
        _TOP_HARM_FREE,
        unbanded=[
            UnbandedOption(option=_PROPOSE_AGAIN, reason=KEEPS_EVERY_STATE)
        ],
    )
    after = _state(
        register={
            _EMBARGO: EmbargoRegisterStatus.PROPOSED,
            _EMBARGO_2: EmbargoRegisterStatus.PROPOSED,
        }
    )
    mark = _mark(after, advice)
    assert mark.mark is HindsightMark.NEUTRAL
    assert mark.option == _PROPOSE_AGAIN
    assert mark.band is None


def test_a_step_that_changes_no_state_is_neutral_and_reads_no_advice() -> None:
    """#6888: an entry that changes no state, such as a note, shifts no
    outcome, so it is neutral, with why on hover."""
    no_advice_wanted = _no_advice_wanted(
        "an entry that changes nothing reads no advice"
    )
    mark = hindsight_mark(3, _BEFORE, _BEFORE, no_advice_wanted)
    assert mark.mark is HindsightMark.NEUTRAL
    assert mark.note == NO_STATE_CHANGE
    assert mark.option is None


def test_a_step_that_changes_only_consent_is_not_graded_and_reads_no_advice() -> (
    None
):
    """#6888: a consent answer changes a state the advice does not weigh."""
    no_advice_wanted = _no_advice_wanted(
        "an entry that changes only consent reads no advice"
    )
    mark = hindsight_mark(
        3, _BEFORE, _BEFORE, no_advice_wanted, changes_consent=True
    )
    assert (mark.mark, mark.note) == (HindsightMark.NOT_GRADED, CONSENT_ONLY)
    assert mark.option is None


def test_a_consent_change_beside_a_graded_change_is_graded_by_the_other() -> (
    None
):
    """Only an entry whose one change is consent is not graded for it."""
    advised = _advised(_ACCEPT, [(1, 0), (1, 0)], layer=1, top=True)
    mark = _mark(_ACCEPTED, _advice(advised), changes_consent=True)
    assert mark.mark is HindsightMark.BEST


def test_every_kind_of_line_gets_a_mark_with_its_reason() -> None:
    """#6888 AC-2: a note is neutral, a consent answer and the first entry
    that changes a state are not graded with their reasons, and a public
    exploit is chance."""
    no_advice_wanted = _no_advice_wanted("these lines read no advice")
    note = hindsight_mark(1, _BEFORE, _BEFORE, no_advice_wanted)
    answer = hindsight_mark(
        2, _BEFORE, _BEFORE, no_advice_wanted, changes_consent=True
    )
    first = _mark(_ACCEPTED, None)
    exploit = _mark(
        _state(pxa=CS_pxa.pXa),
        _advice(
            _TOP_HARM_FREE,
            unbanded=[UnbandedOption(option=_EXPLOIT, reason=CHANCE_EVENT)],
        ),
    )
    assert [(m.mark, m.note) for m in (note, answer, first, exploit)] == [
        (HindsightMark.NEUTRAL, NO_STATE_CHANGE),
        (HindsightMark.NOT_GRADED, CONSENT_ONLY),
        (HindsightMark.NOT_GRADED, NO_ADVICE),
        (HindsightMark.CHANCE, CHANCE_EVENT),
    ]


def test_the_first_entry_has_no_advice_to_be_graded_by() -> None:
    mark = _mark(_ACCEPTED, None)
    assert (mark.mark, mark.note) == (HindsightMark.NOT_GRADED, NO_ADVICE)


def test_an_entry_after_a_missing_entry_has_no_advice_to_be_graded_by() -> (
    None
):
    """#6888: the reason says what is missing."""
    gap = StandingGap(missing_log_indices=[2])
    gapped = CaseAdvice(
        case_id="urn:uuid:case-1", end_confirmed=False, gap=gap
    )
    mark = _mark(_ACCEPTED, gapped)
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


def test_a_change_no_listed_option_makes_is_not_graded() -> None:
    """Report management passing two states in one entry is no one option."""
    mark = _mark(_state(rm=RM.CLOSED), _advice(_TOP_HARM_FREE))
    assert (mark.mark, mark.note) == (
        HindsightMark.NOT_GRADED,
        NO_ADVISED_OPTION,
    )


def test_an_option_with_no_band_is_not_graded_and_says_why() -> None:
    reason = "the case has no vendor to score an option for"
    advice = _advice(unbanded=[UnbandedOption(option=_ACCEPT, reason=reason)])
    mark = _mark(_ACCEPTED, advice)
    assert mark.mark is HindsightMark.NOT_GRADED
    assert (mark.option, mark.note) == (_ACCEPT, no_band(reason))


_TERMINATE = EMOption(
    participant=_OWNER,
    trigger=EM_Trigger.TERMINATE,
    source=EM.ACTIVE,
    destination=EM.EXITED,
)


def test_an_entry_that_changes_several_machines_is_graded_by_its_first() -> (
    None
):
    """A publication that also ends the embargo is graded as the
    publication: a case-state event drives the embargo, not the reverse."""
    publish = _advised(_PUBLISH, [(1, 0), (0, 0)], layer=2)
    terminate = _advised(_TERMINATE, [(2, 0), (1, 0)], layer=1, top=True)
    before = _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE})
    after = _state(
        pxa=CS_pxa.Pxa,
        register={_EMBARGO: EmbargoRegisterStatus.TERMINATED},
    )
    mark = _mark(
        after,
        _advice(publish, terminate),
        before=before,
        ended_on_own_terms=True,
    )
    assert mark.option == _PUBLISH
    assert mark.mark is HindsightMark.GOOD


def test_a_first_change_no_option_makes_is_never_passed_over() -> None:
    """The case made public with no publication option listed, beside a
    report-management option that is listed: the public state decides, so
    the line is not graded as the later machine's option."""
    accept = _advised(_ACCEPT, [(1, 0), (1, 0)], layer=1, top=True)
    after = _state(rm=RM.ACCEPTED, pxa=CS_pxa.Pxa)
    mark = _mark(after, _advice(accept), ended_on_own_terms=True)
    assert (mark.mark, mark.note) == (
        HindsightMark.NOT_GRADED,
        NO_ADVISED_OPTION,
    )
    assert mark.option is None


def test_an_entry_that_breaks_the_embargo_register_says_so() -> None:
    """Two embargoes in force give no EM state, so no EM option is the step."""
    after = _state(
        register={
            _EMBARGO: EmbargoRegisterStatus.ACTIVE,
            _EMBARGO_2: EmbargoRegisterStatus.ACTIVE,
        }
    )
    before = _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE})
    mark = _mark(after, _advice(_TOP_HARM_FREE), before=before)
    assert (mark.mark, mark.note) == (
        HindsightMark.NOT_GRADED,
        REGISTER_PROBLEM,
    )


def test_an_embargo_change_is_graded_as_the_option_its_register_step_names() -> (
    None
):
    advised = _advised(_START, [(1, 0), (1, 0)], layer=1, top=True)
    after = _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE})
    mark = _mark(after, _advice(advised), actor=_OWNER)
    assert (mark.mark, mark.option) == (HindsightMark.BEST, _START)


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


@pytest.mark.parametrize(
    "fields",
    [
        {"mark": HindsightMark.BEST},
        {"mark": HindsightMark.NEUTRAL},
        {"mark": HindsightMark.NEUTRAL, "note": DID_AS_WELL},
        {
            "mark": HindsightMark.NEUTRAL,
            "band": Band.UNHELPFUL,
            "note": NO_STATE_CHANGE,
        },
        {"mark": HindsightMark.GOOD, "option": _ACCEPT},
        {"mark": HindsightMark.CHANCE},
        {"mark": HindsightMark.NOT_GRADED, "option": _ACCEPT},
        {
            "mark": HindsightMark.NEUTRAL,
            "option": _ACCEPT,
            "layer": 1,
            "deepest_layer": 1,
        },
        {
            "mark": HindsightMark.GOOD,
            "option": _ACCEPT,
            "band": Band.HARM_FREE,
            "layer": 3,
            "deepest_layer": 2,
        },
        {
            "mark": HindsightMark.GOOD,
            "option": _ACCEPT,
            "band": Band.HARM_FREE,
            "layer": 1,
        },
        {
            "mark": HindsightMark.BEST,
            "option": _ACCEPT,
            "band": Band.UNHELPFUL,
            "layer": 1,
            "deepest_layer": 1,
        },
        {
            "mark": HindsightMark.BEST,
            "option": _ACCEPT,
            "layer": 1,
            "deepest_layer": 1,
        },
    ],
    ids=[
        "a best mark with no option",
        "a neutral mark with no option that does not say why",
        "a neutral mark with no option for another reason",
        "a band with no option",
        "a good mark with no layer",
        "a chance mark that does not say why",
        "a not-graded option that does not say why",
        "a neutral mark with a layer",
        "a layer deeper than its advice's deepest",
        "a layer without its advice's deepest layer",
        "a best mark in the unhelpful band",
        "a best mark with no band",
    ],
)
def test_a_mark_that_does_not_fit_its_kind_is_refused(fields: dict) -> None:
    with pytest.raises(ValidationError):
        NarrativeMark(log_index=0, **fields)


def test_of_two_options_that_make_one_change_the_actors_own_is_graded() -> (
    None
):
    """An embargo step is the same joint step whoever may make it, so
    either option would do; the acting participant's own is the one named."""
    owners = _advised(_START, [(1, 0), (1, 0)], layer=1, top=True)
    vendors = _advised(
        _START.model_copy(update={"participant": _VENDOR}),
        [(1, 0), (1, 0)],
        layer=1,
        top=True,
    )
    after = _state(register={_EMBARGO: EmbargoRegisterStatus.ACTIVE})
    for actor, option in ((_OWNER, owners), (_VENDOR, vendors)):
        mark = _mark(after, _advice(owners, vendors), actor=actor)
        assert mark.option == option.option
