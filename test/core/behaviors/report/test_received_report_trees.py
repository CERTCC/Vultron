#!/usr/bin/env python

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

"""Tests for received-report behavior trees and use-case integration.

Covers all four report-lifecycle BTs (issue #759 AC-1 through AC-5):
  - ``CreateReportReceivedBT``    — stores report; intake archives activity
  - ``AckReportReceivedBT``      — intake archives activity; forwards own ack
  - ``CloseReportReceivedBT``    — intake archives activity; refuses on a case
  - ``InvalidateReportReceivedBT`` — intake archives activity; RM → INVALID

Each BT is tested at three levels:
  1. Node-level (individual storage / transition nodes)
  2. Tree-level (full factory via BTBridge)
  3. Use-case-level (``*ReceivedUseCase.execute()``)
"""

import logging
from typing import cast

import pytest
from py_trees.common import Status

from test.support.act_runner import run_in_act, run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from test.support.received import with_evidence
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.received_run import path_refusal
from vultron.core.behaviors.report.nodes.storage import (
    StoreReportNode,
)
from vultron.core.behaviors.report.received_report_trees import (
    create_ack_report_received_tree,
    create_invalidate_report_received_tree,
    create_report_received_tree,
)
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.events import MessageSemantics
from vultron.core.models.events.report import (
    AckReportReceivedEvent,
    CloseReportReceivedEvent,
    CreateReportReceivedEvent,
    InvalidateReportReceivedEvent,
)
from vultron.core.models.offer_record import VultronOfferRecord
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.report import VulnerabilityReport as CoreReport
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.report import (
    AckReportReceivedUseCase,
    CloseReportReceivedUseCase,
    CreateReportReceivedUseCase,
    InvalidateReportReceivedUseCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ACTOR_ID = "https://example.org/actors/vendor"
FINDER_ID = "https://example.org/actors/finder"
REPORT_ID = "https://example.org/reports/rpt-bt-01"
ACTIVITY_ID = "https://example.org/activities/act-bt-01"
CASE_ID = "https://example.org/cases/case-bt-01"
PARTICIPANT_ID = "https://example.org/participants/p-bt-01"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _archived_by_intake(dl: SqliteDataLayer, activity_id: str) -> bool:
    """True when intake archived *activity_id* under the receiver's key."""
    from vultron.core.models.received_activity_record import (
        ReceivedActivityRecord,
    )

    record = dl.read(ReceivedActivityRecord.build_id(activity_id))
    return isinstance(record, ReceivedActivityRecord)


def _make_activity(
    id_: str = ACTIVITY_ID,
    type_: str = "Create",
    actor: str = ACTOR_ID,
) -> VultronActivity:
    """Build a minimal VultronActivity with sensible defaults."""
    return make(VultronActivity, id_=id_, type_=type_, actor=actor)


def _setup_case_with_participant(
    dl: SqliteDataLayer,
    report_id: str = REPORT_ID,
    actor_id: str = ACTOR_ID,
    initial_rm: RM = RM.RECEIVED,
) -> tuple[as_VulnerabilityCase, CaseParticipant]:
    """Create and persist a as_VulnerabilityCase linked to a report.

    Adds a CaseParticipant for *actor_id* so RM transition nodes can find
    the participant record.

    Returns:
        Tuple of (case, participant) as persisted in *dl*.
    """
    report = make(CoreReport, id_=report_id)
    dl.save(report)

    participant = make(
        CaseParticipant,
        id_=PARTICIPANT_ID,
        attributed_to=actor_id,
        context=CASE_ID,
        participant_statuses=[
            make(
                ParticipantStatus,
                rm=RmDimension(state=initial_rm),
                context=CASE_ID,
                attributed_to=actor_id,
            )
        ],
    )
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="BT Test Case",
    )
    case.vulnerability_reports.append(report_id)
    case.case_participants.append(participant.id_)
    case.actor_participant_index[actor_id] = participant.id_

    dl.save(participant)
    dl.save(case)
    return case, participant


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=ACTOR_ID,
    )


@pytest.fixture
def bridge(dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=dl)


# ---------------------------------------------------------------------------
# StoreReportNode
# ---------------------------------------------------------------------------


