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
"""Each ordering desideratum's margin, read from the interval query."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from vultron.core.models.embargo_termination import TerminationCauseKind
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.baselines import (
    DEPLOYER_OWN_COMPLETION,
    PUBLIC_COMPLETION,
    Desideratum,
    Event,
    EventKind as JointKind,
    ModelName,
    Ordering,
    OrderingQuery,
    Origin,
    Theme,
    desideratum_by_notation,
    scope_desiderata,
)
from vultron.measure.history import (
    CaseEvent,
    CaseEventHistory,
    CaseEventKind,
    EventKind,
)
from vultron.measure.ledger import LedgerSource
from vultron.measure.standing import (
    DesideratumMargin,
    MarginForm,
    MissingEntry,
    desiderata_margins,
    desideratum_margin,
    missing_entries,
)

VENDOR = "https://example.org/actors/vendor"
OTHER_VENDOR = "https://example.org/actors/other-vendor"

_DAY0 = datetime(2026, 1, 1, tzinfo=UTC)

F_P = desideratum_by_notation(r"$\evF \prec \evP$")
EXOWN_P = desideratum_by_notation(r"$\evExOwn \prec \evP$")
AC_F = desideratum_by_notation(r"$\evAc_i \prec \evF_i$")


def _at(hours: float) -> datetime:
    return _DAY0 + timedelta(hours=hours)


def _event(
    kind: CaseEventKind,
    log_index: int,
    *,
    participant: str | None = None,
    **fields: object,
) -> CaseEvent:
    """An event at *log_index*, committed *log_index* hours into day 0."""
    return CaseEvent.model_validate(
        {
            "kind": kind,
            "participant": participant,
            "semantic_type": (
                MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT
            ),
            "log_index": log_index,
            "committed_at": _at(log_index),
            **fields,
        }
    )


def _fix(log_index: int, participant: str = VENDOR) -> CaseEvent:
    return _event(CSEvent.F, log_index, participant=participant)


def _public(log_index: int) -> CaseEvent:
    return _event(CSEvent.P, log_index)


def _exit(log_index: int, cause: TerminationCauseKind) -> CaseEvent:
    return _event(
        EventKind.EMBARGO_EXIT,
        log_index,
        embargo_id="urn:uuid:embargo",
        exit_cause={"kind": cause.value},
    )


def _margin(
    events: list[CaseEvent],
    desideratum: Desideratum = F_P,
    *,
    as_of_hours: float = 10,
    unobservable: frozenset[CaseEventKind] = frozenset(),
) -> DesideratumMargin:
    return desideratum_margin(
        events,
        desideratum,
        VENDOR,
        as_of=_at(as_of_hours),
        unobservable=unobservable,
    )


def test_both_events_seen_give_the_signed_margin() -> None:
    """#6891 AC-1: met is positive, broken negative, by commit stamps."""
    met = _margin([_fix(1), _public(4)])
    assert (met.form, met.length) == (MarginForm.MARGIN, timedelta(hours=3))
    broken = _margin([_public(1), _fix(4)])
    assert (broken.form, broken.length) == (
        MarginForm.MARGIN,
        -timedelta(hours=3),
    )
    assert met.close is None
    assert met.interval is not None


def test_one_entry_recording_both_events_gives_zero() -> None:
    tie = _margin([_fix(2), _public(2)])
    assert (tie.form, tie.length) == (MarginForm.MARGIN, timedelta(0))


def test_only_the_first_event_seen_bounds_the_margin_from_below() -> None:
    """The bound runs to the as-of time the caller passes, the last
    entry's commit stamp, not to a clock."""
    bound = _margin([_fix(2)], as_of_hours=7)
    assert (bound.form, bound.length) == (
        MarginForm.AT_LEAST,
        timedelta(hours=5),
    )
    assert _margin([_fix(2)], as_of_hours=9).length == timedelta(hours=7)


