"""A case reading's standing record (#6366).

The bridge turns a reading's ledger into the rows the measure layer reads,
so the shadow's standing is the one ``case_standing`` reads from the file
itself; a reading with no entry has no standing, only its reader's report.

The standing at an earlier point is the same computation over a prefix of
the reading: it equals the standing of a reading that holds only those
entries, read from a file cut after them (#6671).

Each narrative line's hindsight mark grades its step goal by goal against
the options open at the entries before it, worked out only for a line whose
entry changes a state (#6672, ADR-0235).

Spec: CRD-01-003, CRD-02-005 (strict xfail, #6563).
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Never

import pytest

import vultron.measure.history.narrative as narrative_module
import vultron.measure.standing.read as standing_read
import vultron.shadow.analysis as analysis_module
from test.support.case_reader import (
    FAKE_CASE,
    FakeCaseReader,
    fake_case_records,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_reading import (
    CaseReading,
    UnobservableFact,
    UntranslatedFact,
    UntranslatedReason as Reason,
)
from vultron.core.states.cs_invariants import CSEvent
from vultron.demo.recordings.layout import RECORDINGS_DIR
from vultron.measure.advice import HindsightMark
from vultron.measure.advice.hindsight import (
    CONSENT_ONLY,
    GRADED,
    NO_ADVICE,
    NO_KNOWN_PUBLISHER,
    NO_STATE_CHANGE,
    PointBefore,
    Verdict,
)
from vultron.measure.baselines import EventKind
from vultron.measure.history import CaseEventHistory, case_narrative
from vultron.measure.history.reached import ReachedState
from vultron.measure.ledger import CaseLedger, read_case_ledgers
from vultron.measure.standing import (
    DesideratumStatus,
    PECOption,
    StandingGap,
    StandingRecord,
    case_point,
    case_standing,
)
from vultron.shadow.analysis import (
    analyse,
    analyse_prefix,
    analysis_goals,
    count_through,
    ledger_point_before,
    point_analysis,
    reading_ledger,
    reading_prefix,
)
from vultron.shadow.hindsight import narrative_marks
from vultron.shadow.readers import VultronCaseReader

_RECORDING = RECORDINGS_DIR / "rcvv-embargo" / "case-actor.jsonl"


@pytest.mark.spec("CRD-01-003")
def test_the_standing_is_the_one_the_file_itself_yields() -> None:
    reading = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    (from_file,) = read_case_ledgers([_RECORDING]).cases.values()
    assert analyse(reading).standing == case_standing(from_file)


def test_the_bridged_ledger_is_one_complete_copy_in_log_index_order() -> None:
    reading = FakeCaseReader({FAKE_CASE: fake_case_records()}).read_case(
        FAKE_CASE
    )
    ledger = reading_ledger(reading)
    assert ledger is not None
    assert ledger.case_id == FAKE_CASE
    assert not ledger.merged
    assert [row.log_index for row in ledger.rows] == [
        entry.log_index for entry in reading.ledger
    ]


def test_the_analysis_names_actors_by_their_payload_names() -> None:
    analysis = analyse(
        VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    )
    assert "Vendor" in analysis.actor_names.values()


def test_the_narrative_is_the_one_the_bridged_ledger_reads() -> None:
    """#6670 AC-1: a line per entry of the reading, from its own ledger."""
    reading = FakeCaseReader({FAKE_CASE: fake_case_records()}).read_case(
        FAKE_CASE
    )
    ledger = reading_ledger(reading)
    assert ledger is not None
    narrative = analyse(reading).narrative
    assert narrative == case_narrative(ledger)
    assert [line.log_index for line in narrative] == [
        entry.log_index for entry in reading.ledger
    ]


