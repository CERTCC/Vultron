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

"""Each allowed option's change in expected desiderata outcome (AC-6, #6368)."""

import json
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

import pytest
from pydantic import ValidationError

from test.measure.history.builders import (
    CM,
    EMBARGO_2,
    OWNER,
    REPORTER,
    VENDOR,
    VENDOR_2,
    Ledger,
    embargo,
    ended_embargo,
    participant,
    publish,
    seat_unnotified_vendor,
    seat_vendor,
    status,
    two_vendors_ledger,
)
from vultron.core.states.cs import CS, CS_d, CS_pxa, CS_vf
from vultron.core.states.cs_invariants import CSEvent
from vultron.core.states.em import EM, EM_Trigger
from vultron.core.states.rm import RM
from vultron.demo.recordings.layout import RECORDINGS_DIR
from vultron.measure.baselines import (
    EmbargoEnd,
    Event,
    EventKind,
    JointState,
    VendorPath,
    WalkPrefix,
    vendor_desiderata,
)
from vultron.measure.history import derive_case
from vultron.measure.ledger import read_case_ledgers
from vultron.measure.sequences import case_state_sequences
from vultron.measure.standing import (
    CSOption,
    EMOption,
    NoJointStep,
    RMOption,
    ScoredOption,
    StandingGap,
    StandingRecord,
    case_prefix,
    case_standing,
    joint_step,
    standing_prefix,
)

_F_BEFORE_P = r"$\evF \prec \evP$"


def _vendor_case() -> Ledger:
    """The standard genesis, and a vendor aware at RM Received."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    return ledger


def _scored(
    record: StandingRecord, participant: str, name: str
) -> ScoredOption:
    (option,) = [
        m
        for m in record.options
        if m.option.participant == participant and m.option.name == name
    ]
    return option


def test_one_options_change_matches_a_hand_count() -> None:
    """Publication from Vfdpxa, the report at RM Received, takes ``F ≺ P``
    from 5/192 to 0.

    ``F ≺ P`` takes its chance from the one-vendor walk (ADR-0234), where a
    fix waits for the report to pass through Accepted (CSB-18-001's
    rationale): from Received the report must still be validated and
    accepted before the fix, so the chance is the walk's 5/192 rather than
    the 2021 report's 1/3.  Publishing now ends it at 0.
    """
    record = case_standing(_vendor_case().case_ledger())
    publication = _scored(record, VENDOR, "cs.public_becomes_aware")
    assert publication.changes is not None
    (change,) = [c for c in publication.changes if c.notation == _F_BEFORE_P]
    assert (change.vendor, change.other_vendor) == (VENDOR, None)
    assert change.change == Fraction(-5, 192)


def test_the_prefix_is_the_standing_in_the_joint_model() -> None:
    history, reached = derive_case(_vendor_case().case_ledger())
    sequences = case_state_sequences(history).sequences
    prefix = case_prefix(
        history,
        sequences,
        {p.participant: p.rm for p in reached.participants},
        reached.em(),
    )
    assert prefix is not None
    assert prefix.state.vendors == (
        VendorPath(RM.RECEIVED, CS_vf.Vf, CS_d.d, accepted=False),
    )
    assert (prefix.state.pxa, prefix.state.em) == (CS_pxa.pxa, EM.ACTIVE)
    assert prefix.history == (
        frozenset({Event(EventKind.EMBARGO_START)}),
        frozenset({Event(EventKind.V, 1)}),
    )


def test_a_case_with_no_vendor_has_no_prefix_and_no_numbers() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    history, reached = derive_case(ledger.case_ledger())
    assert case_prefix(history, [], {}, reached.em()) is None
    record = case_standing(ledger.case_ledger())
    assert record.options
    for option in record.options:
        assert option.changes is None
        assert option.unscored is not None
        assert option.advice or "no vendor" in option.unscored


def test_a_non_vendors_option_names_why_it_has_no_number() -> None:
    record = case_standing(_vendor_case().case_ledger())
    option = _scored(record, OWNER, "rm.validate")
    assert option.changes is None
    assert option.unscored is not None
    assert "changes no vendor's state" in option.unscored


@pytest.mark.spec("CRD-02-005")
def test_an_unobservable_event_s_own_option_has_a_reason_not_a_number() -> (
    None
):
    """A vendor's D may already have happened where D is unobservable."""
    ledger = two_vendors_ledger().case_ledger()
    record = case_standing(ledger, frozenset({CSEvent.D}))
    deploy = _scored(record, VENDOR, "cs.fix_is_deployed")
    assert deploy.changes is None
    assert deploy.unscored is not None
    assert "cannot observe D" in deploy.unscored
    assert _scored(case_standing(ledger), VENDOR, "cs.fix_is_deployed").changes