class TestStoreReportNode:
    def test_stores_report_in_dl(
        self, dl: SqliteDataLayer, bridge: BTBridge
    ) -> None:
        """StoreReportNode persists a VulnerabilityReport → SUCCESS."""
        report = make(CoreReport, id_=REPORT_ID)
        node = StoreReportNode(report_id=REPORT_ID, report_obj=report)
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)

        assert result.status == Status.SUCCESS
        stored = dl.read(REPORT_ID)
        assert stored is not None

    def test_idempotent_second_store(
        self, dl: SqliteDataLayer, bridge: BTBridge
    ) -> None:
        """StoreReportNode is idempotent — second call is a no-op SUCCESS."""
        report = make(CoreReport, id_=REPORT_ID)
        dl.create(report)  # pre-store

        node = StoreReportNode(report_id=REPORT_ID, report_obj=report)
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS

    def test_no_report_obj_succeeds_with_warning(
        self,
        dl: SqliteDataLayer,
        bridge: BTBridge,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """StoreReportNode with report_obj=None logs warning → SUCCESS."""
        node = StoreReportNode(report_id=REPORT_ID, report_obj=None)
        with caplog.at_level(logging.WARNING):
            result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)

        assert result.status == Status.SUCCESS
        assert dl.read(REPORT_ID) is None

    def test_empty_report_id_is_no_op(self, bridge: BTBridge) -> None:
        """StoreReportNode with empty report_id is a no-op SUCCESS."""
        node = StoreReportNode(
            report_id="", report_obj=make(CoreReport, id_=REPORT_ID)
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS


# ---------------------------------------------------------------------------
# CreateParticipantStatusNode — RM.CLOSED / RM.INVALID via canonical writer
# ---------------------------------------------------------------------------


class TestCreateParticipantStatusNodeClosed:
    """CreateParticipantStatusNode(rm_state=RM.CLOSED) replaces the deleted
    TransitionCaseParticipantRMtoClosed bypass node (ADR-0089 AC-4)."""

    def test_transitions_rm_to_closed(
        self, dl: SqliteDataLayer, bridge: BTBridge
    ) -> None:
        """Participant RM → CLOSED when case found for report."""
        from vultron.core.behaviors.case.nodes.participant.status import (
            CreateParticipantStatusNode,
        )

        _setup_case_with_participant(dl, REPORT_ID, ACTOR_ID, RM.INVALID)

        node = CreateParticipantStatusNode(
            actor_id=ACTOR_ID,
            rm_state=RM.CLOSED,
            vf_state=None,
            d_state=None,
            pxa_state=None,
        )
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, case_id=CASE_ID
        )

        assert result.status == Status.SUCCESS
        updated_case = cast(as_VulnerabilityCase, dl.read(CASE_ID))
        p_id = updated_case.actor_participant_index[ACTOR_ID]
        participant = cast(CaseParticipant, dl.read(p_id))
        assert participant.participant_statuses[-1].rm.state == RM.CLOSED

    def test_no_case_id_fails(
        self,
        dl: SqliteDataLayer,
        bridge: BTBridge,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """No ``/case_id`` on the blackboard → WARNING logged, FAILURE returned."""
        from vultron.core.behaviors.case.nodes.participant.status import (
            CreateParticipantStatusNode,
        )

        report = make(CoreReport, id_=REPORT_ID)
        dl.save(report)

        node = CreateParticipantStatusNode(
            actor_id=ACTOR_ID,
            rm_state=RM.CLOSED,
            vf_state=None,
            d_state=None,
            pxa_state=None,
        )
        with caplog.at_level(logging.WARNING):
            result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)

        assert result.status == Status.FAILURE
        warn_msgs = [
            r.message for r in caplog.records if r.levelno == logging.WARNING
        ]
        assert any("no case_id" in m.lower() for m in warn_msgs)

    def test_participant_absent_from_case_fails(
        self, dl: SqliteDataLayer, bridge: BTBridge
    ) -> None:
        """Case present but actor not a participant → FAILURE."""
        from vultron.core.behaviors.case.nodes.participant.status import (
            CreateParticipantStatusNode,
        )

        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID,
            vulnerability_reports=[REPORT_ID],
        )
        dl.save(case)
        dl.save(make(CoreReport, id_=REPORT_ID))

        node = CreateParticipantStatusNode(
            actor_id=ACTOR_ID,
            rm_state=RM.CLOSED,
            vf_state=None,
            d_state=None,
            pxa_state=None,
        )
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, case_id=CASE_ID
        )
        assert result.status == Status.FAILURE


