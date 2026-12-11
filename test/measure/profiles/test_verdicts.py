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
"""Each verdict of a lower bound, an upper bound and an ordering (CEH-11-003,
CEH-11-004, ADR-0239)."""

from datetime import timedelta

import pytest

from test.measure.profiles._cases import (
    OTHER_VENDOR,
    PROGRAM,
    REPORTER,
    VENDOR,
    accepted,
    at,
    attacks,
    aware,
    case_closed,
    embargo_exit,
    event,
    fix,
    history,
    public,
    report_closed,
)
from vultron.core.models.embargo_termination import TerminationCauseKind
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines import EventKind
from vultron.measure.history import (
    CaseEvent,
    CaseEventKind,
    EventKind as RecordKind,
    ParticipantRoles,
)
from vultron.measure.profiles import (
    EntryVerdict,
    LimitCheck,
    Profile,
    UnrecordedEvent,
    Verdict,
    evaluate_profile,
    limit_verdict,
)
from vultron.measure.standing import DesideratumMargin, MarginForm


def _verdict(
    key: str,
    *events: CaseEvent,
    as_of: float = 50,
    unobservable: frozenset = frozenset(),
) -> EntryVerdict:
    return evaluate_profile(
        PROGRAM,
        history(*events),
        VENDOR,
        as_of=at(as_of),
        unobservable=unobservable,
    ).verdict(key)


# --- An upper bound: time to fix at most 10 hours. --------------------------


@pytest.mark.spec("CEH-11-003")
@pytest.mark.parametrize(
    ("events", "as_of", "expected"),
    [
        pytest.param((aware(1), fix(11)), 50, Verdict.MET, id="at-the-bound"),
        pytest.param((aware(1), fix(12)), 50, Verdict.MISSED, id="past-it"),
        pytest.param((aware(1),), 5, Verdict.OPEN, id="not-yet-passed"),
        pytest.param((aware(1),), 12, Verdict.MISSED, id="passed-no-fix"),
        pytest.param((), 50, Verdict.OPEN, id="no-start-yet"),
        pytest.param((fix(1),), 50, Verdict.OPEN, id="end-only-yet"),
        pytest.param(
            (case_closed(1),), 50, Verdict.DOES_NOT_APPLY, id="start-never"
        ),
        pytest.param(
            (fix(1), case_closed(2)),
            50,
            Verdict.DOES_NOT_APPLY,
            id="end-only-start-never",
        ),
        pytest.param(
            (aware(1), case_closed(3)), 50, Verdict.UNKNOWN, id="cut-off"
        ),
    ],
)
def test_an_upper_bound_gives_each_verdict(
    events: tuple[CaseEvent, ...], as_of: float, expected: Verdict
) -> None:
    """Met at or under the bound, missed past it, open while it can still
    be met, does not apply with no start, unknown when a close stopped the
    end from being recorded before the bound passed."""
    assert _verdict("time-to-fix", *events, as_of=as_of).verdict is expected


@pytest.mark.spec("CEH-11-003")
def test_an_upper_bound_cut_off_after_it_passed_is_missed() -> None:
    """A close after the bound passed cannot save it."""
    found = _verdict("time-to-fix", aware(1), case_closed(20))
    assert found.verdict is Verdict.MISSED


# --- A lower bound: publication at least 5 hours after the fix. ------------