@pytest.mark.spec("CRD-02-005")
def test_an_option_that_shifts_a_desideratum_over_an_unseen_event_has_a_reason() -> (
    None
):
    """Publication from ``Vfdpxa`` changes ``D ≺ P``, so with D unobservable
    it carries the reason, while an option that changes nothing over D keeps
    its number."""
    ledger = _vendor_case().case_ledger()
    record = case_standing(ledger, frozenset({CSEvent.D}))
    publication = _scored(record, VENDOR, "cs.public_becomes_aware")
    assert publication.changes is None
    assert publication.unscored is not None
    assert "desiderata over D" in publication.unscored
    proposal = _scored(record, VENDOR, "em.propose")
    plain = _scored(case_standing(ledger), VENDOR, "em.propose")
    assert proposal == plain
    assert proposal.changes is not None


def test_an_option_that_keeps_every_state_is_advice_with_no_number() -> None:
    """A second proposal while one is open keeps EM at PROPOSED."""
    ledger = Ledger()
    ledger.genesis(
        [
            participant(
                OWNER,
                [status("owner-r", OWNER, "RECEIVED")],
                roles=("CASE_OWNER",),
            )
        ],
        with_embargo=False,
    )
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add(
        "invite_to_embargo_on_case", "Invite", REPORTER, embargo(EMBARGO_2)
    )
    record = case_standing(ledger.case_ledger())
    assert record.case is not None
    assert record.case.em is EM.PROPOSED
    advice = [m for m in record.options if m.advice]
    assert advice
    for option in advice:
        assert isinstance(option.option, EMOption)
        assert option.option.source is option.option.destination is EM.PROPOSED
        assert (option.changes, option.unscored) == (None, None)
    accept = [
        m
        for m in record.options
        if isinstance(m.option, EMOption)
        and m.option.trigger is EM_Trigger.ACCEPT
        and m.option.destination is EM.ACTIVE
    ]
    assert accept
    assert all(m.changes for m in accept)


def test_an_owners_end_before_any_fix_is_ready_is_an_other_exit() -> None:
    record = case_standing(_vendor_case().case_ledger())
    end = _scored(record, OWNER, "em.terminate")
    assert end.changes is not None
    (own_terms,) = [
        c for c in end.changes if c.notation == r"$\evExOwn \prec \evP$"
    ]
    # Ending the embargo otherwise rules out its exit on its own terms.
    assert own_terms.change < 0


def test_each_vendor_gets_its_own_changes_and_the_cross_vendor_ones() -> None:
    ledger = _vendor_case()
    seat_vendor(ledger, VENDOR_2, "Vf")
    record = case_standing(ledger.case_ledger())
    option = _scored(record, VENDOR, "cs.public_becomes_aware")
    assert option.changes is not None
    assert len(option.changes) == len(vendor_desiderata(2))
    assert {c.vendor for c in option.changes} == {VENDOR, VENDOR_2}
    crossed = {(c.vendor, c.other_vendor) for c in option.changes}
    assert (VENDOR, VENDOR_2) in crossed
    assert (VENDOR_2, VENDOR) in crossed


def test_an_exited_embargo_stands_at_the_cause_its_exit_records() -> None:
    ledger = _vendor_case()
    publish(ledger, "Pxa")
    ledger.add(
        "terminate_embargo_on_case",
        "Update",
        CM,
        ended_embargo(cause={"kind": "END_TIME_REACHED"}),
    )
    history, reached = derive_case(ledger.case_ledger())
    prefix = case_prefix(
        history,
        case_state_sequences(history).sequences,
        {p.participant: p.rm for p in reached.participants},
        reached.em(),
    )
    assert prefix is not None
    assert prefix.state.embargo_end is EmbargoEnd.OWN_TERMS
    assert prefix.history[-1] == frozenset(
        {Event(EventKind.EXIT), Event(EventKind.EXIT_OWN_TERMS)}
    )


