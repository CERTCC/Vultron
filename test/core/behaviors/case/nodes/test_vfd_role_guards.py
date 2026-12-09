#!/usr/bin/env python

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

"""Unit tests for VFD role-guard nodes.

- CheckVendorRoleNode: gates f→F (vf_state=VF); actor must hold CVDRole.VENDOR
  (CSB-15-001)
- CheckDeployerRoleNode: gates d→D (d_state=D); actor must hold CVDRole.DEPLOYER
  (CSB-15-002)
- CheckNotSoleObserverVfdNode: gates v→V (vf_state=Vf); sole-OBSERVER actors
  MUST NOT emit VFD transitions (CM-25-005)
"""

import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.core.behaviors.case.nodes.vfd_role_guards import (
    CheckDeployerRoleNode,
    CheckNotSoleObserverVfdNode,
    CheckSomeVendorAtVFNode,
    CheckVendorRoleNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import VfDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.states.cs import CS_vf
from vultron.enums.roles import CVDRole

CASE_ID = "https://example.org/cases/case-001"
VENDOR_ACTOR_ID = "https://example.org/actors/vendor"
DEPLOYER_ACTOR_ID = "https://example.org/actors/deployer"
COORDINATOR_ACTOR_ID = "https://example.org/actors/coordinator"
OBSERVER_ACTOR_ID = "https://example.org/actors/observer"
OBSERVER_VENDOR_ACTOR_ID = "https://example.org/actors/observer-vendor"


@pytest.fixture
def vendor_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/vendor-cp-001",
        attributed_to=VENDOR_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.VENDOR],
    )


@pytest.fixture
def deployer_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/deployer-cp-001",
        attributed_to=DEPLOYER_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.DEPLOYER],
    )


@pytest.fixture
def coordinator_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/coordinator-cp-001",
        attributed_to=COORDINATOR_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.COORDINATOR],
    )


@pytest.fixture
def case_with_vendor_and_deployer(
    bt_scenario: BTTestScenario,
    vendor_participant: CaseParticipant,
    deployer_participant: CaseParticipant,
    coordinator_participant: CaseParticipant,
) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[
            vendor_participant.id_,
            deployer_participant.id_,
            coordinator_participant.id_,
        ],
        actor_participant_index={
            VENDOR_ACTOR_ID: vendor_participant.id_,
            DEPLOYER_ACTOR_ID: deployer_participant.id_,
            COORDINATOR_ACTOR_ID: coordinator_participant.id_,
        },
    )
    bt_scenario.seed(
        vendor_participant, deployer_participant, coordinator_participant, case
    )
    return case


# ---------------------------------------------------------------------------
# CheckVendorRoleNode (CSB-15-001: gates f→F)
# ---------------------------------------------------------------------------


def test_vendor_guard_success_for_vendor_actor(
    bt_scenario: BTTestScenario,
    case_with_vendor_and_deployer: VulnerabilityCase,
) -> None:
    """SUCCESS when actor holds CVDRole.VENDOR (f→F allowed)."""
    result = bt_scenario.run(
        CheckVendorRoleNode(
            case_id=case_with_vendor_and_deployer.id_,
            actor_id=VENDOR_ACTOR_ID,
        ),
        actor_id=VENDOR_ACTOR_ID,
    )
    assert result.status == Status.SUCCESS


@pytest.mark.spec("CSB-15-005")
@pytest.mark.executes_as(DEPLOYER_ACTOR_ID)
def test_vendor_guard_failure_for_deployer_only_actor(
    bt_scenario: BTTestScenario,
    case_with_vendor_and_deployer: VulnerabilityCase,
) -> None:
    """FAILURE when actor holds CVDRole.DEPLOYER but not CVDRole.VENDOR."""
    result = bt_scenario.run(
        CheckVendorRoleNode(
            case_id=case_with_vendor_and_deployer.id_,
            actor_id=DEPLOYER_ACTOR_ID,
        ),
        actor_id=DEPLOYER_ACTOR_ID,
    )
    assert result.status == Status.FAILURE


