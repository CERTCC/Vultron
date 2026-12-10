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

"""Chance values of the path preferences on the consent models (#6462)."""

from fractions import Fraction

import pytest

from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM, EM_EMBARGO_ACTIVE
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState as PEC,
)
from vultron.core.states.rm import RM
from vultron.measure.baselines.consent import (
    REVISION_MODEL,
    SEATED_INVITEE_MODEL,
    STUB_INVITEE_MODEL,
    ConsentEvent,
    ConsentKind,
    ConsentModel,
    ConsentState,
    ConsentStep,
    Invitee,
    Join,
    PathCounts,
    RevisionOutcome,
    Row,
    WalkEvent,
    path_count_values,
    path_counts,
)
from vultron.measure.baselines.events import Event, EventKind
from vultron.measure.baselines.joint import (
    ONE_VENDOR_CORE_MODEL,
    ONE_VENDOR_MODEL,
    JointState,
    VendorPath,
)
from vultron.measure.baselines.render import consent_model_table
from vultron.measure.baselines.walk import (
    OrderingQuery,
    frequency,
    model_size,
    ordering,
    reachable_states,
    replay,
)

K = EventKind
_DONE = VendorPath(RM.CLOSED, CS_vf.VF, CS_d.D, accepted=True)
"""A vendor with nothing left to do: its steps leave the embargo alone."""


def _state(
    em: EM,
    invitee: Invitee | None = None,
    revision: RevisionOutcome | None = None,
) -> ConsentState:
    return ConsentState(
        JointState((_DONE,), CS_pxa.pxa, em), invitee, revision
    )


def _start(model: ConsentModel, state: ConsentState) -> ConsentStep:
    """The step from *state* that starts the embargo as ``ACTIVE``.

    Accepting a proposal can start it as ``ACTIVE`` or as ``REVISE``, so the
    event alone names two steps.
    """
    (step,) = [
        s
        for s in model.steps(state)
        if s.event == Event(K.EMBARGO_START) and s.state.base.em is EM.ACTIVE
    ]
    return step


def _kinds(model: ConsentModel, state: ConsentState) -> set[str]:
    return {str(step.event) for step in model.steps(state)}


def test_the_revision_count_is_checked_by_hand_on_its_model() -> None:
    """AC-2: E[revisions activated] from an active embargo, by hand.

    The vendor is done and nothing is public, so the steps are the three
    threat signals (each ends the embargo), a revision proposal, and the two
    exits.  From REVISE they are the three signals, the two settlements and
    the two exits.  With a = E from ACTIVE and r = E from REVISE:
    a = r / 6 and r = (1 + a) / 7 + a / 7, so a = 1/40 and r = 3/20.
    """
    active, revise = _state(EM.ACTIVE), _state(EM.REVISE)
    assert _kinds(REVISION_MODEL, active) == {
        "P", "X", "A", "Rp", "ExOwn", "ExOther",
    }  # fmt: skip
    assert _kinds(REVISION_MODEL, revise) == {
        "P", "X", "A", "Ra", "Rr", "ExOwn", "ExOther",
    }  # fmt: skip
    assert path_counts(REVISION_MODEL, active).revisions == Fraction(1, 40)
    assert path_counts(REVISION_MODEL, revise).revisions == Fraction(3, 20)


def test_a_settled_revision_is_an_activation_or_a_rejection() -> None:
    steps = REVISION_MODEL.steps(_state(EM.REVISE))
    settled = {
        step.event: step.state
        for step in steps
        if Event(K.REVISION_SETTLED) in step.also
    }
    assert settled == {
        ConsentEvent(ConsentKind.REVISION_ACTIVATED): _state(
            EM.ACTIVE, revision=RevisionOutcome.ACTIVATED
        ),
        ConsentEvent(ConsentKind.REVISION_REJECTED): _state(
            EM.ACTIVE, revision=RevisionOutcome.REJECTED
        ),
    }


@pytest.fixture(scope="module", params=["seated", "stub"])
def invitee_model(request: pytest.FixtureRequest) -> ConsentModel:
    return {"seated": SEATED_INVITEE_MODEL, "stub": STUB_INVITEE_MODEL}[
        request.param
    ]


def test_a_counted_invite_is_answered_two_times_in_three(
    invitee_model: ConsentModel,
) -> None:
    """From INVITED the PEC table allows AGREE, DECLINE and TIME_OUT.

    Each is one step and two are answers, so every counted Invite is
    answered with chance 2/3 however the rest of the model runs.
    """
    counts = path_counts(invitee_model)
    assert counts.answered > 0
    assert counts.answered_share == Fraction(2, 3)


