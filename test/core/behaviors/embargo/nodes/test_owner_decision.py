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

"""The case owner's decision on an embargo proposal (nodes/owner_decision.py).

``Update(EmbargoEvent{status: ACTIVE})`` activates and
``Update(EmbargoEvent{status: REJECTED})`` rejects (ADR-0122).  The guards
refuse a
decision before the commit; the lifecycle nodes write ``STRICT``; the send
node queues the owner's decision to the CASE_MANAGER and fails by raising.
"""

from datetime import UTC, datetime, timedelta
from typing import Any, cast
from unittest.mock import ANY, MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.embargo.nodes.conftest import (
    make_case_and_embargo,
    setup_blackboard,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import in_act, run_tree
from test.support.embargo_register import propose
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID as CASE_ID_KEY,
    EMBARGO as EMBARGO_KEY,
    EMBARGO_ID as EMBARGO_ID_KEY,
    INVITE_ID as INVITE_ID_KEY,
)
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.embargo.nodes import (
    ActivationAppliesNode,
    CommitAndApplyEmbargoActivationNode,
    IsOpenEmbargoProposalNode,
    OwnerMayActivateEmbargoNode,
    OwnerUpdateKeepsEmbargoTermsNode,
    RejectEmbargoProposalLifecycleNode,
    SendOwnerEmbargoDecisionNode,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.activity import VultronActivity
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_apply import EmbargoCaseFile
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.events.base import MessageSemantics, VultronEvent
from vultron.core.models.note import VultronNote
from vultron.core.services.embargo_lifecycle import (
    ActivationDecision,
    EmbargoLifecycleResult,
)
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronError,
    VultronOwnRecordMissingError,
    VultronRefusalError,
)
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent

OWNER = "https://example.org/actors/owner"
MANAGER = "https://example.org/actors/case-manager"
#: The moment the owner accepted, as its received activation states it.
ACCEPTED_AT = datetime(2026, 4, 5, 6, 7, 8, tzinfo=UTC)


def _received_activation(carried: EmbargoEvent | None = None) -> VultronEvent:
    """The owner's received activation, its ``published`` the acceptance.

    *carried*, when given, is the embargo it carries inline.
    """
    activity_id = "https://example.org/activities/owner-activation"
    return VultronEvent(
        semantic_type=MessageSemantics.ACTIVATE_EMBARGO_ON_CASE,
        activity_id=activity_id,
        actor_id=OWNER,
        activity=make(
            VultronActivity,
            id_=activity_id,
            type_="Update",
            actor=OWNER,
            published=ACCEPTED_AT,
            **({} if carried is None else {"object_": carried}),
        ),
    )


def _tick(node: py_trees.behaviour.Behaviour) -> Status:
    bt = py_trees.trees.BehaviourTree(root=node)
    bt.setup()
    with in_act():
        bt.tick()
    return node.status


def _case_with_owner(
    dl: SqliteDataLayer,
    suffix: str,
    *,
    em_state: EM,
    owner_consent: EmbargoConsentState = EmbargoConsentState.UNINVITED,
    with_revision: bool = True,
    store_active: bool = True,
) -> tuple[VulnerabilityCase, str, str, str]:
    """A case owned by OWNER with e1 at *em_state* and, optionally, open e2.

    ``owner_consent`` seeds the owner's row for the open proposal (e2 when
    *with_revision*, else e1).  Returns the case, e1's id, the open
    proposal's id and the owner's participant id.
    """
    case, first = make_case_and_embargo(
        suffix, em_state=em_state, attributed_to=OWNER
    )
    open_id = first.id_
    if with_revision:
        revision = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/revision",
            context=case.id_,
            end_time=days_from_now(90),
        )
        dl.create(revision)
        propose(case, revision)
        open_id = revision.id_
    # Every register entry has a row (ADR-0122); the open proposal's is
    # *owner_consent*, the others the never-asked UNINVITED.
    owner_p = make(
        as_CaseParticipant,
        attributed_to=OWNER,
        context=case.id_,
        case_roles=[CVDRole.CASE_OWNER],
        embargo_consents=[
            EmbargoConsent(
                embargo_id=entry.id_,
                state=(
                    owner_consent
                    if entry.id_ == open_id
                    else EmbargoConsentState.UNINVITED
                ),
            )
            for entry in case.embargo_register
        ],
    )
    case.actor_participant_index[OWNER] = owner_p.id_
    case.case_participants = [owner_p.id_]
    if store_active:
        dl.create(first)
    dl.create(owner_p)
    dl.create(case)
    return case, first.id_, open_id, owner_p.id_


