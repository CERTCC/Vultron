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
"""A report Offer delivered to the Vendor, for the CSAF receive-path tests.

The Offer is built with the factory, delivered through the parser and
extractor as the inbox delivers it, and handled by
``SubmitReportReceivedUseCase`` in the receiver's own store.
"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import JsonValue

from test.support.act_clock import clock_at
from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from test.support.received import received_event
from test.support.signing import resigned
from test.support.use_case_ports import use_case_ports
from test.wire.csaf._documents import section, vulnerability_report_document
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.config.actor import ActorConfig
from vultron.core.behaviors.case.case_actor_identity import case_actor_identity
from vultron.core.models.actor import VultronService
from vultron.core.models.attached_document import AttachedDocument
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.models.events.report import SubmitReportReceivedEvent
from vultron.core.models.report import (
    ReportAttachment,
    VulnerabilityReport,
)
from vultron.core.models.report_claims import ClaimOutcome, ClaimsReading
from vultron.core.models.use_case_result import HandlerResult
from vultron.core.services.report_case_proposal import used_claims
from vultron.core.use_cases.received.case_proposal import (
    CreateCaseProposalReceivedUseCase,
)
from vultron.core.use_cases.received.report import SubmitReportReceivedUseCase
from vultron.wire.as2.factories.report import rm_submit_report_activity
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.csaf.reader import read_report_attachments

VENDOR = "https://vendor.example.org/actors/vendor"
FINDER = "https://finder.example.org/actors/finder"
REPORT_ID = "https://finder.example.org/reports/widget"
CSAF_ID = f"{REPORT_ID}/csaf"
OTHER_ID = f"{REPORT_ID}/notes"
RECEIVED_AT = datetime(2026, 11, 1, 12, tzinfo=UTC)


def document(content: str, document_id: str = CSAF_ID) -> AttachedDocument:
    return make(
        AttachedDocument,
        id_=document_id,
        media_type="application/json",
        content=content,
    )


def csaf(data: dict[str, JsonValue]) -> AttachedDocument:
    return document(json.dumps(data))


class Receipt:
    """One delivery of a report Offer to the Vendor, and what it left behind."""

    def __init__(
        self,
        *attachments: ReportAttachment,
        report_id: str = REPORT_ID,
        receiver_name: str | None = None,
        receiver_id: str = VENDOR,
        report_name: str | None = "Widget overflow",
        report_summary: str | None = None,
        proposed_embargo_end: datetime | None = None,
        store_url: str = "sqlite:///:memory:",
    ) -> None:
        """*store_url* names the receiver's store; every handle opened for
        one actor from one URL reaches one store (DL-07-004), so a test that
        compares two receipts gives one of them a ``fresh_memory_url``."""
        self.report_id = report_id
        report = make(
            VulnerabilityReport,
            id_=report_id,
            attributed_to=FINDER,
            name=report_name,
            summary=report_summary,
            content="The widget overflows its buffer.",
            attachment=list(attachments) or None,
        )
        proposed = (
            make(
                as_EmbargoEvent,
                id_=f"{report_id}/proposed-embargo",
                start_time=RECEIVED_AT,
                end_time=proposed_embargo_end,
                context=report_id,
            )
            if proposed_embargo_end is not None
            else None
        )
        offer = rm_submit_report_activity(
            report,
            to=receiver_id,
            actor=FINDER,
            proposed_embargo=proposed,
            at=authored_at(),
        )
        event = received_event(offer, receiving_actor_id=receiver_id)
        assert isinstance(event, SubmitReportReceivedEvent)
        self.event = event
        self.dl = SqliteDataLayer(store_url, actor_id=receiver_id)
        self.dl.save(make(VultronService, id_=receiver_id, name=receiver_name))

    def handle(
        self,
        at: datetime = RECEIVED_AT,
        actor_config: ActorConfig | None = None,
    ) -> HandlerResult:
        """Handle the Offer inside an act at *at*, as the inbox does
        (ADR-0176), under the receiver's *actor_config* when given."""
        with clock_at(at):
            return run_in_act(
                SubmitReportReceivedUseCase(
                    self.dl,
                    self.event,
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    actor_config=actor_config,
                    **use_case_ports(self.dl),
                ),
                at=at,
            )

    def readings(self) -> list[ClaimsReading]:
        """The CSAF readings of the stored report, read again from it.

        Nothing stores a reading (CSAF-04-014): the report stays as received
        (VM-08-002), so its attachments are read again, as any later reader
        would read them (CSAF-04-015).
        """
        return read_report_attachments(
            self.stored_report().attachment,
            activity_id=self.event.activity_id,
            actor_id=FINDER,
        )

    def reading(self) -> ClaimsReading:
        [only] = self.readings()
        return only

    def proposal_outcomes(self) -> dict[str, ClaimOutcome]:
        """What the receiver's conversion took from the filling document.

        Computed again from the stored report and its readings, as any
        reader would (CSAF-04-015); a value it does not name stays display
        only.
        """
        return used_claims(self.stored_report(), self.readings())[1]

    def stored_report(self) -> VulnerabilityReport:
        report = self.dl.read(self.report_id)
        assert isinstance(report, VulnerabilityReport)
        return report

    def sent_bodies(self) -> list[dict[str, Any]]:
        return sent_bodies(self.dl)

    def proposal_body(self) -> dict[str, Any]:
        """The ``Create(CaseProposal)`` this receipt sent, as sealed."""
        return sent_create_of(self.dl, "CaseProposal")

    def proposal_body_without_case_inputs(self) -> dict[str, Any]:
        """The sent proposal with its ``caseInputs`` taken off, re-signed.

        What a proposer that converts no document would send, so the
        CASE_MANAGER fills the case from the carried Offer's document
        itself (CP-01-025, CP-01-029).
        """

        def strip(body: dict[str, Any]) -> None:
            body["object"].pop("caseInputs", None)

        return resigned(self.proposal_body(), alter=strip)


