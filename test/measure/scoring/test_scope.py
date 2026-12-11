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

"""Every desideratum of a vendor's scope, scored in two parts (#6457, ADR-0234).

An incomplete case is scored through its completions (ADR-0182), in each
vendor's scope, with an end part and an embargo part (ADR-0200), on the
vendor's one-vendor walk, the twelve original desiderata included.
The hand-checked values use the baselines of ``judging_against_chance.md``
§ "Every baseline".
"""

from datetime import UTC, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    VENDOR,
    Ledger,
    exit_embargo,
    publish,
    seat_vendor,
    status,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs_invariants import CSEvent
from vultron.demo.recordings.layout import RECORDINGS_DIR
from vultron.measure.baselines import (
    CATALOG,
    CONTESTED,
    DEPLOYER_OWN_COMPLETION,
    EXTENDED,
    ONE_VENDOR_MODEL,
    ORIGINAL,
    PUBLIC_COMPLETION,
    VENDOR_OWN_COMPLETION,
    ChanceReading,
    Desideratum,
    EmbargoEnd,
    Event,
    EventKind,
    ModelName,
    Theme,
    WalkPrefix,
    baseline,
    desideratum_by_notation,
    expected_outcome,
    replay,
)
from vultron.measure.baselines.desiderata import joint_values
from vultron.measure.baselines.implication_search import count_once
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    CaseEventKind,
    EventKind as RecordKind,
    ParticipantRoles,
    read_case_event_histories,
)
from vultron.measure.ledger import LedgerSource
from vultron.measure.scoring import (
    CaseRecord,
    CaseScoreSummary,
    PartScore,
    ScopeScore,
    TermScore,
    UnscoredScope,
    WalkScore,
    exit_end,
    scope_parts,
    score_case,
    vendor_deploys,
    vendor_scope,
    walk_score,
)
from vultron.measure.scoring.model import VendorScore
from vultron.measure.sequences import case_state_sequences
from vultron.measure.standing import DesideratumStatus, desiderata_standing

_CASE = "urn:uuid:case-1"
_V1 = "https://example.org/actors/vendor-1"
_START = datetime(2026, 1, 1, tzinfo=UTC)

_E_WEIGHT = 1 - Fraction(2, 23)
_EX_OWN_WEIGHT = 1 - Fraction(2, 115)


def _event(
    index: int,
    kind: CaseEventKind,
    participant: str | None = None,
    **fields: Any,
) -> CaseEvent:
    return CaseEvent(
        kind=kind,
        participant=participant,
        semantic_type=MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT,
        log_index=index,
        committed_at=_START + timedelta(seconds=index),
        **fields,
    )


def _history(*events: CaseEvent) -> CaseEventHistory:
    return CaseEventHistory(
        case_id=_CASE,
        source=LedgerSource.COMPLETE_COPY,
        end_confirmed=True,
        events=list(events),
    )


def _start(index: int) -> CaseEvent:
    return _event(index, RecordKind.EMBARGO_START, embargo_id="urn:uuid:e")


def _exit(index: int, cause: dict[str, Any] | None = None) -> CaseEvent:
    return _event(
        index,
        RecordKind.EMBARGO_EXIT,
        embargo_id="urn:uuid:e",
        exit_cause=cause,
    )


def _vendor_done_embargo_active() -> CaseEventHistory:
    """A vendor aware, its report accepted and closed, its fix ready and
    deployed, under an active embargo; nothing is public yet."""
    return _history(
        _start(0),
        _event(1, RecordKind.REPORT_RECEIVED, _V1),
        _event(1, CSEvent.V, _V1),
        _event(2, RecordKind.REPORT_VALID, _V1),
        _event(3, RecordKind.REPORT_ACCEPTED, _V1),
        _event(4, CSEvent.F, _V1),
        _event(5, CSEvent.D, _V1),
        _event(6, RecordKind.REPORT_CLOSED, _V1),
    )


def _recording(name: str) -> CaseScoreSummary:
    path = RECORDINGS_DIR / name / "case-actor.jsonl"
    (history,) = read_case_event_histories([path]).histories.values()
    return score_case(history)


def _term(walk: WalkScore, notation_part: str) -> TermScore:
    assert isinstance(walk, WalkScore)
    (found,) = [t for t in walk.terms if notation_part in t.notation]
    return found


def _extended(vendor: VendorScore) -> ScopeScore:
    assert isinstance(vendor.scope, ScopeScore)
    return vendor.scope


# ---------------------------------------------------------------------------
# A vendor's scope covers the one-vendor desiderata once each
# ---------------------------------------------------------------------------


#: The desiderata no scope holds: the contested ones, and ``F_i ≺ P``, which
#: the twelve's ``F ≺ P`` already counts for the vendor.
_LEFT_OUT = CONTESTED | {
    desideratum_by_notation(r"$\evF_i \prec \evP$"),
    DEPLOYER_OWN_COMPLETION,
}
"""Outside a non-deploying vendor's parts; the deploying vendor's own
completion goal is in a deploying vendor's in its place."""


