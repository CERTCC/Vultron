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

"""The standing record of a case ledger (ADR-0190, level 1).

The committed recordings are read whole and cut short: whole, every one ends
with the embargo exited and every report closed; cut short, the case still
stands mid-way, with an embargo revision open and options left to make.
"""

import json
from collections.abc import Iterator
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    DEPLOYER,
    EMBARGO_2,
    INVITEE,
    VENDOR,
    Ledger,
    embargo,
    participant,
    seat_vendor,
    status,
    two_vendors_ledger,
)
from test.measure.scoring._support import scope_after
from vultron.core.states.cs import CS, CS_pxa
from vultron.core.states.cs_invariants import (
    CSEvent,
    cs_dimensions,
    cs_transition_event,
    next_cs_states,
    replay_cs_history,
)
from vultron.core.states.em import EM, EM_Trigger
from vultron.core.states.rm import RM, is_valid_rm_transition
from vultron.demo.recordings.layout import RECORDINGS_DIR, recording_path
from vultron.measure.baselines import (
    EXTENDED,
    ORIGINAL,
    PUBLIC_COMPLETION,
    Availability,
    ChanceReading,
    Event,
    EventKind,
    expected_outcome,
    scope_desiderata,
)
from vultron.measure.history import (
    derive_case,
    holds_deployer_role,
    read_case_event_histories,
)
from vultron.measure.history.snapshot import snapshot_records
from vultron.measure.ledger import (
    CaseLedger,
    Dimension,
    actor_uri,
    dimension_state,
    first_present,
    read_case_ledgers,
)
from vultron.measure.preferences import (
    CasePathCounts,
    DurationUndefined,
    EmbargoDuration,
    PathPreferences,
    path_preferences,
)
from vultron.measure.scoring import (
    ScopeScore,
    TermScore,
    UnscoredScope,
    score_case,
)
from vultron.measure.sequences import (
    UnprojectableParticipant,
    UnprojectableReason,
)
from vultron.measure.standing import (
    CaseStanding,
    DesideratumStatus,
    ParticipantStanding,
    StandingGap,
    StandingRecord,
    case_standing,
    desiderata_standing,
    desideratum_status,
)
from vultron.measure.standing.desiderata import DesideratumStanding

_SCENARIOS = sorted(
    p.parent.name for p in RECORDINGS_DIR.glob("*/case-actor.jsonl")
)


_CASE = CaseStanding(
    em=EM.NONE,
    pxa=CS_pxa.pxa,
    mitigation=Availability.NONE,
    detection=Availability.NONE,
)

#: The extended part of a vendor read from a bare case-state history, which
#: no joint walk reads.
_NOT_WALKED = UnscoredScope(reason="the test walks no joint model")


#: The notations of the twelve original desiderata.
_ORIGINAL_NOTATIONS = frozenset(d.notation for d in ORIGINAL)
_COMPLETION = PUBLIC_COMPLETION.notation


def _originals(
    standings: tuple[DesideratumStanding, ...],
) -> list[DesideratumStanding]:
    """The twelve original desiderata among *standings*, in order."""
    return [s for s in standings if s.notation in _ORIGINAL_NOTATIONS]


#: The statuses that nothing left can change.
_SETTLED = frozenset(
    {
        DesideratumStatus.MET,
        DesideratumStatus.BROKEN,
        DesideratumStatus.NO_LONGER_APPLIES,
    }
)


def _status_from_score(term: TermScore) -> DesideratumStatus:
    """The status SHD-03-006 gives a term, read from what its record has
    settled, its expected outcome and its chance of entering the scope.

    A scope never entered counts as met in the outcome, so the outcome is
    ``1 - entered`` exactly when no end that enters the scope meets it.
    """
    if term.settled is not None:
        return (
            DesideratumStatus.MET if term.settled else DesideratumStatus.BROKEN
        )
    if term.entered == 0:
        return DesideratumStatus.NO_LONGER_APPLIES
    if term.met == 1 - term.entered:
        return DesideratumStatus.BROKEN
    return DesideratumStatus.IN_PLAY


def _scored(steps: list[Event]) -> ScopeScore:
    """The vendor's scope scored on its one-vendor walk after *steps*."""
    return scope_after(steps, VENDOR)


def _walked(history: str) -> ScopeScore:
    """A vendor's scope scored on its one-vendor walk after the case-state
    *history*, the vendor validating and accepting its report as soon as it
    is aware, so that its fix can be ready."""
    steps: list[Event] = []
    for kind in history:
        event = EventKind(kind)
        steps.append(Event(event, 1) if kind in "VFD" else Event(event))
        if kind == "V":
            steps += [
                Event(EventKind.VALIDATED, 1),
                Event(EventKind.ACCEPTED, 1),
            ]
    return _scored(steps)


def _sequence(history: str) -> tuple[CSEvent, ...]:
    return tuple(CSEvent(e) for e in history)


def _actor(name: str) -> str:
    return f"http://{name}:7999/api/v2/actors/{name}"


def _ledger(path: Path) -> CaseLedger:
    (ledger,) = read_case_ledgers([path]).cases.values()
    return ledger


def _cut(scenario: str, entries: int, tmp_path: Path) -> CaseLedger:
    """The recording of *scenario* with only its first *entries* entries."""
    lines = recording_path(scenario).read_text(encoding="utf-8").splitlines()
    path = tmp_path / f"{scenario}-{entries}.jsonl"
    path.write_text("\n".join(lines[:entries]) + "\n", encoding="utf-8")
    return _ledger(path)