def test_the_standing_and_the_narrative_share_one_walk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One walk, so an entry the walk cannot read is reported once."""
    walks: list[object] = []
    real = analysis_module.derive_case_steps

    def counted(
        ledger: CaseLedger,
    ) -> tuple[CaseEventHistory, list[ReachedState]]:
        walks.append(ledger)
        return real(ledger)

    def refused(_ledger: CaseLedger) -> Never:
        raise AssertionError("the standing walked the ledger again")

    monkeypatch.setattr(analysis_module, "derive_case_steps", counted)
    monkeypatch.setattr(standing_read, "derive_case", refused)
    monkeypatch.setattr(narrative_module, "derive_case_steps", refused)
    reading = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    analysis = analyse(reading)
    assert len(walks) == 1
    assert analysis.standing is not None
    assert analysis.narrative


def test_a_reading_with_no_entry_has_no_standing_but_keeps_its_report() -> (
    None
):
    fact = UntranslatedFact(
        source_record="rec-1", fact="kind = mood", reason=Reason.UNKNOWN_VALUE
    )
    reading = CaseReading(ledger=(), citations=(), untranslated=(fact,))
    analysis = analyse(reading)
    assert reading_ledger(reading) is None
    assert analysis.standing is None
    assert analysis.narrative == ()
    assert analysis.reading.untranslated == (fact,)


def _recorded_with(*unobservable: UnobservableFact) -> CaseReading:
    """The recorded case, read from a source that declares *unobservable*."""
    recorded = VultronCaseReader(root=RECORDINGS_DIR).read_case(
        str(_RECORDING)
    )
    return CaseReading(
        ledger=recorded.ledger,
        citations=recorded.citations,
        unobservable=unobservable,
    )


_NO_FIX = UnobservableFact(
    fact="Fix ready (F), fix deployed (D)",
    why="The source has no such field.",
    events=frozenset({CSEvent.F, CSEvent.D}),
)


@pytest.mark.spec("CRD-02-005")
def test_a_desideratum_over_an_unobservable_event_is_not_scored() -> None:
    """A recorded case whose reader declares Fix Deployed unobservable: its
    ``D ≺ P`` reads unknown, never met or broken."""
    reading = _recorded_with(
        UnobservableFact(
            fact="Fix Deployed (D)",
            why="The source has no such field.",
            events=frozenset({CSEvent.D}),
        )
    )
    standing = analyse(reading).standing
    assert standing is not None
    over_d = [
        d
        for p in standing.participants
        for d in p.desiderata
        if EventKind.D in (*d.before, d.after)
    ]
    assert over_d
    assert all(
        d.status not in (DesideratumStatus.MET, DesideratumStatus.BROKEN)
        for d in over_d
    )


@pytest.mark.spec("CRD-02-005")
def test_no_desideratum_about_the_fix_is_broken_when_fix_readiness_is_unseen() -> (
    None
):
    standing = analyse(_recorded_with(_NO_FIX)).standing
    assert standing is not None
    for p in standing.participants:
        for d in p.desiderata:
            fix = {EventKind.F, EventKind.D} & {*d.before, d.after}
            unknown = d.status is DesideratumStatus.UNKNOWN
            assert unknown == bool(fix), d.notation


def test_a_fact_that_names_no_event_leaves_the_standing_as_it_was() -> None:
    plain = analyse(_recorded_with()).standing
    log_only = UnobservableFact(fact="The activity log", why="Not exposed.")
    assert analyse(_recorded_with(log_only)).standing == plain


@pytest.mark.spec("CRD-02-005")
def test_an_option_that_rests_on_an_unobservable_event_has_a_reason_not_a_number() -> (
    None
):
    plain = analyse(_recorded_with()).standing
    unseen = analyse(_recorded_with(_NO_FIX)).standing
    assert plain is not None
    assert unseen is not None
    pairs = list(zip(plain.options, unseen.options, strict=True))
    newly = [
        u for p, u in pairs if p.changes is not None and u.changes is None
    ]
    assert newly
    for option in newly:
        assert option.unscored is not None
        assert "cannot observe" in option.unscored


def _cut_reading(tmp_path: Path, count: int) -> CaseReading:
    """The recorded case read from a copy of its file cut after *count*
    entries: a reading that holds only those entries."""
    lines = _RECORDING.read_text().splitlines()[:count]
    (tmp_path / "cut.jsonl").write_text("\n".join(lines) + "\n")
    return VultronCaseReader(root=tmp_path).read_case("cut.jsonl")


@pytest.mark.parametrize("count", [1, 4, 20, 45])
def test_the_standing_at_a_prefix_is_that_of_a_reading_of_only_it(
    tmp_path: Path, count: int
) -> None:
    """#6671 AC-2: the case just after its *count*-th entry, read from the
    whole reading, is the case a reading of only those entries gives."""
    whole = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    assert count < len(whole.ledger)
    cut = analyse(_cut_reading(tmp_path, count))
    at_prefix = analyse_prefix(whole, count)
    assert at_prefix.standing is not None
    assert at_prefix.standing == cut.standing
    assert at_prefix.narrative == cut.narrative
    assert at_prefix.standing != analyse(whole).standing


def test_the_whole_prefix_is_the_whole_reading() -> None:
    whole = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    assert analyse_prefix(whole, len(whole.ledger)) == analyse(whole)


def test_the_point_before_an_entry_is_the_point_of_its_entries_alone(
    tmp_path: Path,
) -> None:
    """The options and the joint point open at a prefix are those of a
    reading of a file cut after it."""
    whole = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    cut = reading_ledger(_cut_reading(tmp_path, 4))
    assert cut is not None
    assert ledger_point_before(whole.ledger[:4]) == PointBefore.of(
        case_point(cut)
    )


@pytest.mark.spec("SHD-10-001")
def test_the_goals_at_a_point_are_judged_from_its_entries_only(
    tmp_path: Path,
) -> None:
    """The goal-by-goal advice at a picked point is the advice of a reading
    of only the entries up to it, and differs from the whole case's."""
    whole = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    at_point = analysis_goals(
        point_analysis(analyse(whole), whole.ledger[19].log_index)
    )
    cut = analysis_goals(analyse(_cut_reading(tmp_path, 20)))
    assert at_point is not None
    assert cut is not None
    assert at_point.judgments == cut.judgments
    assert at_point.judgments
    assert at_point != analysis_goals(analyse(whole))