def test_only_the_second_event_seen_bounds_the_margin_from_above() -> None:
    bound = _margin([_public(2)], as_of_hours=7)
    assert (bound.form, bound.length) == (
        MarginForm.AT_MOST,
        -timedelta(hours=5),
    )


def test_neither_event_seen_gives_no_length() -> None:
    unseen = _margin([_fix(1, participant=OTHER_VENDOR)])
    assert unseen == DesideratumMargin(
        notation=F_P.notation, form=MarginForm.NOT_SEEN
    )


@pytest.mark.parametrize(
    "events",
    [[], [_fix(1)], [_fix(1), _public(3)]],
    ids=["neither seen", "one seen", "both seen"],
)
def test_an_unobservable_event_makes_the_margin_unknown(
    events: list[CaseEvent],
) -> None:
    unknown = _margin(events, unobservable=frozenset({CSEvent.F}))
    assert unknown.form is MarginForm.UNKNOWN
    assert unknown.length is None


def test_a_bound_a_close_cut_off_names_it_and_is_measured_to_it() -> None:
    """#6891 AC-5: the vendor's report close stops its fix from being
    recorded, so the bound runs to the close, not to the as-of time."""
    closed = _event(EventKind.REPORT_CLOSED, 4, participant=VENDOR)
    bound = _margin([_public(1), closed], as_of_hours=9)
    assert (bound.form, bound.length) == (
        MarginForm.AT_MOST,
        -timedelta(hours=3),
    )
    assert bound.close == closed


def test_the_case_close_cuts_off_a_case_event() -> None:
    case_closed = _event(EventKind.CASE_CLOSED, 6)
    bound = _margin([_fix(2), case_closed], as_of_hours=9)
    assert (bound.form, bound.length) == (
        MarginForm.AT_LEAST,
        timedelta(hours=4),
    )
    assert bound.close == case_closed


def test_a_vendors_own_events_are_its_own() -> None:
    """The vendor's events are scoped to it; the case's are shared."""
    margin = desideratum_margin(
        [
            _event(EventKind.REPORT_ACCEPTED, 1, participant=OTHER_VENDOR),
            _fix(3),
            _fix(5, participant=OTHER_VENDOR),
        ],
        AC_F,
        OTHER_VENDOR,
        as_of=_at(9),
    )
    assert (margin.form, margin.length) == (
        MarginForm.MARGIN,
        timedelta(hours=4),
    )


def test_an_exit_on_its_own_terms_is_an_exit_of_that_cause() -> None:
    own = _margin(
        [_exit(1, TerminationCauseKind.END_TIME_REACHED), _public(3)],
        EXOWN_P,
    )
    assert (own.form, own.length) == (MarginForm.MARGIN, timedelta(hours=2))


def test_an_exit_of_another_cause_is_no_exit_on_its_own_terms() -> None:
    early = _margin(
        [_exit(1, TerminationCauseKind.THREAT_SIGNAL), _public(3)],
        EXOWN_P,
        as_of_hours=5,
    )
    assert (early.form, early.length) == (
        MarginForm.AT_MOST,
        -timedelta(hours=2),
    )


def test_every_desideratum_of_a_vendors_scope_has_a_margin() -> None:
    margins = desiderata_margins([], VENDOR, as_of=_at(0), deployer=False)
    assert [m.notation for m in margins] == [
        d.notation for d in scope_desiderata()
    ]
    assert {m.form for m in margins} == {MarginForm.NOT_SEEN}


def test_a_desideratum_over_an_unrecorded_kind_has_no_margin() -> None:
    proposal = Desideratum(
        notation="Ep before P",
        theme=Theme.EMBARGO,
        origin=Origin.PROCESS_MODELS,
        model=ModelName.ONE_VENDOR,
        query=OrderingQuery(
            (Ordering(Event(JointKind.EMBARGO_PROPOSED), Event(JointKind.P)),),
            frozenset(),
        ),
    )
    with pytest.raises(ValueError, match="records no event of kind Ep"):
        _margin([], proposal)