def _rows(scenario: str) -> Iterator[dict[str, Any]]:
    text = recording_path(scenario).read_text(encoding="utf-8")
    yield from map(json.loads, text.splitlines())


def _last_stated(
    scenario: str,
) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    """What the recording's snapshots last state, read without the history.

    Returns each participant's last stated RM, VF and D, and the last EM
    and PXA a case status states.
    """
    participants: dict[str, dict[str, str]] = {}
    case: dict[str, str] = {}
    for row in _rows(scenario):
        records = snapshot_records(row["payloadSnapshot"])
        statuses = [
            (p.actor, s) for p in records.participants for s in p.statuses
        ] + [
            (actor_uri(first_present(s, "attributedTo")), s)
            for s in records.loose_statuses
        ]
        for actor, stated in statuses:
            assert actor is not None, "every recorded status names its actor"
            last = participants.setdefault(actor, {})
            for dim in (Dimension.RM, Dimension.VF, Dimension.D):
                value = dimension_state([stated], dim)
                if value is not None:
                    last[dim.value] = value
        for stated in records.case_statuses:
            for dim in (Dimension.EM, Dimension.PXA):
                value = dimension_state([stated], dim)
                if value is not None:
                    case[dim.value] = value
    return participants, case


@pytest.mark.parametrize("scenario", _SCENARIOS)
def test_a_recording_stands_in_the_states_its_last_snapshots_state(
    scenario: str,
) -> None:
    """AC-1: each participant's RM, the case's EM and every vendor's CS."""
    record = case_standing(_ledger(recording_path(scenario)))
    participants, case = _last_stated(scenario)

    assert record.gap is None
    assert record.end_confirmed
    assert record.case is not None
    assert record.case.em == case["em"] == EM.EXITED
    assert record.case.pxa.name == case["pxa"]
    assert {p.participant for p in record.participants} == set(participants)
    for standing in record.participants:
        stated = participants[standing.participant]
        assert standing.rm == stated["rm"], standing.participant
        if standing.case_state is not None:
            vf, d, pxa = cs_dimensions(standing.case_state)
            assert vf == stated.get("vf", "vf"), standing.participant
            assert d == stated.get("d", "d"), standing.participant
            assert pxa is record.case.pxa


def test_a_refused_invitee_stands_closed_though_it_never_joined() -> None:
    record = case_standing(_ledger(recording_path("rcv-reject")))
    invitee = record.for_participant(_actor("actor1"))
    assert invitee is not None
    assert (invitee.rm, invitee.joined) == (RM.CLOSED, False)
    assert invitee.rm_options == ()
    assert invitee.sequence is None
    assert invitee.unscored is not None
    assert invitee.unscored.reason is UnprojectableReason.NO_CASE_STATE_EVENTS


@pytest.mark.parametrize("scenario", _SCENARIOS)
def test_every_vendor_is_scored_as_vultron_measure_scores_it(
    scenario: str,
) -> None:
    """AC-2: the scores are ``score_case``'s, the statuses read from them."""
    record = case_standing(_ledger(recording_path(scenario)))
    (history,) = read_case_event_histories(
        [recording_path(scenario)]
    ).histories.values()
    summary = score_case(history)
    scored = [p for p in record.participants if p.sequence is not None]
    assert sorted(p.participant for p in scored) == sorted(
        v.participant for v in summary.vendors
    )
    # rcv-reject's only vendor refuses its invitation, so it has no sequence.
    assert bool(scored) == (scenario != "rcv-reject")
    for standing in scored:
        expected = summary.for_participant(standing.participant)
        assert expected is not None
        assert standing.sequence == expected.sequence
        assert standing.scope == expected.scope
        if not isinstance(standing.scope, ScopeScore):
            continue
        end = standing.scope.end
        statuses = {s.notation: s.status for s in standing.desiderata}
        met = sum(
            (
                t.weight
                for t in end.terms
                if statuses[t.notation] is DesideratumStatus.MET
            ),
            Fraction(0),
        )
        reachable = sum(
            (
                t.weight
                for t in end.terms
                if statuses[t.notation] is not DesideratumStatus.BROKEN
            ),
            Fraction(0),
        )
        assert met <= end.worst
        assert end.best <= reachable


def test_a_complete_history_settles_every_desideratum() -> None:
    """``VFDPXA`` meets all twelve, and the report-handling desiderata of a
    vendor that accepts its report at once; ``F_i ≺ Ex_own`` is met too,
    as the fix came before any embargo exit.  The vendor's own completion
    goal is met, its fix already ready; the case's completion goal waits
    for the embargo's exit, which may still follow a close, so it is still
    in play."""
    statuses = desiderata_standing(_walked("VFDPXA"), deployer=False)
    assert {s.status for s in _originals(statuses)} == {DesideratumStatus.MET}
    by_notation = {s.notation: s.status for s in statuses}
    completion = by_notation.pop(_COMPLETION)
    assert completion is DesideratumStatus.IN_PLAY
    assert set(by_notation.values()) <= _SETTLED
    assert by_notation[r"$\evF_i \prec \evExOwn$"] is DesideratumStatus.MET


def test_an_empty_history_leaves_every_desideratum_in_play() -> None:
    statuses = _originals(desiderata_standing(_walked(""), deployer=False))
    assert {s.status for s in statuses} == {DesideratumStatus.IN_PLAY}
    assert [(s.before, s.after) for s in statuses][:2] == [
        ((EventKind.D,), EventKind.P),
        ((EventKind.F,), EventKind.P),
    ]


