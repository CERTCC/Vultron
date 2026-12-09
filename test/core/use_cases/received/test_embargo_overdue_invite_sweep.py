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
"""The CASE_MANAGER's sweep of overdue embargo invitations (CM-28-015).

Before it commits the case owner's decision on a proposal, and on every
other embargo activity it handles, the CASE_MANAGER expires every ``INVITED``
row whose RSVP deadline has passed on an open proposal or the embargo in
force.  The sweep is a clock decision (CLP-10-025, ADR-0135): it runs after
the door guards, so a sender with no standing makes it write nothing, and
before the activity's own precondition guards, so an expiry is recorded even
when the activity that prompted it is then refused.  The owner learns of
each timeout from the expiry entry's fan-out (MSM-07-007).
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from unittest.mock import MagicMock

import py_trees
import pytest

from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
    seed_case_owner_participant,
)
from test.support.act_runner import run_in_act, run_tree
from test.support.embargo_register import activate, propose, reject
from test.support.future_dates import days_from_now
from test.support.ledger import fail_commits, is_consent_row_update
from test.support.objects import authored_at, make
from test.support.owner_decision import (
    index_seeded_proposals,
    seeded_activation,
    seeded_proposal_rejection,
)
from test.support.received import MakePayload
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.embargo.embargo_clock_decisions import (
    OVERDUE_INVITES_SWEEP_NAME,
    embargo_clock_decisions,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_consent_semantic_types import (
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.use_cases.received.embargo import (
    ActivateEmbargoOnCaseReceivedUseCase,
    RejectEmbargoProposalOnCaseReceivedUseCase,
    RejectInviteToEmbargoOnCaseReceivedUseCase,
)
from vultron.core.use_cases.triggers.embargo import (
    SvcAcceptEmbargoUseCase,
    SvcRejectEmbargoUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptEmbargoTriggerRequest,
    RejectEmbargoTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    em_propose_embargo_activity,
    em_reject_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

_CASE_ID = "https://example.org/cases/overdue-sweep"
_PROPOSAL_ID = f"{_CASE_ID}/embargo_events/proposal"
_MANAGER = "https://example.org/users/coord"
_OWNER = "https://example.org/users/vendor"
_INVITEE = "https://example.org/users/finder"
_OTHER = "https://example.org/users/other-vendor"

_PAST = datetime.now(tz=UTC) - timedelta(days=1)
_FUTURE = datetime.now(tz=UTC) + timedelta(days=7)

_DECISIONS = [
    pytest.param(
        seeded_activation,
        ActivateEmbargoOnCaseReceivedUseCase,
        "activate_embargo_on_case",
        id="activate",
    ),
    pytest.param(
        seeded_proposal_rejection,
        RejectEmbargoProposalOnCaseReceivedUseCase,
        "reject_embargo_proposal_on_case",
        id="reject-proposal",
    ),
]


def _invited(
    dl: SqliteDataLayer,
    case: VulnerabilityCase,
    actor_id: str,
    rows: dict[str, datetime],
) -> CaseParticipant:
    """Attach *actor_id* to *case*, ``INVITED`` to each embargo in *rows*.

    Each row's deadline is the value it maps to (CM-28-013).
    """
    participant = make(
        CaseParticipant,
        id_=f"{case.id_}/participants/{actor_id.rsplit('/', 1)[-1]}",
        attributed_to=actor_id,
        context=case.id_,
        case_roles=[CVDRole.REPORTER],
        embargo_consents=[
            EmbargoConsent(
                embargo_id=embargo_id,
                state=EmbargoConsentState.INVITED,
                rsvp_deadline=deadline,
                attributed_to=actor_id,
            )
            for embargo_id, deadline in rows.items()
        ],
    )
    case.add_participant(participant)
    dl.create(participant)
    return participant


def _store(
    *,
    deadline: datetime = _PAST,
    owner: str = _OWNER,
    other_deadline: datetime | None = None,
) -> tuple[SqliteDataLayer, as_EmbargoEvent]:
    """The CASE_MANAGER's store of a case with one open proposal.

    *owner* owns the case; the coordinator manages it.  The invitee's
    Invite to the proposal is unanswered with *deadline*; with
    *other_deadline*, a second participant is invited too.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    case = make(
        VulnerabilityCase,
        id_=_CASE_ID,
        name="Overdue sweep",
        attributed_to=owner,
    )
    embargo = make(
        as_EmbargoEvent,
        id_=_PROPOSAL_ID,
        context=_CASE_ID,
        end_time=days_from_now(30),
    )
    propose(case, embargo)
    seed_case_manager_participant(dl, case, _MANAGER)
    if owner != _MANAGER:
        seed_case_owner_participant(dl, case, owner)
    _invited(dl, case, _INVITEE, {embargo.id_: deadline})
    if other_deadline is not None:
        _invited(dl, case, _OTHER, {embargo.id_: other_deadline})
    dl.create(case)
    dl.create(embargo)
    index_seeded_proposals(dl, _CASE_ID)
    return dl, embargo