def _exited_prefix(cause: str) -> JointState:
    """The joint state of a vendor case whose embargo ends early, for the
    recorded *cause*; every ending names one (ADR-0203)."""
    ledger = _vendor_case()
    ledger.add(
        "terminate_embargo_on_case",
        "Update",
        CM,
        ended_embargo(cause={"kind": cause}),
    )
    history, reached = derive_case(ledger.case_ledger())
    prefix = case_prefix(
        history,
        case_state_sequences(history).sequences,
        {p.participant: p.rm for p in reached.participants},
        reached.em(),
    )
    assert prefix is not None
    return prefix.state


@pytest.mark.parametrize(
    ("cause", "end"),
    [
        ("FIX_READY", EmbargoEnd.OWN_TERMS),
        ("FIX_DEPLOYED", EmbargoEnd.OWN_TERMS),
        ("THREAT_SIGNAL", EmbargoEnd.THREAT_SIGNAL),
        ("OTHER", EmbargoEnd.OTHER),
    ],
)
def test_an_early_exit_stands_at_what_its_recorded_cause_means(
    cause: str, end: EmbargoEnd
) -> None:
    """Fixes ready or deployed end an embargo on its own terms."""
    state = _exited_prefix(cause)
    assert (state.em, state.embargo_end) == (EM.EXITED, end)


def _terminate() -> EMOption:
    return EMOption(
        participant=OWNER,
        trigger=EM_Trigger.TERMINATE,
        source=EM.ACTIVE,
        destination=EM.EXITED,
    )


@pytest.mark.parametrize(
    ("vf", "end"),
    [(CS_vf.VF, EmbargoEnd.OWN_TERMS), (CS_vf.Vf, EmbargoEnd.OTHER)],
)
def test_an_owners_early_end_is_own_terms_once_every_fix_is_ready(
    vf: CS_vf, end: EmbargoEnd
) -> None:
    vendor = VendorPath(RM.ACCEPTED, vf, CS_d.d, accepted=True)
    prefix = WalkPrefix(JointState((vendor,), CS_pxa.pxa, EM.ACTIVE, None))
    step = joint_step(prefix, {VENDOR: 1}, _terminate())
    assert step.state.embargo_end is end


def test_an_option_the_joint_model_holds_no_step_for_says_why() -> None:
    vendor = VendorPath(RM.RECEIVED, CS_vf.Vf, CS_d.d, accepted=False)
    # pXa is ephemeral: publication must come next, so no RM option may.
    prefix = WalkPrefix(JointState((vendor,), CS_pxa.pXa, EM.NONE, None))
    validate = RMOption(
        participant=VENDOR, source=RM.RECEIVED, destination=RM.VALID
    )
    with pytest.raises(NoJointStep, match=r"allows no rm\.validate by"):
        joint_step(prefix, {VENDOR: 1}, validate)
    with pytest.raises(NoJointStep, match="changes no vendor's state"):
        joint_step(prefix, {}, validate)
    keep = EMOption(
        participant=OWNER,
        trigger=EM_Trigger.PROPOSE,
        source=EM.PROPOSED,
        destination=EM.PROPOSED,
    )
    with pytest.raises(NoJointStep, match="keeps the case's EM state"):
        joint_step(prefix, {VENDOR: 1}, keep)


def test_a_vendors_option_refused_from_an_ephemeral_state_says_so() -> None:
    ledger = _vendor_case()
    publish(ledger, "pXa")
    record = case_standing(ledger.case_ledger())
    option = _scored(record, VENDOR, "rm.validate")
    assert option.changes is None
    assert option.unscored is not None
    assert "allows no rm.validate" in option.unscored
    publication = _scored(record, VENDOR, "cs.public_becomes_aware")
    assert publication.changes


