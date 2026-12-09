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
"""The case's path preferences read in words, each value as the measure
model holds it (#7109).

Spec: SHD-11-001, SHD-11-002, SHD-11-003, SHD-11-004.
"""

import re
from datetime import UTC, datetime, timedelta
from fractions import Fraction

import pytest

from test.measure.history.builders import (
    EMBARGO,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    basis,
    case_status,
    exit_embargo,
    publish,
    seat_vendor,
    status,
)
from test.shadow.dashboard.view._support import NAMES
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.history import CaseEvent, CaseEventKind, EventKind
from vultron.measure.preferences import (
    EMBARGO_OUTLIVE_ALLOWANCE,
    CloseCompletion,
    CompletionBreak,
    CompletionEventKind,
    DurationUndefined,
    EmbargoBreach,
    EmbargoDuration,
    EmbargoOutlive,
    ParticipantPathCounts,
    path_preferences,
)
from vultron.shadow.dashboard import view

_T0 = datetime(2026, 1, 1, tzinfo=UTC)
_THREAT = {"kind": "THREAT_SIGNAL", "signals": ["P"]}
_VENDOR_NAMES = {VENDOR: "Vendor B", REPORTER: "Finder"}


def _case_with_vendor() -> Ledger:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    return ledger


def _report(
    ledger: Ledger,
    pxa: str,
    bases: list[dict[str, object]] | None = None,
    *,
    actor: str = VENDOR,
) -> int:
    """*actor*'s status reporting *pxa*, stating *bases*."""
    return ledger.add_status(
        actor,
        status(
            f"{actor}-{pxa}",
            actor,
            "ACCEPTED",
            vf="Vf",
            roles=("VENDOR",),
            case_status=case_status(f"{actor}-cs-{pxa}", pxa, bases=bases),
        ),
    )


def _outlive(
    ledger: Ledger,
    *,
    outlive_allowance: timedelta = EMBARGO_OUTLIVE_ALLOWANCE,
) -> EmbargoOutlive:
    history = ledger.history()
    preferences = path_preferences(
        history, outlive_allowance=outlive_allowance
    )
    (reading,) = preferences.case.outlive
    return reading


def _breach(ledger: Ledger) -> EmbargoBreach:
    (breach,) = path_preferences(ledger.history()).case.embargo_breaches
    return breach


# ---------------------------------------------------------------------------
# Embargo Invites (SHD-11-001)
# ---------------------------------------------------------------------------


@pytest.mark.spec("SHD-11-001")
def test_each_participant_reads_its_invites_and_answered_ratio() -> None:
    counts = [
        ParticipantPathCounts(
            participant=VENDOR, answered=1, timed_out=2, timed_out_by_close=1
        ),
        ParticipantPathCounts(participant=REPORTER),
    ]
    assert view.invite_rows(counts, _VENDOR_NAMES) == [
        {
            "Participant": "Vendor B",
            "Answered": 1,
            "Timed out": 2,
            "Timed out by the close": 1,
            "Answered ratio": "33%",
        },
        {
            "Participant": "Finder",
            "Answered": 0,
            "Timed out": 0,
            "Timed out by the close": 0,
            "Answered ratio": view.NO_VALUE,
        },
    ]


def test_an_invite_timed_out_by_the_close_is_left_out_of_the_ratio() -> None:
    (row,) = view.invite_rows(
        [ParticipantPathCounts(participant=VENDOR, timed_out_by_close=2)],
        NAMES,
    )
    assert row["Answered ratio"] == view.NO_VALUE
    assert row["Timed out by the close"] == 2


# ---------------------------------------------------------------------------
# The case's embargo (SHD-11-001)
# ---------------------------------------------------------------------------


@pytest.mark.spec("SHD-11-001")
def test_the_default_and_revisions_read_in_words() -> None:
    assert view.default_line(True) == (
        "A negotiated embargo replaced the default embargo."
    )
    assert view.default_line(False) == "The default embargo was not replaced."
    assert view.revisions_line(0) == "Embargo not revised."
    assert view.revisions_line(1) == "Embargo revised 1 time."
    assert view.revisions_line(2) == "Embargo revised 2 times."


