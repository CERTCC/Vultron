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
"""What each early RM state of the CASE_MANAGER's own record means.

For the CASE_MANAGER's ``CaseParticipant``, ``RM.RECEIVED`` means a
``CaseProposal`` was received and is being evaluated (CM-23-006),
``RM.VALID`` that the proposal is actionable and case creation has begun
(CM-23-008), and ``RM.ACCEPTED`` that the case was created and is being
coordinated (CM-23-009).  A state means its event when it is written only
once that event has happened: each test runs the CASE_MANAGER's handling of
a ``Create(CaseProposal)`` and reads which of its RM states the store holds
against what happened to the proposal.
"""

import pytest

from test.support.call_out import no as call_out_no
from test.support.case_creation import (
    MANAGER,
    PROPOSAL,
    CaseCreation,
    CreationOrderStore,
    accept_case_proposal,
)
from test.support.ledger import fail_commits
from vultron.core.behaviors.call_out.bundles.case_proposal import (
    CaseProposalCallOutBundle,
)
from vultron.core.behaviors.case.nodes import proposal_ledger
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_proposal_admission import (
    CaseProposalAdmissionRecord,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole


def _rm_states(dl: CreationOrderStore, record: CaseParticipant) -> list[RM]:
    """*record*'s RM states, in the order it holds them."""
    states: list[RM] = []
    for status in record.participant_statuses:
        held = dl.read(status) if isinstance(status, str) else status
        assert isinstance(held, ParticipantStatus)
        if held.rm is not None:
            states.append(held.rm.state)
    return states


def _manager_rm_states(dl: CreationOrderStore) -> list[RM]:
    """Every RM state any stored record of the CASE_MANAGER holds."""
    return [
        state
        for record in dl.list_objects("CaseParticipant")
        if isinstance(record, CaseParticipant)
        and record.attributed_to == MANAGER
        for state in _rm_states(dl, record)
    ]


def _created() -> CaseCreation:
    """The CASE_MANAGER admits the proposal and creates its case."""
    creation = accept_case_proposal()
    assert creation.result.disposition is HandlerDisposition.APPLIED, (
        creation.result.reason
    )
    return creation


@pytest.mark.spec("CM-23-006")
@pytest.mark.spec("CM-23-008")
@pytest.mark.spec("CM-23-009")
def test_an_accepted_proposal_walks_received_valid_accepted() -> None:
    """Received, then valid, then accepted, on the case the proposal made.

    The admission record is the CASE_MANAGER's evidence that it received
    the proposal and found it actionable (CP-05-002), and the case holds
    the CASE_MANAGER's record, so each state's event has happened.
    """
    creation = _created()
    record = creation.record(MANAGER)

    assert CVDRole.CASE_MANAGER in record.case_roles
    assert record.context == creation.case().id_
    assert _rm_states(creation.dl, record) == [
        RM.RECEIVED,
        RM.VALID,
        RM.ACCEPTED,
    ]
    assert (
        creation.dl.read(CaseProposalAdmissionRecord.build_id(PROPOSAL))
        is not None
    )


@pytest.mark.spec("CM-23-006")
@pytest.mark.spec("CM-23-008")
def test_a_declined_proposal_never_reaches_valid() -> None:
    """A proposal the CASE_MANAGER declines is not actionable by it.

    Its admission policy refuses the proposal (CP-05-002), so no case
    creation begins: no record of the CASE_MANAGER holds ``RM.VALID``, nor
    anything past it.
    """
    creation = accept_case_proposal(
        call_out=CaseProposalCallOutBundle(
            evaluate_proposal_factory=call_out_no
        )
    )

    assert creation.result.disposition is HandlerDisposition.REFUSED
    assert creation.dl.list_objects("VulnerabilityCase") == []
    states = _manager_rm_states(creation.dl)
    assert RM.VALID not in states
    assert RM.ACCEPTED not in states


@pytest.mark.spec("CM-23-009")
def test_a_failed_creation_never_reaches_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A creation whose ledger commit fails was not successful.

    The creation is one act (ADR-0146), so the failed commit rolls back the
    case and every record in it: no record of the CASE_MANAGER holds
    ``RM.ACCEPTED``.  The same store then creates the case once the commit
    succeeds, and only then holds it.
    """
    dl = CreationOrderStore()
    with monkeypatch.context() as patch:
        fail_commits(patch, proposal_ledger)
        failed = accept_case_proposal(dl=dl)

    assert failed.result.disposition is not HandlerDisposition.APPLIED
    assert dl.list_objects("VulnerabilityCase") == []
    assert RM.ACCEPTED not in _manager_rm_states(dl)

    created = accept_case_proposal(dl=dl)
    assert created.result.disposition is HandlerDisposition.APPLIED
    assert RM.ACCEPTED in _manager_rm_states(dl)