def test_a_public_case_offers_no_embargo_proposal() -> None:
    """Once public, no embargo is proposed that could never start."""
    ledger = Ledger()
    ledger.genesis(
        [
            participant(
                OWNER,
                [status("owner-r", OWNER, "RECEIVED")],
                roles=("CASE_OWNER",),
            )
        ],
        with_embargo=False,
    )
    seat_vendor(ledger, VENDOR, "Vf")
    unpublished = case_standing(ledger.case_ledger())
    assert [m for m in unpublished.options if m.option.name == "em.propose"]
    publish(ledger, "Pxa")
    record = case_standing(ledger.case_ledger())
    assert record.case is not None
    assert record.case.em is EM.NONE
    assert not [m for m in record.options if m.option.name == "em.propose"]


@pytest.mark.parametrize(
    "scenario",
    sorted(p.parent.name for p in RECORDINGS_DIR.glob("*/case-actor.jsonl")),
)
def test_every_vendor_and_em_option_of_a_recording_cut_short_is_scored(
    scenario: str, tmp_path: Path
) -> None:
    """Every 4th cut of every recording: a vendor's or an EM option changing
    state carries a number for every vendor desideratum.  The hand-built
    tests above hold the states a stride can step over."""
    path = RECORDINGS_DIR / scenario / "case-actor.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    for entries in range(1, len(lines) + 1, 4):
        cut = tmp_path / f"{entries}.jsonl"
        cut.write_text("\n".join(lines[:entries]) + "\n", encoding="utf-8")
        (ledger,) = read_case_ledgers([cut]).cases.values()
        record = case_standing(ledger)
        vendors = record.vendors
        for option in record.options:
            vendors_option = (
                option.option.participant in vendors
                or isinstance(option.option, EMOption)
            )
            if option.advice or not vendors or not vendors_option:
                continue
            assert option.changes is not None, (entries, option.option.name)
            assert len(option.changes) == len(vendor_desiderata(len(vendors)))


def test_a_scored_option_holds_a_number_or_a_reason() -> None:
    option = CSOption(
        participant=VENDOR,
        event=CSEvent.P,
        source=CS.Vfdpxa,
        destination=CS.VfdPxa,
    )
    with pytest.raises(ValidationError, match="changes or the reason"):
        ScoredOption(option=option)
    advice = EMOption(
        participant=VENDOR,
        trigger=EM_Trigger.PROPOSE,
        source=EM.PROPOSED,
        destination=EM.PROPOSED,
    )
    with pytest.raises(ValidationError, match="advice carries no number"):
        ScoredOption(option=advice, unscored="no")
    assert ScoredOption(option=advice).advice


@pytest.mark.spec("SHD-03-001")
def test_a_vendor_not_yet_notified_is_a_vendor_of_the_joint_model() -> None:
    """SHD-03-001: a scope is any vendor, notified or not."""
    ledger = _vendor_case()
    seat_unnotified_vendor(ledger, VENDOR_2)
    record = case_standing(ledger.case_ledger())
    assert record.vendors == [VENDOR, VENDOR_2]
    unnotified = record.for_participant(VENDOR_2)
    assert unnotified is not None
    assert unnotified.sequence is None
    notice = _scored(record, VENDOR_2, "rm.receive")
    assert notice.changes is not None
    assert {c.vendor for c in notice.changes} == {VENDOR, VENDOR_2}
    history, reached = derive_case(ledger.case_ledger())
    prefix = case_prefix(
        history,
        case_state_sequences(history).sequences,
        {p.participant: p.rm for p in reached.participants},
        reached.em(),
        [VENDOR_2],
    )
    assert prefix is not None
    assert prefix.state.vendors[1] == VendorPath(
        RM.START, CS_vf.vf, CS_d.d, accepted=False
    )


