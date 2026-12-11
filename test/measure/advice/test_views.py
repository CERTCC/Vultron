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

"""One case's goal-by-goal advice, judged once and viewed by whose options
are listed (ADR-0235): who holds each controller, each participant's view,
and the cases with nothing to judge.
"""

from __future__ import annotations

from collections.abc import Iterable

import pytest

from test.measure.advice.goal_pathologies import vendor_key
from test.measure.history.builders import (
    OWNER,
    REPORTER,
    VENDOR,
    VENDOR_2,
    Ledger,
    coordinating_vendor_ledger,
    seat_vendor,
    two_vendors_ledger,
)
from vultron.core.states.cs_invariants import CSEvent
from vultron.measure.advice import (
    COORDINATOR,
    NO_VENDOR,
    NOBODY,
    AdvisedJudgment,
    CaseGoals,
    Concern,
    NeededEvent,
    case_goals,
    compare_judgments,
    holds,
    judge_options,
    option_controller,
    option_label,
    participant_controller,
    vendor_controller,
    view_judgments,
    views,
)
from vultron.measure.baselines import (
    Event,
    EventKind,
    VendorDesideratum,
    ordered_cs_events,
    scope_desiderata,
)
from vultron.measure.history import derive_case
from vultron.measure.scoring import NotAJointStateError
from vultron.measure.standing import (
    DesideratumStatus,
    PECOption,
    StandingGap,
    StandingRecord,
    case_standing,
    standing_prefix,
)


def _goals(
    ledger: Ledger, unobservable: frozenset[CSEvent] = frozenset()
) -> CaseGoals:
    case = ledger.case_ledger()
    history, _ = derive_case(case)
    return case_goals(case_standing(case, unobservable), history)


@pytest.fixture(scope="module")
def two_vendors() -> CaseGoals:
    return _goals(two_vendors_ledger())


@pytest.mark.spec("SHD-03-021")
def test_each_participant_holds_its_vendor_and_the_coordinator_its_role(
    two_vendors: CaseGoals,
) -> None:
    assert dict(two_vendors.seats) == {
        OWNER: frozenset({participant_controller(OWNER), COORDINATOR}),
        VENDOR: frozenset(
            {participant_controller(VENDOR), vendor_controller(1)}
        ),
        VENDOR_2: frozenset(
            {participant_controller(VENDOR_2), vendor_controller(2)}
        ),
    }
    assert two_vendors.vendors == (VENDOR, VENDOR_2)
    assert two_vendors.holders(COORDINATOR) == (OWNER,)
    assert two_vendors.holders(vendor_controller(2)) == (VENDOR_2,)
    assert two_vendors.holders(NOBODY) == ()


def _events(options: Iterable[AdvisedJudgment]) -> set[Event]:
    """The joint-model events of *options*; an answer to an Invite has none."""
    return {
        a.option.event for a in options if not isinstance(a.option, PECOption)
    }


@pytest.mark.spec("SHD-03-019", "SHD-03-020")
def test_the_whole_case_lists_every_open_option_and_a_participant_its_own(
    two_vendors: CaseGoals,
) -> None:
    """The F_2 case of the maintainer's example: vendor 1's fix is ready
    and vendor 2's is not, so vendor 2's view and the whole case's list
    vendor 2's fix and vendor 1's view does not."""
    case = two_vendors.view()
    own = two_vendors.view(VENDOR_2)
    other = two_vendors.view(VENDOR)
    fix = Event(EventKind.F, 2)
    assert fix in _events(case.options)
    assert fix in _events(own.options)
    assert fix not in _events(other.options)
    assert sorted(option_label(a.option) for a in case.options) == sorted(
        option_label(j.option) for j in two_vendors.judgments
    )
    for actor, judgment in ((VENDOR, other), (VENDOR_2, own)):
        assert judgment.options
        assert all(
            option_controller(a.option) in two_vendors.seats[actor]
            for a in judgment.options
        )


@pytest.mark.spec("SHD-03-007", "SHD-03-019")
def test_each_view_is_the_judgements_view_from_the_same_point(
    two_vendors: CaseGoals,
) -> None:
    """Judging once and picking whose options are listed gives the advice
    ``judge_options`` gives for that view, on the whole case's desiderata."""
    case = case_standing(two_vendors_ledger().case_ledger())
    history, _ = derive_case(two_vendors_ledger().case_ledger())
    prefix = standing_prefix(case, history)
    assert prefix is not None
    assert two_vendors.view() == judge_options(prefix)
    for actor, seats in two_vendors.seats.items():
        assert two_vendors.view(actor) == judge_options(prefix, viewer=seats)
        assert two_vendors.view(actor).desiderata == (two_vendors.desiderata)