@pytest.mark.spec("CRD-02-005")
def test_a_desideratum_over_an_unobservable_event_is_unknown() -> None:
    """``VFDPXA`` meets or breaks every desideratum; with D unobservable,
    each that orders D is unknown and the rest keep their status."""
    scope = _walked("VFDPXA")
    seen = desiderata_standing(scope, deployer=False)
    unseen = desiderata_standing(scope, frozenset({CSEvent.D}), deployer=False)
    for before, after in zip(seen, unseen, strict=True):
        if EventKind.D in (*after.before, after.after):
            assert after.status is DesideratumStatus.UNKNOWN
        else:
            assert after == before


def test_no_unobservable_event_leaves_every_status_as_the_score_reads() -> (
    None
):
    scope = _walked("VP")
    assert desiderata_standing(
        scope, frozenset(), deployer=False
    ) == desiderata_standing(scope, deployer=False)


@pytest.mark.parametrize("scenario", _SCENARIOS)
def test_each_vendor_stands_on_every_desideratum_its_scope_holds(
    scenario: str,
) -> None:
    """#6669 AC-1: a vendor's desiderata are its scope's, in catalog order,
    and each reads as its case-score term does, the twelve included."""
    record = case_standing(_ledger(recording_path(scenario)))
    for standing in record.participants:
        if standing.sequence is None:
            continue
        deployer = holds_deployer_role(standing.roles)
        assert [s.notation for s in standing.desiderata] == [
            d.notation for d in scope_desiderata(deployer)
        ]
        assert isinstance(standing.scope, ScopeScore)
        terms = {
            t.notation: t
            for t in (
                *standing.scope.end.terms,
                *standing.scope.embargo.terms,
            )
        }
        for s in standing.desiderata:
            if s.status is DesideratumStatus.UNKNOWN:
                continue
            assert s.status is _status_from_score(terms[s.notation]), (
                s.notation
            )


def test_a_finished_case_settles_its_report_handling_desiderata() -> None:
    """rv ends with the vendor's fix ready and the vul public, so the walk
    has nothing left to decide about the report."""
    record = case_standing(_ledger(recording_path("rv")))
    (vendor,) = [p for p in record.participants if p.sequence is not None]
    # The defensive facts may still come, so only the extended ones settle.
    added = frozenset(d.notation for d in EXTENDED)
    extended = [s for s in vendor.desiderata if s.notation in added]
    assert extended
    assert {s.status for s in extended} <= _SETTLED


def test_an_unwalked_vendor_leaves_every_desideratum_unscored() -> None:
    """The twelve take chance from the walk too (ADR-0234), so no
    desideratum keeps a status the walk did not read."""
    statuses = desiderata_standing(_NOT_WALKED, deployer=False)
    assert {s.status for s in statuses} == {DesideratumStatus.UNSCORED}


@pytest.mark.spec("CRD-02-005")
def test_an_extended_desideratum_over_an_unobservable_event_is_unknown() -> (
    None
):
    """``F_i ≺ Ex_own`` and ``Ac_i ≺ F_i`` order Fix Ready, so with it
    unobservable neither has a status; ``Va_i ≺ P`` orders P alone."""
    record = case_standing(_ledger(recording_path("rv")))
    (vendor,) = [p for p in record.participants if p.sequence is not None]
    assert isinstance(vendor.scope, ScopeScore)
    statuses = {
        s.notation: s.status
        for s in desiderata_standing(
            vendor.scope, frozenset({CSEvent.F}), deployer=False
        )
    }
    assert statuses[r"$\evF_i \prec \evExOwn$"] is DesideratumStatus.UNKNOWN
    assert statuses[r"$\evAc_i \prec \evF_i$"] is DesideratumStatus.UNKNOWN
    assert statuses[r"$\evVa_i \prec \evP$"] is not DesideratumStatus.UNKNOWN


@pytest.mark.spec("CRD-02-005")
def test_an_unobservable_event_reads_unknown_even_with_no_walk() -> None:
    """Unknown says what the source cannot see, which holds whether or not
    a walk reads the vendor, so it wins over unscored."""
    statuses = {
        s.notation: s.status
        for s in desiderata_standing(
            _NOT_WALKED, frozenset({CSEvent.F}), deployer=False
        )
    }
    assert statuses[r"$\evF_i \prec \evExOwn$"] is DesideratumStatus.UNKNOWN
    assert statuses[r"$\evAc_i \prec \evF_i$"] is DesideratumStatus.UNKNOWN
    assert statuses[r"$\evVa_i \prec \evP$"] is DesideratumStatus.UNSCORED


def test_a_score_with_a_part_missing_is_refused() -> None:
    """A vendor score with no report-handling terms was not scored from the
    scope's list, so its standing cannot be read from it."""
    record = case_standing(_ledger(recording_path("rv")))
    (vendor,) = [p for p in record.participants if p.sequence is not None]
    assert isinstance(vendor.scope, ScopeScore)
    partial = ScopeScore(
        end=vendor.scope.embargo, embargo=vendor.scope.embargo
    )
    with pytest.raises(ValueError, match="has no term for"):
        desiderata_standing(partial, deployer=False)


def test_publication_before_the_fix_breaks_what_it_precedes() -> None:
    by_order = {
        ("".join(s.before) + s.after): s.status
        for s in desiderata_standing(_walked("VP"), deployer=False)
    }
    assert by_order["VP"] is DesideratumStatus.MET
    assert by_order["FP"] is DesideratumStatus.BROKEN
    assert by_order["DP"] is DesideratumStatus.BROKEN
    assert by_order["XA"] is DesideratumStatus.IN_PLAY