def _ports(
    dl: SqliteDataLayer, sync_port: SyncActivityPort | None = None
) -> dict[str, Any]:
    return {
        "sync_port": sync_port or SyncActivityAdapter(dl),
        "wire_render_port": As2WireRenderAdapter(),
        "trigger_activity": TriggerActivityAdapter(dl),
    }


def _decide(
    dl: SqliteDataLayer,
    make_payload: MakePayload,
    factory: Callable[..., as_Activity],
    use_case: Callable[..., Any],
    embargo: as_EmbargoEvent,
    *,
    sender: str = _OWNER,
) -> HandlerResult:
    activity = factory(embargo, context=_CASE_ID, actor=sender, to=[_MANAGER])
    event = make_payload(activity, receiving_actor_id=_MANAGER, at=dl)
    return run_in_act(use_case(dl, event, **_ports(dl)))


def _ledger(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    return sorted(
        (
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry) and e.context == _CASE_ID
        ),
        key=lambda e: e.log_index,
    )


def _semantic_types(dl: SqliteDataLayer) -> list[str]:
    return [str(e.semantic_type) for e in _ledger(dl)]


def _expiries(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    """The CASE_MANAGER's ``Update(EmbargoConsent)`` entries to ``TIMED_OUT``."""
    return [
        e
        for e in _ledger(dl)
        if is_consent_row_update(e, EmbargoConsentState.TIMED_OUT)
    ]


def _expiry_index(dl: SqliteDataLayer) -> int:
    """The ledger position of the first expiry (its ``TIMED_OUT`` row)."""
    return next(
        i
        for i, e in enumerate(_ledger(dl))
        if is_consent_row_update(e, EmbargoConsentState.TIMED_OUT)
    )


def _row_actor(entry: CaseLedgerEntry) -> str:
    """The participant whose consent row *entry* carries."""
    return str(entry.payload_snapshot["object"]["attributedTo"])


def _consent(
    dl: SqliteDataLayer, actor_id: str, embargo_id: str = _PROPOSAL_ID
) -> EmbargoConsentState:
    case = cast(VulnerabilityCase, dl.read(_CASE_ID))
    record = dl.read(case.actor_participant_index[actor_id])
    assert isinstance(record, CaseParticipant)
    return record.consent_for(embargo_id)


def _sweep(dl: SqliteDataLayer) -> py_trees.common.Status:
    """Run the sweep alone, as the CASE_MANAGER, with production's ports."""
    (decision,) = embargo_clock_decisions(_CASE_ID)
    result = run_tree(
        BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        ),
        tree=decision,
        actor_id=_MANAGER,
    )
    assert not result.internal_error, result.feedback_message
    return result.status


