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
"""A ``ParticipantStatus`` activity names its case, never a report (CLP-07-007).

Both of the production builders of ``Add(ParticipantStatus)`` run here on a
case that holds a report: the CASE_MANAGER's, which records each status of
a case it creates from a report, and a participant's, which reports its own
status once the case exists.  Each sets ``context`` to the case URI.
"""

from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.case_creation import REPORT, accept_case_proposal
from test.support.ledger import ledger_entries
from test.support.objects import make
from vultron.core.models._helpers import _as_id
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.em import EM
from vultron.core.use_cases.triggers.case import (
    SvcAddReportToCaseUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AddReportToCaseTriggerRequest,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

from ._ledger_network import MANAGER, OWNER, LedgerNetwork
from ._owner_triggers import (
    add_status,
    new_bodies,
    owner_network,
    trigger_ports,
)

_STATUS_ADD = "add_participant_status_to_participant"


def _object_context(snapshot: dict[str, Any]) -> object:
    carried = snapshot.get("object")
    assert isinstance(carried, dict), carried
    return carried.get("context")


@pytest.mark.spec("CLP-07-007")
def test_the_status_entries_of_a_case_made_from_a_report_name_the_case() -> (
    None
):
    """The CASE_MANAGER creates a case from a report and records each
    participant's later statuses as ``Add(ParticipantStatus)`` entries.
    Each one, and the status it carries, names the case, not the report."""
    creation = accept_case_proposal()
    case = creation.case()
    assert REPORT in [str(_as_id(r)) for r in case.vulnerability_reports]

    status_adds = [
        e.payload_snapshot
        for e in ledger_entries(creation.dl, case.id_)
        if e.semantic_type == _STATUS_ADD
    ]

    assert status_adds, "the creation recorded no later status"
    assert [s.get("context") for s in status_adds] == [case.id_] * len(
        status_adds
    )
    assert [_object_context(s) for s in status_adds] == [case.id_] * len(
        status_adds
    )


def _the_case_holds_a_report(net: LedgerNetwork) -> str:
    """The Owner adds a report to the case through the CASE_MANAGER, and
    its replica applies the entry; returns the report's id."""
    dl = net.stores[OWNER]
    report = make(
        as_VulnerabilityReport,
        name="A report",
        content="A flaw in a widget",
        attributed_to=OWNER,
    )
    dl.save(report)
    run_in_act(
        SvcAddReportToCaseUseCase(
            dl,
            AddReportToCaseTriggerRequest(
                actor_id=OWNER, case_id=net.case_id, report_id=report.id_
            ),
            **trigger_ports(dl),
        )
    )
    for _type, verdict in net.deliver(OWNER, to=MANAGER):
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            verdict.reason
        )
    net.replay_ledger(OWNER)
    assert report.id_ in [
        str(_as_id(r)) for r in net.case(OWNER).vulnerability_reports
    ]
    return report.id_


@pytest.mark.spec("CLP-07-007")
def test_a_participants_status_report_names_the_case_not_its_report() -> None:
    """Once the case holds the Owner's report, the Owner reports its own
    status.  The ``Add(ParticipantStatus)`` it sends, and the status it
    carries, name the case, and the CASE_MANAGER's ledger entry for it
    names the case too."""
    net = owner_network("https://example.org/cases/status-context", EM.NONE)
    dl = net.stores[OWNER]
    report_id = _the_case_holds_a_report(net)
    queued_before = set(dl.outbox_list())

    run_in_act(add_status(dl, net.case_id))

    sent = new_bodies(dl, queued_before)
    (status_add,) = [
        body
        for body in sent
        if (body.get("object") or {}).get("type") == "ParticipantStatus"
    ]
    assert status_add["context"] == net.case_id
    assert _object_context(status_add) == net.case_id
    assert report_id not in (
        status_add["context"],
        _object_context(status_add),
    )

    for _type, verdict in net.deliver(OWNER, to=MANAGER):
        assert verdict.disposition is HandlerDisposition.APPLIED, (
            verdict.reason
        )
    (entry,) = [
        e
        for e in ledger_entries(net.stores[MANAGER], net.case_id)
        if e.committed_act_id() == status_add["id"]
    ]
    assert entry.context == net.case_id
    assert entry.payload_snapshot["context"] == net.case_id