@pytest.mark.spec("SHD-11-001")
def test_a_duration_with_a_ratio_reads_it_with_its_times() -> None:
    duration = EmbargoDuration(
        start=_T0,
        end=_T0 + timedelta(days=90),
        last_fix=_T0 + timedelta(days=75),
    )
    line = view.duration_line(duration, NAMES)
    assert line.startswith(
        "Embargo duration over the time to the last fix: 1.2 (embargo"
        " started 2026-01-01T00:00:00.000000+00:00, ended"
    )
    assert "last fix ready 2026-03-17" in line


@pytest.mark.parametrize(
    ("reason", "times"),
    [
        (DurationUndefined.NO_EMBARGO, {}),
        (DurationUndefined.NOT_ENDED, {"start": _T0}),
        (
            DurationUndefined.FIX_PENDING,
            {"start": _T0, "end": _T0 + timedelta(days=1)},
        ),
        (
            DurationUndefined.NO_FIX,
            {"start": _T0, "end": _T0 + timedelta(days=1)},
        ),
        (
            DurationUndefined.FIXES_BEFORE_EMBARGO,
            {
                "start": _T0,
                "end": _T0 + timedelta(days=1),
                "last_fix": _T0 - timedelta(days=1),
            },
        ),
    ],
)
@pytest.mark.spec("SHD-11-001")
def test_a_duration_with_no_ratio_says_why(
    reason: DurationUndefined, times: dict[str, datetime]
) -> None:
    duration = EmbargoDuration.model_validate({"undefined": reason, **times})
    line = view.duration_line(duration, NAMES)
    assert line.startswith(
        f"No embargo duration ratio: {view.DURATION_UNDEFINED_TEXT[reason]}"
    )
    assert ("embargo started" in line) is bool(times)


def test_every_reason_for_no_ratio_has_words() -> None:
    assert set(view.DURATION_UNDEFINED_TEXT) == set(DurationUndefined)


def test_a_vendor_with_no_fix_is_named_beside_the_ratio() -> None:
    duration = EmbargoDuration(
        start=_T0,
        end=_T0 + timedelta(days=2),
        last_fix=_T0 + timedelta(days=1),
        vendors_without_fix=(VENDOR,),
    )
    line = view.duration_line(duration, _VENDOR_NAMES)
    assert ": 2 (embargo" in line
    assert line.endswith("  Vendors with no fix: Vendor B.")


def test_the_embargo_lines_are_its_default_revisions_and_duration() -> None:
    counts = path_preferences(_case_with_vendor().history()).case
    assert view.embargo_lines(counts, NAMES) == [
        view.default_line(counts.default_replaced),
        view.revisions_line(counts.revisions),
        view.duration_line(counts.duration, NAMES),
    ]


@pytest.mark.parametrize(
    ("ratio", "text"),
    [(Fraction(6, 5), "1.2"), (Fraction(56, 55), "1.02"), (Fraction(2), "2")],
)
def test_a_ratio_reads_to_two_places(ratio: Fraction, text: str) -> None:
    assert view.ratio_text(ratio) == text


# ---------------------------------------------------------------------------
# The outlive readings, against the allowance (SHD-11-002)
# ---------------------------------------------------------------------------


@pytest.mark.spec("SHD-11-002")
def test_an_exit_within_the_allowance_reads_met_with_the_allowance() -> None:
    ledger = _case_with_vendor()
    report = _report(ledger, "Pxa")
    publish(ledger, "Pxa")
    exit_index = exit_embargo(ledger, _THREAT)
    (row,) = view.outlive_rows([_outlive(ledger)])
    assert row["Signal"] == "Public Awareness"
    assert row["First report"] == f"#{report}"
    assert row["Embargo"] == f"exited (#{exit_index})"
    assert row["Allowance"] == "1d"
    assert row["Goal"] == "✅ met"
    assert row["Data gaps"] == view.NO_VALUE
    assert row["Time left at the report"] != view.NO_VALUE
    assert str(row["Share used"]).endswith("%")


@pytest.mark.spec("SHD-11-002")
def test_a_smaller_allowance_reads_not_met_and_shows_itself() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    publish(ledger, "Pxa")
    exit_embargo(ledger, _THREAT)
    reading = _outlive(ledger, outlive_allowance=timedelta(0))
    assert reading.delta > timedelta(0)
    (row,) = view.outlive_rows([reading])
    assert (row["Allowance"], row["Goal"]) == ("0s", "❌ not met")


