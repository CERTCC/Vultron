#!/usr/bin/env python
"""Tests for the core BT inbox orchestration module.

Asserts on :class:`InboxOutcome` fields only — no patching of internal
BT node helpers (IO-04-002).
"""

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

import contextlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from logging import LogRecord
from typing import Any, cast

import py_trees
import pytest
from py_trees.common import Access, Status
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError

from test.support import stub_invite_arrival
from test.support.act_clock import tree_lock_held
from test.support.blackboard_registry import registry_snapshot
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import authored_at, make
from test.support.received import case_stub, delivered_body, stamped
from test.support.stub_invite_arrival import (
    CASE_ACTOR_ID,
    CASE_ID as INVITED_CASE_ID,
    INVITEE_ID,
    LONG_AGO,
    PENDING_ID,
    age_queue,
    awaiting,
    deliver,
    drain,
    note_body,
    pending_record,
    sealed_announce_body,
    stub_invite_body,
)
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.config.actor import ActorConfig
from vultron.core.behaviors.case.nodes.received_path import ReceivedPath
from vultron.core.behaviors.inbox import (
    InboxOutcome,
    InboxOutcomeStatus,
    _process_payload as _process_payload_module,
    process_payload,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.events import VultronEvent
from vultron.core.models.fault_classes import (
    VULTRON_FAILURE_INTERNAL_PROCESSING_ERROR,
)
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)
from vultron.core.models.use_case_result import HandlerResult
from vultron.errors import VultronValidationError
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
    announce_vulnerability_case_activity,
    rm_create_report_activity,
    rm_invite_to_full_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Announce,
    as_Create,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Organization
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

SENDER_ID = "https://example.org/actors/sender"
RECEIVER_ID = "https://example.org/actors/receiver"
CASE_ID = "https://example.org/cases/case-io-test"
UNKNOWN_CASE_ID = "https://example.org/cases/case-unknown"


# ---------------------------------------------------------------------------
# Stub implementations
# ---------------------------------------------------------------------------


class _StubIngressAdapter:
    """IngressPayloadAdapter stub for unit tests."""

    def __init__(
        self,
        activity: as_Activity | None = None,
        rehydrated: as_Activity | None = None,
        fail_parse: bool = False,
    ) -> None:
        # Stamped as the sender's adapter stamps it (SYNC-18-001).
        if activity is not None:
            activity = stamped(activity)
        self._activity = activity
        self._rehydrated = rehydrated or activity
        self._fail_parse = fail_parse

    def parse(self, payload: object) -> as_Activity | None:
        if self._fail_parse:
            return None
        return self._activity

    def rehydrate(self, activity: as_Activity) -> as_Activity:
        return self._rehydrated or activity


class _StubDispatchAdapter:
    """DispatchAdapter stub that records dispatched events.

    Returns *result* from every dispatch; ``APPLIED`` unless a test says
    otherwise.
    """

    def __init__(
        self,
        should_fail: bool = False,
        result: HandlerResult | None = None,
        fault_fails: bool = False,
    ) -> None:
        self.dispatched: list[VultronEvent] = []
        self.faults: list[tuple[VultronEvent, str]] = []
        self._should_fail = should_fail
        self._result = result or HandlerResult.applied()
        self._fault_fails = fault_fails

    def dispatch(self, event: VultronEvent) -> HandlerResult:
        if self._should_fail:
            raise RuntimeError("Dispatch error (stub)")
        self.dispatched.append(event)
        return self._result

    def emit_processing_fault(
        self, event: VultronEvent, failure_class: str, *, at: object = None
    ) -> None:
        if self._fault_fails:
            raise RuntimeError("outbox write failed (stub)")
        self.faults.append((event, failure_class))


class _StubQueuePort:
    """PendingCaseQueuePort stub for testing defer/replay logic."""

    def __init__(
        self,
        case_known: bool = True,
        queue_expired: bool = False,
    ) -> None:
        self._case_known = case_known
        self._queue_expired = queue_expired
        self.queued: list[tuple[str, str, str | None]] = []
        self.replayed: list[str] = []
        #: The act instant each call was handed (ADR-0176).
        self.instants: list[datetime] = []

    def is_case_known(self, case_id: str) -> bool:
        return self._case_known

    def queue(
        self,
        activity_id: str,
        case_id: str,
        case_actor_id: str | None = None,
        activity: object | None = None,
        *,
        at: datetime,
    ) -> None:
        self.queued.append((activity_id, case_id, case_actor_id))
        self.instants.append(at)

    def check_and_expire(self, case_id: str, *, at: datetime) -> bool:
        self.instants.append(at)
        return self._queue_expired

    def replay(self, case_id: str, *, at: datetime) -> None:
        self.replayed.append(case_id)
        self.instants.append(at)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def report_activity() -> as_Create:
    report = make(
        as_VulnerabilityReport,
        id_="https://example.org/reports/r-io-1",
        content="test report",
    )
    return rm_create_report_activity(
        report, actor=SENDER_ID, to=[RECEIVER_ID], at=authored_at()
    )


@pytest.fixture
def case_activity() -> as_Announce:
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="CASE-IO",
    )
    return announce_vulnerability_case_activity(
        case, actor=SENDER_ID, to=[RECEIVER_ID], at=authored_at()
    )


@pytest.fixture
def note_activity_unknown_case() -> as_Activity:
    note = make(
        as_Note, id_="https://example.org/notes/n-io-1", content="note"
    )
    return stamped(
        add_note_to_case_activity(
            note,
            target=UNKNOWN_CASE_ID,
            context=UNKNOWN_CASE_ID,
            actor=SENDER_ID,
            to=[RECEIVER_ID],
            at=authored_at(),
        )
    )


# ---------------------------------------------------------------------------
# AC-2: InboxOutcome model
# ---------------------------------------------------------------------------


