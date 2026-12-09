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
"""A case made from an ``Offer(VulnerabilityReport)`` is its receiver's (CM-02-008).

Two paths create a case from a received report.  The automatic one starts
at the receiver's ``SubmitReportReceivedUseCase``, which proposes the case
to the CASE_MANAGER (ADR-0041); the CASE_MANAGER's
``CreateCaseProposalReceivedUseCase`` then creates it (CP-09-001).  The
manual one is the receiver's own create-case trigger, naming the report it
received.  Each test drives its path from the received Offer and asserts the
case is attributed to the Offer's receiver, the CASE_OWNER: not its sender,
and not the CASE_MANAGER that created it.
"""

from typing import cast

import pytest

from test.support.act_runner import run_in_act
from test.support.case_creation import (
    OWNER,
    REPORT,
    REPORTER,
    CreationStore,
    accept_case_proposal,
)
from test.support.objects import authored_at, make
from test.support.received import received_event
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    fresh_memory_url,
)
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.models.events.report import SubmitReportReceivedEvent
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.use_cases.received.report import SubmitReportReceivedUseCase
from vultron.core.use_cases.triggers.case import SvcCreateCaseUseCase
from vultron.core.use_cases.triggers.requests import CreateCaseTriggerRequest
from vultron.semantic_registry import extract_event
from vultron.wire.as2.factories import rm_submit_report_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

pytestmark = pytest.mark.usefixtures("case_actor_service_url")


def _receive_the_offer() -> SqliteDataLayer:
    """The Offer's receiver's store, once it has handled the Offer.

    The reporter offers its report to :data:`OWNER`, which receives it as
    the inbox does.
    """
    offer = rm_submit_report_activity(
        make(
            as_VulnerabilityReport,
            id_=REPORT,
            name="A report",
            content="The vul the reporter found",
            attributed_to=REPORTER,
        ),
        to=OWNER,
        actor=REPORTER,
        at=authored_at(),
    )
    dl = SqliteDataLayer(fresh_memory_url("offer-receiver"), actor_id=OWNER)
    # The proposal's Create carries the receiver's own profile (CP-01-010).
    dl.save(make(VultronOrganization, id_=OWNER))
    event = received_event(offer, receiving_actor_id=OWNER)
    assert isinstance(event, SubmitReportReceivedEvent)
    result = run_in_act(
        SubmitReportReceivedUseCase(
            dl,
            event,
            trigger_activity=TriggerActivityAdapter(dl),
            **use_case_ports(dl),
        )
    )
    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    return dl


def _proposal_as_delivered(
    receiver_dl: SqliteDataLayer,
) -> CreateCaseProposalReceivedEvent:
    """The receiver's queued ``Create(CaseProposal)``, as its addressee gets it.

    Read from the sealed body the outbox relays (OX-07-001) and parsed as
    the CASE_MANAGER's inbox parses a delivery.
    """
    (body,) = [
        body
        for activity_id in receiver_dl.outbox_list()
        if (body := read_sealed_body_dict(receiver_dl, activity_id))
        is not None
        and body["type"] == "Create"
        and isinstance(body["object"], dict)
        and body["object"]["type"] == "CaseProposal"
    ]
    (manager,) = body["to"]
    event = extract_event(parse_activity(body))
    assert isinstance(event, CreateCaseProposalReceivedEvent)
    return cast(
        CreateCaseProposalReceivedEvent,
        event.model_copy(update={"receiving_actor_id": manager}),
    )


@pytest.mark.spec("CM-02-008")
def test_the_case_manager_path_attributes_the_case_to_the_offer_receiver() -> (
    None
):
    """Offer receipt, proposal and creation, each through its use case."""
    event = _proposal_as_delivered(_receive_the_offer())
    manager = event.receiving_actor_id
    assert manager is not None
    assert manager != OWNER

    creation = accept_case_proposal(
        event=event, dl=CreationStore(actor_id=manager)
    )

    assert creation.result.disposition is HandlerDisposition.APPLIED, (
        creation.result.reason
    )
    case = creation.case()
    assert REPORT in case.vulnerability_reports
    assert case.attributed_to == OWNER
    assert creation.at_create().case.attributed_to == OWNER
    assert creation.carried()["attributedTo"] == OWNER


@pytest.mark.spec("CM-02-008")
def test_the_receivers_own_create_case_attributes_the_case_to_it() -> None:
    """The receiver's create-case trigger, naming the report it received."""
    dl = _receive_the_offer()

    result = run_in_act(
        SvcCreateCaseUseCase(
            dl,
            CreateCaseTriggerRequest(
                actor_id=OWNER,
                name="Case for the offered report",
                content="Created by the Offer's receiver",
                report_id=REPORT,
                to=[REPORTER],
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            clock=SystemClock(),
            **use_case_ports(dl),
        )
    )

    assert result.case_id is not None
    case = dl.read(result.case_id)
    assert isinstance(case, VulnerabilityCase)
    assert REPORT in case.vulnerability_reports
    assert case.attributed_to == OWNER