class TestCreateParticipantStatusNodeInvalid:
    """CreateParticipantStatusNode(rm_state=RM.INVALID) replaces the deleted
    TransitionCaseParticipantRMtoInvalid bypass node (ADR-0089 AC-4)."""

    def test_transitions_rm_to_invalid(
        self, dl: SqliteDataLayer, bridge: BTBridge
    ) -> None:
        """Participant RM → INVALID when case found for report."""
        from vultron.core.behaviors.case.nodes.participant.status import (
            CreateParticipantStatusNode,
        )

        _setup_case_with_participant(dl, REPORT_ID, ACTOR_ID, RM.RECEIVED)

        node = CreateParticipantStatusNode(
            actor_id=ACTOR_ID,
            rm_state=RM.INVALID,
            vf_state=None,
            d_state=None,
            pxa_state=None,
        )
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, case_id=CASE_ID
        )

        assert result.status == Status.SUCCESS
        updated_case = cast(as_VulnerabilityCase, dl.read(CASE_ID))
        p_id = updated_case.actor_participant_index[ACTOR_ID]
        participant = cast(CaseParticipant, dl.read(p_id))
        assert participant.participant_statuses[-1].rm.state == RM.INVALID

    def test_no_case_id_fails(
        self,
        dl: SqliteDataLayer,
        bridge: BTBridge,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """No ``/case_id`` on the blackboard → WARNING logged, FAILURE returned."""
        from vultron.core.behaviors.case.nodes.participant.status import (
            CreateParticipantStatusNode,
        )

        report = make(CoreReport, id_=REPORT_ID)
        dl.save(report)

        node = CreateParticipantStatusNode(
            actor_id=ACTOR_ID,
            rm_state=RM.INVALID,
            vf_state=None,
            d_state=None,
            pxa_state=None,
        )
        with caplog.at_level(logging.WARNING):
            result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)

        assert result.status == Status.FAILURE
        warn_msgs = [
            r.message for r in caplog.records if r.levelno == logging.WARNING
        ]
        assert any("no case_id" in m.lower() for m in warn_msgs)

    def test_participant_absent_from_case_fails(
        self, dl: SqliteDataLayer, bridge: BTBridge
    ) -> None:
        """Case present but actor not a participant → FAILURE."""
        from vultron.core.behaviors.case.nodes.participant.status import (
            CreateParticipantStatusNode,
        )

        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID,
            vulnerability_reports=[REPORT_ID],
        )
        dl.save(case)
        dl.save(make(CoreReport, id_=REPORT_ID))

        node = CreateParticipantStatusNode(
            actor_id=ACTOR_ID,
            rm_state=RM.INVALID,
            vf_state=None,
            d_state=None,
            pxa_state=None,
        )
        result = run_tree(
            bridge, tree=node, actor_id=ACTOR_ID, case_id=CASE_ID
        )
        assert result.status == Status.FAILURE


# ---------------------------------------------------------------------------
# Helpers: build events for tree / use-case tests
# ---------------------------------------------------------------------------


def _make_create_report_event() -> CreateReportReceivedEvent:
    # object_ IS the report for CreateReport (report_id = object_id)
    return with_evidence(
        CreateReportReceivedEvent(
            semantic_type=MessageSemantics.CREATE_REPORT,
            activity_id=ACTIVITY_ID,
            actor_id=ACTOR_ID,
            object_=make(CoreReport, id_=REPORT_ID),
            inner_object=make(CoreReport, id_=REPORT_ID),
            activity=_make_activity(type_="Create"),
        )
    )


def _make_ack_report_event() -> AckReportReceivedEvent:
    return with_evidence(
        AckReportReceivedEvent(
            semantic_type=MessageSemantics.ACK_REPORT,
            activity_id=ACTIVITY_ID,
            actor_id=ACTOR_ID,
            object_=make(CoreReport, id_=ACTIVITY_ID),
            inner_object=make(CoreReport, id_=REPORT_ID),
            activity=_make_activity(type_="Read"),
            receiving_actor_id=ACTOR_ID,
        )
    )