def test_every_one_vendor_desideratum_is_scored_once() -> None:
    """Each lands in one part, unless an equivalent one is listed before
    it: the embargo part keeps ``E ≺ P`` and ``Ex_own ≺ P``.  The twelve
    are scored on the same walk as the rest (ADR-0234).  The contested
    ``V_i ≺ F_j`` and ``F_i ≺ P``, the twelve's ``F ≺ P`` for each vendor,
    are in neither part (ADR-0200)."""
    assert DEPLOYER_OWN_COMPLETION in scope_parts(deployer=True).end
    scopes = scope_parts()
    listed = [d for part in scopes for d in part]
    assert len(set(listed)) == len(listed)
    assert [d for d in scopes.end if d in ORIGINAL] == list(ORIGINAL)
    for d in CATALOG:
        if d in _LEFT_OUT:
            assert d not in listed, d.notation
            continue
        assert d in listed or any(
            count_once((kept, d)) == (kept,) for kept in listed
        ), d.notation
    assert [d.notation for d in scopes.embargo] == [
        r"$\evE \prec \evP$",
        r"$\evExOwn \prec \evP$",
        r"$\evF_i \prec \evExOwn$",
    ]
    assert {d.theme for d in scopes.end} == set(Theme) - {Theme.EMBARGO}
    assert {d.theme for d in scopes.embargo} == {Theme.EMBARGO}


