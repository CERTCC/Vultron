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

"""The states a ledger has reached at its last entry (``derive_case``), and
at each entry (``derive_case_steps``)."""

import pytest

from test.measure.history.builders import (
    CM,
    EMBARGO,
    EMBARGO_2,
    INVITEE,
    OWNER,
    REPORTER,
    VENDOR,
    Ledger,
    embargo,
    ended_embargo,
    participant,
    publish,
    seat_vendor,
    status,
)
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.rm import RM
from vultron.errors import VultronInvalidStateTransitionError
from vultron.measure.history import (
    RM_EVENT_KINDS,
    CaseEventKind,
    ParticipantRoles,
    ReachedParticipant,
    ReachedState,
    derive_case,
    derive_case_steps,
)

_S = EmbargoRegisterStatus


def _reached(ledger: Ledger) -> ReachedState:
    return derive_case(ledger.case_ledger())[1]


def _propose(ledger: Ledger, embargo_id: str = EMBARGO_2) -> int:
    return ledger.add(
        "invite_to_embargo_on_case", "Invite", REPORTER, embargo(embargo_id)
    )


def test_a_joined_participant_reaches_the_state_of_its_last_rm_event() -> None:
    """The reached state and the events come from one walk, so they agree."""
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(
        VENDOR, status("v-v", VENDOR, "VALID", vf="Vf", roles=("VENDOR",))
    )
    history, reached = derive_case(ledger.case_ledger())
    by_kind: dict[CaseEventKind, RM] = {
        kind: rm for rm, kind in RM_EVENT_KINDS.items()
    }
    for reached_one in reached.participants:
        rm_events = [
            e
            for e in history.for_participant(reached_one.participant)
            if e.kind in by_kind
        ]
        assert reached_one.rm is by_kind[rm_events[-1].kind]


def test_each_participant_keeps_the_last_state_it_reached() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(
        VENDOR, status("v-v", VENDOR, "VALID", vf="Vf", roles=("VENDOR",))
    )
    reached = _reached(ledger)
    assert [p.participant for p in reached.participants] == [
        CM,
        OWNER,
        REPORTER,
        VENDOR,
    ]
    vendor = reached.for_participant(VENDOR)
    assert vendor == ReachedParticipant(
        participant=VENDOR,
        rm=RM.VALID,
        vf=CS_vf.Vf,
        roles=("VENDOR",),
        joined=True,
    )
    manager = reached.for_participant(CM)
    assert manager is not None
    assert manager.rm is RM.ACCEPTED
    assert reached.for_participant("urn:unknown") is None


@pytest.mark.spec("CEH-04-015")
def test_a_state_behind_the_one_reached_is_not_reached() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.add_status(OWNER, status("owner-v", OWNER, "VALID"))
    ledger.add_status(OWNER, status("owner-r2", OWNER, "RECEIVED"))
    owner = _reached(ledger).for_participant(OWNER)
    assert owner is not None
    assert owner.rm is RM.VALID


@pytest.mark.spec("CEH-04-010")
def test_an_inert_invitee_reaches_its_state_without_a_case_event() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.seat(
        participant(
            INVITEE,
            [status("inv-r", INVITEE, "RECEIVED")],
            roles=("VENDOR",),
            joined=False,
        )
    )
    ledger.add_status(INVITEE, status("inv-c", INVITEE, "CLOSED"))
    history, reached = derive_case(ledger.case_ledger())
    assert history.for_participant(INVITEE) == []
    invitee = reached.for_participant(INVITEE)
    assert invitee is not None
    assert (invitee.rm, invitee.joined) == (RM.CLOSED, False)


def test_the_case_reaches_the_public_state_it_adopts() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    publish(ledger, "Pxa")
    reached = _reached(ledger)
    assert reached.pxa is CS_pxa.Pxa
    assert reached.model_dump(mode="json")["pxa"] == "Pxa"


def test_the_genesis_register_is_carried() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    reached = _reached(ledger)
    assert reached.embargo_register == {EMBARGO: _S.ACTIVE}
    assert reached.em() is EM.ACTIVE


def test_no_embargo_is_em_none() -> None:
    ledger = Ledger()
    ledger.genesis([], with_embargo=False)
    assert _reached(ledger).em() is EM.NONE


def test_a_proposal_with_no_embargo_in_force_is_proposed() -> None:
    ledger = Ledger()
    ledger.genesis([], with_embargo=False)
    _propose(ledger)
    _propose(ledger)  # the CASE_MANAGER's fan-out of the one proposal
    reached = _reached(ledger)
    assert reached.embargo_register == {EMBARGO_2: _S.PROPOSED}
    assert reached.em() is EM.PROPOSED


def test_a_proposal_beside_the_embargo_in_force_is_revise() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger)
    assert _reached(ledger).em() is EM.REVISE


def test_an_activation_supersedes_the_embargo_in_force() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger)
    ledger.add("activate_embargo_on_case", "Add", OWNER, embargo(EMBARGO_2))
    reached = _reached(ledger)
    assert reached.embargo_register == {
        EMBARGO: _S.SUPERSEDED,
        EMBARGO_2: _S.ACTIVE,
    }
    assert reached.em() is EM.ACTIVE


