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
"""Where each part of a case's state lives (CM-03), and whether a case needs a
report (CM-05-002).

The case state model splits a case's state three ways (CM-03-001): Report
Management (RM) and the vendor fix and deployment (VFD) dimensions belong to
each participant (CM-03-002, CM-03-005), while the Embargo Management (EM)
state and the public, exploit and attack (PXA) dimensions belong to the case
(CM-03-003, CM-03-004).  Each test below moves one part through the
production writer for it and checks that the move lands where the
requirement puts it, and nowhere else:

* a participant's status is appended with
  :meth:`CaseParticipant.add_participant_status`;
* a case-level PXA move is appended with
  :meth:`VulnerabilityCase.append_case_status`;
* the EM state moves only through the case's embargo register
  (:meth:`VulnerabilityCase.apply_embargo_register_step`, ADR-0122).
"""

import pytest

from test.support.act_clock import ACT_AT
from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import activate, propose
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import (
    DDimension,
    PxaDimension,
    RmDimension,
    VfDimension,
)
from vultron.core.models.embargo_register import activation_changes
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.cs.transitions import PXA_Trigger, VF_Trigger
from vultron.core.states.em import EM
from vultron.core.states.participant_transitions import (
    participant_transition_violations,
)
from vultron.core.states.rm import RM, RM_Trigger
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
)

CASE_ID = "https://example.org/cases/cm-03"
ALICE = "https://example.org/actors/alice"
BOB = "https://example.org/actors/bob"
EMBARGO_ID = "https://example.org/cases/cm-03/embargoes/1"
REPORT_ID = "https://example.org/reports/cm-05"


def _status(
    roles: list[CVDRole],
    rm: RM,
    vf: CS_vf | None = None,
    d: CS_d | None = None,
) -> ParticipantStatus:
    return make(
        ParticipantStatus,
        context=CASE_ID,
        cvd_role=roles,
        rm=RmDimension(state=rm),
        vf=None if vf is None else VfDimension(state=vf),
        d=None if d is None else DDimension(state=d),
    )


def _participant(
    actor_id: str,
    roles: list[CVDRole],
    rm: RM,
    vf: CS_vf | None = None,
    d: CS_d | None = None,
) -> CaseParticipant:
    return make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/{actor_id.rsplit('/', 1)[-1]}",
        context=CASE_ID,
        attributed_to=actor_id,
        case_roles=roles,
        participant_statuses=[_status(roles, rm, vf, d)],
    )


def _case(*participants: CaseParticipant) -> VulnerabilityCase:
    return make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=CASE_OWNER_ID,
        vulnerability_reports=[REPORT_ID],
        case_participants=list(participants),
        actor_participant_index={
            str(p.attributed_to): p.id_ for p in participants
        },
    )


def _participant_of(case: VulnerabilityCase, actor_id: str) -> CaseParticipant:
    participant_id = case.actor_participant_index[actor_id]
    for participant in case.case_participants:
        if (
            isinstance(participant, CaseParticipant)
            and participant.id_ == participant_id
        ):
            return participant
    raise AssertionError(f"no participant held inline for {actor_id}")


def _advance(
    participant: CaseParticipant,
    *,
    rm: RM | None = None,
    vf: CS_vf | None = None,
    d: CS_d | None = None,
) -> None:
    """Append the participant's next status, after the production check.

    The move is first judged by the one evaluator every status writer calls
    (BTND-10-002), so the tests below only ever write a move the protocol
    admits.
    """
    current = participant.participant_status
    assert current is not None
    violations = participant_transition_violations(
        current_rm=current.rm.state,
        current_vf=None if current.vf is None else current.vf.state,
        current_d=None if current.d is None else current.d.state,
        current_pxa=CS_pxa.pxa,
        requested_rm=rm,
        requested_vf=vf,
        requested_d=d,
        actor_roles=participant.case_roles,
    )
    assert violations == [], violations
    participant.add_participant_status(
        _status(
            participant.case_roles,
            rm if rm is not None else current.rm.state,
            vf if vf is not None else (current.vf and current.vf.state),
            d if d is not None else (current.d and current.d.state),
        )
    )


def _rm(case: VulnerabilityCase, actor_id: str) -> RM:
    status = _participant_of(case, actor_id).participant_status
    assert status is not None
    return status.rm.state


def _vf(case: VulnerabilityCase, actor_id: str) -> CS_vf | None:
    status = _participant_of(case, actor_id).participant_status
    assert status is not None
    return None if status.vf is None else status.vf.state


def _d(case: VulnerabilityCase, actor_id: str) -> CS_d | None:
    status = _participant_of(case, actor_id).participant_status
    assert status is not None
    return None if status.d is None else status.d.state


