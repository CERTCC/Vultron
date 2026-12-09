"""Every desideratum of a vendor's scope reads in words, one row each
with a column per scored vendor (#6366, #6669).

Spec: CRD-02-005.
"""

from datetime import UTC, datetime, timedelta
from fractions import Fraction

import pytest

from test.shadow.dashboard._support import (
    reading_with_d_unobservable,
    recording_analysis,
)
from test.shadow.dashboard.view._support import NAMES, VENDOR, narrative_line
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs import CS_pxa
from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.measure.advice import scope_shift
from vultron.measure.baselines import (
    EXTENDED,
    ORIGINAL,
    EventKind as JointKind,
    ModelName,
    VendorDesideratum,
    desideratum_by_notation,
    scope_desiderata,
)
from vultron.measure.history import CaseEvent, CaseEventKind, EventKind
from vultron.measure.scoring import UnscoredScope
from vultron.measure.standing import (
    CaseStanding,
    DesideratumMargin,
    DesideratumStatus,
    MarginForm,
    MissingEntry,
    ParticipantStanding,
    desiderata_margins,
    desideratum_margin,
)
from vultron.shadow.analysis import analyse, margin_as_of, point_analysis
from vultron.shadow.dashboard import view

#: An as-of time for margins over no events.
_AS_OF = datetime(2026, 1, 1, tzinfo=UTC)


def test_a_desideratum_reads_in_words_and_in_event_letters() -> None:
    standing = recording_analysis().standing
    assert standing is not None
    vendor = next(p for p in standing.participants if p.desiderata)
    first = vendor.desiderata[0]
    (before,) = first.before
    assert view.desideratum_label(first) == (
        f"{view.DESIDERATUM_EVENT_LABELS[before]} before"
        f" {view.DESIDERATUM_EVENT_LABELS[first.after]}"
    )
    assert view.desideratum_code(first) == (
        f"{before.value} ≺ {first.after.value}"
    )


def test_the_completion_goal_lists_each_completion_event() -> None:
    """The completion goal orders several events before the close
    (ADR-0229), so its label and code list each, in order."""
    standing = recording_analysis().standing
    assert standing is not None
    vendor = next(p for p in standing.participants if p.desiderata)
    (completion,) = [d for d in vendor.desiderata if len(d.before) > 1]
    assert view.desideratum_label(completion) == (
        "Fix Ready, Public Awareness, Embargo Exit before Report Closure"
    )
    assert view.desideratum_code(completion) == "F, P, Ex ≺ C"


def test_a_report_handling_desideratum_reads_in_its_own_events() -> None:
    standing = recording_analysis().standing
    assert standing is not None
    vendor = next(p for p in standing.participants if p.desiderata)
    (accepted,) = [
        d for d in vendor.desiderata if d.notation == r"$\evAc_i \prec \evP$"
    ]
    assert view.desideratum_label(accepted) == (
        "Report Acceptance before Public Awareness"
    )
    assert view.desideratum_code(accepted) == "Ac ≺ P"


def test_desiderata_rows_give_each_scored_vendor_its_own_column() -> None:
    analysis = recording_analysis()
    assert analysis.standing is not None
    rows = view.desiderata_rows(
        analysis.standing.participants, analysis.actor_names, analysis.margins
    )
    assert len(rows) == len(scope_desiderata())
    assert set(rows[0]) == {
        "Desideratum",
        "Events",
        "Vendor",
        "Vendor margin",
        "Vendor2",
        "Vendor2 margin",
    }
    assert rows[0]["Vendor"] in view.DESIDERATUM_BADGES.values()