def test_a_margin_refuses_fields_foreign_to_its_form() -> None:
    with pytest.raises(ValidationError):
        DesideratumMargin(
            notation="x", form=MarginForm.NOT_SEEN, length=timedelta(0)
        )
    with pytest.raises(ValidationError):
        DesideratumMargin(notation="x", form=MarginForm.MARGIN)


def _stamped(event: CaseEvent, hours: float) -> CaseEvent:
    """*event* with its commit stamp moved to *hours* into day 0."""
    return event.model_copy(update={"committed_at": _at(hours)})


def test_a_margin_over_stamps_that_go_back_is_reported_as_it_is() -> None:
    """A later entry with an earlier stamp gives a negative length, never
    a refused margin."""
    done = _margin([_fix(1), _stamped(_public(2), 0)])
    assert (done.form, done.length) == (MarginForm.MARGIN, -timedelta(hours=1))
    closed = _stamped(_event(EventKind.CASE_CLOSED, 3), 0)
    at_least = _margin([_fix(1), closed])
    assert (at_least.form, at_least.length) == (
        MarginForm.AT_LEAST,
        -timedelta(hours=1),
    )
    report_closed = _stamped(
        _event(EventKind.REPORT_CLOSED, 3, participant=VENDOR), 0
    )
    at_most = _margin([_public(1), report_closed])
    assert (at_most.form, at_most.length) == (
        MarginForm.AT_MOST,
        timedelta(hours=1),
    )


def test_a_margin_reads_only_recorded_events() -> None:
    """An exploit going public with no public awareness recorded: the
    scoring places P at X, but the margin reads P as not seen."""
    p_x = desideratum_by_notation(r"$\evP \prec \evX$")
    margin = _margin([_event(CSEvent.X, 2)], p_x, as_of_hours=5)
    assert (margin.form, margin.length) == (
        MarginForm.AT_MOST,
        -timedelta(hours=3),
    )


def test_two_exit_ends_are_refused() -> None:
    exits = Desideratum(
        notation="Ex before ExOwn",
        theme=Theme.EMBARGO,
        origin=Origin.PROCESS_MODELS,
        model=ModelName.ONE_VENDOR,
        query=OrderingQuery(
            (
                Ordering(
                    Event(JointKind.EXIT), Event(JointKind.EXIT_OWN_TERMS)
                ),
            ),
            frozenset(),
        ),
    )
    with pytest.raises(ValueError, match="two different ends"):
        _margin([], exits)


def _history(events: list[CaseEvent]) -> CaseEventHistory:
    return CaseEventHistory(
        case_id="https://example.org/cases/case",
        source=LedgerSource.COMPLETE_COPY,
        end_confirmed=False,
        events=events,
    )


def _aware(log_index: int) -> CaseEvent:
    return _event(CSEvent.V, log_index, participant=VENDOR)


def test_an_exploit_public_with_no_public_awareness_is_a_missing_entry() -> (
    None
):
    """The scoring places P at X; the ledger records no P, which a ledger
    the protocol writes never lacks (CSB-13-001), so the margin says so."""
    events = [_aware(1), _event(CSEvent.X, 2)]
    missing = missing_entries(_history(events), VENDOR)
    assert missing == (
        MissingEntry(kind=JointKind.P, log_index=2, implied_by=CSEvent.X),
    )
    p_x = desideratum_by_notation(r"$\evP \prec \evX$")
    margin = desideratum_margin(
        events, p_x, VENDOR, as_of=_at(5), missing=missing
    )
    assert margin.missing == missing
    assert margin.form is MarginForm.AT_MOST
    unflagged = desideratum_margin(
        events, F_P, VENDOR, as_of=_at(5), missing=missing
    )
    assert unflagged.missing == missing
    f_x = desideratum_by_notation(r"$\evF \prec \evX$")
    assert (
        desideratum_margin(
            events, f_x, VENDOR, as_of=_at(5), missing=missing
        ).missing
        == ()
    )