@pytest.mark.spec("SHD-11-002")
def test_an_embargo_still_in_force_reads_as_a_bound_and_not_met() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    ledger.add_status(OWNER, status("owner-a", OWNER, "ACCEPTED"))
    (row,) = view.outlive_rows([_outlive(ledger)])
    assert row["Embargo"] == "still in force"
    assert str(row["Report to end"]).startswith("≥ ")
    assert row["Goal"] == "❌ not met"


@pytest.mark.spec("SHD-11-002")
def test_a_close_that_cut_the_reading_off_is_named() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    close = ledger.leave(OWNER)
    ledger.add_status(OWNER, status("owner-c", OWNER, "CLOSED"))
    (row,) = view.outlive_rows([_outlive(ledger)])
    assert row["Embargo"] == f"cut off by the case close (#{close})"
    assert not str(row["Report to end"]).startswith("≥")
    assert row["Goal"] == "❌ not met"


def test_no_end_time_reads_no_time_left_and_no_share() -> None:
    ledger = _case_with_vendor()
    del ledger.entries[0]["payloadSnapshot"]["object"]["embargoRegister"][0][
        "endTime"
    ]
    _report(ledger, "pxA")
    exit_embargo(ledger, _THREAT)
    (row,) = view.outlive_rows([_outlive(ledger)])
    assert row["Time left at the report"] == view.NO_VALUE
    assert row["Share used"] == view.NO_VALUE


@pytest.mark.spec("SHD-11-002")
def test_the_allowance_line_names_the_allowance_and_its_setting() -> None:
    line = view.allowance_line(timedelta(hours=48))
    assert "an allowance of 2d." in line
    assert "VULTRON_SHADOW__OUTLIVE_ALLOWANCE" in line
    assert line.endswith("the protocol default, 1d.")


# ---------------------------------------------------------------------------
# Embargo breaches, with their perspectives (SHD-11-003, SHD-11-004)
# ---------------------------------------------------------------------------


@pytest.mark.spec("SHD-11-003")
def test_a_breach_reads_its_signals_embargo_and_first_report() -> None:
    ledger = _case_with_vendor()
    report = _report(ledger, "PXa")
    line = view.breach_line(_breach(ledger))
    assert line.startswith(
        "Breach: Public Awareness and Exploit Public reached the embargo"
        f" then in force, first reported at #{report} ("
    )
    assert EMBARGO not in line


@pytest.mark.spec("SHD-11-003")
@pytest.mark.spec("SHD-11-004")
def test_each_perspective_reads_side_by_side_as_stated() -> None:
    """ "I posted it", "they posted it", "someone outside did" and no basis
    at all are rows of one breach, in log-index order."""
    ledger = _case_with_vendor()
    own = basis("P", "SENDER", evidence=("https://v.example/post",))
    own["summary"] = "I posted the advisory early"
    own["evidence"][0]["name"] = "Vendor post"
    first = _report(ledger, "Pxa", [own])
    second = _report(
        ledger,
        "Pxa",
        [basis("P", "PARTICIPANT", participant=VENDOR)],
        actor=REPORTER,
    )
    third = publish(
        ledger,
        "Pxa",
        bases=[
            basis(
                "P",
                "OUTSIDE",
                evidence=("https://news.example", "https://v.example/post"),
            )
        ],
    )
    breach = _breach(ledger)
    rows = view.perspective_rows(breach, _VENDOR_NAMES)
    assert [r["#"] for r in rows] == [first, second, third]
    assert [r["Reported by"] for r in rows] == [
        "Vendor B",
        "Finder",
        "Case Manager",
    ]
    assert [r["Made public by, as stated"] for r in rows] == [
        "the reporter",
        "Vendor B",
        "someone outside the case",
    ]
    assert [r["Summary"] for r in rows] == [
        "I posted the advisory early",
        view.NO_VALUE,
        view.NO_VALUE,
    ]
    post = "Vendor post <https://v.example/post>"
    assert rows[0]["Evidence"] == post
    assert rows[1]["Evidence"] == view.NO_VALUE
    assert (
        rows[2]["Evidence"] == "https://news.example; https://v.example/post"
    )
    assert view.evidence_lines(breach) == [post, "https://news.example"]


@pytest.mark.spec("SHD-11-003")
def test_a_status_with_no_basis_reads_as_not_known() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    (row,) = view.perspective_rows(_breach(ledger), NAMES)
    assert row["Made public by, as stated"] == "not known (no basis stated)"
    assert (row["Summary"], row["Evidence"]) == (view.NO_VALUE, view.NO_VALUE)