@pytest.mark.spec("CSB-15-005")
@pytest.mark.executes_as(COORDINATOR_ACTOR_ID)
def test_vendor_guard_failure_for_coordinator_actor(
    bt_scenario: BTTestScenario,
    case_with_vendor_and_deployer: VulnerabilityCase,
) -> None:
    """FAILURE when actor holds CVDRole.COORDINATOR (no VENDOR)."""
    result = bt_scenario.run(
        CheckVendorRoleNode(
            case_id=case_with_vendor_and_deployer.id_,
            actor_id=COORDINATOR_ACTOR_ID,
        ),
        actor_id=COORDINATOR_ACTOR_ID,
    )
    assert result.status == Status.FAILURE


def test_vendor_guard_failure_when_case_missing(
    bt_scenario: BTTestScenario,
) -> None:
    """FAILURE when the case record is absent from the DataLayer."""
    result = bt_scenario.run(
        CheckVendorRoleNode(case_id=CASE_ID, actor_id=VENDOR_ACTOR_ID),
        actor_id=VENDOR_ACTOR_ID,
    )
    assert result.status == Status.FAILURE


def test_vendor_guard_failure_when_actor_not_in_case(
    bt_scenario: BTTestScenario,
    vendor_participant: CaseParticipant,
) -> None:
    """FAILURE when actor_id is not present in actor_participant_index."""
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[vendor_participant.id_],
        actor_participant_index={VENDOR_ACTOR_ID: vendor_participant.id_},
    )
    bt_scenario.seed(vendor_participant, case)

    unknown_actor = "https://example.org/actors/unknown"
    result = bt_scenario.run(
        CheckVendorRoleNode(case_id=CASE_ID, actor_id=unknown_actor),
        actor_id=unknown_actor,
    )
    assert result.status == Status.FAILURE


# ---------------------------------------------------------------------------
# CheckDeployerRoleNode (CSB-15-002: gates d→D)
# ---------------------------------------------------------------------------


@pytest.mark.executes_as(DEPLOYER_ACTOR_ID)
def test_deployer_guard_success_for_deployer_actor(
    bt_scenario: BTTestScenario,
    case_with_vendor_and_deployer: VulnerabilityCase,
) -> None:
    """SUCCESS when actor holds CVDRole.DEPLOYER (d→D allowed)."""
    result = bt_scenario.run(
        CheckDeployerRoleNode(
            case_id=case_with_vendor_and_deployer.id_,
            actor_id=DEPLOYER_ACTOR_ID,
        ),
        actor_id=DEPLOYER_ACTOR_ID,
    )
    assert result.status == Status.SUCCESS


@pytest.mark.spec("CSB-15-006")
def test_deployer_guard_failure_for_vendor_only_actor(
    bt_scenario: BTTestScenario,
    case_with_vendor_and_deployer: VulnerabilityCase,
) -> None:
    """FAILURE when actor holds CVDRole.VENDOR but not CVDRole.DEPLOYER (CSB-15-002)."""
    result = bt_scenario.run(
        CheckDeployerRoleNode(
            case_id=case_with_vendor_and_deployer.id_,
            actor_id=VENDOR_ACTOR_ID,
        ),
        actor_id=VENDOR_ACTOR_ID,
    )
    assert result.status == Status.FAILURE


@pytest.mark.executes_as(COORDINATOR_ACTOR_ID)
def test_deployer_guard_failure_for_coordinator_actor(
    bt_scenario: BTTestScenario,
    case_with_vendor_and_deployer: VulnerabilityCase,
) -> None:
    """FAILURE when actor holds CVDRole.COORDINATOR (no DEPLOYER)."""
    result = bt_scenario.run(
        CheckDeployerRoleNode(
            case_id=case_with_vendor_and_deployer.id_,
            actor_id=COORDINATOR_ACTOR_ID,
        ),
        actor_id=COORDINATOR_ACTOR_ID,
    )
    assert result.status == Status.FAILURE


