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
"""A reporter keeps a link from each report it submits to its case (PCR-05-001).

The reporter submits two reports to one vendor through its trigger.  Each
submission leaves a link, read by the report's id, that names no case yet.
When the vendor's ``Create(VulnerabilityCase)`` for one report arrives, that
report's link names that case, and the other report's link still waits for
its own.
"""

from collections.abc import Iterator

import pytest

from test.support.act_runner import run_in_act
from test.support.ledger_rebuild import run_use_case
from test.support.objects import authored_at, make
from test.support.received import received_event
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.datalayer_sqlite.engine import fresh_memory_url
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.use_cases.triggers.report import SvcSubmitReportUseCase
from vultron.core.use_cases.triggers.requests import (
    SubmitReportTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import create_case_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

REPORTER = "https://example.org/actors/reporter-pcr05"
VENDOR = "https://example.org/actors/vendor-pcr05"


@pytest.fixture
def reporter_dl() -> Iterator[SqliteDataLayer]:
    with SqliteDataLayer(
        fresh_memory_url("report-case-link"), actor_id=REPORTER
    ) as dl:
        dl.create(make(as_Service, id_=REPORTER, name="Reporter"))
        yield dl


def _submit(dl: SqliteDataLayer, name: str) -> str:
    """Submit a report to the vendor; return the report's id."""
    result = run_in_act(
        SvcSubmitReportUseCase(
            dl,
            SubmitReportTriggerRequest(
                actor_id=REPORTER,
                report_name=name,
                report_content=f"{name}: details",
                recipient_id=VENDOR,
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            **use_case_ports(dl),
            clock=SystemClock(),
        )
    )
    assert result.offer is not None
    return str(result.offer["object"]["id"])


def _link(dl: SqliteDataLayer, report_id: str) -> VultronReportCaseLink:
    link = dl.read(VultronReportCaseLink.build_id(report_id))
    assert isinstance(link, VultronReportCaseLink), (
        f"no link is kept for report '{report_id}'"
    )
    assert link.report_id == report_id
    return link


def _vendor_case(case_id: str, report_id: str) -> as_VulnerabilityCase:
    """The case the vendor made for *report_id*, managing it itself."""
    participants = [
        make(
            as_CaseParticipant,
            attributed_to=actor_id,
            context=case_id,
            case_roles=roles,
        )
        for actor_id, roles in (
            (VENDOR, [CVDRole.CASE_OWNER, CVDRole.CASE_MANAGER]),
            (REPORTER, [CVDRole.REPORTER]),
        )
    ]
    case = make(
        as_VulnerabilityCase,
        id_=case_id,
        name=case_id.rsplit("/", 1)[-1],
        attributed_to=VENDOR,
        case_participants=list[str | as_CaseParticipant](participants),
        vulnerability_reports=[report_id],
    )
    for participant in participants:
        case.actor_participant_index[str(participant.attributed_to)] = (
            participant.id_
        )
    return case


def _receive_case(dl: SqliteDataLayer, case: as_VulnerabilityCase) -> None:
    event = received_event(
        create_case_activity(
            case, actor=VENDOR, to=[REPORTER], at=authored_at()
        ),
        at=dl,
        receiving_actor_id=REPORTER,
    )
    verdict = run_use_case(dl, event)
    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason


@pytest.mark.spec("PCR-05-001")
def test_each_submitted_report_is_linked_to_the_case_made_for_it(
    reporter_dl: SqliteDataLayer,
) -> None:
    first = _submit(reporter_dl, "First flaw")
    second = _submit(reporter_dl, "Second flaw")

    for report_id in (first, second):
        pending = _link(reporter_dl, report_id)
        assert pending.case_id is None
        assert pending.case_creator_id == VENDOR

    first_case = "https://example.org/cases/pcr05-first"
    _receive_case(reporter_dl, _vendor_case(first_case, first))

    assert _link(reporter_dl, first).case_id == first_case
    assert _link(reporter_dl, second).case_id is None

    second_case = "https://example.org/cases/pcr05-second"
    _receive_case(reporter_dl, _vendor_case(second_case, second))

    assert _link(reporter_dl, first).case_id == first_case
    assert _link(reporter_dl, second).case_id == second_case