class TestInboxOutcomeModel:
    def test_processed_status(self) -> None:
        o = InboxOutcome(status=InboxOutcomeStatus.PROCESSED)
        assert o.status == "processed"
        assert o.context_id is None
        assert o.failure_reason is None

    def test_deferred_status_with_fields(self) -> None:
        o = InboxOutcome(
            status=InboxOutcomeStatus.DEFERRED,
            context_id=CASE_ID,
            failure_reason="case not yet known",
        )
        assert o.status == "deferred"
        assert o.context_id == CASE_ID
        assert o.failure_reason == "case not yet known"

    @pytest.mark.spec("IO-01-005")
    def test_unhandled_defaults_false_and_marks_only_a_rejection(self) -> None:
        assert (
            InboxOutcome(status=InboxOutcomeStatus.REJECTED).unhandled is False
        )
        o = InboxOutcome(
            status=InboxOutcomeStatus.REJECTED,
            failure_reason="No use case found for semantics 'create_report'",
            unhandled=True,
        )
        assert o.unhandled is True

    @pytest.mark.spec("IO-01-005")
    @pytest.mark.parametrize(
        "status", [InboxOutcomeStatus.PROCESSED, InboxOutcomeStatus.DEFERRED]
    )
    def test_only_a_rejected_outcome_is_unhandled(
        self, status: InboxOutcomeStatus
    ) -> None:
        with pytest.raises(ValidationError, match="unhandled"):
            InboxOutcome(status=status, unhandled=True)

    def test_rejected_status_with_reason(self) -> None:
        o = InboxOutcome(
            status=InboxOutcomeStatus.REJECTED, failure_reason="parse failed"
        )
        assert o.status == "rejected"
        assert o.failure_reason == "parse failed"

    def test_status_is_a_str_enum_member(self) -> None:
        """IO-01-002: the status vocabulary is a StrEnum, not a Literal."""
        assert issubclass(InboxOutcomeStatus, StrEnum)
        o = InboxOutcome.model_validate({"status": "processed"})
        assert o.status is InboxOutcomeStatus.PROCESSED

    def test_status_members_are_exactly_the_three(self) -> None:
        assert {m.value for m in InboxOutcomeStatus} == {
            "processed",
            "deferred",
            "rejected",
        }

    def test_unknown_status_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            InboxOutcome.model_validate({"status": "applied"})

    @pytest.mark.spec("CS-08-002")
    @pytest.mark.parametrize("blank", ["", "   "])
    def test_blank_activity_id_is_rejected(self, blank: str) -> None:
        """If present, ``activity_id`` is non-empty (CS-08-002)."""
        with pytest.raises(ValidationError):
            InboxOutcome(
                status=InboxOutcomeStatus.PROCESSED, activity_id=blank
            )


# ---------------------------------------------------------------------------
# AC-6: rejected InboxOutcome for invalid payloads — no exception raised
# ---------------------------------------------------------------------------


class TestProcessPayloadRejectsInvalidInput:
    @pytest.mark.spec("MV-01-001")
    def test_none_parse_result_returns_rejected(
        self, report_activity: as_Create
    ) -> None:
        """When IngressAdapter.parse returns None, outcome is rejected."""
        ingress = _StubIngressAdapter(activity=None, fail_parse=True)
        dispatch = _StubDispatchAdapter()

        outcome = process_payload(
            {}, ingress, dispatch, arrived_at=SystemClock().now()
        )

        assert isinstance(outcome, InboxOutcome)
        assert outcome.status == "rejected"
        assert outcome.failure_reason is not None
        assert outcome.activity_id is None  # no event was extracted

    @pytest.mark.spec("MV-01-007")
    def test_dispatch_failure_returns_rejected(
        self, report_activity: as_Create
    ) -> None:
        """When dispatch raises, outcome is rejected; no exception propagates."""
        ingress = _StubIngressAdapter(activity=report_activity)
        dispatch = _StubDispatchAdapter(should_fail=True)

        outcome = process_payload(
            {}, ingress, dispatch, arrived_at=SystemClock().now()
        )

        assert isinstance(outcome, InboxOutcome)
        assert outcome.status == "rejected"
        assert outcome.failure_reason is not None


class _RaisingIngressAdapter(_StubIngressAdapter):
    """An ingress whose ``rehydrate`` raises *error*."""

    def __init__(self, activity: as_Activity, error: Exception) -> None:
        super().__init__(activity=activity)
        self._error = error

    def rehydrate(self, activity: as_Activity) -> as_Activity:
        raise self._error