@pytest.mark.spec("CEH-11-003")
@pytest.mark.parametrize(
    ("events", "as_of", "expected"),
    [
        pytest.param((fix(1), public(6)), 50, Verdict.MET, id="at-the-bound"),
        pytest.param((fix(1), public(5)), 50, Verdict.MISSED, id="too-soon"),
        pytest.param(
            (public(1), fix(2)), 50, Verdict.MISSED, id="end-before-start"
        ),
        pytest.param((fix(1),), 3, Verdict.OPEN, id="not-yet-reached"),
        pytest.param((fix(1),), 6, Verdict.MET, id="reached-no-end"),
        pytest.param((), 50, Verdict.OPEN, id="no-start-yet"),
        pytest.param(
            (case_closed(1),), 50, Verdict.DOES_NOT_APPLY, id="start-never"
        ),
        pytest.param(
            (fix(1), case_closed(2)), 50, Verdict.UNKNOWN, id="cut-off-early"
        ),
        pytest.param(
            (fix(1), case_closed(8)), 50, Verdict.MET, id="cut-off-late"
        ),
    ],
)
def test_a_lower_bound_gives_each_verdict(
    events: tuple[CaseEvent, ...], as_of: float, expected: Verdict
) -> None:
    """Met once the interval reaches the bound, since a later end only
    lengthens it; missed when the end came sooner, or before the start."""
    assert _verdict("warning-time", *events, as_of=as_of).verdict is expected


# --- Both bounds: publication 1 to 10 hours after the fix. ------------------


@pytest.mark.spec("CEH-11-003")
@pytest.mark.parametrize(
    ("events", "as_of", "expected"),
    [
        pytest.param((fix(1), public(5)), 50, Verdict.MET, id="inside"),
        pytest.param(
            (fix(1), public(1, hours=1.5)), 50, Verdict.MISSED, id="too-soon"
        ),
        pytest.param((fix(1), public(12)), 50, Verdict.MISSED, id="too-late"),
        pytest.param((fix(1),), 5, Verdict.OPEN, id="inside-no-end"),
        pytest.param((fix(1),), 12, Verdict.MISSED, id="past-no-end"),
        pytest.param((), 50, Verdict.OPEN, id="no-start-yet"),
        pytest.param(
            (case_closed(1),), 50, Verdict.DOES_NOT_APPLY, id="start-never"
        ),
        pytest.param(
            (fix(1), case_closed(3)), 50, Verdict.UNKNOWN, id="cut-off-inside"
        ),
        pytest.param(
            (fix(1), case_closed(20)), 50, Verdict.MISSED, id="cut-off-past"
        ),
    ],
)
def test_both_bounds_cap_how_long_publication_trails_a_fix(
    events: tuple[CaseEvent, ...], as_of: float, expected: Verdict
) -> None:
    """An upper bound beside a lower one caps the interval, so a very late
    publication misses it (I-22), and an open one stays open until the cap
    passes."""
    found = _verdict("publication-window", *events, as_of=as_of)
    assert found.verdict is expected


# --- An ordering: the fix is ready before the public learns. ----------------


@pytest.mark.spec("CEH-11-004")
@pytest.mark.parametrize(
    ("events", "expected"),
    [
        pytest.param((fix(1), public(2)), Verdict.MET, id="first-first"),
        pytest.param((fix(1),), Verdict.MET, id="first-only"),
        pytest.param((public(1), fix(2)), Verdict.MISSED, id="second-first"),
        pytest.param((public(1),), Verdict.MISSED, id="second-only"),
        pytest.param((), Verdict.OPEN, id="neither-case-open"),
        pytest.param((case_closed(1),), Verdict.MET, id="neither-case-closed"),
        pytest.param(
            (report_closed(1),), Verdict.OPEN, id="neither-only-fix-cut-off"
        ),
    ],
)
def test_an_ordering_gives_each_verdict(
    events: tuple[CaseEvent, ...], expected: Verdict
) -> None:
    """Read as ``¬(P ≺ F_i)`` (CEH-10-001): met once the fix comes first,
    missed once public awareness does, open while neither is recorded,
    and met once a close stops public awareness from being recorded."""
    assert _verdict("fix-before-public", *events).verdict is expected