def test_the_owners_rejection_closes_a_proposal() -> None:
    ledger = Ledger()
    ledger.genesis([], with_embargo=False)
    _propose(ledger)
    ledger.add(
        "reject_embargo_proposal_on_case", "Reject", OWNER, embargo(EMBARGO_2)
    )
    reached = _reached(ledger)
    assert reached.embargo_register == {EMBARGO_2: _S.REJECTED}
    assert reached.em() is EM.NONE


def test_an_undone_invitation_cancels_its_proposal() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger)
    ledger.add(
        "undo_invite_to_embargo_on_case",
        "Undo",
        CM,
        {"id": "urn:uuid:invite-2", "type": "Invite", "object": EMBARGO_2},
    )
    reached = _reached(ledger)
    assert reached.embargo_register[EMBARGO_2] is _S.CANCELLED
    assert reached.em() is EM.ACTIVE


def test_closing_an_unknown_or_settled_proposal_changes_nothing() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.add(
        "reject_embargo_proposal_on_case", "Reject", OWNER, embargo(EMBARGO)
    )
    ledger.add(
        "reject_embargo_proposal_on_case", "Reject", OWNER, embargo(EMBARGO_2)
    )
    assert _reached(ledger).embargo_register == {EMBARGO: _S.ACTIVE}


@pytest.mark.spec("CEH-04-005")
def test_a_termination_exits_and_cancels_every_open_proposal() -> None:
    """EP-08-004: termination cancels every proposal in the same step."""
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger)
    ledger.add(
        "terminate_embargo_on_case",
        "Update",
        OWNER,
        ended_embargo(cause={"kind": "OTHER"}),
    )
    reached = _reached(ledger)
    assert reached.embargo_register == {
        EMBARGO: _S.TERMINATED,
        EMBARGO_2: _S.CANCELLED,
    }
    assert reached.em() is EM.EXITED


def test_a_carried_register_never_reopens_a_final_entry() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.add(
        "terminate_embargo_on_case",
        "Update",
        OWNER,
        ended_embargo(cause={"kind": "OTHER"}),
    )
    ledger.add(
        "announce_vulnerability_case",
        "Announce",
        CM,
        {
            "id": "urn:uuid:case-1",
            "type": "VulnerabilityCase",
            "embargoRegister": [
                {**embargo(), "status": "PROPOSED"},
                {**embargo(EMBARGO_2), "status": "PROPOSED"},
            ],
        },
    )
    assert _reached(ledger).embargo_register == {
        EMBARGO: _S.TERMINATED,
        EMBARGO_2: _S.PROPOSED,
    }


def test_a_register_breaking_its_invariants_has_no_em() -> None:
    reached = ReachedState(
        embargo_register={EMBARGO: _S.ACTIVE, EMBARGO_2: _S.TERMINATED}
    )
    with pytest.raises(VultronInvalidStateTransitionError):
        reached.em()


def test_a_participant_is_listed_once() -> None:
    with pytest.raises(ValueError, match="more than once"):
        ReachedState(
            participants=[
                ReachedParticipant(participant=VENDOR),
                ReachedParticipant(participant=VENDOR),
            ]
        )


def test_roles_are_sorted_and_listed_once() -> None:
    with pytest.raises(ValueError, match="sorted"):
        ReachedParticipant(participant=VENDOR, roles=("VENDOR", "DEPLOYER"))


def test_a_stale_carried_status_never_moves_an_entry_back() -> None:
    """A later snapshot still listing the embargo as proposed."""
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger)
    ledger.add("activate_embargo_on_case", "Add", OWNER, embargo(EMBARGO_2))
    ledger.add(
        "announce_vulnerability_case",
        "Announce",
        CM,
        {
            "id": "urn:uuid:case-1",
            "type": "VulnerabilityCase",
            "embargoRegister": [
                {**embargo(), "status": "ACTIVE"},
                {**embargo(EMBARGO_2), "status": "PROPOSED"},
            ],
        },
    )
    reached = _reached(ledger)
    assert reached.embargo_register == {
        EMBARGO: _S.SUPERSEDED,
        EMBARGO_2: _S.ACTIVE,
    }
    assert reached.em() is EM.ACTIVE


def test_an_activation_never_reopens_a_rejected_proposal() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    _propose(ledger)
    ledger.add(
        "reject_embargo_proposal_on_case", "Reject", OWNER, embargo(EMBARGO_2)
    )
    ledger.add("activate_embargo_on_case", "Add", OWNER, embargo(EMBARGO_2))
    reached = _reached(ledger)
    assert reached.embargo_register == {
        EMBARGO: _S.ACTIVE,
        EMBARGO_2: _S.REJECTED,
    }


def test_a_termination_of_an_unrecorded_embargo_records_it_ended() -> None:
    """A merge missing the activation still ends the embargo."""
    ledger = Ledger()
    ledger.genesis([], with_embargo=False)
    ledger.add(
        "terminate_embargo_on_case",
        "Update",
        OWNER,
        ended_embargo(EMBARGO_2, cause={"kind": "OTHER"}),
    )
    assert _reached(ledger).embargo_register == {EMBARGO_2: _S.TERMINATED}


