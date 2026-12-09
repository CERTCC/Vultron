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

"""A Vendor that receives a new report is Vendor Aware in the case
(VP-03-002, RMB-01-002).

The Vendor a Reporter's ``Offer(VulnerabilityReport)`` reaches proposes a
case for it, and the CASE_MANAGER seats the Vendor as Case Owner with the
roles its proposal states (CP-09-007).  Receiving the report is the Vendor
learning of the vul, so the Vendor's CS state in that case is Vendor Aware
($q^{cs} \\xrightarrow{\\mathbf{V}} Vfd\\cdots$) from its first status on.

RMB-01-002 also has the Vendor announce that transition (CV).  A
participant's CS announcement is the ledger entry the CASE_MANAGER commits
for its status and fans out to the case (MSM-03-001, MSM-05-002), and the
Vendor's first status is committed with its participant record
(``add_case_participant_to_case``, CLP-07-013), so that entry is the CV.
"""

from typing import NamedTuple

import pytest

from test.core.behaviors.case.test_case_proposal_received_tree import (
    _VENDOR_URI,
    _participant_creation_entry,
    _run_full_bt,
    _seeded_store,
)
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_vf
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole


class _Receipt(NamedTuple):
    dl: SqliteDataLayer
    case_id: str
    participant: CaseParticipant


def _owner_receipt(roles: list[CVDRole]) -> _Receipt:
    """Run the CASE_MANAGER's creation for a proposal stating *roles*.

    The proposer is the report's receiver and the case's Case Owner.  A setup
    that does not get that far raises ``LookupError`` or ``TypeError``, never
    ``AssertionError``, so a broken setup is not read as the owner's state.
    """
    dl = _seeded_store()
    result = _run_full_bt(received_event, dl, proposer_case_roles=roles)
    if result.disposition is not HandlerDisposition.APPLIED:
        raise LookupError(f"case creation was not applied: {result}")
    cases = [
        c
        for c in dl.list_objects("VulnerabilityCase")
        if isinstance(c, VulnerabilityCase)
    ]
    if len(cases) != 1:
        raise LookupError(f"expected one case, found {len(cases)}")
    participant = dl.read(cases[0].actor_participant_index[_VENDOR_URI])
    if not isinstance(participant, CaseParticipant):
        raise TypeError(f"no participant record for {_VENDOR_URI}")
    return _Receipt(dl=dl, case_id=cases[0].id_, participant=participant)


def _vendor_receipt() -> _Receipt:
    """The creation for a Vendor's received report.

    The Vendor states ``VENDOR`` among its roles on the proposal, so it is a
    Vendor Recipient of the report, and the case's Case Owner.
    """
    receipt = _owner_receipt([CVDRole.VENDOR])
    if CVDRole.VENDOR not in receipt.participant.case_roles:
        raise LookupError(f"{_VENDOR_URI} was not seated as a Vendor")
    return receipt


def _vf_states(statuses: list[dict]) -> list[str]:
    return [s["vfState"] for s in statuses if "vfState" in s]


@pytest.mark.spec("VP-03-002")
def test_a_vendor_recipient_of_a_new_report_is_vendor_aware() -> None:
    """The Vendor's status in the new case records VF ``Vf`` (Vendor Aware)."""
    participant = _vendor_receipt().participant

    vf_states = [
        status.vf.state
        for status in participant.participant_statuses
        if status.vf is not None
    ]
    if not vf_states:
        raise LookupError(f"{_VENDOR_URI} has no status with a VF state")
    assert CS_vf.Vf in vf_states, vf_states


@pytest.mark.spec("RMB-01-002")
@pytest.mark.spec("CSB-09-002")
def test_a_vendor_recipient_announces_it_is_vendor_aware() -> None:
    """The committed record the case fans out carries the Vendor's ``Vf``.

    The Vendor starts the case at RM Start in no status at all, so its first
    status is the one the transition is recorded in.
    """
    receipt = _vendor_receipt()
    entry = _participant_creation_entry(
        receipt.dl, receipt.case_id, _VENDOR_URI
    )
    announced = entry.payload_snapshot["object"].get("participantStatuses")
    if not announced:
        raise LookupError("the Vendor's record was committed with no status")

    assert CS_vf.Vf.value in _vf_states(announced), announced


@pytest.mark.spec("VP-03-002")
def test_the_vendor_is_vendor_aware_in_its_first_status_at_received() -> None:
    """The one status the Vendor is seated with is RM Received and VF ``Vf``.

    Being Vendor Aware does not move the Case Owner off RM Received
    (CM-14-009); the transition is recorded in the same first status.
    """
    statuses = _vendor_receipt().participant.participant_statuses

    assert [(s.rm.state, s.vf.state if s.vf else None) for s in statuses] == [
        (RM.RECEIVED, CS_vf.Vf)
    ]


@pytest.mark.spec("VP-03-002")
def test_an_owner_that_is_no_vendor_is_not_seated_vendor_aware() -> None:
    """A coordinator that receives the report stays at VF ``vf``.

    Only a Vendor Recipient becomes Vendor Aware (VP-03-002); the roles are
    the ones the proposal states (CP-09-007).
    """
    receipt = _owner_receipt([CVDRole.COORDINATOR])
    participant = receipt.participant
    if CVDRole.VENDOR in participant.case_roles:
        raise LookupError(f"{_VENDOR_URI} was seated as a Vendor")
    entry = _participant_creation_entry(
        receipt.dl, receipt.case_id, _VENDOR_URI
    )
    announced = entry.payload_snapshot["object"].get("participantStatuses")
    if not announced:
        raise LookupError("the owner's record was committed with no status")

    assert [s.rm.state for s in participant.participant_statuses] == [
        RM.RECEIVED
    ]
    assert CS_vf.Vf.value not in _vf_states(announced), announced