@pytest.mark.spec("CEH-11-004")
def test_an_ordering_reads_one_entry_recording_both_as_a_tie_that_meets_it() -> (
    None
):
    """One entry recording both events is a tie, which meets the ordering,
    as every measure reads a desideratum (CEH-10-001, CEH-10-003)."""
    found = _verdict("fix-before-public", fix(1), event(CSEvent.P, 1))
    assert found.verdict is Verdict.MET
    assert found.margin is not None
    assert found.margin.length == timedelta(0)


@pytest.mark.spec("CEH-11-004")
def test_an_ordering_ignores_commit_stamps_that_run_backwards() -> None:
    """Log order decides it, though the stamps put the second event first."""
    found = _verdict("fix-before-public", fix(1, hours=9), public(2, hours=3))
    assert found.verdict is Verdict.MET
    assert found.margin is not None
    assert found.margin.length is not None
    assert found.margin.length < timedelta(0)


# --- Unknown: what the case cannot say. -------------------------------------


@pytest.mark.spec("CEH-11-003")
@pytest.mark.spec("CEH-11-004")
@pytest.mark.parametrize("key", [e.key for e in PROGRAM.entries])
def test_an_unobservable_end_makes_every_check_unknown(key: str) -> None:
    """The source cannot observe public awareness or a fix, so no entry
    reading one can be judged."""
    found = _verdict(
        key,
        aware(1),
        fix(2),
        public(9),
        unobservable=frozenset({CSEvent.P, CSEvent.F}),
    )
    assert found.verdict is Verdict.UNKNOWN


def _only(
    key: str,
    *,
    check: dict[str, object] | None = None,
    **changes: object,
) -> Profile:
    """:data:`PROGRAM` with entry *key* alone, *changes* applied to it and
    *check* to its check; a ``None`` in *check* drops that field."""
    entry = PROGRAM.entry(key).model_dump(mode="json")
    changed_check = {**entry["check"], **(check or {})}
    changed_check = {k: v for k, v in changed_check.items() if v is not None}
    return Profile.model_validate(
        {
            **PROGRAM.model_dump(mode="json"),
            "entries": [{**entry, **changes, "check": changed_check}],
        }
    )


@pytest.mark.spec("CEH-11-003")
def test_a_limit_on_claimed_times_with_no_claimed_time_is_unknown() -> None:
    """The limit reads the clock it names, and a missing claimed time is not
    replaced by the commit stamp."""
    claimed = _only("time-to-fix", check={"clock": "claimed"})
    reading = evaluate_profile(
        claimed, history(aware(1), fix(2)), VENDOR, as_of=at(50)
    )
    assert reading.verdict("time-to-fix").verdict is Verdict.UNKNOWN


@pytest.mark.spec("CEH-11-003")
def test_a_limit_on_claimed_times_reads_the_claimed_times() -> None:
    """The commit stamps say 1 hour, the claimed times 20 hours: only the
    claimed-time limit is missed."""
    claimed = _only("time-to-fix", check={"clock": "claimed"})
    stamped = history(
        aware(1).model_copy(update={"claimed_at": at(0)}),
        fix(2).model_copy(update={"claimed_at": at(20)}),
    )
    on_claimed = evaluate_profile(claimed, stamped, VENDOR, as_of=at(50))
    on_commits = evaluate_profile(PROGRAM, stamped, VENDOR, as_of=at(50))
    assert on_claimed.verdict("time-to-fix").verdict is Verdict.MISSED
    assert on_commits.verdict("time-to-fix").verdict is Verdict.MET


# --- Scope: role and conditions. --------------------------------------------


@pytest.mark.spec("CEH-11-005")
@pytest.mark.parametrize("key", [e.key for e in PROGRAM.entries])
def test_a_participant_without_the_role_has_no_case_to_answer(
    key: str,
) -> None:
    """The reporter holds no vendor role, so no vendor entry applies to
    it, whatever its events."""
    reading = evaluate_profile(
        PROGRAM,
        history(
            aware(1, REPORTER),
            fix(2, REPORTER),
            roles={REPORTER: ("REPORTER",)},
        ),
        REPORTER,
        as_of=at(50),
    )
    found = reading.verdict(key)
    assert found.verdict is Verdict.DOES_NOT_APPLY
    assert found.margin is None