def test_a_participant_the_case_does_not_hold_has_no_view(
    two_vendors: CaseGoals,
) -> None:
    with pytest.raises(KeyError, match="not a participant"):
        two_vendors.view(REPORTER)


@pytest.mark.spec("SHD-03-018", "SHD-03-021")
def test_a_vendor_that_coordinates_holds_both_and_asks_only_others() -> None:
    """A vendor that owns the case takes the coordinator's options as well
    as its own, and is never asked to act in its own view."""
    goals = _goals(coordinating_vendor_ledger())
    assert goals.seats[VENDOR] == frozenset(
        {participant_controller(VENDOR), COORDINATOR, vendor_controller(1)}
    )
    assert goals.holders(COORDINATOR) == (VENDOR,)
    view = goals.view(VENDOR)
    kinds = {
        option_controller(a.option)
        for a in view.options
        if not isinstance(a.option, PECOption)
    }
    assert kinds == {COORDINATOR, vendor_controller(1)}
    asked = {
        ask.participant for a in view.options for ask in view.asks(a.option)
    }
    assert asked == {vendor_controller(2)}
    for advised in view.options:
        for needed in advised.judgment.needed:
            if needed.controller in goals.seats[VENDOR]:
                assert needed.concern(view.viewer) is Concern.IN_VIEW


def test_a_participant_with_no_controller_lists_no_option() -> None:
    """A reporter holds only its own controller, for its answers to its
    embargo Invites, and with none open it lists no option."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    goals = _goals(ledger)
    assert goals.seats[REPORTER] == frozenset(
        {participant_controller(REPORTER)}
    )
    assert goals.view(REPORTER).options == ()
    assert goals.view().options


def test_a_case_with_no_vendor_judges_nothing_and_says_why() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    goals = _goals(ledger)
    assert goals.unjudged == NO_VENDOR
    assert goals.judgments == ()
    assert goals.view().options == ()


def test_a_vendor_the_joint_model_cannot_place_judges_nothing_and_says_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(record: StandingRecord, history: object) -> None:
        raise NotAJointStateError(["vendor 1 stands nowhere"])

    monkeypatch.setattr(views, "standing_prefix", refuse)
    goals = _goals(two_vendors_ledger())
    assert goals.unjudged is not None
    assert "vendor 1 stands nowhere" in goals.unjudged
    assert goals.judgments == ()
    assert goals.seats


def test_a_record_with_a_gap_is_refused() -> None:
    history, _ = derive_case(two_vendors_ledger().case_ledger())
    gapped = StandingRecord(
        case_id=history.case_id,
        end_confirmed=False,
        gap=StandingGap(missing_log_indices=[1]),
    )
    with pytest.raises(ValueError, match="has a gap"):
        case_goals(gapped, history)


@pytest.mark.spec("SHD-03-017")
def test_a_desideratum_over_an_unobservable_event_is_unknown_in_every_option() -> (
    None
):
    goals = _goals(two_vendors_ledger(), frozenset({CSEvent.D}))
    assert goals.judgments
    for judgment in goals.judgments:
        for goal in judgment.goals:
            unseen = CSEvent.D in ordered_cs_events(
                vendor_key(goal.key).desideratum
            )
            assert (goal.state is DesideratumStatus.UNKNOWN) == unseen


def test_a_viewer_holds_its_one_controller_or_any_of_several() -> None:
    one, two = vendor_controller(1), vendor_controller(2)
    assert holds(None, one)
    assert holds(one, one)
    assert not holds(one, two)
    assert holds(frozenset({one, COORDINATOR}), COORDINATOR)
    assert not holds(frozenset({one, COORDINATOR}), two)
    assert not holds(frozenset(), one)
    needed = NeededEvent(
        VendorDesideratum(scope_desiderata()[0], 2),
        Event(EventKind.F, 2),
        Event(EventKind.P),
        two,
    )
    assert needed.concern(frozenset({two, COORDINATOR})) is Concern.IN_VIEW
    assert needed.concern(frozenset({one, COORDINATOR})) is Concern.OTHER


def test_judgments_on_other_desiderata_do_not_compare(
    two_vendors: CaseGoals,
) -> None:
    """A view refuses a judgment made on another case's desiderata."""
    with pytest.raises(ValueError, match="not judged on the case's"):
        view_judgments(two_vendors.desiderata[1:], two_vendors.judgments)
    with pytest.raises(ValueError, match="not judged on the case's"):
        compare_judgments(two_vendors.desiderata[1:], two_vendors.judgments)
