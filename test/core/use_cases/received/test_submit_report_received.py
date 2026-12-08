#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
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
"""Tests for SubmitReportReceivedUseCase: log messages, proposal flow, offer addressing.

ADR-0041: SubmitReportReceivedUseCase no longer creates a VulnerabilityCase.
Instead it writes a pending VultronReportCaseLink and sends Create(CaseProposal).
"""

from collections.abc import Callable

import pytest
from py_trees.behaviour import Behaviour

from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make, with_times
from test.support.received import (
    assert_held_only_as_received,
    received_record,
    with_evidence,
)
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.config.actor import ActorConfig
from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderRule,
)
from vultron.core.models.activity import VultronActivity
from vultron.core.models.events import MessageSemantics
from vultron.core.models.events.report import SubmitReportReceivedEvent
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.report import SubmitReportReceivedUseCase

pytestmark = pytest.mark.usefixtures("case_actor_service_url")


class TestSubmitReportLogMessages:
    """Tests that SubmitReportReceivedUseCase emits clear log messages."""

    def test_submit_report_log_identifies_vendor_and_report(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """SubmitReportReceivedUseCase logs vendor actor and report IDs.

        Per HP-09-001, SubmitReportReceivedUseCase uses receiving_actor_id
        (from activity.to) to create a case.  The log must identify both the
        receiving actor and the report being received.  Per D5-6-STATE.
        """
        import logging

        from vultron.core.models.actor import VultronService

        report = make(
            VulnerabilityReport, id_="https://example.org/reports/r-log-1"
        )
        activity = make(
            VultronActivity,
            id_="https://example.org/activities/submit-log-1",
            type_="Offer",
            actor="https://example.org/users/finder",
            to=["https://example.org/actors/vendor"],
        )
        event = with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id="https://example.org/activities/submit-log-1",
                actor_id="https://example.org/users/finder",
                object_=report,
                activity=activity,
                receiving_actor_id="https://example.org/actors/vendor",
            )
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://example.org/actors/vendor",
        )
        # ProposeReportCaseToActorNode sends the vendor's own actor record
        # inline as the proposal Create's actor (CP-01-010).
        dl.save(make(VultronService, id_="https://example.org/actors/vendor"))

        with caplog.at_level(logging.INFO):
            run_in_act(
                SubmitReportReceivedUseCase(
                    dl,
                    event,
                    trigger_activity=TriggerActivityAdapter(dl),
                    **use_case_ports(dl),
                )
            )

        log_text = " ".join(r.message for r in caplog.records)
        assert "https://example.org/actors/vendor" in log_text, (
            "Log must include the vendor (receiving) actor ID"
        )
        assert "https://example.org/reports/r-log-1" in log_text, (
            "Log must include the report ID"
        )