def _counted_by_case_advice(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each catalog desideratum whose reading moves a vendor's scope, found
    by asking :func:`scope_shift`, not by reading its list.

    Every weight is set to 1, so a desideratum that chance always meets,
    whose weight is 0 (``Ac_i ≺ F_i``, ADR-0227), still shows that the
    scope sums it."""
    from vultron.measure.advice import shifts

    monkeypatch.setattr(shifts, "_weight", lambda _key: Fraction(1))
    counted = []
    for d in (*ORIGINAL, *EXTENDED):
        other = 2 if d.model is ModelName.TWO_VENDOR else None
        shift = scope_shift({VendorDesideratum(d, 1, other): Fraction(1)}, 2)
        if any(part for parts in shift for part in parts):
            counted.append(d.notation)
    return counted


def test_the_table_shows_exactly_the_desiderata_case_advice_sums(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#6669 AC-2: the table's rows and case advice's scope are one list, so
    a desideratum added to either and not the other fails here."""
    analysis = recording_analysis()
    assert analysis.standing is not None
    participants = analysis.standing.participants
    rows = view.desiderata_rows(
        participants, analysis.actor_names, analysis.margins
    )
    vendor = next(p for p in participants if p.desiderata)
    assert [row["Events"] for row in rows] == [
        view.desideratum_code(d) for d in vendor.desiderata
    ]
    assert [d.notation for d in vendor.desiderata] == _counted_by_case_advice(
        monkeypatch
    )


def test_each_group_of_equivalent_desiderata_shows_once() -> None:
    """#6669 AC-3: ``E ≺ P`` stands for ``E ≺ X`` and ``E ≺ A``, and
    ``ExOwn ≺ P`` for its two (ADR-0200)."""
    analysis = recording_analysis()
    assert analysis.standing is not None
    codes = [
        row["Events"]
        for row in view.desiderata_rows(
            analysis.standing.participants,
            analysis.actor_names,
            analysis.margins,
        )
    ]
    assert len(codes) == len(set(codes))
    assert {"E ≺ P", "ExOwn ≺ P", "F ≺ ExOwn"} <= set(codes)
    assert not {"E ≺ X", "E ≺ A", "ExOwn ≺ X", "ExOwn ≺ A"} & set(codes)
    assert "V ≺ F" not in codes


def test_an_unwalked_vendor_reads_not_scored_and_its_tally_counts_them() -> (
    None
):
    unwalked = ParticipantStanding(
        participant=VENDOR,
        rm=RM.RECEIVED,
        case=CaseStanding(em=EM.NONE, pxa=CS_pxa.pxa),
        sequence=(CSEvent.V,),
        scope=UnscoredScope(reason="the case stands in no joint state"),
    )
    rows = view.desiderata_rows(
        [unwalked],
        NAMES,
        {VENDOR: desiderata_margins([], VENDOR, as_of=_AS_OF)},
    )
    by_code = {row["Events"]: row["Vendor"] for row in rows}
    assert (
        by_code["Ac ≺ P"]
        == view.DESIDERATUM_BADGES[DesideratumStatus.UNSCORED]
    )
    # The twelve take chance from the walk too (ADR-0234), so none keeps
    # a status the walk did not read.
    assert (
        by_code["V ≺ P"] == view.DESIDERATUM_BADGES[DesideratumStatus.UNSCORED]
    )
    (row,) = view.participant_rows([unwalked], NAMES)
    assert f"▫️ {len(scope_desiderata())}" in str(row["Desiderata"])
    assert row["Not scored because"] == (
        "every desideratum: the case stands in no joint state"
    )


def test_vendors_that_share_a_label_keep_their_own_columns() -> None:
    analysis = recording_analysis()
    assert analysis.standing is not None
    vendors = [p for p in analysis.standing.participants if p.desiderata]
    same = {p.participant: "Events" for p in vendors}
    rows = view.desiderata_rows(
        analysis.standing.participants, same, analysis.margins
    )
    assert set(rows[0]) == {
        "Desideratum",
        "Events",
        *(f"Events ({p.participant})" for p in vendors),
        *(f"Events ({p.participant}) margin" for p in vendors),
    }
    assert rows[0]["Events"] == view.desideratum_code(vendors[0].desiderata[0])


@pytest.mark.spec("CRD-02-005")
def test_an_unknown_desideratum_shows_its_own_badge_and_count() -> None:
    analysis = analyse(reading_with_d_unobservable())
    unseen, names = analysis.standing, analysis.actor_names
    assert unseen is not None
    rows = view.desiderata_rows(unseen.participants, names, analysis.margins)
    by_code = {row["Events"]: row for row in rows}
    for code in ("D ≺ P", "D ≺ X", "D ≺ A"):
        assert by_code[code]["Vendor"] == "❔ unknown"
    assert by_code["F ≺ P"]["Vendor"] != "❔ unknown"
    vendor = next(
        r
        for r in view.participant_rows(unseen.participants, names)
        if r["Participant"] == "Vendor"
    )
    assert "❔ 3" in str(vendor["Desiderata"])
    # The fix path reads D, which the source cannot see, as unknown.
    assert vendor["Fix path"] == "❔ Fix ready or fix deployed"


def test_no_scored_vendor_gives_no_desiderata_rows() -> None:
    assert view.desiderata_rows([], {}, {}) == []


_F_P = desideratum_by_notation(r"$\evF \prec \evP$")


def _event(
    kind: CaseEventKind, log_index: int, participant: str | None = None
) -> CaseEvent:
    """An event at *log_index*, committed *log_index* hours after _AS_OF."""
    return CaseEvent(
        kind=kind,
        participant=participant,
        semantic_type=MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        log_index=log_index,
        committed_at=_AS_OF + timedelta(hours=log_index),
    )


def _cell(
    events: list[CaseEvent],
    *,
    as_of_hours: int = 30,
    unobservable: frozenset[CaseEventKind] = frozenset(),
) -> str:
    """The F ≺ P margin cell over *events*."""
    return view.margin_cell(
        desideratum_margin(
            events,
            _F_P,
            VENDOR,
            as_of=_AS_OF + timedelta(hours=as_of_hours),
            unobservable=unobservable,
        )
    )


def _fix(log_index: int) -> CaseEvent:
    return _event(CSEvent.F, log_index, VENDOR)


def _public(log_index: int) -> CaseEvent:
    return _event(CSEvent.P, log_index)


@pytest.mark.spec("SHD-07-001", "SHD-07-002", "SHD-07-004")
@pytest.mark.parametrize(
    ("events", "cell"),
    [
        ([_fix(1), _public(28)], "+1d 3h"),
        ([_public(1), _fix(3)], "−2h"),
        ([_fix(2), _public(2)], "0s"),
        ([_fix(6)], "≥ 1d"),
        ([_public(5)], "≤ −1d 1h"),
        (
            [_public(5), _event(EventKind.REPORT_CLOSED, 2, VENDOR)],
            "≤ 0s, cut off by the report close",
        ),
        ([], view.NOT_SEEN_CELL),
    ],
    ids=[
        "met",
        "broken",
        "tie",
        "at least",
        "at most",
        "closed before",
        "neither seen",
    ],
)
def test_each_margin_reads_as_its_own_cell(
    events: list[CaseEvent], cell: str
) -> None:
    """#6891 AC-2: the signed margin, the two bounds and not seen; each
    bound runs to the as-of time, 30 hours in."""
    assert _cell(events) == cell


@pytest.mark.spec("SHD-07-008")
@pytest.mark.parametrize(
    "events", [[], [_fix(1)]], ids=["neither seen", "one seen"]
)
def test_an_unobservable_event_reads_as_unknown(
    events: list[CaseEvent],
) -> None:
    """#6891 AC-2: an event the source never records reads as ``?``."""
    unobservable = frozenset({CSEvent.F})
    assert _cell(events, unobservable=unobservable) == view.UNKNOWN_CELL


@pytest.mark.spec("SHD-07-003")
def test_a_bound_a_close_cut_off_names_that_close() -> None:
    """#6891 AC-5: measured to the close, not to the as-of time."""
    report_close = _event(EventKind.REPORT_CLOSED, 4, VENDOR)
    assert _cell([_public(1), report_close]) == (
        "≤ −3h, cut off by the report close"
    )
    case_close = _event(EventKind.CASE_CLOSED, 9)
    assert _cell([_fix(1), case_close]) == "≥ 8h, cut off by the case close"


@pytest.mark.parametrize(
    ("length", "text"),
    [
        (timedelta(0), "0s"),
        (timedelta(milliseconds=1250), "1.25s"),
        (timedelta(microseconds=999), "0s"),
        (timedelta(seconds=59, milliseconds=999), "59.999s"),
        (timedelta(minutes=1), "1m"),
        (timedelta(hours=1, minutes=59, seconds=59), "1h 59m"),
        (timedelta(days=2, minutes=5), "2d"),
        (timedelta(days=12, hours=3), "12d 3h"),
    ],
)
def test_a_duration_reads_in_its_two_largest_units(
    length: timedelta, text: str
) -> None:
    assert view.duration_text(length) == text


def test_a_negative_duration_is_refused() -> None:
    with pytest.raises(ValueError, match="0 or more"):
        view.duration_text(-timedelta(seconds=1))


@pytest.mark.spec("SHD-07-002", "SHD-07-005")
def test_a_bound_runs_to_the_last_entrys_commit_stamp_not_the_clock() -> None:
    """#6891 AC-2: the recording's stamps are long past, so a bound to the
    wall clock would be far longer than one to the last entry."""
    at_point = point_analysis(recording_analysis(), 30)
    as_of = margin_as_of(at_point.narrative)
    assert as_of == at_point.narrative[-1].committed_at
    bounds = [
        m
        for margins in at_point.margins.values()
        for m in margins
        if m.form is MarginForm.AT_LEAST and m.close is None
    ]
    assert bounds
    for bound in bounds:
        assert bound.interval is not None
        assert bound.interval.as_of == as_of
        assert bound.length == as_of - bound.interval.start.committed_at


@pytest.mark.spec("SHD-07-007")
def test_an_earlier_point_shows_its_own_margins() -> None:
    """#6891 AC-3: at a picked line the margins are those of the entries
    up to it, which differ from the margins at the end."""
    analysis = recording_analysis()
    at_point = point_analysis(analysis, 30)
    assert at_point.margins
    assert at_point.margins != analysis.margins
    assert at_point.standing is not None
    rows = view.desiderata_rows(
        at_point.standing.participants,
        at_point.actor_names,
        at_point.margins,
    )
    by_code = {row["Events"]: row["Vendor margin"] for row in rows}
    assert by_code["V ≺ P"] == "≥ 0.54s"


@pytest.mark.spec("SHD-07-006", "SHD-07-009")
def test_no_margin_cell_judges_the_margin() -> None:
    """#6891 AC-4: a cell says how long, not whether that was good."""
    analysis = recording_analysis()
    assert analysis.standing is not None
    rows = view.desiderata_rows(
        analysis.standing.participants, analysis.actor_names, analysis.margins
    )
    cells = [str(v) for row in rows for k, v in row.items() if "margin" in k]
    assert cells
    words = ("met", "broken", "good", "bad", "better", "worse")
    for cell in cells:
        assert not any(word in cell for word in words)
        assert not any(
            badge.split()[0] in cell
            for badge in view.DESIDERATUM_BADGES.values()
        )
    assert "commit stamps" in view.MARGIN_NOTE


def test_a_vendor_with_no_margins_is_refused() -> None:
    analysis = recording_analysis()
    assert analysis.standing is not None
    with pytest.raises(ValueError, match="no margin for each desideratum"):
        view.desiderata_rows(
            analysis.standing.participants, analysis.actor_names, {}
        )


def test_a_margin_column_never_takes_another_vendors_name() -> None:
    """A vendor labelled as another's margin column keeps its own."""
    analysis = recording_analysis()
    assert analysis.standing is not None
    first, second = [p for p in analysis.standing.participants if p.desiderata]
    names = {first.participant: "Acme", second.participant: "Acme margin"}
    rows = view.desiderata_rows(
        analysis.standing.participants, names, analysis.margins
    )
    columns = list(rows[0])
    assert len(columns) == len(set(columns)) == 6
    assert "Acme margin" not in columns


def test_every_margin_cell_form_is_reachable() -> None:
    """Each form of :class:`MarginForm` has a cell no other form reads as."""
    margins = [
        desideratum_margin(events, _F_P, VENDOR, as_of=_AS_OF + timedelta(1))
        for events in ([_fix(1), _public(2)], [_fix(1)], [_public(1)], [])
    ]
    unknown = DesideratumMargin(notation="x", form=MarginForm.UNKNOWN)
    forms = {m.form for m in [*margins, unknown]}
    assert forms == set(MarginForm)
    assert len({view.margin_cell(m)[0] for m in [*margins, unknown]}) == 5


@pytest.mark.parametrize(
    ("length", "plus", "text"),
    [
        (timedelta(minutes=5), True, "+5m"),
        (timedelta(minutes=5), False, "5m"),
        (-timedelta(minutes=5), False, "−5m"),
        (timedelta(microseconds=10), True, "0s"),
        (-timedelta(microseconds=10), True, "0s"),
    ],
)
def test_a_length_reads_with_its_sign_but_zero_with_none(
    length: timedelta, plus: bool, text: str
) -> None:
    assert view.signed_text(length, plus=plus) == text


def test_a_bound_over_stamps_that_go_back_keeps_its_sign() -> None:
    """A close later in the log with an earlier stamp than the start."""
    early_close = _event(EventKind.CASE_CLOSED, 3).model_copy(
        update={"committed_at": _AS_OF}
    )
    assert _cell([_fix(1), early_close]) == (
        "≥ −1h, cut off by the case close"
    )


def test_margins_for_other_desiderata_are_refused() -> None:
    analysis = recording_analysis()
    assert analysis.standing is not None
    shuffled = {
        vendor: tuple(reversed(margins))
        for vendor, margins in analysis.margins.items()
    }
    with pytest.raises(ValueError, match="no margin for each desideratum"):
        view.desiderata_rows(
            analysis.standing.participants, analysis.actor_names, shuffled
        )


def test_the_as_of_time_needs_a_stamped_entry() -> None:
    with pytest.raises(ValueError, match="no entry of the reading"):
        margin_as_of([narrative_line()])


@pytest.mark.spec("SHD-07-010")
def test_an_exploit_public_with_no_public_awareness_flags_its_margins() -> (
    None
):
    """A ledger the protocol writes records P with X (CSB-13-001); one that
    lacks it is in error, and each margin over P says so."""
    p_x = desideratum_by_notation(r"$\evP \prec \evX$")
    missing = (
        MissingEntry(kind=JointKind.P, log_index=2, implied_by=CSEvent.X),
    )
    margin = desideratum_margin(
        [_event(CSEvent.X, 2)],
        p_x,
        VENDOR,
        as_of=_AS_OF + timedelta(hours=5),
        missing=missing,
    )
    assert view.margin_cell(margin) == (
        f"≤ −3h {view.MISSING_ENTRY_MARK}: Public Awareness"
    )
    assert view.missing_entry_text(missing[0]) == (
        "Expected entry missing: Public Awareness (implied by Exploit Public"
        " at log index 2)"
    )


@pytest.mark.spec("SHD-07-010")
def test_a_recorded_vultron_case_has_no_missing_entry() -> None:
    """The protocol records P with X, so its own ledger flags nothing."""
    analysis = recording_analysis()
    assert analysis.margins
    assert analysis.missing == ()
    for margins in analysis.margins.values():
        assert all(m.missing == () for m in margins)
        assert not any(
            view.MISSING_ENTRY_MARK in view.margin_cell(m) for m in margins
        )