@pytest.mark.spec("SHD-03-005")
def test_the_status_has_exactly_the_six_states_of_adr_0235() -> None:
    assert [s.value for s in DesideratumStatus] == [
        "met",
        "broken",
        "in play",
        "no longer applies",
        "unknown",
        "unscored",
    ]


@pytest.mark.spec("SHD-03-006")
@pytest.mark.parametrize(
    ("settled", "value", "entered", "status"),
    [
        (True, Fraction(1), Fraction(1), DesideratumStatus.MET),
        (True, Fraction(1), Fraction(1, 3), DesideratumStatus.MET),
        (True, None, Fraction(0), DesideratumStatus.MET),
        (False, Fraction(0), Fraction(1), DesideratumStatus.BROKEN),
        (False, Fraction(0), Fraction(1, 3), DesideratumStatus.BROKEN),
        (False, None, Fraction(0), DesideratumStatus.BROKEN),
        (None, Fraction(0), Fraction(1), DesideratumStatus.BROKEN),
        (None, Fraction(0), Fraction(1, 3), DesideratumStatus.BROKEN),
        (None, Fraction(1, 2), Fraction(1), DesideratumStatus.IN_PLAY),
        (None, Fraction(1, 2), Fraction(1, 3), DesideratumStatus.IN_PLAY),
        (None, Fraction(1), Fraction(1, 3), DesideratumStatus.IN_PLAY),
        (None, Fraction(1), Fraction(1), DesideratumStatus.IN_PLAY),
        (None, None, Fraction(0), DesideratumStatus.NO_LONGER_APPLIES),
    ],
    ids=[
        "history-meets-it",
        "history-meets-it-some-ends-never-enter",
        "history-meets-it-no-end-enters",
        "history-breaks-it",
        "history-breaks-it-some-ends-never-enter",
        "history-breaks-it-no-end-enters",
        "every-end-enters-and-fails",
        "no-end-meets-some-never-enter",
        "some-meet-some-fail",
        "some-meet-some-fail-some-never-enter",
        "meet-or-never-enter",
        "every-end-meets-but-history-has-not",
        "no-end-enters",
    ],
)
def test_a_desideratums_state_is_read_from_its_history_then_its_ends(
    settled: bool | None,
    value: Fraction | None,
    entered: Fraction,
    status: DesideratumStatus,
) -> None:
    """SHD-03-006: an ordering the history has decided is met or broken
    whatever the scope of the futures left, since an event cannot be
    undone.  Otherwise the reachable ends decide it: none entering the
    scope is no longer applies, none meeting it is broken, and the rest,
    the mixed "meet or never enter" case among them, is in play."""
    reading = ChanceReading(
        value=value,
        entered=entered,
        outcome=expected_outcome(entered, value),
        settled=settled,
    )
    assert desideratum_status(reading) is status


#: The report-handling desiderata every report is held to, valid or not
#: (SHD-03-025).
_REPORT_HANDLING = (
    r"$\evAc_i \prec \evP$",
    r"$\evAc_i \prec \evX$",
    r"$\evAc_i \prec \evA$",
    r"$\evVa_i \prec \evP$",
)

_INVALID_CLOSED = [
    Event(EventKind.V, 1),
    Event(EventKind.INVALIDATED, 1),
    Event(EventKind.CLOSED, 1),
]


@pytest.mark.spec("SHD-03-025")
def test_a_report_closed_as_invalid_breaks_its_report_handling_desiderata() -> (
    None
):
    """A report invalidated and closed is never validated or accepted, and
    every end of the walk makes the vul public, so each report-handling
    desideratum is broken and scores nothing: every report is held to them
    (maintainer, 2026-12-09, #7204).  ``F_i ≺ Ex_own`` is broken too: an
    embargo could still exit on its own terms, and no fix will be ready."""
    scope = _scored(_INVALID_CLOSED)
    statuses = {
        s.notation: s.status
        for s in desiderata_standing(scope, deployer=False)
    }
    terms = {t.notation: t for t in (*scope.end.terms, *scope.embargo.terms)}
    for notation in _REPORT_HANDLING:
        assert statuses[notation] is DesideratumStatus.BROKEN
        assert (terms[notation].entered, terms[notation].met) == (1, 0)
    held = terms[r"$\evF_i \prec \evExOwn$"]
    assert 0 < held.entered < 1
    assert statuses[r"$\evF_i \prec \evExOwn$"] is DesideratumStatus.BROKEN


@pytest.mark.spec("SHD-03-006")
@pytest.mark.spec("SHD-03-025")
def test_publication_after_an_invalid_close_breaks_what_it_came_before() -> (
    None
):
    """Once the vul is public, no event that had to come before public
    awareness can still come first, so ``Va_i ≺ P`` and ``Ac_i ≺ P`` are
    settled as broken, and with no Valid scope the score loses them too
    (#7204).  ``F_i ≺ Ex_own`` no longer applies, as no embargo can start
    once public, and its score still counts that scope never entered as
    met (ADR-0182)."""
    scope = _scored([*_INVALID_CLOSED, Event(EventKind.P)])
    statuses = {
        s.notation: s.status
        for s in desiderata_standing(scope, deployer=False)
    }
    terms = {t.notation: t for t in (*scope.end.terms, *scope.embargo.terms)}
    for notation in (r"$\evVa_i \prec \evP$", r"$\evAc_i \prec \evP$"):
        assert statuses[notation] is DesideratumStatus.BROKEN
        assert terms[notation].settled is False
        assert (terms[notation].entered, terms[notation].met) == (1, 0)
    for notation in (r"$\evAc_i \prec \evX$", r"$\evAc_i \prec \evA$"):
        assert statuses[notation] is DesideratumStatus.BROKEN
        assert terms[notation].met == 0
    exit_first = r"$\evF_i \prec \evExOwn$"
    assert statuses[exit_first] is DesideratumStatus.NO_LONGER_APPLIES
    assert (terms[exit_first].entered, terms[exit_first].met) == (0, 1)