# ---------------------------------------------------------------------------
# CM-03-001: three interacting state machines
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-03-001")
def test_each_of_the_three_machines_moves_without_moving_the_others() -> None:
    """RM, EM and CS each advance on their own record of the case.

    One RM move, one EM move and one CS (PXA) move are applied in turn, and
    after each one only that machine's state has changed.
    """
    case = _case(_participant(ALICE, [CVDRole.COORDINATOR], RM.RECEIVED))
    at = authored_at()

    def snapshot() -> tuple[RM, EM, CS_pxa]:
        return _rm(case, ALICE), case.em_state, case.current_status.pxa.state

    assert snapshot() == (RM.RECEIVED, EM.NONE, CS_pxa.pxa)

    _advance(_participant_of(case, ALICE), rm=RM.VALID)
    assert snapshot() == (RM.VALID, EM.NONE, CS_pxa.pxa)

    propose(case, EMBARGO_ID)
    assert snapshot() == (RM.VALID, EM.PROPOSED, CS_pxa.pxa)

    case.append_case_status(
        at, pxa=case.current_status.pxa.transition(PXA_Trigger.A)
    )
    assert snapshot() == (RM.VALID, EM.PROPOSED, CS_pxa.pxA)


@pytest.mark.spec("CM-03-001")
def test_each_machine_refuses_a_move_its_own_table_lacks() -> None:
    """Each machine is a real machine: it refuses a move it does not have.

    RM has no START → CLOSED edge, PXA has no P trigger from a public state,
    and the embargo register refuses to activate an embargo it never
    recorded, so EM cannot jump from NONE to ACTIVE.
    """
    with pytest.raises(VultronInvalidStateTransitionError):
        RmDimension(state=RM.START).transition(RM_Trigger.CLOSE)
    with pytest.raises(VultronInvalidStateTransitionError):
        PxaDimension(state=CS_pxa.Pxa).transition(PXA_Trigger.P)
    case = _case(_participant(ALICE, [CVDRole.COORDINATOR], RM.RECEIVED))
    with pytest.raises(VultronInvalidStateTransitionError):
        case.apply_embargo_register_step(
            activation_changes(
                case.embargo_register, EMBARGO_ID, start_time=ACT_AT
            )
        )
    assert case.em_state == EM.NONE


@pytest.mark.spec("CM-03-001")
def test_the_machines_interact_through_the_case() -> None:
    """A CS move changes what EM allows: public awareness ends eligibility.

    The machines are interacting, not merely parallel: a case whose PXA
    state shows public awareness is no longer embargo-eligible (EMB-01-002).
    """
    case = _case(_participant(ALICE, [CVDRole.COORDINATOR], RM.RECEIVED))
    assert case.current_status.pxa.is_embargo_eligible()

    case.append_case_status(
        authored_at(),
        pxa=case.current_status.pxa.transition(PXA_Trigger.P),
    )

    assert not case.current_status.pxa.is_embargo_eligible()


# ---------------------------------------------------------------------------
# CM-03-002: RM is participant-specific
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-03-002")
def test_one_participants_rm_move_leaves_anothers_rm_alone() -> None:
    """Two participants hold different RM states in one case at once.

    Alice validates the report while Bob has only received it; Bob's RM
    state stays RECEIVED.
    """
    case = _case(
        _participant(ALICE, [CVDRole.COORDINATOR], RM.RECEIVED),
        _participant(BOB, [CVDRole.COORDINATOR], RM.RECEIVED),
    )

    _advance(_participant_of(case, ALICE), rm=RM.VALID)

    assert _rm(case, ALICE) == RM.VALID
    assert _rm(case, BOB) == RM.RECEIVED


@pytest.mark.spec("CM-03-002")
def test_the_case_holds_no_rm_state_of_its_own() -> None:
    """RM lives only on a participant's status, never on the case's status.

    A case-level status write cannot carry an RM state, so there is no
    shared RM state for one participant's move to overwrite.
    """
    assert "rm" in ParticipantStatus.model_fields
    assert "rm" not in CaseStatus.model_fields
    case = _case(_participant(ALICE, [CVDRole.COORDINATOR], RM.RECEIVED))
    with pytest.raises(VultronValidationError, match="rm names no"):
        case.append_case_status(authored_at(), rm=RmDimension(state=RM.VALID))


# ---------------------------------------------------------------------------
# CM-03-003: EM is tracked at the case level, in CaseStatus
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-03-003")
def test_the_case_status_carries_the_collective_em_state() -> None:
    """The case's ``CaseStatus`` tracks EM as the register moves it.

    Proposing and then activating an embargo moves the EM state on the
    case's current status from NONE to PROPOSED to ACTIVE.
    """
    case = _case(
        _participant(ALICE, [CVDRole.COORDINATOR], RM.ACCEPTED),
        _participant(BOB, [CVDRole.COORDINATOR], RM.ACCEPTED),
    )
    assert case.current_status.em.state == EM.NONE

    propose(case, EMBARGO_ID)
    assert case.current_status.em.state == EM.PROPOSED

    activate(case, EMBARGO_ID)
    assert case.current_status.em.state == EM.ACTIVE