def test_a_case_status_naming_no_author_says_so() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa")
    breach = _breach(ledger)
    unnamed = breach.model_copy(
        update={
            "perspectives": [
                p.model_copy(update={"reporter": None})
                for p in breach.perspectives
            ]
        }
    )
    (row,) = view.perspective_rows(unnamed, NAMES)
    assert row["Reported by"] == view.NO_AUTHOR


def test_a_basis_stating_no_who_reads_as_not_known() -> None:
    ledger = _case_with_vendor()
    _report(ledger, "Pxa", [basis("P")])
    (row,) = view.perspective_rows(_breach(ledger), NAMES)
    assert row["Made public by, as stated"] == "not known"


@pytest.mark.spec("SHD-11-004")
def test_no_breach_row_or_column_counts_a_participant() -> None:
    """The Invites table holds no breach column, and a breach's rows are
    its perspectives, one per status, in fixed columns, with no count and
    no cell that counts breaches."""
    ledger = _case_with_vendor()
    _report(ledger, "Pxa", [basis("P", "SENDER")])
    _report(
        ledger,
        "Pxa",
        [basis("P", "PARTICIPANT", participant=VENDOR)],
        actor=REPORTER,
    )
    preferences = path_preferences(ledger.history())
    invite_columns = {
        column
        for row in view.invite_rows(preferences.participants, NAMES)
        for column in row
    }
    assert invite_columns == {
        "Participant",
        "Answered",
        "Timed out",
        "Timed out by the close",
        "Answered ratio",
    }
    (breach,) = preferences.case.embargo_breaches
    rows = view.perspective_rows(breach, NAMES)
    assert len(rows) == len(breach.perspectives)
    assert all(
        list(row)
        == [
            "#",
            "Signal",
            "Reported by",
            "Made public by, as stated",
            "Summary",
            "Evidence",
            "Committed",
        ]
        for row in rows
    )
    assert all(
        not isinstance(cell, int) or column == "#"
        for row in rows
        for column, cell in row.items()
    )
    assert not any(
        re.search(r"\d+\s+breach", str(cell), re.IGNORECASE)
        for row in rows
        for cell in row.values()
    )
    assert not re.search(r"\d+\s+breach", view.breach_line(breach))


def _close_at(
    index: int, kind: CaseEventKind, participant: str | None = None
) -> CaseEvent:
    return CaseEvent(
        kind=kind,
        participant=participant,
        semantic_type=MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        log_index=index,
        committed_at=_T0 + timedelta(seconds=index),
    )


@pytest.mark.spec("SHD-11-005")
def test_each_judged_close_reads_its_goal_and_what_broke_it() -> None:
    """A close the fix and public awareness followed is broken by both,
    each named with its entry and, for the fix, whose; a close after both
    meets the goal (ADR-0229)."""
    early = CloseCompletion(
        participant=VENDOR,
        roles=("VENDOR",),
        close=_close_at(3, EventKind.REPORT_CLOSED, VENDOR),
        breaks=[
            CompletionBreak(
                kind=CompletionEventKind.FIX_READY,
                event=_close_at(5, CSEvent.F, VENDOR),
                participant=VENDOR,
            ),
            CompletionBreak(
                kind=CompletionEventKind.PUBLIC_AWARENESS,
                event=_close_at(6, CSEvent.P),
            ),
        ],
    )
    late = CloseCompletion(
        participant=REPORTER,
        close=_close_at(7, EventKind.REPORT_CLOSED, REPORTER),
    )
    assert view.closure_rows([early, late], _VENDOR_NAMES) == [
        {
            "Participant": "Vendor B",
            "Roles": "VENDOR",
            "Closed at entry": 3,
            "Goal": view.GOAL_BADGES[False],
            "Broken by": (
                "fix ready (Vendor B), entry 5; public awareness, entry 6"
            ),
        },
        {
            "Participant": "Finder",
            "Roles": view.NO_VALUE,
            "Closed at entry": 7,
            "Goal": view.GOAL_BADGES[True],
            "Broken by": view.NO_VALUE,
        },
    ]


def test_every_completion_event_kind_has_words() -> None:
    assert set(view.COMPLETION_EVENT_TEXT) == set(CompletionEventKind)