def test_with_no_standing_or_a_gap_no_goal_is_judged() -> None:
    assert (
        analysis_goals(analyse(CaseReading(ledger=(), citations=()))) is None
    )
    analysis = analyse(
        VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    )
    assert analysis.standing is not None
    gapped = analysis.model_copy(
        update={
            "standing": StandingRecord(
                case_id=analysis.standing.case_id,
                end_confirmed=False,
                gap=StandingGap(missing_log_indices=[1]),
            )
        }
    )
    assert analysis_goals(gapped) is None


def test_before_the_first_entry_there_is_no_point() -> None:
    whole = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    assert analyse_prefix(whole, 0).standing is None
    assert ledger_point_before(whole.ledger[:0]) is None


def test_a_prefix_keeps_what_its_entries_carry_and_the_reader_report() -> None:
    """Each kept entry keeps its citation and inferences; the untranslated
    facts and the unobservable declaration stay whole (CRD-02-005)."""
    reading = FakeCaseReader({FAKE_CASE: fake_case_records()}).read_case(
        FAKE_CASE
    )
    prefix = reading_prefix(reading, 2)
    kept = {entry.id_ for entry in reading.ledger[:2]}
    assert prefix.ledger == reading.ledger[:2]
    assert {c.entry_id for c in prefix.citations} == kept
    assert prefix.inferences == tuple(
        i for i in reading.inferences if i.entry_id in kept
    )
    assert len(prefix.inferences) < len(reading.inferences)
    assert prefix.untranslated == reading.untranslated
    assert prefix.unobservable == reading.unobservable
    assert prefix.unobservable_events == reading.unobservable_events