class TestOwnerDecision:
    """AC-1: the expiry precedes the owner's decision entry."""

    @pytest.mark.spec("CM-28-015")
    @pytest.mark.spec("CM-28-009")
    @pytest.mark.parametrize(("factory", "use_case", "decided"), _DECISIONS)
    @pytest.mark.spec("MSM-07-026")
    @pytest.mark.spec("RF-08-005")
    def test_the_expiry_is_committed_before_the_decision(
        self,
        make_payload: Callable[..., Any],
        factory: Callable[..., Any],
        use_case: type[
            ActivateEmbargoOnCaseReceivedUseCase
            | RejectEmbargoProposalOnCaseReceivedUseCase
        ],
        decided: str,
    ) -> None:
        dl, embargo = _store()

        result = _decide(dl, make_payload, factory, use_case, embargo)

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        types = _semantic_types(dl)
        # The CASE_MANAGER's TIMED_OUT row, then the owner's decision
        # (CM-28-014, ADR-0124).
        assert _expiry_index(dl) < types.index(decided)
        assert _consent(dl, _INVITEE) == EmbargoConsentState.TIMED_OUT
        (entry,) = _expiries(dl)
        assert _row_actor(entry) == _INVITEE
        assert entry.payload_snapshot["actor"] == _MANAGER
        # The row would continue the expired Invite's thread, never the
        # owner's received decision's; this ledger records no Invite, so it
        # names none (RF-08-005).
        assert "inReplyTo" not in entry.payload_snapshot

    @pytest.mark.spec("CM-28-015")
    @pytest.mark.parametrize(("factory", "use_case", "decided"), _DECISIONS)
    def test_a_row_not_yet_due_stays_invited(
        self,
        make_payload: Callable[..., Any],
        factory: Callable[..., Any],
        use_case: type[
            ActivateEmbargoOnCaseReceivedUseCase
            | RejectEmbargoProposalOnCaseReceivedUseCase
        ],
        decided: str,
    ) -> None:
        dl, embargo = _store(deadline=_FUTURE)

        result = _decide(dl, make_payload, factory, use_case, embargo)

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        assert _expiries(dl) == []
        assert decided in _semantic_types(dl)
        assert _consent(dl, _INVITEE) == EmbargoConsentState.INVITED


