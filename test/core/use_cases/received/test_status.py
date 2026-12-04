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
"""Tests for status-related use-case classes."""

import json
from collections.abc import Callable
from typing import Any, cast

import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BTTestScenario
from test.core.use_cases.received.conftest import (
    queued_bodies,
    seed_case_manager_participant,
    seed_case_participant,
    seed_store_owner_as_case_manager,
)
from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import authored_at, make, with_times
from test.support.received import (
    TEST_SENDER_POSITION,
    delivered_body,
    received_event,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    FastAPIIngressAdapter,
)
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.incomplete_activity import (
    ActivityIncompleteNode,
)
from vultron.core.behaviors.case.received_run import find_node
from vultron.core.behaviors.sender_entitlement import (
    AddresseeSide,
    SenderEntitlementKind,
    SenderRule,
)
from vultron.core.behaviors.status.add_case_status_tree import (
    add_case_status_tree,
)
from vultron.core.behaviors.status.add_participant_status_tree import (
    add_participant_status_tree,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import (
    EmDimension,
    RmDimension,
)
from vultron.core.models.events.status import (
    AddCaseStatusToCaseReceivedEvent,
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.status import (
    AddCaseStatusToCaseReceivedUseCase,
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronBTInternalError
from vultron.wire.as2.enums import as_TransitiveActivityType
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories import (
    add_status_to_case_activity,
    add_status_to_participant_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import (
    as_CaseStatus,
    as_ParticipantStatus,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: The CASE_MANAGER of the replica tests below: the one sender a replica
#: admits an Add(CaseStatus) from (RSH-04-005).
_CASE_MANAGER_ID = "https://example.org/users/case-manager"


def _seed_replica(dl: SqliteDataLayer, case: as_VulnerabilityCase) -> None:
    """Make *dl* a participant replica of *case*, whose CASE_MANAGER is
    ``_CASE_MANAGER_ID``, so a received Add(CaseStatus) reaches its guards."""
    seed_case_manager_participant(dl, case, _CASE_MANAGER_ID)
    seed_case_participant(dl, case, cast(str, dl.actor_id))


class TestStatusUseCases:
    """Tests for case status and participant status handlers."""

    def test_add_case_status_from_the_case_manager_writes_nothing(
        self, monkeypatch: pytest.MonkeyPatch, make_payload: Callable[..., Any]
    ) -> None:
        """A replica admits the CASE_MANAGER's Add(CaseStatus) and writes
        nothing on receipt: it takes the status from the ledger fan-out
        (RSH-04-005, RSH-08-003)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_cs3",
            name="Add Status Case",
            attributed_to=_CASE_MANAGER_ID,
        )
        status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_cs3/statuses/s3",
            context=case.id_,
        )
        seed_case_manager_participant(dl, case, _CASE_MANAGER_ID)
        seed_case_participant(dl, case, dl.actor_id)
        dl.create(case)
        dl.create(status)
        before = [getattr(s, "id_", s) for s in case.case_statuses]

        activity = add_status_to_case_activity(
            status,
            case=case,
            actor=_CASE_MANAGER_ID,
            to=[dl.actor_id],
            at=authored_at(),
        )
        event = make_payload(activity, at=dl)

        result = run_in_act(
            AddCaseStatusToCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        stored = cast(as_VulnerabilityCase, dl.read(case.id_))
        status_ids = [getattr(s, "id_", s) for s in stored.case_statuses]
        assert status_ids == before
        assert result.disposition == HandlerDisposition.APPLIED
        assert dl.list_objects("CaseLedgerEntry") == []
        assert queued_bodies(dl) == []

        # HP-01-003: an Add of a status the replica already holds (taken
        # from the ledger) is a no-op, not a refusal.
        stored.case_statuses.append(status)
        dl.save(stored)
        again = run_in_act(
            AddCaseStatusToCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        assert again.disposition == HandlerDisposition.SKIPPED

    @pytest.mark.spec("HP-01-014")
    @pytest.mark.spec("CLP-10-042")
    def test_a_redelivered_case_status_is_skipped_with_no_notice(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The same status under a new activity id: the guard's repeat.

        The seen-before door cannot answer it (a new id), so the case-status
        guard does: it declares a repeat, the runner reports ``SKIPPED`` with
        the guard's reason, and no refusal notice is queued (#5774 AC-3).
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_cs_repeat",
            name="Repeat Status Case",
            attributed_to=_CASE_MANAGER_ID,
        )
        status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_cs_repeat/statuses/s1",
            context=case.id_,
        )
        _seed_replica(dl, case)
        case.case_statuses.append(status)
        dl.create(case)
        dl.create(status)
        activity = add_status_to_case_activity(
            status,
            case=case,
            actor=_CASE_MANAGER_ID,
            to=[dl.actor_id],
            at=authored_at(),
        )

        result = run_in_act(
            AddCaseStatusToCaseReceivedUseCase(
                dl,
                make_payload(activity, at=dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition == HandlerDisposition.SKIPPED
        assert result.reason == (
            f"CaseStatus '{status.id_}' already in case '{case.id_}'"
        )
        assert dl.list_objects("CaseLedgerEntry") == []
        assert queued_bodies(dl) == []

    @pytest.mark.spec("HP-08-007")
    @pytest.mark.parametrize(
        "stored_for_other_case",
        [False, True],
        ids=["carried-names-other-case", "stored-for-other-case"],
    )
    def test_add_case_status_of_another_case_is_refused(
        self, make_payload: Callable[..., Any], stored_for_other_case: bool
    ) -> None:
        """An Add(CaseStatus) whose status belongs to another case is
        refused before the commit: the target case gains no status and no
        entry is written.  The stored-for-other-case arm is what the inbox
        routes when the status id names a status the receiver holds for
        another case, since its rebuild prefers the stored copy (#4831)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_cs3x",
            name="Add Status Case",
            attributed_to="https://test.example/api/v2/actors/test-actor",
        )
        other_case_id = "https://example.org/cases/case_cs3y"
        status_id = f"{other_case_id}/statuses/s1"
        # A participant replica, the only receiver of an Add(CaseStatus),
        # from its CASE_MANAGER (RSH-04-005).
        _seed_replica(dl, case)
        dl.create(case)
        if stored_for_other_case:
            dl.create(
                make(as_CaseStatus, id_=status_id, context=other_case_id)
            )
        carried = make(
            as_CaseStatus,
            id_=status_id,
            context=case.id_ if stored_for_other_case else other_case_id,
        )
        entries_before = len(dl.list_objects("CaseLedgerEntry"))

        result = run_in_act(
            AddCaseStatusToCaseReceivedUseCase(
                dl,
                make_payload(
                    add_status_to_case_activity(
                        carried,
                        case=case,
                        actor=_CASE_MANAGER_ID,
                        to=[dl.actor_id],
                        at=authored_at(),
                    ),
                    at=dl,
                ),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        # Refused for the status's case, not for its sender (RSH-04-005).
        assert "HP-01-006" not in (result.reason or ""), result.reason
        refreshed = cast(as_VulnerabilityCase, dl.read(case.id_))
        assert status_id not in [
            getattr(s, "id_", s) for s in refreshed.case_statuses
        ]
        assert len(dl.list_objects("CaseLedgerEntry")) == entries_before

    def test_add_case_status_blocks_invalid_em_transition(
        self, monkeypatch: pytest.MonkeyPatch, make_payload: Callable[..., Any]
    ) -> None:
        """Invalid EM transition is blocked; status is not appended."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="https://example.org/cases/case_em_guard",
            name="EM Guard Test Case",
        )
        # Seed an existing status with EM.NONE (the initial embargo state)
        initial_status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_em_guard/statuses/s_init",
            context=case.id_,
            em=EmDimension(state=EM.NONE),
        )
        case.case_statuses.append(initial_status)
        _seed_replica(dl, case)
        dl.create(case)

        # Try to add a status with EM.ACTIVE — invalid: NONE → ACTIVE
        # skips the required PROPOSED intermediate state
        bad_status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_em_guard/statuses/s_bad",
            context=case.id_,
            em=EmDimension(state=EM.ACTIVE),
        )
        dl.create(bad_status)

        activity = add_status_to_case_activity(
            bad_status,
            case=case,
            actor=_CASE_MANAGER_ID,
            to=[dl.actor_id],
            at=authored_at(),
        )
        event = make_payload(activity, at=dl)

        result = run_in_act(
            AddCaseStatusToCaseReceivedUseCase(
                dl, event, wire_render_port=As2WireRenderAdapter()
            )
        )

        updated_case = dl.read(case.id_)
        assert updated_case is not None
        updated_case = cast(as_VulnerabilityCase, updated_case)
        status_ids = [getattr(s, "id_", s) for s in updated_case.case_statuses]
        assert bad_status.id_ not in status_ids, (
            "Bad status should not have been appended"
        )
        assert result.disposition == HandlerDisposition.REFUSED
        # Refused for its EM claim, not for its sender (RSH-04-005).
        assert "HP-01-006" not in (result.reason or ""), result.reason
        assert result.reason

    @pytest.mark.spec("CLP-05-001")
    def test_refused_case_status_emits_no_processing_fault(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A refused CaseStatus is answered by no ProcessingFault.

        A guard's refusal is "received and understood but declined", so its
        one answer is the refusal notice (CLP-05-001, MSM-05-001); the
        notice itself is driven end to end in ``test_refusal_notice.py``.
        """
        from unittest.mock import MagicMock

        receiver_id = "https://test.example/api/v2/actors/test-actor"
        sender_id = _CASE_MANAGER_ID
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=receiver_id,
        )
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="https://example.org/cases/case_fault_cs",
            name="Fault Test Case",
        )
        initial_status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_fault_cs/statuses/s_init",
            context=case.id_,
            em=EmDimension(state=EM.NONE),
        )
        case.case_statuses.append(initial_status)
        # The sender holds standing, so its content is refused, not it.
        _seed_replica(dl, case)
        dl.create(case)

        bad_status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_fault_cs/statuses/s_bad",
            context=case.id_,
            em=EmDimension(state=EM.ACTIVE),
        )
        dl.create(bad_status)

        activity = add_status_to_case_activity(
            bad_status,
            case=case,
            actor=sender_id,
            to=[receiver_id],
            at=authored_at(),
        )
        event = make_payload(activity, at=dl)
        event = event.model_copy(update={"receiving_actor_id": receiver_id})

        mock_trigger = MagicMock()
        mock_trigger.emit_processing_fault.return_value = "urn:uuid:fault-1"

        result = run_in_act(
            AddCaseStatusToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=mock_trigger,
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        # Refused for its EM claim, not for its sender (RSH-04-005).
        assert "HP-01-006" not in (result.reason or ""), result.reason
        mock_trigger.emit_processing_fault.assert_not_called()

    def test_refused_case_status_without_trigger_activity_queues_nothing(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """With no trigger port the refusal still stands and nothing is queued."""
        receiver_id = "https://test.example/api/v2/actors/test-actor"
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=receiver_id,
        )
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="https://example.org/cases/case_fault_cs2",
            name="Fault No-Trigger Case",
        )
        initial_status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_fault_cs2/statuses/s_init",
            context=case.id_,
            em=EmDimension(state=EM.NONE),
        )
        case.case_statuses.append(initial_status)
        _seed_replica(dl, case)
        dl.create(case)

        bad_status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_fault_cs2/statuses/s_bad",
            context=case.id_,
            em=EmDimension(state=EM.ACTIVE),
        )
        dl.create(bad_status)

        activity = add_status_to_case_activity(
            bad_status,
            case=case,
            actor=_CASE_MANAGER_ID,
            to=["https://test.example/api/v2/actors/test-actor"],
            at=authored_at(),
        )
        event = make_payload(activity, at=dl)

        result = run_in_act(
            AddCaseStatusToCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=None,
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        # Refused for its EM claim, not for its sender (RSH-04-005).
        assert "HP-01-006" not in (result.reason or ""), result.reason
        assert queued_bodies(dl) == []

    @pytest.mark.spec("CLP-05-001")
    def test_refused_participant_status_emits_no_processing_fault(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A refused ParticipantStatus is answered by no ProcessingFault.

        A guard's refusal is "received and understood but declined", so its
        one answer is the refusal notice (CLP-05-001, MSM-05-001).
        """
        from unittest.mock import MagicMock

        receiver_id = "https://example.org/users/vendor-ps-fault"
        sender_id = "https://example.org/users/vendor-ps-fault"
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id=receiver_id,
        )

        case_id = "https://example.org/cases/case_ps_fault"
        participant = make(
            as_CaseParticipant,
            id_=f"{case_id}/participants/p",
            context=case_id,
            attributed_to=sender_id,
        )
        pstatus = make(
            as_ParticipantStatus,
            id_=f"{case_id}/participants/p/statuses/s1",
            context=case_id,
            rm=RmDimension(state=RM.ACCEPTED),
        )
        participant.participant_statuses.append(pstatus)
        dl.create(participant)
        dl.create(pstatus)

        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=case_id,
            name="PS Fault Test Case",
        )
        case.case_participants.append(participant.id_)
        case.actor_participant_index[sender_id] = participant.id_
        dl.create(case)

        dup_status = make(
            as_ParticipantStatus,
            id_=f"{case_id}/participants/p/statuses/s_dup_closed",
            context=case_id,
            rm=RmDimension(state=RM.VALID),
        )
        dl.create(dup_status)

        activity = add_status_to_participant_activity(
            dup_status,
            participant=participant,
            actor=sender_id,
            to=[receiver_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=receiver_id, at=dl)

        mock_trigger = MagicMock()
        mock_trigger.emit_processing_fault.return_value = "urn:uuid:fault-2"

        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                trigger_activity=mock_trigger,
                wire_render_port=As2WireRenderAdapter(),
            )
        )
        assert result.disposition == HandlerDisposition.REFUSED

        mock_trigger.emit_processing_fault.assert_not_called()

    @pytest.mark.spec("HP-01-003")
    @pytest.mark.spec("RSH-09-008")
    def test_wholly_refused_participant_status_returns_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A refused status returns REFUSED (AC-2, ISSUE-3199, #2255).

        When CheckParticipantStatusAcceptableNode refuses the status, execute()
        returns ``HandlerResult.refused`` so that the inbox DispatchNode writes
        "rejected" to KEY_OUTCOME_STATUS and surfaces a rejected InboxOutcome
        rather than a silent 202 Accepted / processed (HP-01-003).
        """
        # The guard runs at the CASE_MANAGER: a replica takes the update
        # from the CASE_MANAGER alone and refuses this sender first
        # (PCR-03-001).
        receiver_id = "https://example.org/users/case-manager-ps-ac2"
        sender_id = "https://example.org/users/vendor-ps-ac2"
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=receiver_id)

        case_id = "https://example.org/cases/case_ps_ac2"
        participant = make(
            as_CaseParticipant,
            id_=f"{case_id}/participants/p",
            context=case_id,
            attributed_to=sender_id,
        )
        # Seed participant at RM.ACCEPTED: a backward VALID is refused
        pstatus = make(
            as_ParticipantStatus,
            id_=f"{case_id}/participants/p/statuses/s1",
            context=case_id,
            rm=RmDimension(state=RM.ACCEPTED),
        )
        participant.participant_statuses.append(pstatus)
        dl.create(participant)
        dl.create(pstatus)

        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=case_id,
            name="AC-2 Rejection Test Case",
        )
        case.case_participants.append(participant.id_)
        case.actor_participant_index[sender_id] = participant.id_
        seed_case_manager_participant(dl, case, receiver_id)
        dl.create(case)

        # A backward RM — the guard refuses the whole status
        dup_status = make(
            as_ParticipantStatus,
            id_=f"{case_id}/participants/p/statuses/s_dup",
            context=case_id,
            rm=RmDimension(state=RM.VALID),
        )
        dl.create(dup_status)

        activity = add_status_to_participant_activity(
            dup_status,
            participant=participant,
            actor=sender_id,
            to=[receiver_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=receiver_id, at=dl)

        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "ParticipantStatus refused" in result.reason
        assert "rm: ACCEPTED → VALID moves RM backwards" in result.reason
        # The guard declares the whole reason (#5775).
        assert result.reason.startswith(
            "ParticipantStatus refused (RSH-09-008): ParticipantStatus '"
        )

    def test_add_case_status_refuses_an_em_move_the_register_has_not_made(
        self, monkeypatch: pytest.MonkeyPatch, make_payload: Callable[..., Any]
    ) -> None:
        """A status asserting EM other than the case's derived EM is refused.

        EM is derived from the embargo register and is never moved by a
        status (ADR-0122, RSH-09-005): even ``NONE → PROPOSED``, a move the
        EM machine once allowed, refuses the whole status, and the case's EM
        is unchanged.
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_="https://example.org/cases/case_em_valid",
            name="EM Valid Transition Case",
        )
        initial_status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_em_valid/statuses/s_init",
            context=case.id_,
            em=EmDimension(state=EM.NONE),
        )
        case.case_statuses.append(initial_status)
        _seed_replica(dl, case)
        dl.create(case)

        # NONE → PROPOSED with no proposal in the register
        asserted_status = make(
            as_CaseStatus,
            id_="https://example.org/cases/case_em_valid/statuses/s_asserted",
            context=case.id_,
            em=EmDimension(state=EM.PROPOSED),
        )
        dl.create(asserted_status)

        activity = add_status_to_case_activity(
            asserted_status,
            case=case,
            actor=_CASE_MANAGER_ID,
            to=["https://test.example/api/v2/actors/test-actor"],
            at=authored_at(),
        )
        event = make_payload(activity, at=dl)

        result = run_in_act(
            AddCaseStatusToCaseReceivedUseCase(
                dl, event, wire_render_port=As2WireRenderAdapter()
            )
        )

        updated_case = dl.read(case.id_)
        assert updated_case is not None
        updated_case = cast(as_VulnerabilityCase, updated_case)
        status_ids = [getattr(s, "id_", s) for s in updated_case.case_statuses]
        assert asserted_status.id_ not in status_ids
        assert result.disposition == HandlerDisposition.REFUSED
        # Refused for its EM claim, not for its sender (RSH-04-005).
        assert "HP-01-006" not in (result.reason or ""), result.reason
        assert updated_case.em_state == EM.NONE
        assert updated_case.current_status.em.state == EM.NONE

    def test_add_participant_status_to_participant_appends_status(
        self, monkeypatch: pytest.MonkeyPatch, make_payload: Callable[..., Any]
    ) -> None:
        """add_participant_status_to_participant appends status to participant."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://example.org/users/vendor",
        )
        # RSH-08-003/#3814: the append is now CASE_MANAGER-gated.  The subject
        # participant is the store's own actor, so holding CASE_MANAGER lets
        # the gated write run while leaving it a non-owner (so the adoption
        # call-out still withholds, keeping the SKIPPED assertion below).
        participant = make(
            as_CaseParticipant,
            id_="https://example.org/cases/case_ps2/participants/p2",
            context="https://example.org/cases/case_ps2",
            attributed_to="https://example.org/users/vendor",
            case_roles=[CVDRole.CASE_MANAGER],
        )
        pstatus = make(
            as_ParticipantStatus,
            id_="https://example.org/cases/case_ps2/participants/p2/statuses/s2",
            context="https://example.org/cases/case_ps2",
        )
        case_ps2 = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_ps2",
            name="PS Case 2",
            # Genesis anchor for the gated commit (CLP-08-005).
            attributed_to="https://example.org/users/vendor",
        )
        # Register the vendor actor as a participant so step 1 passes
        case_ps2.case_participants.append(participant.id_)
        case_ps2.actor_participant_index[
            "https://example.org/users/vendor"
        ] = participant.id_
        dl.create(participant)
        dl.create(pstatus)
        dl.create(case_ps2)

        activity = add_status_to_participant_activity(
            pstatus,
            participant=participant,
            actor="https://example.org/users/vendor",
            context=case_ps2,
            at=authored_at(),
        )
        event = make_payload(
            activity,
            receiving_actor_id="https://example.org/users/vendor",
            at=dl,
        )

        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        # The default call-out withholds adoption of a non-owner's claim
        # (RSH-07-001).  The append lands, and a withheld adoption is not a
        # refusal of the assertion (RSH-09-008), so it is SKIPPED (#2255).
        assert result.disposition == HandlerDisposition.SKIPPED
        assert result.reason is not None
        assert "CASE_OWNER approval required" in result.reason

        participant = dl.read(participant.id_)
        assert participant is not None
        participant = cast(as_CaseParticipant, participant)
        status_ids = [
            getattr(s, "id_", s) for s in participant.participant_statuses
        ]
        assert pstatus.id_ in status_ids

    def _across_cases(
        self, status_case: str
    ) -> tuple[
        SqliteDataLayer,
        as_Add,
        CaseParticipant,
        str,
        VulnerabilityCase,
        VulnerabilityCase,
        int,
    ]:
        """An Add from a participant of cases A and B, its target A's
        participant and its activity ``context`` case B; the status names
        case *status_case* (``"a"`` or ``"b"``).

        The sender is a participant of both cases, so the sender guard would
        pass on either.
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        sender = "https://example.org/users/vendor"
        case_a = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_ps4a",
            name="Case A",
            attributed_to=dl.actor_id,
        )
        case_b = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_ps4b",
            name="Case B",
            attributed_to=dl.actor_id,
        )
        for case in (case_a, case_b):
            seed_store_owner_as_case_manager(dl, case)
        target = seed_case_participant(dl, case_a, sender)
        seed_case_participant(dl, case_b, sender)
        dl.create(case_a)
        dl.create(case_b)
        status_ctx = case_b.id_ if status_case == "b" else case_a.id_
        status_id = f"{status_ctx}/participants/vendor/statuses/s1"
        entries_before = len(dl.list_objects("CaseLedgerEntry"))

        activity = add_status_to_participant_activity(
            make(as_ParticipantStatus, id_=status_id, context=status_ctx),
            participant=as_CaseParticipant.model_validate(
                with_times(
                    as_CaseParticipant,
                    target.model_dump(by_alias=True, mode="json"),
                )
            ),
            actor=sender,
            to=[dl.actor_id],
            context=case_b.id_,
            at=authored_at(),
        )
        return dl, activity, target, status_id, case_a, case_b, entries_before

    def _deliver_across_cases(
        self, status_case: str
    ) -> tuple[
        HandlerResult,
        SqliteDataLayer,
        CaseParticipant,
        str,
        VulnerabilityCase,
        VulnerabilityCase,
        int,
    ]:
        """:meth:`_across_cases`'s Add, run through the inbox ingress."""
        dl, activity, target, status_id, case_a, case_b, entries_before = (
            self._across_cases(status_case)
        )
        ingress = FastAPIIngressAdapter(dl)
        parsed = ingress.parse(delivered_body(activity, at=dl))
        assert parsed is not None
        event = received_event(ingress.rehydrate(parsed), at=dl).model_copy(
            update={"receiving_actor_id": dl.actor_id}
        )
        assert isinstance(
            event, AddParticipantStatusToParticipantReceivedEvent
        )

        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        return result, dl, target, status_id, case_a, case_b, entries_before

    def _assert_nothing_kept(
        self,
        dl: SqliteDataLayer,
        target: CaseParticipant,
        status_id: str,
        entries_before: int,
    ) -> None:
        assert len(dl.list_objects("CaseLedgerEntry")) == entries_before
        stored = cast(as_CaseParticipant, dl.read(target.id_))
        assert status_id not in [
            getattr(s, "id_", s) for s in stored.participant_statuses
        ]

    @pytest.mark.spec("IO-03-004")
    @pytest.mark.spec("HP-08-008")
    @pytest.mark.spec("HP-08-013")
    def test_add_participant_status_through_ingress_naming_another_case_is_refused(
        self,
    ) -> None:
        """A status naming case B whose target participant is case A's is
        refused at the target door on the inbox path: the tree is built on
        the case the status names, and the target is not recorded in it
        (HP-08-013), so neither case gains an entry and A's participant gains no status
        (#4961, #6412)."""
        result, dl, target, status_id, case_a, case_b, before = (
            self._deliver_across_cases("b")
        )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason == (
            f"AddParticipantStatusBT: target participant '{target.id_}'"
            f" belongs to case '{case_a.id_}', not case '{case_b.id_}'"
            " — REFUSED (HP-08-013)"
        )
        self._assert_nothing_kept(dl, target, status_id, before)

    @pytest.mark.spec("HP-08-015")
    def test_add_participant_status_whose_activity_names_another_case_is_refused(
        self,
    ) -> None:
        """A status and target of case A, in an activity whose ``context``
        names case B, does not parse, with both cases in the reason: the
        sender said two things about which case the act is for, so the inbox
        ingress drops it and nothing is kept (HP-08-015)."""
        dl, activity, target, status_id, case_a, case_b, before = (
            self._across_cases("a")
        )
        body = delivered_body(activity, at=dl)

        assert FastAPIIngressAdapter(dl).parse(body) is None
        with pytest.raises(VultronParseValidationError) as exc:
            parse_activity(body)
        assert (
            f"context names case '{case_b.id_}'; object.context names case"
            f" '{case_a.id_}'"
        ) in str(exc.value)
        self._assert_nothing_kept(dl, target, status_id, before)

    @pytest.mark.spec("HP-08-008")
    def test_add_participant_status_to_an_unheld_participant_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A target participant the receiver does not hold leaves no case to
        act on, whatever case the status and the activity name, so the Add
        is refused with no entry (#4961)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        sender = "https://example.org/users/vendor"
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_ps5",
            name="Case",
            attributed_to=dl.actor_id,
        )
        seed_store_owner_as_case_manager(dl, case)
        seed_case_participant(dl, case, sender)
        dl.create(case)
        unheld = make(
            as_CaseParticipant,
            id_=f"{case.id_}/participants/unheld",
            context=case.id_,
            attributed_to=sender,
        )
        entries_before = len(dl.list_objects("CaseLedgerEntry"))

        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                make_payload(
                    add_status_to_participant_activity(
                        make(
                            as_ParticipantStatus,
                            id_=f"{unheld.id_}/statuses/s1",
                            context=case.id_,
                        ),
                        participant=unheld,
                        actor=sender,
                        to=[dl.actor_id],
                        context=case.id_,
                        at=authored_at(),
                    ),
                    receiving_actor_id=dl.actor_id,
                    at=dl,
                ),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason is not None
        # The tree is scoped to the case the status names, and the target
        # door finds no record of the target, so it refuses for the missing
        # record before the sender guard (HP-08-014).
        assert (
            f"holds no record of target participant '{unheld.id_}'"
            in result.reason
        )
        assert "REFUSED (HP-08-014)" in result.reason
        assert len(dl.list_objects("CaseLedgerEntry")) == entries_before
        assert dl.read(unheld.id_) is None

    @pytest.mark.spec("HP-08-013")
    @pytest.mark.spec("HP-08-007")
    def test_add_participant_status_carried_by_reference_is_refused_before_the_commit(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The tree is built on the Add's ``context`` (ADR-0204), but a status
        carried by reference that the receiver does not hold names no case,
        so the carried-object guard refuses it before anything is committed:
        the status does not say it is the target's case (HP-08-007,
        HP-08-013)."""
        from unittest.mock import PropertyMock, patch

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        sender = "https://example.org/users/vendor"
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_ps_by_ref",
            name="Case",
            attributed_to=dl.actor_id,
        )
        seed_store_owner_as_case_manager(dl, case)
        participant = seed_case_participant(dl, case, sender)
        dl.create(case)
        status_id = f"{participant.id_}/statuses/by-ref"
        event = make_payload(
            add_status_to_participant_activity(
                make(as_ParticipantStatus, id_=status_id, context=case.id_),
                participant=make(
                    as_CaseParticipant,
                    id_=participant.id_,
                    context=case.id_,
                    attributed_to=sender,
                ),
                actor=sender,
                to=[dl.actor_id],
                context=case.id_,
                at=authored_at(),
            ),
            receiving_actor_id=dl.actor_id,
            at=dl,
        )
        entries_before = len(dl.list_objects("CaseLedgerEntry"))

        # By reference, the receiver has the status's id but no carried
        # object, so no ``context`` to read.
        with patch.object(
            type(event),
            "status",
            new_callable=PropertyMock,
            return_value=None,
        ):
            result = run_in_act(
                AddParticipantStatusToParticipantReceivedUseCase(
                    dl,
                    event,
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                )
            )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "names no case" in result.reason, result.reason
        assert "HP-08-007" in result.reason, result.reason
        assert len(dl.list_objects("CaseLedgerEntry")) == entries_before
        stored = cast(as_CaseParticipant, dl.read(participant.id_))
        assert status_id not in [
            getattr(s, "id_", s) for s in stored.participant_statuses
        ]

    @pytest.mark.spec("HP-01-003")
    @pytest.mark.spec("CLP-10-018")
    def test_add_participant_status_missing_its_status_id_is_refused_in_the_tree(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """An Add whose status has no id gets the incomplete-activity tree:
        its guard refuses it after the doors and intake, and nothing is
        committed (CLP-10-018)."""
        from unittest.mock import PropertyMock, patch

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        sender = "https://example.org/users/vendor"
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_ps_missing",
            name="Case",
            attributed_to=dl.actor_id,
        )
        seed_store_owner_as_case_manager(dl, case)
        participant = seed_case_participant(dl, case, sender)
        dl.create(case)
        event = make_payload(
            add_status_to_participant_activity(
                make(
                    as_ParticipantStatus,
                    id_=f"{case.id_}/statuses/s1",
                    context=case.id_,
                ),
                participant=make(
                    as_CaseParticipant,
                    id_=participant.id_,
                    context=case.id_,
                    attributed_to=sender,
                ),
                actor=sender,
                to=[dl.actor_id],
                context=case.id_,
                at=authored_at(),
            ),
            receiving_actor_id=dl.actor_id,
            at=dl,
        )
        entries_before = len(dl.list_objects("CaseLedgerEntry"))

        with patch.object(
            type(event),
            "status_id",
            new_callable=PropertyMock,
            return_value=None,
        ):
            result = run_in_act(
                AddParticipantStatusToParticipantReceivedUseCase(
                    dl,
                    event,
                    wire_render_port=As2WireRenderAdapter(),
                    sync_port=SyncActivityAdapter(dl),
                )
            )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason == (
            "Add(ParticipantStatus) is missing its status id or a"
            " participant status history target (ADR-0204)"
        )
        assert len(dl.list_objects("CaseLedgerEntry")) == entries_before

    @pytest.mark.spec("VAM-08-004")
    def test_add_participant_status_to_the_record_itself_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """ADR-0204: the pre-history form, a status added to the participant
        record rather than to its status history, names no participant
        history, so the incomplete-activity tree refuses it even when it
        names its case in ``context``; nothing is committed or appended."""
        from vultron.wire.as2.vocab.base.objects.activities.transitive import (
            as_Add,
        )

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        sender = "https://example.org/users/vendor"
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_ps_record_target",
            name="Case",
            attributed_to=dl.actor_id,
        )
        seed_store_owner_as_case_manager(dl, case)
        participant = seed_case_participant(dl, case, sender)
        dl.create(case)
        status_id = f"{participant.id_}/statuses/old-form"
        built = add_status_to_participant_activity(
            make(as_ParticipantStatus, id_=status_id, context=case.id_),
            participant=participant.id_,
            actor=sender,
            to=[dl.actor_id],
            at=authored_at(),
        )
        old_form = as_Add.model_validate(
            built.model_dump(by_alias=True) | {"target": participant.id_}
        )
        event = make_payload(old_form, receiving_actor_id=dl.actor_id, at=dl)
        assert event.participant_id is None
        entries_before = len(dl.list_objects("CaseLedgerEntry"))

        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason == (
            "Add(ParticipantStatus) is missing its status id or a"
            " participant status history target (ADR-0204)"
        )
        assert len(dl.list_objects("CaseLedgerEntry")) == entries_before
        stored = cast(as_CaseParticipant, dl.read(participant.id_))
        assert status_id not in [
            getattr(s, "id_", s) for s in stored.participant_statuses
        ]

    @pytest.mark.spec("HP-08-008")
    def test_add_participant_status_to_a_record_naming_no_case_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A held participant record whose ``context`` names no case leaves
        no case to act on, whatever case the status and the activity name,
        so the Add is refused with no entry and no appended status
        (#4961)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        sender = "https://example.org/users/vendor"
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_ps6",
            name="Case",
            attributed_to=dl.actor_id,
        )
        seed_store_owner_as_case_manager(dl, case)
        target = seed_case_participant(dl, case, sender)
        dl.create(case)
        target.context = None
        dl.save(target)
        status_id = f"{target.id_}/statuses/s1"
        entries_before = len(dl.list_objects("CaseLedgerEntry"))

        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                make_payload(
                    add_status_to_participant_activity(
                        make(
                            as_ParticipantStatus,
                            id_=status_id,
                            context=case.id_,
                        ),
                        participant=as_CaseParticipant.model_validate(
                            with_times(
                                as_CaseParticipant,
                                target.model_dump(by_alias=True, mode="json"),
                            )
                        ),
                        actor=sender,
                        to=[dl.actor_id],
                        context=case.id_,
                        at=authored_at(),
                    ),
                    receiving_actor_id=dl.actor_id,
                    at=dl,
                ),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason is not None
        # The tree is scoped to the case the status names, and its HP-08-014
        # door refuses the record that names no case, ahead of the sender
        # guard.
        assert (
            f"target participant '{target.id_}' names no case" in result.reason
        )
        assert "REFUSED (HP-08-014)" in result.reason
        assert len(dl.list_objects("CaseLedgerEntry")) == entries_before
        stored = cast(as_CaseParticipant, dl.read(target.id_))
        assert status_id not in [
            getattr(s, "id_", s) for s in stored.participant_statuses
        ]

    def test_add_participant_status_uses_store_owner_when_no_receiving_actor(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """When receiving_actor_id is absent the store owner processes the status.

        Absent-stamp path (CLP-10-005): resolve_receiving_actor_id falls back to
        dl.actor_id (vendor), so the status is appended rather than dropped.
        """

        vendor_id = "https://example.org/users/vendor-nostamp"
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=vendor_id)

        # RSH-08-003/#3814: the append is CASE_MANAGER-gated; the store owner
        # (also the subject) holds the role so the gated write runs.
        participant = make(
            as_CaseParticipant,
            id_="https://example.org/cases/case_ps_nostamp/participants/p",
            context="https://example.org/cases/case_ps_nostamp",
            attributed_to=vendor_id,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        pstatus = make(
            as_ParticipantStatus,
            id_=(
                "https://example.org/cases/case_ps_nostamp"
                "/participants/p/statuses/s"
            ),
            context="https://example.org/cases/case_ps_nostamp",
        )
        case = make(
            as_VulnerabilityCase,
            id_="https://example.org/cases/case_ps_nostamp",
            name="PS No-Stamp Test",
            # Genesis anchor for the gated commit (CLP-08-005).
            attributed_to=vendor_id,
        )
        case.case_participants.append(participant.id_)
        case.actor_participant_index[vendor_id] = participant.id_
        dl.create(participant)
        dl.create(pstatus)
        dl.create(case)

        activity = add_status_to_participant_activity(
            pstatus,
            participant=participant,
            actor=vendor_id,
            to=[vendor_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=None, at=dl)

        run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        refreshed = dl.read(participant.id_)
        assert refreshed is not None
        refreshed = cast(as_CaseParticipant, refreshed)
        status_ids = [
            getattr(s, "id_", s) for s in refreshed.participant_statuses
        ]
        assert pstatus.id_ in status_ids, (
            "Status must be appended even when receiving_actor_id is absent"
            " (store-owner fallback, CLP-10-005)"
        )

    @pytest.mark.spec("CLP-10-018")
    def test_add_case_status_to_case_rejects_empty_status_id(self) -> None:
        """An empty status id gets the incomplete-activity tree: the refusal
        is the tree's guard, after the doors and intake, not a pre-check in
        ``execute()`` (CLP-10-005, CLP-10-018)."""
        event = AddCaseStatusToCaseReceivedEvent(
            ledger_position=TEST_SENDER_POSITION,
            activity_id="https://example.org/activities/a1",
            actor_id="https://example.org/actors/vendor",
        )
        tree = add_case_status_tree(
            event,
            sender_rule=AddCaseStatusToCaseReceivedUseCase.sender_entitlement,
        )
        guard = find_node(tree, ActivityIncompleteNode)
        assert guard is not None
        assert guard.reason == (
            "Add(CaseStatus) is missing its status id or case id"
        )

    @pytest.mark.spec("CLP-10-018")
    def test_add_participant_status_to_participant_rejects_empty_status_id(
        self,
    ) -> None:
        """As above, for ``Add(ParticipantStatus)`` with no participant."""
        event = AddParticipantStatusToParticipantReceivedEvent(
            ledger_position=TEST_SENDER_POSITION,
            activity_id="https://example.org/activities/a2",
            actor_id="https://example.org/actors/vendor",
        )
        tree = add_participant_status_tree(
            request=event,
            sender_rule=(
                AddParticipantStatusToParticipantReceivedUseCase.sender_entitlement
            ),
        )
        guard = find_node(tree, ActivityIncompleteNode)
        assert guard is not None
        assert guard.reason == (
            "Add(ParticipantStatus) is missing its status id or a"
            " participant status history target (ADR-0204)"
        )


# ---------------------------------------------------------------------------
# CaseLedgerEntry cascade tests (PCR-08-003, PCR-08-004) — AC-2
# ---------------------------------------------------------------------------


class TestParticipantStatusLogEntryCascade:
    """CaseLedgerEntry cascade for AddParticipantStatusToParticipantReceivedUseCase."""

    def _make_dl(
        self, case_id: str, actor_id: str, store_owner: str | None = None
    ) -> tuple:
        from vultron.enums.roles import CVDRole

        # These tests run the received-side tree as the CaseActor (it is the
        # receiving_actor_id they pass), so this is the CaseActor's own store,
        # unless *store_owner* names the participant whose replica it is.
        case_actor_id = f"{case_id}/actor"
        dl = SqliteDataLayer(
            "sqlite:///:memory:", actor_id=store_owner or case_actor_id
        )
        case_actor = make(
            VultronService,
            id_=case_actor_id,
            name=f"CaseActor for {case_id}",
            attributed_to=actor_id,
            context=case_id,
        )
        dl.create(case_actor)

        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        case = make(
            as_VulnerabilityCase,
            id_=case_id,
            name="Status Cascade Case",
            attributed_to=actor_id,
        )
        case_manager_participant_id = f"{case_id}/participants/case-actor-p"
        case.case_participants.append(case_manager_participant_id)
        case.actor_participant_index[case_actor_id] = (
            case_manager_participant_id
        )
        case.case_participants.append(f"{case_id}/participants/p1")
        case.actor_participant_index[actor_id] = f"{case_id}/participants/p1"
        # Add Case Manager participant so FindCaseManagerNode can succeed.
        cm_participant_id = f"{case_id}/participants/cm"
        case.case_participants.append(cm_participant_id)
        case.actor_participant_index[case_actor_id] = cm_participant_id
        dl.create(case)

        case_manager_participant = make(
            as_CaseParticipant,
            id_=case_manager_participant_id,
            context=case_id,
            attributed_to=case_actor_id,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        dl.create(case_manager_participant)

        participant = make(
            as_CaseParticipant,
            id_=f"{case_id}/participants/p1",
            context=case_id,
            attributed_to=actor_id,
        )
        dl.create(participant)

        cm_participant = make(
            as_CaseParticipant,
            id_=cm_participant_id,
            context=case_id,
            attributed_to=case_actor_id,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        dl.create(cm_participant)

        pstatus = make(
            as_ParticipantStatus,
            id_=f"{case_id}/participants/p1/statuses/s1",
            context=case_id,
        )
        dl.create(pstatus)

        return dl, case_actor_id, participant, pstatus

    def test_cascade_commits_log_entry_on_success(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Cascade commits a CaseLedgerEntry when BT succeeds (AC-2)."""
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        actor_id = "https://example.org/users/vendor"
        case_id = "https://example.org/cases/st_le1"
        dl, case_actor_id, participant, pstatus = self._make_dl(
            case_id, actor_id
        )
        case = cast(as_VulnerabilityCase, dl.read(case_id))
        assert case is not None

        activity = add_status_to_participant_activity(
            pstatus,
            participant=participant,
            actor=actor_id,
            to=[case_actor_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=case_actor_id, at=dl)
        sync_port = SyncActivityAdapter(dl)
        run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                sync_port=sync_port,
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        entries = [
            obj
            for obj in dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry)
            and cast(CaseLedgerEntry, obj).context == case_id
        ]
        assert len(entries) == 1
        assert cast(CaseLedgerEntry, entries[0]).semantic_type == (
            "add_participant_status_to_participant"
        )

    @pytest.mark.spec("SYNC-02-003")
    @pytest.mark.spec("BT-14-001")
    def test_status_without_sync_port_raises_as_wiring_fault(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A missing sync_port fails the commit instead of skipping fan-out.

        ``RequireSyncPortNode`` raises ``VultronWiringError`` before the entry
        is minted (#4113).  ``CommitCaseLedgerEntryNode`` carries the nested
        bridge's ``internal_error`` across the hop, so the handler raises
        ``VultronBTInternalError`` rather than reporting the sender as refused
        (ADR-0095).  The status is not attached and nothing is announced.
        """
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        actor_id = "https://example.org/users/vendor"
        case_id = "https://example.org/cases/st_le2"
        dl, case_actor_id, participant, pstatus = self._make_dl(
            case_id, actor_id
        )
        case = cast(as_VulnerabilityCase, dl.read(case_id))
        assert case is not None

        activity = add_status_to_participant_activity(
            pstatus,
            participant=participant,
            actor=actor_id,
            to=[case_actor_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=case_actor_id, at=dl)
        with pytest.raises(VultronBTInternalError, match="sync_port"):
            run_in_act(
                AddParticipantStatusToParticipantReceivedUseCase(
                    dl,
                    event,
                    sync_port=None,
                    wire_render_port=As2WireRenderAdapter(),
                )
            )

        stored = dl.read(participant.id_)
        assert stored is not None
        assert pstatus.id_ not in [
            getattr(st, "id_", st) for st in stored.participant_statuses
        ]

        # The port guard refuses before the mint, so no entry is written
        # that no replica would ever receive.
        entries = [
            obj
            for obj in dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry)
            and cast(CaseLedgerEntry, obj).context == case_id
        ]
        assert entries == []

        # Nothing is announced to participants.
        assert dl.outbox_list() == []

    @pytest.mark.spec("CM-04-011")
    def test_terminal_closed_update_does_not_commit_log_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """CLOSED->CLOSED rewrites are a terminal no-op: no status record,
        ledger entry or broadcast (CM-04-011)."""
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        actor_id = "https://example.org/users/vendor"
        case_id = "https://example.org/cases/st_le3"
        dl, case_actor_id, participant, _ = self._make_dl(case_id, actor_id)
        case = cast(as_VulnerabilityCase, dl.read(case_id))
        assert case is not None

        closed_status = make(
            as_ParticipantStatus,
            id_=f"{case_id}/participants/p1/statuses/closed-existing",
            context=case_id,
            rm=RmDimension(state=RM.CLOSED),
        )
        participant.participant_statuses.append(closed_status)
        dl.save(participant)
        dl.create(closed_status)

        duplicate_closed_status = make(
            as_ParticipantStatus,
            id_=f"{case_id}/participants/p1/statuses/closed-duplicate",
            context=case_id,
            rm=RmDimension(state=RM.CLOSED),
        )
        dl.create(duplicate_closed_status)

        activity = add_status_to_participant_activity(
            duplicate_closed_status,
            participant=participant,
            actor=actor_id,
            to=[case_actor_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=case_actor_id, at=dl)
        sync_port = SyncActivityAdapter(dl)

        before_count = len(participant.participant_statuses)
        outbox_before = list(dl.outbox_list())
        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                sync_port=sync_port,
                wire_render_port=As2WireRenderAdapter(),
            )
        )
        assert result.disposition == HandlerDisposition.REFUSED

        entries = [
            obj
            for obj in dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry)
            and cast(CaseLedgerEntry, obj).context == case_id
        ]
        assert entries == []

        updated_participant = dl.read(participant.id_)
        assert updated_participant is not None
        assert len(updated_participant.participant_statuses) == before_count
        assert list(dl.outbox_list()) == outbox_before

    @pytest.mark.spec("CM-23-018")
    def test_status_update_from_a_closed_sender_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A sender at RM CLOSED has left: its update is refused at the guard.

        The same update commits an entry from an open sender
        (``test_cascade_commits_log_entry_on_success``); the reason pins the
        refusal on the sender check, not on a transition guard.
        """
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        actor_id = "https://example.org/users/vendor"
        case_id = "https://example.org/cases/st_closed_sender"
        dl, case_actor_id, participant, pstatus = self._make_dl(
            case_id, actor_id
        )
        case = cast(as_VulnerabilityCase, dl.read(case_id))
        assert case is not None
        closed_status = make(
            as_ParticipantStatus,
            id_=f"{case_id}/participants/p1/statuses/closed",
            context=case_id,
            rm=RmDimension(state=RM.CLOSED),
        )
        participant.participant_statuses.append(closed_status)
        dl.save(participant)
        dl.create(closed_status)

        activity = add_status_to_participant_activity(
            pstatus,
            participant=participant,
            actor=actor_id,
            to=[case_actor_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=case_actor_id, at=dl)
        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        # The closed sender holds none of the rule's standings: the AUTHOR
        # check refuses it for its recorded closure (CM-23-018), and the
        # any-of guard's reason names every standing (HP-01-006, BT-13-001).
        assert "HP-01-006" in (result.reason or "")
        assert list(dl.list_objects("CaseLedgerEntry")) == []
        assert dl.outbox_list() == []
        stored = dl.read(participant.id_)
        assert stored is not None
        assert pstatus.id_ not in [
            getattr(st, "id_", st) for st in stored.participant_statuses
        ]

    def test_duplicate_assertion_reuses_existing_log_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Two equivalent assertions append only one canonical log entry."""
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        actor_id = "https://example.org/users/vendor"
        case_id = "https://example.org/cases/st_le4"
        dl, case_actor_id, participant, pstatus = self._make_dl(
            case_id, actor_id
        )
        case = cast(as_VulnerabilityCase, dl.read(case_id))
        assert case is not None

        activity = add_status_to_participant_activity(
            pstatus,
            participant=participant,
            actor=actor_id,
            to=[case_actor_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=case_actor_id, at=dl)
        sync_port = SyncActivityAdapter(dl)
        uc = AddParticipantStatusToParticipantReceivedUseCase(
            dl,
            event,
            sync_port=sync_port,
            wire_render_port=As2WireRenderAdapter(),
        )

        run_in_act(uc)
        run_in_act(uc)

        entries = [
            obj
            for obj in dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry)
            and cast(CaseLedgerEntry, obj).context == case_id
        ]
        assert len(entries) == 1

    @pytest.mark.spec("HP-01-005")
    def test_non_case_actor_receiver_refuses_and_commits_nothing(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A participant that is not the CASE_MANAGER refuses the status.

        The adjudication, the commit and every effect sit behind the
        CASE_MANAGER gate, so a copy at a participant does nothing; the
        handler reports it as a refusal, never as applied (HP-01-005).
        """
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        actor_id = "https://example.org/users/vendor"
        non_case_actor_id = "https://example.org/users/finder"
        case_id = "https://example.org/cases/st_le5"
        dl, case_actor_id, participant, pstatus = self._make_dl(
            case_id, actor_id, store_owner=non_case_actor_id
        )
        case = cast(as_VulnerabilityCase, dl.read(case_id))
        assert case is not None

        peer = make(
            as_CaseParticipant,
            id_=f"{case_id}/participants/p2",
            context=case_id,
            attributed_to=non_case_actor_id,
        )
        dl.create(peer)
        case.case_participants.append(peer.id_)
        case.actor_participant_index[non_case_actor_id] = peer.id_
        dl.save(case)

        activity = add_status_to_participant_activity(
            pstatus,
            participant=participant,
            actor=case_actor_id,
            to=[non_case_actor_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(
            activity, receiving_actor_id=non_case_actor_id, at=dl
        )
        outbox_before = dl.outbox_list()
        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "not the CASE_MANAGER" in result.reason
        assert dl.outbox_list() == outbox_before
        entries = [
            obj
            for obj in dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry)
            and cast(CaseLedgerEntry, obj).context == case_id
        ]
        assert entries == []

    def test_commit_path_preserves_snapshot_actor_and_fanout_payload_identity(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Stored snapshot keeps asserter actor and announce payload is identical."""
        from unittest.mock import MagicMock

        from vultron.wire.as2.enums import as_TransitiveActivityType
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        reporter_actor_id = "https://example.org/users/vendor"
        finder_actor_id = "https://example.org/users/finder"
        case_id = "https://example.org/cases/st_le6"
        dl, case_actor_id, participant, pstatus = self._make_dl(
            case_id, reporter_actor_id
        )
        case = cast(as_VulnerabilityCase, dl.read(case_id))
        assert case is not None

        finder_participant = make(
            as_CaseParticipant,
            id_=f"{case_id}/participants/finder",
            context=case_id,
            attributed_to=finder_actor_id,
        )
        dl.create(finder_participant)
        case.case_participants.append(finder_participant.id_)
        case.actor_participant_index[finder_actor_id] = finder_participant.id_
        dl.save(case)

        activity = add_status_to_participant_activity(
            pstatus,
            participant=participant,
            actor=reporter_actor_id,
            to=[case_actor_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=case_actor_id, at=dl)
        # Supply a trigger_activity mock so AutoCloseBranchNode can emit
        # close_case if all participants close (BT step 5).
        mock_trigger = MagicMock()
        mock_trigger.add_participant_status_to_participant.return_value = (
            "urn:uuid:broadcast-1"
        )
        run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                trigger_activity=mock_trigger,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        entries = [
            cast(CaseLedgerEntry, obj)
            for obj in dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry)
            and cast(CaseLedgerEntry, obj).context == case_id
        ]
        assert len(entries) == 1
        assert entries[0].payload_snapshot.get("actor") == reporter_actor_id

        announce_ids = []
        announce_payloads = []
        announce_actors = []
        for activity_id in dl.outbox_list():
            queued = dl.read(activity_id)
            if (
                queued is None
                or getattr(queued, "type_", None)
                != as_TransitiveActivityType.ADD
            ):
                continue
            queued_object = getattr(queued, "object_", None)
            if (
                queued_object is None
                or getattr(queued_object, "type_", None) != "CaseLedgerEntry"
            ):
                continue
            announce_ids.append(activity_id)
            announce_actors.append(getattr(queued, "actor", None))
            announce_payloads.append(
                json.dumps(
                    queued_object.model_dump(
                        mode="json",
                        by_alias=True,
                        exclude_none=True,
                        serialize_as_any=True,
                    ),
                    sort_keys=True,
                    separators=(",", ":"),
                )
            )

        assert len(announce_ids) == 2
        assert all(actor == case_actor_id for actor in announce_actors)
        assert len(set(announce_payloads)) == 1

    def test_absent_stamp_falls_back_to_store_owner(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Absent receiving_actor_id falls back to dl.actor_id (case_actor_id) and commits.

        Per resolve_receiving_actor_id (CLP-10-005): when receiving_actor_id is
        None the store owner is used.  The store owner holds CASE_MANAGER role,
        so the guarded commit fires and an add_participant_status_to_participant
        ledger entry is written.
        """
        from vultron.wire.as2.vocab.objects.vulnerability_case import (
            as_VulnerabilityCase,
        )

        actor_id = "https://example.org/users/vendor"
        case_id = "https://example.org/cases/st_le_abs"
        dl, _case_actor_id, participant, pstatus = self._make_dl(
            case_id, actor_id
        )
        case = cast(as_VulnerabilityCase, dl.read(case_id))
        assert case is not None

        activity = add_status_to_participant_activity(
            pstatus,
            participant=participant,
            actor=actor_id,
            to=[_case_actor_id],
            context=case,
            at=authored_at(),
        )
        event = make_payload(activity, receiving_actor_id=None, at=dl)
        sync_port = SyncActivityAdapter(dl)
        run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                sync_port=sync_port,
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        entries = [
            obj
            for obj in dl.list_objects("CaseLedgerEntry")
            if isinstance(obj, CaseLedgerEntry)
            and cast(CaseLedgerEntry, obj).context == case_id
        ]
        assert len(entries) == 1, (
            "Absent receiving_actor_id must fall back to dl.actor_id (store owner)"
            " and commit an add_participant_status_to_participant ledger entry"
        )
        assert cast(CaseLedgerEntry, entries[0]).semantic_type == (
            "add_participant_status_to_participant"
        )


@pytest.mark.spec("RSH-04-005")
def test_add_case_status_admits_only_the_case_manager_at_a_participant() -> (
    None
):
    rule = AddCaseStatusToCaseReceivedUseCase.sender_entitlement

    assert isinstance(rule, SenderRule)
    assert rule.side(AddresseeSide.PARTICIPANT) == frozenset(
        {SenderEntitlementKind.CASE_MANAGER}
    )
    assert rule.side(AddresseeSide.CASE_MANAGER) == frozenset()
    assert rule.side(AddresseeSide.OUTSIDE_CASE) == frozenset()


#: The actors of the status-subject tests below (RSH-08-007, #4987).
_SUBJ_CASE_ID = "https://example.org/cases/case_subject"
_SUBJ_VENDOR = "https://example.org/users/subject-vendor"
_SUBJ_DEPLOYER = "https://example.org/users/subject-deployer"
_SUBJ_REPORTER = "https://example.org/users/subject-reporter"
_SUBJ_OWNER = "https://example.org/users/subject-owner"


class TestParticipantStatusSubjectIsTheSender:
    """Only a participant asserts its own status, save the on-behalf v→V and
    d→D a CASE_MANAGER or Case Owner may assert (RSH-08-014, PRM-06-003/004).

    Each test drives the Add through the inbox ingress at the CASE_MANAGER,
    which is the store's own actor.
    """

    @staticmethod
    def _case_manager_store() -> tuple[SqliteDataLayer, dict[str, str]]:
        """A CASE_MANAGER store holding a vendor, a deployer, a reporter and
        a Case Owner, each with a first status; returns the store and the
        participant id of each actor."""
        from vultron.core.models.dimensions import DDimension, VfDimension
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_d, CS_vf

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/case-manager",
        )
        case = make(
            as_VulnerabilityCase,
            id_=_SUBJ_CASE_ID,
            name="Subject",
            attributed_to=dl.actor_id,
        )
        seed_store_owner_as_case_manager(dl, case)
        seeded: dict[str, str] = {}
        vf_unaware = VfDimension(state=CS_vf.vf)
        d_undeployed = DDimension(state=CS_d.d)
        for actor_id, roles, rm, vf, d in (
            (_SUBJ_VENDOR, [CVDRole.VENDOR], RM.RECEIVED, vf_unaware, None),
            (
                _SUBJ_DEPLOYER,
                [CVDRole.DEPLOYER],
                RM.ACCEPTED,
                None,
                d_undeployed,
            ),
            (_SUBJ_REPORTER, [CVDRole.REPORTER], RM.ACCEPTED, None, None),
            (_SUBJ_OWNER, [CVDRole.CASE_OWNER], RM.ACCEPTED, None, None),
        ):
            participant = seed_case_participant(dl, case, actor_id, roles)
            participant.participant_statuses = [
                make(
                    ParticipantStatus,
                    context=case.id_,
                    attributed_to=actor_id,
                    rm=RmDimension(state=rm),
                    cvd_role=roles,
                    vf=vf,
                    d=d,
                )
            ]
            dl.save(participant)
            seeded[actor_id] = participant.id_
        dl.create(case)
        return dl, seeded

    @staticmethod
    def _deliver(
        dl: SqliteDataLayer,
        sender: str,
        target_id: str,
        status: as_ParticipantStatus,
    ) -> HandlerResult:
        target = cast(as_CaseParticipant, dl.read(target_id))
        activity = add_status_to_participant_activity(
            status,
            participant=as_CaseParticipant.model_validate(
                with_times(
                    as_CaseParticipant,
                    target.model_dump(by_alias=True, mode="json"),
                )
            ),
            actor=sender,
            to=[cast(str, dl.actor_id)],
            context=_SUBJ_CASE_ID,
            at=authored_at(),
        )
        ingress = FastAPIIngressAdapter(dl)
        parsed = ingress.parse(delivered_body(activity, at=dl))
        assert parsed is not None
        event = received_event(ingress.rehydrate(parsed), at=dl).model_copy(
            update={"receiving_actor_id": dl.actor_id}
        )
        assert isinstance(
            event, AddParticipantStatusToParticipantReceivedEvent
        )
        return run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

    @staticmethod
    def _status(
        target_actor: str, roles: list[CVDRole], rm: RM, **dims: Any
    ) -> as_ParticipantStatus:
        return make(
            as_ParticipantStatus,
            id_=f"{_SUBJ_CASE_ID}/statuses/{target_actor.rsplit('/', 1)[-1]}"
            f"-{len(dims)}-{rm.value}-{sorted(dims)}",
            context=_SUBJ_CASE_ID,
            attributed_to=target_actor,
            rm=RmDimension(state=rm),
            cvd_role=roles,
            **dims,
        )

    @staticmethod
    def _assert_refused_untouched(
        dl: SqliteDataLayer,
        result: HandlerResult,
        target_id: str,
        status_id: str,
        entries_before: int,
    ) -> None:
        assert result.disposition == HandlerDisposition.REFUSED, result
        assert len(dl.list_objects("CaseLedgerEntry")) == entries_before
        stored = cast(as_CaseParticipant, dl.read(target_id))
        assert status_id not in [
            getattr(s, "id_", s) for s in stored.participant_statuses
        ]

    @staticmethod
    def _notices_sent(dl: SqliteDataLayer) -> list[object]:
        """The refusal notices (``Refuse``) queued in the outbox."""
        return [
            queued
            for queued in (dl.read(i) for i in dl.outbox_list())
            if getattr(queued, "type_", None)
            == as_TransitiveActivityType.REFUSE
        ]

    @classmethod
    def _assert_one_notice_to(cls, dl: SqliteDataLayer, sender: str) -> None:
        """One refusal notice went out, to the refused participant alone
        (CLP-05-001, CLP-05-006)."""
        (notice,) = cls._notices_sent(dl)
        assert [_as_id(t) for t in getattr(notice, "to", None) or []] == [
            sender
        ]

    @staticmethod
    def _assert_admitted(
        dl: SqliteDataLayer,
        result: HandlerResult,
        target_id: str,
        status_id: str,
        entries_before: int,
    ) -> None:
        assert result.disposition in (
            HandlerDisposition.APPLIED,
            HandlerDisposition.SKIPPED,
        ), result
        assert len(dl.list_objects("CaseLedgerEntry")) > entries_before
        stored = cast(as_CaseParticipant, dl.read(target_id))
        assert status_id in [
            getattr(s, "id_", s) for s in stored.participant_statuses
        ]

    @pytest.mark.spec("RSH-08-007")
    def test_a_participant_writing_onto_another_record_is_refused(
        self,
    ) -> None:
        """A reporter asserting a status on the vendor's record is refused
        before the commit: no entry, no append (#4987)."""
        from vultron.core.models.dimensions import VfDimension
        from vultron.core.states.cs import CS_vf

        dl, ids = self._case_manager_store()
        status = self._status(
            _SUBJ_VENDOR,
            [CVDRole.VENDOR],
            RM.RECEIVED,
            vf=VfDimension(state=CS_vf.Vf),
        )
        before = len(dl.list_objects("CaseLedgerEntry"))

        result = self._deliver(dl, _SUBJ_REPORTER, ids[_SUBJ_VENDOR], status)

        self._assert_refused_untouched(
            dl, result, ids[_SUBJ_VENDOR], status.id_, before
        )
        # A sender refusal: the reporter holds none of the rule's standings,
        # and as a participant of the case it is told why (HP-01-006,
        # CLP-05-006).
        assert "HP-01-006" in (result.reason or ""), result.reason
        self._assert_one_notice_to(dl, _SUBJ_REPORTER)

    @pytest.mark.spec("RSH-08-007")
    def test_a_participant_writing_an_rm_status_onto_another_record_is_refused(
        self,
    ) -> None:
        """The #4987 reproduction: a participant writes an RM status onto
        another participant's record."""
        dl, ids = self._case_manager_store()
        status = self._status(_SUBJ_DEPLOYER, [CVDRole.DEPLOYER], RM.ACCEPTED)
        before = len(dl.list_objects("CaseLedgerEntry"))

        result = self._deliver(dl, _SUBJ_VENDOR, ids[_SUBJ_DEPLOYER], status)

        self._assert_refused_untouched(
            dl, result, ids[_SUBJ_DEPLOYER], status.id_, before
        )
        assert "HP-01-006" in (result.reason or ""), result.reason
        self._assert_one_notice_to(dl, _SUBJ_VENDOR)

    @pytest.mark.spec("RSH-08-007")
    def test_a_participant_asserting_its_own_status_is_admitted(self) -> None:
        from vultron.core.models.dimensions import VfDimension
        from vultron.core.states.cs import CS_vf

        dl, ids = self._case_manager_store()
        status = self._status(
            _SUBJ_VENDOR,
            [CVDRole.VENDOR],
            RM.ACCEPTED,
            vf=VfDimension(state=CS_vf.Vf),
        )
        before = len(dl.list_objects("CaseLedgerEntry"))

        result = self._deliver(dl, _SUBJ_VENDOR, ids[_SUBJ_VENDOR], status)

        self._assert_admitted(
            dl, result, ids[_SUBJ_VENDOR], status.id_, before
        )

    @pytest.mark.spec("RSH-08-014")
    @pytest.mark.spec("PRM-06-003")
    @pytest.mark.parametrize(
        "sender", [_SUBJ_OWNER, "case-manager"], ids=["owner", "manager"]
    )
    def test_on_behalf_v_to_V_is_admitted(self, sender: str) -> None:
        from vultron.core.models.dimensions import VfDimension
        from vultron.core.states.cs import CS_vf

        dl, ids = self._case_manager_store()
        sender = cast(str, dl.actor_id) if sender == "case-manager" else sender
        status = self._status(
            _SUBJ_VENDOR,
            [CVDRole.VENDOR],
            RM.RECEIVED,
            vf=VfDimension(state=CS_vf.Vf),
        )
        before = len(dl.list_objects("CaseLedgerEntry"))

        result = self._deliver(dl, sender, ids[_SUBJ_VENDOR], status)

        self._assert_admitted(
            dl, result, ids[_SUBJ_VENDOR], status.id_, before
        )

    @pytest.mark.spec("RSH-08-014")
    @pytest.mark.spec("PRM-06-004")
    def test_on_behalf_d_to_D_is_admitted(self) -> None:
        from vultron.core.models.dimensions import DDimension
        from vultron.core.states.cs import CS_d

        dl, ids = self._case_manager_store()
        status = self._status(
            _SUBJ_DEPLOYER,
            [CVDRole.DEPLOYER],
            RM.ACCEPTED,
            d=DDimension(state=CS_d.D),
        )
        before = len(dl.list_objects("CaseLedgerEntry"))

        result = self._deliver(dl, _SUBJ_OWNER, ids[_SUBJ_DEPLOYER], status)

        self._assert_admitted(
            dl, result, ids[_SUBJ_DEPLOYER], status.id_, before
        )

    @pytest.mark.spec("RSH-08-007")
    def test_on_behalf_to_a_target_without_the_role_is_refused(self) -> None:
        """v→V on behalf of a participant that holds no VENDOR role."""
        from vultron.core.models.dimensions import VfDimension
        from vultron.core.states.cs import CS_vf

        dl, ids = self._case_manager_store()
        status = self._status(
            _SUBJ_REPORTER,
            [CVDRole.REPORTER, CVDRole.VENDOR],
            RM.ACCEPTED,
            vf=VfDimension(state=CS_vf.Vf),
        )
        before = len(dl.list_objects("CaseLedgerEntry"))

        result = self._deliver(dl, _SUBJ_OWNER, ids[_SUBJ_REPORTER], status)

        self._assert_refused_untouched(
            dl, result, ids[_SUBJ_REPORTER], status.id_, before
        )
        assert "PRM-06" in (result.reason or ""), result.reason
        # An entitled sender that asserts too much is answered (CLP-05-001).
        assert len(self._notices_sent(dl)) == 1

    @pytest.mark.spec("RSH-08-007")
    def test_on_behalf_that_also_moves_rm_is_refused(self) -> None:
        from vultron.core.models.dimensions import VfDimension
        from vultron.core.states.cs import CS_vf

        dl, ids = self._case_manager_store()
        status = self._status(
            _SUBJ_VENDOR,
            [CVDRole.VENDOR],
            RM.ACCEPTED,
            vf=VfDimension(state=CS_vf.Vf),
        )
        before = len(dl.list_objects("CaseLedgerEntry"))

        result = self._deliver(dl, _SUBJ_OWNER, ids[_SUBJ_VENDOR], status)

        self._assert_refused_untouched(
            dl, result, ids[_SUBJ_VENDOR], status.id_, before
        )
        assert "RM: asserts" in (result.reason or ""), result.reason
        assert len(self._notices_sent(dl)) == 1

    @pytest.mark.spec("RSH-08-007")
    def test_on_behalf_that_carries_a_case_status_is_refused(self) -> None:
        """An on-behalf assertion carries no P, X or A of its own."""
        from vultron.core.models.case_status import CaseStatus
        from vultron.core.models.dimensions import PxaDimension, VfDimension
        from vultron.core.states.cs import CS_pxa, CS_vf

        dl, ids = self._case_manager_store()
        status = self._status(
            _SUBJ_VENDOR,
            [CVDRole.VENDOR],
            RM.RECEIVED,
            vf=VfDimension(state=CS_vf.Vf),
            case_status=make(
                CaseStatus,
                context=_SUBJ_CASE_ID,
                pxa=PxaDimension(state=CS_pxa.Pxa),
            ),
        )
        before = len(dl.list_objects("CaseLedgerEntry"))

        result = self._deliver(dl, _SUBJ_OWNER, ids[_SUBJ_VENDOR], status)

        self._assert_refused_untouched(
            dl, result, ids[_SUBJ_VENDOR], status.id_, before
        )
        assert "PXA: carries a case status" in (result.reason or ""), (
            result.reason
        )

    @pytest.mark.spec("RSH-08-007")
    def test_on_behalf_f_to_F_is_refused(self) -> None:
        """Fix readiness is never asserted on behalf (PRM-06-005): a vendor
        already at Vf is not moved to VF by the Case Owner."""
        from vultron.core.models.dimensions import VfDimension
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_vf

        dl, ids = self._case_manager_store()
        vendor = cast(as_CaseParticipant, dl.read(ids[_SUBJ_VENDOR]))
        vendor.participant_statuses = [
            *vendor.participant_statuses,
            make(
                ParticipantStatus,
                context=_SUBJ_CASE_ID,
                attributed_to=_SUBJ_VENDOR,
                rm=RmDimension(state=RM.RECEIVED),
                cvd_role=[CVDRole.VENDOR],
                vf=VfDimension(state=CS_vf.Vf),
            ),
        ]
        dl.save(vendor)
        status = self._status(
            _SUBJ_VENDOR,
            [CVDRole.VENDOR],
            RM.RECEIVED,
            vf=VfDimension(state=CS_vf.VF),
        )
        before = len(dl.list_objects("CaseLedgerEntry"))

        result = self._deliver(dl, _SUBJ_OWNER, ids[_SUBJ_VENDOR], status)

        self._assert_refused_untouched(
            dl, result, ids[_SUBJ_VENDOR], status.id_, before
        )
        assert "PRM-06-005" in (result.reason or ""), result.reason

    @pytest.mark.spec("RSH-08-007")
    def test_on_behalf_status_by_reference_is_refused(self) -> None:
        """A status onto another's record that is not carried inline cannot
        have its target's roles checked, so it is refused, not admitted."""
        from vultron.core.behaviors.status.nodes.status_subject import (
            on_behalf_status_guard,
        )
        from vultron.core.models.dimensions import VfDimension
        from vultron.core.models.participant_status import ParticipantStatus
        from vultron.core.states.cs import CS_vf

        dl, ids = self._case_manager_store()
        stored = make(
            ParticipantStatus,
            id_=f"{_SUBJ_CASE_ID}/statuses/by-reference",
            context=_SUBJ_CASE_ID,
            attributed_to=_SUBJ_VENDOR,
            rm=RmDimension(state=RM.RECEIVED),
            cvd_role=[CVDRole.VENDOR],
            vf=VfDimension(state=CS_vf.Vf),
        )
        dl.create(stored)
        assertion = on_behalf_status_guard(
            case_id=_SUBJ_CASE_ID,
            participant_id=ids[_SUBJ_VENDOR],
            # The CASE_MANAGER asserts onto the vendor's record.
            sender_id=cast(str, dl.actor_id),
            status_id=stored.id_,
            status_obj=None,
        )
        result = BTTestScenario(actor_id=cast(str, dl.actor_id), dl=dl).run(
            assertion
        )

        assert result.status == Status.FAILURE
        assert "not carried inline" in BTBridge.get_failure_reason(assertion)

    @pytest.mark.spec("RSH-08-014")
    def test_on_behalf_guard_passes_the_senders_own_record(self) -> None:
        """The guard reads whose record the target is when it runs; on the
        sender's own record there is no on-behalf assertion to judge, so it
        succeeds whatever the status asserts (RSH-08-014)."""
        from vultron.core.behaviors.status.nodes.status_subject import (
            on_behalf_status_guard,
        )

        dl, ids = self._case_manager_store()
        assertion = on_behalf_status_guard(
            case_id=_SUBJ_CASE_ID,
            participant_id=ids[_SUBJ_VENDOR],
            sender_id=_SUBJ_VENDOR,
            status_id=f"{_SUBJ_CASE_ID}/statuses/own",
            status_obj=None,
        )
        result = BTTestScenario(actor_id=cast(str, dl.actor_id), dl=dl).run(
            assertion
        )

        assert result.status == Status.SUCCESS

    @pytest.mark.spec("RSH-08-014")
    def test_on_behalf_guard_passes_a_record_naming_no_actor(self) -> None:
        """A target record that names no actor is no other actor's record,
        so there is no on-behalf assertion to judge, and the guard passes
        rather than faulting the tree; the sender guard has already judged
        the sender (RSH-08-014)."""
        from vultron.core.behaviors.status.nodes.status_subject import (
            on_behalf_status_guard,
        )

        dl, ids = self._case_manager_store()
        record = cast(as_CaseParticipant, dl.read(ids[_SUBJ_VENDOR]))
        record.attributed_to = None
        dl.save(record)
        assertion = on_behalf_status_guard(
            case_id=_SUBJ_CASE_ID,
            participant_id=ids[_SUBJ_VENDOR],
            sender_id=cast(str, dl.actor_id),
            status_id=f"{_SUBJ_CASE_ID}/statuses/actorless",
            status_obj=None,
        )
        result = BTTestScenario(actor_id=cast(str, dl.actor_id), dl=dl).run(
            assertion
        )

        assert result.internal_error is False
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("ARCH-15-001")
    def test_on_behalf_guard_without_a_target_record_is_an_internal_error(
        self,
    ) -> None:
        """The HP-08-014 door admits only a held target, so a guard that
        finds none is a fault of the tree, never a refusal of the sender."""
        from vultron.core.behaviors.status.nodes.status_subject import (
            on_behalf_status_guard,
        )

        dl, _ids = self._case_manager_store()
        assertion = on_behalf_status_guard(
            case_id=_SUBJ_CASE_ID,
            participant_id=f"{_SUBJ_CASE_ID}/participants/missing",
            sender_id=_SUBJ_VENDOR,
            status_id=f"{_SUBJ_CASE_ID}/statuses/none",
            status_obj=None,
        )
        result = BTTestScenario(actor_id=cast(str, dl.actor_id), dl=dl).run(
            assertion
        )

        assert result.internal_error is True