def test_public_awareness_recorded_with_the_exploit_is_no_missing_entry() -> (
    None
):
    events = [_aware(1), _public(2), _event(CSEvent.X, 2)]
    assert missing_entries(_history(events), VENDOR) == ()


def test_public_awareness_recorded_after_the_exploit_is_a_missing_entry() -> (
    None
):
    """P recorded later than X: the scoring still places it at X."""
    events = [_aware(1), _event(CSEvent.X, 2), _public(4)]
    (entry,) = missing_entries(_history(events), VENDOR)
    assert (entry.kind, entry.log_index) == (JointKind.P, 2)


def test_an_unobservable_event_is_never_a_missing_entry() -> None:
    events = [_aware(1), _event(CSEvent.X, 2)]
    assert (
        missing_entries(
            _history(events), VENDOR, unobservable=frozenset({CSEvent.P})
        )
        == ()
    )


# ---------------------------------------------------------------------------
# The completion goal: several orderings, each scoped (ADR-0229)
# ---------------------------------------------------------------------------


def _close(log_index: int) -> CaseEvent:
    return _event(EventKind.REPORT_CLOSED, log_index, participant=VENDOR)


def _vendor_aware(log_index: int) -> CaseEvent:
    return _event(CSEvent.V, log_index, participant=VENDOR)


def test_the_completion_goal_measures_its_latest_event_to_the_close() -> None:
    """The binding ordering is the latest completion event's: the close
    came 2 hours after public awareness, its last completion event."""
    margin = _margin(
        [_vendor_aware(0), _fix(1), _public(3), _close(5)],
        PUBLIC_COMPLETION,
        as_of_hours=6,
    )
    assert (margin.form, margin.length) == (
        MarginForm.MARGIN,
        timedelta(hours=2),
    )


@pytest.mark.parametrize(
    ("events", "desideratum"),
    [
        pytest.param(
            [
                _vendor_aware(0),
                _public(1),
                _exit(4, TerminationCauseKind.END_TIME_REACHED),
            ],
            PUBLIC_COMPLETION,
            id="public-then-exit",
        ),
        pytest.param(
            [
                _vendor_aware(0),
                _exit(1, TerminationCauseKind.END_TIME_REACHED),
                _public(4),
            ],
            PUBLIC_COMPLETION,
            id="exit-then-public",
        ),
        pytest.param(
            [_fix(1), _event(CSEvent.D, 4, participant=VENDOR)],
            DEPLOYER_OWN_COMPLETION,
            id="fix-then-deployment",
        ),
    ],
)
def test_the_binding_ordering_is_the_one_with_the_smallest_margin(
    events: list[CaseEvent], desideratum: Desideratum
) -> None:
    """Of two measured orderings before the close, the later first event
    binds, whichever ordering it belongs to: the close came 2 hours after
    the event at hour 4 and 5 hours after the one at hour 1."""
    margin = _margin([*events, _close(6)], desideratum, as_of_hours=7)
    assert (margin.form, margin.length) == (
        MarginForm.MARGIN,
        timedelta(hours=2),
    )


@pytest.mark.spec("CEH-10-006")
@pytest.mark.parametrize(
    ("events", "applies"),
    [
        pytest.param([_vendor_aware(1), _public(2)], True, id="vendor-first"),
        pytest.param(
            [_public(1), _vendor_aware(2)], False, id="public-before-vendor"
        ),
        pytest.param([_public(1)], False, id="vendor-never-recorded"),
    ],
)
def test_a_completion_goal_out_of_its_scope_has_no_margin(
    events: list[CaseEvent], applies: bool
) -> None:
    """Where the public learned of the vul no later than the vendor, the
    public part of the goal no longer applies, so it has no margin to show
    beside the standing's "no longer applies"."""
    margin = _margin([*events, _close(4)], PUBLIC_COMPLETION, as_of_hours=5)
    assert (margin.form is MarginForm.MARGIN) is applies
    if not applies:
        assert margin.form is MarginForm.NOT_SEEN


