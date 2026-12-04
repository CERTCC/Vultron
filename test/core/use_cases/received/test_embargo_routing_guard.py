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
"""Unit tests for embargo received use-case CaseActor ledger routing.

Pins the pre-flight guard (CLP-10-003):
- InviteToEmbargoOnCaseReceivedUseCase: only CaseActor writes a ledger entry.
- AcceptInviteToEmbargoOnCaseReceivedUseCase: only CaseActor writes a ledger
  entry.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from test.support.act_runner import run_in_act
from test.support.embargo_register import (
    activate,
    propose,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.use_cases.received.embargo import (
    AcceptInviteToEmbargoOnCaseReceivedUseCase,
    InviteToEmbargoOnCaseReceivedUseCase,
    TerminateEmbargoOnCaseReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    em_accept_embargo_activity,
    em_propose_embargo_activity,
    terminate_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Accept
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_embargo_case(
    case_id: str,
    author_id: str,
    case_actor_id: str,
) -> tuple[
    SqliteDataLayer, VultronService, as_VulnerabilityCase, as_EmbargoEvent
]:
    """Return (dl, case_actor, case, embargo) ready for routing tests."""
    # The case actor holds the canonical ledger these routing tests assert on,
    # and it is the receiving actor for the on-path cases, so this is its store.
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=case_actor_id)

    case_actor = make(
        VultronService,
        id_=case_actor_id,
        name=f"CaseActor for {case_id}",
        attributed_to=author_id,
        context=case_id,
    )
    dl.create(case_actor)

    case = make(
        as_VulnerabilityCase,
        id_=case_id,
        name="Embargo Routing Test",
        attributed_to=author_id,
    )
    p1_id = f"{case_id}/participants/p1"
    case.actor_participant_index[author_id] = p1_id
    # The author owns the case, so it may terminate the embargo (ADR-0115).
    p1 = make(
        as_CaseParticipant,
        id_=p1_id,
        context=case_id,
        attributed_to=author_id,
        case_roles=[CVDRole.CASE_OWNER],
    )
    dl.create(p1)
    case.case_participants.append(p1_id)

    cm_participant = make(
        as_CaseParticipant,
        id_=f"{case_id}/participants/cm",
        attributed_to=case_actor_id,
        context=case_id,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    dl.create(cm_participant)
    case.case_participants.append(cm_participant.id_)
    case.actor_participant_index[case_actor_id] = cm_participant.id_
    dl.save(case)

    embargo = make(
        as_EmbargoEvent,
        id_=f"{case_id}/embargo_events/e1",
        content="Routing test embargo",
        context=case_id,
        end_time=days_from_now(45),
    )
    dl.create(embargo)

    return dl, case_actor, case, embargo


def _ledger_semantic_types(dl: SqliteDataLayer) -> list[str]:
    return [
        getattr(e, "semantic_type", "")
        for e in dl.list_objects("CaseLedgerEntry")
    ]


# ---------------------------------------------------------------------------
# Tests: InviteToEmbargoOnCaseReceivedUseCase
# ---------------------------------------------------------------------------


class TestInviteToEmbargoRoutingGuard:
    """Pre-flight guard for InviteToEmbargoOnCaseReceivedUseCase."""

    AUTHOR_ID = "https://example.org/actors/coord-invite"
    CASE_ID = "https://example.org/cases/c-invite-em"
    CASE_ACTOR_ID = f"{CASE_ID}/actor"
    INVITEE_ID = "https://example.org/actors/invitee-em"

    def _setup(
        self,
    ) -> tuple[
        SqliteDataLayer, VultronService, VulnerabilityCase, EmbargoEvent
    ]:
        return _make_embargo_case(
            self.CASE_ID, self.AUTHOR_ID, self.CASE_ACTOR_ID
        )

    def test_absent_stamp_uses_store_owner_invite_to_embargo(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """When receiving_actor_id is absent the store owner processes the invite.

        Absent-stamp path (CLP-10-005): resolve_receiving_actor_id falls back to
        dl.actor_id (CASE_ACTOR_ID), so the guarded commit fires and the
        ``invite_to_embargo_on_case`` ledger entry IS written.
        """
        dl, _case_actor, _case, embargo = self._setup()

        proposal = em_propose_embargo_activity(
            embargo,
            context=self.CASE_ID,
            actor=self.AUTHOR_ID,
            to=[self.CASE_ACTOR_ID],
            id_=f"{self.CASE_ID}/proposals/nostamp",
            at=authored_at(),
        )
        dl.create(proposal)

        event = make_payload(proposal, receiving_actor_id=None, at=dl)
        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        semantic_types = _ledger_semantic_types(dl)
        assert "invite_to_embargo_on_case" in semantic_types, (
            "Store-owner fallback (CaseActor) MUST write an"
            " invite_to_embargo_on_case ledger entry when receiving_actor_id"
            f" is absent; found: {semantic_types}"
        )

    def test_caseactor_commits_invite_to_embargo_ledger_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Guarded commit fires when receiving_actor_id == case_actor_id.

        Per CLP-09-001: the CaseActor MUST commit a canonical ledger entry.
        """
        dl, _case_actor, _case, embargo = self._setup()

        proposal = em_propose_embargo_activity(
            embargo,
            context=self.CASE_ID,
            actor=self.AUTHOR_ID,
            to=[self.CASE_ACTOR_ID],
            id_=f"{self.CASE_ID}/proposals/1",
            at=authored_at(),
        )
        dl.create(proposal)

        event = make_payload(
            proposal, receiving_actor_id=self.CASE_ACTOR_ID, at=dl
        )
        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        semantic_types = _ledger_semantic_types(dl)
        assert "invite_to_embargo_on_case" in semantic_types, (
            "Expected CaseLedgerEntry with semantic_type='invite_to_embargo_on_case';"
            f" found: {semantic_types}"
        )

    def test_non_caseactor_does_not_commit_invite_ledger_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Guarded commit does NOT fire when receiving_actor_id != case_actor_id.

        Per CLP-10-003: the invitee (non-CaseActor) must skip the commit.
        """
        dl, _case_actor, _case, embargo = self._setup()

        # The invitee's replica takes the Invite from the CASE_MANAGER, which
        # relays the author's proposal (ADR-0115).
        proposal = em_propose_embargo_activity(
            embargo,
            context=self.CASE_ID,
            actor=self.CASE_ACTOR_ID,
            attributed_to=self.AUTHOR_ID,
            to=[self.INVITEE_ID],
            id_=f"{self.CASE_ID}/proposals/1",
            at=authored_at(),
        )
        # The invitee holds its own replica of the case.
        replica = SqliteDataLayer(
            "sqlite:///:memory:", actor_id=self.INVITEE_ID
        )
        for obj_id in [
            _case.id_,
            embargo.id_,
            *(str(p) for p in _case.case_participants),
            *(str(p) for p in _case.actor_participant_index.values()),
        ]:
            obj = dl.read(obj_id)
            if obj is not None and replica.read(obj_id) is None:
                replica.create(obj)
        dl = replica
        dl.create(proposal)

        event = make_payload(
            proposal, receiving_actor_id=self.INVITEE_ID, at=dl
        )
        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        assert result.disposition is not HandlerDisposition.REFUSED, (
            "the Invite must reach the tree, so the absent entry is the"
            f" guard's doing: {result.reason}"
        )
        semantic_types = _ledger_semantic_types(dl)
        assert "invite_to_embargo_on_case" not in semantic_types, (
            "Non-CaseActor (invitee) must NOT write an invite_to_embargo_on_case"
            f" ledger entry; found: {semantic_types}"
        )


# ---------------------------------------------------------------------------
# Tests: AcceptInviteToEmbargoOnCaseReceivedUseCase
# ---------------------------------------------------------------------------


class TestAcceptInviteToEmbargoRoutingGuard:
    """Pre-flight guard for AcceptInviteToEmbargoOnCaseReceivedUseCase."""

    COORD_ID = "https://example.org/actors/coord-accept"
    CASE_ID = "https://example.org/cases/c-accept-em"
    CASE_ACTOR_ID = f"{CASE_ID}/actor"

    def _setup(
        self,
    ) -> tuple[SqliteDataLayer, VultronService, VulnerabilityCase, as_Accept]:
        dl, case_actor, case, embargo = _make_embargo_case(
            self.CASE_ID, self.COORD_ID, self.CASE_ACTOR_ID
        )
        case = cast(VulnerabilityCase, dl.read(case.id_))
        assert case is not None
        propose(case, embargo)
        dl.save(case)
        # Every participant holds a row for the proposal (ADR-0122).
        write_consent_rows(dl, case)

        # The CASE_MANAGER relayed the Invite to the coordinator, who answers.
        proposal = em_propose_embargo_activity(
            embargo,
            context=case.id_,
            actor=self.CASE_ACTOR_ID,
            to=[self.COORD_ID],
            id_=f"{self.CASE_ID}/proposals/1",
            at=authored_at(),
        )
        dl.create(proposal)

        # Addressed to the CaseActor with a copy to the non-CaseActor, so
        # both pass the door check (HP-01-005) and the role gate decides.
        accept = em_accept_embargo_activity(
            proposal,
            context=case.id_,
            actor=self.COORD_ID,
            to=[self.CASE_ACTOR_ID],
            cc=["https://example.org/actors/other-vendor"],
            at=authored_at(),
        )

        return dl, case_actor, case, accept

    def test_caseactor_commits_accept_invite_ledger_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Guarded commit fires when receiving_actor_id == case_actor_id.

        Per CLP-09-001: the CaseActor MUST commit a canonical ledger entry.
        """
        dl, _case_actor, _case, accept = self._setup()

        event = make_payload(
            accept, receiving_actor_id=self.CASE_ACTOR_ID, at=dl
        )
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        semantic_types = _ledger_semantic_types(dl)
        assert "accept_invite_to_embargo_on_case" in semantic_types, (
            "Expected CaseLedgerEntry with"
            " semantic_type='accept_invite_to_embargo_on_case';"
            f" found: {semantic_types}"
        )

    def test_non_caseactor_does_not_commit_accept_invite_ledger_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Guarded commit does NOT fire when receiving_actor_id != case_actor_id.

        Per CLP-10-003: non-CaseActor receiving actors must skip the commit.
        """
        dl, _case_actor, _case, accept = self._setup()

        non_case_actor_id = "https://example.org/actors/other-vendor"
        event = make_payload(
            accept, receiving_actor_id=non_case_actor_id, at=dl
        )
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        semantic_types = _ledger_semantic_types(dl)
        assert "accept_invite_to_embargo_on_case" not in semantic_types, (
            "Non-CaseActor must NOT write an accept_invite_to_embargo_on_case"
            f" ledger entry; found: {semantic_types}"
        )

    def test_absent_stamp_uses_store_owner_accept_invite_to_embargo(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """When receiving_actor_id is absent the store owner processes the accept.

        Absent-stamp path (CLP-10-005): resolve_receiving_actor_id falls back to
        dl.actor_id (CASE_ACTOR_ID), so the guarded commit fires and the
        ``accept_invite_to_embargo_on_case`` ledger entry IS written.
        """
        dl, _case_actor, _case, accept = self._setup()

        event = make_payload(accept, receiving_actor_id=None, at=dl)
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        semantic_types = _ledger_semantic_types(dl)
        assert "accept_invite_to_embargo_on_case" in semantic_types, (
            "Store-owner fallback (CaseActor) MUST write an"
            " accept_invite_to_embargo_on_case ledger entry when"
            f" receiving_actor_id is absent; found: {semantic_types}"
        )


# ---------------------------------------------------------------------------
# Tests: TerminateEmbargoOnCaseReceivedUseCase
# ---------------------------------------------------------------------------


class TestTerminateEmbargoRoutingGuard:
    """Pre-flight guard for TerminateEmbargoOnCaseReceivedUseCase.

    The guarded commit is embedded in ``terminate_embargo_on_case_tree`` and
    runs via the single ``execute_with_setup`` call with
    ``actor_id=receiving_actor_id``.  ``CheckIsCaseManagerNode`` inside the
    tree fires only when that actor holds ``CVDRole.CASE_MANAGER``.
    """

    AUTHOR_ID = "https://example.org/actors/coord-remove"
    CASE_ID = "https://example.org/cases/c-remove-em"
    CASE_ACTOR_ID = f"{CASE_ID}/actor"
    OTHER_ACTOR_ID = "https://example.org/actors/vendor-remove"

    def _setup(
        self,
    ) -> tuple[
        SqliteDataLayer,
        VultronService,
        as_VulnerabilityCase,
        as_EmbargoEvent,
    ]:
        dl, case_actor, case, embargo = _make_embargo_case(
            self.CASE_ID, self.AUTHOR_ID, self.CASE_ACTOR_ID
        )
        # Make the embargo the one in force: Remove ends the active embargo
        # (a Remove naming a merely-proposed one changes nothing, ADR-0122).
        read_case = dl.read(case.id_)
        assert read_case is not None
        case = cast(as_VulnerabilityCase, read_case)
        activate(case, embargo)
        dl.save(case)
        # The teardown declines every row; the act fails as a whole without
        # them (CLP-07-015, ADR-0151).
        write_consent_rows(dl, case)
        return dl, case_actor, case, embargo

    def test_caseactor_commits_embargo_termination_ledger_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Guarded commit fires when receiving_actor_id == case_actor_id.

        Per CLP-09-001: the CaseActor MUST commit a canonical ledger entry.
        """
        dl, _case_actor, _case, embargo = self._setup()

        remove_activity = terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=self.CASE_ID,
            actor=self.AUTHOR_ID,
            to=[self.CASE_ACTOR_ID],
            cc=[self.OTHER_ACTOR_ID],
            at=authored_at(),
        )

        event = make_payload(
            remove_activity, receiving_actor_id=self.CASE_ACTOR_ID, at=dl
        )
        run_in_act(
            TerminateEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                # The CASE_MANAGER announces the end (ADR-0203).
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        semantic_types = _ledger_semantic_types(dl)
        assert "terminate_embargo_on_case" in semantic_types, (
            "Expected CaseLedgerEntry with"
            " semantic_type='terminate_embargo_on_case';"
            f" found: {semantic_types}"
        )

    def test_non_caseactor_does_not_commit_embargo_termination_ledger_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Guarded commit does NOT fire when receiving_actor_id != case_actor_id.

        Per CLP-10-003: non-CaseActor receiving actors must skip the commit.
        """
        dl, _case_actor, _case, embargo = self._setup()

        remove_activity = terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=self.CASE_ID,
            actor=self.AUTHOR_ID,
            to=[self.CASE_ACTOR_ID],
            cc=[self.OTHER_ACTOR_ID],
            at=authored_at(),
        )

        event = make_payload(
            remove_activity, receiving_actor_id=self.OTHER_ACTOR_ID, at=dl
        )
        run_in_act(
            TerminateEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                # The CASE_MANAGER announces the end (ADR-0203).
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        semantic_types = _ledger_semantic_types(dl)
        assert "terminate_embargo_on_case" not in semantic_types, (
            "Non-CaseActor must NOT write a terminate_embargo_on_case"
            f" ledger entry; found: {semantic_types}"
        )

    def test_absent_stamp_uses_store_owner_embargo_termination(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """When receiving_actor_id is absent the store owner processes the remove.

        Absent-stamp path (CLP-10-005): resolve_receiving_actor_id falls back to
        dl.actor_id (CASE_ACTOR_ID), so the guarded commit fires and the
        ``terminate_embargo_on_case`` ledger entry IS written.
        """
        dl, _case_actor, _case, embargo = self._setup()

        remove_activity = terminate_embargo_activity(
            embargo,
            EmbargoTermination.other(),
            context=self.CASE_ID,
            actor=self.AUTHOR_ID,
            to=[self.CASE_ACTOR_ID],
            cc=[self.OTHER_ACTOR_ID],
            at=authored_at(),
        )

        event = make_payload(remove_activity, receiving_actor_id=None, at=dl)
        run_in_act(
            TerminateEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                # The CASE_MANAGER announces the end (ADR-0203).
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        semantic_types = _ledger_semantic_types(dl)
        assert "terminate_embargo_on_case" in semantic_types, (
            "Store-owner fallback (CaseActor) MUST write a"
            " terminate_embargo_on_case ledger entry when"
            f" receiving_actor_id is absent; found: {semantic_types}"
        )