@pytest.mark.executes_as(DEPLOYER_ACTOR_ID)
def test_deployer_guard_failure_when_case_missing(
    bt_scenario: BTTestScenario,
) -> None:
    """FAILURE when the case record is absent from the DataLayer."""
    result = bt_scenario.run(
        CheckDeployerRoleNode(case_id=CASE_ID, actor_id=DEPLOYER_ACTOR_ID),
        actor_id=DEPLOYER_ACTOR_ID,
    )
    assert result.status == Status.FAILURE


def test_deployer_guard_failure_when_actor_not_in_case(
    bt_scenario: BTTestScenario,
    deployer_participant: CaseParticipant,
) -> None:
    """FAILURE when actor_id is not present in actor_participant_index."""
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[deployer_participant.id_],
        actor_participant_index={DEPLOYER_ACTOR_ID: deployer_participant.id_},
    )
    bt_scenario.seed(deployer_participant, case)

    unknown_actor = "https://example.org/actors/unknown"
    result = bt_scenario.run(
        CheckDeployerRoleNode(case_id=CASE_ID, actor_id=unknown_actor),
        actor_id=unknown_actor,
    )
    assert result.status == Status.FAILURE


# ---------------------------------------------------------------------------
# CheckNotSoleObserverVfdNode (CM-25-005: gates v→V for sole-OBSERVER actors)
# ---------------------------------------------------------------------------


@pytest.fixture
def observer_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/observer-cp-001",
        attributed_to=OBSERVER_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.OBSERVER],
    )


@pytest.fixture
def observer_vendor_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/observer-vendor-cp-001",
        attributed_to=OBSERVER_VENDOR_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.OBSERVER, CVDRole.VENDOR],
    )


@pytest.fixture
def case_with_observer_actors(
    bt_scenario: BTTestScenario,
    observer_participant: CaseParticipant,
    observer_vendor_participant: CaseParticipant,
    vendor_participant: CaseParticipant,
    coordinator_participant: CaseParticipant,
) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[
            observer_participant.id_,
            observer_vendor_participant.id_,
            vendor_participant.id_,
            coordinator_participant.id_,
        ],
        actor_participant_index={
            OBSERVER_ACTOR_ID: observer_participant.id_,
            OBSERVER_VENDOR_ACTOR_ID: observer_vendor_participant.id_,
            VENDOR_ACTOR_ID: vendor_participant.id_,
            COORDINATOR_ACTOR_ID: coordinator_participant.id_,
        },
    )
    bt_scenario.seed(
        observer_participant,
        observer_vendor_participant,
        vendor_participant,
        coordinator_participant,
        case,
    )
    return case


@pytest.mark.spec("CM-25-005")
def test_not_sole_observer_failure_for_sole_observer_actor(
    bt_scenario: BTTestScenario,
    case_with_observer_actors: VulnerabilityCase,
) -> None:
    """FAILURE when actor holds only CVDRole.OBSERVER — v→V blocked (CM-25-005)."""
    result = bt_scenario.run(
        CheckNotSoleObserverVfdNode(
            case_id=case_with_observer_actors.id_,
            actor_id=OBSERVER_ACTOR_ID,
        ),
        actor_id=OBSERVER_ACTOR_ID,
    )
    assert result.status == Status.FAILURE


@pytest.mark.spec("CM-25-005")
@pytest.mark.executes_as(OBSERVER_VENDOR_ACTOR_ID)
@pytest.mark.spec("CM-26-001")
def test_not_sole_observer_success_for_observer_plus_vendor(
    bt_scenario: BTTestScenario,
    case_with_observer_actors: VulnerabilityCase,
) -> None:
    """SUCCESS when actor holds OBSERVER + VENDOR — CM-26-001 union rule applies."""
    result = bt_scenario.run(
        CheckNotSoleObserverVfdNode(
            case_id=case_with_observer_actors.id_,
            actor_id=OBSERVER_VENDOR_ACTOR_ID,
        ),
        actor_id=OBSERVER_VENDOR_ACTOR_ID,
    )
    assert result.status == Status.SUCCESS