def test_the_answered_share_is_two_thirds_from_every_state(
    invitee_model: ConsentModel,
) -> None:
    values = path_count_values(invitee_model)
    states = reachable_states(invitee_model)
    assert len(states) > len(reachable_states(ONE_VENDOR_CORE_MODEL))
    assert all(
        values.at(state)[0] == 2 * values.at(state)[1] for state in states
    )


def test_the_invitee_never_changes_the_revision_count() -> None:
    expected = path_counts(REVISION_MODEL).revisions
    assert expected == Fraction(7, 920)
    assert path_counts(SEATED_INVITEE_MODEL).revisions == expected
    assert path_counts(STUB_INVITEE_MODEL).revisions == expected


def _same_baseline(model: ConsentModel, before: Event, after: Event) -> bool:
    """Whether ``before ≺ after`` has the one-vendor model's baseline on *model*."""
    on_model: OrderingQuery[WalkEvent] = ordering(before, after)
    return frequency(model, on_model) == frequency(
        ONE_VENDOR_MODEL, ordering(before, after)
    )


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (Event(K.EMBARGO_START), Event(K.P)),
        (Event(K.EXIT_OWN_TERMS), Event(K.P)),
        (Event(K.F, 1), Event(K.EXIT_OWN_TERMS)),
    ],
    ids=["E<P", "ExOwn<P", "F1<ExOwn"],
)
def test_the_revision_split_leaves_the_embargo_baselines_as_they_are(
    before: Event, after: Event
) -> None:
    """The split adds states, not chances.

    A revision state has the exits of an active one, so a settlement that
    returns to ACTIVE changes how long the walk stays, not where it ends.
    """
    assert _same_baseline(REVISION_MODEL, before, after)


def test_the_invitee_leaves_an_embargo_baseline_as_it_is() -> None:
    """The invitee's steps never change the joint state."""
    assert _same_baseline(
        SEATED_INVITEE_MODEL, Event(K.EXIT_OWN_TERMS), Event(K.P)
    )


def test_a_proposal_invites_a_seated_invitee_and_its_start_keeps_the_invite() -> (
    None
):
    model = SEATED_INVITEE_MODEL
    proposed = replay(model, [Event(K.EMBARGO_PROPOSED)])
    assert proposed.state.invitee == Invitee(Join.JOINED, pending=PEC.INVITED)
    started = replay(
        model, [Event(K.EMBARGO_PROPOSED), _start(model, proposed.state)]
    )
    assert started.state.base.em is EM.ACTIVE
    assert started.state.invitee == Invitee(Join.JOINED, active=PEC.INVITED)


def test_a_rejected_proposal_drops_its_open_invite_uncounted() -> None:
    model = SEATED_INVITEE_MODEL
    step_refs = [Event(K.EMBARGO_PROPOSED), Event(K.EMBARGO_REJECTED)]
    prefix = replay(model, step_refs)
    assert prefix.state.invitee == Invitee(Join.JOINED)
    marked = [
        e
        for events in prefix.history
        for e in events
        if isinstance(e, ConsentEvent)
    ]
    assert marked == []


@pytest.mark.parametrize(
    ("trigger", "after", "marker"),
    [
        (ConsentKind.AGREE, PEC.AGREED, ConsentKind.ANSWERED),
        (ConsentKind.DECLINE, PEC.DECLINED, ConsentKind.ANSWERED),
        (ConsentKind.TIME_OUT, PEC.TIMED_OUT, ConsentKind.TIMED_OUT),
    ],
)
def test_each_way_an_open_invite_ends_is_marked_for_its_count(
    trigger: ConsentKind, after: PEC, marker: ConsentKind
) -> None:
    state = _state(EM.PROPOSED, Invitee(Join.JOINED, pending=PEC.INVITED))
    (step,) = [
        s
        for s in SEATED_INVITEE_MODEL.steps(state)
        if s.event == ConsentEvent(trigger, Row.PENDING)
    ]
    assert step.state.invitee == Invitee(Join.JOINED, pending=after)
    assert step.also == {ConsentEvent(marker, Row.PENDING)}


def test_a_late_answer_or_a_changed_one_is_not_counted() -> None:
    state = _state(EM.ACTIVE, Invitee(Join.JOINED, active=PEC.TIMED_OUT))
    late = [
        s
        for s in SEATED_INVITEE_MODEL.steps(state)
        if isinstance(s.event, ConsentEvent)
    ]
    assert {s.event.kind for s in late} == {
        ConsentKind.AGREE,
        ConsentKind.DECLINE,
    }
    assert all(not s.also for s in late)


