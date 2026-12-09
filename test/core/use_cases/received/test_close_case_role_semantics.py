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

"""Receiver-side role semantics tests for Leave(VulnerabilityCase).

Covers CM-23-002 (owner Leave) and CM-23-003 (non-owner Leave) across:

1. The Case Actor's direct receive path (``create_close_case_received_tree``),
   which commits ``close_case`` and then one status entry per RM step it
   writes for each closing actor (CM-23-022, CM-23-002, CM-23-033).
2. The replica path: the add-log-entry tree applies those status entries, and the
   ``close_case`` entry alone changes no RM state (CM-23-024, CM-23-023).
"""

from __future__ import annotations

import logging
from typing import Any, cast
from unittest.mock import MagicMock

import py_trees
import pytest
from _pytest.monkeypatch import MonkeyPatch
from py_trees.common import Status

from test.core.use_cases.received._archived_redelivery import (
    archived_redelivery,
)
from test.core.use_cases.received.conftest import seed_case_participant
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_dispatch, run_in_act, run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.embargo_register import (
    activate,
    propose,
    reject,
    terminate,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.ledger import fail_commits, is_consent_row_update
from test.support.objects import authored_at, make, with_times
from test.support.received import (
    TEST_SENDER_POSITION,
    received_event,
    settle_as_the_inbox,
    with_evidence,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.config.actor import ActorConfig, PostCloseReply
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.received_run import runner as received_runner
from vultron.core.behaviors.sync.add_log_entry_tree import (
    create_add_log_entry_tree,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models.activity import VultronActivity
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.embargo_consent_semantic_types import (
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.case import CloseCaseReceivedEvent
from vultron.core.models.events.note import AddNoteToCaseReceivedEvent
from vultron.core.models.events.sync import AddLogEntryReceivedEvent
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.refusal_wording import carries_refusal_group
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.predicates.case_closure import (
    entry_closes_case_manager,
    ledger_records_full_closure,
)
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
)
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.case.lifecycle import (
    CloseCaseReceivedUseCase,
)
from vultron.core.use_cases.received.sync import (
    AddLedgerEntryReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronBTInternalError
from vultron.wire.as2.factories import add_log_entry_activity
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry as WireCaseLedgerEntry,
)
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CASE_ACTOR_ID = "https://example.org/actors/case-actor-roles"
OWNER_ID = "https://example.org/actors/owner-roles"
VENDOR_ID = "https://example.org/actors/vendor-roles"
CASE_ID = "https://example.org/cases/c-role-test"

#: A second participant that is neither the owner nor a leaver.
_OTHER_ID = "https://example.org/actors/other-roles"

_ZERO_HASH = "0" * 64


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_dl(actor_id: str = CASE_ACTOR_ID) -> SqliteDataLayer:
    """The store of *actor_id*, defaulting to the CaseActor.

    ``_make_full_dl`` below is documented as "DataLayer as seen by the CaseActor",
    so the CaseActor is the right default: it holds the canonical ledger these
    tests commit to.
    """
    return SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)


def _make_full_dl(
    owner_id: str = OWNER_ID,
    extra_participant_id: str | None = VENDOR_ID,
    store_owner_id: str = CASE_ACTOR_ID,
) -> SqliteDataLayer:
    """*store_owner_id*'s replica of the case, with all participants set up.

    Participants:
    - CaseActor: CASE_MANAGER role
    - owner_id: CASE_OWNER role
    - extra_participant_id (optional): VENDOR role

    *store_owner_id* defaults to the CaseActor, which holds the canonical ledger
    the Leave-side tests commit to.  The fan-out tests override it: they simulate
    a *replica* receiving the CaseActor's broadcast, so the tree executes as that
    replica's actor and therefore reads and writes that actor's store (ADR-0073).
    Leaving it as the CaseActor's left those trees running against an empty store,
    where nothing advances — which reads as a passing test when the assertion is
    that a participant was *not* advanced.
    """
    dl = _make_dl(store_owner_id)

    ca_svc = make(VultronService, id_=CASE_ACTOR_ID, context=CASE_ID)
    dl.save(ca_svc)

    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Role Semantics Test",
        attributed_to=CASE_ACTOR_ID,
    )

    cm_participant = make(
        as_CaseParticipant,
        attributed_to=CASE_ACTOR_ID,
        context=CASE_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    dl.create(cm_participant)
    case.case_participants.append(cm_participant.id_)
    case.actor_participant_index[CASE_ACTOR_ID] = cm_participant.id_

    owner_participant = make(
        as_CaseParticipant,
        attributed_to=owner_id,
        context=CASE_ID,
        case_roles=[CVDRole.CASE_OWNER, CVDRole.REPORTER],
    )
    dl.create(owner_participant)
    case.case_participants.append(owner_participant.id_)
    case.actor_participant_index[owner_id] = owner_participant.id_

    if extra_participant_id is not None:
        vendor_participant = make(
            as_CaseParticipant,
            attributed_to=extra_participant_id,
            context=CASE_ID,
            case_roles=[CVDRole.VENDOR],
        )
        dl.create(vendor_participant)
        case.case_participants.append(vendor_participant.id_)
        case.actor_participant_index[extra_participant_id] = (
            vendor_participant.id_
        )

    dl.save(case)
    return dl


def _make_close_case_event(
    sender_actor_id: str,
    receiving_actor_id: str = CASE_ACTOR_ID,
    activity_id: str = "https://example.org/activities/leave-role-test",
) -> CloseCaseReceivedEvent:
    case_obj = make(
        as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=CASE_ID
    )
    activity = make(
        VultronActivity,
        id_=activity_id,
        type_="Leave",
        actor=sender_actor_id,
        to=[receiving_actor_id],
        object_=case_obj,
    )
    return with_evidence(
        CloseCaseReceivedEvent(
            ledger_position=TEST_SENDER_POSITION,
            semantic_type=MessageSemantics.CLOSE_CASE,
            activity_id=activity.id_,
            actor_id=sender_actor_id,
            object_=case_obj,
            activity=activity,
            receiving_actor_id=receiving_actor_id,
        )
    )


def _seed_rm(dl: SqliteDataLayer, actor_id: str, rm_state: RM) -> None:
    """Append a ParticipantStatus at *rm_state* to *actor_id*'s participant.

    Uses the core append API so the seeded rung round-trips through
    ``_participant_rm_states`` exactly as a protocol-written status would. Lets a
    test start a participant at a specific RM rung (e.g. RECEIVED/VALID) before a
    Leave, which is what CM-23-012 is about: the leaver advances regardless of
    rung, and a bystander retains whatever rung it was seeded at.
    """
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    participant_id = case.actor_participant_index[actor_id]
    participant = dl.read(participant_id)
    assert isinstance(participant, CaseParticipant)
    participant.add_participant_status(
        make(
            ParticipantStatus,
            attributed_to=actor_id,
            context=CASE_ID,
            rm=RmDimension(state=rm_state),
        )
    )
    dl.save(participant)


def _participant_id_for(dl: SqliteDataLayer, actor_id: str) -> str:
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    return case.actor_participant_index[actor_id]


def _announced(
    sync_mock: MagicMock,
) -> list[tuple[CaseLedgerEntry, list[str]]]:
    """``(entry, to)`` for each ``send_add_log_entry`` call, in order."""
    return [
        (c.kwargs["entry"], list(c.kwargs["to"]))
        for c in sync_mock.send_add_log_entry.call_args_list
    ]


def _latest_rm(dl: SqliteDataLayer, actor_id: str) -> RM | None:
    """Return the actor's most-recent RM state, or None if it has no status."""
    states = _participant_rm_states(dl, actor_id)
    return states[-1] if states else None


def _participant_rm_states(dl: SqliteDataLayer, actor_id: str) -> list[RM]:
    """Return list of RM states from participant_statuses for actor_id in CASE_ID."""
    case = dl.read(CASE_ID)
    if not isinstance(case, VulnerabilityCase):
        return []
    participant_id = case.actor_participant_index.get(actor_id)
    if participant_id is None:
        return []
    participant = dl.read(participant_id)
    if not isinstance(participant, CaseParticipant):
        return []
    return [
        ps.rm.state
        for ps in participant.participant_statuses
        if hasattr(ps, "rm") and ps.rm is not None
    ]


def _case_file(dl: SqliteDataLayer, actor_id: str) -> tuple[object, ...]:
    """What a closure writes for *actor_id*: its record and every status.

    The participant record in full and the ids of the actor's
    ``ParticipantStatus`` records in the store, so a test can assert a failed
    closure left both as they were (CLP-07-013).
    """
    participant = dl.read(_participant_id_for(dl, actor_id))
    assert isinstance(participant, CaseParticipant)
    return (
        participant.model_dump(mode="json"),
        sorted(
            o.id_
            for o in dl.list_objects("ParticipantStatus")
            if isinstance(o, ParticipantStatus) and o.attributed_to == actor_id
        ),
    )


# ---------------------------------------------------------------------------
# Case Actor receive path (create_close_case_received_tree)
# ---------------------------------------------------------------------------


def _case_ledger(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    """The case's ledger entries in ``log_index`` order."""
    return sorted(
        (
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry) and e.context == CASE_ID
        ),
        key=lambda e: e.log_index,
    )


def _is_boundary(entry: CaseLedgerEntry) -> bool:
    """*entry* is the CASE_MANAGER's own RM.CLOSED entry (CM-23-013)."""
    return entry_closes_case_manager(
        entry.semantic_type, entry.payload_snapshot, CASE_ACTOR_ID
    )


def _boundary_is_last(dl: SqliteDataLayer) -> bool:
    """The owner close ended at its boundary: no entry follows it."""
    ledger = _case_ledger(dl)
    return bool(ledger) and _is_boundary(ledger[-1])


class TestOwnerLeaveReceivePath:
    """CM-23-002: Owner Leave advances leaving participant + CaseActor to RM.CLOSED."""

    @pytest.mark.spec("CM-23-002")
    def test_owner_leave_advances_owner_to_rm_closed(self) -> None:
        """Owner Leave: the leaving owner actor is advanced to RM.CLOSED."""
        dl = _make_full_dl()
        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )
        assert result.disposition == HandlerDisposition.APPLIED

        rm_states = _participant_rm_states(dl, OWNER_ID)
        assert RM.CLOSED in rm_states, (
            f"Owner participant must be at RM.CLOSED after owner Leave;"
            f" rm_states={rm_states}"
        )

    @pytest.mark.spec("CM-23-002")
    def test_owner_leave_advances_case_actor_to_rm_closed(self) -> None:
        """Owner Leave: the CaseActor is also advanced to RM.CLOSED (CM-23-002 step 2)."""
        dl = _make_full_dl()
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        rm_states = _participant_rm_states(dl, CASE_ACTOR_ID)
        assert RM.CLOSED in rm_states, (
            f"CaseActor must be at RM.CLOSED after owner Leave (CM-23-002);"
            f" rm_states={rm_states}"
        )

    @pytest.mark.spec("CM-23-002")
    def test_owner_leave_does_not_close_non_departed_participants(
        self,
    ) -> None:
        """Owner Leave: the remaining non-leaving vendor participant is NOT changed.

        The Case Actor only closes the owner + itself in the receive path.
        Non-leaving participants learn via Add(CaseLedgerEntry) fan-out.
        """
        dl = _make_full_dl()
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        rm_states = _participant_rm_states(dl, VENDOR_ID)
        assert RM.CLOSED not in rm_states, (
            f"Vendor participant must NOT be at RM.CLOSED after owner Leave"
            f" — fan-out handles that; rm_states={rm_states}"
        )

    @pytest.mark.spec("CM-23-002")
    @pytest.mark.spec("CM-23-013")
    def test_owner_leave_ends_at_the_case_managers_closure(self) -> None:
        """Owner Leave: the CASE_MANAGER's own RM.CLOSED entry is last, and
        no closure marker or ``Update(VulnerabilityCase)`` is committed."""
        dl = _make_full_dl()
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        ledger = _case_ledger(dl)
        assert _boundary_is_last(dl), [e.semantic_type for e in ledger]
        assert [e for e in ledger if _is_boundary(e)] == [ledger[-1]]
        assert "case_fully_closed" not in {e.semantic_type for e in ledger}
        assert not [
            e
            for e in ledger
            if e.payload_snapshot.get("type") == "Update"
            and (e.payload_snapshot.get("object") or {}).get("type")
            == "VulnerabilityCase"
        ]

    @pytest.mark.spec("CM-23-033")
    def test_owner_leave_records_case_actor_rm_closed_as_ledger_entry(
        self,
    ) -> None:
        """Owner Leave: the CaseActor's own RM.CLOSED becomes a ledger entry.

        Regression test for ISSUE-2505. ``AdvanceCaseActorToRMClosedNode`` wrote
        the transition to the CaseActor's own store only. Nothing recorded it,
        and nothing could derive it: ``close_case`` names the *departing* actor
        and the CaseActor never sends itself a Leave.  So every replica read
        the CASE_MANAGER as permanently ``RM.ACCEPTED``, which is what
        CM-23-005 forbids by requiring each CASE_MANAGER RM transition to be
        recorded as a ``CaseLedgerEntry``.

        Asserts the entry exists *and* is about the CaseActor — an
        ``add_participant_status_to_participant`` entry alone proves nothing,
        since the bootstrap path emits several for other participants.
        """
        from vultron.core.models.case_ledger_entry import CaseLedgerEntry

        dl = _make_full_dl()
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        status_entries = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
            and getattr(e, "context", None) == CASE_ID
            and getattr(e, "semantic_type", None)
            == "add_participant_status_to_participant"
        ]
        case_actor_closed = [
            e
            for e in status_entries
            if (e.payload_snapshot or {}).get("object", {}).get("attributedTo")
            == CASE_ACTOR_ID
            and str(
                (e.payload_snapshot or {}).get("object", {}).get("rmState", "")
            ).endswith("CLOSED")
        ]
        assert case_actor_closed, (
            "Owner Leave must record the CASE_MANAGER's own RM.CLOSED as an"
            " add_participant_status_to_participant CaseLedgerEntry"
            " (CM-23-005); found"
            f" {[(e.payload_snapshot or {}).get('object', {}).get('attributedTo') for e in status_entries]}"
        )

    @pytest.mark.spec("RF-08-005")
    @pytest.mark.spec("CM-24-023")
    def test_each_closure_step_names_the_leave(self) -> None:
        """Every RM closure step the Leave causes names it (ADR-0204)."""
        dl = _make_full_dl()
        event = _make_close_case_event(sender_actor_id=OWNER_ID)
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=event,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        causes = [
            e.payload_snapshot.get("inReplyTo")
            for e in _case_ledger(dl)
            if e.semantic_type == "add_participant_status_to_participant"
            and e.payload_snapshot.get("actor") == CASE_ACTOR_ID
            and str(e.payload_snapshot["object"].get("rmState", "")).endswith(
                "CLOSED"
            )
        ]
        assert causes
        assert set(causes) == {event.activity_id}

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("BT-25-002")
    def test_a_refused_closure_step_stops_the_leave_there(
        self, monkeypatch: MonkeyPatch
    ) -> None:
        """The first refused status entry stops the closure entries (#6552).

        The node commits its steps through the one commit subtree in the
        act's tree: no later step is tried, the Leave is not applied, and
        its reason names the refused step.
        """
        dl = _make_full_dl()
        attempted = fail_commits(
            monkeypatch,
            when=lambda entry: (
                entry["semantic_type"]
                == "add_participant_status_to_participant"
            ),
        )

        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert len(attempted) == 1, "nothing is tried after the refused step"
        assert result.disposition is not HandlerDisposition.APPLIED
        # The owner's closure walk starts at RM.RECEIVED, its first step.
        assert f"could not commit the RM.RECEIVED entry of '{OWNER_ID}'" in (
            result.reason or ""
        )
        assert RM.CLOSED not in _participant_rm_states(dl, CASE_ACTOR_ID)

    @pytest.mark.spec("CM-23-002")
    def test_case_actor_rm_closed_entry_follows_the_owners_closure(
        self,
    ) -> None:
        """The CaseActor's RM.CLOSED entry follows every owner closure entry.

        CM-23-002 orders the sequence: the owner's closure is step 1 and the
        CASE_MANAGER's own, whose RM.CLOSED entry is the write boundary
        (CM-23-013), is step 2, which is precisely why this is
        committed synchronously in the receive tree rather than emitted as a
        self-addressed ``Add(ParticipantStatus)`` through the CLP-10-001
        loopback — that is an outbox background task and could not honour the
        ordering.
        """

        dl = _make_full_dl()
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        by_index = _case_ledger(dl)
        case_actor_idx = [i for i, e in enumerate(by_index) if _is_boundary(e)]
        owner_idx = [
            i
            for i, e in enumerate(by_index)
            if e.semantic_type == "add_participant_status_to_participant"
            and (e.payload_snapshot.get("object") or {}).get("attributedTo")
            == OWNER_ID
        ]
        assert case_actor_idx, "no CASE_MANAGER RM.CLOSED entry was committed"
        assert owner_idx, "no owner closure entry was committed"
        assert max(owner_idx) < min(case_actor_idx), (
            "the owner's closure must precede the CASE_MANAGER's RM.CLOSED"
            f" entry (CM-23-002 steps 1 then 2); got owner at {owner_idx},"
            f" case-actor at {case_actor_idx}"
        )

    @pytest.mark.spec("CM-23-002", "CM-23-004")
    def test_owner_leave_boundary_fanout_skips_closed_participants(
        self,
    ) -> None:
        """Owner Leave: the boundary entry reaches only participants not CLOSED.

        The Case Owner is at ``RM.CLOSED`` once its own status entries are
        committed, so it is not sent the CASE_MANAGER's RM.CLOSED entry
        (CM-23-004).  The Vendor, still open, is; the sending CaseActor
        never is.
        """
        dl = _make_full_dl()
        sync_mock = MagicMock(spec=SyncActivityPort)
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=sync_mock,
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        recipients = [
            to for entry, to in _announced(sync_mock) if _is_boundary(entry)
        ]
        assert recipients == [[VENDOR_ID]], (
            "the boundary entry must reach exactly the open Vendor"
            f" (CM-23-004); sends: {recipients}"
        )

    @pytest.mark.spec("CM-23-004", "CM-23-001")
    @pytest.mark.spec("CM-23-031")
    def test_closed_owner_receives_its_own_closure_and_nothing_after(
        self,
    ) -> None:
        """The owner gets close_case and its own steps, then nothing.

        Ledger order: close_case(owner) → owner steps → CASE_MANAGER steps,
        the RM.CLOSED one last (CM-23-002).  The owner's replica stops at
        its own steps.
        """
        dl = _make_full_dl()
        sync_mock = MagicMock(spec=SyncActivityPort)
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=sync_mock,
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        owner = dl.read(_participant_id_for(dl, OWNER_ID))
        assert isinstance(owner, CaseParticipant)
        owner_status_ids = {s.id_ for s in owner.participant_statuses}
        sent = _announced(sync_mock)
        to_owner = [entry for entry, to in sent if OWNER_ID in to]

        assert to_owner[0].semantic_type == "close_case"
        own_steps = to_owner[1:]
        assert own_steps, "the owner must receive its own closure steps"
        assert all(
            e.semantic_type == "add_participant_status_to_participant"
            and e.log_object_id in owner_status_ids
            for e in own_steps
        ), [(e.semantic_type, e.log_object_id) for e in own_steps]
        last_own = max(e.log_index for e in to_owner)
        later = [entry for entry, _ in sent if entry.log_index > last_own]
        failure = (
            "the CASE_MANAGER's steps, its RM.CLOSED last, follow the owner's"
        )
        assert later, failure
        assert _is_boundary(later[-1]), failure