def test_a_scope_desideratum_no_one_vendor_walk_holds_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The parts are read from the shared scope list; one the one-vendor
    walk cannot score would be dropped from the score but shown on the
    page, so it is refused."""
    from vultron.measure.scoring import scope as module

    (pair,) = [d for d in EXTENDED if d.model is ModelName.TWO_VENDOR]
    misfiled = pair._replace(theme=Theme.AWARENESS)
    module.scope_parts.cache_clear()
    monkeypatch.setattr(
        module, "scope_desiderata", lambda deployer=False: (misfiled,)
    )
    try:
        with pytest.raises(ValueError, match="another model"):
            module.scope_parts()
    finally:
        module.scope_parts.cache_clear()


# ---------------------------------------------------------------------------
# AC-1: a recorded vendor's score includes its report-handling desiderata
# ---------------------------------------------------------------------------

_RCV_END = (
    (1 - Fraction(5, 192))  # Ac_i ≺ P
    + (1 - Fraction(8, 81))  # Ac_i ≺ X
    + (1 - Fraction(1, 9))  # Ac_i ≺ A
    + (1 - Fraction(1, 12))  # Va_i ≺ P
    + (1 - Fraction(1))  # Ac_i ≺ F_i: chance always meets it (ADR-0227)
)
_F_BEFORE_EX_OWN_WEIGHT = 1 - Fraction(763711169, 92624962689)
_COMPLETION = frozenset(
    {VENDOR_OWN_COMPLETION.notation, PUBLIC_COMPLETION.notation}
)


def test_a_recorded_vendors_score_includes_its_report_handling_desiderata() -> (
    None
):
    """``rcv``: the vendor accepts at log index 22, the case goes public at
    28 and the embargo ends on that threat signal at 29.

    So every report-handling desideratum is met, and ``F_i ≺ Ex_own`` is
    out of scope for good, which counts as met: an embargo that ended on a
    threat signal never ends on its own terms.
    """
    (vendor,) = _recording("rcv").vendors
    extended = _extended(vendor)
    accepted_before_public = _term(extended.end, r"\evAc_i \prec \evP")
    assert accepted_before_public.met == 1
    assert accepted_before_public.weight == 1 - Fraction(5, 192)
    fix_first = _term(extended.embargo, r"\evF_i \prec \evExOwn")
    assert fix_first.met == 1
    assert fix_first.weight == _F_BEFORE_EX_OWN_WEIGHT
    added = {d.notation for d in EXTENDED} - _COMPLETION
    handling = [t for t in extended.end.terms if t.notation in added]
    assert all(t.met == 1 for t in handling)
    assert sum((t.weight for t in handling), Fraction(0)) == _RCV_END
    # The vendor closes at 34, after its fix (26), P (28) and the embargo's
    # exit (29): every completion event came first (ADR-0229).
    completion = _term(extended.end, r"\evEx \prec \evC_i")
    assert (completion.met, completion.settled) == (1, True)


@pytest.mark.parametrize(
    "path",
    sorted(RECORDINGS_DIR.glob("*/case-actor.jsonl")),
    ids=lambda p: p.parent.name,
)
def test_every_recorded_vendor_is_scored_in_both_parts(path: Path) -> None:
    (history,) = read_case_event_histories([path]).histories.values()
    for vendor in score_case(history).vendors:
        desiderata = scope_parts(vendor_deploys(history, vendor.participant))
        extended = _extended(vendor)
        assert [t.notation for t in extended.end.terms] == [
            d.notation for d in desiderata.end
        ]
        assert [t.notation for t in extended.embargo.terms] == [
            d.notation for d in desiderata.embargo
        ]


# ---------------------------------------------------------------------------
# AC-2: each vendor's score has an end part and an embargo part
# ---------------------------------------------------------------------------


def test_a_recorded_vendors_score_has_an_end_part_and_an_embargo_part() -> (
    None
):
    """``rcv``: the embargo starts at creation and ends on a threat signal,
    so ``E`` precedes ``P``, ``X`` and ``A``, ``Ex_own`` never comes, and
    ``F_i ≺ Ex_own`` is never entered."""
    (vendor,) = _recording("rcv").vendors
    embargo = _extended(vendor).embargo
    assert _term(embargo, r"\evE \prec \evP").met == 1
    assert _term(embargo, r"\evExOwn \prec \evP").met == 0
    by_hand = _E_WEIGHT + _F_BEFORE_EX_OWN_WEIGHT
    assert embargo.expected == embargo.best == embargo.worst == by_hand
    assert vendor.embargo is not None
    assert vendor.embargo.expected == by_hand
    assert vendor.end is not None
    assert vendor.end.expected == _extended(vendor).end.expected
    assert vendor.total is not None
    assert vendor.total.expected == vendor.end.expected + by_hand


def test_no_vendor_is_scored_on_a_desideratum_left_out_of_its_scope() -> None:
    """``F_i ≺ P`` is the original twelve's ``F ≺ P``, already counted, and
    case advice does not use ``V_i ≺ F_j`` (ADR-0200, #6502)."""
    for vendor in _recording("rvv").vendors:
        extended = _extended(vendor)
        terms = extended.end.terms + extended.embargo.terms
        assert not {t.notation for t in terms} & {
            d.notation for d in _LEFT_OUT
        }


# ---------------------------------------------------------------------------
# AC-3: an incomplete history is scored through its completions
# ---------------------------------------------------------------------------


def test_an_open_embargo_is_scored_through_its_completions() -> None:
    """From an active embargo with nothing public, five steps settle
    ``Ex_own ≺ P`` — ``P``, ``X``, ``A``, an own-terms exit and another
    exit — and a revision only delays them.  So it is met with probability
    1/5; ``E ≺ P`` is already met.

    The vendor's fix is ready, so ``F_i ≺ Ex_own`` is met if the embargo
    ends on its own terms, and out of scope, which counts as met, if not.
    """
    (vendor,) = score_case(_vendor_done_embargo_active()).vendors
    embargo = _extended(vendor).embargo
    assert _term(embargo, r"\evE \prec \evP").met == 1
    assert _term(embargo, r"\evExOwn \prec \evP").met == Fraction(1, 5)
    assert _term(embargo, r"\evF_i \prec \evExOwn").met == 1
    certain = _E_WEIGHT + _F_BEFORE_EX_OWN_WEIGHT
    assert embargo.expected == certain + _EX_OWN_WEIGHT / 5
    assert embargo.best == certain + _EX_OWN_WEIGHT
    assert embargo.worst == certain


def test_a_scope_the_case_may_never_enter_counts_as_met_when_not_entered() -> (
    None
):
    """The vendor's report is closed after acceptance under an embargo
    still in force, so every report-handling desideratum is settled met,
    and so is each of the twelve whose first event has happened while its
    second has not.  The close under the active embargo breaks the
    completion goal: the embargo's exit, certain to come, follows it
    (ADR-0229), though the history has not settled it yet."""
    (vendor,) = score_case(_vendor_done_embargo_active()).vendors
    end = _extended(vendor).end
    completion = _term(end, r"\evEx \prec \evC_i")
    assert (completion.met, completion.settled) == (0, None)
    added = {d.notation for d in EXTENDED} - _COMPLETION
    handling = [t for t in end.terms if t.notation in added]
    assert handling
    assert all(t.met == 1 for t in handling)
    originals = {d.notation for d in ORIGINAL}
    settled = {
        t.notation for t in end.terms if t.notation in originals and t.met == 1
    }
    assert settled == {rf"$\ev{a} \prec \ev{b}$" for a in "VFD" for b in "PXA"}
    # The fix came before the close, so the vendor's own part is met.
    own = _term(end, VENDOR_OWN_COMPLETION.notation.strip("$"))
    assert (own.met, own.settled) == (1, True)


def test_an_open_scope_combines_its_chance_and_its_conditional_value() -> None:
    """A vendor aware, its report only received, under an active embargo:
    ``F_i ≺ Ex_own`` is in scope only if the embargo ends on its own terms,
    so its outcome is P(not entered) + P(entered) * P(met | entered)."""
    history = _history(
        _start(0),
        _event(1, RecordKind.REPORT_RECEIVED, _V1),
        _event(1, CSEvent.V, _V1),
    )
    record = CaseRecord(history, case_state_sequences(history).sequences)
    (vendor,) = score_case(history).vendors
    embargo = _extended(vendor).embargo
    (desideratum,) = [
        d
        for d in scope_parts().embargo
        if r"\evF_i \prec \evExOwn" in d.notation
    ]
    prefix = WalkPrefix(
        record.state((record.path(_V1),)),
        (frozenset({Event(EventKind.V, 1)}),),
    )
    reading = joint_values(desideratum.model, desideratum.query).reading(
        prefix
    )
    assert 0 < reading.entered < 1
    assert reading.value is not None
    assert 0 < reading.value < 1
    term = _term(embargo, r"\evF_i \prec \evExOwn")
    assert term.met == expected_outcome(reading.entered, reading.value)
    assert term.met == 1 - reading.entered + reading.entered * reading.value
    assert embargo.worst < embargo.expected < embargo.best


@pytest.mark.spec("SHD-03-025")
def test_publication_after_an_invalid_close_scores_the_report_handling_as_broken() -> (
    None
):
    """#7204 AC-2: a report received, found invalid and closed, then the vul
    public.  Every report is held to the report-handling desiderata, so the
    score counts each as not met in every end, as its status reads it."""
    history = _history(
        _event(0, RecordKind.REPORT_RECEIVED, _V1),
        _event(0, CSEvent.V, _V1),
        _event(1, RecordKind.REPORT_INVALID, _V1),
        _event(2, RecordKind.REPORT_CLOSED, _V1),
        _event(3, CSEvent.P),
    )
    (vendor,) = score_case(history).vendors
    end = _extended(vendor).end
    for notation in (
        r"\evAc_i \prec \evP",
        r"\evAc_i \prec \evX",
        r"\evAc_i \prec \evA",
        r"\evVa_i \prec \evP",
    ):
        term = _term(end, notation)
        assert (term.entered, term.met) == (1, 0), notation
    for notation in (r"\evVa_i \prec \evP", r"\evAc_i \prec \evP"):
        assert _term(end, notation).settled is False, notation


def test_a_part_whose_events_have_all_happened_has_one_score() -> None:
    """``rcv`` ends at ``VFP`` with no defensive fact: its embargo part is
    settled, and its end part is open only in the twelve's orderings of
    ``D``, ``X`` and ``A`` that have not happened, and in the defensive
    desiderata over the published facts, which have not happened either.
    The fix came first, so each fallback it puts first is met."""
    (vendor,) = _recording("rcv").vendors
    extended = _extended(vendor)
    embargo = extended.embargo
    assert embargo.best == embargo.worst == embargo.expected
    open_terms = {t.notation for t in extended.end.terms if 0 < t.met < 1}
    assert open_terms == {
        r"$\evD \prec \evX$",
        r"$\evD \prec \evA$",
        r"$\evX \prec \evA$",
        r"$(\evFpub \lor \evMpub) \prec \evX$",
        r"$(\evFpub \lor \evMpub) \prec \evA$",
        r"$\evDtpub \prec \evA$",
    }
    for fix_first in (
        r"$(\evF \lor \evM) \prec \evP$",
        r"$(\evF \lor \evM) \prec \evX$",
        r"$(\evF \lor \evM) \prec \evA$",
    ):
        assert _term(extended.end, fix_first).met == 1
    end = extended.end
    assert end.worst < end.expected < end.best


# ---------------------------------------------------------------------------
# AC-4: no vendor's sequence is combined with another's
# ---------------------------------------------------------------------------


@pytest.mark.spec("CEH-05-006")
def test_each_walk_reads_one_vendor() -> None:
    """``rvv`` has two vendors: every term of a vendor's two parts names
    that vendor alone."""
    summary = _recording("rvv")
    assert len(summary.vendors) == 2
    for vendor in summary.vendors:
        extended = _extended(vendor)
        for walk in (extended.end, extended.embargo):
            assert {t.vendors for t in walk.terms} == {(vendor.participant,)}


# ---------------------------------------------------------------------------
# The record: positions, exit causes and refusals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cause", "end"),
    [
        ({"kind": "END_TIME_REACHED"}, EmbargoEnd.OWN_TERMS),
        ({"kind": "FIX_READY"}, EmbargoEnd.OWN_TERMS),
        (
            {"kind": "FIX_DEPLOYED"},
            EmbargoEnd.OWN_TERMS,
        ),
        (
            {"kind": "THREAT_SIGNAL", "signals": ["P"]},
            EmbargoEnd.THREAT_SIGNAL,
        ),
        ({"kind": "OTHER"}, EmbargoEnd.OTHER),
        (None, EmbargoEnd.OTHER),
        ({"kind": ["FIX_READY"]}, EmbargoEnd.OTHER),
    ],
)
def test_an_embargo_exit_splits_by_its_cause(
    cause: dict[str, Any] | None, end: EmbargoEnd
) -> None:
    assert exit_end(_exit(3, cause)) is end


