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
"""The invite route reads the case's original report again (CSAF-02-008).

Core never imports the CSAF reader, so the route reads the original
report's attachments at the edge and hands the readings to the trigger
(ARCH-01-001, ADR-0220).
"""

import json
from typing import cast

import pytest
from fastapi import BackgroundTasks

from test.support.objects import make
from test.wire.csaf._documents import vulnerability_report_document
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driving.fastapi.routers.trigger_actor import (
    invitations,
)
from vultron.adapters.driving.fastapi.routers.trigger_actor.invitations import (
    _original_report_readings,
)
from vultron.core.models.attached_document import AttachedDocument
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.report import VulnerabilityReport
from vultron.core.ports.trigger_dispatcher import TriggerDispatcher
from vultron.core.use_cases.triggers.request_bodies import (
    InviteActorToCaseRequest,
)
from vultron.core.use_cases.triggers.requests import (
    InviteActorToCaseTriggerRequest,
)
from vultron.enums.roles import CVDRole

OWNER = "https://vendor.example.org/actors/vendor"
FINDER = "https://finder.example.org/actors/finder"
REPORT_ID = "https://finder.example.org/reports/widget"


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER)


def _case(dl: SqliteDataLayer, *attachments: AttachedDocument) -> str:
    report = make(
        VulnerabilityReport,
        id_=REPORT_ID,
        attributed_to=FINDER,
        name="Widget overflow",
        content="The widget overflows its buffer.",
        attachment=list(attachments) or None,
    )
    dl.create(report)
    case = make(
        VulnerabilityCase,
        name="Widget overflow",
        vulnerability_reports=[report.id_],
        attributed_to=OWNER,
    )
    dl.create(case)
    return case.id_


@pytest.mark.spec("CSAF-02-008")
def test_the_route_reads_the_original_reports_csaf_document(
    dl: SqliteDataLayer,
) -> None:
    csaf = make(
        AttachedDocument,
        id_=f"{REPORT_ID}/csaf",
        media_type="application/json",
        content=json.dumps(vulnerability_report_document()),
    )
    case_id = _case(dl, csaf)

    [reading] = _original_report_readings(dl, case_id, OWNER)

    assert [p.product_id for p in reading.claims.products] == ["WIDGET-1"]


def test_a_report_with_no_csaf_document_gives_no_reading(
    dl: SqliteDataLayer,
) -> None:
    case_id = _case(dl)

    assert _original_report_readings(dl, case_id, OWNER) == []


def test_an_unknown_case_gives_no_reading(dl: SqliteDataLayer) -> None:
    assert (
        _original_report_readings(dl, "https://example.org/cases/none", OWNER)
        == []
    )


def _routed_request(
    dl: SqliteDataLayer,
    monkeypatch: pytest.MonkeyPatch,
    case_id: str,
    names: list[str],
    stub_summary: str | None = None,
) -> InviteActorToCaseTriggerRequest:
    """The trigger request the route builds for *names*."""
    captured: dict[str, InviteActorToCaseTriggerRequest] = {}

    def run_trigger(
        request: InviteActorToCaseTriggerRequest, **_: object
    ) -> None:
        captured["request"] = request

    monkeypatch.setattr(invitations, "run_trigger", run_trigger)
    invitations.trigger_invite_actor_to_case(
        OWNER,
        InviteActorToCaseRequest(
            case_id=case_id,
            invitee_id="https://other.example.org/actors/other",
            roles=[CVDRole.VENDOR],
            csaf_vendor_names=names,
            stub_summary=stub_summary,
        ),
        BackgroundTasks(),
        dispatcher=cast(TriggerDispatcher, None),
        actor_dl=dl,
    )
    return captured["request"]


@pytest.mark.spec("CSAF-02-008")
def test_the_route_reads_the_report_only_when_vendor_names_are_given(
    dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    csaf = make(
        AttachedDocument,
        id_=f"{REPORT_ID}/csaf",
        media_type="application/json",
        content=json.dumps(vulnerability_report_document()),
    )
    case_id = _case(dl, csaf)

    named = _routed_request(dl, monkeypatch, case_id, ["Example Vendor"])
    unnamed = _routed_request(dl, monkeypatch, case_id, [])

    assert named.csaf_vendor_names == ["Example Vendor"]
    assert len(named.claims_readings) == 1
    assert unnamed.claims_readings == []


@pytest.mark.spec("CM-17-020")
def test_the_route_forwards_the_owners_chosen_summary(
    dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The summary the Owner names for its Invite reaches the trigger
    request, since the Owner does not write its own case copy (PCR-03-002)."""
    csaf = make(
        AttachedDocument,
        id_=f"{REPORT_ID}/csaf",
        media_type="application/json",
        content=json.dumps(vulnerability_report_document()),
    )
    case_id = _case(dl, csaf)

    chosen = _routed_request(
        dl, monkeypatch, case_id, [], stub_summary="A flaw in a widget"
    )
    unchosen = _routed_request(dl, monkeypatch, case_id, [])

    assert chosen.stub_summary == "A flaw in a widget"
    assert unchosen.stub_summary is None
