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

"""EJ of the last open revision, before P/X/A, returns EM to Active (EMB-04-001).

The CASE_MANAGER holds a case in EM Revise: an embargo in force and one
revision open beside it, with P, X and A all unset.  It receives the Case
Owner's EJ, ``Update(EmbargoEvent{status: REJECTED})`` of that revision.
EM moves back to Active under the embargo already in force.  The
CASE_MANAGER's commit of the EJ, fanned out as ``Add(CaseLedgerEntry)``,
discharges "Emit EK"; no EK message of its own is queued.
"""

from typing import cast

import pytest

from test.core.use_cases.received.conftest import queued_bodies
from test.core.use_cases.received.test_embargo_owner_decision import (
    _CASE_ID,
    _ledger,
    _owner,
    _receive,
    _store,
)
from test.support.owner_decision import seeded_proposal_rejection
from test.support.received import MakePayload
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.use_cases.received.embargo import (
    RejectEmbargoProposalOnCaseReceivedUseCase,
)


@pytest.mark.spec("EMB-04-001")
def test_the_last_revisions_rejection_returns_the_case_manager_to_active(
    make_payload: MakePayload,
) -> None:
    dl, _, revision = _store(active=True)
    case = cast(VulnerabilityCase, dl.read(_CASE_ID))
    assert case.em_state == EM.REVISE
    assert case.proposed_embargo_ids == [revision.id_]
    assert case.current_status.pxa.state == CS_pxa.pxa
    in_force = case.active_embargo_id
    assert in_force is not None
    # The Case Owner signed the embargo in force, so it is an active
    # participant the entry's fan-out reaches (CM-10-004).
    owner = _owner(dl)
    owner.sign_embargo(in_force)
    dl.save(owner)
    queued_before = queued_bodies(dl)

    result = _receive(
        dl,
        make_payload,
        seeded_proposal_rejection,
        RejectEmbargoProposalOnCaseReceivedUseCase,
        revision,
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    after = cast(VulnerabilityCase, dl.read(_CASE_ID))
    assert after.em_state == EM.ACTIVE
    assert after.current_status.em.state == EM.ACTIVE
    assert after.active_embargo_id == in_force
    assert after.proposed_embargo_ids == []
    assert after.embargo_register_status(revision.id_) is (
        EmbargoRegisterStatus.REJECTED
    )
    # The commit is the acknowledgement: the EJ is ledgered, and only its
    # fan-out leaves the CASE_MANAGER, no EK of its own.
    assert _ledger(dl) == ["reject_embargo_proposal_on_case"]
    sent = [b for b in queued_bodies(dl) if b not in queued_before]
    assert sent, "the entry's fan-out queued nothing"
    assert {(b["type"], b["object"]["type"]) for b in sent} == {  # type: ignore[index]
        ("Add", "CaseLedgerEntry")
    }