def _record_offer_to_sender(dl: SqliteDataLayer) -> None:
    """Record the acknowledged Offer as addressed to the RK's sender.

    The receiver admits RK only from an addressee of an Offer it recorded
    (RMB-08-004).
    """
    dl.create(
        VultronOfferRecord(
            offer_id=ACTIVITY_ID,
            report_id=REPORT_ID,
            offer_actor_id="https://example.org/actors/finder",
            offer_to=[ACTOR_ID],
        )
    )


def _make_close_report_event() -> CloseReportReceivedEvent:
    return with_evidence(
        CloseReportReceivedEvent(
            semantic_type=MessageSemantics.CLOSE_REPORT,
            activity_id=ACTIVITY_ID,
            actor_id=ACTOR_ID,
            object_=make(CoreReport, id_=ACTIVITY_ID),
            inner_object=make(CoreReport, id_=REPORT_ID),
            activity=_make_activity(type_="Reject"),
        )
    )


def _make_invalidate_report_event() -> InvalidateReportReceivedEvent:
    return with_evidence(
        InvalidateReportReceivedEvent(
            semantic_type=MessageSemantics.INVALIDATE_REPORT,
            activity_id=ACTIVITY_ID,
            actor_id=ACTOR_ID,
            object_=make(CoreReport, id_=ACTIVITY_ID),
            inner_object=make(CoreReport, id_=REPORT_ID),
            activity=_make_activity(type_="TentativeReject"),
        )
    )


# ---------------------------------------------------------------------------
# CreateReportReceivedBT (tree factory + use case)
# ---------------------------------------------------------------------------


class TestCreateReportReceivedTree:
    def test_happy_path_stores_report_and_activity(
        self, dl: SqliteDataLayer
    ) -> None:
        """Full BT stores the VulnerabilityReport and intake archives the activity."""
        event = _make_create_report_event()
        tree = create_report_received_tree(event)
        bridge = BTBridge(datalayer=dl)
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)

        assert result.status == Status.SUCCESS
        assert dl.read(REPORT_ID) is not None
        assert _archived_by_intake(dl, ACTIVITY_ID)

    def test_idempotent_run_succeeds(self, dl: SqliteDataLayer) -> None:
        """Second BT execution is idempotent — no-op SUCCESS."""
        event = _make_create_report_event()
        bridge = BTBridge(datalayer=dl)

        for _ in range(2):
            tree = create_report_received_tree(event)
            result = run_tree(
                bridge, tree=tree, actor_id=ACTOR_ID, activity=event
            )
            assert result.status == Status.SUCCESS


class TestCreateReportReceivedUseCase:
    def test_use_case_stores_report_and_activity(self) -> None:
        """Use case delegates to BT; report and activity are persisted."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        event = _make_create_report_event()
        run_in_act(
            CreateReportReceivedUseCase(dl, event, **use_case_ports(dl))
        )

        assert dl.read(REPORT_ID) is not None
        assert _archived_by_intake(dl, ACTIVITY_ID)

    def test_use_case_is_idempotent(self) -> None:
        """Calling use case twice does not raise and stays consistent."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        event = _make_create_report_event()
        run_in_act(
            CreateReportReceivedUseCase(dl, event, **use_case_ports(dl))
        )
        run_in_act(
            CreateReportReceivedUseCase(dl, event, **use_case_ports(dl))
        )

        assert dl.read(REPORT_ID) is not None
        assert _archived_by_intake(dl, ACTIVITY_ID)


# ---------------------------------------------------------------------------
# AckReportReceivedBT (tree factory + use case)
# ---------------------------------------------------------------------------