def test_a_case_whose_only_vendor_is_not_yet_notified_has_a_prefix() -> None:
    """No sequence places the case's public awareness, so the prefix takes
    it where the history records it, and the case's public state."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_unnotified_vendor(ledger, VENDOR)
    publish(ledger, "Pxa")
    history, reached = derive_case(ledger.case_ledger())
    prefix = case_prefix(history, [], {}, reached.em(), [VENDOR], reached.pxa)
    assert prefix is not None
    assert prefix.state.vendors == (
        VendorPath(RM.START, CS_vf.vf, CS_d.d, accepted=False),
    )
    assert prefix.state.pxa is CS_pxa.Pxa
    assert prefix.history[-1] == frozenset({Event(EventKind.P)})
    record = case_standing(ledger.case_ledger())
    assert record.vendors == [VENDOR]
    assert _scored(record, VENDOR, "rm.receive").changes is not None


def test_a_record_lists_each_vendor_once_and_only_participants() -> None:
    record = case_standing(_vendor_case().case_ledger())
    fields = {n: getattr(record, n) for n in type(record).model_fields}
    with pytest.raises(ValidationError, match="listed more than once"):
        StandingRecord.model_validate(fields | {"vendors": [VENDOR, VENDOR]})
    with pytest.raises(ValidationError, match="is not a participant"):
        StandingRecord.model_validate(fields | {"vendors": [VENDOR_2]})


def test_a_record_with_a_gap_holds_no_scored_option(tmp_path: Path) -> None:
    ledger = _vendor_case()
    publish(ledger, "Pxa")
    rows = ledger.entries[:1] + ledger.entries[2:]
    path: Path = tmp_path / "holed.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    (holed,) = read_case_ledgers([path]).cases.values()
    record = case_standing(holed)
    assert record.gap is not None
    assert record.options == []
    assert record.vendors == []


OTHER = "https://example.org/actors/other"


def test_a_participant_at_rm_start_that_is_no_vendor_is_no_vendor() -> None:
    """Only the Vendor role makes a not-yet-notified participant a vendor
    of the joint model; a reporter at RM Start is none."""
    ledger = _vendor_case()
    ledger.seat(
        participant(
            OTHER,
            [status("other-s", OTHER, "START")],
            roles=("REPORTER",),
        )
    )
    record = case_standing(ledger.case_ledger())
    assert record.vendors == [VENDOR]


def test_a_case_whose_vendors_are_all_unnotified_needs_its_public_state() -> (
    None
):
    """With no sequence to place P, X and A, the caller must give them."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_unnotified_vendor(ledger, VENDOR)
    history, reached = derive_case(ledger.case_ledger())
    with pytest.raises(ValueError, match="public state"):
        case_prefix(history, [], {}, reached.em(), [VENDOR])


@pytest.mark.parametrize(
    "ledger",
    [_vendor_case, two_vendors_ledger],
    ids=["one vendor", "two vendors"],
)
def test_the_records_prefix_is_the_point_its_options_are_scored_from(
    ledger: Callable[[], Ledger],
) -> None:
    """``standing_prefix`` gives the joint state ``case_standing`` scored
    each option from, with the record's vendor numbering."""
    case = ledger().case_ledger()
    history, reached = derive_case(case)
    record = case_standing(case)
    prefix = standing_prefix(record, history)
    sequences = case_state_sequences(history).sequences
    sequenced = {s.participant for s in sequences}
    unaware = [v for v in record.vendors if v not in sequenced]
    assert prefix == case_prefix(
        history,
        sequences,
        {p.participant: p.rm for p in reached.participants},
        reached.em(),
        unaware,
        reached.pxa,
    )
    assert prefix is not None
    assert len(prefix.state.vendors) == len(record.vendors)


def test_a_records_prefix_with_an_unnotified_vendor_numbers_it_last() -> None:
    ledger = _vendor_case()
    seat_unnotified_vendor(ledger, VENDOR_2)
    case = ledger.case_ledger()
    history, _ = derive_case(case)
    prefix = standing_prefix(case_standing(case), history)
    assert prefix is not None
    assert prefix.state.vendors[1] == VendorPath(
        RM.START, CS_vf.vf, CS_d.d, accepted=False
    )


def test_a_record_with_a_gap_has_no_prefix() -> None:
    history, _ = derive_case(_vendor_case().case_ledger())
    gapped = StandingRecord(
        case_id=history.case_id,
        end_confirmed=False,
        gap=StandingGap(missing_log_indices=[1]),
    )
    with pytest.raises(ValueError, match="has a gap"):
        standing_prefix(gapped, history)