def test_an_open_stub_is_reissued_with_a_deadline_when_an_embargo_starts() -> (
    None
):
    model = STUB_INVITEE_MODEL
    proposed = replay(model, [Event(K.EMBARGO_PROPOSED)])
    prefix = replay(
        model, [Event(K.EMBARGO_PROPOSED), _start(model, proposed.state)]
    )
    assert prefix.state.invitee == Invitee(Join.INVITED, active=PEC.INVITED)
    kinds = {str(s.event) for s in model.steps(prefix.state)}
    assert {"J", "Jr", "St[active]"} <= kinds


def test_an_invitee_proposal_waits_until_it_joins() -> None:
    model = STUB_INVITEE_MODEL
    proposed = replay(model, [Event(K.EMBARGO_PROPOSED)])
    assert proposed.state.invitee == Invitee(Join.INVITED)
    (join,) = [
        s
        for s in model.steps(proposed.state)
        if s.event == ConsentEvent(ConsentKind.JOIN)
    ]
    assert join.state.invitee == Invitee(Join.JOINED, pending=PEC.INVITED)
    assert not join.also


def test_joining_under_a_reissued_stub_answers_it() -> None:
    state = _state(EM.ACTIVE, Invitee(Join.INVITED, active=PEC.INVITED))
    by_event = {s.event: s for s in STUB_INVITEE_MODEL.steps(state)}
    join = by_event[ConsentEvent(ConsentKind.JOIN)]
    refuse = by_event[ConsentEvent(ConsentKind.REFUSE)]
    assert join.state.invitee == Invitee(Join.JOINED, active=PEC.AGREED)
    assert join.also == {ConsentEvent(ConsentKind.ANSWERED, Row.ACTIVE)}
    assert refuse.state.invitee == Invitee(Join.REFUSED)
    assert refuse.also == {ConsentEvent(ConsentKind.ANSWERED, Row.ACTIVE)}


def test_an_exit_drops_every_row_and_a_refused_invitee_has_no_steps() -> None:
    state = _state(
        EM.REVISE,
        Invitee(Join.JOINED, active=PEC.AGREED, pending=PEC.INVITED),
    )
    (exit_,) = [
        s
        for s in SEATED_INVITEE_MODEL.steps(state)
        if s.event == Event(K.EXIT_OWN_TERMS)
    ]
    assert exit_.state.invitee == Invitee(Join.JOINED)
    refused = _state(EM.ACTIVE, Invitee(Join.REFUSED))
    assert not any(
        isinstance(s.event, ConsentEvent)
        for s in STUB_INVITEE_MODEL.steps(refused)
    )


def test_a_forced_step_blocks_the_invitee() -> None:
    """Public awareness before the vendor knows forces V next (vP)."""
    model = SEATED_INVITEE_MODEL
    forced = replay(model, [Event(K.P)])
    assert {str(s.event) for s in model.steps(forced.state)} == {"V_1"}


def test_an_invitee_must_start_with_no_row() -> None:
    with pytest.raises(ValueError, match="no consent row"):
        ConsentModel(ONE_VENDOR_MODEL, Invitee(Join.JOINED, active=PEC.AGREED))


def test_no_counted_invite_has_no_share() -> None:
    assert (
        PathCounts(Fraction(0), Fraction(0), Fraction(1)).answered_share
        is None
    )
    assert path_counts(REVISION_MODEL).answered_share is None


def _after(
    model: ConsentModel, state: ConsentState, event: Event | ConsentEvent
) -> ConsentState:
    (step,) = [s for s in model.steps(state) if s.event == event]
    return step.state


def test_an_exit_drops_a_reissued_stub_s_row() -> None:
    state = _state(EM.ACTIVE, Invitee(Join.INVITED, active=PEC.INVITED))
    after = _after(STUB_INVITEE_MODEL, state, Event(K.EXIT_OTHER))
    assert after.invitee == Invitee(Join.INVITED)


def test_one_of_several_proposals_starting_keeps_the_others_row() -> None:
    state = _state(EM.PROPOSED, Invitee(Join.JOINED, pending=PEC.AGREED))
    (step,) = [
        s
        for s in SEATED_INVITEE_MODEL.steps(state)
        if s.state.base.em is EM.REVISE
    ]
    assert step.state.invitee == Invitee(
        Join.JOINED, active=PEC.AGREED, pending=PEC.AGREED
    )