@pytest.mark.spec("CEH-11-005")
def test_an_entry_does_not_apply_until_its_condition_is_recorded() -> None:
    """An entry conditioned on observed attacks does not apply before
    them, and is judged once they are recorded."""
    conditioned = _only("fix-before-public", conditions=["A"])
    before = evaluate_profile(
        conditioned, history(fix(1), public(2)), VENDOR, as_of=at(50)
    )
    after = evaluate_profile(
        conditioned,
        history(fix(1), public(2), attacks(3)),
        VENDOR,
        as_of=at(50),
    )
    unseen = evaluate_profile(
        conditioned,
        history(fix(1), public(2)),
        VENDOR,
        as_of=at(50),
        unobservable=frozenset({CSEvent.A}),
    )
    key = "fix-before-public"
    assert before.verdict(key).verdict is Verdict.DOES_NOT_APPLY
    assert after.verdict(key).verdict is Verdict.MET
    assert unseen.verdict(key).verdict is Verdict.UNKNOWN


@pytest.mark.spec("CEH-11-001")
def test_a_reading_gives_one_verdict_per_entry_with_its_margin() -> None:
    """One verdict per entry, in the profile's order, each with the signed
    margin it was read from."""
    reading = evaluate_profile(
        PROGRAM, history(aware(1), fix(4), public(9)), VENDOR, as_of=at(50)
    )
    assert [v.key for v in reading.verdicts] == [
        e.key for e in PROGRAM.entries
    ]
    assert [v.verdict for v in reading.verdicts] == [
        Verdict.MET,
        Verdict.MET,
        Verdict.MET,
        Verdict.MET,
    ]
    window = reading.verdict("publication-window").margin
    assert window is not None
    assert (window.form, window.length) == (
        MarginForm.MARGIN,
        timedelta(hours=5),
    )
    assert (reading.case_id, reading.participant) == (
        history().case_id,
        VENDOR,
    )


def test_a_reading_names_no_unknown_entry() -> None:
    reading = evaluate_profile(PROGRAM, history(), VENDOR, as_of=at(1))
    with pytest.raises(KeyError, match="no entry"):
        reading.verdict("nope")


def test_an_as_of_before_the_last_entry_is_refused() -> None:
    """The as-of time is the caller's, never a clock read, and the interval
    query refuses one before the last commit stamp (ADR-0176)."""
    with pytest.raises(ValueError, match="before the commit stamp"):
        evaluate_profile(
            PROGRAM, history(aware(1), fix(4)), VENDOR, as_of=at(2)
        )


def test_an_embargo_exit_of_another_cause_is_not_an_exit_on_its_own_terms() -> (
    None
):
    """A limit to an exit by cause reads only exits of that cause, as the
    desiderata margins do."""
    to_exit = Profile.model_validate(
        {
            "key": "exit",
            "title": "Exit",
            "source": "Test",
            "entries": [
                {
                    "key": "exit-soon",
                    "summary": "The embargo ends on its terms within a day.",
                    "role": "vendor",
                    "sources": [
                        {
                            "citation": "Test",
                            "legal_force": "binding provision",
                        }
                    ],
                    "check": {
                        "type": "limit",
                        "start": "F",
                        "end": "ExOwn",
                        "at_most": "P1D",
                    },
                }
            ],
        }
    )
    threat = evaluate_profile(
        to_exit,
        history(fix(1), embargo_exit(2, TerminationCauseKind.THREAT_SIGNAL)),
        VENDOR,
        as_of=at(50),
    ).verdict("exit-soon")
    own = evaluate_profile(
        to_exit,
        history(fix(1), embargo_exit(2)),
        VENDOR,
        as_of=at(50),
    ).verdict("exit-soon")
    assert threat.verdict is Verdict.MISSED
    assert own.verdict is Verdict.MET