class TestAckReportReceivedTree:
    def test_happy_path_archives_activity(self, dl: SqliteDataLayer) -> None:
        """Full BT archives the AckReport activity via intake → SUCCESS."""
        _record_offer_to_sender(dl)
        event = _make_ack_report_event()
        tree = create_ack_report_received_tree(
            event, sender_rule=AckReportReceivedUseCase.sender_entitlement
        )
        bridge = BTBridge(datalayer=dl)
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)

        assert result.status == Status.SUCCESS
        assert _archived_by_intake(dl, ACTIVITY_ID)

    def test_does_not_create_participant_status(
        self, dl: SqliteDataLayer
    ) -> None:
        """AckReportReceivedBT must NOT create standalone ParticipantStatus."""
        _record_offer_to_sender(dl)
        event = _make_ack_report_event()
        tree = create_ack_report_received_tree(
            event, sender_rule=AckReportReceivedUseCase.sender_entitlement
        )
        bridge = BTBridge(datalayer=dl)
        run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)

        all_statuses = dl.get_all("ParticipantStatus")
        assert all_statuses == [], (
            "AckReportReceivedBT must not create standalone "
            "ParticipantStatus records"
        )

    def test_idempotent_run_succeeds(self, dl: SqliteDataLayer) -> None:
        """Second BT execution is idempotent — no-op SUCCESS."""
        _record_offer_to_sender(dl)
        event = _make_ack_report_event()
        bridge = BTBridge(datalayer=dl)
        for _ in range(2):
            tree = create_ack_report_received_tree(
                event, sender_rule=AckReportReceivedUseCase.sender_entitlement
            )
            result = run_tree(
                bridge, tree=tree, actor_id=ACTOR_ID, activity=event
            )
            assert result.status == Status.SUCCESS


