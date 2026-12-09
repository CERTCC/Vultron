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
"""The embargo-outlive goal: how long an embargo outlived P, X or A (ADR-0226).

Entry *i* of a hand-built ledger is committed at second ``2 i + 1``;
:func:`_delay` moves every entry from one index on later, as a case that
waits for the Case Owner's authorization would (RSH-07-001).
"""

from datetime import datetime, timedelta
from fractions import Fraction

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    CM,
    EMBARGO,
    EMBARGO_2,
    EMBARGO_END,
    OWNER,
    VENDOR,
    Ledger,
    case_status,
    embargo,
    exit_embargo,
    participant,
    publish,
    seat_vendor,
    stamp,
    status,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs_invariants import CSEvent
from vultron.demo.recordings.layout import recording_path
from vultron.measure.history import (
    CaseEventHistory,
    EventKind,
    GapLabel,
    IntervalForm,
    SignalReport,
    read_case_event_histories,
)
from vultron.measure.ledger import LedgerSource
from vultron.measure.preferences import (
    EMBARGO_OUTLIVE_ALLOWANCE,
    CasePathCounts,
    EmbargoOutlive,
    path_preferences,
)

_THREAT = {"kind": "THREAT_SIGNAL", "signals": ["P"]}


_TICK = timedelta(microseconds=1)


def _at(second: int) -> datetime:
    return datetime.fromisoformat(stamp(second))


def _delay(ledger: Ledger, from_index: int, by: timedelta) -> None:
    """Commit every entry from *from_index* on *by* later."""
    for entry in ledger.entries[from_index:]:
        entry["published"] = (
            datetime.fromisoformat(entry["published"]) + by
        ).isoformat()


def _report(ledger: Ledger, pxa: str, actor: str = VENDOR) -> int:
    """*actor*'s status reporting public state *pxa*, ledgered on receipt."""
    return ledger.add_status(
        actor,
        status(
            f"{actor}-{pxa}",
            actor,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status(f"{actor}-cs-{pxa}", pxa),
        ),
    )


def _case_with_vendor() -> Ledger:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    return ledger


def _readings(
    ledger: Ledger,
    *,
    outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE,
) -> list[EmbargoOutlive]:
    history = ledger.history()
    preferences = path_preferences(
        history, outlive_allowance=outlive_allowance
    )
    return preferences.case.outlive


def _only(
    ledger: Ledger,
    *,
    outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE,
) -> EmbargoOutlive:
    (reading,) = _readings(ledger, outlive_allowance=outlive_allowance)
    return reading


# ---------------------------------------------------------------------------
# The allowance (CEH-08-001, CEH-08-002)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-08-001")
@pytest.mark.spec("CEH-08-003")
@pytest.mark.spec("CEH-08-005")
def test_the_same_act_cascade_meets_the_goal() -> None:
    """This codebase's cascade: the report, the adoption and the exit."""
    ledger = _case_with_vendor()
    report = _report(ledger, "Pxa")
    publish(ledger, "Pxa")
    exit_ = exit_embargo(ledger, _THREAT)
    reading = _only(ledger)
    assert reading.signal is CSEvent.P
    assert reading.report.log_index == report
    assert reading.report.participant == VENDOR
    assert reading.form is IntervalForm.DONE
    assert reading.exit is not None
    assert reading.exit.log_index == exit_
    assert reading.delta == _at(exit_ * 2 + 1) - _at(report * 2 + 1)
    assert reading.allowance == EMBARGO_OUTLIVE_ALLOWANCE
    assert reading.met is True


@pytest.mark.spec("CEH-08-001")
def test_a_recorded_cascade_meets_the_goal_with_no_delta() -> None:
    """In the rv recording the report, adoption and exit share one stamp."""
    (history,) = read_case_event_histories(
        [recording_path("rv")]
    ).histories.values()
    (reading,) = path_preferences(history).case.outlive
    assert (reading.signal, reading.form) == (CSEvent.P, IntervalForm.DONE)
    assert reading.delta == timedelta(0)
    assert reading.met is True