@pytest.mark.spec("SHD-03-006")
def test_a_fix_ready_before_any_embargo_meets_its_exit_desideratum() -> None:
    """With the fix ready, ``F_i ≺ Ex_own`` is met: the fix came first, and
    no later event can undo it, though most futures never see an embargo
    exit on its own terms."""
    scope = _scored(
        [
            Event(EventKind.V, 1),
            Event(EventKind.VALIDATED, 1),
            Event(EventKind.ACCEPTED, 1),
            Event(EventKind.F, 1),
        ]
    )
    statuses = {
        s.notation: s.status
        for s in desiderata_standing(scope, deployer=False)
    }
    (held,) = (
        t
        for t in scope.embargo.terms
        if t.notation == r"$\evF_i \prec \evExOwn$"
    )
    assert held.met == 1
    assert 0 < held.entered < 1
    assert statuses[held.notation] is DesideratumStatus.MET
    assert statuses[r"$\evAc_i \prec \evF_i$"] is DesideratumStatus.MET


@pytest.mark.spec("SHD-03-006")
@pytest.mark.spec("SHD-03-025")
def test_publication_before_validation_breaks_the_acceptance_desiderata() -> (
    None
):
    """P before the vendor validates breaks ``Ac_i ≺ P`` and ``Va_i ≺ P``,
    and the score loses each in full, as every report is held to them
    (#7204).  ``Ac_i ≺ X`` and ``Ac_i ≺ A`` are still in play."""
    scope = _scored([Event(EventKind.V, 1), Event(EventKind.P)])
    statuses = {
        s.notation: s.status
        for s in desiderata_standing(scope, deployer=False)
    }
    terms = {t.notation: t for t in (*scope.end.terms, *scope.embargo.terms)}
    for notation in (r"$\evAc_i \prec \evP$", r"$\evVa_i \prec \evP$"):
        assert statuses[notation] is DesideratumStatus.BROKEN
        assert (terms[notation].entered, terms[notation].met) == (1, 0)
    for notation in (r"$\evAc_i \prec \evX$", r"$\evAc_i \prec \evA$"):
        assert statuses[notation] is DesideratumStatus.IN_PLAY
        assert 0 < terms[notation].met < 1


def _assert_report_handling_agrees(
    scope: ScopeScore, statuses: dict[str, DesideratumStatus]
) -> set[DesideratumStatus]:
    """Each report-handling desideratum is held for certain (its scope is
    entered), and its status reads as its case-score term: met scores in
    full, broken scores nothing, in play scores in between.  Returns the
    statuses seen."""
    terms = {t.notation: t for t in scope.end.terms}
    seen: set[DesideratumStatus] = set()
    for notation in _REPORT_HANDLING:
        term, status = terms[notation], statuses[notation]
        assert term.entered == 1, notation
        assert status is _status_from_score(term), notation
        if status is DesideratumStatus.MET:
            assert term.met == 1, notation
        elif status is DesideratumStatus.BROKEN:
            assert term.met == 0, notation
        else:
            assert status is DesideratumStatus.IN_PLAY, notation
            assert 0 < term.met < 1, notation
        seen.add(status)
    return seen


@pytest.mark.spec("SHD-03-025")
@pytest.mark.parametrize("scenario", _SCENARIOS)
def test_the_report_handling_status_and_score_agree_on_every_recording(
    scenario: str,
) -> None:
    """#7204 AC-4: over each committed recording, the status and the case
    score agree on every report-handling desideratum of every scored
    vendor.  rcv-reject's only vendor refuses its invitation, so it scores
    no vendor; every other recording scores at least one."""
    record = case_standing(_ledger(recording_path(scenario)))
    scored = [
        p for p in record.participants if isinstance(p.scope, ScopeScore)
    ]
    assert bool(scored) == (scenario != "rcv-reject")
    for standing in scored:
        assert isinstance(standing.scope, ScopeScore)
        statuses = {s.notation: s.status for s in standing.desiderata}
        _assert_report_handling_agrees(standing.scope, statuses)


@pytest.mark.spec("SHD-03-025")
def test_the_report_handling_status_and_score_agree_off_the_valid_path() -> (
    None
):
    """Every committed recording reaches Valid, so these histories cover the
    broken and in-play readings the recordings never reach: an invalid
    close, an invalid close then publication, and publication before
    validation."""
    seen: set[DesideratumStatus] = set()
    for steps in (
        _INVALID_CLOSED,
        [*_INVALID_CLOSED, Event(EventKind.P)],
        [Event(EventKind.V, 1), Event(EventKind.P)],
    ):
        scope = _scored(steps)
        statuses = {
            s.notation: s.status
            for s in desiderata_standing(scope, deployer=False)
        }
        seen |= _assert_report_handling_agrees(scope, statuses)
    assert seen == {DesideratumStatus.BROKEN, DesideratumStatus.IN_PLAY}


