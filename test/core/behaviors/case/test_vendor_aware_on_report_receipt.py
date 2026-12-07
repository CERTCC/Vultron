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

"""A Vendor that receives a new report is Vendor Aware in the case (VP-03-002).

The Vendor a Reporter's ``Offer(VulnerabilityReport)`` reaches proposes a
case for it, and the CASE_MANAGER seats the Vendor as Case Owner with the
roles its proposal states (CP-09-007).  Receiving the report is the Vendor
learning of the vul, so the Vendor's CS state in that case is Vendor Aware
($q^{cs} \\xrightarrow{\\mathbf{V}} Vfd\\cdots$) from its first status on.
"""

import pytest

from test.core.behaviors.case.test_case_proposal_received_tree import (
    _VENDOR_URI,
    _run_full_bt,
    _seeded_store,
)
from test.support.received import received_event
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_vf
from vultron.enums.roles import CVDRole


def _vendor_participant_after_receipt() -> CaseParticipant:
    """Run the CASE_MANAGER's creation for the Vendor's received report.

    The Vendor states ``VENDOR`` among its roles on the proposal, so it is a
    Vendor Recipient of the report, and the case's Case Owner.  A setup that
    does not get that far raises ``LookupError`` or ``TypeError``, never
    ``AssertionError``, so it cannot pass as the strict xfail's expected
    failure.
    """
    dl = _seeded_store()
    result = _run_full_bt(
        received_event, dl, proposer_case_roles=[CVDRole.VENDOR]
    )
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
    if CVDRole.VENDOR not in participant.case_roles:
        raise LookupError(f"{_VENDOR_URI} was not seated as a Vendor")
    return participant


@pytest.mark.spec("VP-03-002")
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason=(
        "VP-03-002: the CASE_MANAGER seats a VENDOR Case Owner at VF vf"
        " (vendor unaware), so a Vendor Recipient of a new report is not"
        " Vendor Aware in the case created for it. Tracked by"
        " #6986."
    ),
)
def test_a_vendor_recipient_of_a_new_report_is_vendor_aware() -> None:
    """The Vendor's status in the new case records VF ``Vf`` (Vendor Aware)."""
    participant = _vendor_participant_after_receipt()

    vf_states = [
        status.vf.state
        for status in participant.participant_statuses
        if status.vf is not None
    ]
    if not vf_states:
        raise LookupError(f"{_VENDOR_URI} has no status with a VF state")
    assert CS_vf.Vf in vf_states, vf_states
