"""Tests for SvcRejectEmbargoUseCase."""

from typing import NoReturn, cast

import pytest
from py_trees.common import Status

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from test.support.ledger import committed_semantic_types, ledger_entries
from test.support.objects import authored_at
from test.support.trigger_results import activity_of
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.case.nodes.stub_reissue import (
    ReissueStubInvitesNode,
)
from vultron.core.behaviors.embargo.nodes import termination_commit
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_consent_semantic_types import (
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    ThreatSignal,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.use_cases.triggers.embargo import SvcRejectEmbargoUseCase
from vultron.core.use_cases.triggers.requests import (
    RejectEmbargoTriggerRequest,
)
from vultron.errors import VultronError, VultronInvalidStateTransitionError
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant

from .conftest import (
    _assert_asked_case_manager,
    _build_active_embargo_case,
    _case_owned_by_non_manager,
    _case_with_open_proposal,
    _open_revision,
    _persist_actor,
)


@pytest.mark.spec("EP-09-008")
@pytest.mark.spec("EP-09-017")
def test_non_manager_reject_embargo_asks_the_case_manager(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A participant's reject asks the CASE_MANAGER and unwinds nothing."""
    finder, finder_dl = finder_actor_and_dl
    owner = _persist_actor(finder_dl, "Vendor Co")
    case, _, participant_id = _build_active_embargo_case(
        finder_dl, owner.id_, finder.id_
    )
    proposal, revision_id = _open_revision(
        finder_dl, case.id_, owner.id_, participant_id
    )

    request = RejectEmbargoTriggerRequest(
        actor_id=finder.id_,
        case_id=case.id_,
        proposal_id=proposal.id_,
    )

    result = run_in_act(
        SvcRejectEmbargoUseCase(
            finder_dl,
            request,
            trigger_activity=TriggerActivityAdapter(finder_dl),
            sync_port=SyncActivityAdapter(finder_dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    assert result.activity is not None

    updated_case = finder_dl.read(case.id_)
    updated_participant = finder_dl.read(participant_id)

    assert updated_case is not None
    assert updated_participant is not None
    updated_case = cast(VulnerabilityCase, updated_case)
    updated_participant = cast(as_CaseParticipant, updated_participant)
    assert updated_case.current_status.em.state == EM.REVISE
    assert updated_case.active_embargo == case.active_embargo
    assert updated_case.proposed_embargo_ids == [revision_id]
    # Not the CASE_MANAGER: the refusal is asked for, not recorded here; the
    # replica moves when the manager's commit is announced (EP-09-008).
    assert (
        updated_participant.consent_for(revision_id)
        == EmbargoConsentState.INVITED
    )
    _assert_asked_case_manager(
        finder_dl,
        actor_id=finder.id_,
        case_id=case.id_,
        manager_id=owner.id_,
        activity_type="Reject",
        semantic_type=MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE.value,
    )


@pytest.mark.spec("CM-18-003")
@pytest.mark.spec("IE-10-001")
def test_each_deliberate_reject_is_a_new_activity(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A participant's trigger Reject has a fresh id, not the derived one.

    Its answer may change after an earlier Reject (Reject, Accept, Reject),
    so each deliberate Reject of one Invite is a new activity.  Under the
    id derived from (actor, Invite), kept for the automatic answer, a later
    Reject would rebuild the first one and the CASE_MANAGER would drop it
    as a redelivery.
    """
    finder, finder_dl = finder_actor_and_dl
    owner = _persist_actor(finder_dl, "Vendor Co")
    case, _, participant_id = _build_active_embargo_case(
        finder_dl, owner.id_, finder.id_
    )
    proposal, _ = _open_revision(
        finder_dl, case.id_, owner.id_, participant_id
    )
    request = RejectEmbargoTriggerRequest(
        actor_id=finder.id_, case_id=case.id_, proposal_id=proposal.id_
    )
    adapter = TriggerActivityAdapter(finder_dl)

    result = run_in_act(
        SvcRejectEmbargoUseCase(
            finder_dl,
            request,
            trigger_activity=adapter,
            sync_port=SyncActivityAdapter(finder_dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )
    derived_id, _ = adapter.reject_embargo(
        proposal_id=proposal.id_,
        case_id=case.id_,
        actor=finder.id_,
        derived_id=True,
        at=authored_at(),
    )

    assert activity_of(result)["id"] != derived_id


@pytest.mark.spec("EP-09-008")
@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("VAM-05-009")
@pytest.mark.spec("RF-08-001")
def test_manager_reject_embargo_commits_the_decision(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The owner-manager's reject is Update(EmbargoEvent{status: REJECTED}).

    It rejects the proposal and is committed as the owner's decision
    (ADR-0122, #4085), never as a consent answer to the Invite.  Every
    replica learns it from the committed entry, so the ``Reject`` itself is
    addressed to nobody (CLP-10-001).
    """
    owner, dl = owner_actor_and_dl
    case, proposal_id = _case_with_open_proposal(dl, owner.id_)
    embargo_id = case.proposed_embargo_ids[0]

    result = run_in_act(
        SvcRejectEmbargoUseCase(
            dl,
            RejectEmbargoTriggerRequest(
                actor_id=owner.id_, case_id=case.id_, proposal_id=proposal_id
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
            clock=SystemClock(),
        )
    )

    activity = activity_of(result)
    assert activity["type"] == "Update"
    assert activity["object"]["id"] == embargo_id
    assert activity["context"] == case.id_
    # The decision names the Invite the trigger resolved (ADR-0180).
    assert activity["inReplyTo"] == proposal_id
    updated = cast(VulnerabilityCase, dl.read(case.id_))
    assert updated.current_status.em.state == EM.NONE
    assert updated.proposed_embargo_ids == []
    committed = committed_semantic_types(dl, case.id_)
    assert MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE.value in committed
    assert (
        MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE.value
        not in committed
    )
    assert not activity.get("to")


@pytest.mark.spec("EP-09-008")
@pytest.mark.spec("EMB-15-004")
def test_non_manager_owner_reject_asks_the_manager_to_reject(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """An owner that is not the CASE_MANAGER sends its rejection to it.

    The queued activity is Update(EmbargoEvent{status: REJECTED}), recorded as a
    pending ``reject_embargo_proposal_on_case`` assertion; nothing moves on
    the owner's replica, its own consent row included (ADR-0122).
    """
    owner, dl = owner_actor_and_dl
    manager = _persist_actor(dl, "Case Manager")
    case, proposal_id, embargo_id, owner_pid = _case_owned_by_non_manager(
        dl, owner.id_, manager.id_
    )

    result = run_in_act(
        SvcRejectEmbargoUseCase(
            dl,
            RejectEmbargoTriggerRequest(
                actor_id=owner.id_, case_id=case.id_, proposal_id=proposal_id
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
            clock=SystemClock(),
        )
    )

    activity = activity_of(result)
    assert activity["object"]["id"] == embargo_id
    assert activity["context"] == case.id_
    updated = cast(VulnerabilityCase, dl.read(case.id_))
    assert updated.current_status.em.state == EM.PROPOSED
    assert updated.proposed_embargo_ids == [embargo_id]
    owner_participant = cast(as_CaseParticipant, dl.read(owner_pid))
    assert (
        owner_participant.consent_for(embargo_id)
        == EmbargoConsentState.INVITED
    )
    _assert_asked_case_manager(
        dl,
        actor_id=owner.id_,
        case_id=case.id_,
        manager_id=manager.id_,
        activity_type="Update",
        semantic_type=MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE.value,
    )


@pytest.mark.spec("MSM-07-004")
@pytest.mark.spec("MSM-07-017")
def test_non_owner_manager_reject_is_consent_and_moves_no_register_entry(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """A CASE_MANAGER that is not the owner declines the terms, nothing more.

    Its own consent is its row's ``Update(EmbargoConsent)``, never a
    ``Reject(Invite(EmbargoEvent))``, which from the CASE_MANAGER is the
    abandonment of the proposal (MSM-07-004, ADR-0152); the proposal stays
    open and EM stays PROPOSED (ADR-0122).
    """
    manager, dl = owner_actor_and_dl
    owner = _persist_actor(dl, "Vendor Co")
    case, proposal_id, embargo_id, _ = _case_owned_by_non_manager(
        dl, owner.id_, manager.id_
    )

    result = run_in_act(
        SvcRejectEmbargoUseCase(
            dl,
            RejectEmbargoTriggerRequest(
                actor_id=manager.id_, case_id=case.id_, proposal_id=proposal_id
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
            clock=SystemClock(),
        )
    )

    # It reports the Update it committed (TRIG-04-001).
    activity = activity_of(result)
    assert activity["type"] == "Update"
    assert activity["object"]["embargoId"] == embargo_id
    assert activity["object"]["state"] == EmbargoConsentState.DECLINED.value
    assert not dl.list_objects("Reject")
    updated = cast(VulnerabilityCase, dl.read(case.id_))
    assert updated.current_status.em.state == EM.PROPOSED
    assert updated.proposed_embargo_ids == [embargo_id]
    manager_participant = cast(
        as_CaseParticipant,
        dl.read(updated.actor_participant_index[manager.id_]),
    )
    assert (
        manager_participant.consent_for(embargo_id)
        == EmbargoConsentState.DECLINED
    )
    committed = committed_semantic_types(dl, case.id_)
    assert UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE in committed
    assert (
        MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE.value
        not in committed
    )
    assert (
        MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE.value not in committed
    )


def _owner_manager_revision_after_disclosure(
    dl: SqliteDataLayer, owner_id: str
) -> tuple[VulnerabilityCase, str, str]:
    """An owner-manager's case in REVISE with P set; the revision is last open."""
    finder = _persist_actor(dl, "Finder")
    case, _, participant_id = _build_active_embargo_case(
        dl, owner_id, finder.id_
    )
    proposal, revision_id = _open_revision(
        dl, case.id_, owner_id, participant_id
    )
    case = cast(VulnerabilityCase, dl.read(case.id_))
    case.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
    dl.save(case)
    return case, proposal.id_, revision_id


def _reject_as_owner(
    dl: SqliteDataLayer, owner_id: str, case_id: str, proposal_id: str
) -> object:
    return run_in_act(
        SvcRejectEmbargoUseCase(
            dl,
            RejectEmbargoTriggerRequest(
                actor_id=owner_id, case_id=case_id, proposal_id=proposal_id
            ),
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
            clock=SystemClock(),
        )
    )


@pytest.mark.spec("EMB-04-002")
@pytest.mark.spec("MSM-07-009")
@pytest.mark.spec("EMB-13-005")
def test_manager_reject_after_disclosure_rejects_then_terminates(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The owner-manager's EJ with P set never leaves the prior terms standing.

    It commits the ``Reject`` (the ``REJECT`` step) and then its own
    ``Update`` (the ``TERMINATE`` step, with the threat signal as its cause)
    in the same act (MSM-07-032).
    """
    owner, dl = owner_actor_and_dl
    case, proposal_id, revision_id = _owner_manager_revision_after_disclosure(
        dl, owner.id_
    )
    active_id = case.active_embargo_id
    assert active_id is not None

    _reject_as_owner(dl, owner.id_, case.id_, proposal_id)

    updated = cast(VulnerabilityCase, dl.read(case.id_))
    assert updated.em_state == EM.EXITED
    assert updated.embargo_register_status(revision_id) is (
        EmbargoRegisterStatus.REJECTED
    )
    assert updated.embargo_register_status(active_id) is (
        EmbargoRegisterStatus.TERMINATED
    )
    entries = ledger_entries(dl, case.id_)
    types = [str(e.semantic_type) for e in entries]
    reject = MessageSemantics.REJECT_EMBARGO_PROPOSAL_ON_CASE.value
    terminate = MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value
    assert types.index(reject) < types.index(terminate)
    # Stored as the CASE_MANAGER's ledgered Update states it (EMB-13-010).
    assert updated.embargo_termination == EmbargoTermination.threat(
        [ThreatSignal.P]
    ).stated(entries[types.index(terminate)].log_object_id)


@pytest.mark.spec("MSM-07-009")
@pytest.mark.spec("CLP-07-015")
def test_manager_reject_after_disclosure_with_a_refused_termination_commits_neither(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refused termination leaves the act uncommitted, the Reject included."""
    owner, dl = owner_actor_and_dl
    case, proposal_id, revision_id = _owner_manager_revision_after_disclosure(
        dl, owner.id_
    )
    before = committed_semantic_types(dl, case.id_)

    def _refuse(*_args: object, **_kwargs: object) -> NoReturn:
        raise VultronInvalidStateTransitionError("termination refused")

    monkeypatch.setattr(termination_commit, "decide_termination", _refuse)
    with pytest.raises(VultronError):
        _reject_as_owner(dl, owner.id_, case.id_, proposal_id)

    assert committed_semantic_types(dl, case.id_) == before
    kept = cast(VulnerabilityCase, dl.read(case.id_))
    assert kept.proposed_embargo_ids == [revision_id]
    assert kept.em_state == EM.REVISE


@pytest.mark.spec("MSM-07-009")
@pytest.mark.spec("CLP-07-015")
def test_manager_reject_after_disclosure_failing_after_the_update_commits_neither(
    owner_actor_and_dl: tuple[as_Service, SqliteDataLayer],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failure after the ``Update`` commits rolls back the whole act.

    The termination's stub re-issue runs after its ``Update`` entry commits;
    when it fails, neither entry is kept and the prior terms are not left
    standing by a fallback (MSM-07-032).
    """
    owner, dl = owner_actor_and_dl
    case, proposal_id, revision_id = _owner_manager_revision_after_disclosure(
        dl, owner.id_
    )
    before = committed_semantic_types(dl, case.id_)

    monkeypatch.setattr(
        ReissueStubInvitesNode, "update", lambda _self: Status.FAILURE
    )
    with pytest.raises(VultronError):
        _reject_as_owner(dl, owner.id_, case.id_, proposal_id)

    assert committed_semantic_types(dl, case.id_) == before
    kept = cast(VulnerabilityCase, dl.read(case.id_))
    assert kept.proposed_embargo_ids == [revision_id]
    assert kept.em_state == EM.REVISE