@pytest.mark.spec("CEH-08-001")
@pytest.mark.spec("CEH-08-003")
@pytest.mark.spec("CEH-08-005")
def test_an_embargo_ended_more_than_a_day_after_p_does_not_meet_it() -> None:
    """Adoption waited 25 hours for the Case Owner (RSH-07-001)."""
    ledger = _case_with_vendor()
    report = _report(ledger, "Pxa")
    adoption = publish(ledger, "Pxa")
    exit_embargo(ledger, _THREAT)
    _delay(ledger, adoption, timedelta(hours=25))
    reading = _only(ledger)
    assert reading.form is IntervalForm.DONE
    assert reading.delta > EMBARGO_OUTLIVE_ALLOWANCE
    assert reading.report.log_index == report
    assert reading.met is False


@pytest.mark.spec("CEH-08-001")
@pytest.mark.spec("CEH-08-002")
def test_the_allowance_starts_at_the_first_report_not_the_adoption() -> None:
    """Maintainer on #6899: the allowance starts at the commit stamp of the
    first status that reports the signal."""
    ledger = _case_with_vendor()
    first = _report(ledger, "Pxa")
    _report(ledger, "Pxa", actor=OWNER)
    publish(ledger, "Pxa")
    exit_ = exit_embargo(ledger, _THREAT)
    _delay(ledger, first + 1, timedelta(hours=23))
    reading = _only(ledger)
    assert reading.report.log_index == first
    assert reading.delta == timedelta(hours=23) + timedelta(
        seconds=(exit_ - first) * 2
    )
    assert reading.met is True
    assert _only(ledger, outlive_allowance=timedelta(hours=22)).met is False


@pytest.mark.spec("CEH-08-001")
@pytest.mark.spec("CEH-08-005")
def test_an_embargo_still_in_force_at_the_ledgers_end_does_not_meet_it() -> (
    None
):
    """The report is never adopted; the delta runs to the last entry and
    is a lower bound."""
    ledger = _case_with_vendor()
    report = _report(ledger, "Pxa")
    last = ledger.add_status(OWNER, status("owner-a", OWNER, "ACCEPTED"))
    reading = _only(ledger)
    assert reading.form is IntervalForm.OPEN
    assert (reading.exit, reading.close) == (None, None)
    assert reading.as_of == _at(last * 2 + 1)
    assert reading.delta == _at(last * 2 + 1) - _at(report * 2 + 1)
    assert reading.delta < EMBARGO_OUTLIVE_ALLOWANCE
    assert reading.met is False


@pytest.mark.spec("CEH-08-005")
def test_an_exit_exactly_at_the_allowance_meets_it() -> None:
    """The allowance is inclusive: an exit at exactly the limit is met."""
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    publish(ledger, "Pxa")
    exit_embargo(ledger, _THREAT)
    delta = _only(ledger).delta
    assert delta > timedelta(0)
    assert _only(ledger, outlive_allowance=delta).met is True
    assert _only(ledger, outlive_allowance=delta - _TICK).met is False


@pytest.mark.spec("CEH-08-001")
def test_an_end_time_exit_carries_its_gap_label() -> None:
    """The delta stays on commit stamps; the exit's label rides along."""
    ledger = _case_with_vendor()
    _report(ledger, "pxA")
    exit_embargo(ledger, {"kind": "END_TIME_REACHED"})
    reading = _only(ledger)
    assert reading.form is IntervalForm.DONE
    assert reading.gaps == (GapLabel.STAMPED_WHEN_NEXT_HANDLED,)


@pytest.mark.spec("CEH-08-001")
def test_a_threat_signal_exit_and_an_open_reading_carry_no_gap() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    assert _only(ledger).gaps == ()
    exit_embargo(ledger, _THREAT)
    assert _only(ledger).gaps == ()