def test_not_sole_observer_success_for_vendor_only_actor(
    bt_scenario: BTTestScenario,
    case_with_observer_actors: VulnerabilityCase,
) -> None:
    """SUCCESS when actor holds CVDRole.VENDOR (no OBSERVER)."""
    result = bt_scenario.run(
        CheckNotSoleObserverVfdNode(
            case_id=case_with_observer_actors.id_,
            actor_id=VENDOR_ACTOR_ID,
        ),
        actor_id=VENDOR_ACTOR_ID,
    )
    assert result.status == Status.SUCCESS


@pytest.mark.executes_as(COORDINATOR_ACTOR_ID)
def test_not_sole_observer_success_for_coordinator_actor(
    bt_scenario: BTTestScenario,
    case_with_observer_actors: VulnerabilityCase,
) -> None:
    """SUCCESS when actor holds CVDRole.COORDINATOR (no OBSERVER)."""
    result = bt_scenario.run(
        CheckNotSoleObserverVfdNode(
            case_id=case_with_observer_actors.id_,
            actor_id=COORDINATOR_ACTOR_ID,
        ),
        actor_id=COORDINATOR_ACTOR_ID,
    )
    assert result.status == Status.SUCCESS


def test_not_sole_observer_failure_when_case_missing(
    bt_scenario: BTTestScenario,
) -> None:
    """FAILURE when the case record is absent from the DataLayer."""
    result = bt_scenario.run(
        CheckNotSoleObserverVfdNode(
            case_id=CASE_ID, actor_id=OBSERVER_ACTOR_ID
        ),
        actor_id=OBSERVER_ACTOR_ID,
    )
    assert result.status == Status.FAILURE


# ---------------------------------------------------------------------------
# CSB-15-004: DEPLOYER-only d→D causal gate (CheckSomeVendorAtVFNode)
# ---------------------------------------------------------------------------


@pytest.mark.spec("CSB-15-004")
@pytest.mark.executes_as(DEPLOYER_ACTOR_ID)
def test_deployer_only_blocked_when_no_vendor_at_vfd(
    bt_scenario: BTTestScenario,
    case_with_vendor_and_deployer: VulnerabilityCase,
) -> None:
    """FAILURE when no VENDOR participant has vf.state=VF (CSB-15-004).

    The fixture seeds a VENDOR participant at the default vf state (not VF).
    CheckSomeVendorAtVFNode MUST return FAILURE — no vendor has produced a fix.

    ``executes_as`` is required so the deployer's store is used; without it
    the case would not be found (ADR-0073), producing FAILURE for the wrong
    reason.
    """
    result = bt_scenario.run(
        CheckSomeVendorAtVFNode(
            case_id=case_with_vendor_and_deployer.id_,
            actor_id=DEPLOYER_ACTOR_ID,
        ),
        actor_id=DEPLOYER_ACTOR_ID,
    )
    assert result.status == Status.FAILURE


@pytest.fixture
def vendor_at_vf_participant() -> CaseParticipant:
    return make(
        CaseParticipant,
        id_="https://example.org/participants/vendor-at-vf-cp-001",
        attributed_to=VENDOR_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.VENDOR],
        participant_statuses=[
            make(
                ParticipantStatus,
                id_="https://example.org/statuses/vendor-vf-status-001",
                context=CASE_ID,
                attributed_to=VENDOR_ACTOR_ID,
                vf=VfDimension(state=CS_vf.VF),
            )
        ],
    )