class TestSubmitReportCreatesCase:
    """Tests that SubmitReportReceivedUseCase writes a pending proposal at RM.RECEIVED.

    Per ADR-0041, SubmitReportReceivedUseCase now writes a pending
    VultronReportCaseLink and sends Create(CaseProposal) to the CaseActor.
    It does NOT create a VulnerabilityCase locally.
    """

    VENDOR_ID = "https://example.org/actors/vendor"
    FINDER_ID = "https://example.org/users/finder"
    REPORT_ID = "https://example.org/reports/r-case-1"
    OFFER_ID = "https://example.org/activities/offer-case-1"

    def _make_event_and_dl(
        self,
        report_id: str = REPORT_ID,
        offer_id: str = OFFER_ID,
        vendor_id: str = VENDOR_ID,
        finder_id: str = FINDER_ID,
    ) -> tuple[SubmitReportReceivedEvent, SqliteDataLayer]:
        from vultron.core.models.actor import VultronService

        report = make(VulnerabilityReport, id_=report_id)
        activity = make(
            VultronActivity,
            id_=offer_id,
            type_="Offer",
            actor=finder_id,
            to=[vendor_id],
        )
        event = with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id=offer_id,
                actor_id=finder_id,
                object_=report,
                activity=activity,
                receiving_actor_id=vendor_id,
            )
        )
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self.VENDOR_ID,  # the receiving vendor's own store
        )
        dl.save(report)
        vendor_actor = make(VultronService, id_=vendor_id)
        dl.save(vendor_actor)
        return event, dl

    def test_submit_report_creates_case_at_received(self) -> None:
        """SubmitReportReceivedUseCase writes a pending VultronReportCaseLink (ADR-0041).

        Per ADR-0041, the vendor no longer creates a VulnerabilityCase.
        Instead it writes a pending link and sends Create(CaseProposal).
        """
        event, dl = self._make_event_and_dl()
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        link_id = VultronReportCaseLink.build_id(self.REPORT_ID)
        link = dl.read(link_id)
        assert isinstance(link, VultronReportCaseLink), (
            "Expected a pending VultronReportCaseLink (ADR-0041)"
        )
        assert link.report_id == self.REPORT_ID
        assert link.case_id is None

    @pytest.mark.spec("CLP-02-013")
    def test_report_receipt_writes_no_case_ledger_entry(self) -> None:
        """CLP-02-013: report receipt comes before the case, so no ledger entry.

        No ledger exists until the CASE_MANAGER creates the case (ADR-0041).
        """
        event, dl = self._make_event_and_dl()
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        assert dl.list_objects("CaseLedgerEntry") == []

    def test_submit_report_creates_vendor_participant_at_received(
        self,
    ) -> None:
        """ADR-0041: no VulnerabilityCase → no CaseParticipant created by vendor."""
        event, dl = self._make_event_and_dl()
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        participants = dl.get_all("CaseParticipant")
        vendor_participants = [
            p
            for p in participants
            if (p.get("data_", {}) or {}).get("attributed_to")
            == self.VENDOR_ID
        ]
        assert len(vendor_participants) == 0, (
            "ADR-0041: vendor must not create CaseParticipant records"
            " before the CaseActor confirms the case"
        )

    def test_submit_report_creates_finder_participant_accepted(self) -> None:
        """ADR-0041: no CaseParticipant with RM.ACCEPTED created by vendor tree."""
        event, dl = self._make_event_and_dl()
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        statuses = [
            ParticipantStatus.model_validate(
                with_times(ParticipantStatus, row["data_"])
            )
            for row in dl.get_all("ParticipantStatus")
        ]
        finder_accepted = [
            s
            for s in statuses
            if s.attributed_to == self.FINDER_ID and s.rm.state == RM.ACCEPTED
        ]
        assert len(finder_accepted) == 0, (
            "ADR-0041: vendor must not create finder ParticipantStatus records"
            " before the CaseActor confirms the case"
        )

    def test_submit_report_case_creation_is_idempotent(self) -> None:
        """Calling SubmitReportReceivedUseCase twice creates only one pending link (ADR-0041)."""
        event, dl = self._make_event_and_dl()
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        links = [
            obj
            for obj in dl.list_objects("ReportCaseLink")
            if isinstance(obj, VultronReportCaseLink)
            and obj.report_id == self.REPORT_ID
        ]
        assert len(links) == 1, (
            "Expected exactly one VultronReportCaseLink after idempotent calls"
        )

    def test_submit_report_uses_store_owner_when_no_receiving_actor(
        self,
    ) -> None:
        """When receiving_actor_id is absent the store owner processes the submission.

        Absent-stamp path (CLP-10-005): resolve_receiving_actor_id falls back to
        dl.actor_id (VENDOR_ID). The store owner is in activity.to so the report
        is persisted and a pending VultronReportCaseLink is written rather than
        the submission being dropped.
        """

        report = make(
            VulnerabilityReport, id_="https://example.org/reports/r-nostamp-1"
        )
        activity = make(
            VultronActivity,
            id_="https://example.org/activities/offer-nostamp-1",
            type_="Offer",
            actor=self.FINDER_ID,
            to=[self.VENDOR_ID],
        )
        event = with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id="https://example.org/activities/offer-nostamp-1",
                actor_id=self.FINDER_ID,
                object_=report,
                activity=activity,
                receiving_actor_id=None,
            )
        )
        from vultron.core.models.actor import VultronService

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=self.VENDOR_ID)
        dl.save(report)
        dl.save(make(VultronService, id_=self.VENDOR_ID))

        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        stored = dl.read(report.id_)
        assert stored is not None, (
            "Report must be persisted even when receiving_actor_id is absent"
            " (store-owner fallback, CLP-10-005)"
        )
        link_id = VultronReportCaseLink.build_id(report.id_)
        link = dl.read(link_id)
        assert isinstance(link, VultronReportCaseLink), (
            "VultronReportCaseLink must be created when store owner is in"
            " activity.to and receiving_actor_id is absent (CLP-10-005)"
        )

    def test_submit_report_refuses_when_not_in_to(self) -> None:
        """An Offer whose ``to`` does not name the receiver creates no case.

        The addressee door refuses it before anything is stored, with a
        WARNING (HP-01-005, HP-09-001).
        """
        report = make(
            VulnerabilityReport, id_="https://example.org/reports/r-no-to-1"
        )
        activity = make(
            VultronActivity,
            id_="https://example.org/activities/offer-no-to-1",
            type_="Offer",
            actor=self.FINDER_ID,
        )
        event = with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id="https://example.org/activities/offer-no-to-1",
                actor_id=self.FINDER_ID,
                object_=report,
                activity=activity,
                receiving_actor_id=self.VENDOR_ID,
            )
        )
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self.VENDOR_ID,
        )

        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        all_cases = dl.get_all("VulnerabilityCase")
        assert all_cases == [], (
            "Expected no VulnerabilityCase when receiving actor not in to"
        )