def test_only_an_embargo_exit_has_an_exit_cause() -> None:
    with pytest.raises(ValueError, match="not an embargo exit"):
        exit_end(_start(0))


def test_public_awareness_sits_no_later_than_a_published_exploit() -> None:
    """``pX`` forces ``P`` (CSB-17-003): ``X`` at 2 and ``P`` at 5 put
    ``P`` at 2."""
    history = _history(
        _event(1, CSEvent.V, _V1),
        _event(2, CSEvent.X),
        _event(5, CSEvent.P),
    )
    record = CaseRecord(history, case_state_sequences(history).sequences)
    assert record.position(Event(EventKind.P), ()) == 2
    assert record.position(Event(EventKind.X), ()) == 2


def test_a_vendor_made_aware_by_publication_is_aware_at_publication() -> None:
    """``vP`` forces ``V`` (CEH-05-009): recorded ``P, X, V`` is ``P, V,
    X``, so the awareness recorded at 4 sits with public awareness at 2."""
    history = _history(
        _event(2, CSEvent.P),
        _event(3, CSEvent.X),
        _event(4, CSEvent.V, _V1),
    )
    record = CaseRecord(history, case_state_sequences(history).sequences)
    assert record.position(Event(EventKind.V, 1), (_V1,)) == 2
    assert record.position(Event(EventKind.X), ()) == 3