def test_a_role_given_up_is_no_longer_reached() -> None:
    """An ownership transfer restates the old owner's case roles without
    CASE_OWNER; its statuses still name the role it held."""
    ledger = Ledger()
    ledger.standard_genesis()
    ledger.add(
        "update_case_participant",
        "Update",
        CM,
        participant(OWNER, [], roles=("COORDINATOR",)),
    )
    owner = _reached(ledger).for_participant(OWNER)
    assert owner is not None
    assert owner.roles == ("COORDINATOR",)


def test_with_no_stated_case_roles_every_role_named_is_reached() -> None:
    ledger = Ledger()
    ledger.genesis([])
    ledger.add_status(
        VENDOR, status("v-r", VENDOR, "RECEIVED", vf="Vf", roles=("VENDOR",))
    )
    vendor = _reached(ledger).for_participant(VENDOR)
    assert vendor is not None
    assert vendor.roles == ("VENDOR",)


@pytest.mark.spec("CEH-04-003")
@pytest.mark.spec("CEH-04-004")
def test_a_vendor_and_deployer_reaches_its_fix_path_and_deployment() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf", deployer=True)
    ledger.add_status(
        VENDOR,
        status(
            "v-f",
            VENDOR,
            "RECEIVED",
            vf="VF",
            d="D",
            roles=("VENDOR", "DEPLOYER"),
        ),
    )
    vendor = _reached(ledger).for_participant(VENDOR)
    assert vendor is not None
    assert (vendor.vf, vendor.d) == (CS_vf.VF, CS_d.D)


def test_a_fix_path_behind_the_one_reached_is_not_reached() -> None:
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "VF")
    ledger.add_status(VENDOR, status("v-back", VENDOR, "RECEIVED", vf="Vf"))
    vendor = _reached(ledger).for_participant(VENDOR)
    assert vendor is not None
    assert vendor.vf is CS_vf.VF


def test_the_steps_hold_one_state_per_entry_and_end_where_the_case_does() -> (
    None
):
    ledger = Ledger()
    ledger.standard_genesis()
    seat_vendor(ledger, VENDOR, "Vf")
    ledger.add_status(VENDOR, status("v-v", VENDOR, "VALID", vf="Vf"))
    case_ledger = ledger.case_ledger()
    history, steps = derive_case_steps(case_ledger)
    assert len(steps) == len(case_ledger.rows)
    assert (history, steps[-1]) == derive_case(case_ledger)
    assert steps[0].for_participant(VENDOR) is None
    seated = steps[1].for_participant(VENDOR)
    assert seated is not None
    assert seated.rm is RM.RECEIVED
    validated = steps[2].for_participant(VENDOR)
    assert validated is not None
    assert validated.rm is RM.VALID


def test_a_ledger_with_no_row_reaches_the_starting_state() -> None:
    case_ledger = Ledger()
    case_ledger.standard_genesis()
    empty = case_ledger.case_ledger().model_copy(update={"rows": []})
    history, steps = derive_case_steps(empty)
    assert steps == []
    assert derive_case(empty) == (history, ReachedState())


@pytest.mark.spec("CEH-04-028")
def test_the_history_records_each_change_of_roles_or_joined_flag() -> None:
    """One record per change: the genesis seats three, an inert invitee is
    recorded unjoined, then joined once it accepts, and an ownership
    transfer records the old owner's new roles; an entry changing neither
    records nothing."""
    ledger = Ledger()
    genesis = ledger.standard_genesis()
    seated = ledger.seat(
        participant(
            INVITEE,
            [status("inv-r", INVITEE, "RECEIVED")],
            roles=("VENDOR",),
            joined=False,
        )
    )
    ledger.add_status(INVITEE, status("inv-v", INVITEE, "VALID"))
    joined = ledger.seat(
        participant(
            INVITEE,
            [],
            roles=("VENDOR",),
            joined=True,
        )
    )
    moved = ledger.add(
        "update_case_participant",
        "Update",
        CM,
        participant(OWNER, [], roles=("COORDINATOR",)),
    )
    history, steps = derive_case_steps(ledger.case_ledger())
    assert history.participant_roles == [
        ParticipantRoles(
            participant=CM, log_index=genesis, roles=("CASE_MANAGER",)
        ),
        ParticipantRoles(
            participant=OWNER, log_index=genesis, roles=("CASE_OWNER",)
        ),
        ParticipantRoles(
            participant=REPORTER, log_index=genesis, roles=("REPORTER",)
        ),
        ParticipantRoles(
            participant=INVITEE,
            log_index=seated,
            roles=("VENDOR",),
            joined=False,
        ),
        ParticipantRoles(
            participant=INVITEE, log_index=joined, roles=("VENDOR",)
        ),
        ParticipantRoles(
            participant=OWNER, log_index=moved, roles=("COORDINATOR",)
        ),
    ]
    last = steps[-1].for_participant(OWNER)
    assert last is not None
    assert last.roles == ("COORDINATOR",)