class TestNonOwnerLeaveReceivePath:
    """CM-23-003: Non-owner Leave advances only the leaving participant."""

    @pytest.mark.spec("CM-23-003")
    def test_non_owner_leave_advances_only_leaving_participant(self) -> None:
        """Non-owner Leave: the leaving vendor actor is advanced to RM.CLOSED."""
        dl = _make_full_dl()
        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=VENDOR_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )
        assert result.disposition == HandlerDisposition.APPLIED

        rm_states = _participant_rm_states(dl, VENDOR_ID)
        assert RM.CLOSED in rm_states, (
            f"Non-owner leaving participant must be at RM.CLOSED (CM-23-003);"
            f" rm_states={rm_states}"
        )

    @pytest.mark.spec("CM-23-030")
    @pytest.mark.spec("CM-23-003")
    def test_non_owner_leave_does_not_close_owner(self) -> None:
        """Non-owner Leave: the case owner remains open (CM-23-030)."""
        dl = _make_full_dl()
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=VENDOR_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        rm_states = _participant_rm_states(dl, OWNER_ID)
        assert RM.CLOSED not in rm_states, (
            f"Owner participant must NOT be at RM.CLOSED after non-owner Leave;"
            f" rm_states={rm_states}"
        )

    @pytest.mark.spec("CM-23-030")
    @pytest.mark.spec("CM-02-005")
    @pytest.mark.spec("CM-23-003")
    def test_non_owner_leave_does_not_close_case_actor(self) -> None:
        """Non-owner Leave: the CaseActor remains open (CM-23-030)."""
        dl = _make_full_dl()
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=VENDOR_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        rm_states = _participant_rm_states(dl, CASE_ACTOR_ID)
        assert RM.CLOSED not in rm_states, (
            f"CaseActor must NOT be at RM.CLOSED after non-owner Leave;"
            f" rm_states={rm_states}"
        )

    @pytest.mark.spec("CM-02-005")
    @pytest.mark.spec("CM-23-030")
    def test_a_non_owner_leave_closes_only_its_sender_not_the_case(
        self,
    ) -> None:
        """A non-owner's ``Leave`` closes its sender and nobody else.

        The owner, the CASE_MANAGER and another participant keep their
        records and statuses as they were, the ledger records the sender's
        departure and its own status steps only, and the case is not fully
        closed (CM-02-005: only the Case Owner closes a case).
        """
        dl = _make_full_dl()
        case = dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        seed_case_participant(dl, case, _OTHER_ID)
        dl.save(case)
        others = (OWNER_ID, CASE_ACTOR_ID, _OTHER_ID)
        before = {actor: _case_file(dl, actor) for actor in others}
        leave_id = "https://example.org/activities/non-owner-leave"

        result = _close(dl, VENDOR_ID, leave_id)

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        assert RM.CLOSED in _participant_rm_states(dl, VENDOR_ID)
        for actor in others:
            assert _case_file(dl, actor) == before[actor], actor
            assert RM.CLOSED not in _participant_rm_states(dl, actor), actor
        assert not _case_is_fully_closed(dl)
        ledger = _case_ledger(dl)
        assert ledger, "the departure was not recorded"
        closures = [e for e in ledger if e.semantic_type == "close_case"]
        assert [
            (e.log_object_id, e.payload_snapshot["actor"]) for e in closures
        ] == [(leave_id, VENDOR_ID)]
        statuses = [
            e
            for e in ledger
            if e.semantic_type == "add_participant_status_to_participant"
        ]
        assert statuses, "the sender's closure steps were not recorded"
        leaver_statuses = f"{_participant_id_for(dl, VENDOR_ID)}/statuses"
        assert {e.payload_snapshot["target"] for e in statuses} == {
            leaver_statuses
        }
        assert len(closures) + len(statuses) == len(ledger), [
            e.semantic_type for e in ledger
        ]

    @pytest.mark.spec("CM-23-010")
    def test_a_case_manager_that_is_not_the_owner_cannot_leave(self) -> None:
        """The CASE_MANAGER's RM.CLOSED is the write boundary, so its own
        Leave, when it is not the Case Owner, is refused before the receipt
        commit: nothing is committed and the case is not fully closed."""
        dl = _make_full_dl()

        result = _close(
            dl, CASE_ACTOR_ID, "https://example.org/activities/cm-leave"
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "CM-23-010" in result.reason
        assert _case_ledger(dl) == []
        assert RM.CLOSED not in _participant_rm_states(dl, CASE_ACTOR_ID)
        assert not _case_is_fully_closed(dl)

    @pytest.mark.spec("CM-23-010", "CM-23-011", "SL-03-002", "SL-03-004")
    def test_every_refusal_line_of_the_non_owner_leave_cites_cm_23_010(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The CM-23-010 guard refuses the Leave, so the run's one refusal
        line — the received runner's — cites it (#6477).  The CM-23-011
        embargo check then ticks and reads the sender's CASE_OWNER role to
        decide whether an embargo blocks the close; that read admits and
        refuses no one, so it logs no ``REFUSED`` line of its own, and none
        cites HP-01-006 for a sender guard that admitted the sender (#5903),
        at any level."""
        dl = _make_full_dl()

        with caplog.at_level(logging.DEBUG):
            result = _close(
                dl, CASE_ACTOR_ID, "https://example.org/activities/cm-leave"
            )

        assert result.disposition is HandlerDisposition.REFUSED
        refusals = [
            record
            for record in caplog.records
            if carries_refusal_group(record.getMessage())
        ]
        # Exactly one line, at any level: the runner's, with the reason the
        # handler reports.
        assert [record.name for record in refusals] == [
            received_runner.logger.name
        ], [record.getMessage() for record in refusals]
        assert refusals[0].levelno == logging.WARNING
        assert "CM-23-010" in refusals[0].getMessage()
        assert refusals[0].getMessage().endswith(f": {result.reason}")
        # At any level: the demo matcher keys on the group, not on level.
        assert not [
            record.getMessage()
            for record in caplog.records
            if "REFUSED" in record.getMessage()
            and "CM-23-010" not in record.getMessage()
        ]

    @pytest.mark.spec("CM-23-010", "CLP-05-001", "CLP-02-005")
    def test_a_case_manager_refusing_its_own_leave_sends_itself_no_notice(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The CM-23-010 refusal is of the CASE_MANAGER's own Leave, so the
        refusal notice, which would go to itself, is not sent.  The notice
        node skips on purpose: no refusal effect failed."""
        dl = _make_full_dl()

        with caplog.at_level(logging.DEBUG):
            result = _close(
                dl,
                CASE_ACTOR_ID,
                "https://example.org/activities/cm-leave-notice",
            )

        assert result.disposition is HandlerDisposition.REFUSED
        assert dl.outbox_list() == []
        messages = [r.getMessage() for r in caplog.records]
        assert any("no refusal notice to itself" in m for m in messages)
        assert not [
            m for m in messages if "refusal effect" in m and "failed" in m
        ]


def _close(
    dl: SqliteDataLayer, sender_actor_id: str, activity_id: str
) -> HandlerResult:
    return run_in_act(
        CloseCaseReceivedUseCase(
            dl=dl,
            request=_make_close_case_event(
                sender_actor_id=sender_actor_id, activity_id=activity_id
            ),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
        )
    )


def _redeliver_close(dl: SqliteDataLayer, activity_id: str) -> HandlerResult:
    """A redelivery of the Leave *activity_id*, routed as the inbox routes it:
    the copy intake archived (IE-10-001), not the resent body."""
    event = archived_redelivery(
        dl, activity_id, receiving_actor_id=CASE_ACTOR_ID
    )
    assert isinstance(event, CloseCaseReceivedEvent)
    return run_in_act(
        CloseCaseReceivedUseCase(
            dl=dl,
            request=event,
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
        )
    )


def _seed_pending_invite(
    dl: SqliteDataLayer,
    suffix: str = "proposed",
    invitee_id: str = VENDOR_ID,
) -> str:
    """Propose an embargo and leave *invitee_id*'s Invite to it unanswered.

    The RSVP deadline is a year away, so only a settle step expires it before
    close.  Returns the embargo's id.
    """
    case = dl.read_case(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    embargo = make(
        as_EmbargoEvent,
        id_=f"{CASE_ID}/embargo_events/{suffix}",
        context=CASE_ID,
        end_time=days_from_now(45),
    )
    dl.create(embargo)
    propose(case, embargo)
    dl.save(case)
    write_consent_rows(dl, case)
    invitee = dl.read(case.actor_participant_index[invitee_id])
    assert isinstance(invitee, CaseParticipant)
    invitee.apply_pec_transition(
        embargo.id_,
        PEC_Trigger.INVITE,
        entry_status=EmbargoRegisterStatus.PROPOSED,
        rsvp_deadline=days_from_now(365),
    )
    dl.save(invitee)
    return embargo.id_


def _consent(
    dl: SqliteDataLayer, actor_id: str, embargo_id: str
) -> EmbargoConsentState:
    case = dl.read_case(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    participant = dl.read(case.actor_participant_index[actor_id])
    assert isinstance(participant, CaseParticipant)
    return participant.consent_for(embargo_id)


def _expiry_entries(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    """The CASE_MANAGER's ``Update(EmbargoConsent)`` entries to ``TIMED_OUT``."""
    return [
        e
        for e in _case_ledger(dl)
        if is_consent_row_update(e, EmbargoConsentState.TIMED_OUT)
    ]


class TestPostCloseBoundary:
    """CM-23-013/014: nothing a participant does lands after the boundary."""

    @pytest.mark.spec("CM-23-013")
    @pytest.mark.spec("CM-23-039")
    def test_bystander_leave_after_owner_close_is_refused(self) -> None:
        """A bystander Leave after owner close commits nothing and closes no one.

        Regression for CONCERN-3400: every demo closed the owner first, so a
        bystander's ``close_case`` landed after the closure, an external
        append past the ADR-0085 write boundary.  The CASE_MANAGER
        MAY refuse it with one ``Refuse`` or MAY drop the Leave with no
        reply (CM-23-013); either is accepted, but nothing is recorded.
        """
        dl = _make_full_dl()
        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")
        ledger = _case_ledger(dl)
        assert _boundary_is_last(dl), (
            "precondition: the owner close must have ended at its boundary;"
            f" tail={[e.semantic_type for e in ledger]}"
        )
        entries_at_close = len(ledger)
        rm_before = _participant_rm_states(dl, VENDOR_ID)
        outbox_before = set(dl.outbox_list())

        result = _close(
            dl, VENDOR_ID, "https://example.org/activities/leave-vendor"
        )

        assert len(_case_ledger(dl)) == entries_at_close, (
            "a post-close bystander Leave must commit no ledger entry"
            f" (CM-23-013); tail={[e.semantic_type for e in _case_ledger(dl)]}"
        )
        assert _participant_rm_states(dl, VENDOR_ID) == rm_before
        assert result.disposition != HandlerDisposition.APPLIED
        queued = [i for i in dl.outbox_list() if i not in outbox_before]
        assert len(queued) <= 1, (
            "a post-close bystander Leave gets at most one reply, the"
            f" optional Refuse (CM-23-013); queued={queued}"
        )
        if not queued:
            return
        refuse = dl.read(queued[0])
        assert getattr(refuse, "type_", None) == "Refuse", (
            "a reply to a post-close Leave must be a Refuse (CM-23-040,"
            f" ADR-0196); got type_={getattr(refuse, 'type_', None)}"
        )
        assert VENDOR_ID in (getattr(refuse, "to", None) or [])
        inner = getattr(refuse, "object_", None)
        assert getattr(inner, "type_", None) == "Leave", (
            "the Refuse must refuse the Leave activity itself"
        )

    @pytest.mark.spec("CM-23-014")
    @pytest.mark.spec("CM-23-043")
    def test_owner_close_expires_pending_invite_before_boundary(self) -> None:
        """An unanswered Invite is expired at close, not left waiting on its deadline."""
        dl = _make_full_dl()
        embargo_id = _seed_pending_invite(dl)
        case = dl.read_case(CASE_ID)
        assert isinstance(case, VulnerabilityCase)

        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        vendor = dl.read(case.actor_participant_index[VENDOR_ID])
        assert isinstance(vendor, CaseParticipant)
        assert (
            vendor.consent_for(embargo_id) == EmbargoConsentState.TIMED_OUT
        ), "owner close must expire a pending Invite immediately (CM-23-014)"
        ledger = _case_ledger(dl)
        types = [e.semantic_type for e in ledger]
        rm_closed_ids = {e.id_ for e in _case_actor_rm_closed_entries(dl)}
        rm_closed_idx = [
            i for i, e in enumerate(ledger) if e.id_ in rm_closed_ids
        ]
        lapse_idx = [
            i
            for i, e in enumerate(ledger)
            if is_consent_row_update(e, EmbargoConsentState.TIMED_OUT)
        ]
        assert _is_boundary(ledger[-1]), types
        failure = (
            "owner close must commit the CASE_MANAGER's RM.CLOSED entry and"
            f" a TIMED_OUT consent Update (CM-23-014); got {types}"
        )
        assert rm_closed_idx, failure
        assert lapse_idx, failure
        assert max(lapse_idx) < min(rm_closed_idx), (
            "the TIMED_OUT consent Update must precede the CASE_MANAGER's"
            f" RM.CLOSED entry, the boundary (CM-23-014); got {types}"
        )


class TestOwnerCloseSettlesPendingInvites:
    """CM-23-014: the settle step before the CASE_MANAGER's own closure."""

    @pytest.mark.spec("CM-23-014")
    @pytest.mark.spec("CM-23-013")
    def test_a_case_owner_holding_case_manager_settles_before_its_closure(
        self,
    ) -> None:
        """When the Case Owner is the CASE_MANAGER, its own closure is the
        boundary, so the pending Invite's expiry must come before it."""
        dl = _make_full_dl()
        case = dl.read_case(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        manager = dl.read(case.actor_participant_index[CASE_ACTOR_ID])
        assert isinstance(manager, CaseParticipant)
        manager.case_roles = [CVDRole.CASE_MANAGER, CVDRole.CASE_OWNER]
        dl.save(manager)
        owner = dl.read(case.actor_participant_index[OWNER_ID])
        assert isinstance(owner, CaseParticipant)
        owner.case_roles = [CVDRole.REPORTER]
        dl.save(owner)
        _seed_pending_invite(dl)

        result = _close(
            dl, CASE_ACTOR_ID, "https://example.org/activities/leave-self"
        )

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        ledger = _case_ledger(dl)
        types = [e.semantic_type for e in ledger]
        boundaries = [i for i, e in enumerate(ledger) if _is_boundary(e)]
        lapses = [
            i
            for i, e in enumerate(ledger)
            if is_consent_row_update(e, EmbargoConsentState.TIMED_OUT)
        ]
        assert len(boundaries) == 1, types
        assert boundaries == [len(ledger) - 1], types
        assert lapses, types
        assert max(lapses) < boundaries[0], types

    @pytest.mark.spec("CM-23-014")
    def test_close_without_pending_invite_commits_no_expiry_entry(
        self,
    ) -> None:
        """A case with no pending Invite closes exactly as before (AC-4)."""
        dl = _make_full_dl()

        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        assert _boundary_is_last(dl)
        assert _expiry_entries(dl) == []

    @pytest.mark.spec("CM-23-043")
    def test_every_pending_invite_gets_one_entry(self) -> None:
        """Two pending Invites, two expiry entries, both before the boundary."""
        dl = _make_full_dl()
        first = _seed_pending_invite(dl, "first")
        second = _seed_pending_invite(dl, "second")

        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        expired = _expiry_entries(dl)
        named = {e.payload_snapshot["object"]["embargoId"] for e in expired}
        assert named == {first, second}
        assert len(expired) == 2
        assert all(
            e.payload_snapshot["object"]["attributedTo"] == VENDOR_ID
            for e in expired
        )
        assert all(
            e.payload_snapshot["actor"] == CASE_ACTOR_ID for e in expired
        )
        assert _consent(dl, VENDOR_ID, first) == EmbargoConsentState.TIMED_OUT
        assert _consent(dl, VENDOR_ID, second) == EmbargoConsentState.TIMED_OUT
        ledger = _case_ledger(dl)
        assert _is_boundary(ledger[-1])
        assert all(e.log_index < ledger[-1].log_index for e in expired)

    @pytest.mark.spec("CM-23-014")
    def test_row_on_a_final_entry_is_not_settled(self) -> None:
        """A row frozen by a final register entry is not pending (ADR-0122)."""
        dl = _make_full_dl()
        embargo_id = _seed_pending_invite(dl)
        case = dl.read_case(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        reject(case, embargo_id)
        dl.save(case)

        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        assert _boundary_is_last(dl)
        assert _expiry_entries(dl) == []
        assert (
            _consent(dl, VENDOR_ID, embargo_id) == EmbargoConsentState.INVITED
        )

    @pytest.mark.spec("CM-23-014")
    def test_stub_invitee_row_on_the_ended_embargo_is_not_settled(
        self,
    ) -> None:
        """A stub Invite's INVITED row needs no settling (CM-23-014, CM-11-026).

        A stub Invite leaves its invitee ``INVITED`` on the embargo in force.
        The close requires that embargo to end first (CM-23-011), which
        freezes the row, so the settle step leaves it and commits nothing.
        """
        dl = _make_full_dl()
        case = dl.read_case(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        embargo = make(
            as_EmbargoEvent,
            id_=f"{CASE_ID}/embargo_events/in-force",
            context=CASE_ID,
            end_time=days_from_now(45),
        )
        dl.create(embargo)
        activate(case, embargo)
        dl.save(case)
        write_consent_rows(dl, case)
        invitee = dl.read(case.actor_participant_index[VENDOR_ID])
        assert isinstance(invitee, CaseParticipant)
        invitee.apply_pec_transition(
            embargo.id_,
            PEC_Trigger.INVITE,
            entry_status=EmbargoRegisterStatus.ACTIVE,
            rsvp_deadline=days_from_now(365),
        )
        dl.save(invitee)
        case = dl.read_case(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        terminate(case)
        dl.save(case)

        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        assert _boundary_is_last(dl)
        assert _expiry_entries(dl) == []
        assert (
            _consent(dl, VENDOR_ID, embargo.id_) == EmbargoConsentState.INVITED
        )

    @pytest.mark.spec("CM-23-014")
    def test_failed_expiry_commit_still_closes_the_case(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A refused expiry commit is logged, and the case still closes."""
        dl = _make_full_dl()
        embargo_id = _seed_pending_invite(dl)
        fail_commits(
            monkeypatch,
            when=lambda entry: (
                entry["semantic_type"] == UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE
            ),
        )

        with caplog.at_level(logging.WARNING):
            _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        assert _expiry_entries(dl) == []
        assert (
            _consent(dl, VENDOR_ID, embargo_id) == EmbargoConsentState.INVITED
        )
        assert _boundary_is_last(dl)
        assert any(
            "could not expire the Invite" in r.getMessage()
            for r in caplog.records
        )

    @pytest.mark.spec("CM-23-043")
    def test_entry_names_the_invite_the_ledger_recorded(self) -> None:
        """The expiry entry's object is the last Invite sent to that invitee."""
        from vultron.core.behaviors.case.nodes.leave.settle import (
            latest_invite_id,
        )
        from vultron.core.behaviors.embargo.nodes.relay import (
            EMBARGO_INVITE_SEMANTIC_TYPE,
        )

        embargo_id = f"{CASE_ID}/embargo_events/proposed"

        def entry(
            index: int, semantic_type: str, to: str, invite: str
        ) -> CaseLedgerEntry:
            return _to_persistable_entry(
                HashChainLedgerRecord(
                    case_id=CASE_ID,
                    log_index=index,
                    object_id=invite,
                    semantic_type=semantic_type,
                    payload_snapshot={
                        "id": invite,
                        "type": "Invite",
                        "actor": CASE_ACTOR_ID,
                        "to": [to],
                        "object": {"type": "EmbargoEvent", "id": embargo_id},
                    },
                    prev_log_hash=_ZERO_HASH,
                    received_at=ACT_AT,
                )
            )

        entries = [
            entry(0, EMBARGO_INVITE_SEMANTIC_TYPE, VENDOR_ID, "urn:invite:1"),
            entry(1, EMBARGO_INVITE_SEMANTIC_TYPE, OWNER_ID, "urn:invite:2"),
            # A re-invite is a relay like any other (ADR-0152).
            entry(2, EMBARGO_INVITE_SEMANTIC_TYPE, VENDOR_ID, "urn:invite:3"),
            entry(3, "close_case", VENDOR_ID, "urn:leave:4"),
        ]

        assert latest_invite_id(entries, VENDOR_ID, embargo_id) == (
            "urn:invite:3"
        )
        assert latest_invite_id(entries, OWNER_ID, embargo_id) == (
            "urn:invite:2"
        )
        assert latest_invite_id(entries, VENDOR_ID, "urn:other") is None

    @pytest.mark.spec("CM-23-014")
    def test_a_replica_applies_the_settled_expiry(self) -> None:
        """A replica replays the settle entry via the add-log-entry tree (AC-2)."""
        manager = _make_full_dl()
        embargo_id = _seed_pending_invite(manager)
        _close(manager, OWNER_ID, "https://example.org/activities/leave-owner")
        # The expiry is the CASE_MANAGER's Update carrying the row.
        (settled,) = _expiry_entries(manager)

        replica = _make_full_dl(store_owner_id=VENDOR_ID)
        assert _seed_pending_invite(replica) == embargo_id
        case = replica.read(CASE_ID)
        prev_hash = getattr(case, "genesis_hash", _ZERO_HASH) or _ZERO_HASH
        # The entry, as the first of the replica's chain.
        for log_index, source in enumerate((settled,)):
            entry = _to_persistable_entry(
                HashChainLedgerRecord(
                    case_id=CASE_ID,
                    log_index=log_index,
                    object_id=source.log_object_id,
                    semantic_type=source.semantic_type,
                    payload_snapshot={
                        "id": source.log_object_id,
                        **source.payload_snapshot,
                    },
                    prev_log_hash=prev_hash,
                    received_at=ACT_AT,
                )
            )
            prev_hash = entry.entry_hash
            result = run_tree(
                BTBridge(
                    datalayer=replica, wire_render_port=As2WireRenderAdapter()
                ),
                tree=create_add_log_entry_tree(
                    sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
                ),
                actor_id=VENDOR_ID,
                activity=_make_announce_event(
                    entry=entry, sender_actor_id=CASE_ACTOR_ID
                ),
                sync_port=MagicMock(spec=SyncActivityPort),
            )
            assert result.status.name == "SUCCESS", result.feedback_message

        assert (
            _consent(replica, VENDOR_ID, embargo_id)
            == EmbargoConsentState.TIMED_OUT
        )


def _close_with_policy(
    dl: SqliteDataLayer,
    sender_actor_id: str,
    activity_id: str,
    policy: PostCloseReply,
) -> HandlerResult:
    return run_in_act(
        CloseCaseReceivedUseCase(
            dl=dl,
            request=_make_close_case_event(
                sender_actor_id=sender_actor_id, activity_id=activity_id
            ),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
            actor_config=ActorConfig(post_close_reply=policy),
        )
    )


def _closed_dl() -> SqliteDataLayer:
    """The CaseActor's store after the Case Owner has closed the case."""
    dl = _make_full_dl()
    _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")
    assert _boundary_is_last(dl)
    return dl


def _add_note_event(
    note_id: str,
    sender_id: str = VENDOR_ID,
    at: SqliteDataLayer | None = None,
) -> tuple[as_Note, AddNoteToCaseReceivedEvent]:
    from vultron.core.models.events.note import AddNoteToCaseReceivedEvent
    from vultron.wire.as2.factories import add_note_to_case_activity
    from vultron.wire.as2.vocab.base.objects.object_types import as_Note

    note = make(as_Note, id_=note_id, content="late note", context=CASE_ID)
    activity = add_note_to_case_activity(
        note,
        target=make(
            as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=CASE_ID
        ),
        actor=sender_id,
        to=[CASE_ACTOR_ID],
        at=authored_at(),
    )
    event = received_event(activity, at=at).model_copy(
        update={"receiving_actor_id": CASE_ACTOR_ID}
    )
    assert isinstance(event, AddNoteToCaseReceivedEvent)
    return note, event


def _add_note(
    dl: SqliteDataLayer, note_id: str, sync_port: MagicMock | None = None
) -> HandlerResult:
    from vultron.core.use_cases.received.note import (
        AddNoteToCaseReceivedUseCase,
    )

    _, event = _add_note_event(note_id, at=dl)
    return run_in_act(
        AddNoteToCaseReceivedUseCase(
            dl,
            event,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=sync_port or SyncActivityAdapter(dl),
        )
    )


class TestPostCloseWriteBoundary:
    """CM-23-013 / ADR-0085: after the boundary, nothing is recorded."""

    @pytest.mark.spec("CM-23-013")
    @pytest.mark.parametrize(
        ("policy", "replies"),
        [(PostCloseReply.DROP, 0), (PostCloseReply.REFUSE, 1)],
    )
    @pytest.mark.spec("CM-23-040")
    @pytest.mark.spec("CM-23-017")
    @pytest.mark.spec("CM-23-046")
    @pytest.mark.spec("CM-23-056")
    @pytest.mark.spec("CM-23-057")
    def test_late_leave_follows_the_reply_policy(
        self, policy: PostCloseReply, replies: int
    ) -> None:
        """A late Leave is REFUSED and records nothing; only REFUSE replies,
        with the refusal notice, a ``Refuse`` of the Leave (ADR-0196)."""
        dl = _closed_dl()
        entries_at_close = len(_case_ledger(dl))
        rm_before = _participant_rm_states(dl, VENDOR_ID)
        outbox_before = set(dl.outbox_list())

        result = _close_with_policy(
            dl, VENDOR_ID, "https://example.org/activities/leave-late", policy
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "CM-23-013" in (result.reason or "")
        assert len(_case_ledger(dl)) == entries_at_close
        assert _participant_rm_states(dl, VENDOR_ID) == rm_before
        queued = [i for i in dl.outbox_list() if i not in outbox_before]
        assert len(queued) == replies, queued
        if replies:
            refuse = dl.read(queued[0])
            assert getattr(refuse, "type_", None) == "Refuse"
            assert getattr(refuse, "to", None) == [VENDOR_ID]
            assert getattr(refuse, "in_reply_to", None) == (
                "https://example.org/activities/leave-late"
            )
            inner = getattr(refuse, "object_", None)
            assert getattr(inner, "type_", None) == "Leave"
            assert "CM-23-013" in (getattr(refuse, "summary", "") or "")

    @pytest.mark.spec("CM-23-056")
    @pytest.mark.spec("CM-23-057")
    def test_the_old_reject_value_is_refused_on_load(self) -> None:
        """``reject`` was renamed ``refuse`` with no alias (ADR-0196): a
        config that still names it fails to load, from the model and from
        the environment."""
        from pydantic import ValidationError

        from vultron.config.app import config_override

        assert [p.value for p in PostCloseReply] == ["drop", "refuse"]
        with pytest.raises(ValidationError, match="post_close_reply"):
            ActorConfig.model_validate({"post_close_reply": "reject"})
        with pytest.raises(ValidationError):
            with config_override(VULTRON_ACTOR__POST_CLOSE_REPLY="reject"):
                pass

    @pytest.mark.spec("CM-23-013")
    @pytest.mark.spec("CM-23-017")
    @pytest.mark.spec("CM-23-056")
    def test_default_policy_drops_a_late_leave(self) -> None:
        """The default ActorConfig drops a late Leave with no reply (ADR-0131)."""
        assert ActorConfig().post_close_reply is PostCloseReply.DROP
        dl = _closed_dl()
        outbox_before = set(dl.outbox_list())

        result = _close(
            dl, VENDOR_ID, "https://example.org/activities/leave-late"
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert set(dl.outbox_list()) == outbox_before

    @pytest.mark.spec("CM-23-013")
    @pytest.mark.spec("CM-23-018")
    @pytest.mark.spec("CM-23-039")
    def test_a_repeat_owner_leave_after_full_close_is_refused(self) -> None:
        """After full closure, a repeat owner Leave with a new id is
        REFUSED and changes nothing (CM-23-018 owner exception ends here)."""
        dl = _closed_dl()
        entries_at_close = len(_case_ledger(dl))
        owner_rm_before = _participant_rm_states(dl, OWNER_ID)
        actor_rm_before = _participant_rm_states(dl, CASE_ACTOR_ID)
        outbox_before = set(dl.outbox_list())

        result = _close(
            dl, OWNER_ID, "https://example.org/activities/leave-owner-again"
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "CM-23-013" in (result.reason or "")
        assert len(_case_ledger(dl)) == entries_at_close
        assert _participant_rm_states(dl, OWNER_ID) == owner_rm_before
        assert _participant_rm_states(dl, CASE_ACTOR_ID) == actor_rm_before
        assert set(dl.outbox_list()) == outbox_before

    @pytest.mark.spec("CM-23-013")
    @pytest.mark.spec("CM-23-047")
    def test_late_leave_drop_is_logged_with_activity_and_actor(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """The drop names the activity id and the sender at INFO (SL-01)."""
        dl = _closed_dl()
        activity_id = "https://example.org/activities/leave-late-logged"
        with caplog.at_level(logging.INFO):
            _close(dl, VENDOR_ID, activity_id)
        dropped = [
            r.getMessage()
            for r in caplog.records
            if "dropped activity_id" in r.getMessage()
        ]
        assert dropped, "the post-close drop must be logged at INFO"
        assert activity_id in dropped[0]
        assert VENDOR_ID in dropped[0]

    @pytest.mark.spec("CM-23-013")
    @pytest.mark.spec("CM-23-057")
    def test_a_late_reply_is_answered_at_most_once(self) -> None:
        """A redelivered late Leave is not answered again under REFUSE.

        The first refusal leaves a receipt stub (the inbox's outcome stage),
        and the seen-before door refuses the redelivery from it before the
        post-close boundary, so no reply runs again (ADR-0154).
        """
        dl = _closed_dl()
        outbox_before = set(dl.outbox_list())
        activity_id = "https://example.org/activities/leave-late-twice"
        event = _make_close_case_event(
            sender_actor_id=VENDOR_ID, activity_id=activity_id
        )
        for _ in range(2):
            result = _close_with_policy(
                dl, VENDOR_ID, activity_id, PostCloseReply.REFUSE
            )
            settle_as_the_inbox(dl, event, result)
        queued = [i for i in dl.outbox_list() if i not in outbox_before]
        assert len(queued) == 1, queued

    @pytest.mark.spec("CM-23-013")
    @pytest.mark.spec("VP-03-013")
    def test_post_close_add_note_is_refused_with_no_ledger_append(
        self,
    ) -> None:
        """#3060 AC-1: a post-close Add(Note)[target=VulnerabilityCase] appends nothing.

        The note is not attached to the case and no entry is committed or
        announced; the CASE_MANAGER sends nothing back (non-Leave traffic
        after close is never answered, ADR-0131).
        """
        dl = _closed_dl()
        entries_at_close = len(_case_ledger(dl))
        outbox_before = set(dl.outbox_list())

        result = _add_note(dl, "https://example.org/notes/late-note")

        assert result.disposition is HandlerDisposition.REFUSED
        assert "CM-23-013" in (result.reason or "")
        assert len(_case_ledger(dl)) == entries_at_close
        case = dl.read_case(CASE_ID)
        assert case is not None
        assert "https://example.org/notes/late-note" not in case.notes
        assert set(dl.outbox_list()) == outbox_before

    @pytest.mark.spec("CM-23-013")
    def test_add_note_before_close_is_still_recorded(self) -> None:
        """Control: the same Add(Note) on an open case is committed."""
        dl = _make_full_dl()
        entries_before = len(_case_ledger(dl))

        result = _add_note(dl, "https://example.org/notes/open-note")

        assert result.disposition is HandlerDisposition.APPLIED
        assert len(_case_ledger(dl)) == entries_before + 1

    @pytest.mark.spec("CM-23-002")
    @pytest.mark.spec("CM-23-013")
    def test_closure_announce_is_emitted_before_external_writes_cease(
        self,
    ) -> None:
        """#3060 AC-4: the boundary is announced, then nothing more is."""
        dl = _make_full_dl()
        sync = MagicMock(wraps=SyncActivityAdapter(dl))
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=sync,
                wire_render_port=As2WireRenderAdapter(),
            )
        )
        announced = [
            c.kwargs.get("entry") or c.args[0]
            for c in sync.send_add_log_entry.call_args_list
        ]
        assert any(_is_boundary(e) for e in announced), announced
        calls_at_close = sync.send_add_log_entry.call_count

        result = _add_note(
            dl, "https://example.org/notes/after-announce", sync_port=sync
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert sync.send_add_log_entry.call_count == calls_at_close

    @pytest.mark.spec("CM-23-013")
    def test_a_replica_still_processes_after_close(self) -> None:
        """The guard binds only the CASE_MANAGER: a replica's store passes it."""
        from vultron.core.behaviors.bridge import BTBridge
        from vultron.core.behaviors.case.nodes.post_close import (
            CaseOpenToExternalWritesNode,
        )
        from vultron.core.behaviors.case_id_scope import with_case_id

        dl = _closed_dl()

        def run(actor_id: str) -> py_trees.common.Status:
            # The tree's case reaches the guard through its seeded port.
            guard = with_case_id(CaseOpenToExternalWritesNode(), CASE_ID)
            return run_tree(
                BTBridge(datalayer=dl), tree=guard, actor_id=actor_id
            ).status

        assert run(VENDOR_ID) == py_trees.common.Status.SUCCESS
        assert run(CASE_ACTOR_ID) == py_trees.common.Status.FAILURE

    @pytest.mark.spec("CM-23-013")
    @pytest.mark.spec("CM-23-045")
    def test_a_late_participant_status_gets_no_processing_fault(self) -> None:
        """A refused status claim is normally answered; after close it is not."""
        from vultron.core.models.events.status import (
            AddParticipantStatusToParticipantReceivedEvent,
        )
        from vultron.core.use_cases.received.status import (
            AddParticipantStatusToParticipantReceivedUseCase,
        )
        from vultron.wire.as2.factories import (
            add_status_to_participant_activity,
        )
        from vultron.wire.as2.vocab.objects.case_status import (
            as_ParticipantStatus,
        )

        dl = _closed_dl()
        case = dl.read_case(CASE_ID)
        assert case is not None
        participant = dl.read(case.actor_participant_index[VENDOR_ID])
        assert isinstance(participant, CaseParticipant)
        status = make(
            as_ParticipantStatus,
            id_=f"{CASE_ID}/participants/vendor/statuses/late",
            context=CASE_ID,
            attributed_to=VENDOR_ID,
            rm=RmDimension(state=RM.VALID),
        )
        activity = add_status_to_participant_activity(
            status,
            participant=participant,
            actor=VENDOR_ID,
            to=[CASE_ACTOR_ID],
            context=make(
                as_VulnerabilityCase, attributed_to=CASE_OWNER_ID, id_=CASE_ID
            ),
            at=authored_at(),
        )
        event = received_event(activity, at=dl).model_copy(
            update={"receiving_actor_id": CASE_ACTOR_ID}
        )
        assert isinstance(
            event, AddParticipantStatusToParticipantReceivedEvent
        )
        entries_at_close = len(_case_ledger(dl))
        outbox_before = set(dl.outbox_list())

        result = run_in_act(
            AddParticipantStatusToParticipantReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "CM-23-013" in (result.reason or "")
        assert len(_case_ledger(dl)) == entries_at_close
        assert set(dl.outbox_list()) == outbox_before

    @pytest.mark.spec("CM-23-013")
    @pytest.mark.parametrize("policy", ["drop", "refuse"])
    @pytest.mark.spec("CM-23-017")
    @pytest.mark.spec("CM-23-045")
    @pytest.mark.spec("CM-23-046")
    def test_dispatcher_wires_the_policy_point(self, policy: str) -> None:
        """End to end: the configured policy reaches the late-Leave reply.

        Through the inbox dispatcher, a late Leave is answered only under
        ``refuse``; a late Add(Note) is dropped under both settings.
        """
        from vultron.adapters.driving.fastapi.inbox_handler import (
            make_dispatcher,
        )
        from vultron.config.app import config_override

        dl = _closed_dl()
        with config_override(VULTRON_ACTOR__POST_CLOSE_REPLY=policy):
            dispatcher = make_dispatcher()
            outbox_before = set(dl.outbox_list())
            _, note_event = _add_note_event(
                "https://example.org/notes/dispatched-late-note", at=dl
            )
            note_result = run_dispatch(dispatcher, note_event, dl)
            assert note_result.disposition is HandlerDisposition.REFUSED
            assert set(dl.outbox_list()) == outbox_before

            leave_result = run_dispatch(
                dispatcher,
                _make_close_case_event(
                    sender_actor_id=VENDOR_ID,
                    activity_id="https://example.org/activities/leave-disp",
                ),
                dl,
            )
            assert leave_result.disposition is HandlerDisposition.REFUSED
            queued = [i for i in dl.outbox_list() if i not in outbox_before]
            assert len(queued) == (1 if policy == "refuse" else 0), queued


# ---------------------------------------------------------------------------
# Replica path: the add-log-entry tree applies the closure step entries
# ---------------------------------------------------------------------------


def _make_close_case_ledger_entry(
    dl: SqliteDataLayer,
    departing_actor_id: str,
) -> CaseLedgerEntry:
    """Build a close_case CaseLedgerEntry with the correct genesis hash.

    Uses the case's ``genesis_hash`` as ``prev_log_hash`` so that
    ``ReconstructChainTailNode`` accepts it as the first entry in a fresh chain.
    """
    case = dl.read(CASE_ID)
    genesis_hash = getattr(case, "genesis_hash", _ZERO_HASH) or _ZERO_HASH
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="https://example.org/activities/leave-for-fanout",
            semantic_type="close_case",
            payload_snapshot={
                "id": "https://example.org/activities/leave-for-fanout",
                "actor": departing_actor_id,
            },
            prev_log_hash=genesis_hash,
            received_at=ACT_AT,
        )
    )


def _make_announce_event(
    entry: CaseLedgerEntry,
    sender_actor_id: str,
    receiver_id: str = VENDOR_ID,
) -> AddLogEntryReceivedEvent:

    wire_entry = WireCaseLedgerEntry.model_validate(
        with_times(WireCaseLedgerEntry, entry.model_dump(mode="json"))
    )
    activity = add_log_entry_activity(
        entry=wire_entry,
        actor=sender_actor_id,
        to=[receiver_id],
        at=authored_at(),
    )
    return cast(AddLogEntryReceivedEvent, received_event(activity))


def _replica_of(
    manager: SqliteDataLayer, actor_id: str = VENDOR_ID
) -> SqliteDataLayer:
    """*actor_id*'s replica, seeded with the case exactly as *manager* holds it.

    A replica is the case as seeded plus the ledger entries since
    (CM-23-016), so the seed copies every case record with its ids: the
    status entries name the participant and status ids the CASE_MANAGER
    holds.
    """
    replica = _make_dl(actor_id)
    for type_key in (
        "VulnerabilityCase",
        "CaseParticipant",
        "ParticipantStatus",
    ):
        for obj in manager.list_objects(type_key):
            replica.create(obj)
    return replica


def _replay(manager: SqliteDataLayer, replica: SqliteDataLayer) -> None:
    """Deliver every entry of *manager*'s ledger to *replica* as an Add, in order."""
    _deliver(replica, _case_ledger(manager))


def _deliver(replica: SqliteDataLayer, entries: list[CaseLedgerEntry]) -> None:
    """Deliver each of *entries* to *replica* as an Add, in order."""
    for entry in entries:
        result = run_tree(
            BTBridge(
                datalayer=replica, wire_render_port=As2WireRenderAdapter()
            ),
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=replica.actor_id,
            activity=_make_announce_event(
                entry=entry,
                sender_actor_id=CASE_ACTOR_ID,
                receiver_id=replica.actor_id,
            ),
            sync_port=MagicMock(spec=SyncActivityPort),
        )
        assert result.status == py_trees.common.Status.SUCCESS, (
            f"replica refused {entry.semantic_type} at logIndex"
            f" {entry.log_index}: {result.feedback_message}"
        )


def _status_history(
    dl: SqliteDataLayer, actor_id: str
) -> list[tuple[str, RM]]:
    """The actor's ``(status id, RM state)`` history in *dl*, in order."""
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    participant = dl.read(case.actor_participant_index[actor_id])
    assert isinstance(participant, CaseParticipant)
    return [
        (ps.id_, ps.rm.state)
        for ps in participant.participant_statuses
        if isinstance(ps, ParticipantStatus)
    ]


def _ledger_rm_steps(dl: SqliteDataLayer, actor_id: str) -> list[str]:
    """The status ids the ledger records for *actor_id*, in ledger order."""
    return [
        e.log_object_id
        for e in _case_ledger(dl)
        if e.semantic_type == "add_participant_status_to_participant"
        and e.payload_snapshot["object"].get("attributedTo") == actor_id
    ]


def _ledger_shape(
    dl: SqliteDataLayer,
) -> list[tuple[str, str | None, str | None]]:
    """``(semantic type, subject, rm state)`` per ledger entry, in ledger order.

    The subject of a status entry is the actor its status is attributed to;
    of every other entry, the snapshot's ``actor``.
    """
    shape: list[tuple[str, str | None, str | None]] = []
    for e in _case_ledger(dl):
        snapshot = e.payload_snapshot or {}
        status = snapshot.get("object")
        if e.semantic_type == "add_participant_status_to_participant":
            assert isinstance(status, dict)
            shape.append(
                (
                    e.semantic_type,
                    status.get("attributedTo"),
                    status.get("rmState"),
                )
            )
        else:
            shape.append((e.semantic_type, snapshot.get("actor"), None))
    return shape


_STATUS = "add_participant_status_to_participant"


class TestLeaveCommitsEachClosureStep:
    """CM-23-001/002/003: close_case first, then one status entry per RM step."""

    @pytest.mark.spec("CM-23-003")
    @pytest.mark.spec("RMB-14-005")
    @pytest.mark.spec("CM-23-021")
    @pytest.mark.spec("CM-23-022")
    @pytest.mark.spec("RMB-14-009")
    def test_non_owner_leave_from_valid_commits_two_steps(self) -> None:
        """A non-owner Leave from Valid commits close_case, V → D, D → C."""
        dl = _make_full_dl()
        _seed_rm(dl, VENDOR_ID, RM.VALID)

        _close(dl, VENDOR_ID, "https://example.org/activities/leave-vendor")

        assert _ledger_shape(dl) == [
            ("close_case", VENDOR_ID, None),
            (_STATUS, VENDOR_ID, RM.DEFERRED.value),
            (_STATUS, VENDOR_ID, RM.CLOSED.value),
        ]

    @pytest.mark.spec("CM-23-002")
    @pytest.mark.spec("CM-23-005")
    @pytest.mark.spec("CM-23-014")
    @pytest.mark.spec("CM-23-022")
    def test_owner_leave_orders_every_entry_before_the_boundary(self) -> None:
        """Owner Leave: close_case, settle, owner steps, CASE_MANAGER's steps.

        The owner leaves from Valid (V → D → C) with an embargo Invite still
        pending, so every kind of entry the owner-close sequence commits
        appears once, in the order CM-23-002 and CM-23-014 give.
        """
        dl = _make_full_dl()
        _seed_rm(dl, OWNER_ID, RM.VALID)
        _seed_rm(dl, CASE_ACTOR_ID, RM.ACCEPTED)
        _seed_pending_invite(dl)

        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        shape = _ledger_shape(dl)
        assert shape[0] == ("close_case", OWNER_ID, None)
        # The expiry is the CASE_MANAGER's own TIMED_OUT row (ADR-0124),
        # settled before any closure entry (CM-23-014).
        assert shape[1][:2] == (
            UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
            CASE_ACTOR_ID,
        )
        assert shape[2:4] == [
            (_STATUS, OWNER_ID, RM.DEFERRED.value),
            (_STATUS, OWNER_ID, RM.CLOSED.value),
        ]
        # The CASE_MANAGER's own RM.CLOSED is last: the write boundary.
        assert shape[4:] == [(_STATUS, CASE_ACTOR_ID, RM.CLOSED.value)]
        assert _boundary_is_last(dl)

    @pytest.mark.spec("CM-23-004")
    @pytest.mark.parametrize(
        "leaver_id", [OWNER_ID, VENDOR_ID], ids=["owner", "non-owner"]
    )
    @pytest.mark.spec("CM-23-031")
    def test_the_leaver_receives_every_step_entry(
        self, leaver_id: str
    ) -> None:
        """Each of the leaver's status entries is announced to the leaver.

        The step that reaches RM.CLOSED included: the leaver is already
        closed when that entry fans out, and it still receives it (AC-4).
        """
        dl = _make_full_dl()
        _seed_rm(dl, leaver_id, RM.VALID)
        sync_port = MagicMock(spec=SyncActivityPort)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(sender_actor_id=leaver_id),
                sync_port=sync_port,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        sent_to_leaver = {
            call.kwargs["entry"].log_object_id
            for call in sync_port.send_add_log_entry.call_args_list
            if call.kwargs["to"] == [leaver_id]
        }
        steps = _ledger_rm_steps(dl, leaver_id)
        assert len(steps) == 2, steps
        assert set(steps) <= sent_to_leaver, (
            f"the leaver's replica must receive every step entry (CM-23-004);"
            f" steps={steps}, sent={sent_to_leaver}"
        )

    @pytest.mark.spec("CLP-07-015")
    @pytest.mark.spec("RMB-14-005")
    @pytest.mark.spec("CM-23-026")
    def test_a_refused_step_keeps_none_of_the_closure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """V → D written, D → C refused: the act keeps nothing (CLP-07-015).

        The Leave's own entry and every closure step are one act, so a step
        that will not write takes back the D step and the close_case entry.
        """
        from vultron.core.behaviors.case.nodes.participant.status import (
            CreateParticipantStatusNode,
        )

        original = CreateParticipantStatusNode.update

        def _refuse_closed(node: CreateParticipantStatusNode) -> Status:
            if node._rm_state is RM.CLOSED:
                return py_trees.common.Status.FAILURE
            return original(node)

        monkeypatch.setattr(
            CreateParticipantStatusNode, "update", _refuse_closed
        )
        dl = _make_full_dl()
        _seed_rm(dl, VENDOR_ID, RM.VALID)
        before = _case_file(dl, VENDOR_ID)

        result = _close(
            dl, VENDOR_ID, "https://example.org/activities/leave-vendor"
        )

        assert result.disposition != HandlerDisposition.APPLIED
        assert _latest_rm(dl, VENDOR_ID) == RM.VALID
        assert _case_file(dl, VENDOR_ID) == before
        assert _ledger_shape(dl) == []

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("CM-23-025")
    @pytest.mark.spec("CM-23-026")
    def test_failed_step_commit_leaves_the_case_file_unchanged(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A step entry that cannot be committed takes the act back (AC-3).

        The leaver's participant record and the store's statuses are exactly
        what they were before the Leave, the Leave is not applied, and not
        even its close_case entry is kept: a change with no committed entry
        is not made (CLP-07-013, CLP-07-015).
        """
        dl = _make_full_dl()
        _seed_rm(dl, VENDOR_ID, RM.VALID)
        before = _case_file(dl, VENDOR_ID)
        fail_commits(monkeypatch)

        result = _close(
            dl, VENDOR_ID, "https://example.org/activities/leave-vendor"
        )

        assert result.disposition != HandlerDisposition.APPLIED
        assert _case_file(dl, VENDOR_ID) == before
        assert _latest_rm(dl, VENDOR_ID) == RM.VALID
        assert _case_ledger(dl) == []

    @pytest.mark.spec("CLP-07-015")
    @pytest.mark.spec("CM-23-025")
    def test_a_later_step_failing_takes_back_the_committed_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """V → D commits, D → C does not: the act keeps neither step."""

        calls = fail_commits(monkeypatch, allowed=1)
        dl = _make_full_dl()
        _seed_rm(dl, VENDOR_ID, RM.VALID)
        before = _participant_rm_states(dl, VENDOR_ID)

        _close(dl, VENDOR_ID, "https://example.org/activities/leave-vendor")

        assert _participant_rm_states(dl, VENDOR_ID) == before
        assert _ledger_shape(dl) == []
        assert all(dl.read(status_id) is None for status_id in calls)

    @pytest.mark.spec("CM-23-026")
    def test_a_redelivered_leave_completes_the_withdrawn_closure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The Leave is not lost: a redelivery walks the closure again."""
        dl = _make_full_dl()
        with monkeypatch.context() as patch:
            fail_commits(patch)
            _close(
                dl, VENDOR_ID, "https://example.org/activities/leave-vendor"
            )

        result = _redeliver_close(
            dl, "https://example.org/activities/leave-vendor"
        )

        assert result.disposition == HandlerDisposition.APPLIED
        assert _latest_rm(dl, VENDOR_ID) == RM.CLOSED
        assert _ledger_rm_steps(dl, VENDOR_ID)

    @pytest.mark.spec("CM-23-025")
    def test_crash_in_step_commit_is_an_internal_error_not_a_warning(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A refused commit fails the node; a bug in the commit raises.

        The commit runs in the act's own tree, so a crash in it is the
        act's internal error: the received verdict does not log it as a
        WARNING and report the closure as applied (CONCERN-3019, #6552).
        """
        dl = _make_full_dl()
        fail_commits(
            monkeypatch,
            raises=RuntimeError("simulated crash in the step commit"),
        )

        before = _case_file(dl, VENDOR_ID)
        with pytest.raises(VultronBTInternalError, match="simulated crash"):
            _close(
                dl, VENDOR_ID, "https://example.org/activities/leave-vendor"
            )

        assert _case_file(dl, VENDOR_ID) == before, (
            "a crashed commit records nothing, so its step is taken back too"
        )

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("CM-23-025")
    def test_a_raise_while_building_a_step_entry_takes_the_steps_back(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Any raise part-way through the commits takes the act back.

        The V -> D entry commits; building the D -> C activity then raises.
        The fault propagates, and the act keeps neither step nor any entry
        (CLP-07-015), rather than leave a step the ledger lacks.
        """
        original = TriggerActivityAdapter.record_participant_status_added
        built: list[str] = []

        def _raise_on_second(
            self: TriggerActivityAdapter, *args: Any, **kwargs: Any
        ) -> tuple[str, str]:
            built.append(kwargs["status"].id_)
            if len(built) == 2:
                raise RuntimeError("simulated factory fault")
            return original(self, *args, **kwargs)

        monkeypatch.setattr(
            TriggerActivityAdapter,
            "record_participant_status_added",
            _raise_on_second,
        )
        dl = _make_full_dl()
        _seed_rm(dl, VENDOR_ID, RM.VALID)
        before = _participant_rm_states(dl, VENDOR_ID)

        with pytest.raises(Exception, match="simulated factory fault"):
            _close(
                dl, VENDOR_ID, "https://example.org/activities/leave-vendor"
            )

        assert _participant_rm_states(dl, VENDOR_ID) == before
        assert _ledger_shape(dl) == []
        assert all(dl.read(status_id) is None for status_id in built)


class TestTheBoundaryIsTheCaseManagersOwnClosure:
    """CM-23-002 step 2: the closure's last entry is the CASE_MANAGER's own.

    The ``Leave`` is recorded as received (``close_case``); the CASE_MANAGER's
    own status entry reaching ``RM.CLOSED`` follows as its own act, and it is
    the owner-close write boundary (CM-23-013).  No entry marks the closure
    itself (ADR-0152), and none poses as an act the Case Owner did not send.
    """

    @staticmethod
    def _boundary(dl: SqliteDataLayer) -> CaseLedgerEntry:
        (entry,) = [e for e in _case_ledger(dl) if _is_boundary(e)]
        return entry

    @pytest.mark.spec("CLP-07-013")
    @pytest.mark.spec("CM-23-005")
    def test_the_boundary_is_the_case_managers_own_status(self) -> None:
        dl = _make_full_dl()
        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        entry = self._boundary(dl)
        snapshot = entry.payload_snapshot
        assert entry.semantic_type == _STATUS
        assert snapshot["type"] == "Add"
        assert snapshot["actor"] == CASE_ACTOR_ID
        assert snapshot["object"]["attributedTo"] == CASE_ACTOR_ID
        assert snapshot["object"]["rmState"] == RM.CLOSED.value

    @pytest.mark.spec("CLP-07-013")
    def test_the_boundary_follows_the_leaves_own_entry(self) -> None:
        dl = _make_full_dl()
        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        ledger = _case_ledger(dl)
        types = [e.semantic_type for e in ledger]
        assert types.index("close_case") < ledger.index(self._boundary(dl))
        assert _boundary_is_last(dl)

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("RSH-08-004")
    def test_a_replica_closes_the_case_manager_from_the_boundary(self) -> None:
        """A replica copies the CASE_MANAGER's closure from the boundary
        entry, as it copies any status entry (CM-23-016)."""
        manager = _make_full_dl()
        replica = _replica_of(manager)
        _close(manager, OWNER_ID, "https://example.org/activities/leave-owner")
        *before, boundary = _case_ledger(manager)
        assert _is_boundary(boundary)
        _deliver(replica, before)
        assert _latest_rm(replica, CASE_ACTOR_ID) != RM.CLOSED

        _deliver(replica, [boundary])

        assert replica.read(boundary.id_) is not None
        assert _latest_rm(replica, CASE_ACTOR_ID) == RM.CLOSED

    @pytest.mark.spec("CM-23-002")
    def test_a_close_with_no_factory_raises_rather_than_half_closing(
        self,
    ) -> None:
        """No trigger-activity factory is a wiring fault, not a non-owner Leave.

        A FAILURE would send the owner arm's Selector down the non-owner path
        and report a half-closed case as SUCCESS.
        """
        dl = _make_full_dl()
        with pytest.raises(VultronBTInternalError):
            run_in_act(
                CloseCaseReceivedUseCase(
                    dl=dl,
                    request=_make_close_case_event(sender_actor_id=OWNER_ID),
                    sync_port=SyncActivityAdapter(dl),
                    wire_render_port=As2WireRenderAdapter(),
                )
            )
        assert not _case_is_fully_closed(dl)


class TestReplicaAppliesTheClosureSteps:
    """A replica advances the leaver only by applying the status entries.

    CM-23-022, CM-23-024, CM-23-044: the CASE_MANAGER commits one status
    entry per RM transition it writes for the leaver; the ``close_case`` entry
    changes no RM state; a replica never walks the RM table from its own view
    (#4091).
    """

    @pytest.mark.spec("CM-23-003")
    @pytest.mark.parametrize(
        "leaver_id", [OWNER_ID, VENDOR_ID], ids=["owner", "non-owner"]
    )
    @pytest.mark.spec("CM-23-023")
    def test_replica_closes_the_leaver_from_the_ledger(
        self, leaver_id: str
    ) -> None:
        """Replaying the CASE_MANAGER's ledger closes the leaver on a replica."""
        manager = _make_full_dl()
        _seed_rm(manager, leaver_id, RM.ACCEPTED)
        replica = _replica_of(manager)
        _close(manager, leaver_id, "https://example.org/activities/leave")

        _replay(manager, replica)

        assert _latest_rm(replica, leaver_id) == RM.CLOSED

    @pytest.mark.spec("CM-23-004")
    @pytest.mark.parametrize(
        "leaver_id", [OWNER_ID, VENDOR_ID], ids=["owner", "non-owner"]
    )
    @pytest.mark.spec("CM-23-032")
    def test_leavers_replica_closes_only_from_what_it_is_sent(
        self, leaver_id: str
    ) -> None:
        """The leaver's own replica closes on the CASE_MANAGER's entries only.

        It writes no ``CLOSED`` of its own when it leaves (the sender side
        does not, AC-4 of #4212), so it is still open until the entries the
        CASE_MANAGER sends it arrive.  Those are its ``close_case`` entry and
        its own closure steps; nothing after them, the CASE_MANAGER's own
        closure included, is sent to it (CM-23-004).
        """
        manager = _make_full_dl()
        _seed_rm(manager, leaver_id, RM.VALID)
        replica = _replica_of(manager, leaver_id)
        sync_port = MagicMock(spec=SyncActivityPort)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=manager,
                request=_make_close_case_event(sender_actor_id=leaver_id),
                sync_port=sync_port,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(manager),
            )
        )
        assert _latest_rm(replica, leaver_id) == RM.VALID

        sent = [e for e, to in _announced(sync_port) if leaver_id in to]
        _deliver(replica, sent)

        assert _latest_rm(replica, leaver_id) == RM.CLOSED
        assert _status_history(replica, leaver_id) == _status_history(
            manager, leaver_id
        )
        own_steps = set(_ledger_rm_steps(manager, leaver_id))
        assert sent[0].semantic_type == "close_case"
        assert {e.log_object_id for e in sent[1:]} == own_steps
        last_sent = sent[-1].log_index
        assert _case_ledger(manager)[-1].log_index >= last_sent
        if leaver_id == OWNER_ID:
            # The CASE_MANAGER's steps and the boundary follow, unsent.
            assert not any(_is_boundary(e) for e in sent)
            assert _case_ledger(manager)[-1].log_index > last_sent

    @pytest.mark.spec("CM-23-004")
    def test_an_earlier_leaver_is_sent_nothing_of_the_owner_close(
        self,
    ) -> None:
        """A participant that left first receives no entry of the owner close."""
        manager = _make_full_dl()
        _close(manager, VENDOR_ID, "https://example.org/activities/leave-v")
        sync_port = MagicMock(spec=SyncActivityPort)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=manager,
                request=_make_close_case_event(
                    sender_actor_id=OWNER_ID,
                    activity_id="https://example.org/activities/leave-o",
                ),
                sync_port=sync_port,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(manager),
            )
        )

        sent = _announced(sync_port)
        assert _boundary_is_last(manager)
        # Every participant is closed by then, so the boundary goes to nobody.
        assert not any(_is_boundary(e) for e, _ in sent)
        assert all(VENDOR_ID not in to for _, to in sent), [
            (e.semantic_type, to) for e, to in sent
        ]

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("CM-23-024")
    def test_close_case_entry_alone_changes_no_rm_state(self) -> None:
        """Applying only the close_case entry leaves every RM state as it was."""
        dl = _make_full_dl(store_owner_id=VENDOR_ID)
        _seed_rm(dl, OWNER_ID, RM.VALID)
        before = {a: _status_history(dl, a) for a in (OWNER_ID, VENDOR_ID)}
        entry = _make_close_case_ledger_entry(dl, departing_actor_id=OWNER_ID)

        run_tree(
            BTBridge(datalayer=dl, wire_render_port=As2WireRenderAdapter()),
            tree=create_add_log_entry_tree(
                sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
            ),
            actor_id=VENDOR_ID,
            activity=_make_announce_event(
                entry=entry, sender_actor_id=CASE_ACTOR_ID
            ),
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert dl.read(entry.id_) is not None, "the entry is still stored"
        after = {a: _status_history(dl, a) for a in (OWNER_ID, VENDOR_ID)}
        assert after == before, (
            "a close_case entry must change no participant's RM state"
            " (CM-23-024)"
        )

    @pytest.mark.spec("CM-23-012")
    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("RMB-14-005")
    @pytest.mark.parametrize(
        "leaver_id", [OWNER_ID, VENDOR_ID], ids=["owner", "non-owner"]
    )
    @pytest.mark.parametrize(
        "source",
        [None, RM.RECEIVED, RM.ACCEPTED, RM.VALID],
        ids=["START", "RECEIVED", "ACCEPTED", "VALID"],
    )
    @pytest.mark.spec("CM-23-023")
    @pytest.mark.spec("CM-23-038")
    def test_replica_history_equals_the_case_managers(
        self, leaver_id: str, source: RM | None
    ) -> None:
        """Every closure step the CASE_MANAGER wrote reaches the replica.

        The replica's per-actor status history ends identical to the
        CASE_MANAGER's, status ids included, for every closing actor: a Leave
        from Valid is V → D → C and from Start S → R → C on both (AC-3).
        """
        manager = _make_full_dl()
        if source is not None:
            _seed_rm(manager, leaver_id, source)
        replica = _replica_of(manager)
        _close(manager, leaver_id, "https://example.org/activities/leave")

        _replay(manager, replica)

        closing = [leaver_id] + (
            [CASE_ACTOR_ID] if leaver_id == OWNER_ID else []
        )
        for actor_id in closing:
            assert _status_history(replica, actor_id) == _status_history(
                manager, actor_id
            ), actor_id

    @pytest.mark.spec("RSH-09-006")
    @pytest.mark.spec("CM-23-023")
    def test_replica_refusing_a_step_writes_no_step_of_its_own(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A refused step entry is logged and the replica invents nothing.

        The replica's participant-status effect refuses the CLOSED entry (a
        stand-in for an impossible composite state, RSH-09-006).  It logs a
        WARNING, keeps the steps it did apply, and writes no CLOSED of its
        own: nothing else on the ledger moves the leaver (CM-23-023).
        """
        from types import SimpleNamespace

        from vultron.core.behaviors.sync.nodes import participant_status_effect

        manager = _make_full_dl()
        _seed_rm(manager, VENDOR_ID, RM.VALID)
        replica = _replica_of(manager)
        before = _status_history(replica, VENDOR_ID)
        _close(manager, VENDOR_ID, "https://example.org/activities/leave")
        monkeypatch.setattr(
            participant_status_effect,
            "composite_state_violations",
            lambda rm, _vf, _d: (
                [SimpleNamespace(message="refused for the test")]
                if rm is RM.CLOSED
                else []
            ),
        )

        with caplog.at_level(logging.WARNING):
            for entry in _case_ledger(manager):
                run_tree(
                    BTBridge(
                        datalayer=replica,
                        wire_render_port=As2WireRenderAdapter(),
                    ),
                    tree=create_add_log_entry_tree(
                        sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
                    ),
                    actor_id=VENDOR_ID,
                    activity=_make_announce_event(
                        entry=entry, sender_actor_id=CASE_ACTOR_ID
                    ),
                    sync_port=MagicMock(spec=SyncActivityPort),
                )

        added = [rm for _id, rm in _status_history(replica, VENDOR_ID)][
            len(before) :
        ]
        assert added == [RM.DEFERRED], added
        assert any(
            "impossible composite state" in r.getMessage()
            and r.levelno == logging.WARNING
            for r in caplog.records
        )

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("CM-23-023")
    def test_lagging_replica_writes_no_step_the_ledger_lacks(self) -> None:
        """The #4091 case: the replica still has the leaver at VALID.

        The CASE_MANAGER has the leaver at DEFERRED, so it writes and records
        only D → C.  A replica holding the older VALID status applies that one
        entry: it ends at CLOSED with no DEFERRED step of its own, where a
        table walk from its own view would have written V → D → C.
        """
        manager = _make_full_dl()
        _seed_rm(manager, VENDOR_ID, RM.VALID)
        replica = _replica_of(manager)
        _seed_rm(manager, VENDOR_ID, RM.DEFERRED)
        before = _status_history(replica, VENDOR_ID)
        _close(manager, VENDOR_ID, "https://example.org/activities/leave")

        _replay(manager, replica)

        after = _status_history(replica, VENDOR_ID)
        assert after[: len(before)] == before
        added = after[len(before) :]
        assert [status_id for status_id, _rm in added] == _ledger_rm_steps(
            manager, VENDOR_ID
        )
        assert [rm for _id, rm in added] == [RM.CLOSED], (
            "the replica must write only the step the ledger records,"
            f" not a DEFERRED of its own (#4091); got {added}"
        )


# ---------------------------------------------------------------------------
# CM-23-012: closure is a per-leaver RM write, never a bystander cascade
# ---------------------------------------------------------------------------


class TestClosureRMBoundary:
    """CM-23-012, CM-23-038: a Leave advances only the leaver's RM, through
    ordinary RM transitions (RMB-14-005); owner-close leaves every bystander
    at its prior RM rung."""

    @pytest.mark.spec("RMB-14-004")
    @pytest.mark.spec("RMB-14-005")
    @pytest.mark.parametrize(
        "leaver_id", [OWNER_ID, VENDOR_ID], ids=["owner", "non-owner"]
    )
    @pytest.mark.parametrize(
        "source",
        [RM.RECEIVED, RM.INVALID, RM.ACCEPTED, RM.DEFERRED],
        ids=lambda s: s.name,
    )
    @pytest.mark.spec("CM-23-038")
    def test_leave_from_closable_rung_records_one_transition(
        self, leaver_id: str, source: RM
    ) -> None:
        """A Leave from R, I, A or D records the single transition to CLOSED.

        ``R → C`` is an ordinary RM transition (RMB-14-004), as are ``I → C``,
        ``A → C`` and ``D → C``, so the leaver's history gains exactly one
        CLOSED record and no forced write (RMB-14-005).
        """
        dl = _make_full_dl()
        _seed_rm(dl, leaver_id, source)
        before = _participant_rm_states(dl, leaver_id)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=leaver_id),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        after = _participant_rm_states(dl, leaver_id)
        assert after == [*before, RM.CLOSED], (
            f"Leave from RM.{source.name} must record {source.name} -> CLOSED"
            f" and nothing else (RMB-14-005); rm_states={after}"
        )

    @pytest.mark.spec("RMB-14-005")
    @pytest.mark.spec("VP-02-004")
    @pytest.mark.parametrize(
        "leaver_id", [OWNER_ID, VENDOR_ID], ids=["owner", "non-owner"]
    )
    @pytest.mark.spec("CM-23-038")
    @pytest.mark.spec("RMB-14-009")
    @pytest.mark.spec("RMB-10-002")
    def test_leave_from_valid_is_recorded_through_deferred(
        self, leaver_id: str
    ) -> None:
        """A Leave from VALID records VALID → DEFERRED, then DEFERRED → CLOSED.

        *Valid* has no close edge (VP-02-004), so the closure walks the RM
        table through *Deferred* instead of forcing past it (RMB-14-005).
        """
        dl = _make_full_dl()
        _seed_rm(dl, leaver_id, RM.VALID)
        before = _participant_rm_states(dl, leaver_id)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=leaver_id),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        after = _participant_rm_states(dl, leaver_id)
        assert after == [*before, RM.DEFERRED, RM.CLOSED], (
            "Leave from RM.VALID must be recorded as V -> D -> C"
            f" (RMB-14-005); rm_states={after}"
        )

    @pytest.mark.spec("RMB-14-005")
    @pytest.mark.spec("CM-23-038")
    def test_leave_from_start_receives_then_closes(self) -> None:
        """A leaver still at RM.START records START → RECEIVED → CLOSED.

        ``S → C`` is not in the RM table; the leaver has received the case it
        is leaving, so the closure records the receipt first (RMB-14-005).
        """
        dl = _make_full_dl()
        assert _latest_rm(dl, VENDOR_ID) == RM.START
        before = _participant_rm_states(dl, VENDOR_ID)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=VENDOR_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        after = _participant_rm_states(dl, VENDOR_ID)
        assert after == [*before, RM.RECEIVED, RM.CLOSED], after

    @pytest.mark.spec("CM-23-005")
    @pytest.mark.spec("RMB-14-005")
    @pytest.mark.parametrize(
        ("source", "path"),
        [
            (RM.ACCEPTED, [RM.CLOSED]),
            (RM.VALID, [RM.DEFERRED, RM.CLOSED]),
        ],
        ids=lambda v: v.name if isinstance(v, RM) else None,
    )
    @pytest.mark.spec("CM-23-033")
    def test_case_manager_closure_records_every_rung(
        self, source: RM, path: list[RM]
    ) -> None:
        """Owner Leave records each CASE_MANAGER closure rung on the ledger.

        CM-23-005 requires every CASE_MANAGER RM transition to be a
        ``CaseLedgerEntry``.  A CASE_MANAGER at VALID closes ``V → D → C``
        (RMB-14-005), so both the DEFERRED and the CLOSED status are
        committed, in that order, the CLOSED one the write boundary.
        """
        dl = _make_full_dl()
        _seed_rm(dl, CASE_ACTOR_ID, source)
        before = _case_actor_rm_entry_states(dl)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        after = _case_actor_rm_entry_states(dl)
        assert after[: len(before)] == before
        assert after[len(before) :] == path, (
            f"CASE_MANAGER closure from RM.{source.name} must record"
            f" {[rm.name for rm in path]} (CM-23-005); got {after}"
        )

    @pytest.mark.spec("CM-23-012")
    def test_owner_leave_leaves_bystander_at_prior_rung(self) -> None:
        """Owner Leave must leave a bystander at exactly its prior RM rung.

        Stronger than 'not CLOSED': a vendor seeded at RM.VALID must remain at
        RM.VALID after owner-close — closure does not touch its RM at all.
        """
        dl = _make_full_dl()
        _seed_rm(dl, VENDOR_ID, RM.VALID)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert _latest_rm(dl, VENDOR_ID) == RM.VALID, (
            "Bystander seeded at RM.VALID must retain RM.VALID after owner-close"
            f" (CM-23-012); rm_states={_participant_rm_states(dl, VENDOR_ID)}"
        )

    @pytest.mark.spec("CM-23-012")
    def test_fanout_leaves_bystander_at_prior_rung(self) -> None:
        """Fan-out of a close_case entry for OWNER must leave the replica's own
        VENDOR participant at its prior rung (RM.ACCEPTED), not advance it."""
        dl = _make_full_dl(store_owner_id=VENDOR_ID)
        _seed_rm(dl, VENDOR_ID, RM.ACCEPTED)
        entry = _make_close_case_ledger_entry(dl, departing_actor_id=OWNER_ID)

        event = _make_announce_event(
            entry=entry, sender_actor_id=CASE_ACTOR_ID
        )

        tree = create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        )
        run_tree(
            BTBridge(datalayer=dl, wire_render_port=As2WireRenderAdapter()),
            tree=tree,
            actor_id=VENDOR_ID,
            activity=event,
            sync_port=MagicMock(spec=SyncActivityPort),
        )

        assert _latest_rm(dl, VENDOR_ID) == RM.ACCEPTED, (
            "Fan-out of OWNER's close must leave VENDOR at RM.ACCEPTED"
            f" (CM-23-012); rm_states={_participant_rm_states(dl, VENDOR_ID)}"
        )


# ---------------------------------------------------------------------------
# CM-23-011: owner close is refused, with a Refuse, while an embargo is live
# ---------------------------------------------------------------------------


def _seed_active_embargo(
    dl: SqliteDataLayer, em_state: EM = EM.ACTIVE
) -> None:
    """Give CASE_ID a live embargo whose register derives EM *em_state*.

    ``EM.ACTIVE`` holds one embargo in force; ``EM.REVISE`` adds an open
    revision proposal on top of it.
    """
    case = dl.read_case(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    # Hold the record too: a case never names an embargo its own store
    # cannot read (EMB-18-003).
    embargo = make(
        EmbargoEvent,
        id_=f"{CASE_ID}/embargo_events/e1",
        context=CASE_ID,
        end_time=days_from_now(45),
    )
    dl.save(embargo)
    activate(case, embargo)
    if em_state == EM.REVISE:
        revision = make(
            EmbargoEvent,
            id_=f"{CASE_ID}/embargo_events/e2",
            context=CASE_ID,
            end_time=days_from_now(60),
        )
        dl.save(revision)
        propose(case, revision)
    assert case.em_state == em_state
    dl.save(case)
    write_consent_rows(dl, case)


def _terminate_embargo(dl: SqliteDataLayer) -> None:
    """Terminate the active embargo, so EM derives EXITED (normal teardown)."""
    case = dl.read_case(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    terminate(case)
    dl.save(case)


def _case_is_fully_closed(dl: SqliteDataLayer) -> bool:
    """The case's ledger holds the CASE_MANAGER's own RM.CLOSED entry."""
    return ledger_records_full_closure(_case_ledger(dl), CASE_ACTOR_ID)


class TestOwnerLeaveDuringActiveEmbargo:
    """CM-23-011: owner Leave while an embargo is live is refused, not closed."""

    @pytest.mark.parametrize("em_state", [EM.ACTIVE, EM.REVISE])
    @pytest.mark.spec("CM-23-034")
    def test_owner_leave_during_embargo_runs_no_closure(
        self, em_state: EM
    ) -> None:
        """Owner Leave under an active/revise embargo advances no one to
        RM.CLOSED, so the case is not fully closed (AC-1)."""
        dl = _make_full_dl()
        _seed_active_embargo(dl, em_state=em_state)

        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        # HP-01-003: a refused close is a refusal, not "processed".
        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "embargo" in result.reason

        assert RM.CLOSED not in _participant_rm_states(dl, OWNER_ID), (
            "Owner must NOT reach RM.CLOSED while an embargo is live"
            f" (CM-23-011); rm_states={_participant_rm_states(dl, OWNER_ID)}"
        )
        assert RM.CLOSED not in _participant_rm_states(dl, CASE_ACTOR_ID), (
            "CaseActor must NOT reach RM.CLOSED while an embargo is live"
            " (CM-23-011)"
        )
        assert not _case_is_fully_closed(dl), (
            "The case must not close while embargoed (CM-23-011)"
        )

    @pytest.mark.spec("HP-01-003")
    def test_owner_leave_during_embargo_is_refused_for_the_guards_reason(
        self,
    ) -> None:
        """The runner reads the close's refusal from the failing guard, with
        the tree's label ahead of it; no handler reading decides it
        (ADR-0195)."""
        dl = _make_full_dl()
        _seed_active_embargo(dl, em_state=EM.ACTIVE)

        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason == (
            f"CloseCaseBT: close of case '{CASE_ID}' refused: its embargo is"
            f" active; the Case Owner '{OWNER_ID}' must terminate the embargo"
            " first, then send Leave again (CM-23-011)"
        )

    @pytest.mark.spec("HP-01-003")
    def test_a_run_failing_before_the_close_is_refused_for_its_leaf(
        self,
    ) -> None:
        """A run that fails at intake, before the close arm runs, is refused
        for the failing node's reason; no handler reading names the close
        that never ran (ADR-0195)."""
        dl = _make_full_dl()
        event = _make_close_case_event(sender_actor_id=OWNER_ID).model_copy(
            update={"received_evidence": None}
        )

        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=event,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason == (
            f"CloseCaseBT: activity '{event.activity_id}' carries no"
            " received body to record (VM-08-002, ARCH-15-001)"
        )

    @pytest.mark.spec("CM-23-011")
    @pytest.mark.spec("CLP-02-005")
    @pytest.mark.spec("CLP-05-001")
    def test_owner_leave_during_embargo_sends_refuse_to_owner(self) -> None:
        """The refusal is answered with the refusal notice, a ``Refuse`` of
        the Leave, addressed back to the owner (CM-23-011, ADR-0196).

        It is the factory's standard notice, so exactly one is queued: the
        Leave inline, threaded by ``inReplyTo``, the guard's reason in
        ``summary`` (CLP-05-001)."""
        dl = _make_full_dl()
        _seed_active_embargo(dl, em_state=EM.ACTIVE)
        request = _make_close_case_event(sender_actor_id=OWNER_ID)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=request,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        outbox = dl.outbox_list()
        assert len(outbox) == 1, (
            f"Exactly one activity (the Refuse) must be queued; outbox={outbox}"
        )
        refuse = dl.read(outbox[0])
        assert refuse is not None, (
            "the Refuse must be readable from the outbox"
        )
        assert getattr(refuse, "type_", None) == "Refuse", (
            f"A refused close must be a Refuse (CM-23-011, ADR-0196);"
            f" got type_={getattr(refuse, 'type_', None)}"
        )
        assert getattr(refuse, "to", None) == [OWNER_ID], (
            f"the Refuse must be addressed to the owner alone;"
            f" to={getattr(refuse, 'to', None)}"
        )
        assert getattr(refuse, "in_reply_to", None) == request.activity_id
        inner = getattr(refuse, "object_", None)
        assert getattr(inner, "type_", None) == "Leave", (
            "the Refuse must refuse the Leave activity itself"
        )
        assert getattr(inner, "id_", None) == request.activity_id
        assert "embargo is active" in (getattr(refuse, "summary", "") or "")
        assert "CM-23-011" in (getattr(refuse, "summary", "") or "")

    @pytest.mark.spec("CM-23-035")
    @pytest.mark.spec("CM-23-037")
    def test_refused_owner_leave_commits_nothing_and_keeps_the_embargo(
        self,
    ) -> None:
        """The refusal commits no close_case entry and ends no embargo."""
        dl = _make_full_dl()
        _seed_active_embargo(dl, em_state=EM.ACTIVE)

        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "embargo" in result.reason
        assert _case_ledger(dl) == [], (
            "A refused owner-close commits no close_case entry (CM-23-035)"
        )
        case = dl.read_case(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.em_state == EM.ACTIVE, (
            "Refusing the close leaves the embargo active (CM-23-037)"
        )

    @pytest.mark.spec("CM-23-036")
    def test_close_proceeds_after_embargo_terminated(self) -> None:
        """After the embargo is terminated, re-issuing the owner Leave runs the
        full CM-23-002 closure sequence (AC-3)."""
        dl = _make_full_dl()
        _seed_active_embargo(dl, em_state=EM.ACTIVE)

        # First close: refused while embargoed.
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )
        assert RM.CLOSED not in _participant_rm_states(dl, OWNER_ID)
        assert not _case_is_fully_closed(dl)

        # Terminate the embargo, then re-issue the same close.
        _terminate_embargo(dl)
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert RM.CLOSED in _participant_rm_states(dl, OWNER_ID), (
            "After embargo termination the owner close must proceed to"
            f" RM.CLOSED (CM-23-011/CM-23-002);"
            f" rm_states={_participant_rm_states(dl, OWNER_ID)}"
        )
        assert RM.CLOSED in _participant_rm_states(dl, CASE_ACTOR_ID), (
            "After embargo termination the CaseActor must reach RM.CLOSED"
        )
        assert _case_is_fully_closed(dl), (
            "After embargo termination the case must close"
        )

    @pytest.mark.spec("CM-23-034")
    def test_owner_close_not_closed_when_refuse_emit_cannot_run(self) -> None:
        """If the refusal notice cannot be sent (no trigger_activity port),
        the embargoed owner close must still NOT close the case.

        Guards the structural invariant: the notice is a refusal effect, run
        only after the guard has refused, and its failure never changes the
        verdict, so it can never fall through into closing an embargoed case
        (CM-23-011, CLP-10-022).
        """
        dl = _make_full_dl()
        _seed_active_embargo(dl, em_state=EM.ACTIVE)

        # No trigger_activity port → the refusal notice cannot be sent.
        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=None,
            )
        )
        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "embargo" in result.reason

        assert RM.CLOSED not in _participant_rm_states(dl, OWNER_ID), (
            "Owner must NOT reach RM.CLOSED when the notice could not be sent"
            f" (CM-23-011); rm_states={_participant_rm_states(dl, OWNER_ID)}"
        )
        assert RM.CLOSED not in _participant_rm_states(dl, CASE_ACTOR_ID), (
            "CaseActor must NOT reach RM.CLOSED when the notice fails"
        )
        assert not _case_is_fully_closed(dl), (
            "The case must not close when the notice fails"
        )


class TestOwnerCloseRefusalIsCaseManagerGated:
    """The CM-23-011 refusal is sent only at the CASE_MANAGER (BT-17-001, #3825).

    A participant cc'd on the owner's Leave while an embargo is live must not
    answer it as itself — the ungated-emit defect of #3752 / #3751 and #3825.
    The path stage refuses the copy at a replica, before anything is sent.
    """

    @pytest.mark.spec("BT-17-001")
    @pytest.mark.spec("CM-23-011")
    @pytest.mark.spec("HP-01-005")
    def test_non_manager_replica_emits_no_refuse_during_embargo(self) -> None:
        """A non-manager replica answers nothing: no Refuse is queued.

        Runs the receive tree in the VENDOR's own store (``store_owner_id``)
        and as the VENDOR actor (``receiving_actor_id``), so the executing
        actor does not hold ``CVDRole.CASE_MANAGER``.  A copy of the Case
        Owner's Leave arrives while an embargo is live.  Before #3825 this
        emitted a ``Reject(Leave)``; it must send nothing.  The replica's
        sender guard admits only the CASE_MANAGER, so it refuses this copy
        before the gate; the gate itself is pinned by
        ``test_non_manager_replica_refuses_a_leave_from_the_case_manager``.
        """
        dl = _make_full_dl(store_owner_id=VENDOR_ID)
        _seed_active_embargo(dl, em_state=EM.ACTIVE)

        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(
                    sender_actor_id=OWNER_ID, receiving_actor_id=VENDOR_ID
                ),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert dl.outbox_list() == [], (
            "a non-CASE_MANAGER replica must send nothing when it"
            " receives a copy of the owner's Leave during a live embargo"
            f" (BT-17-001, CM-23-011, #3825); outbox={dl.outbox_list()}"
        )

    @pytest.mark.spec("BT-17-001")
    @pytest.mark.spec("CM-23-011")
    def test_non_manager_replica_closes_nothing_during_embargo(self) -> None:
        """The replica also writes no closure state and no closure entry.

        The whole close is CASE_MANAGER business; a replica
        archives the Leave and takes any resulting closure from the ledger
        fan-out (RSH-08-003, CLP-10-001).
        """
        dl = _make_full_dl(store_owner_id=VENDOR_ID)
        _seed_active_embargo(dl, em_state=EM.ACTIVE)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(
                    sender_actor_id=OWNER_ID, receiving_actor_id=VENDOR_ID
                ),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert RM.CLOSED not in _participant_rm_states(dl, OWNER_ID)
        assert not _case_is_fully_closed(dl)

    @pytest.mark.spec("HP-01-005")
    def test_non_manager_replica_refuses_a_leave_from_the_case_manager(
        self,
    ) -> None:
        """A Leave the sender guard admits at a replica is still refused.

        The Case Owner's Leave above never reaches the gate: the replica's
        sender guard admits only the CASE_MANAGER.  A Leave from the
        CASE_MANAGER passes that guard, and the gated close step
        then does nothing at a replica, so the replica reports the
        misaddressed Leave as a refusal, never as applied (HP-01-005).
        """
        dl = _make_full_dl(store_owner_id=VENDOR_ID)
        rm_before = _participant_rm_states(dl, CASE_ACTOR_ID)

        result = run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                request=_make_close_case_event(
                    sender_actor_id=CASE_ACTOR_ID, receiving_actor_id=VENDOR_ID
                ),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "not the CASE_MANAGER" in result.reason
        assert dl.outbox_list() == []
        assert dl.list_objects("CaseLedgerEntry") == []
        assert _participant_rm_states(dl, CASE_ACTOR_ID) == rm_before


def _case_actor_rm_entry_states(dl: SqliteDataLayer) -> list[RM]:
    """Return the CaseActor's RM states as recorded on the ledger, in order."""
    entries = sorted(
        (
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
            and e.context == CASE_ID
            and e.semantic_type == "add_participant_status_to_participant"
            and (e.payload_snapshot or {})
            .get("object", {})
            .get("attributedTo")
            == CASE_ACTOR_ID
        ),
        key=lambda e: e.log_index,
    )
    return [
        RM(e.payload_snapshot["object"]["rmState"])
        for e in entries
        if e.payload_snapshot["object"].get("rmState")
    ]


def _case_actor_rm_closed_entries(dl: SqliteDataLayer) -> list:
    """Return the ledger entries recording the CaseActor's own RM.CLOSED."""
    from vultron.core.models.case_ledger_entry import CaseLedgerEntry

    return [
        e
        for e in dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry)
        and getattr(e, "context", None) == CASE_ID
        and getattr(e, "semantic_type", None)
        == "add_participant_status_to_participant"
        and (e.payload_snapshot or {}).get("object", {}).get("attributedTo")
        == CASE_ACTOR_ID
        and str(
            (e.payload_snapshot or {}).get("object", {}).get("rmState", "")
        ).endswith("CLOSED")
    ]


class TestCaseActorRMClosedRecordingFailsClosed:
    """The CaseActor's own RM.CLOSED is not written unless it is recorded.

    ``CommitRMClosureEntriesNode`` records CM-23-002 step 2 (advance the
    CASE_MANAGER), whose RM.CLOSED entry is the write boundary.  A step whose
    entry does not commit fails the node and the act, which keeps none of
    the closure, so the CASE_MANAGER's store never holds a closure its
    ledger lacks (CLP-07-013, CLP-07-015).  The case is then not fully
    closed, and the non-owner arm's own role check keeps the enclosing
    Selector from closing the owner as an ordinary leaver.
    """

    @staticmethod
    def _fail_case_actor_commits(
        monkeypatch: MonkeyPatch, dl: SqliteDataLayer
    ) -> None:
        """Fail only the commits of the CaseActor's own closure steps."""

        def _case_actors(kwargs: dict) -> bool:
            status = dl.read(kwargs["object_id"])
            return (
                isinstance(status, ParticipantStatus)
                and status.attributed_to == CASE_ACTOR_ID
            )

        fail_commits(monkeypatch, when=_case_actors)

    @pytest.fixture
    def rm_closed_node_without_port(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Blind only the RM closure recording nodes to the trigger port."""
        from vultron.core.behaviors.case.nodes.leave.record import (
            CommitRMClosureEntriesNode,
        )

        original = CommitRMClosureEntriesNode.initialise

        def _initialise_without_port(node: CommitRMClosureEntriesNode) -> None:
            original(node)
            node.trigger_activity_factory = None

        monkeypatch.setattr(
            CommitRMClosureEntriesNode,
            "initialise",
            _initialise_without_port,
        )

    @pytest.mark.spec("CM-23-005")
    @pytest.mark.spec("CLP-07-013")
    def test_failed_commit_leaves_the_case_actor_unchanged(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """AC-3: the CaseActor's record is as it was, and the case stays open."""
        dl = _make_full_dl()
        before = _case_file(dl, CASE_ACTOR_ID)
        self._fail_case_actor_commits(monkeypatch, dl)

        result = _close(
            dl, OWNER_ID, "https://example.org/activities/leave-owner"
        )

        assert result.disposition != HandlerDisposition.APPLIED, (
            "a closure the ledger cannot record is not reported as applied"
        )
        assert "could not commit" in (result.reason or ""), (
            "the verdict names the failed commit, not the role check"
            f" (got {result.reason!r})"
        )
        assert _case_file(dl, CASE_ACTOR_ID) == before
        assert RM.CLOSED not in _participant_rm_states(dl, CASE_ACTOR_ID)
        assert not _case_actor_rm_closed_entries(dl)
        assert not _case_is_fully_closed(dl), (
            "the owner arm stops before the CASE_MANAGER closes (CM-23-002)"
        )

    @pytest.mark.spec("CM-23-005")
    @pytest.mark.spec("CLP-07-015")
    def test_failed_commit_keeps_none_of_the_owners_steps(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The owner's steps and the CaseActor's are one act: none stays."""
        dl = _make_full_dl()
        self._fail_case_actor_commits(monkeypatch, dl)

        _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        assert _latest_rm(dl, OWNER_ID) != RM.CLOSED
        assert not _ledger_rm_steps(dl, OWNER_ID)
        assert _case_ledger(dl) == []

    @pytest.mark.spec("CM-23-002")
    def test_a_redelivered_owner_leave_completes_the_closure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The failed closure heals on redelivery, through the owner arm."""
        dl = _make_full_dl()
        with monkeypatch.context() as patch:
            self._fail_case_actor_commits(patch, dl)
            _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        result = _redeliver_close(
            dl, "https://example.org/activities/leave-owner"
        )

        assert result.disposition == HandlerDisposition.APPLIED
        assert _case_actor_rm_closed_entries(dl)
        assert _case_is_fully_closed(dl)

    @pytest.mark.spec("CM-23-014")
    @pytest.mark.spec("CLP-07-015")
    def test_a_failed_closure_keeps_no_invite_expiry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Settling runs before the closure steps, but it is part of the same
        act: a closure step that does not commit keeps none of the expiries,
        and the redelivered Leave expires each Invite exactly once."""
        dl = _make_full_dl()
        embargo_id = _seed_pending_invite(dl)
        with monkeypatch.context() as patch:
            self._fail_case_actor_commits(patch, dl)
            _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        assert (
            _consent(dl, VENDOR_ID, embargo_id) == EmbargoConsentState.INVITED
        )
        assert not _expiry_entries(dl)

        result = _redeliver_close(
            dl, "https://example.org/activities/leave-owner"
        )

        assert result.disposition == HandlerDisposition.APPLIED
        assert (
            _consent(dl, VENDOR_ID, embargo_id)
            == EmbargoConsentState.TIMED_OUT
        )
        assert len(_expiry_entries(dl)) == 1
        assert _boundary_is_last(dl)

    @pytest.mark.spec("CM-23-002")
    @pytest.mark.spec("CM-23-050")
    def test_a_closed_owners_leave_closes_the_open_case(self) -> None:
        """A Case Owner whose own closure is recorded on a case that is not
        fully closed is not repeating its Leave: the Leave closes the case
        (CM-23-018 exception), committing only the steps still owed."""
        dl = _make_full_dl()
        _seed_rm(dl, OWNER_ID, RM.CLOSED)

        result = _close(
            dl, OWNER_ID, "https://example.org/activities/leave-owner"
        )

        assert result.disposition == HandlerDisposition.APPLIED
        assert not _ledger_rm_steps(dl, OWNER_ID), (
            "the owner already holds RM.CLOSED, so no step of its is owed"
        )
        assert _case_actor_rm_closed_entries(dl)
        assert _case_is_fully_closed(dl)

    @pytest.mark.spec("CM-23-005")
    @pytest.mark.spec("ARCH-15-001")
    def test_missing_port_raises_and_writes_nothing(
        self, rm_closed_node_without_port: None
    ) -> None:
        """No TriggerActivityPort is a wiring fault: raise, keep no step."""
        dl = _make_full_dl()
        before = _case_file(dl, OWNER_ID)

        with pytest.raises(VultronBTInternalError):
            _close(dl, OWNER_ID, "https://example.org/activities/leave-owner")

        assert _case_file(dl, OWNER_ID) == before
        assert not _case_is_fully_closed(dl)


class TestCaseActorRMClosedRecordingIsRoleGated:
    """Only the CASE_MANAGER authors the canonical RM.CLOSED entry (CLP-09-001).

    The receive tree passes ``receiving_actor_id`` straight through as the
    node's ``case_actor_id``, so without a role check the node's authority would
    rest on addressing alone — ``SvcLeaveCaseUseCase`` happening to address the
    Leave only to ``case_manager_id``. ``DeclineForeignLedgerCommitNode`` inside
    the commit tree does not close that gap: it is a store-consistency guard,
    not an authority check (ARCH-24-005), and on a container co-hosting the
    CaseActor with another actor it resolves a store for the co-hosted actor and
    reports "not foreign".
    """

    @pytest.mark.spec("CLP-09-001")
    @pytest.mark.spec("VP-17-001")
    def test_non_case_manager_receiver_commits_no_canonical_entry(
        self,
    ) -> None:
        """A receiver without the CASE_MANAGER role authors nothing."""
        dl = _make_full_dl()
        case = dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        participant = dl.read(case.actor_participant_index[CASE_ACTOR_ID])
        assert isinstance(participant, CaseParticipant)
        participant.case_roles = [CVDRole.VENDOR]
        dl.save(participant)

        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert not _case_actor_rm_closed_entries(dl), (
            "a receiver that does not hold CVDRole.CASE_MANAGER must not mint a"
            " canonical add_participant_status_to_participant entry (CLP-09-001,"
            " BT-17-005/006)"
        )

    @pytest.mark.spec("CM-23-005")
    def test_case_manager_receiver_still_commits_the_entry(self) -> None:
        """Control: the gate does not block the CASE_MANAGER itself."""
        dl = _make_full_dl()
        run_in_act(
            CloseCaseReceivedUseCase(
                dl=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                request=_make_close_case_event(sender_actor_id=OWNER_ID),
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert _case_actor_rm_closed_entries(dl), (
            "the CASE_MANAGER must still record its own RM.CLOSED (CM-23-005)"
            " — the role gate must not suppress the entry it exists to protect"
        )