def test_a_fix_ready_before_acceptance_is_not_scored() -> None:
    """A fix needs the report accepted, deferred or closed (CSB-18-001)."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(VENDOR, status("v-F", VENDOR, "RECEIVED", vf="VF"))
    (vendor,) = score_case(ledger.history()).vendors
    assert isinstance(vendor.scope, UnscoredScope)
    assert "no joint-model state" in vendor.scope.reason
    assert (vendor.end, vendor.embargo, vendor.total) == (None, None, None)


def _deferred_then_fixed() -> Ledger:
    """A vendor that validates and defers its report, never accepting it,
    and then makes its fix ready: the protocol allows that (CSB-18-001)."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    for rm in ("VALID", "DEFERRED"):
        ledger.add_status(VENDOR, status(f"v-{rm}", VENDOR, rm, vf="Vf"))
    ledger.add_status(VENDOR, status("v-F", VENDOR, "DEFERRED", vf="VF"))
    return ledger


def test_a_fix_after_a_deferral_with_no_acceptance_is_scored() -> None:
    """The walk's history rule gates only the step to ``F``, so a recorded
    fix the protocol allowed is walked on, and ``Ac_i ≺ F_i`` counts the
    acceptance that never came (ADR-0234)."""
    history = _deferred_then_fixed().history()
    assert not history.report_accepted(VENDOR)
    (vendor,) = score_case(history).vendors
    scope = _extended(vendor)
    assert _term(scope.end, r"\evAc_i \prec \evF_i").met == 0
    record = CaseRecord(history, case_state_sequences(history).sequences)
    assert record.path(VENDOR).accepted


def test_an_acceptance_is_kept_through_a_later_deferral_and_close() -> None:
    """The recorded path keeps a report accepted once it was, before any
    fix (ADR-0234)."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    for rm in ("VALID", "ACCEPTED", "DEFERRED", "CLOSED"):
        ledger.add_status(VENDOR, status(f"v-{rm}", VENDOR, rm, vf="Vf"))
    history = ledger.history()
    assert history.report_accepted(VENDOR)
    record = CaseRecord(history, case_state_sequences(history).sequences)
    assert record.path(VENDOR).accepted
    (vendor,) = score_case(history).vendors
    assert not isinstance(vendor.scope, UnscoredScope)


def test_a_report_never_accepted_and_with_no_fix_is_not_accepted() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    for rm in ("VALID", "DEFERRED"):
        ledger.add_status(VENDOR, status(f"v-{rm}", VENDOR, rm, vf="Vf"))
    history = ledger.history()
    assert not history.report_accepted(VENDOR)
    record = CaseRecord(history, case_state_sequences(history).sequences)
    assert not record.path(VENDOR).accepted


def test_public_awareness_ends_an_embargo_in_force_at_once() -> None:
    """Public awareness ends the embargo as a threat signal (CSB-18-002),
    so a ledger that has not yet recorded the exit is read as ended."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    publish(ledger, "Pxa")
    before = score_case(ledger.history())
    exit_embargo(ledger, cause={"kind": "THREAT_SIGNAL", "signals": ["P"]})
    after = score_case(ledger.history())
    assert before.vendors == after.vendors
    (vendor,) = before.vendors
    embargo = _extended(vendor).embargo
    assert _term(embargo, r"\evExOwn \prec \evP").met == 0


def _accepted_then_public(*rest: CaseEvent) -> CaseEventHistory:
    """An embargo in force, a vendor that accepts the report, then public
    awareness at log index 2, which ends the embargo as a threat signal."""
    return _history(
        _start(0),
        _event(1, RecordKind.REPORT_RECEIVED, _V1),
        _event(1, CSEvent.V, _V1),
        _event(1, RecordKind.REPORT_VALID, _V1),
        _event(1, RecordKind.REPORT_ACCEPTED, _V1),
        _event(2, CSEvent.P),
        *rest,
    )