@pytest.mark.spec("CEH-08-001")
def test_an_unreadable_last_entry_still_moves_the_ledgers_end() -> None:
    """An open reading runs to the last stamped entry, read or not."""
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    last = ledger.add("not_a_semantic_type", "Note", OWNER)
    history = ledger.history()
    assert [u.log_index for u in history.unreadable_entries] == [last]
    reading = _only(ledger)
    assert reading.form is IntervalForm.OPEN
    assert reading.as_of == _at(last * 2 + 1)


def test_a_history_with_a_signal_report_names_its_ledger_end() -> None:
    with pytest.raises(ValidationError, match="last commit stamp"):
        CaseEventHistory(
            case_id="urn:uuid:case",
            source=LedgerSource.COMPLETE_COPY,
            end_confirmed=True,
            signal_reports=[_signal_report(CSEvent.P)],
        )


@pytest.mark.spec("CEH-08-001")
def test_a_close_with_the_embargo_in_force_cuts_the_reading_off() -> None:
    ledger = _case_with_vendor()
    report = _report(ledger, "Pxa")
    close = ledger.leave(OWNER)
    ledger.add_status(OWNER, status("owner-c", OWNER, "CLOSED"))
    reading = _only(ledger)
    assert reading.form is IntervalForm.CUT_OFF
    assert reading.close is not None
    assert reading.close.log_index == close
    assert reading.delta == _at(close * 2 + 1) - _at(report * 2 + 1)
    assert reading.gaps == tuple(reading.close.gaps)
    assert reading.met is False


@pytest.mark.spec("CEH-08-001")
def test_a_revision_continues_the_embargo_to_its_own_exit() -> None:
    ledger = _case_with_vendor()
    report = _report(ledger, "pxA")
    ledger.add("activate_embargo_on_case", "Add", OWNER, embargo(EMBARGO_2))
    exit_ = exit_embargo(ledger, _THREAT, embargo_id=EMBARGO_2)
    reading = _only(ledger)
    assert reading.report.embargo_id == EMBARGO
    assert reading.exit is not None
    assert reading.exit.log_index == exit_
    assert reading.delta == _at(exit_ * 2 + 1) - _at(report * 2 + 1)


@pytest.mark.spec("CEH-08-001")
def test_a_signal_with_no_embargo_in_force_has_no_reading() -> None:
    """Nor does an embargo that starts after the first report: it did not
    find the signal in force, so the goal does not read it."""
    ledger = _case_with_vendor()
    exit_embargo(ledger)
    _report(ledger, "pxA")
    ledger.add("activate_embargo_on_case", "Add", OWNER, embargo(EMBARGO_2))
    history = ledger.history()
    (report,) = history.signal_reports
    assert report.embargo_id is None
    assert history.of_kind(EventKind.EMBARGO_START)[-1].embargo_id == EMBARGO_2
    assert path_preferences(history).case.outlive == []


@pytest.mark.spec("CEH-08-001")
def test_an_exit_of_a_replaced_embargo_is_not_its_end() -> None:
    """A terminate naming the embargo a revision replaced ends nothing in
    force; the revision is still in force at the ledger's end."""
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    ledger.add("activate_embargo_on_case", "Add", OWNER, embargo(EMBARGO_2))
    exit_embargo(ledger, _THREAT, embargo_id=EMBARGO)
    reading = _only(ledger)
    assert reading.form is IntervalForm.OPEN
    assert reading.exit is None
    assert reading.met is False


@pytest.mark.spec("CEH-08-001")
@pytest.mark.spec("CEH-04-019")
def test_a_case_created_public_with_its_default_embargo_is_read() -> None:
    """One entry raises P and starts the embargo: the embargo is in force
    at the report."""
    ledger = Ledger()
    ledger.genesis(
        [participant(OWNER, [status("owner-r", OWNER, "RECEIVED")])],
        pxa="Pxa",
    )
    exit_ = exit_embargo(ledger, _THREAT)
    reading = _only(ledger)
    assert (reading.report.log_index, reading.report.embargo_id) == (
        0,
        EMBARGO,
    )
    assert reading.exit is not None
    assert reading.exit.log_index == exit_