def logged(
    caplog: pytest.LogCaptureFixture, node: str, marker: str
) -> list[str]:
    """The INFO messages *node* logged that cite *marker*, in order."""
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.INFO
        and r.getMessage().startswith(f"{node}:")
        and marker in r.getMessage()
    ]


def creation_outcomes(
    caplog: pytest.LogCaptureFixture,
    case_id: str | None = None,
    node: str = "LogCaseInputClaimOutcomesNode",
) -> dict[str, ClaimOutcome]:
    """What case creation logged of each document value, by path.

    Read from the CASE_MANAGER's INFO log (CSAF-04-012), for the case
    *case_id* when given, else for every case created.  A value the log
    does not name stayed display only.  *node* names the logging node.
    """
    outcomes: dict[str, ClaimOutcome] = {}
    for message in logged(caplog, node, "(CSAF-04-012)"):
        if case_id is not None and f"for case '{case_id}'" not in message:
            continue
        outcome, path = message.split(": ", 1)[1].split(" ", 1)
        outcomes[path.split("'")[1]] = ClaimOutcome(outcome)
    return outcomes


def conversion_outcomes(
    caplog: pytest.LogCaptureFixture,
) -> dict[str, ClaimOutcome]:
    """What the receiver's conversion logged of each document value, by path.

    The receiver turns the document into ``caseInputs``, so it logs the
    outcomes (CSAF-04-012).
    """
    return creation_outcomes(caplog, node="ConvertReportToCaseProposalNode")


def sent_bodies(dl: SqliteDataLayer) -> list[dict[str, Any]]:
    """The sealed body of every activity *dl*'s outbox holds."""
    bodies = [
        read_sealed_body_dict(dl, activity_id)
        for activity_id in dl.outbox_list()
    ]
    assert all(body is not None for body in bodies)
    return [body for body in bodies if body is not None]


def sent_create_of(dl: SqliteDataLayer, object_type: str) -> dict[str, Any]:
    """The one ``Create`` of an *object_type* *dl*'s outbox holds, as sealed."""
    [body] = [
        b
        for b in sent_bodies(dl)
        if b["type"] == "Create"
        and isinstance(b.get("object"), dict)
        and b["object"].get("type") == object_type
    ]
    return body


def schema_invalid() -> dict[str, JsonValue]:
    data = vulnerability_report_document()
    section(data, "document", "tracking")["status"] = "unknown-status"
    return data


class CaseManager:
    """A separate CASE_MANAGER, in its own store, that a proposal reaches."""

    def __init__(self, store_url: str = "sqlite:///:memory:") -> None:
        case_actor_id = case_actor_identity()
        assert case_actor_id is not None, "the CaseActor URL is configured"
        self.actor_id = case_actor_id
        self.dl = SqliteDataLayer(store_url, actor_id=case_actor_id)
        self.dl.save(make(VultronService, id_=case_actor_id))

    def receive(
        self, body: dict[str, Any], at: datetime = RECEIVED_AT
    ) -> HandlerResult:
        """Deliver the sealed *body* and handle it, inside an act at *at*."""
        return self.receive_activity(parse_activity(body), at=at)

    def receive_activity(
        self, activity: as_Activity, at: datetime = RECEIVED_AT
    ) -> HandlerResult:
        """Deliver *activity* and handle it, inside an act at *at*."""
        event = received_event(
            activity, at=self.dl, receiving_actor_id=self.actor_id
        )
        assert isinstance(event, CreateCaseProposalReceivedEvent)
        with clock_at(at):
            return run_in_act(
                CreateCaseProposalReceivedUseCase(
                    self.dl,
                    event,
                    sync_port=SyncActivityAdapter(self.dl),
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    wire_render_port=As2WireRenderAdapter(),
                ),
                at=at,
            )

    def cases(self) -> list[VulnerabilityCase]:
        return [
            c
            for c in self.dl.list_objects("VulnerabilityCase")
            if isinstance(c, VulnerabilityCase)
        ]

    def case(self) -> VulnerabilityCase:
        [case] = self.cases()
        return case

    def case_create_body(self) -> dict[str, Any]:
        """The ``Create(VulnerabilityCase)`` this CASE_MANAGER sent, as sealed."""
        return sent_create_of(self.dl, "VulnerabilityCase")