class TestSubmitReportAutoCreateCasePolicy:
    """auto_create_case policy gating of SubmitReportReceivedUseCase (CM-15-001)."""

    VENDOR_ID = "https://example.org/actors/vendor"
    FINDER_ID = "https://example.org/users/finder"
    REPORT_ID = "https://example.org/reports/r-policy-1"
    OFFER_ID = "https://example.org/activities/offer-policy-1"

    def _make_event_and_dl(
        self,
    ) -> tuple[SubmitReportReceivedEvent, SqliteDataLayer]:
        from vultron.core.models.actor import VultronService

        report = make(VulnerabilityReport, id_=self.REPORT_ID)
        activity = make(
            VultronActivity,
            id_=self.OFFER_ID,
            type_="Offer",
            actor=self.FINDER_ID,
            to=[self.VENDOR_ID],
        )
        event = with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id=self.OFFER_ID,
                actor_id=self.FINDER_ID,
                object_=report,
                activity=activity,
                receiving_actor_id=self.VENDOR_ID,
            )
        )
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self.VENDOR_ID,  # the receiving vendor's own store
        )
        dl.save(make(VultronService, id_=self.VENDOR_ID))
        return event, dl

    @pytest.mark.spec("DL-06-006")
    @pytest.mark.spec("CLP-10-017")
    def test_auto_create_disabled_stores_report_and_offer_no_case(
        self,
    ) -> None:
        """AC-2: auto_create_case=False keeps report + Offer but no case.

        The store holds no ingress row: the Offer is kept only as intake
        archived it, never under the id its sender chose (DL-06-006).
        """
        from vultron.config.actor import ActorConfig

        event, dl = self._make_event_and_dl()
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                actor_config=ActorConfig(auto_create_case=False),
                **use_case_ports(dl),
            )
        )

        # The report is persisted; the Offer(VulnerabilityReport) is held as received.
        assert dl.read(self.REPORT_ID) is not None
        assert_held_only_as_received(dl, self.OFFER_ID)
        assert dl.get_all("Offer") == []
        # No VulnerabilityCase is created.
        assert dl.get_all("VulnerabilityCase") == []

    def test_auto_create_disabled_leaves_outbox_empty(self) -> None:
        """AC-2: auto_create_case=False leaves the receiver's outbox empty."""
        from vultron.config.actor import ActorConfig

        event, dl = self._make_event_and_dl()
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                actor_config=ActorConfig(auto_create_case=False),
                **use_case_ports(dl),
            )
        )

        assert dl.outbox_list() == []

    def test_auto_create_enabled_creates_case(self) -> None:
        """AC-1: auto_create_case=True (explicit) writes a pending link (ADR-0041)."""
        from vultron.config.actor import ActorConfig

        event, dl = self._make_event_and_dl()
        dl.save(make(VulnerabilityReport, id_=self.REPORT_ID))
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                actor_config=ActorConfig(auto_create_case=True),
                **use_case_ports(dl),
            )
        )

        link_id = VultronReportCaseLink.build_id(self.REPORT_ID)
        assert isinstance(dl.read(link_id), VultronReportCaseLink)

    def test_no_actor_config_creates_case(self) -> None:
        """AC-1: absent ActorConfig preserves always-send-proposal behavior (ADR-0041)."""
        event, dl = self._make_event_and_dl()
        dl.save(make(VulnerabilityReport, id_=self.REPORT_ID))
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        link_id = VultronReportCaseLink.build_id(self.REPORT_ID)
        assert isinstance(dl.read(link_id), VultronReportCaseLink)