@pytest.fixture
def case_with_vendor_at_vf_and_deployer(
    bt_scenario: BTTestScenario,
    vendor_at_vf_participant: CaseParticipant,
    deployer_participant: CaseParticipant,
    coordinator_participant: CaseParticipant,
) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[
            vendor_at_vf_participant.id_,
            deployer_participant.id_,
            coordinator_participant.id_,
        ],
        actor_participant_index={
            VENDOR_ACTOR_ID: vendor_at_vf_participant.id_,
            DEPLOYER_ACTOR_ID: deployer_participant.id_,
            COORDINATOR_ACTOR_ID: coordinator_participant.id_,
        },
    )
    bt_scenario.seed(
        vendor_at_vf_participant,
        deployer_participant,
        coordinator_participant,
        case,
    )
    return case


@pytest.mark.spec("CSB-15-004")
@pytest.mark.executes_as(DEPLOYER_ACTOR_ID)
def test_deployer_allowed_when_some_vendor_at_vf(
    bt_scenario: BTTestScenario,
    case_with_vendor_at_vf_and_deployer: VulnerabilityCase,
) -> None:
    """SUCCESS when at least one VENDOR participant has vf.state=VF (CSB-15-004).

    The fixture seeds a VENDOR participant at vf.state=VF (fix-ready).
    CheckSomeVendorAtVFNode MUST return SUCCESS — the causal precondition is
    satisfied and the deployer may advance d→D.
    """
    result = bt_scenario.run(
        CheckSomeVendorAtVFNode(
            case_id=case_with_vendor_at_vf_and_deployer.id_,
            actor_id=DEPLOYER_ACTOR_ID,
        ),
        actor_id=DEPLOYER_ACTOR_ID,
    )
    assert result.status == Status.SUCCESS


@pytest.fixture
def case_with_vendor_at_vf_in_fallback(
    bt_scenario: BTTestScenario,
    vendor_at_vf_participant: CaseParticipant,
    deployer_participant: CaseParticipant,
) -> VulnerabilityCase:
    """Vendor at VF is in case_participants but NOT in actor_participant_index.

    Exercises the _collect_all_participants fallback path: the VENDOR entry is
    a bare string ID in case_participants with no corresponding entry in
    actor_participant_index, forcing the fallback DataLayer read.
    """
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[
            vendor_at_vf_participant.id_,
            deployer_participant.id_,
        ],
        actor_participant_index={
            DEPLOYER_ACTOR_ID: deployer_participant.id_,
        },
    )
    bt_scenario.seed(vendor_at_vf_participant, deployer_participant, case)
    return case


@pytest.mark.spec("CSB-15-004")
@pytest.mark.executes_as(DEPLOYER_ACTOR_ID)
def test_deployer_allowed_when_vendor_at_vf_via_fallback(
    bt_scenario: BTTestScenario,
    case_with_vendor_at_vf_in_fallback: VulnerabilityCase,
) -> None:
    """SUCCESS when vendor-at-VF is found via the case_participants fallback path.

    The VENDOR participant is NOT in actor_participant_index (simulating a
    bootstrap-phase inline object or non-indexed entry). _collect_all_participants
    must discover it through the fallback DataLayer read and still satisfy the
    causal gate.
    """
    result = bt_scenario.run(
        CheckSomeVendorAtVFNode(
            case_id=case_with_vendor_at_vf_in_fallback.id_,
            actor_id=DEPLOYER_ACTOR_ID,
        ),
        actor_id=DEPLOYER_ACTOR_ID,
    )
    assert result.status == Status.SUCCESS


def test_not_sole_observer_failure_when_actor_not_in_case(
    bt_scenario: BTTestScenario,
    observer_participant: CaseParticipant,
) -> None:
    """FAILURE when actor_id is not present in actor_participant_index."""
    case = make(
        VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="Test Case",
        case_participants=[observer_participant.id_],
        actor_participant_index={OBSERVER_ACTOR_ID: observer_participant.id_},
    )
    bt_scenario.seed(observer_participant, case)

    unknown_actor = "https://example.org/actors/unknown"
    result = bt_scenario.run(
        CheckNotSoleObserverVfdNode(case_id=CASE_ID, actor_id=unknown_actor),
        actor_id=unknown_actor,
    )
    assert result.status == Status.FAILURE