def _case(dl: SqliteDataLayer, case_id: str) -> VulnerabilityCase:
    return cast(VulnerabilityCase, dl.read(case_id))


# ---------------------------------------------------------------------------
# IsOpenEmbargoProposalNode
# ---------------------------------------------------------------------------


class TestIsOpenEmbargoProposalNode:
    def test_an_open_proposal_passes(self, dl: SqliteDataLayer) -> None:
        case, _, revision_id, _ = _case_with_owner(
            dl, "open-ok", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER)

        node = IsOpenEmbargoProposalNode()

        assert (
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
            is Status.SUCCESS
        )

    @pytest.mark.parametrize("named", ["active", "unknown"])
    def test_anything_but_an_open_proposal_fails(
        self, dl: SqliteDataLayer, named: str
    ) -> None:
        """The embargo in force, or one the case never saw: nothing to decide."""
        case, active_id, _, _ = _case_with_owner(
            dl, f"open-{named}", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER)
        embargo_id = (
            active_id if named == "active" else f"{case.id_}/embargo_events/x"
        )

        node = IsOpenEmbargoProposalNode()

        assert (
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: embargo_id}
                )
            )
            is Status.FAILURE
        )
        assert "not an open proposal" in (node.feedback_message or "")

    def test_a_missing_case_fails(self, dl: SqliteDataLayer) -> None:
        setup_blackboard(dl, actor_id=MANAGER)
        node = IsOpenEmbargoProposalNode()

        assert (
            _tick(
                with_act_keys(
                    node,
                    {
                        CASE_ID_KEY: "https://example.org/cases/missing",
                        EMBARGO_ID_KEY: "https://example.org/cases/missing/embargo_events/e",
                    },
                )
            )
            is Status.FAILURE
        )


# ---------------------------------------------------------------------------
# OwnerUpdateKeepsEmbargoTermsNode
# ---------------------------------------------------------------------------


def _terms_guard_node(
    case_id: str, carried: as_EmbargoEvent, *, admit_unheld: bool = False
) -> tuple[Status, py_trees.behaviour.Behaviour]:
    """Tick the guard with *carried* as the Update's embargo."""
    node = with_act_keys(
        OwnerUpdateKeepsEmbargoTermsNode(admit_unheld=admit_unheld),
        {CASE_ID_KEY: case_id, EMBARGO_KEY: carried},
    )
    return _tick(node), node


def _terms_guard(
    case_id: str, carried: as_EmbargoEvent, *, admit_unheld: bool = False
) -> Status:
    """Tick the guard with *carried* as the Update's embargo."""
    return _terms_guard_node(case_id, carried, admit_unheld=admit_unheld)[0]


