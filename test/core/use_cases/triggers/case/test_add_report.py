#!/usr/bin/env python

#  Copyright (c) 2026 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can use of
#  certain third party source code, object code, documentation and other files
#  ("Third Party Software"). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

"""
Unit tests for SvcAddReportToCaseUseCase trigger use case.

Tests exercise the use case's execute() path against an in-memory DataLayer,
verifying state mutation, outbox effect, and error handling.
Spec: specs/triggerable-behaviors.yaml TRIG-10-002.
"""

from collections.abc import Iterator

import pytest

from test.support.act_runner import run_in_act
from test.support.case_manager import (
    CASE_MANAGER_ID,
    make_case_with_case_manager,
)
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from test.support.trigger_results import activity_of
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models._helpers import now_utc
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.pending_assertion import (
    get_pending_assertion_store,
    reset_pending_assertion_stores,
)
from vultron.core.models.use_case_result import ActivityResult
from vultron.core.use_cases.triggers.case import (
    SvcAddObjectToCaseUseCase,
    SvcAddReportToCaseUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AddReportToCaseTriggerRequest,
)
from vultron.errors import VultronNotFoundError, VultronValidationError
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _make_actor_dl(actor_name: str) -> tuple[as_Service, SqliteDataLayer]:
    """Create an as_Service actor and a matching per-actor SqliteDataLayer."""
    actor = make(as_Service, name=actor_name)
    actor_id = actor.id_
    reset_datalayer(actor_id)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    dl.clear_all()
    dl.create(actor)
    return actor, dl


def _activity_in_outbox(actor: as_Service, dl: SqliteDataLayer) -> bool:
    """Check if actor's outbox has any items queued."""
    return len(dl.outbox_list()) > 0