@pytest.mark.spec("CEH-08-001")
def test_a_close_before_the_report_cuts_the_reading_off_at_zero() -> None:
    """A foreign log closing with the embargo active (CM-23-011) and a
    status arriving after: no time to outlive in, never a negative delta."""
    ledger = _case_with_vendor()
    close = ledger.leave(OWNER)
    _report(ledger, "Pxa")
    reading = _only(ledger)
    assert reading.form is IntervalForm.CUT_OFF
    assert reading.close is not None
    assert reading.close.log_index == close
    assert reading.delta == timedelta(0)
    assert reading.met is False


@pytest.mark.spec("CEH-08-001")
def test_a_case_status_with_no_participant_report_before_it_starts_it() -> (
    None
):
    ledger = _case_with_vendor()
    adoption = publish(ledger, "Pxa")
    exit_embargo(ledger, _THREAT)
    reading = _only(ledger)
    assert reading.report.log_index == adoption
    assert reading.report.participant is None


@pytest.mark.spec("CEH-08-001")
def test_each_signal_is_read_once_from_its_own_first_report() -> None:
    """P and X raised together, then A later: three readings, P, X, A."""
    ledger = _case_with_vendor()
    attacks = _report(ledger, "pxA")
    public = _report(ledger, "PXA", actor=OWNER)
    exit_embargo(ledger, _THREAT)
    readings = _readings(ledger)
    assert [r.signal for r in readings] == [CSEvent.P, CSEvent.X, CSEvent.A]
    assert [r.report.log_index for r in readings] == [public, public, attacks]


@pytest.mark.spec("CEH-08-002")
def test_the_allowance_is_one_named_24_hour_default() -> None:
    assert timedelta(hours=24) == EMBARGO_OUTLIVE_ALLOWANCE
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    with pytest.raises(ValueError, match="negative"):
        _readings(ledger, outlive_allowance=timedelta(seconds=-1))


# ---------------------------------------------------------------------------
# Observed attacks: the verdict beside the time left (CEH-08-004, CEH-08-005)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-08-004")
@pytest.mark.spec("CEH-08-005")
def test_attacks_are_judged_like_p_and_x_beside_the_time_left() -> None:
    """Maintainer on #6899: was the embargo meaningfully shortened by the
    discovery of attacks?  And: keep A's 24-hour pass/fail."""
    ledger = _case_with_vendor()
    report = _report(ledger, "pxA")
    exit_ = exit_embargo(ledger, _THREAT)
    reading = _only(ledger)
    assert reading.signal is CSEvent.A
    assert (reading.allowance, reading.met) == (
        EMBARGO_OUTLIVE_ALLOWANCE,
        True,
    )
    time_left = datetime.fromisoformat(EMBARGO_END) - _at(report * 2 + 1)
    assert reading.time_left == time_left
    delta = _at(exit_ * 2 + 1) - _at(report * 2 + 1)
    assert reading.share_of_time_left == Fraction(
        delta // timedelta(microseconds=1),
        time_left // timedelta(microseconds=1),
    )


@pytest.mark.spec("CEH-08-005")
def test_attacks_kept_more_than_a_day_do_not_meet_the_goal() -> None:
    """A case may keep its embargo after attacks (VP-09-003), but the goal
    still judges how long it ran on."""
    ledger = _case_with_vendor()
    _report(ledger, "pxA")
    exit_ = exit_embargo(ledger, _THREAT)
    _delay(ledger, exit_, timedelta(hours=25))
    reading = _only(ledger)
    assert reading.signal is CSEvent.A
    assert reading.form is IntervalForm.DONE
    assert reading.delta > EMBARGO_OUTLIVE_ALLOWANCE
    assert reading.met is False