class TestOfferAddressingSemantics:
    """Tests for HP-09-001 / HP-09-002: Offer(VulnerabilityReport) to/cc
    addressing semantics.
    """

    VENDOR_ID = "https://example.org/actors/vendor"
    OTHER_ID = "https://example.org/actors/other"
    FINDER_ID = "https://example.org/users/finder"
    REPORT_ID = "https://example.org/reports/r-addr-1"
    OFFER_ID = "https://example.org/activities/offer-addr-1"

    def _make_event(
        self,
        to: list[str] | None = None,
        target: str | None = None,
        receiving_actor_id: str | None = None,
    ) -> SubmitReportReceivedEvent:
        report = make(VulnerabilityReport, id_=self.REPORT_ID)
        activity = make(
            VultronActivity,
            id_=self.OFFER_ID,
            type_="Offer",
            actor=self.FINDER_ID,
            to=to,
            target=target,
        )
        return with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id=self.OFFER_ID,
                actor_id=self.FINDER_ID,
                object_=report,
                activity=activity,
                receiving_actor_id=receiving_actor_id,
            )
        )

    def _make_dl(self) -> SqliteDataLayer:
        from vultron.core.models.actor import VultronService

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self.VENDOR_ID,  # the receiving vendor's own store
        )
        dl.save(make(VulnerabilityReport, id_=self.REPORT_ID))
        dl.save(make(VultronService, id_=self.VENDOR_ID))
        return dl

    def test_receiving_actor_in_to_creates_case(self) -> None:
        """HP-09-001: Receiving actor in Offer.to → pending link written (ADR-0041)."""
        event = self._make_event(
            to=[self.VENDOR_ID], receiving_actor_id=self.VENDOR_ID
        )
        dl = self._make_dl()

        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        link_id = VultronReportCaseLink.build_id(self.REPORT_ID)
        assert isinstance(dl.read(link_id), VultronReportCaseLink), (
            "Expected pending VultronReportCaseLink when receiving actor in to"
        )

    @pytest.mark.spec("CLP-10-021")
    def test_submit_report_trailing_slash_recipient_creates_case(self) -> None:
        """A trailing slash on the ``to:`` entry still addresses the receiver.

        ``receiving_actor_id`` is canonicalised by the inbox adapter while the
        sender's ``to:`` is not, so exact string membership discarded an Offer
        that had in fact been delivered to this actor (HP-09-001, #2667).
        """
        event = self._make_event(
            to=[self.VENDOR_ID + "/"], receiving_actor_id=self.VENDOR_ID
        )
        dl = self._make_dl()

        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        link_id = VultronReportCaseLink.build_id(self.REPORT_ID)
        assert isinstance(dl.read(link_id), VultronReportCaseLink)

    def test_submit_report_short_id_recipient_is_not_the_receiver(
        self,
    ) -> None:
        """A bare slug in ``to:`` is not treated as this actor's URI.

        ``vendor`` names an actor under *some* authority, not necessarily
        this one, so normalisation stops at the trailing slash.
        """
        event = self._make_event(
            to=["vendor"], receiving_actor_id=self.VENDOR_ID
        )
        dl = self._make_dl()

        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        link_id = VultronReportCaseLink.build_id(self.REPORT_ID)
        assert dl.read(link_id) is None

    def _make_wire_event(
        self, to: str, cc: list[str]
    ) -> SubmitReportReceivedEvent:
        """The event the inbox builds from a wire ``Offer(VulnerabilityReport)``
        with *cc*.

        Goes through the extractor, the edge where ``cc`` is dropped
        (ADR-0109), so the handler sees exactly what a real delivery gives it.
        """
        from test.support.received import received_event
        from vultron.wire.as2.factories import rm_submit_report_activity
        from vultron.wire.as2.vocab.objects.vulnerability_report import (
            as_VulnerabilityReport,
        )

        offer = rm_submit_report_activity(
            make(
                as_VulnerabilityReport,
                id_=self.REPORT_ID,
                name="r",
                content="c",
            ),
            to=to,
            actor=self.FINDER_ID,
            cc=cc,
            id_=self.OFFER_ID,
            at=authored_at(),
        )
        assert offer.cc == cc  # the wire model still parses it
        event = received_event(offer)
        assert isinstance(event, SubmitReportReceivedEvent)
        return event.model_copy(update={"receiving_actor_id": self.VENDOR_ID})

    @pytest.mark.spec("HP-10-001")
    @pytest.mark.spec("HP-10-002")
    def test_receiving_actor_in_cc_logs_warning_no_case(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """HP-10-001, HP-10-002: receiver only in cc → no case, WARNING logged.

        The vendor is only in the wire Offer's ``cc``.  The extractor does not
        carry ``cc`` into core (ADR-0109), so the handler sees a receiver that
        is not in ``to``, refuses the Offer at the addressee door, and its
        WARNING says a copy naming it only in ``cc`` is not addressed to it.
        """
        import logging

        event = self._make_wire_event(to=self.OTHER_ID, cc=[self.VENDOR_ID])
        assert event.activity is not None
        assert event.activity.cc is None
        dl = self._make_dl()

        with caplog.at_level(logging.WARNING):
            run_in_act(
                SubmitReportReceivedUseCase(
                    dl,
                    event,
                    trigger_activity=TriggerActivityAdapter(dl),
                    **use_case_ports(dl),
                )
            )

        all_cases = dl.get_all("VulnerabilityCase")
        assert all_cases == [], (
            "Expected no case when receiving actor only in cc"
        )

        warning_text = " ".join(
            r.message for r in caplog.records if r.levelno >= logging.WARNING
        )
        assert "only in cc" in warning_text, (
            "Expected a WARNING naming cc addressing"
        )

    @pytest.mark.spec("HP-09-001")
    def test_receiving_actor_in_neither_logs_warning_no_case(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """HP-09-001: Receiving actor in neither to nor cc → WARNING, no case."""
        import logging

        event = self._make_event(
            to=[self.OTHER_ID], receiving_actor_id=self.VENDOR_ID
        )
        dl = self._make_dl()

        with caplog.at_level(logging.WARNING):
            run_in_act(
                SubmitReportReceivedUseCase(
                    dl,
                    event,
                    trigger_activity=TriggerActivityAdapter(dl),
                    **use_case_ports(dl),
                )
            )

        all_cases = dl.get_all("VulnerabilityCase")
        assert all_cases == [], (
            "Expected no case when receiving actor not in to or cc"
        )

        warning_text = " ".join(
            r.message for r in caplog.records if r.levelno >= logging.WARNING
        )
        assert self.VENDOR_ID in warning_text, (
            "Expected WARNING to mention the receiving actor ID"
        )

    @pytest.mark.spec("HP-09-001")
    @pytest.mark.spec("HP-09-002")
    def test_offer_target_not_consulted_to_wins(self) -> None:
        """HP-09-002: Offer.target is not consulted; to field determines proposal (ADR-0041).

        With target=OTHER_ID but to=[VENDOR_ID] and receiving_actor_id=VENDOR_ID,
        a pending VultronReportCaseLink must be written (target is ignored).
        """
        event = self._make_event(
            to=[self.VENDOR_ID],
            target=self.OTHER_ID,
            receiving_actor_id=self.VENDOR_ID,
        )
        dl = self._make_dl()

        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        link_id = VultronReportCaseLink.build_id(self.REPORT_ID)
        assert isinstance(dl.read(link_id), VultronReportCaseLink), (
            "Expected pending VultronReportCaseLink when receiving actor in to,"
            " even if target differs"
        )

    @pytest.mark.spec("HP-09-002")
    def test_offer_target_set_but_not_in_to_no_case(self) -> None:
        """HP-09-002 inverse: target=VENDOR_ID but to=[OTHER_ID] → no case.

        Even though target matches the receiving actor, the use case must
        only consult to/cc — not target.
        """
        event = self._make_event(
            to=[self.OTHER_ID],
            target=self.VENDOR_ID,
            receiving_actor_id=self.VENDOR_ID,
        )
        dl = self._make_dl()

        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        all_cases = dl.get_all("VulnerabilityCase")
        assert all_cases == [], (
            "Expected no case when receiving actor in target but not in to"
        )


class TestSubmitReportStoresOfferRecord:
    """SubmitReportReceivedUseCase stores VultronOfferRecord for trigger-side lookup.

    Per ADR-0035 DL-06-002: domain facts from the inbound Offer MUST be captured
    as core state so the receiver's trigger paths (validate/invalidate/close) can
    look them up without re-reading the stored wire Offer activity.
    """

    VENDOR_ID = "https://example.org/actors/vendor"
    FINDER_ID = "https://example.org/users/finder"
    REPORT_ID = "https://example.org/reports/r-offer-rec-1"
    OFFER_ID = "https://example.org/activities/offer-rec-1"

    def _make_event_and_dl(
        self,
    ) -> tuple[SubmitReportReceivedEvent, SqliteDataLayer]:
        from vultron.core.models.actor import VultronService

        report = make(VulnerabilityReport, id_=self.REPORT_ID)
        activity = make(
            VultronActivity,
            id_=self.OFFER_ID,
            type_="Offer",
            actor=self.FINDER_ID,
            to=[self.VENDOR_ID],
        )
        event = with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id=self.OFFER_ID,
                actor_id=self.FINDER_ID,
                object_=report,
                activity=activity,
                receiving_actor_id=self.VENDOR_ID,
            )
        )
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=self.VENDOR_ID,  # the receiving vendor's own store
        )
        dl.save(make(VultronService, id_=self.VENDOR_ID))
        return event, dl

    def test_stores_offer_record_on_received(self) -> None:
        """SubmitReportReceivedUseCase creates VultronOfferRecord in DataLayer."""
        from vultron.core.models.offer_record import VultronOfferRecord

        event, dl = self._make_event_and_dl()
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        record_id = VultronOfferRecord.build_id(self.OFFER_ID)
        record = dl.read(record_id)
        assert isinstance(record, VultronOfferRecord), (
            "Expected VultronOfferRecord stored for received Offer"
        )
        assert record.offer_id == self.OFFER_ID
        assert record.report_id == self.REPORT_ID
        assert record.offer_actor_id == self.FINDER_ID
        assert self.VENDOR_ID in record.offer_to

    def test_offer_record_is_idempotent(self) -> None:
        """Calling SubmitReportReceivedUseCase twice creates only one VultronOfferRecord."""
        from vultron.core.models.offer_record import VultronOfferRecord

        event, dl = self._make_event_and_dl()
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )
        run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                **use_case_ports(dl),
            )
        )

        record_id = VultronOfferRecord.build_id(self.OFFER_ID)
        records = [
            r for r in dl.get_all("OfferRecord") if r.get("id_") == record_id
        ]
        assert len(records) == 1, (
            "Expected exactly one VultronOfferRecord after idempotent calls"
        )