def test_a_vendors_options_are_the_state_machines_from_its_states(
    tmp_path: Path,
) -> None:
    """AC-3: rcv-embargo cut before the vendor's fix is ready."""
    record = case_standing(_cut("rcv-embargo", 32, tmp_path))
    assert not record.end_confirmed
    vendor = record.for_participant(_actor("actor1"))
    assert vendor is not None
    assert vendor.rm is RM.ACCEPTED
    assert vendor.case_state is CS.Vfdpxa
    assert [m.destination for m in vendor.rm_options] == [
        dest for dest in RM if is_valid_rm_transition(RM.ACCEPTED, dest)
    ]
    assert {m.destination for m in vendor.cs_options} == set(
        next_cs_states(CS.Vfdpxa)
    )
    assert [m.event for m in vendor.cs_options] == [
        cs_transition_event(CS.Vfdpxa, dest)
        for dest in (CS.VFdpxa, CS.VfdPxa, CS.VfdpXa, CS.VfdpxA)
    ]
    assert vendor.case_state_prefix == (CSEvent.V,)
    for option in vendor.cs_options:
        assert replay_cs_history(option.extend(vendor.case_state_prefix))


def test_a_case_cut_mid_revision_stands_in_revise(tmp_path: Path) -> None:
    """rcv-embargo proposes a second embargo at 23 and activates it at 33."""
    record = case_standing(_cut("rcv-embargo", 30, tmp_path))
    assert record.case is not None
    assert record.case == CaseStanding(
        em=EM.REVISE,
        pxa=record.case.pxa,
        mitigation=Availability.NONE,
        detection=Availability.NONE,
    )
    owner = record.for_participant(_actor("actor2"))
    assert owner is not None
    assert {m.trigger for m in owner.em_options} == set(EM_Trigger)
    vendor = record.for_participant(_actor("actor1"))
    assert vendor is not None
    assert {m.trigger for m in vendor.em_options} == {EM_Trigger.PROPOSE}
    after = case_standing(_cut("rcv-embargo", 34, tmp_path))
    assert after.case is not None
    assert after.case.em is EM.ACTIVE


def test_a_finished_case_allows_no_option() -> None:
    record = case_standing(_ledger(recording_path("rv")))
    assert all(p.em_options == () for p in record.participants)
    assert all(p.rm_options == () for p in record.participants)


def test_a_hand_built_case_stands_as_its_entries_state() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add(
        "invite_to_embargo_on_case", "Invite", VENDOR, embargo(EMBARGO_2)
    )
    record = case_standing(ledger.case_ledger())
    assert record.case is not None
    assert record.case.em is EM.REVISE
    vendor = record.for_participant(VENDOR)
    assert vendor is not None
    assert (vendor.rm, vendor.case_state) == (RM.RECEIVED, CS.Vfdpxa)
    assert [m.event for m in vendor.cs_options] == [
        CSEvent.P,
        CSEvent.X,
        CSEvent.A,
    ]
    # The vendor is aware before anything public: V before P, X and A is
    # met.  The embargo is active before anything public, so E ≺ P is too.
    assert {
        "".join(s.before) + s.after
        for s in vendor.desiderata
        if s.status is DesideratumStatus.MET
    } == {"VP", "VX", "VA", "EP"}
    assert {
        s.status
        for s in vendor.desiderata
        if s.before not in ((EventKind.V,), (EventKind.EMBARGO_START,))
    } == {DesideratumStatus.IN_PLAY}


def test_a_fix_after_a_deferral_with_no_acceptance_is_scored() -> None:
    """A vendor that defers, never accepts, then makes its fix ready
    stands where the walk can go on: only the step to ``F`` needs an
    acceptance (ADR-0234), so its options are scored."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    for rm in ("VALID", "DEFERRED"):
        ledger.add_status(VENDOR, status(f"v-{rm}", VENDOR, rm, vf="Vf"))
    ledger.add_status(VENDOR, status("v-F", VENDOR, "DEFERRED", vf="VF"))
    record = case_standing(ledger.case_ledger())
    vendor_options = {
        m.option.name: m
        for m in record.options
        if m.option.participant == VENDOR
    }
    for name in ("rm.close", "rm.accept", "cs.fix_is_deployed"):
        assert vendor_options[name].unscored is None
        assert vendor_options[name].changes is not None


def test_a_case_the_walk_cannot_place_scores_no_option() -> None:
    """A fix ready at RM Received is no state of the walk, so every option
    says why instead of a number, as the vendor's score does
    (``test/measure/scoring/test_scope.py``)."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(VENDOR, status("v-F", VENDOR, "RECEIVED", vf="VF"))
    record = case_standing(ledger.case_ledger())
    moves = [
        m for m in record.options if m.option.source != m.option.destination
    ]
    assert moves
    for scored in moves:
        assert scored.changes is None
        assert scored.unscored is not None
        assert "no joint-model state" in scored.unscored


@pytest.mark.spec("CEH-02-006")
def test_a_ledger_with_a_hole_names_the_gap_and_scores_nothing(
    tmp_path: Path,
) -> None:
    """AC-4: a recording with entries 10 and 11 missing."""
    lines = recording_path("rv").read_text(encoding="utf-8").splitlines()
    path = tmp_path / "holed.jsonl"
    path.write_text(
        "\n".join(lines[:10] + lines[12:]) + "\n", encoding="utf-8"
    )
    record = case_standing(_ledger(path))
    assert record.gap is not None
    assert record.gap.missing_log_indices == [10, 11]
    assert record.case is None
    assert record.participants == []
    assert record.path_preferences is None