def test_a_tie_with_public_awareness_is_out_of_the_scope() -> None:
    """The scope is strict: a vendor aware in the entry that makes the vul
    public did not learn first."""
    events = [_vendor_aware(1), _public(1), _close(4)]
    margin = _margin(events, PUBLIC_COMPLETION, as_of_hours=5)
    assert margin.form is MarginForm.NOT_SEEN


def test_a_completion_event_after_the_close_gives_a_negative_margin() -> None:
    margin = _margin(
        [_vendor_aware(0), _fix(1), _close(3), _public(7)],
        PUBLIC_COMPLETION,
        as_of_hours=8,
    )
    assert (margin.form, margin.length) == (
        MarginForm.MARGIN,
        -timedelta(hours=4),
    )


def test_a_close_with_no_completion_event_yet_is_not_seen() -> None:
    """Each ordering's scope is the histories holding its first event, so a
    close alone bounds nothing: no completion event may ever come."""
    margin = _margin([_close(2)], PUBLIC_COMPLETION, as_of_hours=4)
    assert margin.form is MarginForm.NOT_SEEN
    assert margin.interval is None


def test_an_open_completion_goal_is_bounded_by_its_latest_event() -> None:
    margin = _margin(
        [_vendor_aware(0), _fix(1), _public(3)],
        PUBLIC_COMPLETION,
        as_of_hours=9,
    )
    assert (margin.form, margin.length) == (
        MarginForm.AT_LEAST,
        timedelta(hours=6),
    )


def test_an_unobservable_completion_event_makes_the_margin_unknown() -> None:
    margin = _margin(
        [_fix(1), _close(3)],
        PUBLIC_COMPLETION,
        as_of_hours=4,
        unobservable=frozenset({CSEvent.P}),
    )
    assert margin.form is MarginForm.UNKNOWN


_FALLBACK_P = desideratum_by_notation(r"$(\evF \lor \evM) \prec \evP$")


def _mitigation(log_index: int) -> CaseEvent:
    return _event(
        EventKind.MITIGATION_AVAILABLE,
        log_index,
        reference_id="urn:uuid:ref-m",
    )


@pytest.mark.spec("CEH-12-007")
@pytest.mark.parametrize(
    ("events", "hours"),
    [
        pytest.param([_mitigation(1), _fix(2), _public(4)], 3, id="M-first"),
        pytest.param([_fix(1), _mitigation(2), _public(4)], 3, id="F-first"),
        pytest.param([_mitigation(2), _public(4)], 2, id="M-only"),
        pytest.param([_public(1), _mitigation(3)], -2, id="after-P"),
    ],
)
def test_a_groups_margin_counts_from_the_member_recorded_first(
    events: list[CaseEvent], hours: float
) -> None:
    margin = _margin(events, _FALLBACK_P)
    assert (margin.form, margin.length) == (
        MarginForm.MARGIN,
        timedelta(hours=hours),
    )


@pytest.mark.spec("CEH-12-007")
def test_a_group_with_no_member_recorded_is_bounded_from_above() -> None:
    """With P recorded and no member yet, the group is at most broken."""
    bound = _margin([_public(2)], _FALLBACK_P, as_of_hours=7)
    assert (bound.form, bound.length) == (
        MarginForm.AT_MOST,
        -timedelta(hours=5),
    )


@pytest.mark.spec("CRD-02-005")
@pytest.mark.parametrize(
    "events",
    [[_public(1), _mitigation(3)], [_mitigation(1), _public(3)]],
    ids=["recorded-member-after-P", "recorded-member-before-P"],
)
def test_a_group_with_an_unobservable_member_has_an_unknown_margin(
    events: list[CaseEvent],
) -> None:
    """An unseen fix may have come before every recorded member, so the
    margin is unknown, as the desideratum's standing is."""
    margin = _margin(events, _FALLBACK_P, unobservable=frozenset({CSEvent.F}))
    assert margin.form is MarginForm.UNKNOWN
    assert margin.length is None
