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

from test.support.act_runner import run_in_act
from test.support.objects import make
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.cs import CS_vf
from vultron.core.use_cases.received.case_proposal import (
    CreateCaseProposalReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Create,
)
from vultron.wire.as2.vocab.objects.case_proposal import as_CaseProposal
from vultron.wire.as2.vocab.objects.vulnerability_report import (  # noqa: F401
    as_VulnerabilityReport,
)

_CASE_MANAGER = "https://example.org/case-actors/vp-03-002"
_VENDOR = "https://example.org/vendors/vp-03-002"
_REPORTER = "https://example.org/actors/vp-03-002-reporter"
_REPORT = "https://example.org/reports/vp-03-002"


def _vendor_participant_after_receipt() -> CaseParticipant:
    """Run the CASE_MANAGER's creation for the Vendor's received report.

    The Vendor states ``VENDOR`` among its roles on the proposal, so it is a
    Vendor Recipient of the report, and the case's Case Owner.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_MANAGER)
    dl.save(make(VulnerabilityReport, id_=_REPORT, attributed_to=_REPORTER))
    proposal = make(
        as_CaseProposal,
        attributed_to=_VENDOR,
        object_=_REPORT,
        target=_CASE_MANAGER,
        proposer_case_roles=[CVDRole.VENDOR],
    )
    activity = make(
        as_Create,
        actor=make(VultronOrganization, id_=_VENDOR),
        object_=proposal,
        to=[_CASE_MANAGER],
    )
    event = received_event(activity).model_copy(
        update={"receiving_actor_id": _CASE_MANAGER}
    )
    assert isinstance(event, CreateCaseProposalReceivedEvent)
    result = run_in_act(
        CreateCaseProposalReceivedUseCase(
            dl,
            event,
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
        )
    )
    assert result.disposition is HandlerDisposition.APPLIED, result
    (case,) = dl.list_objects("VulnerabilityCase")
    assert isinstance(case, VulnerabilityCase)
    participant = dl.read(case.actor_participant_index[_VENDOR])
    assert isinstance(participant, CaseParticipant)
    assert CVDRole.VENDOR in participant.case_roles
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
    assert CS_vf.Vf in vf_states, vf_states