@pytest.mark.parametrize(
    ("settlement", "invitee"),
    [
        (
            ConsentKind.REVISION_ACTIVATED,
            Invitee(Join.JOINED, active=PEC.INVITED),
        ),
        (
            ConsentKind.REVISION_REJECTED,
            Invitee(Join.JOINED, active=PEC.AGREED),
        ),
    ],
)
def test_a_settled_revision_changes_the_invitee_s_rows(
    settlement: ConsentKind, invitee: Invitee
) -> None:
    state = _state(
        EM.REVISE,
        Invitee(Join.JOINED, active=PEC.AGREED, pending=PEC.INVITED),
    )
    after = _after(SEATED_INVITEE_MODEL, state, ConsentEvent(settlement))
    assert after.invitee == invitee


def test_a_revision_reissues_an_open_stub_only_when_activated() -> None:
    """The stub's deadline lapsed under the old terms, a state the walk reaches."""
    state = _state(EM.REVISE, Invitee(Join.INVITED, active=PEC.TIMED_OUT))
    activated = _after(
        STUB_INVITEE_MODEL,
        state,
        ConsentEvent(ConsentKind.REVISION_ACTIVATED),
    )
    rejected = _after(
        STUB_INVITEE_MODEL,
        state,
        ConsentEvent(ConsentKind.REVISION_REJECTED),
    )
    assert activated.invitee == Invitee(Join.INVITED, active=PEC.INVITED)
    assert rejected.invitee == Invitee(Join.INVITED, active=PEC.TIMED_OUT)


def test_an_open_stub_holds_a_row_exactly_while_an_embargo_is_in_force() -> (
    None
):
    """The invariant the join step relies on (CM-11-001, CM-11-016)."""
    stubs = [
        state
        for state in reachable_states(STUB_INVITEE_MODEL)
        if state.invitee is not None and state.invitee.join is Join.INVITED
    ]
    assert stubs
    assert all(
        (state.invitee.active is None)
        == (state.base.em not in EM_EMBARGO_ACTIVE)
        for state in stubs
        if state.invitee is not None
    )


def test_a_reissued_stub_times_out_and_a_late_join_is_not_counted() -> None:
    state = _state(EM.ACTIVE, Invitee(Join.INVITED, active=PEC.INVITED))
    (timeout,) = [
        s
        for s in STUB_INVITEE_MODEL.steps(state)
        if s.event == ConsentEvent(ConsentKind.TIME_OUT, Row.ACTIVE)
    ]
    assert timeout.state.invitee == Invitee(Join.INVITED, active=PEC.TIMED_OUT)
    assert timeout.also == {ConsentEvent(ConsentKind.TIMED_OUT, Row.ACTIVE)}
    (late,) = [
        s
        for s in STUB_INVITEE_MODEL.steps(timeout.state)
        if s.event == ConsentEvent(ConsentKind.JOIN)
    ]
    assert late.state.invitee == Invitee(Join.JOINED, active=PEC.AGREED)
    assert not late.also


def test_joining_with_no_embargo_gives_no_row() -> None:
    joined = _after(
        STUB_INVITEE_MODEL,
        STUB_INVITEE_MODEL.initial,
        ConsentEvent(ConsentKind.JOIN),
    )
    assert joined.invitee == Invitee(Join.JOINED)


def test_the_page_table_has_a_row_for_each_model() -> None:
    table = consent_model_table()
    rows = [line for line in table.splitlines() if line.startswith("| ")]
    assert len(rows) == 1 + 4
    assert sum("2/3" in row for row in rows) == 2
    assert all("7/920" in row for row in rows[2:])


def test_each_extension_adds_states_and_the_invitee_widens_the_cycles() -> (
    None
):
    """The size claims of ``path_preference_chance.md``."""
    sizes = [
        model_size(ONE_VENDOR_CORE_MODEL),
        *(
            model_size(m)
            for m in (REVISION_MODEL, SEATED_INVITEE_MODEL, STUB_INVITEE_MODEL)
        ),
    ]
    states = [size.states for size in sizes]
    assert states == sorted(set(states))
    assert sizes[2].largest_cycle > sizes[1].largest_cycle


@pytest.mark.parametrize(
    "model",
    [REVISION_MODEL, SEATED_INVITEE_MODEL, STUB_INVITEE_MODEL],
    ids=["revision", "seated", "stub"],
)
def test_a_settlement_mark_lasts_one_step(model: ConsentModel) -> None:
    """A settlement reaches ACTIVE, where no revision settles, so every step
    from a marked state, the invitee's steps included, clears the mark."""
    marked = [
        state
        for state in reachable_states(model)
        if state.revision is not None
    ]
    assert marked
    assert all(model.steps(state) for state in marked)
    assert all(
        step.state.revision is None
        for state in marked
        for step in model.steps(state)
    )