class TestOwnerUpdateKeepsEmbargoTermsNode:
    @pytest.mark.spec("VAM-05-010")
    def test_an_update_setting_only_the_status_passes(
        self, dl: SqliteDataLayer
    ) -> None:
        case, _, open_id, _ = _case_with_owner(
            dl, "terms-ok", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER)
        held = case.registered_embargo(open_id)
        assert held is not None

        assert (
            _terms_guard(
                case.id_,
                held.with_register_state(EmbargoRegisterStatus.ACTIVE),
            )
            is Status.SUCCESS
        )

    @pytest.mark.spec("VAM-05-010")
    def test_an_update_changing_a_term_fails_naming_it(
        self, dl: SqliteDataLayer
    ) -> None:
        case, _, open_id, _ = _case_with_owner(
            dl, "terms-changed", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER)
        held = case.registered_embargo(open_id)
        assert held is not None
        changed = as_EmbargoEvent.model_validate(
            {
                **held.model_dump(),
                "end_time": days_from_now(200),
                "status": EmbargoRegisterStatus.ACTIVE,
            }
        )

        status, node = _terms_guard_node(case.id_, changed)

        assert status is Status.FAILURE
        assert "end_time" in node.feedback_message

    def test_an_embargo_off_the_register_fails(
        self, dl: SqliteDataLayer
    ) -> None:
        """No register copy to compare with: nothing the Update may change."""
        case, _, _, _ = _case_with_owner(
            dl, "terms-off-register", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER)
        stranger = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/never-proposed",
            context=case.id_,
            end_time=days_from_now(30),
        ).with_register_state(EmbargoRegisterStatus.ACTIVE)

        assert _terms_guard(case.id_, stranger) is Status.FAILURE

    @pytest.mark.spec("CM-31-042")
    def test_an_embargo_off_the_register_passes_when_unheld_is_admitted(
        self, dl: SqliteDataLayer
    ) -> None:
        """The termination tree admits an embargo the register lacks: a
        paused replica can hear of a revision's end before the revision."""
        case, _, _, _ = _case_with_owner(
            dl, "terms-unheld", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER)
        stranger = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargo_events/unseen-revision",
            context=case.id_,
            end_time=days_from_now(30),
        ).with_register_state(
            EmbargoRegisterStatus.TERMINATED,
            termination=EmbargoTermination.other(),
        )

        status, node = _terms_guard_node(case.id_, stranger, admit_unheld=True)

        assert status is Status.SUCCESS
        assert "no term to change" in node.feedback_message

    @pytest.mark.spec("VAM-05-010")
    def test_a_held_embargo_whose_terms_change_fails_when_unheld_is_admitted(
        self, dl: SqliteDataLayer
    ) -> None:
        """Admitting the unheld embargo admits no change to a held one."""
        case, _, open_id, _ = _case_with_owner(
            dl, "terms-unheld-changed", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER)
        held = case.registered_embargo(open_id)
        assert held is not None
        changed = as_EmbargoEvent.model_validate(
            {
                **held.model_dump(),
                "end_time": days_from_now(200),
                "status": EmbargoRegisterStatus.TERMINATED,
                "termination": EmbargoTermination.other(),
            }
        )

        status, node = _terms_guard_node(case.id_, changed, admit_unheld=True)

        assert status is Status.FAILURE
        assert "end_time" in node.feedback_message

    def test_a_missing_case_fails(self, dl: SqliteDataLayer) -> None:
        setup_blackboard(dl, actor_id=MANAGER)
        carried = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/missing/embargo_events/e",
            context="https://example.org/cases/missing",
            end_time=days_from_now(30),
        )

        assert (
            _terms_guard("https://example.org/cases/missing", carried)
            is Status.FAILURE
        )


# ---------------------------------------------------------------------------
# OwnerMayActivateEmbargoNode
# ---------------------------------------------------------------------------