def test_a_broken_register_names_the_gap(tmp_path: Path) -> None:
    """EMBARGO_2 terminated beside EMBARGO in force has no EM state."""
    ledger = Ledger()
    ledger.genesis([])
    ledger.add(
        "announce_vulnerability_case",
        "Announce",
        "urn:cm",
        {
            "id": "urn:uuid:case-1",
            "type": "VulnerabilityCase",
            "embargoRegister": [
                {**embargo(EMBARGO_2), "status": "TERMINATED"}
            ],
        },
    )
    record = case_standing(ledger.case_ledger())
    assert record.gap is not None
    assert record.gap.register_problem is not None
    assert "invariants" in record.gap.register_problem
    assert record.case is None


def test_a_gap_names_a_hole() -> None:
    with pytest.raises(ValidationError, match="at least one hole"):
        StandingGap()


def test_a_record_holds_a_reading_or_its_gap() -> None:
    gap = StandingGap(missing_log_indices=[3])
    case = CaseStanding(
        em=EM.NONE,
        pxa=CS_pxa.pxa,
        mitigation=Availability.NONE,
        detection=Availability.NONE,
    )
    with pytest.raises(ValidationError, match="holds no reading"):
        StandingRecord(case_id="c", end_confirmed=False, gap=gap, case=case)
    with pytest.raises(ValidationError, match="holds the case's standing"):
        StandingRecord(case_id="c", end_confirmed=False)
    counts = PathPreferences(
        case_id="c",
        case=CasePathCounts(
            duration=EmbargoDuration(undefined=DurationUndefined.NO_EMBARGO)
        ),
    )
    with pytest.raises(ValidationError, match="holds no reading"):
        StandingRecord(
            case_id="c", end_confirmed=False, gap=gap, path_preferences=counts
        )
    with pytest.raises(ValidationError, match="its path preferences"):
        StandingRecord(case_id="c", end_confirmed=False, case=case)
    assert (
        StandingRecord(
            case_id="c",
            end_confirmed=False,
            case=case,
            path_preferences=counts,
        ).path_preferences
        == counts
    )


def test_a_participant_is_scored_or_says_why_not() -> None:
    with pytest.raises(ValidationError, match="either a sequence"):
        ParticipantStanding(participant=VENDOR, rm=RM.START, case=_CASE)


@pytest.mark.spec("CSB-17-005")
@pytest.mark.parametrize("history", ["FV", "VV", "VD"])
def test_a_standing_refuses_a_sequence_that_is_not_a_prefix(
    history: str,
) -> None:
    """The sequence is checked when the standing is built, not when its
    case state is first read."""
    with pytest.raises(
        ValidationError, match="not a valid case-state history"
    ):
        ParticipantStanding(
            participant=VENDOR,
            rm=RM.RECEIVED,
            case=_CASE,
            sequence=tuple(CSEvent(e) for e in history),
            scope=_NOT_WALKED,
        )


def test_a_scored_vendor_has_its_scope_score_and_no_one_else_does() -> None:
    reason = UnprojectableParticipant(
        participant=VENDOR,
        reason=UnprojectableReason.NO_CASE_STATE_EVENTS,
        detail="none",
    )
    with pytest.raises(ValidationError, match="scope is scored with"):
        ParticipantStanding(
            participant=VENDOR,
            rm=RM.RECEIVED,
            case=_CASE,
            sequence=_sequence("V"),
        )
    with pytest.raises(ValidationError, match="scope is scored with"):
        ParticipantStanding(
            participant=VENDOR,
            rm=RM.START,
            case=_CASE,
            unscored=reason,
            scope=_NOT_WALKED,
        )
    unwalked = ParticipantStanding(
        participant=VENDOR,
        rm=RM.RECEIVED,
        case=_CASE,
        sequence=_sequence("V"),
        scope=_NOT_WALKED,
    )
    assert DesideratumStatus.UNSCORED in {
        s.status for s in unwalked.desiderata
    }


def test_a_record_serializes_as_json() -> None:
    record = case_standing(_ledger(recording_path("rv")))
    data = json.loads(record.model_dump_json())
    vendor = next(
        p for p in data["participants"] if p["case_state"] is not None
    )
    assert vendor["case_state"] == "VFdPxa"
    assert len(vendor["desiderata"]) == len(scope_desiderata())
    assert data["case"]["pxa"] == "Pxa"
    assert data["path_preferences"]["case"]["duration"]["ratio"] is not None


def test_a_record_shows_the_path_preferences_of_every_participant() -> None:
    """ADR-0182: the counts sit beside the desiderata, for every
    participant the record holds, a reporter included."""
    ledger = _ledger(recording_path("rcv-embargo"))
    record = case_standing(ledger)
    (history,) = read_case_event_histories(
        [recording_path("rcv-embargo")]
    ).histories.values()
    assert record.path_preferences == path_preferences(history)
    assert record.path_preferences is not None
    counted = {p.participant for p in record.path_preferences.participants}
    assert {p.participant for p in record.participants} == counted


def _write(path: Path, entries: list[dict[str, Any]]) -> Path:
    path.write_text(
        "".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8"
    )
    return path


def test_copies_that_disagree_name_the_gap(tmp_path: Path) -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    other = json.loads(json.dumps(ledger.entries))
    other[1]["entryHash"] = "another-hash"
    read = read_case_ledgers(
        [
            _write(tmp_path / "a.jsonl", ledger.entries),
            _write(tmp_path / "b.jsonl", other),
        ]
    )
    (case_ledger,) = read.cases.values()
    record = case_standing(case_ledger)
    assert record.gap is not None
    assert record.gap.conflicting_log_indices == [1]
    assert record.participants == []