class TestSubmitReportUnresolvableReceiver:
    """No receiver → nothing is written (#2667).

    The report, Offer and OfferRecord used to be stored *before* the receiver
    was resolved, so a refusal left them behind in a store nobody owned.
    """

    FINDER_ID = "https://example.org/users/finder"
    VENDOR_ID = "https://example.org/actors/vendor"
    REPORT_ID = "https://example.org/reports/r-anon-1"
    OFFER_ID = "https://example.org/activities/offer-anon-1"

    def test_submit_report_unresolvable_receiver_writes_nothing(
        self, anonymous_store: Callable[[SqliteDataLayer], SqliteDataLayer]
    ) -> None:
        from vultron.core.models.offer_record import VultronOfferRecord
        from vultron.errors import VultronValidationError

        activity = make(
            VultronActivity,
            id_=self.OFFER_ID,
            type_="Offer",
            actor=self.FINDER_ID,
            to=[self.VENDOR_ID],
        )
        event = with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id=self.OFFER_ID,
                actor_id=self.FINDER_ID,
                object_=make(VulnerabilityReport, id_=self.REPORT_ID),
                activity=activity,
                receiving_actor_id=None,
            )
        )
        inner = SqliteDataLayer("sqlite:///:memory:", actor_id=self.VENDOR_ID)
        store = anonymous_store(inner)

        with pytest.raises(VultronValidationError):
            run_in_act(
                SubmitReportReceivedUseCase(
                    store,
                    event,
                    **use_case_ports(store),
                )
            )

        assert inner.read(self.REPORT_ID) is None
        assert inner.read(self.OFFER_ID) is None
        assert inner.read(VultronOfferRecord.build_id(self.OFFER_ID)) is None