class TestOwnerMayActivateEmbargoNode:
    @pytest.mark.parametrize(
        "owner_consent",
        [
            EmbargoConsentState.UNINVITED,
            EmbargoConsentState.INVITED,
            EmbargoConsentState.AGREED,
            EmbargoConsentState.TIMED_OUT,
        ],
        ids=["uninvited", "invited", "agreed", "timed-out"],
    )
    @pytest.mark.spec("MSM-07-028")
    def test_passes_with_pxa_clear_and_no_decline(
        self,
        dl: SqliteDataLayer,
        owner_consent: EmbargoConsentState,
    ) -> None:
        case, _, revision_id, _ = _case_with_owner(
            dl, "may-ok", em_state=EM.ACTIVE, owner_consent=owner_consent
        )
        setup_blackboard(dl, actor_id=MANAGER)

        node = OwnerMayActivateEmbargoNode()

        assert (
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
            is Status.SUCCESS
        )

    @pytest.mark.spec("MSM-07-037")
    def test_fails_when_the_owner_declined_the_proposal(
        self, dl: SqliteDataLayer
    ) -> None:
        """The reason tells the owner to accept the invitation first."""
        case, _, revision_id, _ = _case_with_owner(
            dl,
            "may-declined",
            em_state=EM.ACTIVE,
            owner_consent=EmbargoConsentState.DECLINED,
        )
        setup_blackboard(dl, actor_id=MANAGER)

        node = OwnerMayActivateEmbargoNode()

        assert (
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
            is Status.FAILURE
        )
        assert "MSM-07-037" in (node.feedback_message or "")
        assert "Accept the invitation" in (node.feedback_message or "")

    def test_a_missing_owner_row_for_the_proposal_is_internal(
        self, dl: SqliteDataLayer
    ) -> None:
        """A missing row is our own broken invariant (ADR-0122, CM-18-005).

        ``write_uninvited_rows`` gives every participant a row, so the
        guard does not refuse the sender for it: the error leaves the tree
        as an internal one (#6922).
        """
        case, _, revision_id, owner_pid = _case_with_owner(
            dl, "may-norow", em_state=EM.ACTIVE
        )
        owner = cast(as_CaseParticipant, dl.read(owner_pid))
        owner.embargo_consents = [
            row
            for row in owner.embargo_consents
            if row.embargo_id != revision_id
        ]
        dl.save(owner)
        setup_blackboard(dl, actor_id=MANAGER)

        node = OwnerMayActivateEmbargoNode()

        with pytest.raises(VultronOwnRecordMissingError) as raised:
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
        assert not isinstance(raised.value, VultronRefusalError)

    def test_an_internal_fault_is_raised_not_refused(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A wiring fault is a bug, not a refusal, so it is never answered
        with a refusal notice (ADR-0095)."""
        from vultron.core.behaviors.embargo.nodes import owner_decision
        from vultron.errors import VultronWiringError

        case, _, revision_id, _ = _case_with_owner(
            dl, "may-fault", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER)

        def _miswired(*_args: object) -> None:
            raise VultronWiringError("miswired")

        monkeypatch.setattr(
            owner_decision, "assert_owner_has_not_declined", _miswired
        )
        node = OwnerMayActivateEmbargoNode()

        with pytest.raises(VultronWiringError):
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
        assert node.status is not Status.FAILURE

    @pytest.mark.spec("EMB-02-002")
    def test_fails_when_pxa_is_set(self, dl: SqliteDataLayer) -> None:
        case, _, revision_id, _ = _case_with_owner(
            dl, "may-pxa", em_state=EM.ACTIVE
        )
        case.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
        dl.save(case)
        setup_blackboard(dl, actor_id=MANAGER)

        node = OwnerMayActivateEmbargoNode()

        assert (
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
            is Status.FAILURE
        )
        assert "EMB-02-002" in (node.feedback_message or "")


# ---------------------------------------------------------------------------
# CommitAndApplyEmbargoActivationNode / RejectEmbargoProposalLifecycleNode
# ---------------------------------------------------------------------------


class TestCommitAndApplyEmbargoActivationNode:
    @pytest.mark.spec("EMB-18-001")
    def test_activates_the_proposal_and_records_the_owners_agreement(
        self, dl: SqliteDataLayer
    ) -> None:
        case, active_id, revision_id, owner_pid = _case_with_owner(
            dl, "act-ok", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER, activity=_received_activation())
        result_out: dict[str, object] = {}

        node = with_act_keys(
            CommitAndApplyEmbargoActivationNode(result_out=result_out),
            {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id},
        )

        assert _tick(node) is Status.SUCCESS
        decided = _case(dl, case.id_)
        assert decided.current_status.em.state == EM.ACTIVE
        assert decided.active_embargo_id == revision_id
        assert decided.proposed_embargo_ids == []
        assert result_out["em_before"] == EM.REVISE
        assert result_out["em_after"] == EM.ACTIVE
        assert isinstance(
            result_out["lifecycle_result"], EmbargoLifecycleResult
        )
        owner_p = cast(CaseParticipant, dl.read(owner_pid))
        assert owner_p.is_signatory(revision_id)
        assert active_id != revision_id
        # It begins when the owner accepted it, as its activation states
        # (VP-05-003, #6985).
        active = decided.active_embargo
        assert active is not None
        assert active.start_time == ACCEPTED_AT
        held = dl.read(revision_id)
        assert isinstance(held, as_EmbargoEvent)
        assert held.start_time == ACCEPTED_AT

    @pytest.mark.spec("VP-05-003")
    @pytest.mark.spec("VAM-05-008")
    def test_an_activation_stating_no_start_starts_at_its_published(
        self, dl: SqliteDataLayer
    ) -> None:
        """The ``published`` is copied as the start of an embargo carried with
        none, on the register entry and the held record alike."""
        case, _active_id, revision_id, _owner_pid = _case_with_owner(
            dl, "act-no-start", em_state=EM.ACTIVE
        )
        held = cast(EmbargoEvent, dl.read(revision_id))
        carried = EmbargoEvent.model_validate(
            {
                **held.with_register_state(
                    EmbargoRegisterStatus.ACTIVE
                ).model_dump(),
                "start_time": None,
            }
        )
        setup_blackboard(
            dl, actor_id=MANAGER, activity=_received_activation(carried)
        )

        node = with_act_keys(
            CommitAndApplyEmbargoActivationNode(result_out={}),
            {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id},
        )

        assert _tick(node) is Status.SUCCESS
        active = _case(dl, case.id_).active_embargo
        assert active is not None
        assert active.start_time == ACCEPTED_AT
        stored = dl.read(revision_id)
        assert isinstance(stored, EmbargoEvent)
        assert stored.start_time == ACCEPTED_AT

    def test_an_embargo_already_in_force_fails_strict(
        self, dl: SqliteDataLayer
    ) -> None:
        case, active_id, _, _ = _case_with_owner(
            dl, "act-active", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER, activity=_received_activation())
        result_out: dict[str, object] = {}

        node = with_act_keys(
            CommitAndApplyEmbargoActivationNode(result_out=result_out),
            {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: active_id},
        )

        assert _tick(node) is Status.FAILURE
        assert isinstance(result_out["error"], VultronError)
        assert _case(dl, case.id_).current_status.em.state == EM.REVISE

    @pytest.mark.spec("EMB-18-003")
    @pytest.mark.spec("EP-05-001")
    def test_an_unreadable_replaced_embargo_fails_closed(
        self, dl: SqliteDataLayer
    ) -> None:
        """A is not held here: FAILURE before the register or any row moves."""
        case, active_id, revision_id, owner_pid = _case_with_owner(
            dl, "act-unread", em_state=EM.ACTIVE, store_active=False
        )
        setup_blackboard(dl, actor_id=MANAGER, activity=_received_activation())

        node = with_act_keys(
            CommitAndApplyEmbargoActivationNode(result_out={}),
            {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id},
        )

        assert _tick(node) is Status.FAILURE
        untouched = _case(dl, case.id_)
        assert untouched.current_status.em.state == EM.REVISE
        assert untouched.active_embargo_id == active_id
        assert untouched.proposed_embargo_ids == [revision_id]
        owner_p = cast(CaseParticipant, dl.read(owner_pid))
        assert (
            owner_p.consent_for(revision_id) is EmbargoConsentState.UNINVITED
        )

    @pytest.mark.spec("EMB-18-003")
    @pytest.mark.spec("EP-05-001")
    def test_a_replaced_embargo_of_another_type_fails_closed(
        self, dl: SqliteDataLayer
    ) -> None:
        """A resolves to a non-embargo record: FAILURE, nothing written."""
        case, active_id, revision_id, owner_pid = _case_with_owner(
            dl, "act-type", em_state=EM.ACTIVE, store_active=False
        )
        dl.create(make(VultronNote, id_=active_id, content="not an embargo"))
        setup_blackboard(dl, actor_id=MANAGER, activity=_received_activation())
        result_out: dict[str, object] = {}

        node = with_act_keys(
            CommitAndApplyEmbargoActivationNode(result_out=result_out),
            {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id},
        )

        assert _tick(node) is Status.FAILURE
        assert isinstance(result_out["error"], VultronError)
        untouched = _case(dl, case.id_)
        assert untouched.current_status.em.state == EM.REVISE
        assert untouched.active_embargo_id == active_id
        assert untouched.proposed_embargo_ids == [revision_id]
        owner_p = cast(CaseParticipant, dl.read(owner_pid))
        assert (
            owner_p.consent_for(revision_id) is EmbargoConsentState.UNINVITED
        )


def _bridge(dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=dl, trigger_activity=TriggerActivityAdapter(dl))


class TestActivationCommitFaults:
    """A commit frame that fails, and a miswired tree (ARCH-15-001)."""

    def test_an_accept_frame_that_does_not_commit_fails_and_writes_nothing(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The Accept's build returned FAILURE when the loop reached it (the
        case vanished): the activation fails and nothing is written."""
        from vultron.core.behaviors import case_manager_commit

        case, active_id, revision_id, _owner_pid = _case_with_owner(
            dl, "act-frame-fails", em_state=EM.ACTIVE
        )
        monkeypatch.setattr(
            case_manager_commit._CommitCaseManagerActivityBase,
            "_build_act",
            lambda self: Status.FAILURE,
        )
        node = with_act_keys(
            CommitAndApplyEmbargoActivationNode(
                result_out={}, builder=lambda to: ("urn:accept", "{}")
            ),
            {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id},
        )

        result = run_tree(_bridge(dl), tree=node, actor_id=dl.actor_id)

        assert result.status is Status.FAILURE
        assert "did not commit" in (result.feedback_message or "")
        untouched = _case(dl, case.id_)
        assert untouched.active_embargo_id == active_id
        assert untouched.proposed_embargo_ids == [revision_id]

    def test_carry_overs_with_no_received_activation_raise(
        self, dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A received activation reads its start and its carry-overs' cause
        from the received activity; with none on ``/activity`` the tree is
        miswired."""
        from vultron.core.services.embargo_lifecycle import (
            ActivationDecision,
            EmbargoLifecycle,
        )

        case, active_id, revision_id, _owner_pid = _case_with_owner(
            dl, "act-no-cause", em_state=EM.ACTIVE
        )
        real = EmbargoLifecycle.decide_activation

        def _with_a_carry_over(
            self: EmbargoLifecycle,
            case_file: EmbargoCaseFile,
            embargo_id: str,
            **kwargs: Any,
        ) -> ActivationDecision:
            decided = real(self, case_file, embargo_id, **kwargs)
            assert decided.owner_agreement is not None
            # Recast the owner's row as a carry-over, so one entry needs a
            # cause and the trial still applies.
            return ActivationDecision(
                step=decided.step,
                owner_agreement=None,
                em_before=decided.em_before,
                em_after=decided.em_after,
                carry_overs=(decided.owner_agreement,),
            )

        monkeypatch.setattr(
            EmbargoLifecycle, "decide_activation", _with_a_carry_over
        )
        node = with_act_keys(
            CommitAndApplyEmbargoActivationNode(result_out={}),
            {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id},
        )

        result = run_tree(_bridge(dl), tree=node, actor_id=dl.actor_id)

        assert result.internal_error
        assert "VultronWiringError" in (result.feedback_message or "")
        # Nothing the node wrote is kept, and no change is applied again
        # after the rollback (CLP-07-015, ADR-0151).
        assert _case(dl, case.id_).active_embargo_id == active_id
        owner_p = cast(CaseParticipant, dl.read(_owner_pid))
        assert (
            owner_p.consent_for(revision_id) is EmbargoConsentState.UNINVITED
        )


class TestActivationAppliesNode:
    """The received activation's decide-and-trial guard (ADR-0124)."""

    @pytest.mark.spec("CLP-07-013")
    def test_an_applicable_activation_passes_and_writes_nothing(
        self, dl: SqliteDataLayer
    ) -> None:
        case, active_id, revision_id, owner_pid = _case_with_owner(
            dl, "applies-ok", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER, activity=_received_activation())
        before = _case(dl, case.id_).model_dump()

        node = ActivationAppliesNode()

        assert (
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
            is Status.SUCCESS
        )
        assert _case(dl, case.id_).model_dump() == before
        owner_p = cast(CaseParticipant, dl.read(owner_pid))
        assert (
            owner_p.consent_for(revision_id) is EmbargoConsentState.UNINVITED
        )
        assert active_id != revision_id

    @pytest.mark.spec("VP-05-003")
    @pytest.mark.spec("VAM-05-008")
    @pytest.mark.parametrize(
        ("start", "admitted"),
        [
            (ACCEPTED_AT, True),
            (ACCEPTED_AT + timedelta(hours=1), False),
            (None, True),
        ],
        ids=["at-its-published", "another-start", "no-start"],
    )
    def test_an_activation_stating_another_start_is_refused(
        self, dl: SqliteDataLayer, start: datetime | None, admitted: bool
    ) -> None:
        """Every node stores the activation's ``published`` as the start, so
        one whose embargo states another start is refused: the ledgered
        ``Update`` would contradict what every node holds.  One stating no
        start takes the ``published`` as its start (VAM-05-008)."""
        case, _active_id, revision_id, _owner_pid = _case_with_owner(
            dl, f"applies-start-{admitted}-{start is None}", em_state=EM.ACTIVE
        )
        held = cast(EmbargoEvent, dl.read(revision_id))
        carried = EmbargoEvent.model_validate(
            {
                **held.with_register_state(
                    EmbargoRegisterStatus.ACTIVE
                ).model_dump(),
                "start_time": start,
            }
        )
        setup_blackboard(
            dl, actor_id=MANAGER, activity=_received_activation(carried)
        )
        before = _case(dl, case.id_).model_dump()

        node = with_act_keys(
            ActivationAppliesNode(),
            {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id},
        )

        assert (_tick(node) is Status.SUCCESS) is admitted
        assert _case(dl, case.id_).model_dump() == before
        if not admitted:
            assert "VAM-05-008" in (node.feedback_message or "")

    @pytest.mark.spec("ARCH-15-001")
    def test_with_no_received_activation_the_guard_raises(
        self, dl: SqliteDataLayer
    ) -> None:
        """The guard reads the start from ``/activity``; with none there the
        tree is miswired, a fault, never a refusal of the sender."""
        from vultron.errors import VultronWiringError

        case, _active_id, revision_id, _owner_pid = _case_with_owner(
            dl, "applies-no-activity", em_state=EM.ACTIVE
        )
        setup_blackboard(dl, actor_id=MANAGER)
        node = with_act_keys(
            ActivationAppliesNode(),
            {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id},
        )

        with pytest.raises(VultronWiringError, match="ARCH-15-001"):
            _tick(node)
        assert _case(dl, case.id_).proposed_embargo_ids == [revision_id]

    @pytest.mark.spec("EMB-18-003")
    @pytest.mark.spec("CLP-07-013")
    def test_an_unreadable_replaced_embargo_refuses_before_the_commit(
        self, dl: SqliteDataLayer
    ) -> None:
        case, _active_id, revision_id, _owner_pid = _case_with_owner(
            dl, "applies-unread", em_state=EM.ACTIVE, store_active=False
        )
        setup_blackboard(dl, actor_id=MANAGER, activity=_received_activation())

        node = ActivationAppliesNode()

        assert (
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
            is Status.FAILURE
        )
        assert _case(dl, case.id_).proposed_embargo_ids == [revision_id]


class TestRejectEmbargoProposalLifecycleNode:
    @pytest.mark.spec("EP-08-003")
    def test_rejects_the_revision_and_writes_no_consent(
        self, dl: SqliteDataLayer
    ) -> None:
        case, active_id, revision_id, owner_pid = _case_with_owner(
            dl,
            "rej-ok",
            em_state=EM.ACTIVE,
            owner_consent=EmbargoConsentState.INVITED,
        )
        setup_blackboard(dl, actor_id=MANAGER)
        result_out: dict[str, object] = {}

        node = RejectEmbargoProposalLifecycleNode(result_out=result_out)

        assert (
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
            is Status.SUCCESS
        )
        decided = _case(dl, case.id_)
        assert decided.current_status.em.state == EM.ACTIVE
        assert decided.active_embargo_id == active_id
        assert decided.proposed_embargo_ids == []
        assert result_out["em_after"] == EM.ACTIVE
        owner_p = cast(CaseParticipant, dl.read(owner_pid))
        assert owner_p.consent_for(revision_id) is EmbargoConsentState.INVITED

    @pytest.mark.spec("EMB-04-002")
    @pytest.mark.spec("MSM-07-009")
    def test_strict_ej_with_pxa_set_records_the_reject_step(
        self, dl: SqliteDataLayer
    ) -> None:
        """The termination follows in the trigger tree, not in this node."""
        case, active_id, revision_id, _ = _case_with_owner(
            dl, "rej-pxa", em_state=EM.ACTIVE
        )
        case.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
        dl.save(case)
        setup_blackboard(dl, actor_id=MANAGER)
        result_out: dict[str, object] = {}

        node = RejectEmbargoProposalLifecycleNode(result_out=result_out)

        assert (
            _tick(
                with_act_keys(
                    node, {CASE_ID_KEY: case.id_, EMBARGO_ID_KEY: revision_id}
                )
            )
            is Status.SUCCESS
        )
        decided = _case(dl, case.id_)
        assert decided.active_embargo_id == active_id
        assert decided.proposed_embargo_ids == []


# ---------------------------------------------------------------------------
# SendOwnerEmbargoDecisionNode
# ---------------------------------------------------------------------------

CASE_ID = "https://example.org/cases/case-owner-decision"
EMBARGO_ID = f"{CASE_ID}/embargo_events/e1"


def _owner_store(*, with_manager: bool = True) -> SqliteDataLayer:
    """The owner's replica: the case, its CASE_MANAGER and the proposal."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER)
    dl.create(
        make(
            as_EmbargoEvent,
            id_=EMBARGO_ID,
            context=CASE_ID,
            end_time=days_from_now(45),
        )
    )
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER)
    if with_manager:
        manager = make(
            as_CaseParticipant,
            id_=f"{CASE_ID}/participants/cm",
            attributed_to=MANAGER,
            context=CASE_ID,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        dl.create(manager)
        case.actor_participant_index[MANAGER] = manager.id_
    propose(case, EMBARGO_ID)
    dl.create(case)
    return dl


def _run(
    dl: SqliteDataLayer,
    tree: py_trees.behaviour.Behaviour,
    *,
    factory: MagicMock | None = None,
) -> BTExecutionResult:
    return run_tree(
        BTBridge(datalayer=dl),
        tree=tree,
        actor_id=OWNER,
        trigger_activity_factory=(
            factory if factory is not None else TriggerActivityAdapter(dl)
        ),
    )


#: The relayed Invite the owner's replica received and is answering.
INVITE_ID = f"{CASE_ID}/embargo_proposals/relayed"


def _send(accept: bool) -> py_trees.behaviour.Behaviour:
    return with_act_keys(
        SendOwnerEmbargoDecisionNode(accept=accept),
        {
            CASE_ID_KEY: CASE_ID,
            EMBARGO_ID_KEY: EMBARGO_ID,
            INVITE_ID_KEY: INVITE_ID,
        },
    )


class TestSendOwnerEmbargoDecisionNode:
    @pytest.mark.spec("PCR-08-001")
    @pytest.mark.spec("RF-08-001")
    @pytest.mark.spec("MSM-07-008")
    @pytest.mark.parametrize(
        ("accept", "status"), [(True, "ACTIVE"), (False, "REJECTED")]
    )
    def test_queues_the_decision_on_the_embargo_to_the_case_manager(
        self, accept: bool, status: str
    ) -> None:
        """The object is the EmbargoEvent itself and the context the case.

        Each decision is an ``Update`` setting the embargo's status
        (ADR-0199), and both name in ``inReplyTo`` the Invite the owner
        received, which no other author relayed.
        """
        dl = _owner_store()

        result = _run(dl, _send(accept))

        assert result.status == Status.SUCCESS
        (queued,) = [
            cast(VultronActivity, dl.read(i)) for i in dl.outbox_list()
        ]
        assert queued.type_ == "Update"
        assert queued.actor == OWNER
        assert queued.to == [MANAGER]
        assert _as_id(queued.object_) == EMBARGO_ID
        # The sealed body is what goes on the wire (OX-07-001); a read of the
        # stored activity rehydrates the embargo as held.
        sealed = read_sealed_body_dict(dl, queued.id_)
        assert sealed is not None
        assert sealed["object"]["status"] == status
        assert _as_id(queued.context) == CASE_ID
        assert queued.in_reply_to == INVITE_ID

    @pytest.mark.parametrize(
        ("accept", "called", "not_called"),
        [
            (True, "activate_embargo", "reject_embargo_proposal"),
            (False, "reject_embargo_proposal", "activate_embargo"),
        ],
    )
    def test_calls_the_owner_decision_factory_method(
        self, accept: bool, called: str, not_called: str
    ) -> None:
        dl = _owner_store()
        factory = MagicMock()
        getattr(factory, called).return_value = ("urn:decision:1", "{}")

        result = _run(dl, _send(accept), factory=factory)

        assert result.status == Status.SUCCESS
        getattr(factory, called).assert_called_once_with(
            embargo_id=EMBARGO_ID,
            proposal_id=INVITE_ID,
            case_id=CASE_ID,
            actor=OWNER,
            to=[MANAGER],
            at=ANY,
        )
        getattr(factory, not_called).assert_not_called()
        factory.accept_embargo.assert_not_called()
        factory.reject_embargo.assert_not_called()

    @pytest.mark.spec("EMB-15-001")
    def test_a_failed_activation_never_falls_through_to_rejection(
        self,
    ) -> None:
        """The accept arm raises, so the Selector never tries the reject arm."""
        dl = _owner_store()
        factory = MagicMock()
        factory.activate_embargo.side_effect = ValueError("factory broke")
        tree = py_trees.composites.Selector(
            "Decide", memory=False, children=[_send(True), _send(False)]
        )

        result = _run(dl, tree, factory=factory)

        assert result.status == Status.FAILURE
        assert result.internal_error
        factory.reject_embargo_proposal.assert_not_called()
        assert dl.outbox_list() == []

    @pytest.mark.spec("CM-24-014")
    def test_a_case_with_no_manager_is_a_fault(self) -> None:
        dl = _owner_store(with_manager=False)

        result = _run(dl, _send(True))

        assert result.status == Status.FAILURE
        assert result.internal_error
        assert "CM-02-014" in (result.feedback_message or "")
        assert dl.outbox_list() == []