def test_an_unplaceable_row_names_the_gap(tmp_path: Path) -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    rows = json.loads(json.dumps(ledger.entries))
    del rows[1]["logIndex"]
    record = case_standing(_ledger(_write(tmp_path / "a.jsonl", rows)))
    assert record.gap is not None
    assert len(record.gap.unusable_rows) == 1


def test_an_unreadable_entry_names_the_gap() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.add("not_a_semantic_type", "Note", VENDOR)
    record = case_standing(ledger.case_ledger())
    assert record.gap is not None
    (unreadable,) = record.gap.unreadable_entries
    assert unreadable.log_index == 1
    assert record.case is None


def test_an_unscored_participant_keeps_the_projections_reason() -> None:
    """A Deployer without the Vendor role has no case-state model state."""
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.seat(
        participant(
            DEPLOYER,
            [
                status(
                    "dep-r", DEPLOYER, "ACCEPTED", d="D", roles=("DEPLOYER",)
                )
            ],
            roles=("DEPLOYER",),
        )
    )
    record = case_standing(ledger.case_ledger())
    deployer = record.for_participant(DEPLOYER)
    assert deployer is not None
    assert deployer.unscored is not None
    assert deployer.unscored.reason is UnprojectableReason.NO_VENDOR_AWARENESS
    assert deployer.cs_options == ()
    assert deployer.case_state is None


def test_a_participant_with_no_event_is_unscored_for_that_reason() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.seat(participant(INVITEE, [], roles=("VENDOR",), joined=False))
    record = case_standing(ledger.case_ledger())
    invitee = record.for_participant(INVITEE)
    assert invitee is not None
    assert invitee.unscored is not None
    assert invitee.unscored.reason is UnprojectableReason.NO_CASE_STATE_EVENTS
    assert "no event" in invitee.unscored.detail
    assert [m.destination for m in invitee.rm_options] == [RM.RECEIVED]


def test_the_reason_given_must_be_the_participants_own() -> None:
    reason = UnprojectableParticipant(
        participant=INVITEE,
        reason=UnprojectableReason.NO_CASE_STATE_EVENTS,
        detail="none",
    )
    with pytest.raises(ValidationError, match="not"):
        ParticipantStanding(
            participant=VENDOR, rm=RM.START, case=_CASE, unscored=reason
        )


def test_every_option_names_the_participant_whose_state_it_moves(
    tmp_path: Path,
) -> None:
    """AC-3 (#6368): every option is labelled with its participant."""
    record = case_standing(_cut("rcv-embargo", 32, tmp_path))
    for standing in record.participants:
        options = (
            *standing.rm_options,
            *standing.cs_options,
            *standing.em_options,
        )
        assert options
        for option in options:
            assert option.participant == standing.participant
    assert any(p.cs_options for p in record.participants)


def test_after_a_handoff_only_the_new_owner_may_end_the_embargo(
    tmp_path: Path,
) -> None:
    """rccv-handoff hands ownership from actor2 to actor3 at entries 23-25."""
    record = case_standing(_cut("rccv-handoff", 26, tmp_path))
    assert record.case is not None
    assert record.case.em is EM.ACTIVE
    old = record.for_participant(_actor("actor2"))
    new = record.for_participant(_actor("actor3"))
    assert old is not None
    assert "CASE_OWNER" not in old.roles
    assert new is not None
    assert "CASE_OWNER" in new.roles
    assert EM_Trigger.TERMINATE in {m.trigger for m in new.em_options}
    assert {m.trigger for m in old.em_options} == {EM_Trigger.PROPOSE}


def test_every_participant_stands_in_the_cases_own_state() -> None:
    with pytest.raises(ValidationError, match="another case state"):
        StandingRecord(
            case_id="c",
            end_confirmed=False,
            case=_CASE,
            participants=[
                ParticipantStanding(
                    participant=VENDOR,
                    rm=RM.START,
                    case=CaseStanding(
                        em=EM.ACTIVE,
                        pxa=CS_pxa.pxa,
                        mitigation=Availability.NONE,
                        detection=Availability.NONE,
                    ),
                    unscored=UnprojectableParticipant(
                        participant=VENDOR,
                        reason=UnprojectableReason.NO_CASE_STATE_EVENTS,
                        detail="none",
                    ),
                )
            ],
        )


def test_a_standing_read_from_a_walk_already_taken_is_the_same() -> None:
    """A caller that has walked the ledger hands the walk in (#6670)."""
    ledger = two_vendors_ledger().case_ledger()
    assert case_standing(ledger, derived=derive_case(ledger)) == case_standing(
        ledger
    )


def test_a_standing_names_each_first_event_of_a_shared_second() -> None:
    """The completion goal orders each completion event before the one
    close, so its standing lists them all as ``before``."""
    from vultron.measure.standing.desiderata import _standing

    standing = _standing(PUBLIC_COMPLETION, DesideratumStatus.IN_PLAY)
    assert standing.before == (EventKind.P, EventKind.EXIT)
    assert standing.after is EventKind.CLOSED


def test_a_standing_refuses_orderings_with_different_second_events() -> None:
    from vultron.measure.baselines import Ordering, OrderingQuery
    from vultron.measure.standing.desiderata import _standing

    two = PUBLIC_COMPLETION._replace(
        query=OrderingQuery(
            (
                Ordering(Event(EventKind.F, 1), Event(EventKind.P)),
                Ordering(Event(EventKind.D, 1), Event(EventKind.X)),
            )
        )
    )
    with pytest.raises(ValueError, match="different events"):
        _standing(two, DesideratumStatus.IN_PLAY)