@pytest.mark.parametrize(
    "cause",
    [{"kind": "END_TIME_REACHED"}, {"kind": "FIX_READY"}, {"kind": "OTHER"}],
)
def test_a_later_exit_of_an_embargo_a_threat_ended_changes_nothing(
    cause: dict[str, str],
) -> None:
    """Public awareness ended the embargo at 2 as a threat signal, so the
    ledger's own-terms exit at 3 is not an own-terms exit: ``F_i ≺
    Ex_own`` stays out of scope, met, as with no exit recorded."""
    fix = _event(4, CSEvent.F, _V1)
    with_exit = score_case(_accepted_then_public(_exit(3, cause), fix))
    without = score_case(_accepted_then_public(fix))
    assert with_exit.vendors == without.vendors
    (vendor,) = with_exit.vendors
    embargo = _extended(vendor).embargo
    assert _term(embargo, r"\evF_i \prec \evExOwn").met == 1
    record_history = _accepted_then_public(_exit(3, cause), fix)
    record = CaseRecord(
        record_history, case_state_sequences(record_history).sequences
    )
    assert record.position(Event(EventKind.EXIT_THREAT), ()) == 2
    assert record.position(Event(EventKind.EXIT_OWN_TERMS), ()) is None


@pytest.mark.parametrize("after", [(), (CSEvent.X,)])
def test_an_embargo_that_starts_after_publication_is_not_scored(
    after: tuple[()] | tuple[CSEvent],
) -> None:
    """No embargo is in force beside public awareness (CSB-18-002), even
    when a later public exploit would end it."""
    history = _history(
        _event(1, CSEvent.V, _V1),
        _event(2, CSEvent.P),
        _start(3),
        *(_event(4 + i, kind) for i, kind in enumerate(after)),
    )
    (vendor,) = score_case(history).vendors
    assert isinstance(vendor.scope, UnscoredScope)
    assert "no joint-model state" in vendor.scope.reason
    assert "log index 3" in vendor.scope.reason


def test_one_vendor_the_model_cannot_walk_leaves_the_others_scored() -> None:
    """The second vendor's fix comes before its report is accepted, so it
    has no extended score, while the first vendor keeps its own; the case
    then has no median."""
    v2 = "https://example.org/actors/vendor-2"
    history = _history(
        _start(0),
        _event(1, CSEvent.V, _V1),
        _event(2, CSEvent.V, v2),
        _event(3, CSEvent.F, v2),
    )
    summary = score_case(history)
    first, second = summary.vendors
    assert isinstance(first.scope, ScopeScore)
    assert isinstance(second.scope, UnscoredScope)
    assert summary.expected is None


def test_a_vendor_the_record_did_not_read_is_refused() -> None:
    history = _vendor_done_embargo_active()
    record = CaseRecord(history, case_state_sequences(history).sequences)
    with pytest.raises(KeyError):
        vendor_scope(record, "https://example.org/actors/nobody")
    with pytest.raises(KeyError, match="not among"):
        record.position(Event(EventKind.F, 2), (_V1,))
    with pytest.raises(KeyError, match="not among"):
        record.position(Event(EventKind.F, 0), (_V1,))
    with pytest.raises(KeyError):
        record.position(Event(EventKind.F, 1), ("https://example.org/x",))


# ---------------------------------------------------------------------------
# The score models refuse what no walk could give
# ---------------------------------------------------------------------------


def _scored(met: Fraction = Fraction(1, 2)) -> TermScore:
    return TermScore(
        notation=r"$\evE \prec \evP$",
        theme=Theme.EMBARGO,
        weight=Fraction(1, 2),
        met=met,
        entered=Fraction(1),
        settled=None,
    )


@pytest.mark.parametrize("met", [Fraction(-1), Fraction(3, 2)])
def test_a_probability_outside_zero_and_one_is_refused(met: Fraction) -> None:
    with pytest.raises(ValidationError, match=r"probability .* is not in"):
        _scored(met)


@pytest.mark.parametrize("entered", [Fraction(-1), Fraction(3, 2)])
def test_a_chance_of_entering_the_scope_outside_zero_and_one_is_refused(
    entered: Fraction,
) -> None:
    with pytest.raises(ValidationError, match=r"entering the scope .* is not"):
        TermScore(
            notation=r"$\evE \prec \evP$",
            theme=Theme.EMBARGO,
            weight=Fraction(1, 2),
            met=Fraction(1),
            entered=entered,
            settled=None,
        )


def test_an_outcome_below_the_share_never_entering_the_scope_is_refused() -> (
    None
):
    """Ends that never enter the scope count as met, so with half the ends
    outside it the outcome is at least 1/2."""
    with pytest.raises(ValidationError, match="never entered"):
        TermScore(
            notation=r"$\evE \prec \evP$",
            theme=Theme.EMBARGO,
            weight=Fraction(1, 2),
            met=Fraction(1, 4),
            entered=Fraction(1, 2),
            settled=None,
        )