class TestSubmitReportDisposition:
    """Each SubmitReportReceivedUseCase exit reports what it did (#2255)."""

    VENDOR_ID = "https://example.org/actors/vendor"
    OTHER_ID = "https://example.org/actors/other"
    FINDER_ID = "https://example.org/users/finder"
    REPORT_ID = "https://example.org/reports/r-disp-1"
    OFFER_ID = "https://example.org/activities/offer-disp-1"

    def _run(
        self,
        to: list[str] | None = None,
        report: bool = True,
        actor_config: ActorConfig | None = None,
        dl: SqliteDataLayer | None = None,
    ) -> tuple[HandlerResult, SqliteDataLayer]:
        from vultron.core.models.actor import VultronService

        report_obj = (
            make(VulnerabilityReport, id_=self.REPORT_ID) if report else None
        )
        activity = make(
            VultronActivity,
            id_=self.OFFER_ID,
            type_="Offer",
            actor=self.FINDER_ID,
            to=to,
        )
        event = with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id=self.OFFER_ID,
                actor_id=self.FINDER_ID,
                object_=report_obj,
                activity=activity,
                receiving_actor_id=self.VENDOR_ID,
            )
        )
        if dl is None:
            dl = SqliteDataLayer("sqlite:///:memory:", actor_id=self.VENDOR_ID)
            dl.save(make(VultronService, id_=self.VENDOR_ID))
        result = run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                actor_config=actor_config,
                **use_case_ports(dl),
            )
        )
        return result, dl

    @pytest.mark.spec("HP-01-003")
    def test_primary_recipient_is_applied(self) -> None:
        result, _ = self._run(to=[self.VENDOR_ID])
        assert result.disposition == HandlerDisposition.APPLIED

    @pytest.mark.spec("HP-01-003")
    def test_redelivery_after_proposal_is_skipped(self) -> None:
        _, dl = self._run(to=[self.VENDOR_ID])
        result, _ = self._run(to=[self.VENDOR_ID], dl=dl)
        assert result.disposition == HandlerDisposition.SKIPPED

    @pytest.mark.spec("HP-01-005")
    @pytest.mark.spec("HP-10-001")
    def test_cc_only_is_refused(self) -> None:
        """A cc-only receiver arrives with an empty ``to`` (ADR-0109)."""
        result, _ = self._run(to=None)
        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason
        assert "cc" in result.reason

    @pytest.mark.spec("HP-01-010")
    @pytest.mark.spec("HP-01-030")
    def test_sender_outside_the_receivers_case_is_applied(self) -> None:
        """Any actor may submit a report; no case standing is checked."""
        from vultron.core.models.actor import VultronService
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=self.VENDOR_ID)
        dl.save(make(VultronService, id_=self.VENDOR_ID))
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/c-other",
            attributed_to=self.VENDOR_ID,
        )
        dl.save(case)
        assert self.FINDER_ID not in case.actor_participant_index

        result, dl = self._run(to=[self.VENDOR_ID], dl=dl)

        assert result.disposition == HandlerDisposition.APPLIED
        assert dl.read(self.REPORT_ID) is not None

    @pytest.mark.spec("HP-01-011")
    def test_declares_any_actor(self) -> None:
        assert (
            SubmitReportReceivedUseCase.sender_entitlement
            == SenderRule.before_case(SenderEntitlementKind.ANY_ACTOR)
        )

    @pytest.mark.spec("HP-01-005")
    def test_not_a_recipient_is_refused(self) -> None:
        result, _ = self._run(to=[self.OTHER_ID])
        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason
        assert "neither the sender nor a recipient" in result.reason

    @pytest.mark.spec("HP-01-003")
    def test_auto_create_disabled_is_skipped(self) -> None:
        from vultron.config.actor import ActorConfig

        result, _ = self._run(
            to=[self.VENDOR_ID],
            actor_config=ActorConfig(auto_create_case=False),
        )
        assert result.disposition == HandlerDisposition.SKIPPED
        assert result.reason
        assert "auto_create_case" in result.reason

    @pytest.mark.spec("HP-01-003")
    def test_no_report_id_is_skipped(self) -> None:
        result, _ = self._run(to=[self.VENDOR_ID], report=False)
        assert result.disposition == HandlerDisposition.SKIPPED

    @pytest.mark.spec("CLP-10-005")
    @pytest.mark.parametrize("report", [True, False], ids=["report", "none"])
    def test_offer_runs_one_tree(
        self, tree_runs: list[Behaviour], report: bool
    ) -> None:
        """Proposing and keeping a report-less Offer are one tree (#4643)."""
        self._run(to=[self.VENDOR_ID], report=report)
        assert len(tree_runs) == 1

    @pytest.mark.spec("CM-23-013")
    def test_post_close_refusal_is_refused_before_either_arm(self) -> None:
        """The post-close guard's refusal is ``REFUSED``, never raised.

        The one verdict reads it before it looks at the report id, so the
        report-proposing arm reports it the way the report-less arm always
        did (CM-23-013, ADR-0095).  Pinned on the verdict itself: a report
        Offer names no case, so no fully closed case can reach either arm
        end to end.
        """

        import py_trees
        from py_trees.common import Status

        from vultron.core.behaviors.bridge import BTExecutionResult
        from vultron.core.behaviors.case.nodes.post_close import (
            CaseOpenToExternalWritesNode,
        )
        from vultron.core.behaviors.case.received_run import (
            ReceivedOutcome,
            read_outcome,
        )
        from vultron.core.use_cases.received.report.submission import (
            _submit_report_reader,
        )

        guard = CaseOpenToExternalWritesNode()
        guard.status = Status.FAILURE
        guard.feedback_message = "case is fully closed (CM-23-013)"
        tree = py_trees.composites.Sequence(
            name="Root", memory=False, children=[guard]
        )
        verdict = read_outcome(
            ReceivedOutcome.of(
                tree,
                BTExecutionResult(status=Status.FAILURE),
                "ReceiveReportCaseBT",
                receiving_actor_id="https://example.org/actors/receiver",
            ),
            reader=_submit_report_reader(self.REPORT_ID),
        )

        assert verdict.disposition == HandlerDisposition.REFUSED
        assert verdict.reason == "case is fully closed (CM-23-013)"

    @pytest.mark.spec("HP-01-003")
    def test_proposal_flow_failure_raises(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A failed proposal flow is this actor's fault, not the sender's."""
        import py_trees

        from vultron.core.behaviors.case import receive_report_case_tree
        from vultron.errors import VultronBTInternalError

        monkeypatch.setattr(
            receive_report_case_tree,
            "create_receive_report_case_tree",
            lambda **_: py_trees.behaviours.Failure(name="ProposeFailed"),
        )
        with pytest.raises(
            VultronBTInternalError, match="ReceiveReportCaseBT"
        ):
            self._run(to=[self.VENDOR_ID])


class TestSubmitReportKeepsWhatArrived:
    """Report, Offer and offer record survive every disposition the doors admit.

    A copy a door refuses keeps nothing but its receipt stub (ADR-0154).

    The writes are effect nodes of the receive tree, not ``execute()`` work, so
    each exit has to keep them itself (CM-15-001, CLP-10-018).
    """

    VENDOR_ID = "https://example.org/actors/vendor"
    OTHER_ID = "https://example.org/actors/other"
    FINDER_ID = "https://example.org/users/finder"
    REPORT_ID = "https://example.org/reports/r-keep-1"
    OFFER_ID = "https://example.org/activities/offer-keep-1"

    def _run(
        self,
        to: list[str] | None,
        report: bool = True,
        actor_config: ActorConfig | None = None,
        sender: str | None = None,
    ) -> tuple[HandlerResult, SqliteDataLayer]:
        from vultron.core.models.actor import VultronService

        sender = sender or self.FINDER_ID
        activity = make(
            VultronActivity,
            id_=self.OFFER_ID,
            type_="Offer",
            actor=sender,
            to=to,
        )
        event = with_evidence(
            SubmitReportReceivedEvent(
                semantic_type=MessageSemantics.SUBMIT_REPORT,
                activity_id=self.OFFER_ID,
                actor_id=sender,
                object_=make(VulnerabilityReport, id_=self.REPORT_ID)
                if report
                else None,
                activity=activity,
                receiving_actor_id=self.VENDOR_ID,
            )
        )
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=self.VENDOR_ID)
        dl.save(make(VultronService, id_=self.VENDOR_ID))
        result = run_in_act(
            SubmitReportReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                actor_config=actor_config,
                **use_case_ports(dl),
            )
        )
        return result, dl

    def _assert_kept(
        self, dl: SqliteDataLayer, *, record: bool = True
    ) -> None:
        from vultron.core.models.offer_record import VultronOfferRecord

        assert dl.read(self.REPORT_ID) is not None
        assert_held_only_as_received(dl, self.OFFER_ID)
        assert (
            dl.read(VultronOfferRecord.build_id(self.OFFER_ID)) is not None
        ) is record

    @pytest.mark.spec("CM-15-001")
    def test_auto_create_disabled_keeps_everything(self) -> None:
        from vultron.config.actor import ActorConfig

        result, dl = self._run(
            [self.VENDOR_ID], actor_config=ActorConfig(auto_create_case=False)
        )
        assert result.disposition == HandlerDisposition.SKIPPED
        self._assert_kept(dl)

    def _assert_kept_nothing(self, dl: SqliteDataLayer) -> None:
        """The addressee door refused before anything was stored (ADR-0154).

        No report, no offer record, no case, nothing sent, and no received
        record either: intake never ran, so the inbox's outcome stage writes
        the receipt stub from the delivery itself (CLP-10-018).
        """
        from vultron.core.models.offer_record import VultronOfferRecord

        assert dl.read(self.REPORT_ID) is None
        assert dl.read(VultronOfferRecord.build_id(self.OFFER_ID)) is None
        assert dl.read(self.OFFER_ID) is None
        assert received_record(dl, self.OFFER_ID) is None
        assert dl.get_all("VulnerabilityCase") == []
        assert dl.outbox_list() == []

    @pytest.mark.spec("HP-01-005")
    @pytest.mark.spec("HP-01-012")
    @pytest.mark.spec("CLP-10-010")
    def test_not_a_recipient_is_refused_before_anything_is_kept(self) -> None:
        """The addressee door runs first, so a copy for someone else keeps
        no report and no Offer (ADR-0154, #5046)."""
        result, dl = self._run([self.OTHER_ID])
        assert result.disposition == HandlerDisposition.REFUSED
        assert "neither the sender nor a recipient" in (result.reason or "")
        self._assert_kept_nothing(dl)

    @pytest.mark.spec("HP-01-005")
    @pytest.mark.spec("HP-10-001")
    def test_cc_only_copy_is_refused_before_anything_is_kept(self) -> None:
        """A ``cc``-only receiver arrives with a ``to`` naming someone else
        (ADR-0109): refused at the door, keeping nothing (HP-10-001)."""
        result, dl = self._run([self.OTHER_ID])
        assert result.disposition == HandlerDisposition.REFUSED
        assert "only in cc" in (result.reason or "")
        self._assert_kept_nothing(dl)

    @pytest.mark.spec("HP-01-005")
    @pytest.mark.spec("CLP-10-018")
    def test_unaddressed_offer_without_report_is_refused_and_keeps_nothing(
        self,
    ) -> None:
        """The report-less arm runs the same door (#4832, #5046)."""
        result, dl = self._run([self.OTHER_ID], report=False)
        assert result.disposition == HandlerDisposition.REFUSED
        assert "neither the sender nor a recipient" in (result.reason or "")
        self._assert_kept_nothing(dl)

    @pytest.mark.spec("HP-09-001")
    @pytest.mark.spec("HP-01-012")
    def test_own_offer_addressed_elsewhere_proposes_no_case(self) -> None:
        """The door admits a sender's own copy, but case-creation eligibility
        comes from ``to`` alone (HP-09-001): the receiver's own Offer to
        another actor keeps what it carried and proposes no case."""
        result, dl = self._run([self.OTHER_ID], sender=self.VENDOR_ID)
        assert result.disposition == HandlerDisposition.SKIPPED
        assert "not eligible to create a case" in (result.reason or "")
        self._assert_kept(dl)
        assert dl.get_all("VulnerabilityCase") == []
        assert dl.outbox_list() == []

    @pytest.mark.spec("CLP-10-018")
    def test_offer_without_report_keeps_the_offer_only(self) -> None:
        result, dl = self._run([self.VENDOR_ID], report=False)
        assert result.disposition == HandlerDisposition.SKIPPED
        assert_held_only_as_received(dl, self.OFFER_ID)
        assert dl.read(self.REPORT_ID) is None

    def test_execute_writes_nothing_itself(self) -> None:
        """The ratchet charges nothing to the handler (CLP-10-005)."""
        import importlib
        import inspect
        import pkgutil

        from vultron.core.use_cases.received import report

        modules = [report] + [
            importlib.import_module(f"{report.__name__}.{info.name}")
            for info in pkgutil.iter_modules(report.__path__)
        ]
        assert len(modules) > 1, "the report package lists no submodules"
        for module in modules:
            source = inspect.getsource(module)
            assert "_store_submit_report_dependencies" not in source
            assert "_store_dependency_idempotently" not in source