class TestAckReportReceivedUseCase:
    def test_use_case_archives_activity(self) -> None:
        """Use case delegates to BT; intake archives the activity."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        _record_offer_to_sender(dl)
        event = _make_ack_report_event()
        run_in_act(AckReportReceivedUseCase(dl, event, **use_case_ports(dl)))

        assert _archived_by_intake(dl, ACTIVITY_ID)

    def test_use_case_does_not_create_participant_status(self) -> None:
        """Use case must NOT create standalone ParticipantStatus records."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        _record_offer_to_sender(dl)
        event = _make_ack_report_event()
        run_in_act(AckReportReceivedUseCase(dl, event, **use_case_ports(dl)))

        all_statuses = dl.get_all("ParticipantStatus")
        assert all_statuses == []

    def test_use_case_refuses_a_sender_the_offer_was_not_sent_to(self) -> None:
        """No record of the Offer naming the sender: REFUSED (RMB-08-004)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        result = run_in_act(
            AckReportReceivedUseCase(
                dl, _make_ack_report_event(), **use_case_ports(dl)
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        # A door refused it before intake, so nothing is recorded; the
        # outcome stage leaves its receipt stub (CLP-10-010, CLP-10-018).
        assert not _archived_by_intake(dl, ACTIVITY_ID)


# ---------------------------------------------------------------------------
# CloseReportReceivedUseCase (no tree: every
# Reject(Offer(VulnerabilityReport)) is refused)
# ---------------------------------------------------------------------------


class TestCloseReportReceivedUseCase:
    @pytest.mark.spec("CM-23-019")
    @pytest.mark.spec("CLP-10-018")
    def test_use_case_refuses_a_close_on_a_case(self) -> None:
        """A ``Reject(Offer(VulnerabilityReport))`` for a case's report is refused.

        The use case refuses it at a door, before intake records it.

        No receiver applies one (CM-23-019), so the sender's RM does not move.
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        _setup_case_with_participant(dl, REPORT_ID, ACTOR_ID, RM.INVALID)
        event = _make_close_report_event()
        result = run_in_act(
            CloseReportReceivedUseCase(dl, event, **use_case_ports(dl))
        )

        assert result.disposition is HandlerDisposition.REFUSED
        # A door refused it before intake, so nothing is recorded; the
        # outcome stage leaves its receipt stub (CLP-10-010, CLP-10-018).
        assert not _archived_by_intake(dl, ACTIVITY_ID)
        updated_case = cast(as_VulnerabilityCase, dl.read(CASE_ID))
        p_id = updated_case.actor_participant_index[ACTOR_ID]
        participant = cast(CaseParticipant, dl.read(p_id))
        assert participant.participant_statuses[-1].rm.state == RM.INVALID

    def test_use_case_warns_when_no_case(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Use case ledgers WARNING when no case is found for the report.

        The BT now returns FAILURE rather than soft-passing (ISSUE-2548), so the
        use case's non-SUCCESS branch is what surfaces the diagnostic.  The
        sender is an addressee of the recorded Offer, the pre-case standing
        (CM-23-019), so the refusal is the unknown case's.
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        _record_offer_to_sender(dl)
        event = _make_close_report_event()

        with caplog.at_level(logging.WARNING):
            run_in_act(
                CloseReportReceivedUseCase(dl, event, **use_case_ports(dl))
            )

        warn_msgs = [
            r.message for r in caplog.records if r.levelno == logging.WARNING
        ]
        assert any(
            "no vulnerabilitycase for report" in m.lower() for m in warn_msgs
        )


# ---------------------------------------------------------------------------
# InvalidateReportReceivedBT (tree factory + use case)
# ---------------------------------------------------------------------------


class TestInvalidateReportReceivedTree:
    @pytest.mark.spec("HP-01-039")
    @pytest.mark.spec("RSH-08-003")
    def test_a_replica_refuses_it_at_the_path_stage(
        self, dl: SqliteDataLayer
    ) -> None:
        """A replica refuses the TentativeReject before intake.

        RSH-08-003 (#3814): ``ACTOR_ID`` is an ordinary participant, not the
        CASE_MANAGER, so the sender's RM → INVALID does not run here — the
        replica takes it from the ledger.  The tree declares the manager path
        alone, so the path stage refuses it there (HP-01-039, #6394).  The
        CASE_MANAGER transition is covered by ``test_report_routing_guard.py``
        and ``test_receive_tree_ledger_commit.py``.
        """
        _setup_case_with_participant(dl, REPORT_ID, ACTOR_ID, RM.RECEIVED)
        event = _make_invalidate_report_event()
        tree = create_invalidate_report_received_tree(
            event,
            sender_rule=InvalidateReportReceivedUseCase.sender_entitlement,
        )
        bridge = BTBridge(datalayer=dl)
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID, activity=event)

        assert result.status == Status.FAILURE
        refusal = path_refusal(tree)
        assert refusal is not None
        # The fixture's case names no CASE_MANAGER (CM-02-014).
        assert refusal.reason == f"case '{CASE_ID}' has no CASE_MANAGER"
        assert not _archived_by_intake(dl, ACTIVITY_ID)

        updated_case = cast(as_VulnerabilityCase, dl.read(CASE_ID))
        p_id = updated_case.actor_participant_index[ACTOR_ID]
        participant = cast(CaseParticipant, dl.read(p_id))
        assert participant.participant_statuses[-1].rm.state == RM.RECEIVED

    def test_no_case_fails_before_recording_the_activity(
        self, dl: SqliteDataLayer, caplog: pytest.LogCaptureFixture
    ) -> None:
        """No case linked to report → BT FAILURE, but the activity is stored.

        Previously this soft-passed to SUCCESS.  The RM transition never
        happened, so reporting success hid the fact that this actor's case
        replica had not arrived yet (ARCH-15-001, ISSUE-2548).  The stored
        activity from step 1 is what makes a later retry possible.
        """
        event = _make_invalidate_report_event()
        tree = create_invalidate_report_received_tree(
            event,
            sender_rule=InvalidateReportReceivedUseCase.sender_entitlement,
        )
        bridge = BTBridge(datalayer=dl)

        with caplog.at_level(logging.INFO):
            result = run_tree(
                bridge, tree=tree, actor_id=ACTOR_ID, activity=event
            )

        assert result.status == Status.FAILURE
        msgs = [r.message for r in caplog.records]
        assert any(
            "no vulnerabilitycase for report" in m.lower() for m in msgs
        )
        # A door refused it before intake, so nothing is recorded; the
        # outcome stage leaves its receipt stub (CLP-10-010, CLP-10-018).
        assert not _archived_by_intake(dl, ACTIVITY_ID)

    def test_a_replica_refuses_every_redelivery(
        self, dl: SqliteDataLayer
    ) -> None:
        """Each delivery to a replica is refused alike, and RM never moves."""
        _setup_case_with_participant(dl, REPORT_ID, ACTOR_ID, RM.RECEIVED)
        event = _make_invalidate_report_event()
        bridge = BTBridge(datalayer=dl)

        for _ in range(2):
            tree = create_invalidate_report_received_tree(
                event,
                sender_rule=InvalidateReportReceivedUseCase.sender_entitlement,
            )
            result = run_tree(
                bridge, tree=tree, actor_id=ACTOR_ID, activity=event
            )
            assert result.status == Status.FAILURE
        updated_case = cast(as_VulnerabilityCase, dl.read(CASE_ID))
        p_id = updated_case.actor_participant_index[ACTOR_ID]
        participant = cast(CaseParticipant, dl.read(p_id))
        assert participant.participant_statuses[-1].rm.state == RM.RECEIVED