@pytest.mark.parametrize(
    ("met", "entered", "value", "settled"),
    [
        (Fraction(3, 4), Fraction(1, 2), Fraction(1, 2), None),
        (Fraction(1, 2), Fraction(1, 2), Fraction(0), False),
        (Fraction(1), Fraction(0), None, None),
        (Fraction(1), Fraction(1, 2), Fraction(1), True),
        (Fraction(1, 3), Fraction(1), Fraction(1, 3), None),
    ],
)
def test_a_term_gives_back_the_reading_it_was_scored_from(
    met: Fraction,
    entered: Fraction,
    value: Fraction | None,
    settled: bool | None,
) -> None:
    term = TermScore(
        notation=r"$\evE \prec \evP$",
        theme=Theme.EMBARGO,
        weight=Fraction(1, 2),
        met=met,
        entered=entered,
        settled=settled,
    )
    assert term.reading == ChanceReading(
        value=value, entered=entered, outcome=met, settled=settled
    )


@pytest.mark.parametrize(
    ("met", "entered", "settled", "match"),
    [
        (Fraction(1, 2), Fraction(1), True, "though the record meets it"),
        (Fraction(3, 4), Fraction(1, 2), False, "though the record breaks it"),
    ],
)
def test_an_outcome_the_record_contradicts_is_refused(
    met: Fraction, entered: Fraction, settled: bool, match: str
) -> None:
    """A met ordering is met at every end, and a broken one at none."""
    with pytest.raises(ValidationError, match=match):
        TermScore(
            notation=r"$\evE \prec \evP$",
            theme=Theme.EMBARGO,
            weight=Fraction(1, 2),
            met=met,
            entered=entered,
            settled=settled,
        )


@pytest.mark.parametrize("weight", [Fraction(-1), Fraction(3, 2)])
def test_a_weight_outside_zero_and_one_is_refused(weight: Fraction) -> None:
    with pytest.raises(ValidationError, match=r"weight .* is not in"):
        TermScore(
            notation=r"$\evE \prec \evP$",
            theme=Theme.EMBARGO,
            weight=weight,
            met=Fraction(1, 2),
            entered=Fraction(1),
            settled=None,
        )


def test_a_part_score_out_of_order_is_refused() -> None:
    with pytest.raises(ValidationError, match="not between"):
        PartScore(expected=Fraction(1), best=Fraction(1, 2), worst=Fraction(0))


@pytest.mark.parametrize(
    ("met", "best", "worst", "match"),
    [
        (Fraction(1, 2), Fraction(1), Fraction(0), "more than"),
        (Fraction(1), Fraction(1, 2), Fraction(0), "less than"),
        (Fraction(1, 2), Fraction(1, 8), Fraction(0), "not between"),
    ],
)
def test_a_walk_score_no_end_could_have_is_refused(
    met: Fraction, best: Fraction, worst: Fraction, match: str
) -> None:
    with pytest.raises(ValidationError, match=match):
        WalkScore(terms=(_scored(met),), best=best, worst=worst)


# ---------------------------------------------------------------------------
# The worked examples of judging_against_chance.md
# ---------------------------------------------------------------------------


def _vendor(kind: EventKind) -> Event:
    return Event(kind, 1)


_K = EventKind
#: The vendor is aware, has validated and accepted the report, and has a
#: fix ready; nothing else has happened.
_FIX_READY = (_K.V, _K.VALIDATED, _K.ACCEPTED, _K.F)


def test_the_docs_complete_history_example_holds() -> None:
    """A history that meets all twelve scores the sum of their weights."""
    total = sum((1 - baseline(d) for d in ORIGINAL), Fraction(0))
    assert total == Fraction(3635, 432)
    assert round(float(total), 2) == 8.41


@pytest.mark.parametrize(
    ("steps", "worst", "expected", "best"),
    [
        (_FIX_READY, 4.14, 6.16, 8.41),
        ((*_FIX_READY, _K.D), 7.08, 7.80, 8.41),
    ],
)
def test_the_docs_worked_example_holds(
    steps: tuple[EventKind, ...], worst: float, expected: float, best: float
) -> None:
    """Pins the figures of the example "A case in which the vendor has a fix
    ready", the twelve scored on the one-vendor walk."""
    prefix = replay(ONE_VENDOR_MODEL, [_vendor(k) for k in steps])
    result = walk_score(prefix, ORIGINAL, ("VENDOR",))
    assert all(t.vendors == ("VENDOR",) for t in result.terms)
    assert round(float(result.worst), 2) == worst
    assert round(float(result.expected), 2) == expected
    assert round(float(result.best), 2) == best


def test_a_walk_score_of_no_desiderata_is_refused() -> None:
    """With no desideratum there is no term to score, so the walk score is
    refused rather than read as zero."""
    prefix = replay(ONE_VENDOR_MODEL, [_vendor(k) for k in _FIX_READY])
    with pytest.raises(ValueError, match="at least one desideratum"):
        walk_score(prefix, (), ("VENDOR",))


# ---------------------------------------------------------------------------
# A tie in a recorded history is one ledger entry (CEH-10-003)
# ---------------------------------------------------------------------------