class TestProcessPayloadSenderDataVersusOwnFault:
    """A parse-side node rejects only the sender's bad data (BTND-09-004).

    The sender's bad data is a domain refusal or a validation error, and the
    node records it as the rejection's reason.  Any other error is the
    receiver's own fault: it leaves the node, and the orchestrator logs it
    with its traceback instead of recording a sender-facing reason.
    """

    def test_a_refused_rehydration_is_rejected_with_its_reason(
        self, report_activity: as_Create
    ) -> None:
        ingress = _RaisingIngressAdapter(
            report_activity, VultronValidationError("reused activity id")
        )

        outcome = process_payload(
            {}, ingress, _StubDispatchAdapter(), arrived_at=SystemClock().now()
        )

        assert outcome.status == "rejected"
        assert "reused activity id" in (outcome.failure_reason or "")

    @pytest.mark.spec("BTND-09-004")
    def test_a_peer_s_unknown_state_value_is_rejected_with_a_reason(
        self,
        report_activity: as_Create,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The extractor's refusal of an unknown state is the sender's fault.

        Extraction coerces a received status's state strings; an unknown
        one is rejected with the reason, and nothing is logged as the
        receiver's own crash.
        """
        from vultron.core.behaviors.inbox.nodes import pipeline
        from vultron.wire.as2.extractor._builders.statuses import _coerce_vf

        def _extract(activity: as_Activity, **_kwargs: Any) -> object:
            return _coerce_vf("NOT_A_VF_STATE")

        monkeypatch.setattr(pipeline, "extract_event", _extract)
        dispatch = _StubDispatchAdapter()

        with caplog.at_level(logging.WARNING):
            outcome = process_payload(
                {},
                _StubIngressAdapter(activity=report_activity),
                dispatch,
                arrived_at=SystemClock().now(),
            )

        assert outcome.status == "rejected"
        assert "Unknown CS_vf value: 'NOT_A_VF_STATE'" in (
            outcome.failure_reason or ""
        )
        assert dispatch.dispatched == []
        assert not [
            r
            for r in caplog.records
            if "BT tick raised exception" in r.message
        ]
        assert not [r for r in caplog.records if r.exc_info]

    @pytest.mark.spec("BTND-09-004")
    def test_a_store_fault_rehydrating_leaves_the_node(
        self, report_activity: as_Create, caplog: pytest.LogCaptureFixture
    ) -> None:
        ingress = _RaisingIngressAdapter(
            report_activity,
            OperationalError("SELECT", {}, Exception("database is locked")),
        )
        dispatch = _StubDispatchAdapter()

        with caplog.at_level(logging.ERROR):
            outcome = process_payload(
                {}, ingress, dispatch, arrived_at=SystemClock().now()
            )

        assert outcome.status == "rejected"
        # No node recorded it as the sender's fault.
        assert outcome.failure_reason is None
        assert dispatch.dispatched == []
        [record] = [
            r
            for r in caplog.records
            if "BT tick raised exception" in r.message
        ]
        assert record.exc_info is not None
        assert "database is locked" in str(record.exc_info[1])


# ---------------------------------------------------------------------------
# AC-3 / AC-5: happy path returns processed
# ---------------------------------------------------------------------------


class TestProcessPayloadHappyPath:
    def test_processed_for_report_activity(
        self, report_activity: as_Create
    ) -> None:
        """Non-case-scoped activity is dispatched and returns processed."""
        ingress = _StubIngressAdapter(activity=report_activity)
        dispatch = _StubDispatchAdapter()

        outcome = process_payload(
            {}, ingress, dispatch, arrived_at=SystemClock().now()
        )

        assert outcome.status == "processed"
        assert outcome.failure_reason is None
        assert len(dispatch.dispatched) == 1

    @pytest.mark.spec("BT-25-004")
    @pytest.mark.parametrize(
        ("fail_parse", "dispatch_raises"),
        [(False, False), (True, False), (False, True)],
        ids=["processed", "rejected", "dispatch-raises"],
    )
    def test_leaves_no_blackboard_client_registered(
        self,
        report_activity: as_Create,
        fail_parse: bool,
        dispatch_raises: bool,
    ) -> None:
        """The pipeline releases every client its run registered (#6727).

        Its input and outcome clients and each node's client stay in
        py_trees' process-global registry otherwise, one set per delivery,
        for the life of the process.
        """
        ingress = _StubIngressAdapter(
            activity=None if fail_parse else report_activity,
            fail_parse=fail_parse,
        )
        before = registry_snapshot()

        process_payload(
            {},
            ingress,
            _StubDispatchAdapter(should_fail=dispatch_raises),
            arrived_at=SystemClock().now(),
        )

        gained = registry_snapshot().gained_since(before)
        assert not gained, gained.describe()

    @pytest.mark.spec("BT-25-004")
    @pytest.mark.parametrize("raises_in", ["update", "setup"])
    def test_a_run_that_raises_leaves_no_blackboard_client_registered(
        self,
        monkeypatch: pytest.MonkeyPatch,
        report_activity: as_Create,
        raises_in: str,
    ) -> None:
        """A tree that raises out of a tick or a setup still releases (#6727).

        ``DispatchNode`` turns a raising dispatch into a rejection, so the
        raise here comes from the tree itself: one node holds a client it
        attached when it was built, the next raises.  A tick's raise is the
        run's FAILURE; a setup's raise propagates, as it did before.
        """

        class _AttachesWhenBuilt(py_trees.behaviour.Behaviour):
            def __init__(self) -> None:
                super().__init__(name="AttachesWhenBuilt")
                client = self.attach_blackboard_client(name=self.name)
                client.register_key("raises_probe", Access.READ)

            def update(self) -> Status:
                return Status.SUCCESS

        class _Raises(py_trees.behaviour.Behaviour):
            def setup(self, **kwargs: Any) -> None:
                if raises_in == "setup":
                    raise RuntimeError("setup raised")

            def update(self) -> Status:
                raise RuntimeError("tick raised")

        monkeypatch.setattr(
            _process_payload_module,
            "create_inbox_bt",
            lambda actor_config=None: py_trees.composites.Sequence(
                name="RaisingInbox",
                memory=False,
                children=[_AttachesWhenBuilt(), _Raises(name="Raises")],
            ),
        )
        before = registry_snapshot()

        with (
            pytest.raises(RuntimeError, match="setup raised")
            if raises_in == "setup"
            else contextlib.nullcontext()
        ):
            outcome = process_payload(
                {},
                _StubIngressAdapter(activity=report_activity),
                _StubDispatchAdapter(),
                arrived_at=SystemClock().now(),
            )
            assert outcome.status == "rejected"

        gained = registry_snapshot().gained_since(before)
        assert not gained, gained.describe()

    @pytest.mark.spec("SL-02-001")
    def test_outcome_names_the_dispatched_activity(
        self, report_activity: as_Create
    ) -> None:
        """The outcome carries the activity id so a rejection log can cite it."""
        outcome = process_payload(
            {},
            _StubIngressAdapter(activity=report_activity),
            _StubDispatchAdapter(result=HandlerResult.refused("no")),
            arrived_at=SystemClock().now(),
        )

        assert outcome.activity_id == report_activity.id_

    def test_context_id_none_for_non_case_scoped(
        self, report_activity: as_Create
    ) -> None:
        ingress = _StubIngressAdapter(activity=report_activity)
        dispatch = _StubDispatchAdapter()

        outcome = process_payload(
            {}, ingress, dispatch, arrived_at=SystemClock().now()
        )

        assert outcome.status == "processed"
        # Reports are not case-scoped
        assert outcome.context_id is None


# ---------------------------------------------------------------------------
# AC-7: deferred outcome when case context unknown
# ---------------------------------------------------------------------------


class TestProcessPayloadDeferral:
    def test_deferred_for_unknown_case(
        self, note_activity_unknown_case: as_Activity
    ) -> None:
        """Activity for unknown case returns deferred outcome."""
        ingress = _StubIngressAdapter(activity=note_activity_unknown_case)
        dispatch = _StubDispatchAdapter()
        queue = _StubQueuePort(case_known=False)

        outcome = process_payload(
            {}, ingress, dispatch, queue, arrived_at=SystemClock().now()
        )

        assert outcome.status == "deferred"
        assert outcome.failure_reason is not None
        assert len(queue.queued) == 1
        assert len(dispatch.dispatched) == 0

    @pytest.mark.spec("CBT-03-007", "CS-13-010")
    def test_expiry_and_queue_take_the_arrival_stamp(
        self, note_activity_unknown_case: as_Activity
    ) -> None:
        """The expiry check and the hold both get the delivery's stamp."""
        queue = _StubQueuePort(case_known=False)

        process_payload(
            {},
            _StubIngressAdapter(activity=note_activity_unknown_case),
            _StubDispatchAdapter(),
            queue,
            arrived_at=_FIRST,
        )

        assert queue.instants == [_FIRST, _FIRST]

    def test_deferred_carries_context_id(
        self, note_activity_unknown_case: as_Activity
    ) -> None:
        ingress = _StubIngressAdapter(activity=note_activity_unknown_case)
        dispatch = _StubDispatchAdapter()
        queue = _StubQueuePort(case_known=False)

        outcome = process_payload(
            {}, ingress, dispatch, queue, arrived_at=SystemClock().now()
        )

        assert outcome.status == "deferred"
        assert outcome.context_id == UNKNOWN_CASE_ID

    def test_rejected_when_queue_expired(
        self, note_activity_unknown_case: as_Activity
    ) -> None:
        """Expired pending queue returns rejected, not deferred."""
        ingress = _StubIngressAdapter(activity=note_activity_unknown_case)
        dispatch = _StubDispatchAdapter()
        queue = _StubQueuePort(case_known=False, queue_expired=True)

        outcome = process_payload(
            {}, ingress, dispatch, queue, arrived_at=SystemClock().now()
        )

        assert outcome.status == "rejected"
        assert outcome.failure_reason is not None
        assert len(queue.queued) == 0


# ---------------------------------------------------------------------------
# Bootstrap replay trigger
# ---------------------------------------------------------------------------


class TestProcessPayloadBootstrap:
    def test_bootstrap_triggers_replay(
        self, case_activity: as_Announce
    ) -> None:
        """ANNOUNCE_VULNERABILITY_CASE dispatch triggers queue.replay."""
        ingress = _StubIngressAdapter(activity=case_activity)
        dispatch = _StubDispatchAdapter()
        queue = _StubQueuePort(case_known=True)

        outcome = process_payload(
            {}, ingress, dispatch, queue, arrived_at=SystemClock().now()
        )

        assert outcome.status == "processed"
        assert CASE_ID in queue.replayed

    @pytest.mark.spec("CBT-03-007")
    def test_bootstrap_replay_is_judged_at_its_arrival_stamp(
        self, case_activity: as_Announce
    ) -> None:
        """The release judges the queue at the bootstrap's own stamp."""
        queue = _StubQueuePort(case_known=True)

        process_payload(
            {},
            _StubIngressAdapter(activity=case_activity),
            _StubDispatchAdapter(),
            queue,
            arrived_at=_FIRST,
        )

        assert queue.instants == [_FIRST]

    def test_bootstrap_skips_defer_check(
        self, case_activity: as_Announce
    ) -> None:
        """Bootstrap activity is never deferred even when case unknown."""
        ingress = _StubIngressAdapter(activity=case_activity)
        dispatch = _StubDispatchAdapter()
        # case_known=False would defer non-bootstrap, but bootstrap skips
        queue = _StubQueuePort(case_known=False)

        outcome = process_payload(
            {}, ingress, dispatch, queue, arrived_at=SystemClock().now()
        )

        assert outcome.status == "processed"
        assert len(queue.queued) == 0


# ---------------------------------------------------------------------------
# No queue_port — skip defer check, allow dispatch
# ---------------------------------------------------------------------------


class TestProcessPayloadNoQueuePort:
    def test_no_queue_port_skips_defer(
        self, note_activity_unknown_case: as_Activity
    ) -> None:
        """Without a queue port, activities proceed to dispatch."""
        ingress = _StubIngressAdapter(activity=note_activity_unknown_case)
        dispatch = _StubDispatchAdapter()

        outcome = process_payload(
            {},
            ingress,
            dispatch,
            queue_port=None,
            arrived_at=SystemClock().now(),
        )

        assert outcome.status == "processed"
        assert len(dispatch.dispatched) == 1


# ---------------------------------------------------------------------------
# Thread safety: concurrent calls do not corrupt each other's outcomes
# ---------------------------------------------------------------------------


class TestProcessPayloadThreadSafety:
    def test_concurrent_calls_independent_outcomes(
        self, report_activity: as_Create
    ) -> None:
        """Multiple calls from different threads get independent outcomes."""
        import threading

        results: list[InboxOutcome] = []
        errors: list[Exception] = []

        def _run() -> None:
            try:
                ingress = _StubIngressAdapter(activity=report_activity)
                dispatch = _StubDispatchAdapter()
                outcome = process_payload(
                    {}, ingress, dispatch, arrived_at=SystemClock().now()
                )
                results.append(outcome)
            except Exception as exc:  # noqa: BLE001  # ruff-baseline #3989
                errors.append(exc)

        threads = [threading.Thread(target=_run) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors
        assert all(o.status == "processed" for o in results)
        assert len(results) == 4


# ---------------------------------------------------------------------------
# Log-level contract (SL-04-007)
# ---------------------------------------------------------------------------


class TestProcessPayloadLogLevels:
    """The `process_payload: outcome status=...` echo is DEBUG (SL-04-007).

    It restates the outcome the caller already has; the meaningful protocol
    lines are emitted by the use cases the dispatcher invokes.
    """

    _LOGGER = "vultron.core.behaviors.inbox._process_payload"

    def _outcome_records(
        self, caplog: pytest.LogCaptureFixture
    ) -> list[LogRecord]:
        return [
            r
            for r in caplog.records
            if "process_payload: outcome" in r.getMessage()
        ]

    def test_outcome_echo_is_debug(
        self, report_activity: as_Create, caplog: pytest.LogCaptureFixture
    ) -> None:
        import logging

        ingress = _StubIngressAdapter(activity=report_activity)
        dispatch = _StubDispatchAdapter()

        with caplog.at_level(logging.DEBUG, logger=self._LOGGER):
            process_payload(
                {}, ingress, dispatch, arrived_at=SystemClock().now()
            )

        records = self._outcome_records(caplog)
        assert records, "Expected the process_payload outcome log entry"
        assert all(r.levelno == logging.DEBUG for r in records)

    def test_outcome_echo_not_emitted_at_info(
        self, report_activity: as_Create, caplog: pytest.LogCaptureFixture
    ) -> None:
        import logging

        ingress = _StubIngressAdapter(activity=report_activity)
        dispatch = _StubDispatchAdapter()

        with caplog.at_level(logging.INFO, logger=self._LOGGER):
            process_payload(
                {}, ingress, dispatch, arrived_at=SystemClock().now()
            )

        assert not self._outcome_records(caplog)


# ---------------------------------------------------------------------------
# Handler disposition → outcome status (IO-01-006, HP-01-004)
# ---------------------------------------------------------------------------


class _NoVerdictDispatchAdapter:
    """DispatchAdapter that breaks the contract by returning ``None``."""

    def dispatch(self, event: VultronEvent) -> None:
        return None

    def emit_processing_fault(
        self, event: VultronEvent, failure_class: str, *, at: object = None
    ) -> None:
        raise AssertionError("a returned value is no raise to answer")


class TestProcessPayloadHandlerDisposition:
    @pytest.mark.spec("IO-01-006")
    @pytest.mark.parametrize(
        ("result", "status"),
        [
            (HandlerResult.applied(), InboxOutcomeStatus.PROCESSED),
            (HandlerResult.skipped("duplicate"), InboxOutcomeStatus.PROCESSED),
            (HandlerResult.skipped(), InboxOutcomeStatus.PROCESSED),
            (
                HandlerResult.deferred("awaiting 3"),
                InboxOutcomeStatus.DEFERRED,
            ),
            (HandlerResult.refused("not a peer"), InboxOutcomeStatus.REJECTED),
        ],
    )
    def test_status_follows_disposition(
        self,
        report_activity: as_Create,
        result: HandlerResult,
        status: InboxOutcomeStatus,
    ) -> None:
        ingress = _StubIngressAdapter(activity=report_activity)
        dispatch = _StubDispatchAdapter(result=result)

        outcome = process_payload(
            {}, ingress, dispatch, arrived_at=SystemClock().now()
        )

        assert outcome.status is status

    @pytest.mark.spec("IO-01-007")
    def test_refusal_reason_becomes_failure_reason(
        self, report_activity: as_Create
    ) -> None:
        ingress = _StubIngressAdapter(activity=report_activity)
        dispatch = _StubDispatchAdapter(
            result=HandlerResult.refused("sender is not a participant")
        )

        outcome = process_payload(
            {}, ingress, dispatch, arrived_at=SystemClock().now()
        )

        assert outcome.failure_reason == "sender is not a participant"

    @pytest.mark.spec("IO-01-004")
    def test_handler_deferral_keeps_its_reason(
        self, report_activity: as_Create
    ) -> None:
        ingress = _StubIngressAdapter(activity=report_activity)
        dispatch = _StubDispatchAdapter(
            result=HandlerResult.deferred("awaiting entry 3")
        )

        outcome = process_payload(
            {}, ingress, dispatch, arrived_at=SystemClock().now()
        )

        assert outcome.failure_reason == "awaiting entry 3"

    def test_handler_deferral_without_reason_still_explains(
        self, report_activity: as_Create
    ) -> None:
        ingress = _StubIngressAdapter(activity=report_activity)
        dispatch = _StubDispatchAdapter(result=HandlerResult.deferred())

        outcome = process_payload(
            {}, ingress, dispatch, arrived_at=SystemClock().now()
        )

        assert outcome.status is InboxOutcomeStatus.DEFERRED
        assert outcome.failure_reason

    @pytest.mark.spec("UCORG-05-012")
    def test_dispatch_without_a_verdict_is_rejected(
        self, report_activity: as_Create
    ) -> None:
        """No verdict is not success: the old "did not raise" inference."""
        ingress = _StubIngressAdapter(activity=report_activity)

        outcome = process_payload(
            {},
            ingress,
            # Breaks the DispatchAdapter contract on purpose: no verdict.
            _NoVerdictDispatchAdapter(),  # pyright: ignore[reportArgumentType]
            arrived_at=SystemClock().now(),
        )

        assert outcome.status is InboxOutcomeStatus.REJECTED
        assert "HandlerResult" in (outcome.failure_reason or "")

    @pytest.mark.parametrize(
        ("result", "replays"),
        [
            (HandlerResult.skipped("case already present"), True),
            (HandlerResult.refused("not the case owner"), False),
            (HandlerResult.deferred("awaiting predecessor"), False),
        ],
    )
    def test_bootstrap_replays_only_when_processed(
        self, case_activity: as_Announce, result: HandlerResult, replays: bool
    ) -> None:
        ingress = _StubIngressAdapter(activity=case_activity)
        queue = _StubQueuePort(case_known=True)

        process_payload(
            {},
            ingress,
            _StubDispatchAdapter(result=result),
            queue,
            arrived_at=SystemClock().now(),
        )

        assert (CASE_ID in queue.replayed) is replays


class _FailingReplayQueuePort(_StubQueuePort):
    """Queue port whose ``replay()`` raises, as a DataLayer fault would."""

    def replay(self, case_id: str, *, at: datetime) -> None:
        raise RuntimeError("replay storage fault (stub)")


class TestDispatchNodeFaults:
    @pytest.mark.spec("MV-01-007")
    def test_replay_failure_does_not_reject_an_applied_bootstrap(
        self, case_activity: as_Announce, caplog: pytest.LogCaptureFixture
    ) -> None:
        ingress = _StubIngressAdapter(activity=case_activity)

        with caplog.at_level(logging.ERROR):
            outcome = process_payload(
                {},
                ingress,
                _StubDispatchAdapter(result=HandlerResult.applied()),
                _FailingReplayQueuePort(case_known=True),
                arrived_at=SystemClock().now(),
            )

        assert outcome.status is InboxOutcomeStatus.PROCESSED
        replay_errors = [
            r for r in caplog.records if "replay failed" in r.getMessage()
        ]
        assert len(replay_errors) == 1
        assert replay_errors[0].exc_info is not None

    @pytest.mark.spec("HP-06-003")
    def test_dispatch_raise_is_logged_with_its_traceback(
        self, report_activity: as_Create, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A raise is a programming error, not a REFUSED: keep the trace."""
        ingress = _StubIngressAdapter(activity=report_activity)

        with caplog.at_level(logging.WARNING):
            outcome = process_payload(
                {},
                ingress,
                _StubDispatchAdapter(should_fail=True),
                arrived_at=SystemClock().now(),
            )

        assert outcome.status is InboxOutcomeStatus.REJECTED
        raised = [
            r for r in caplog.records if "dispatch raised" in r.getMessage()
        ]
        assert len(raised) == 1
        # An internal error, logged once at ERROR (HP-06-003, ADR-0151).
        assert raised[0].levelno == logging.ERROR
        assert report_activity.id_ in raised[0].getMessage()
        assert SENDER_ID in raised[0].getMessage()
        assert raised[0].exc_info is not None
        assert raised[0].exc_info[0] is RuntimeError


class TestARaisedDispatchIsAnsweredWithAFault:
    """A raising received use case is answered with a fault (ASK-07-010)."""

    @pytest.mark.spec("ASK-07-010")
    @pytest.mark.spec("ASK-07-011")
    @pytest.mark.spec("ASK-07-001")
    def test_the_sender_gets_one_internal_error_fault(
        self, report_activity: as_Create
    ) -> None:
        dispatch = _StubDispatchAdapter(should_fail=True)

        outcome = process_payload(
            {},
            _StubIngressAdapter(activity=report_activity),
            dispatch,
            arrived_at=SystemClock().now(),
        )

        assert outcome.status is InboxOutcomeStatus.REJECTED
        assert [
            (event.activity_id, event.actor_id, failure_class)
            for event, failure_class in dispatch.faults
        ] == [
            (
                report_activity.id_,
                SENDER_ID,
                VULTRON_FAILURE_INTERNAL_PROCESSING_ERROR,
            )
        ]

    @pytest.mark.spec("ASK-07-010")
    @pytest.mark.parametrize(
        "result",
        [
            HandlerResult.applied(),
            HandlerResult.skipped("repeat"),
            HandlerResult.deferred("awaiting predecessor"),
            HandlerResult.refused("not a peer"),
        ],
        ids=["applied", "skipped", "deferred", "refused"],
    )
    def test_a_verdict_is_not_answered_with_a_fault(
        self, report_activity: as_Create, result: HandlerResult
    ) -> None:
        """Only a raise is an internal error; a verdict is no fault."""
        dispatch = _StubDispatchAdapter(result=result)

        process_payload(
            {},
            _StubIngressAdapter(activity=report_activity),
            dispatch,
            arrived_at=SystemClock().now(),
        )

        assert dispatch.faults == []

    @pytest.mark.spec("ASK-07-010")
    @pytest.mark.spec("ASK-07-011")
    @pytest.mark.spec("ASK-07-019")
    @pytest.mark.spec("RMB-07-002")
    def test_a_raised_fault_is_not_answered_with_a_fault(self) -> None:
        """Two peers failing alike must not answer each other's faults.

        A fault is never answered with a fault (ASK-07-019), including by a
        participant in RM Start that holds no report the fault names
        (RMB-07-002).
        """
        from vultron.wire.as2.factories.fault import (
            create_processing_fault_activity,
        )
        from vultron.wire.as2.vocab.objects.processing_fault import (
            as_ProcessingFault,
        )

        fault = create_processing_fault_activity(
            actor=SENDER_ID,
            fault=make(
                as_ProcessingFault,
                failure_class=VULTRON_FAILURE_INTERNAL_PROCESSING_ERROR,
                in_reply_to="https://example.org/activities/failed",
            ),
            to=[RECEIVER_ID],
            at=authored_at(),
        )
        dispatch = _StubDispatchAdapter(should_fail=True)

        outcome = process_payload(
            {},
            _StubIngressAdapter(activity=fault),
            dispatch,
            arrived_at=SystemClock().now(),
        )

        assert outcome.status is InboxOutcomeStatus.REJECTED
        assert "Dispatch raised" in (outcome.failure_reason or "")
        assert dispatch.faults == []

    @pytest.mark.spec("ASK-07-002")
    def test_a_parse_failure_is_not_answered(self) -> None:
        dispatch = _StubDispatchAdapter(should_fail=True)

        outcome = process_payload(
            {},
            _StubIngressAdapter(activity=None, fail_parse=True),
            dispatch,
            arrived_at=SystemClock().now(),
        )

        assert outcome.status is InboxOutcomeStatus.REJECTED
        assert dispatch.faults == []

    @pytest.mark.spec("ASK-07-002")
    def test_an_activity_with_no_sender_is_not_answered(
        self, report_activity: as_Create
    ) -> None:
        """No sender means no event, so nothing reaches dispatch."""
        # As a sender with no identity would deliver it; the factory itself
        # refuses to build an activity with no actor.
        anonymous = report_activity.model_copy(update={"actor": None})
        assert anonymous.actor is None, "precondition: no sender"
        dispatch = _StubDispatchAdapter(should_fail=True)

        outcome = process_payload(
            {},
            _StubIngressAdapter(activity=anonymous),
            dispatch,
            arrived_at=SystemClock().now(),
        )

        assert outcome.status is InboxOutcomeStatus.REJECTED
        assert dispatch.dispatched == []
        assert dispatch.faults == []

    @pytest.mark.spec("ASK-07-010")
    @pytest.mark.spec("MV-01-007")
    def test_a_fault_that_cannot_be_queued_leaves_the_rejection(
        self, report_activity: as_Create, caplog: pytest.LogCaptureFixture
    ) -> None:
        dispatch = _StubDispatchAdapter(should_fail=True, fault_fails=True)

        with caplog.at_level(logging.ERROR):
            outcome = process_payload(
                {},
                _StubIngressAdapter(activity=report_activity),
                dispatch,
                arrived_at=SystemClock().now(),
            )

        assert outcome.status is InboxOutcomeStatus.REJECTED
        assert "Dispatch raised" in (outcome.failure_reason or "")
        assert any(
            "ProcessingFault not queued" in r.getMessage()
            and report_activity.id_ in r.getMessage()
            and r.exc_info is not None
            for r in caplog.records
        )


class TestInboundRsvpWindows:
    """The receiving actor's RSVP windows reach extraction (EP-07-001/002)."""

    @staticmethod
    def _invite(
        published: datetime, end_time: datetime | None = None
    ) -> as_Activity:
        from vultron.wire.as2.vocab.base.objects.activities.transitive import (
            as_Invite,
        )
        from vultron.wire.as2.vocab.objects.embargo_event import (
            as_EmbargoEvent,
        )

        kwargs: dict[str, Any] = {
            "object_": make(
                as_EmbargoEvent,
                context=CASE_ID,
                end_time=published + timedelta(days=90),
            ),
            "context": make(
                as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=CASE_ID
            ),
            "actor": SENDER_ID,
            "published": published,
            # The invitee, named in target (ADR-0205).
            "to": [CASE_OWNER_ID],
            "target": CASE_OWNER_ID,
        }
        if end_time is not None:
            kwargs["end_time"] = end_time
        return make(as_Invite, **kwargs)

    def _deadline(
        self, activity: as_Activity, actor_config: ActorConfig | None
    ) -> datetime:
        dispatch = _StubDispatchAdapter()
        outcome = process_payload(
            {},
            _StubIngressAdapter(activity=activity),
            dispatch,
            _StubQueuePort(case_known=True),
            actor_config=actor_config,
            arrived_at=SystemClock().now(),
        )
        assert outcome.status == "processed", outcome.failure_reason
        deadline = cast(Any, dispatch.dispatched[0]).rsvp_deadline
        assert isinstance(deadline, datetime)
        return deadline

    @pytest.mark.spec("EP-07-001")
    @pytest.mark.spec("EP-07-007")
    def test_configured_default_window_applies(self) -> None:
        published = datetime.now(tz=UTC)
        config = ActorConfig(default_rsvp_window=timedelta(days=14))
        assert self._deadline(self._invite(published), config) == (
            published + timedelta(days=14)
        )

    @pytest.mark.spec("EP-07-001")
    @pytest.mark.spec("EP-07-009")
    def test_no_config_applies_the_protocol_default(self) -> None:
        published = datetime.now(tz=UTC)
        assert self._deadline(self._invite(published), None) == (
            published + timedelta(days=7)
        )

    @pytest.mark.spec("EP-07-002")
    @pytest.mark.spec("EP-07-008")
    @pytest.mark.spec("EP-07-012")
    def test_configured_minimum_window_applies(self) -> None:
        published = datetime.now(tz=UTC)
        config = ActorConfig(min_rsvp_window=timedelta(days=4))
        invite = self._invite(
            published, end_time=published + timedelta(days=1)
        )
        assert self._deadline(invite, config) == published + timedelta(days=4)


# ---------------------------------------------------------------------------
# One delivery is one act (ADR-0176)
# ---------------------------------------------------------------------------


class _InstantRecordingDispatch(_StubDispatchAdapter):
    """Records the act instant its dispatch sees, and may process a replay."""

    def __init__(self, replay: Callable[[], object] | None = None) -> None:
        super().__init__()
        self.seen: list[datetime] = []
        self.locked: list[bool] = []
        self._replay = replay

    def dispatch(self, event: VultronEvent) -> HandlerResult:
        from vultron.core.behaviors.bridge.act_instant import read_act_instant

        self.seen.append(read_act_instant())
        self.locked.append(tree_lock_held())
        if self._replay is not None:
            replay, self._replay = self._replay, None
            replay()
            self.seen.append(read_act_instant())
        return super().dispatch(event)


_FIRST = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
_REPLAY = _FIRST + timedelta(minutes=5)


class TestOneDeliveryIsOneAct:
    @pytest.mark.spec("CS-13-010")
    def test_runs_at_its_arrival_stamp_under_the_lock(
        self, report_activity: as_Create
    ) -> None:
        """The delivery's instant is the stamp it arrived with; the act takes
        the tree lock and reads no clock of its own."""
        dispatch = _InstantRecordingDispatch()

        process_payload(
            {},
            _StubIngressAdapter(activity=report_activity),
            dispatch,
            arrived_at=_FIRST,
        )

        assert dispatch.seen == [_FIRST]
        assert dispatch.locked == [True]

    @pytest.mark.spec("CS-13-010")
    @pytest.mark.spec("CBT-03-003")
    def test_a_replay_inside_a_delivery_is_judged_at_its_own_stamp(
        self, report_activity: as_Create
    ) -> None:
        """A held activity replayed inside the act that released it runs at
        its own arrival stamp, and the outer act's comes back after it."""
        inner = _InstantRecordingDispatch()

        def _replay() -> None:
            process_payload(
                {},
                _StubIngressAdapter(activity=report_activity),
                inner,
                arrived_at=_REPLAY,
            )

        outer = _InstantRecordingDispatch(replay=_replay)
        process_payload(
            {},
            _StubIngressAdapter(activity=report_activity),
            outer,
            arrived_at=_FIRST,
        )

        assert inner.seen == [_REPLAY]
        assert outer.seen == [_FIRST, _FIRST]


# The shared stores and lock reset (``test.support.stub_invite_arrival``),
# bound here so only this module sees them.
case_actor_dl = stub_invite_arrival.case_actor_dl
invitee_dl = stub_invite_arrival.invitee_dl
clear_actor_locks = stub_invite_arrival.clear_actor_locks


# ---------------------------------------------------------------------------
# A full-case Invite before the Announce waits at the inbox (CM-11-033)
# ---------------------------------------------------------------------------

# The CASE_MANAGER, the invitee, the case, the stub Invite, the case-scoped
# Note and the delivery come from ``test.support.stub_invite_arrival``, which
# drives the same real adapters as the stub-Invite arrival tests (#4915).
_FCI_INVITE_ID = f"{INVITED_CASE_ID}/invitations/full-6309"
_FCI_RECEIVED = "received the full-case Invite"


def _fci_full_case_invite_body() -> dict[str, Any]:
    """The CASE_MANAGER's full-case Invite to the invitee."""
    return delivered_body(
        rm_invite_to_full_case_activity(
            make(as_Organization, id_=INVITEE_ID),
            case_stub(INVITED_CASE_ID),
            LedgerPosition(log_index=0, entry_hash="ab" * 32),
            id_=_FCI_INVITE_ID,
            actor=CASE_ACTOR_ID,
            to=[INVITEE_ID],
            at=authored_at(),
        )
    )


def _fci_received_logs(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The invitee's log lines recording that it judged the Invite."""
    return [
        r.getMessage()
        for r in caplog.records
        if _FCI_RECEIVED in r.getMessage()
    ]


@pytest.mark.usefixtures("clear_actor_locks")
class TestFullCaseInviteBeforeTheAnnounce:
    """A full-case Invite with no replica is held, then judged on replay.

    The Invite is case-scoped, so the inbox's defer check holds it until
    the Announce creates the replica (CM-11-033, HP-01-041).  Its tree
    declares no no-case path, so it is judged only on the
    participant-replica path, against the replica's CASE_MANAGER
    (CM-11-032).
    """

    @pytest.mark.spec("CM-11-033")
    @pytest.mark.spec("CM-11-032")
    @pytest.mark.spec("HP-01-041")
    def test_an_anchored_invitee_judges_it_after_the_announce_replay(
        self,
        case_actor_dl: SqliteDataLayer,
        invitee_dl: SqliteDataLayer,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Deferred before the Announce; admitted on its replay."""
        dl = invitee_dl
        stub = deliver(dl, stub_invite_body(case_actor_dl)[1])
        assert stub.status is InboxOutcomeStatus.PROCESSED, stub.failure_reason

        with caplog.at_level(logging.DEBUG):
            held = deliver(dl, _fci_full_case_invite_body())

            assert held.status is InboxOutcomeStatus.DEFERRED, (
                held.failure_reason
            )
            assert awaiting(dl) == [_FCI_INVITE_ID]
            assert _fci_received_logs(caplog) == [], (
                "the Invite was judged before the replica existed"
            )

            announced = deliver(dl, sealed_announce_body(case_actor_dl))
            assert announced.status is InboxOutcomeStatus.PROCESSED, (
                announced.failure_reason
            )
            assert isinstance(dl.read(INVITED_CASE_ID), VulnerabilityCase)

            drain(dl)

        assert awaiting(dl) == []
        record = dl.read(ReceivedActivityRecord.build_id(_FCI_INVITE_ID))
        assert isinstance(record, ReceivedActivityRecord)
        assert record.stage is ReceivedStage.ARCHIVED, "archived as applied"
        assert len(_fci_received_logs(caplog)) == 1
        assert any(
            r.getMessage().startswith("InviteActorToFullCaseReceivedBT:")
            and f"takes the {ReceivedPath.PARTICIPANT_REPLICA.value} path"
            in r.getMessage()
            for r in caplog.records
        ), "the replayed Invite was not judged on the participant-replica path"

    @pytest.mark.spec("CM-11-033")
    @pytest.mark.spec("CBT-03-003")
    def test_with_no_trust_anchor_it_is_dropped_unjudged_when_the_hold_expires(
        self,
        case_actor_dl: SqliteDataLayer,
        invitee_dl: SqliteDataLayer,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """No anchor admits the Announce, so the held Invite expires unjudged."""
        dl = invitee_dl
        with caplog.at_level(logging.DEBUG):
            held = deliver(dl, _fci_full_case_invite_body())
            assert held.status is InboxOutcomeStatus.DEFERRED, (
                held.failure_reason
            )

            announced = deliver(dl, sealed_announce_body(case_actor_dl))
            assert announced.status is InboxOutcomeStatus.REJECTED
            assert dl.read(INVITED_CASE_ID) is None, (
                "an Announce with no trust anchor created the replica"
            )
            assert awaiting(dl) == [_FCI_INVITE_ID]

            assert not pending_record(dl).invite_anchored
            age_queue(dl, LONG_AGO)

            # The next case-scoped delivery finds the hold expired.
            expired = deliver(
                dl, note_body("https://example.org/notes/n-6309")
            )
            drain(dl)

        assert expired.status is InboxOutcomeStatus.REJECTED
        assert awaiting(dl) == [], "the expired hold is dropped"
        assert dl.read(PENDING_ID) is None
        assert (
            dl.read(ReceivedActivityRecord.build_id(_FCI_INVITE_ID)) is None
        ), "the expired hold kept the Invite's record"
        assert _fci_received_logs(caplog) == [], "the held Invite was judged"