@pytest.mark.spec("CM-03-003")
def test_em_is_one_case_fact_not_a_per_participant_state() -> None:
    """No participant's status carries an EM state of its own.

    The embargo's state is one answer for the whole case; each
    participant's agreement lives in its consent row (CM-10-001), not in a
    second EM state.
    """
    assert "em" in CaseStatus.model_fields
    assert "em" not in ParticipantStatus.model_fields
    case = _case(
        _participant(ALICE, [CVDRole.COORDINATOR], RM.ACCEPTED),
        _participant(BOB, [CVDRole.COORDINATOR], RM.ACCEPTED),
    )
    activate(case, EMBARGO_ID)
    for actor_id in (ALICE, BOB):
        status = _participant_of(case, actor_id).participant_status
        assert status is not None
        assert "em" not in status.model_dump()


# ---------------------------------------------------------------------------
# CM-03-004: PXA is participant-agnostic
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-03-004")
def test_a_pxa_move_is_one_change_to_the_case_for_every_participant() -> None:
    """Public awareness is recorded once, on the case, for all participants.

    The case-level move leaves every participant's own status history
    untouched: no participant holds a PXA state that could disagree.
    """
    case = _case(
        _participant(ALICE, [CVDRole.COORDINATOR], RM.ACCEPTED),
        _participant(BOB, [CVDRole.COORDINATOR], RM.ACCEPTED),
    )
    histories_before = {
        actor_id: list(_participant_of(case, actor_id).participant_statuses)
        for actor_id in (ALICE, BOB)
    }

    case.append_case_status(
        authored_at(), pxa=case.current_status.pxa.transition(PXA_Trigger.P)
    )

    assert case.current_status.pxa.state == CS_pxa.Pxa
    for actor_id, before in histories_before.items():
        assert _participant_of(case, actor_id).participant_statuses == before


@pytest.mark.spec("CM-03-004")
def test_no_participant_status_holds_a_pxa_state_of_its_own() -> None:
    """PXA is a field of the case's status only, not of a participant's."""
    assert "pxa" in CaseStatus.model_fields
    assert "pxa" not in ParticipantStatus.model_fields


# ---------------------------------------------------------------------------
# CM-03-005: VFD is participant-specific
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-03-005")
def test_one_vendors_fix_readiness_is_not_another_vendors() -> None:
    """Alice's fix-ready move leaves Bob, another vendor, at Vf."""
    vendor = [CVDRole.VENDOR]
    case = _case(
        _participant(ALICE, vendor, RM.ACCEPTED, vf=CS_vf.Vf),
        _participant(BOB, vendor, RM.ACCEPTED, vf=CS_vf.Vf),
    )

    _advance(
        _participant_of(case, ALICE),
        vf=VfDimension(state=CS_vf.Vf).transition(VF_Trigger.F).state,
    )

    assert _vf(case, ALICE) == CS_vf.VF
    assert _vf(case, BOB) == CS_vf.Vf


@pytest.mark.spec("CM-03-005")
def test_one_deployers_deployment_is_not_another_deployers() -> None:
    """Alice's fix deployment leaves Bob, another deployer, at d."""
    deployer = [CVDRole.DEPLOYER]
    case = _case(
        _participant(ALICE, deployer, RM.ACCEPTED, d=CS_d.d),
        _participant(BOB, deployer, RM.ACCEPTED, d=CS_d.d),
    )

    _advance(_participant_of(case, ALICE), d=CS_d.D)

    assert _d(case, ALICE) == CS_d.D
    assert _d(case, BOB) == CS_d.d


@pytest.mark.spec("CM-03-005")
def test_the_case_status_holds_no_vfd_state() -> None:
    """VF and D live on a participant's status only (ADR-0075)."""
    for dimension in ("vf", "d"):
        assert dimension in ParticipantStatus.model_fields
        assert dimension not in CaseStatus.model_fields


# ---------------------------------------------------------------------------
# CM-05-002: a case may exist before any report reaches it
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-05-002")
def test_a_case_that_names_a_report_is_built() -> None:
    """A case with one report reference is a valid case."""
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=CASE_OWNER_ID,
        vulnerability_reports=[REPORT_ID],
    )
    assert case.vulnerability_reports == [REPORT_ID]


@pytest.mark.spec("CM-05-002")
def test_a_case_with_no_report_is_stored_and_gathers_a_report_later() -> None:
    """A placeholder case names no report: it is built and stored, read back
    as it was, and a report added later is kept (CM-05-002)."""
    with SqliteDataLayer(
        fresh_memory_url("placeholder-case"), actor_id=CASE_OWNER_ID
    ) as dl:
        dl.create(
            make(VulnerabilityCase, id_=CASE_ID, attributed_to=CASE_OWNER_ID)
        )

        placeholder = dl.read_case(CASE_ID)
        assert isinstance(placeholder, VulnerabilityCase)
        assert placeholder.vulnerability_reports == []

        placeholder.add_report(REPORT_ID)
        dl.save(placeholder)

        gathered = dl.read_case(CASE_ID)
        assert isinstance(gathered, VulnerabilityCase)
        assert gathered.vulnerability_reports == [REPORT_ID]