class TestDoorGuardsFirst:
    """AC-3 (reworded): the sweep runs only once the door guards admit."""

    @pytest.mark.spec("CM-28-026")
    @pytest.mark.spec("HP-01-006")
    @pytest.mark.parametrize(("factory", "use_case", "decided"), _DECISIONS)
    def test_a_non_owners_decision_is_refused_with_no_expiry(
        self,
        make_payload: Callable[..., Any],
        factory: Callable[..., Any],
        use_case: type[
            ActivateEmbargoOnCaseReceivedUseCase
            | RejectEmbargoProposalOnCaseReceivedUseCase
        ],
        decided: str,
    ) -> None:
        dl, embargo = _store()

        result = _decide(
            dl, make_payload, factory, use_case, embargo, sender=_INVITEE
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert _ledger(dl) == []
        assert _consent(dl, _INVITEE) == EmbargoConsentState.INVITED

    @pytest.mark.spec("CM-28-027")
    @pytest.mark.spec("CLP-10-025")
    @pytest.mark.parametrize(("factory", "use_case", "decided"), _DECISIONS)
    def test_a_decision_on_no_open_proposal_is_refused_after_the_expiry(
        self,
        make_payload: Callable[..., Any],
        factory: Callable[..., Any],
        use_case: type[
            ActivateEmbargoOnCaseReceivedUseCase
            | RejectEmbargoProposalOnCaseReceivedUseCase
        ],
        decided: str,
    ) -> None:
        """The expiry is the CASE_MANAGER's own clock decision, so it is
        recorded although the decision that prompted it is refused."""
        dl, _proposal = _store()
        stray = make(
            as_EmbargoEvent,
            id_=f"{_CASE_ID}/embargo_events/never-proposed",
            context=_CASE_ID,
            end_time=days_from_now(30),
        )
        dl.create(stray)

        result = _decide(dl, make_payload, factory, use_case, stray)

        assert result.disposition is HandlerDisposition.REFUSED
        assert _semantic_types(dl) == [UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE]
        assert len(_expiries(dl)) == 1
        assert _consent(dl, _INVITEE) == EmbargoConsentState.TIMED_OUT


class TestSweepScope:
    """AC-1/AC-4: what the sweep expires, and that it expires it once."""

    @pytest.mark.spec("CM-28-015")
    def test_a_repeat_sweep_commits_no_second_expiry(self) -> None:
        dl, _embargo = _store()

        _sweep(dl)
        _sweep(dl)

        assert len(_expiries(dl)) == 1
        assert _consent(dl, _INVITEE) == EmbargoConsentState.TIMED_OUT

    @pytest.mark.spec("CM-28-015")
    def test_only_the_overdue_row_is_swept(self) -> None:
        dl, _embargo = _store(other_deadline=_FUTURE)

        _sweep(dl)

        (entry,) = _expiries(dl)
        assert _row_actor(entry) == _INVITEE
        assert _consent(dl, _OTHER) == EmbargoConsentState.INVITED

    @pytest.mark.spec("CM-28-025")
    def test_a_row_of_a_replaced_embargo_is_frozen(self) -> None:
        """An overdue row on a rejected proposal is left as it is."""
        dl, embargo = _store()
        case = cast(VulnerabilityCase, dl.read(_CASE_ID))
        reject(case, embargo.id_)
        dl.save(case)

        _sweep(dl)

        assert _expiries(dl) == []
        assert _consent(dl, _INVITEE) == EmbargoConsentState.INVITED

    @pytest.mark.spec("CM-28-015")
    def test_a_row_of_the_embargo_in_force_is_swept(self) -> None:
        dl, embargo = _store()
        case = cast(VulnerabilityCase, dl.read(_CASE_ID))
        activate(case, embargo)
        dl.save(case)

        _sweep(dl)

        assert len(_expiries(dl)) == 1
        assert _consent(dl, _INVITEE) == EmbargoConsentState.TIMED_OUT

    @pytest.mark.spec("CLP-10-025")
    def test_a_refused_expiry_is_logged_and_the_sweep_goes_on(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A refused commit writes no row; the sweep still succeeds, so the
        tree it runs in continues (CLP-10-059)."""
        dl, _embargo = _store(other_deadline=_PAST)
        # The ledger refuses the invitee's expiry entry; the other's commits.
        fail_commits(
            monkeypatch,
            when=lambda kw: (
                kw["payload_snapshot"]["object"]["attributedTo"] == _INVITEE
            ),
        )

        with caplog.at_level("INFO"):
            status = _sweep(dl)

        assert status is py_trees.common.Status.SUCCESS
        (entry,) = _expiries(dl)
        assert _row_actor(entry) == _OTHER
        assert _consent(dl, _INVITEE) == EmbargoConsentState.INVITED
        assert _consent(dl, _OTHER) == EmbargoConsentState.TIMED_OUT
        assert any(
            "could not expire the Invite" in r.getMessage()
            for r in caplog.records
        )
        assert any(
            "expired 1 of 2 overdue" in r.getMessage() for r in caplog.records
        )

    @pytest.mark.spec("CM-28-015")
    def test_a_refusal_raised_in_one_expiry_is_logged_and_the_sweep_goes_on(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A refusal one expiry raises fails that expiry only (best-effort).

        The CASE_MANAGER expiring its own invitations refuses no sender, so
        the raise neither refuses the act nor stops the sweep.
        """
        from vultron.errors import VultronValidationError

        dl, _embargo = _store(other_deadline=_PAST)
        fail_commits(
            monkeypatch,
            when=lambda kw: (
                kw["payload_snapshot"]["object"]["attributedTo"] == _INVITEE
            ),
            raises=VultronValidationError("refused mid-expiry"),
        )

        with caplog.at_level("INFO"):
            status = _sweep(dl)

        assert status is py_trees.common.Status.SUCCESS
        (entry,) = _expiries(dl)
        assert _row_actor(entry) == _OTHER
        assert _consent(dl, _INVITEE) == EmbargoConsentState.INVITED
        assert any(
            "could not expire the Invite" in r.getMessage()
            and "refused mid-expiry" in r.getMessage()
            for r in caplog.records
        )

    @pytest.mark.spec("CM-28-015")
    def test_the_sweep_counts_a_skipped_and_a_refused_invitation(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Run through the node: a participant with no actor is selected but
        never tried, a refused expiry is tried but not kept."""
        from vultron.core.behaviors.embargo.nodes.invitation_expiry import (
            ExpireOverdueInvitesNode,
        )
        from vultron.core.services.embargo_lifecycle import EmbargoLifecycle

        dl, embargo = _store(other_deadline=_PAST)
        selected = ExpireOverdueInvitesNode._invitations

        def _with_one_unattributed(
            node: ExpireOverdueInvitesNode, lifecycle: EmbargoLifecycle
        ) -> list[tuple[Any, str]]:
            return [
                *selected(node, lifecycle),
                (MagicMock(attributed_to=None, id_="p-none"), embargo.id_),
            ]

        monkeypatch.setattr(
            ExpireOverdueInvitesNode, "_invitations", _with_one_unattributed
        )
        fail_commits(
            monkeypatch,
            when=lambda kw: (
                kw["payload_snapshot"]["object"]["attributedTo"] == _INVITEE
            ),
        )

        with caplog.at_level("INFO"):
            assert _sweep(dl) is py_trees.common.Status.SUCCESS

        assert any(
            "expired 1 of 3 overdue" in r.getMessage() for r in caplog.records
        )

    @pytest.mark.spec("BT-17-020")
    def test_the_sweep_leaves_no_work_list_or_item_keys_behind(self) -> None:
        """The work list, the item and its seeded act keys are put back when
        the sweep's tick ends, inside the same run."""
        from vultron.core.behaviors.act_keys import (
            CAUSE_ID,
            EMBARGO_ID,
            INVITEE_ID,
        )
        from vultron.core.behaviors.embargo.nodes.invitation_expiry import (
            INVITATION_TO_EXPIRE_KEY,
            INVITATIONS_TO_EXPIRE_KEY,
        )

        dl, _embargo = _store(other_deadline=_PAST)
        keys = [
            f"/{INVITATIONS_TO_EXPIRE_KEY}",
            f"/{INVITATION_TO_EXPIRE_KEY}",
            INVITEE_ID.path,
            EMBARGO_ID.path,
            CAUSE_ID.path,
        ]
        seen: list[dict[str, object]] = []

        class _Probe(py_trees.behaviour.Behaviour):
            def update(self) -> py_trees.common.Status:
                storage = py_trees.blackboard.Blackboard.storage
                seen.append({k: storage.get(k, "<absent>") for k in keys})
                return py_trees.common.Status.SUCCESS

        (decision,) = embargo_clock_decisions(_CASE_ID)
        result = run_tree(
            BTBridge(datalayer=dl, **_ports(dl)),
            tree=py_trees.composites.Sequence(
                name="ProbeAroundSweep",
                memory=False,
                children=[
                    _Probe(name="Before"),
                    decision,
                    _Probe(name="After"),
                ],
            ),
            actor_id=_MANAGER,
        )

        assert result.status is py_trees.common.Status.SUCCESS
        assert len(_expiries(dl)) == 2
        before, after = seen
        assert after == before

    @pytest.mark.spec("CLP-10-025")
    def test_an_internal_error_in_an_expiry_ends_the_sweep(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An internal error is never absorbed as a refusal (ADR-0095)."""

        dl, _embargo = _store()
        fail_commits(monkeypatch, raises=RuntimeError("boom"))
        (decision,) = embargo_clock_decisions(_CASE_ID)

        result = run_tree(
            BTBridge(
                datalayer=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            ),
            tree=decision,
            actor_id=_MANAGER,
        )

        assert result.internal_error
        assert _expiries(dl) == []

    @pytest.mark.spec("CM-28-014")
    def test_a_store_that_is_not_the_case_manager_sweeps_nothing(self) -> None:
        """The clock-decision gate runs the sweep only at the CASE_MANAGER."""
        from vultron.core.behaviors.case.nodes.clock_decision_stage import (
            create_clock_decision_gate,
        )

        dl, _embargo = _store()
        gate = create_clock_decision_gate(
            _CASE_ID, embargo_clock_decisions(_CASE_ID)
        )

        run_tree(
            BTBridge(
                datalayer=dl,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            ),
            tree=gate,
            actor_id=_OWNER,
        )

        assert _expiries(dl) == []
        assert _consent(dl, _INVITEE) == EmbargoConsentState.INVITED


class TestOtherEmbargoActivity:
    """AC-2 and AC-6: another participant's answer prompts the sweep."""

    def _reject_invite(
        self,
        dl: SqliteDataLayer,
        make_payload: Callable[..., Any],
        sync: SyncActivityPort,
    ) -> HandlerResult:
        """``_OTHER`` declines its Invite to the proposal."""
        invite = em_propose_embargo_activity(
            embargo=cast(as_EmbargoEvent, dl.read(_PROPOSAL_ID)),
            context=_CASE_ID,
            actor=_MANAGER,
            to=[_OTHER],
            id_=f"{_CASE_ID}/invites/other",
            at=authored_at(),
        )
        dl.create(invite)
        answer = em_reject_embargo_activity(
            proposal=invite,
            context=_CASE_ID,
            actor=_OTHER,
            to=[_MANAGER],
            at=authored_at(),
        )
        event = make_payload(answer, receiving_actor_id=_MANAGER, at=dl)
        return run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl, event, **_ports(dl, sync)
            )
        )

    @pytest.mark.spec("CM-28-028")
    def test_a_participants_reject_of_its_invite_sweeps_first(
        self, make_payload: Callable[..., Any]
    ) -> None:
        dl, _embargo = _store(other_deadline=_FUTURE)

        result = self._reject_invite(dl, make_payload, SyncActivityAdapter(dl))

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        types = _semantic_types(dl)
        assert _expiry_index(dl) < types.index(
            "reject_invite_to_embargo_on_case"
        )
        assert _consent(dl, _INVITEE) == EmbargoConsentState.TIMED_OUT
        assert _consent(dl, _OTHER) == EmbargoConsentState.DECLINED

    @pytest.mark.spec("CM-28-015")
    @pytest.mark.spec("CM-28-020")
    def test_a_late_reject_times_out_then_declines(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The sender's own overdue row is swept too, as the CASE_MANAGER's
        own act on its own clock; the Reject then declines the timed-out
        row."""
        dl, _embargo = _store(other_deadline=_PAST)

        result = self._reject_invite(dl, make_payload, SyncActivityAdapter(dl))

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        expiries = _expiries(dl)
        assert {_row_actor(e) for e in expiries} == {_INVITEE, _OTHER}
        assert {e.payload_snapshot["actor"] for e in expiries} == {_MANAGER}
        types = _semantic_types(dl)
        assert types[-1] == "reject_invite_to_embargo_on_case"
        assert _consent(dl, _OTHER) == EmbargoConsentState.DECLINED

    @pytest.mark.spec("CM-28-015")
    @pytest.mark.spec("MSM-07-007")
    @pytest.mark.spec("MSM-07-026")
    def test_the_owner_learns_of_both_from_the_fan_out_alone(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """An owner that is not the CASE_MANAGER is sent the expiry entry and
        the Reject(Invite) entry, and nothing else is emitted for them."""
        dl, _embargo = _store(other_deadline=_FUTURE)
        sync = MagicMock(spec=SyncActivityPort)

        result = self._reject_invite(dl, make_payload, sync)

        assert result.disposition is HandlerDisposition.APPLIED, result.reason
        announced: dict[str, set[str]] = {}
        for c in sync.send_add_log_entry.call_args_list:
            announced.setdefault(
                str(c.kwargs["entry"].semantic_type), set()
            ).update(c.kwargs["to"])
        for semantic_type in (
            UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
            "reject_invite_to_embargo_on_case",
        ):
            assert _OWNER in announced[semantic_type], announced
        # No notification activity besides the fan-out (MSM-07-007): the
        # stubbed fan-out queues nothing, so the outbox stays empty.
        assert dl.outbox_list() == []


class TestOwnerTrigger:
    """AC-5: the owner's own decision trigger, run on the CASE_MANAGER."""

    @pytest.mark.spec("CM-28-029")
    @pytest.mark.spec("EP-09-008")
    @pytest.mark.parametrize(
        ("use_case", "request_model", "decided"),
        [
            pytest.param(
                SvcAcceptEmbargoUseCase,
                AcceptEmbargoTriggerRequest,
                "activate_embargo_on_case",
                id="accept",
            ),
            pytest.param(
                SvcRejectEmbargoUseCase,
                RejectEmbargoTriggerRequest,
                "reject_embargo_proposal_on_case",
                id="reject",
            ),
        ],
    )
    def test_the_trigger_sweeps_before_the_decision(
        self,
        use_case: type[SvcAcceptEmbargoUseCase | SvcRejectEmbargoUseCase],
        request_model: type[
            AcceptEmbargoTriggerRequest | RejectEmbargoTriggerRequest
        ],
        decided: str,
    ) -> None:
        dl, embargo = _store(owner=_MANAGER)
        dl.create(make(as_Service, id_=_MANAGER, name="Coordinator"))
        proposal = em_propose_embargo_activity(
            embargo,
            context=_CASE_ID,
            actor=_INVITEE,
            invitee=_INVITEE,
            at=authored_at(),
        )
        dl.create(proposal)
        case = cast(VulnerabilityCase, dl.read(_CASE_ID))
        case.pending_embargo_proposal_index[embargo.id_] = proposal.id_
        dl.save(case)

        run_in_act(
            use_case(
                dl,
                request_model(
                    actor_id=_MANAGER,
                    case_id=_CASE_ID,
                    proposal_id=proposal.id_,
                ),
                **_ports(dl),
                clock=SystemClock(),
            )
        )

        types = _semantic_types(dl)
        assert _expiry_index(dl) < types.index(decided)
        assert _consent(dl, _INVITEE) == EmbargoConsentState.TIMED_OUT


@pytest.mark.spec("CM-28-028")
@pytest.mark.spec("CLP-10-025")
def test_every_received_embargo_tree_with_a_case_takes_the_sweep() -> None:
    """AC-2: every received embargo tree that runs a clock-decision stage —
    one that names a case and has both door guards — runs the sweep in it."""
    from test.architecture._received_tree_builds import built_received_trees
    from vultron.core.behaviors.case.nodes.clock_decision_stage import (
        ClockDecisionStage,
    )

    staged: dict[str, set[str]] = {}
    unstaged: set[str] = set()
    for (path, _factory), tree in built_received_trees().items():
        if not path.startswith("vultron/core/behaviors/embargo/"):
            continue
        stages = [
            stage
            for stage in tree.iterate()
            if isinstance(stage, ClockDecisionStage)
        ]
        if not stages:
            unstaged.add(tree.name)
        for stage in stages:
            staged.setdefault(tree.name, set()).update(
                d.name for d in stage.decisions
            )

    missing = sorted(
        name
        for name, decisions in staged.items()
        if OVERDUE_INVITES_SWEEP_NAME not in decisions
    )
    assert missing == [], f"embargo trees without the sweep: {missing}"
    # Every tree that takes the sweep today; one that loses its stage
    # entirely fails here rather than dropping out of ``staged``.
    assert {
        "AcceptInviteToEmbargoBT",
        "ActivateEmbargoOnCaseBT",
        "InviteToEmbargoOnCaseBT",
        "RejectEmbargoProposalOnCaseBT",
        "RejectInviteToEmbargoBT",
        "TerminateEmbargoOnCaseBT",
        "WithdrawFromEmbargoOnCaseBT",
    } <= set(staged)
    # A tree with no stage at all must be a known exception.
    no_stage_reasons = {
        # A malformed Invite names no case the tree could sweep; it only
        # answers with a ProcessingFault (MSM-05).
        "EmbargoInviteFaultBT": "a malformed Invite has no case",
        # Only the CASE_MANAGER sends it, so the CASE_MANAGER, the only
        # store that sweeps, never receives it.
        "AnnounceEmbargoActivationReceivedBT": "sent by the CASE_MANAGER",
        "AnnounceEmbargoTerminationReceivedBT": "sent by the CASE_MANAGER",
    }
    unexpected = sorted(unstaged - no_stage_reasons.keys())
    assert unexpected == [], f"embargo trees with no sweep stage: {unexpected}"


@pytest.mark.spec("BT-25-003")
def test_an_expiry_item_of_the_wrong_type_is_a_wiring_fault() -> None:
    """The expiry step reads only an InvitationToExpire from the loop."""
    from vultron.core.behaviors.embargo.nodes.invitation_expiry import (
        INVITATION_TO_EXPIRE_KEY,
        _SeedInvitationKeys,
    )
    from vultron.errors import VultronWiringError

    scope = _SeedInvitationKeys(
        name="ExpiryKeys", child=py_trees.behaviours.Success(name="Step")
    )
    storage = py_trees.blackboard.Blackboard.storage
    storage[f"/{INVITATION_TO_EXPIRE_KEY}"] = "not an invitation"
    try:
        with pytest.raises(VultronWiringError, match="InvitationToExpire"):
            list(scope.tick())
    finally:
        storage.pop(f"/{INVITATION_TO_EXPIRE_KEY}", None)


@pytest.mark.spec("CM-28-015")
@pytest.mark.parametrize(
    ("planned", "tried", "not_expired", "expected"),
    [
        pytest.param(2, 2, 0, "expired 2 of 2", id="all"),
        pytest.param(2, 2, 1, "expired 1 of 2", id="one-refused"),
        pytest.param(3, 2, 0, "expired 2 of 3", id="one-skipped"),
        pytest.param(3, 2, 1, "expired 1 of 3", id="skipped-and-refused"),
    ],
)
def test_the_sweep_reports_the_expiries_it_kept(
    planned: int, tried: int, not_expired: int, expected: str
) -> None:
    """A skipped participant (no actor) is selected but never tried; a
    refused expiry is tried but not kept; neither counts as expired."""
    from vultron.core.behaviors.embargo.nodes.invitation_expiry import (
        ExpireOverdueInvitesNode,
    )

    node = ExpireOverdueInvitesNode()
    node._case_id = _CASE_ID
    node._planned = planned
    node._not_expired = not_expired

    node._report(tried)

    assert node.feedback_message.startswith(expected)
    assert f"on case '{_CASE_ID}' (CM-28-015)" in node.feedback_message


def test_a_sweep_with_nothing_selected_reports_none() -> None:
    from vultron.core.behaviors.embargo.nodes.invitation_expiry import (
        ExpireOverdueInvitesNode,
    )

    node = ExpireOverdueInvitesNode()
    node._case_id = _CASE_ID

    node._report(0)

    assert node.feedback_message == (
        f"no overdue embargo Invite on case '{_CASE_ID}'"
    )