@pytest.mark.spec("CRD-02-005")
def test_an_unobservable_event_reads_as_unknown_at_every_point() -> None:
    whole = _recorded_with(_NO_FIX)
    for count in (20, len(whole.ledger) // 2):
        standing = analyse_prefix(whole, count).standing
        assert standing is not None
        over_fix = [
            d
            for p in standing.participants
            for d in p.desiderata
            if {CSEvent.F, CSEvent.D} & {*d.before, d.after}
        ]
        assert over_fix, f"no desideratum over F or D after {count} entries"
        assert all(d.status is DesideratumStatus.UNKNOWN for d in over_fix)


def test_a_prefix_before_a_hole_has_a_standing_and_one_past_it_has_none(
    tmp_path: Path,
) -> None:
    rows = _RECORDING.read_text().splitlines()
    (tmp_path / "holed.jsonl").write_text(
        "\n".join(rows[:2] + rows[3:]) + "\n"
    )
    holed = VultronCaseReader(root=tmp_path).read_case("holed.jsonl")
    before = analyse_prefix(holed, 2).standing
    past = analyse_prefix(holed, 3).standing
    assert before is not None
    assert before.gap is None
    assert past is not None
    assert past.gap is not None
    assert past.gap.missing_log_indices == [2]
    whole = analyse(holed).standing
    assert whole is not None
    assert whole.gap is not None


@pytest.mark.parametrize("count", [-1, 99])
def test_a_prefix_longer_than_the_reading_or_negative_is_refused(
    count: int,
) -> None:
    reading = FakeCaseReader({FAKE_CASE: fake_case_records()}).read_case(
        FAKE_CASE
    )
    with pytest.raises(ValueError, match=f"cannot hold {count}"):
        reading_prefix(reading, count)


def test_the_prefix_through_an_entry_ends_with_it() -> None:
    whole = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    third = whole.ledger[2].log_index
    assert count_through(whole, third) == 3
    assert (
        reading_prefix(whole, count_through(whole, third)).ledger[-1]
        == (whole.ledger[2])
    )
    with pytest.raises(ValueError, match="no ledger entry at 9999"):
        count_through(whole, 9999)


def test_a_point_reads_its_prefix_and_keeps_the_whole_readings_names() -> None:
    """The dashboard's point: the prefix's standing, with the names the
    whole reading gives its actors, which its first entries do not."""
    whole = analyse(
        VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    )
    log_index = whole.reading.ledger[3].log_index
    prefix = analyse_prefix(whole.reading, 4)
    assert prefix.actor_names != whole.actor_names
    at_point = point_analysis(whole, log_index)
    assert at_point.standing == prefix.standing
    assert at_point.narrative == prefix.narrative
    assert at_point.actor_names == whole.actor_names
    with pytest.raises(ValueError, match="no ledger entry at 9999"):
        point_analysis(whole, 9999)


# -- hindsight marks (#6672) ----------------------------------------------

_RV = RECORDINGS_DIR / "rv" / "case-actor.jsonl"


def _rv() -> CaseReading:
    return VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RV))


@pytest.mark.spec("SHD-09-002")
def test_each_line_is_graded_by_the_point_before_its_entry() -> None:
    """#6672 AC-1: one mark per narrative line, each read from the options
    open at the ledger prefix before its entry, asked only where the entry
    changes a state."""
    reading = _rv()
    asked: list[int] = []

    def point_of(
        entries: Sequence[CaseLedgerEntry], unobservable: frozenset[CSEvent]
    ) -> PointBefore | None:
        assert entries == reading.ledger[: len(entries)]
        assert unobservable == reading.unobservable_events
        asked.append(len(entries))
        return ledger_point_before(entries, unobservable)

    marks = narrative_marks(reading, point_of)
    narrative = analyse(reading).narrative
    assert [m.log_index for m in marks] == [n.log_index for n in narrative]
    changed = [i for i, line in enumerate(narrative) if line.changes]
    # The case's publication is chance whatever is open, so it asks none.
    unasked_changes = [i for i in changed if i not in asked]
    assert asked == [i for i in changed if i not in unasked_changes]
    assert [marks[i].note for i in unasked_changes] == [NO_KNOWN_PUBLISHER]
    assert marks[0].note == NO_ADVICE
    assert all(
        (marks[i].mark, marks[i].note)
        in {
            (HindsightMark.NEUTRAL, NO_STATE_CHANGE),
            (HindsightMark.NOT_GRADED, CONSENT_ONLY),
        }
        for i in range(len(marks))
        if i not in changed
    )
    assert marks == narrative_marks(reading)