def _get_outbox_activity_id(
    actor: as_Service, dl: SqliteDataLayer
) -> str | None:
    """Return the first activity ID in actor's outbox."""
    items = dl.outbox_list()
    return items[0] if items else None


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSvcAddReportToCaseUseCase:
    """SvcAddReportToCaseUseCase adds a report to a case and queues activity."""

    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        """Set up actor and in-memory DataLayer."""
        self.actor, self.dl = _make_actor_dl("Vendor Co")
        self.case = make_case_with_case_manager(self.dl)
        yield
        self.dl.clear_all()
        reset_datalayer(self.actor.id_)
        reset_pending_assertion_stores()

    def _execute(
        self, report_id: str, case_id: str | None = None
    ) -> ActivityResult:
        request = AddReportToCaseTriggerRequest(
            actor_id=self.actor.id_,
            case_id=case_id or self.case.id_,
            report_id=report_id,
        )
        return run_in_act(
            SvcAddReportToCaseUseCase(
                self.dl,
                request,
                trigger_activity=TriggerActivityAdapter(self.dl),
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

    def test_add_report_to_case_happy_path(self) -> None:
        """SvcAddReportToCaseUseCase adds a report to a case."""
        # Create a report
        report = make(
            as_VulnerabilityReport,
            name="Test Report",
            content="Test report content",
        )
        self.dl.create(report)

        request = AddReportToCaseTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            report_id=report.id_,
        )
        result = run_in_act(
            SvcAddReportToCaseUseCase(
                self.dl,
                request,
                trigger_activity=TriggerActivityAdapter(self.dl),
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        # Verify activity was queued in outbox
        assert _activity_in_outbox(self.actor, self.dl), (
            "Activity should be queued in actor's outbox"
        )

        # Verify result contains activity
        activity_dict = activity_of(result)
        assert activity_dict.get("type") == "Add"

    @pytest.mark.spec("PCR-08-005", "PCR-08-018")
    def test_add_report_to_case_addresses_case_manager_alone(self) -> None:
        """The queued Add goes to the CASE_MANAGER and no one else."""
        report = make(
            as_VulnerabilityReport, name="To-Field Report", content="c"
        )
        self.dl.create(report)

        result = self._execute(report.id_)

        activity = self.dl.read(activity_of(result)["id"])
        assert activity is not None
        assert getattr(activity, "to", None) == [CASE_MANAGER_ID]

    @pytest.mark.spec("PCR-08-016")
    def test_add_report_to_case_without_case_manager_queues_nothing(
        self,
    ) -> None:
        """A case with no CASE_MANAGER fails fast with nothing queued."""
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="No Manager",
        )
        self.dl.create(case)
        report = make(as_VulnerabilityReport, name="Orphan", content="c")
        self.dl.create(report)

        with pytest.raises(VultronValidationError):
            self._execute(report.id_, case_id=case.id_)

        assert self.dl.outbox_list() == []

    @pytest.mark.spec("SYNC-11-002")
    def test_add_report_to_case_records_pending_assertion(self) -> None:
        """The Add is pending under ``add_report_to_case``, the semantic type the
        CASE_MANAGER commits."""
        report = make(as_VulnerabilityReport, name="Pending", content="c")
        self.dl.create(report)

        result = self._execute(report.id_)

        store = get_pending_assertion_store(self.actor.id_)
        assert store.is_suppressed(
            self.case.id_,
            MessageSemantics.ADD_REPORT_TO_CASE.value,
            activity_of(result)["id"],
            at=now_utc(),
        )

    def test_add_report_to_case_raises_when_report_not_found(self) -> None:
        """SvcAddReportToCaseUseCase raises VultronNotFoundError when report
        not found."""
        request = AddReportToCaseTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            report_id="https://example.org/nonexistent",
        )
        with pytest.raises(VultronNotFoundError, match="VulnerabilityReport"):
            run_in_act(
                SvcAddReportToCaseUseCase(
                    self.dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

    def test_add_report_to_case_raises_when_report_wrong_type(self) -> None:
        """SvcAddReportToCaseUseCase raises VultronValidationError when report_id
        is not a VulnerabilityReport."""
        # Create a wrong type object (as_VulnerabilityCase instead)
        case_obj = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            name="Not a Report",
        )
        self.dl.create(case_obj)

        request = AddReportToCaseTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            report_id=case_obj.id_,
        )
        with pytest.raises(
            VultronValidationError, match="not a VulnerabilityReport"
        ):
            run_in_act(
                SvcAddReportToCaseUseCase(
                    self.dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

    def test_add_report_to_case_raises_when_case_not_found(self) -> None:
        """SvcAddReportToCaseUseCase raises VultronNotFoundError when case
        not found."""
        report = make(
            as_VulnerabilityReport,
            name="Test Report",
            content="Test report content",
        )
        self.dl.create(report)

        request = AddReportToCaseTriggerRequest(
            actor_id=self.actor.id_,
            case_id="https://example.org/nonexistent",
            report_id=report.id_,
        )
        with pytest.raises(VultronNotFoundError, match="VulnerabilityCase"):
            run_in_act(
                SvcAddReportToCaseUseCase(
                    self.dl,
                    request,
                    trigger_activity=TriggerActivityAdapter(self.dl),
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

    def test_add_report_to_case_activity_queued_in_delivery_queue(
        self,
    ) -> None:
        """SvcAddReportToCaseUseCase queues activity in delivery queue for
        outbox_handler."""
        report = make(
            as_VulnerabilityReport,
            name="Test Report",
            content="Test report content",
        )
        self.dl.create(report)

        request = AddReportToCaseTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            report_id=report.id_,
        )
        result = run_in_act(
            SvcAddReportToCaseUseCase(
                self.dl,
                request,
                trigger_activity=TriggerActivityAdapter(self.dl),
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        # Verify activity ID is in result
        activity_dict = activity_of(result)
        activity_id = activity_dict.get("id")
        assert activity_id is not None

        # Verify activity was queued in outbox
        outbox_activity_id = _get_outbox_activity_id(self.actor, self.dl)
        assert outbox_activity_id == activity_id, (
            "Activity ID in outbox should match returned activity ID"
        )

    @pytest.mark.spec("TRIG-10-002")
    def test_add_report_to_case_delegates_to_add_object(self) -> None:
        """SvcAddReportToCaseUseCase validates report type then delegates to
        SvcAddObjectToCaseUseCase."""
        assert issubclass(SvcAddReportToCaseUseCase, SvcAddObjectToCaseUseCase)
        report = make(
            as_VulnerabilityReport,
            name="Test Report",
            content="Test report content",
        )
        self.dl.create(report)

        request = AddReportToCaseTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            report_id=report.id_,
        )
        result = run_in_act(
            SvcAddReportToCaseUseCase(
                self.dl,
                request,
                trigger_activity=TriggerActivityAdapter(self.dl),
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        # Verify the result structure (should match SvcAddObjectToCaseUseCase result)
        activity_dict = activity_of(result)
        assert activity_dict.get("type") == "Add"

    @pytest.mark.spec("CM-05-017")
    def test_add_multiple_reports_to_case(self) -> None:
        """SvcAddReportToCaseUseCase can add multiple reports (called multiple times)."""
        report1 = make(
            as_VulnerabilityReport,
            name="Test Report 1",
            content="Test report content 1",
        )
        report2 = make(
            as_VulnerabilityReport,
            name="Test Report 2",
            content="Test report content 2",
        )
        self.dl.create(report1)
        self.dl.create(report2)

        # Add first report
        request1 = AddReportToCaseTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            report_id=report1.id_,
        )
        result1 = run_in_act(
            SvcAddReportToCaseUseCase(
                self.dl,
                request1,
                trigger_activity=TriggerActivityAdapter(self.dl),
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        # Add second report
        request2 = AddReportToCaseTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            report_id=report2.id_,
        )
        result2 = run_in_act(
            SvcAddReportToCaseUseCase(
                self.dl,
                request2,
                trigger_activity=TriggerActivityAdapter(self.dl),
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        # Verify both activities were queued
        items = self.dl.outbox_list()
        assert len(items) == 2, "Both activities should be queued"

        # Verify result contains activities
        assert result1.activity is not None
        assert result2.activity is not None