class TestInvalidateReportReceivedUseCase:
    @pytest.mark.spec("HP-01-005")
    def test_use_case_refuses_it_at_a_replica(self) -> None:
        """A non-manager receiver refuses it and writes no RM state.

        RSH-08-003 (#3814): the transition at the CASE_MANAGER is covered
        elsewhere; a replica's path stage refuses it (HP-01-005, #6394).
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        _setup_case_with_participant(dl, REPORT_ID, ACTOR_ID, RM.RECEIVED)
        event = _make_invalidate_report_event()
        result = run_in_act(
            InvalidateReportReceivedUseCase(dl, event, **use_case_ports(dl))
        )

        assert result.disposition is HandlerDisposition.REFUSED
        # The fixture's case names no CASE_MANAGER (CM-02-014).
        assert result.reason == f"case '{CASE_ID}' has no CASE_MANAGER"
        assert not _archived_by_intake(dl, ACTIVITY_ID)
        updated_case = cast(as_VulnerabilityCase, dl.read(CASE_ID))
        p_id = updated_case.actor_participant_index[ACTOR_ID]
        participant = cast(CaseParticipant, dl.read(p_id))
        assert participant.participant_statuses[-1].rm.state == RM.RECEIVED

    def test_use_case_warns_when_no_case(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Use case ledgers WARNING when no case is found for the report.

        The BT now returns FAILURE rather than soft-passing (ISSUE-2548), so the
        use case's non-SUCCESS branch is what surfaces the diagnostic.
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=ACTOR_ID,
        )
        event = _make_invalidate_report_event()

        with caplog.at_level(logging.WARNING):
            run_in_act(
                InvalidateReportReceivedUseCase(
                    dl, event, **use_case_ports(dl)
                )
            )

        warn_msgs = [
            r.message for r in caplog.records if r.levelno == logging.WARNING
        ]
        assert any(
            "no vulnerabilitycase for report" in m.lower() for m in warn_msgs
        )


def test_report_verdict_tree_runs_case_clock_decisions_after_sender_guard() -> (
    None
):
    """A TentativeReject(Offer(VulnerabilityReport)) tree checks the addressee
    (HP-01-005), picks the receiver's path (HP-01-035), resolves the case,
    checks the sender, judges the sender's number in its order, then runs
    the CASE_MANAGER's clock decisions, the embargo end-time check among
    them, before its guards (HP-01-008, SYNC-21-023, CLP-10-025,
    EMB-13-003).

    A ``Reject(Offer(VulnerabilityReport))`` tree has no guards to run them
    before: it refuses every sender on a case (CM-23-019).
    """
    tree = create_invalidate_report_received_tree(
        _make_invalidate_report_event(),
        sender_rule=InvalidateReportReceivedUseCase.sender_entitlement,
    )
    assert [c.name for c in tree.children[:12]] == [
        "ActivityAddressedToReceiverNode",
        "ActivityNotSeenBeforeNode",
        "FindCaseForReport",
        "ReceivedPathNode",
        "CaseOpenToExternalWrites",
        "RequireCaseForReport",
        # The composed SenderRuleGuard, in the stage that answers a refused
        # participant (CLP-10-085).
        "SenderGuardStage",
        "IntakeReceivedActivityNode",
        "LedgerPositionIfCaseManager",
        "SenderSequenceIfCaseManager",
        "ClockDecisionsIfCaseManager",
        "PreconditionGuardStage",
    ]