def test_the_case_made_public_before_its_embargo_ended_is_chance() -> None:
    """The user's rulings for #6672: P means the public is aware, not that
    anyone published.  This case goes public while its embargo is still in
    force, and its publisher states no "how", so the ledger cannot tell a
    publication from a leak and its line is chance; only after an embargo
    that ended on its own terms, or by a publisher's own deliberate
    statement (``test/measure/advice/test_hindsight_publication.py``), is
    the vul becoming public graded as a publication."""
    reading = _rv()
    narrative = analyse(reading).narrative
    marks = narrative_marks(reading)
    (public,) = [
        mark
        for line, mark in zip(narrative, marks, strict=True)
        if any(c.machine == "PXA" for c in line.changes)
    ]
    assert (public.mark, public.note) == (
        HindsightMark.CHANCE,
        NO_KNOWN_PUBLISHER,
    )


@pytest.mark.spec("SHD-09-016")
def test_every_line_of_a_recorded_case_has_a_mark_with_its_reason() -> None:
    """#6888 AC-1, AC-2, #6677 AC-3: a note is neutral; a participant's
    own answer to an open embargo Invite is graded against the options open
    before it; and the first entry that changes a state, with no advice
    before it, is not graded, with its reason."""
    reading = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    narrative = analyse(reading).narrative
    marks = narrative_marks(reading)
    by_type: dict[str | None, set[tuple[HindsightMark, str | None]]] = {}
    for line, mark in zip(narrative, marks, strict=True):
        by_type.setdefault(line.semantic_type, set()).add(
            (mark.mark, mark.note)
        )
    assert by_type["add_note_to_case"] == {
        (HindsightMark.NEUTRAL, NO_STATE_CHANGE)
    }
    answers = by_type["accept_invite_to_embargo_on_case"]
    assert answers
    assert {mark for mark, _ in answers} <= GRADED
    assert all(
        isinstance(mark.option, PECOption)
        for line, mark in zip(narrative, marks, strict=True)
        if line.semantic_type == "accept_invite_to_embargo_on_case"
    )
    first_change = next(
        mark
        for line, mark in zip(narrative, marks, strict=True)
        if line.changes
    )
    assert (first_change.mark, first_change.note) == (
        HindsightMark.NOT_GRADED,
        NO_ADVICE,
    )


def test_a_reading_with_no_entry_has_no_marks() -> None:
    reading = CaseReading(ledger=(), citations=())
    assert narrative_marks(reading) == ()


@pytest.mark.spec("SHD-09-024")
def test_every_graded_line_of_a_recorded_case_is_beaten_or_not_beaten() -> (
    None
):
    """ADR-0235: a line whose step took an open option is beaten or not
    beaten by the options open before it, and both verdicts occur in a
    recorded case; a chance, not-graded or neutral line keeps its mark
    and note and gets no such grade."""
    reading = VultronCaseReader(root=RECORDINGS_DIR).read_case(str(_RECORDING))
    marks = narrative_marks(reading)
    graded = [m for m in marks if m.mark in GRADED]
    assert all(m.goals is not None for m in graded)
    assert all(m.goals is None for m in marks if m.mark not in GRADED)
    assert {m.goals.verdict for m in graded if m.goals} == set(Verdict)
    assert {m.mark for m in graded} == GRADED