def test_a_role_name_that_is_no_cvd_role_is_ignored() -> None:
    """A history may name a role the CVD roles do not have; the participant
    still holds the vendor role it names beside it."""
    reading = evaluate_profile(
        PROGRAM,
        history(aware(1), fix(4), roles={VENDOR: ("NOT_A_ROLE", "VENDOR")}),
        VENDOR,
        as_of=at(50),
    )
    assert reading.verdict("time-to-fix").verdict is Verdict.MET


@pytest.mark.spec("CEH-11-007")
@pytest.mark.spec("CEH-11-010")
def test_a_verdict_beside_a_reason_for_none_or_neither_is_refused() -> None:
    with pytest.raises(ValueError, match="no verdict exactly when"):
        EntryVerdict(key="k")
    with pytest.raises(ValueError, match="no verdict exactly when"):
        EntryVerdict(
            key="k",
            verdict=Verdict.MET,
            needs=(UnrecordedEvent(name="a report"),),
        )
    with pytest.raises(ValueError, match="no verdict exactly when"):
        EntryVerdict(key="k", verdict=Verdict.MET, unlimited=True)
    assert EntryVerdict(key="k", unlimited=True).verdict is None


@pytest.mark.spec("CEH-11-004")
def test_an_ordering_is_met_once_a_close_stops_its_second_event() -> None:
    """The case close stops public awareness, so it can never come first:
    the ordering is met; the vendor's own report close stops only its fix,
    which leaves public awareness free to come first (CEH-07-003)."""
    reading = _verdict("time-to-fix", report_closed(1), case_closed(2))
    assert reading.verdict is Verdict.DOES_NOT_APPLY
    found = _verdict("fix-before-public", report_closed(1), case_closed(2))
    assert found.verdict is Verdict.MET
    open_ = _verdict("fix-before-public", report_closed(1))
    assert open_.verdict is Verdict.OPEN


@pytest.mark.spec("CEH-11-010")
def test_a_limit_its_sources_set_no_number_for_gives_no_verdict() -> None:
    """With no bound, the entry gives no verdict, whatever the case holds:
    the profile states no number its source does not.  It still measures
    the interval, as evidence a reader can argue from."""
    unlimited = _only("time-to-fix", check={"at_most": None})
    for events, length in (
        ((aware(1), fix(2)), timedelta(hours=1)),
        ((aware(1), fix(40)), timedelta(hours=39)),
    ):
        found = evaluate_profile(
            unlimited, history(*events), VENDOR, as_of=at(50)
        ).verdict("time-to-fix")
        assert (found.verdict, found.unlimited) == (None, True)
        assert found.margin is not None
        assert found.margin.length == length
    empty = evaluate_profile(unlimited, history(), VENDOR, as_of=at(50))
    found = empty.verdict("time-to-fix")
    assert (found.verdict, found.unlimited) == (None, True)
    assert found.margin is not None
    assert found.margin.form is MarginForm.NOT_SEEN
    still_open = evaluate_profile(
        unlimited, history(aware(1)), VENDOR, as_of=at(50)
    ).verdict("time-to-fix")
    assert (still_open.verdict, still_open.unlimited) == (None, True)
    assert still_open.margin is not None
    assert still_open.margin.form is MarginForm.AT_LEAST
    assert still_open.margin.length == timedelta(hours=49)
    with pytest.raises(ValueError, match="no bound gives no verdict"):
        limit_verdict(
            DesideratumMargin(notation="n", form=MarginForm.NOT_SEEN),
            LimitCheck(start=EventKind.V, end=EventKind.F),
            start_cut_off=False,
        )