@pytest.mark.spec("CEH-08-004")
def test_p_and_x_carry_the_time_left_beside_their_verdict() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    exit_embargo(ledger, _THREAT)
    reading = _only(ledger)
    assert reading.time_left is not None
    assert reading.time_left > timedelta(0)
    assert reading.share_of_time_left is not None
    assert reading.met is True


@pytest.mark.spec("CEH-08-004")
def test_no_time_left_gives_no_share() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "pxA")
    _delay(ledger, 0, timedelta(days=5))  # past the embargo's end time
    reading = _only(ledger)
    assert reading.time_left is not None
    assert reading.time_left < timedelta(0)
    assert reading.share_of_time_left is None


@pytest.mark.spec("CEH-08-004")
def test_no_end_time_stated_gives_no_time_left_and_no_share() -> None:
    ledger = _case_with_vendor()
    del ledger.entries[0]["payloadSnapshot"]["object"]["embargoRegister"][0][
        "endTime"
    ]
    _report(ledger, "pxA")
    exit_embargo(ledger, _THREAT)
    reading = _only(ledger)
    assert reading.report.embargo_end_time is None
    assert (reading.time_left, reading.share_of_time_left) == (None, None)
    assert reading.form is IntervalForm.DONE


# ---------------------------------------------------------------------------
# The record refuses a misplaced field
# ---------------------------------------------------------------------------


def _signal_report(
    signal: CSEvent, embargo_id: str | None = EMBARGO
) -> SignalReport:
    return SignalReport(
        signal=signal,
        semantic_type=MessageSemantics.ADD_CASE_STATUS_TO_CASE,
        log_index=3,
        committed_at=_at(7),
        embargo_id=embargo_id,
    )


@pytest.mark.parametrize(
    ("signal", "allowance", "form", "embargo_id", "message"),
    [
        (CSEvent.P, timedelta(1), IntervalForm.UNKNOWN, EMBARGO, "never"),
        (CSEvent.P, timedelta(1), IntervalForm.DONE, EMBARGO, "its exit"),
        (CSEvent.P, timedelta(1), IntervalForm.OPEN, None, "no embargo"),
        (CSEvent.X, timedelta(-1), IntervalForm.OPEN, EMBARGO, "negative"),
    ],
)
def test_a_misplaced_field_is_refused(
    signal: CSEvent,
    allowance: timedelta,
    form: IntervalForm,
    embargo_id: str | None,
    message: str,
) -> None:
    with pytest.raises(ValidationError, match=message):
        EmbargoOutlive(
            report=_signal_report(signal, embargo_id),
            form=form,
            as_of=_at(9),
            delta=timedelta(seconds=2),
            allowance=allowance,
        )


def test_a_signal_report_names_only_a_public_state_signal() -> None:
    with pytest.raises(ValidationError, match="not a public-state signal"):
        _signal_report(CSEvent.F)
    with pytest.raises(ValidationError, match="needs the embargo"):
        SignalReport(
            signal=CSEvent.P,
            semantic_type=MessageSemantics.ADD_CASE_STATUS_TO_CASE,
            log_index=0,
            committed_at=_at(1),
            embargo_end_time=_at(9),
        )


def test_the_readings_are_one_per_signal_in_order() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "PXa")
    case = path_preferences(ledger.history()).case
    with pytest.raises(ValidationError, match="one per signal"):
        CasePathCounts(
            duration=case.duration, outlive=list(reversed(case.outlive))
        )


def test_the_cm_is_not_special_as_a_reporter() -> None:
    """A status the CASE_MANAGER writes reports a signal like any other."""
    ledger = _case_with_vendor()
    report = _report(ledger, "Pxa", actor=CM)
    assert _only(ledger).report.log_index == report