def _fix_and_public(
    fix: int, public: int, gap: timedelta = timedelta(minutes=1)
) -> CaseEventHistory:
    """A vendor aware and accepted at log index 1, its fix ready at *fix*
    and the case public at *public*; the later entry commits *gap* after
    the earlier one, and one entry holding both commits once."""
    first = _START + timedelta(hours=1)

    def at(index: int, kind: CaseEventKind, who: str | None) -> CaseEvent:
        later = index > min(fix, public)
        return _event(index, kind, who).model_copy(
            update={"committed_at": first + (gap if later else timedelta())}
        )

    return _history(
        _event(1, RecordKind.REPORT_RECEIVED, _V1),
        _event(1, CSEvent.V, _V1),
        _event(1, RecordKind.REPORT_VALID, _V1),
        _event(1, RecordKind.REPORT_ACCEPTED, _V1),
        *sorted(
            (at(fix, CSEvent.F, _V1), at(public, CSEvent.P, None)),
            key=lambda e: e.log_index,
        ),
    )


@pytest.mark.spec("CEH-10-003")
@pytest.mark.parametrize(
    ("fix", "public", "gap", "met"),
    [
        pytest.param(2, 3, timedelta(minutes=1), 1, id="fix-entry-first"),
        pytest.param(3, 2, timedelta(minutes=1), 0, id="public-entry-first"),
        pytest.param(3, 2, timedelta(0), 0, id="same-instant-two-entries"),
        pytest.param(2, 2, timedelta(0), 1, id="one-entry"),
    ],
)
def test_events_of_separate_entries_are_ordered_by_log_index(
    fix: int, public: int, gap: timedelta, met: int
) -> None:
    """``F ≺ P`` reads ``¬(P ≺ F)``: a fix ready in the entry after public
    awareness breaks it however close their times, and only one entry
    holding both is a tie, which meets it.  No time window widens a tie."""
    history = _fix_and_public(fix, public, gap)
    record = CaseRecord(history, case_state_sequences(history).sequences)
    assert record.position(Event(EventKind.F, 1), (_V1,)) == fix
    assert record.position(Event(EventKind.P), ()) == public
    (vendor,) = score_case(history).vendors
    assert _term(_extended(vendor).end, r"$\evF \prec \evP$").met == met


# ---------------------------------------------------------------------------
# The vendor's completion goal: who learned before whom, and whether it deploys
# ---------------------------------------------------------------------------


def _public_first(roles: tuple[str, ...] = ("VENDOR",)) -> CaseEventHistory:
    """The public learns at 1; the vendor records its awareness at 3 and
    fixes at 4.  The public awareness forces the vendor's, so the history
    places it at 1, tied with the public's (CEH-05-009)."""
    history = _history(
        _event(1, CSEvent.P),
        _event(3, RecordKind.REPORT_RECEIVED, _V1),
        _event(3, CSEvent.V, _V1),
        _event(4, RecordKind.REPORT_ACCEPTED, _V1),
        _event(4, CSEvent.F, _V1),
    )
    return history.model_copy(
        update={
            "participant_roles": [
                ParticipantRoles(participant=_V1, log_index=0, roles=roles)
            ]
        }
    )


@pytest.mark.spec("CEH-10-006")
def test_a_public_that_learned_first_leaves_the_case_completion_goal() -> None:
    """The case's part of the completion goal no longer applies; the
    vendor's own part is still scored."""
    (vendor,) = score_case(_public_first()).vendors
    end = _extended(vendor).end
    public = _term(end, r"\evP, \evEx \prec \evC_i")
    assert (public.entered, public.settled) == (0, None)
    (status,) = [
        s.status
        for s in desiderata_standing(_extended(vendor), deployer=False)
        if s.notation == PUBLIC_COMPLETION.notation
    ]
    assert status is DesideratumStatus.NO_LONGER_APPLIES
    own = _term(end, VENDOR_OWN_COMPLETION.notation.strip("$"))
    assert own.settled is True


def test_a_vendor_that_learned_first_is_scored_on_the_case_completion_goal() -> (
    None
):
    history = _history(
        _event(1, RecordKind.REPORT_RECEIVED, _V1),
        _event(1, CSEvent.V, _V1),
        _event(2, CSEvent.P),
    )
    (vendor,) = score_case(history).vendors
    public = _term(_extended(vendor).end, r"\evP, \evEx \prec \evC_i")
    assert public.entered == 1


@pytest.mark.spec("CEH-12-004")
@pytest.mark.parametrize(
    ("roles", "own"),
    [
        (("VENDOR",), VENDOR_OWN_COMPLETION),
        (("DEPLOYER", "VENDOR"), DEPLOYER_OWN_COMPLETION),
    ],
    ids=["vendor", "vendor-and-deployer"],
)
def test_a_vendor_that_also_deploys_is_scored_on_its_deployment(
    roles: tuple[str, ...], own: Desideratum
) -> None:
    history = _public_first(roles)
    record = CaseRecord(history, case_state_sequences(history).sequences)
    assert record.path(_V1).deployer is (own is DEPLOYER_OWN_COMPLETION)
    (vendor,) = score_case(history).vendors
    notations = {t.notation for t in _extended(vendor).end.terms}
    assert own.notation in notations
    assert PUBLIC_COMPLETION.notation in notations