@pytest.mark.spec("CEH-11-010")
def test_a_limit_with_no_number_and_an_unmet_condition_measures_nothing() -> (
    None
):
    """Before its condition is in the case, a no-number entry still gives
    no verdict, and it measures no interval: the expectation does not yet
    bear on the case."""
    conditioned = _only(
        "time-to-fix", check={"at_most": None}, conditions=["A"]
    )
    found = evaluate_profile(
        conditioned, history(aware(1), fix(2)), VENDOR, as_of=at(50)
    ).verdict("time-to-fix")
    assert (found.verdict, found.unlimited, found.margin) == (None, True, None)
    after = evaluate_profile(
        conditioned,
        history(aware(1), fix(2), attacks(3)),
        VENDOR,
        as_of=at(50),
    ).verdict("time-to-fix")
    assert after.margin is not None
    assert after.margin.length == timedelta(hours=1)


@pytest.mark.spec("CEH-11-003")
def test_a_limit_to_a_kind_of_the_historys_own_is_judged() -> None:
    """A limit from the fix to the fix being published reads the history's
    own defensive fact."""
    to_published = _only(
        "time-to-fix", check={"start": "F", "end": "fix_published"}
    )
    published = event(
        RecordKind.FIX_PUBLISHED, 9, reference_id="https://example.org/patch"
    )
    soon = evaluate_profile(
        to_published, history(fix(1), published), VENDOR, as_of=at(50)
    ).verdict("time-to-fix")
    late = evaluate_profile(
        to_published,
        history(
            fix(1),
            published.model_copy(
                update={"log_index": 20, "committed_at": at(20)}
            ),
        ),
        VENDOR,
        as_of=at(50),
    ).verdict("time-to-fix")
    assert (soon.verdict, late.verdict) == (Verdict.MET, Verdict.MISSED)


@pytest.mark.spec("CEH-11-005")
def test_an_invitee_that_never_joined_holds_no_role() -> None:
    """A vendor invited but never joined has no case to answer, and once it
    joins, it does."""
    events = (aware(1), fix(30))

    def reading(joined: bool) -> Verdict | None:
        invited = history(*events).model_copy(
            update={
                "participant_roles": [
                    ParticipantRoles(
                        participant=VENDOR,
                        log_index=0,
                        roles=("VENDOR",),
                        joined=joined,
                    )
                ]
            }
        )
        return (
            evaluate_profile(PROGRAM, invited, VENDOR, as_of=at(50))
            .verdict("time-to-fix")
            .verdict
        )

    assert reading(joined=False) is Verdict.DOES_NOT_APPLY
    assert reading(joined=True) is Verdict.MISSED


@pytest.mark.spec("CEH-11-004")
def test_an_ordering_reads_the_recorded_events_as_the_margin_does() -> None:
    """The verdict's margin is the desideratum's margin over the recorded
    events; an event the scoring places where the ledger records none, such
    as public awareness at an exploit going public, is not read."""
    from vultron.measure.baselines import desideratum_by_notation
    from vultron.measure.standing import desideratum_margin

    events = (accepted(1), event(CSEvent.X, 2), fix(3))
    found = _verdict("fix-before-public", *events)
    expected = desideratum_margin(
        list(events),
        desideratum_by_notation(r"$\evF_i \prec \evP$"),
        VENDOR,
        as_of=at(50),
    )
    assert found.margin == expected
    assert found.verdict is Verdict.MET


# --- A presence-by-close check: the fix is published by the case's close. ----------

#: A test-only profile with one presence-by-close entry, as the EU CRA Profile's
#: Annex I, Part II, point (4) entry reads.
PRESENCE_BY_CLOSE = Profile.model_validate(
    {
        "key": "presence-by-close",
        "title": "A presence-by-close check",
        "source": "A test-only policy",
        "entries": [
            {
                "key": "publish-once-fixed",
                "summary": "Once the fix is ready, the vendor publishes it.",
                "role": "vendor",
                "sources": [
                    {
                        "citation": "Policy 5",
                        "legal_force": "binding provision",
                    }
                ],
                "check": {
                    "type": "presence_by_close",
                    "once": "F",
                    "then": "fix_published",
                },
            }
        ],
    }
)


def _published(log_index: int) -> CaseEvent:
    return event(
        RecordKind.FIX_PUBLISHED,
        log_index,
        reference_id="https://example.org/patch",
    )


def _presence_by_close(
    *events: CaseEvent,
    roles: dict[str, tuple[str, ...]] | None = None,
    unobservable: frozenset = frozenset(),
) -> EntryVerdict:
    return evaluate_profile(
        PRESENCE_BY_CLOSE,
        history(*events, roles=roles),
        VENDOR,
        as_of=at(50),
        unobservable=unobservable,
    ).verdict("publish-once-fixed")


@pytest.mark.spec("CEH-11-011")
@pytest.mark.parametrize(
    ("events", "expected"),
    [
        pytest.param(
            (fix(1), _published(2), case_closed(3)),
            Verdict.MET,
            id="published-presence-by-close",
        ),
        pytest.param(
            (fix(1), _published(2)), Verdict.MET, id="published-case-open"
        ),
        pytest.param(
            (public(1), _published(2), fix(3)),
            Verdict.MET,
            id="published-before-the-fix-and-after-public",
        ),
        pytest.param(
            (fix(1), case_closed(2)), Verdict.MISSED, id="closed-unpublished"
        ),
        pytest.param(
            (fix(1), case_closed(2), _published(3)),
            Verdict.MISSED,
            id="published-after-close",
        ),
        pytest.param((fix(1),), Verdict.OPEN, id="fixed-case-open"),
        pytest.param(
            (fix(1), report_closed(2)),
            Verdict.OPEN,
            id="report-closed-does-not-stop-a-case-event",
        ),
        pytest.param((), Verdict.OPEN, id="no-fix-case-open"),
        pytest.param(
            (case_closed(1),), Verdict.DOES_NOT_APPLY, id="closed-without-fix"
        ),
        pytest.param(
            (report_closed(1),),
            Verdict.DOES_NOT_APPLY,
            id="report-closed-without-fix",
        ),
    ],
)
def test_a_presence_by_close_check_gives_each_verdict(
    events: tuple[CaseEvent, ...], expected: Verdict
) -> None:
    """Met once the publication is on the record by the close, in either
    order with the fix; missed when the case closes with the fix and no
    publication, the opposite of an ordering at close (CEH-10-001); open
    while the case runs; does not apply once a close stops the fix."""
    found = _presence_by_close(*events)
    assert (found.verdict, found.margin) == (expected, None)


@pytest.mark.spec("CEH-11-011")
def test_a_case_level_event_is_unknown_with_several_vendors() -> None:
    """A fix published names no vendor, so with two vendors in the case it
    is credited to neither (#6909); with one, it is."""
    two = {VENDOR: ("VENDOR",), OTHER_VENDOR: ("VENDOR",)}
    events = (fix(1), fix(2, OTHER_VENDOR), _published(3), case_closed(4))
    assert _presence_by_close(*events, roles=two).verdict is Verdict.UNKNOWN
    assert _presence_by_close(*events).verdict is Verdict.MET
    unfixed = _presence_by_close(
        fix(1, OTHER_VENDOR), case_closed(2), roles=two
    )
    assert unfixed.verdict is Verdict.DOES_NOT_APPLY


@pytest.mark.spec("CEH-11-011")
@pytest.mark.parametrize("unseen", [CSEvent.F, RecordKind.FIX_PUBLISHED])
def test_a_presence_by_close_check_reading_an_unobservable_event_is_unknown(
    unseen: CaseEventKind,
) -> None:
    found = _presence_by_close(
        fix(1), case_closed(2), unobservable=frozenset({unseen})
    )
    assert found.verdict is Verdict.UNKNOWN
