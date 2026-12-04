#!/usr/bin/env python
"""Tests for the embargo revision relay ledger effect nodes (EP-09-007).

Covers the relay classifier, the four apply nodes and their slots in
``AddLogEntryReceivedBT``.  Each test runs in the participant's replica
store (``PARTICIPANT_ACTOR_ID``, see ``conftest.py``) and applies an entry the
CASE_MANAGER committed (ADR-0108, ADR-0113).
"""

from datetime import timedelta
from typing import Any, cast

import pytest
from py_trees.behaviour import Behaviour
from py_trees.common import Status

from test.core.behaviors.sync.nodes.conftest import (
    CASE_ID,
    OWNER_ACTOR_ID,
    PARTICIPANT_ACTOR_ID,
    _make_event,
    _to_persistable_entry,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.embargo_register import (
    activate,
    propose,
    write_consent_rows,
)
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.embargo.nodes import (
    ApplyEmbargoAcceptanceFromLedgerNode,
    ApplyEmbargoInviteFromLedgerNode,
    ApplyEmbargoProposalFromLedgerNode,
    ApplyEmbargoRejectionFromLedgerNode,
)
from vultron.core.behaviors.embargo.nodes.relay import (
    EMBARGO_INVITE_SEMANTIC_TYPE,
)
from vultron.core.behaviors.sync.add_log_entry_tree import (
    create_add_log_entry_tree,
)
from vultron.core.behaviors.sync.nodes.event_conditions import (
    IsEmbargoInviteRelayEventNode,
    IsEmbargoProposalEventNode,
    is_relayed_embargo_invite,
)
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.use_cases.received.sync import (
    AddLedgerEntryReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronWiringError

MANAGER_ACTOR_ID = "https://example.org/actors/case-manager"
PROPOSER_ACTOR_ID = "https://example.org/actors/vendor2"
ACTIVE_EMBARGO_ID = f"{CASE_ID}/embargo_events/e0"
REVISION_ID = f"{CASE_ID}/embargo_events/e1"
PROPOSAL_ID = "https://example.org/activities/propose-e1"
INVITE_ID = "https://example.org/activities/invite-e1"
_DEADLINE = "2026-10-07T12:00:00+00:00"


def _iso(days: int) -> str:
    return (now_utc() + timedelta(days=days)).isoformat()


def _embargo_snapshot(embargo_id: str = REVISION_ID) -> dict[str, Any]:
    """The inline ``EmbargoEvent`` a canonical entry carries (CLP-10-017)."""
    return {
        "type": "EmbargoEvent",
        "published": "2026-01-01T00:00:00+00:00",
        "id": embargo_id,
        "context": CASE_ID,
        "endTime": _iso(60),
    }


def _invite_snapshot(
    *,
    actor: str = MANAGER_ACTOR_ID,
    attributed_to: str | None = PROPOSER_ACTOR_ID,
    to: list[str] | None = None,
    embargo: object = None,
    end_time: str | None = _DEADLINE,
) -> dict[str, Any]:
    snapshot: dict[str, Any] = {
        "type": "Invite",
        "published": "2026-01-01T00:00:00+00:00",
        "id": INVITE_ID,
        "actor": actor,
        "to": to if to is not None else [PARTICIPANT_ACTOR_ID],
        "context": CASE_ID,
        "object": embargo if embargo is not None else _embargo_snapshot(),
    }
    if attributed_to is not None:
        snapshot["attributedTo"] = attributed_to
    if end_time is not None:
        snapshot["endTime"] = end_time
    return snapshot


def _proposal_snapshot(embargo: object = None) -> dict[str, Any]:
    return {
        "type": "Invite",
        "published": "2026-01-01T00:00:00+00:00",
        "id": PROPOSAL_ID,
        "actor": PROPOSER_ACTOR_ID,
        "to": [MANAGER_ACTOR_ID],
        "context": CASE_ID,
        "object": embargo if embargo is not None else _embargo_snapshot(),
    }


def _answer_snapshot(verb: str, actor: str) -> dict[str, Any]:
    return {
        "type": verb,
        "actor": actor,
        "to": [MANAGER_ACTOR_ID],
        "context": CASE_ID,
        "object": _invite_snapshot(to=[actor]),
    }


def _entry(semantic_type: str, snapshot: dict[str, Any]) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id=str(snapshot.get("id") or f"urn:{semantic_type}"),
            semantic_type=semantic_type,
            payload_snapshot={
                "id": str(snapshot.get("id") or f"urn:{semantic_type}"),
                **snapshot,
            },
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )


def _participant(
    datalayer: SqliteDataLayer,
    case: VulnerabilityCase,
    actor_id: str,
    consents: dict[str, EmbargoConsentState] | None = None,
    **kw: Any,
) -> str:
    """Seat *actor_id* holding one consent row per ``embargo id -> state``.

    Every other register entry gets the ``UNINVITED`` row the case gives a
    participant as it joins (ADR-0122).
    """
    participant = make(
        CaseParticipant,
        attributed_to=actor_id,
        context=CASE_ID,
        embargo_consents=[
            EmbargoConsent(embargo_id=embargo_id, state=state)
            for embargo_id, state in (consents or {}).items()
        ],
        **kw,
    )
    case.add_participant(participant)
    datalayer.create(participant)
    return participant.id_


@pytest.fixture
def revising_case(datalayer: SqliteDataLayer) -> VulnerabilityCase:
    """A replica case with an active embargo and a CASE_MANAGER.

    The owner, the participant and the proposer are all signatories of the
    active embargo.
    """
    active = make(
        EmbargoEvent,
        id_=ACTIVE_EMBARGO_ID,
        context=CASE_ID,
        end_time=now_utc() + timedelta(days=30),
    )
    datalayer.create(active)
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    activate(case, ACTIVE_EMBARGO_ID)
    _participant(
        datalayer,
        case,
        MANAGER_ACTOR_ID,
        {ACTIVE_EMBARGO_ID: EmbargoConsentState.AGREED},
        case_roles=[CVDRole.CASE_MANAGER],
    )
    for actor_id in (OWNER_ACTOR_ID, PARTICIPANT_ACTOR_ID, PROPOSER_ACTOR_ID):
        _participant(
            datalayer,
            case,
            actor_id,
            {ACTIVE_EMBARGO_ID: EmbargoConsentState.AGREED},
        )
    datalayer.save(case)
    return case


def _run(
    bridge: BTBridge, node: Behaviour, entry: CaseLedgerEntry
) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=node,
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=_make_event(entry, actor_id=MANAGER_ACTOR_ID),
    )


def _case(datalayer: SqliteDataLayer) -> VulnerabilityCase:
    return cast(VulnerabilityCase, datalayer.read(CASE_ID))


def _record(datalayer: SqliteDataLayer, actor_id: str) -> CaseParticipant:
    case = _case(datalayer)
    return cast(
        CaseParticipant,
        datalayer.read(case.actor_participant_index[actor_id]),
    )


def _replay_proposal(bridge: BTBridge) -> None:
    result = _run(
        bridge,
        ApplyEmbargoProposalFromLedgerNode(name="Proposal"),
        _entry("invite_to_embargo_on_case", _proposal_snapshot()),
    )
    assert result.status == Status.SUCCESS


# ---------------------------------------------------------------------------
# Classifier: a relayed Invite versus the proposal (EP-09-002, PCR-08-010)
# ---------------------------------------------------------------------------


class TestIsRelayedEmbargoInvite:
    @pytest.mark.spec("EP-09-007")
    def test_manager_emission_attributed_to_proposer_is_a_relay(
        self, datalayer: SqliteDataLayer, revising_case: VulnerabilityCase
    ) -> None:
        assert is_relayed_embargo_invite(
            _invite_snapshot(), revising_case, datalayer
        )

    @pytest.mark.spec("PCR-08-010")
    def test_third_party_attribution_by_a_non_manager_is_the_proposal(
        self, datalayer: SqliteDataLayer, revising_case: VulnerabilityCase
    ) -> None:
        spoofed = _invite_snapshot(
            actor=PROPOSER_ACTOR_ID, attributed_to=OWNER_ACTOR_ID
        )
        assert not is_relayed_embargo_invite(spoofed, revising_case, datalayer)

    @pytest.mark.spec("EP-09-007")
    def test_no_attribution_is_the_proposal(
        self, datalayer: SqliteDataLayer, revising_case: VulnerabilityCase
    ) -> None:
        assert not is_relayed_embargo_invite(
            _invite_snapshot(attributed_to=None), revising_case, datalayer
        )

    @pytest.mark.spec("EP-09-007")
    def test_self_attribution_is_the_proposal(
        self, datalayer: SqliteDataLayer, revising_case: VulnerabilityCase
    ) -> None:
        assert not is_relayed_embargo_invite(
            _invite_snapshot(attributed_to=MANAGER_ACTOR_ID),
            revising_case,
            datalayer,
        )

    @pytest.mark.spec("EP-09-007")
    def test_without_a_case_authorship_alone_decides(
        self, datalayer: SqliteDataLayer
    ) -> None:
        assert is_relayed_embargo_invite(_invite_snapshot(), None, datalayer)

    @pytest.mark.spec("OID-01-006")
    def test_slash_spelled_manager_emission_is_still_a_relay(
        self, datalayer: SqliteDataLayer, revising_case: VulnerabilityCase
    ) -> None:
        """The snapshot keeps the manager's trailing slash; the stored role
        holder has none, and the two still name one actor."""
        assert is_relayed_embargo_invite(
            _invite_snapshot(actor=MANAGER_ACTOR_ID + "/"),
            revising_case,
            datalayer,
        )

    @pytest.mark.spec("OID-01-006")
    def test_slash_spelled_self_attribution_is_the_proposal(
        self, datalayer: SqliteDataLayer, revising_case: VulnerabilityCase
    ) -> None:
        """``attributedTo`` naming the sender in the other spelling is the
        sender itself, not a third party."""
        assert not is_relayed_embargo_invite(
            _invite_snapshot(
                actor=PROPOSER_ACTOR_ID,
                attributed_to=PROPOSER_ACTOR_ID + "/",
            ),
            None,
            datalayer,
        )


# ---------------------------------------------------------------------------
# ApplyEmbargoProposalFromLedgerNode
# ---------------------------------------------------------------------------


class TestApplyEmbargoProposal:
    @pytest.mark.spec("EP-09-007")
    @pytest.mark.spec("EMB-18-003")
    def test_revision_moves_replica_to_revise_and_stores_the_embargo(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        _replay_proposal(bridge)

        case = _case(datalayer)
        assert case.current_status.em.state == EM.REVISE
        assert case.active_embargo_id == ACTIVE_EMBARGO_ID
        assert case.proposed_embargo_ids == [REVISION_ID]
        assert case.pending_embargo_proposal_index[REVISION_ID] == PROPOSAL_ID
        assert isinstance(datalayer.read(REVISION_ID), EmbargoEvent)

    @pytest.mark.spec("EMB-18-003")
    def test_an_inline_embargo_of_another_case_is_refused(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """A carried copy is stored only when it belongs to this case."""
        foreign = {**_embargo_snapshot(), "context": "https://example.org/x"}
        result = _run(
            bridge,
            ApplyEmbargoProposalFromLedgerNode(name="Proposal"),
            _entry("invite_to_embargo_on_case", _proposal_snapshot(foreign)),
        )

        assert result.status == Status.FAILURE
        assert datalayer.read(REVISION_ID) is None
        assert _case(datalayer).proposed_embargo_ids == []

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("CLP-07-013")
    def test_copies_the_step_and_writes_no_consent_row(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """The proposal entry is its register step alone (ADR-0122).

        The proposer's ``AGREED`` and every other participant's ``UNINVITED``
        row are the CASE_MANAGER's own ``Create(EmbargoConsent)`` entries,
        which the consent slot copies; this slot runs no lifecycle logic and
        writes no row (ADR-0124).
        """
        before = {
            actor_id: list(_record(datalayer, actor_id).embargo_consents)
            for actor_id in (PROPOSER_ACTOR_ID, PARTICIPANT_ACTOR_ID)
        }

        _replay_proposal(bridge)

        for actor_id, rows in before.items():
            assert _record(datalayer, actor_id).embargo_consents == rows
        assert _record(datalayer, PROPOSER_ACTOR_ID).is_signatory(
            ACTIVE_EMBARGO_ID
        )

    @pytest.mark.spec("CM-23-016")
    def test_a_repeated_proposal_entry_is_in_place(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """A replayed entry whose step is already applied is a no-op."""
        _replay_proposal(bridge)
        _replay_proposal(bridge)

        assert _case(datalayer).proposed_embargo_ids == [REVISION_ID]

    @pytest.mark.spec("EP-09-007")
    def test_keeps_an_existing_pending_index_entry(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        revising_case.pending_embargo_proposal_index[REVISION_ID] = INVITE_ID
        datalayer.save(revising_case)

        _replay_proposal(bridge)

        index = _case(datalayer).pending_embargo_proposal_index
        assert index[REVISION_ID] == INVITE_ID

    @pytest.mark.spec("EP-09-002")
    @pytest.mark.spec("EP-09-007")
    def test_managers_self_relayed_invite_writes_no_row(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """The manager's own terms relayed to one participant (#4085).

        Self-attributed, so it lands in this proposal slot.  Its ``PROPOSE``
        is the step the manager's proposal entry already applied, and its
        recipient's ``INVITED`` row is the manager's next entry, an
        ``Update(EmbargoConsent)`` (ADR-0124), so here it writes no row.
        """
        newcomer = "https://example.org/actors/newcomer"
        _participant(datalayer, revising_case, newcomer)
        datalayer.save(revising_case)

        result = _run(
            bridge,
            ApplyEmbargoProposalFromLedgerNode(name="Proposal"),
            _entry(
                "invite_to_embargo_on_case",
                _invite_snapshot(
                    attributed_to=MANAGER_ACTOR_ID, to=[newcomer]
                ),
            ),
        )

        assert result.status == Status.SUCCESS
        assert _case(datalayer).proposed_embargo_ids == [REVISION_ID]
        record = _record(datalayer, newcomer)
        assert record.held_row(REVISION_ID) is None

    @pytest.mark.spec("SYNC-12-001")
    def test_partial_replica_without_the_case_skips(
        self, bridge: BTBridge, datalayer: SqliteDataLayer
    ) -> None:
        _replay_proposal(bridge)
        assert datalayer.read(REVISION_ID) is None

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.spec("EMB-18-003")
    def test_unreconstructable_embargo_fails(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        result = _run(
            bridge,
            ApplyEmbargoProposalFromLedgerNode(name="Proposal"),
            _entry(
                "invite_to_embargo_on_case",
                _proposal_snapshot(embargo=REVISION_ID),
            ),
        )
        assert result.status == Status.FAILURE
        assert _case(datalayer).current_status.em.state == EM.ACTIVE

    @pytest.mark.spec("SYNC-12-001")
    def test_malformed_inline_embargo_fails(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        malformed = {"type": "EmbargoEvent", "id": REVISION_ID}
        result = _run(
            bridge,
            ApplyEmbargoProposalFromLedgerNode(name="Proposal"),
            _entry(
                "invite_to_embargo_on_case",
                _proposal_snapshot(embargo=malformed),
            ),
        )
        assert result.status == Status.FAILURE
        assert datalayer.read(REVISION_ID) is None


# ---------------------------------------------------------------------------
# ApplyEmbargoInviteFromLedgerNode
# ---------------------------------------------------------------------------


def _proposers_invite() -> dict[str, Any]:
    """A relayed Invite whose proposer is this store's actor."""
    return _invite_snapshot(
        attributed_to=PARTICIPANT_ACTOR_ID, to=[OWNER_ACTOR_ID]
    )


@pytest.fixture
def revision_registered(
    datalayer: SqliteDataLayer, revising_case: VulnerabilityCase
) -> VulnerabilityCase:
    """*revising_case* with the revision an open proposal, as a replica holds
    it once the proposal's entry is replayed (the relay follows it)."""
    propose(revising_case, REVISION_ID)
    datalayer.save(revising_case)
    write_consent_rows(datalayer, revising_case)
    return revising_case


@pytest.mark.spec("SYNC-12-001")
def test_a_relayed_invite_for_an_unregistered_embargo_fails(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    revising_case: VulnerabilityCase,
) -> None:
    """A relay replayed before its proposal is a gap, not a partial replica.

    The invitee's record is here, so skipping with SUCCESS would mark the
    entry applied and lose the Invite; the node fails instead and writes no
    row.
    """
    before = list(_record(datalayer, PARTICIPANT_ACTOR_ID).embargo_consents)
    result = _run(
        bridge,
        ApplyEmbargoInviteFromLedgerNode(name="Invite"),
        _entry("invite_to_embargo_on_case", _invite_snapshot()),
    )
    assert result.status == Status.FAILURE
    assert _record(datalayer, PARTICIPANT_ACTOR_ID).embargo_consents == before


@pytest.mark.spec("SYNC-12-001")
def test_a_relayed_invite_to_an_invitee_whose_record_is_missing_skips(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    revision_registered: VulnerabilityCase,
) -> None:
    """The roster names the invitee but its record has not arrived: skip.

    A partial replica (Regime 2, ADR-0087) is not a replay gap, so the node
    succeeds without writing a row rather than raising.
    """
    newcomer = "https://example.org/actors/newcomer"
    revision_registered.actor_participant_index[newcomer] = (
        f"{CASE_ID}/participants/not-yet-here"
    )
    datalayer.save(revision_registered)

    result = _run(
        bridge,
        ApplyEmbargoInviteFromLedgerNode(name="Invite"),
        _entry("invite_to_embargo_on_case", _invite_snapshot(to=[newcomer])),
    )

    assert result.status == Status.SUCCESS


@pytest.mark.usefixtures("revision_registered")
class TestApplyEmbargoInvite:
    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("EP-09-004")
    def test_the_relayed_invite_writes_no_row(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """The invitee's ``INVITED`` row and RSVP deadline are the manager's
        next entry, an ``Update(EmbargoConsent)`` the consent slot copies
        (ADR-0124, CM-28-023); the Invite's own slot changes no row."""
        before = list(
            _record(datalayer, PARTICIPANT_ACTOR_ID).embargo_consents
        )

        result = _run(
            bridge,
            ApplyEmbargoInviteFromLedgerNode(name="Invite"),
            _entry("invite_to_embargo_on_case", _invite_snapshot()),
        )

        assert result.status == Status.SUCCESS
        record = _record(datalayer, PARTICIPANT_ACTOR_ID)
        assert record.embargo_consents == before
        assert record.is_signatory(ACTIVE_EMBARGO_ID)

    @pytest.mark.spec("EP-09-010")
    def test_more_than_one_recipient_fails(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        result = _run(
            bridge,
            ApplyEmbargoInviteFromLedgerNode(name="Invite"),
            _entry(
                "invite_to_embargo_on_case",
                _invite_snapshot(to=[PARTICIPANT_ACTOR_ID, OWNER_ACTOR_ID]),
            ),
        )
        assert result.status == Status.FAILURE

    @pytest.mark.spec("EP-09-007")
    def test_invitee_without_a_record_here_is_skipped(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        result = _run(
            bridge,
            ApplyEmbargoInviteFromLedgerNode(name="Invite"),
            _entry(
                "invite_to_embargo_on_case",
                _invite_snapshot(to=["https://example.org/actors/stranger"]),
            ),
        )
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("EP-08-002")
    @pytest.mark.spec("EP-04-011")
    def test_the_proposers_replica_indexes_the_invite(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """A creation-time revision has no proposal activity, so the relayed
        Invite is how the proposer's replica learns what to select."""
        result = _run(
            bridge,
            ApplyEmbargoInviteFromLedgerNode(name="Invite"),
            _entry("invite_to_embargo_on_case", _proposers_invite()),
        )

        assert result.status == Status.SUCCESS
        assert _case(datalayer).pending_embargo_proposal_index == {
            REVISION_ID: INVITE_ID
        }

    @pytest.mark.spec("OID-01-006")
    @pytest.mark.spec("EP-08-002")
    def test_a_slash_spelled_proposer_attribution_still_indexes_the_invite(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """The relay's ``attributedTo`` keeps the proposer's trailing slash;
        it still names this replica's actor, so the Invite is indexed."""
        result = _run(
            bridge,
            ApplyEmbargoInviteFromLedgerNode(name="Invite"),
            _entry(
                "invite_to_embargo_on_case",
                _invite_snapshot(
                    attributed_to=PARTICIPANT_ACTOR_ID + "/",
                    to=[OWNER_ACTOR_ID],
                ),
            ),
        )

        assert result.status == Status.SUCCESS
        assert _case(datalayer).pending_embargo_proposal_index == {
            REVISION_ID: INVITE_ID
        }

    @pytest.mark.spec("EP-08-002")
    def test_the_proposers_replica_keeps_its_own_proposal_id(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """The propose trigger indexed the proposer's own activity first."""
        revising_case.pending_embargo_proposal_index = {
            REVISION_ID: PROPOSAL_ID
        }
        datalayer.save(revising_case)

        result = _run(
            bridge,
            ApplyEmbargoInviteFromLedgerNode(name="Invite"),
            _entry("invite_to_embargo_on_case", _proposers_invite()),
        )

        assert result.status == Status.SUCCESS
        assert _case(datalayer).pending_embargo_proposal_index == {
            REVISION_ID: PROPOSAL_ID
        }

    @pytest.mark.spec("EP-08-003")
    @pytest.mark.spec("EMB-17-003")
    @pytest.mark.spec("EMB-17-014")
    def test_a_reinvite_to_the_embargo_in_force_indexes_nothing(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """A re-invite names the in-force embargo's proposer (ADR-0152), but
        that embargo is decided, so the proposer's replica indexes no open
        proposal for it, as the CASE_MANAGER's store holds none."""
        result = _run(
            bridge,
            ApplyEmbargoInviteFromLedgerNode(name="Invite"),
            _entry(
                "invite_to_embargo_on_case",
                _invite_snapshot(
                    attributed_to=PARTICIPANT_ACTOR_ID,
                    to=[OWNER_ACTOR_ID],
                    embargo=_embargo_snapshot(ACTIVE_EMBARGO_ID),
                ),
            ),
        )

        assert result.status == Status.SUCCESS
        assert _case(datalayer).pending_embargo_proposal_index == {}

    @pytest.mark.spec("EP-04-011")
    def test_the_invitees_replica_writes_no_index(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
    ) -> None:
        """An index entry here would make the invitee's idempotency guard
        read its Invite as already answered; it indexes when it answers."""
        result = _run(
            bridge,
            ApplyEmbargoInviteFromLedgerNode(name="Invite"),
            _entry("invite_to_embargo_on_case", _invite_snapshot()),
        )

        assert result.status == Status.SUCCESS
        assert _case(datalayer).pending_embargo_proposal_index == {}


# ---------------------------------------------------------------------------
# ApplyEmbargoAcceptanceFromLedgerNode / ApplyEmbargoRejectionFromLedgerNode
# ---------------------------------------------------------------------------

_ANSWER_SEMANTIC_TYPE = {
    "Accept": "accept_invite_to_embargo_on_case",
    "Reject": "reject_invite_to_embargo_on_case",
}


def _answer_node(
    verb: str,
) -> (
    ApplyEmbargoAcceptanceFromLedgerNode | ApplyEmbargoRejectionFromLedgerNode
):
    if verb == "Accept":
        return ApplyEmbargoAcceptanceFromLedgerNode(name="Acceptance")
    return ApplyEmbargoRejectionFromLedgerNode(name="Rejection")


def _replay_answer(
    bridge: BTBridge, verb: str, actor: str
) -> BTExecutionResult:
    return _run(
        bridge,
        _answer_node(verb),
        _entry(_ANSWER_SEMANTIC_TYPE[verb], _answer_snapshot(verb, actor)),
    )


def _replay_proposal_with_rows(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """The proposal, then the rows its ``Create(EmbargoConsent)`` entries carry."""
    _replay_proposal(bridge)
    write_consent_rows(datalayer, _case(datalayer))


class TestApplyEmbargoAnswers:
    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("MSM-07-003")
    @pytest.mark.spec("MSM-07-004")
    @pytest.mark.parametrize("verb", ["Accept", "Reject"])
    @pytest.mark.parametrize("actor", [PARTICIPANT_ACTOR_ID, OWNER_ACTOR_ID])
    @pytest.mark.spec("MSM-07-011")
    @pytest.mark.spec("MSM-07-013")
    def test_an_answer_copies_the_row_it_states_and_decides_nothing(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
        verb: str,
        actor: str,
    ) -> None:
        """An answer's entry is its sender's row's entry (ADR-0122).

        The slot copies the ``AGREED`` or ``DECLINED`` row the answer states,
        the owner's included; it decides no proposal, and the signatory
        stays bound by the embargo in force.
        """
        _replay_proposal_with_rows(bridge, datalayer)

        result = _replay_answer(bridge, verb, actor)

        assert result.status == Status.SUCCESS, result.feedback_message
        case = _case(datalayer)
        assert case.current_status.em.state == EM.REVISE
        assert case.active_embargo_id == ACTIVE_EMBARGO_ID
        assert case.proposed_embargo_ids == [REVISION_ID]
        record = _record(datalayer, actor)
        assert record.consent_for(REVISION_ID) is (
            EmbargoConsentState.AGREED
            if verb == "Accept"
            else EmbargoConsentState.DECLINED
        )
        assert record.is_signatory(ACTIVE_EMBARGO_ID)

    @pytest.mark.spec("OID-01-006")
    @pytest.mark.spec("CM-23-016")
    @pytest.mark.parametrize("verb", ["Accept", "Reject"])
    def test_a_slash_spelled_answer_copies_the_canonical_row(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
        verb: str,
    ) -> None:
        """The answer's snapshot keeps the sender's trailing slash; the row
        it states is copied onto the sender's canonically keyed record."""
        _replay_proposal_with_rows(bridge, datalayer)

        result = _replay_answer(bridge, verb, PARTICIPANT_ACTOR_ID + "/")

        assert result.status == Status.SUCCESS, result.feedback_message
        assert _record(datalayer, PARTICIPANT_ACTOR_ID).consent_for(
            REVISION_ID
        ) is (
            EmbargoConsentState.AGREED
            if verb == "Accept"
            else EmbargoConsentState.DECLINED
        )

    @pytest.mark.spec("SYNC-12-003")
    @pytest.mark.parametrize("verb", ["Accept", "Reject"])
    def test_a_repeated_answer_replays_as_a_no_op(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
        verb: str,
    ) -> None:
        """An answer already in place is no fault on a second delivery."""
        _replay_proposal_with_rows(bridge, datalayer)
        entry = _entry(
            _ANSWER_SEMANTIC_TYPE[verb],
            _answer_snapshot(verb, PARTICIPANT_ACTOR_ID),
        )
        for _ in range(2):
            assert _run(bridge, _answer_node(verb), entry).status == (
                Status.SUCCESS
            )

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.parametrize("verb", ["Accept", "Reject"])
    def test_an_answer_whose_row_is_missing_is_refused_not_patched(
        self,
        bridge: BTBridge,
        datalayer: SqliteDataLayer,
        revising_case: VulnerabilityCase,
        verb: str,
    ) -> None:
        """No row to start from: the entry is refused, nothing is written."""
        _replay_proposal(bridge)
        before = list(
            _record(datalayer, PARTICIPANT_ACTOR_ID).embargo_consents
        )

        result = _replay_answer(bridge, verb, PARTICIPANT_ACTOR_ID)

        assert result.status == Status.FAILURE
        assert (
            _record(datalayer, PARTICIPANT_ACTOR_ID).embargo_consents == before
        )

    @pytest.mark.spec("SYNC-12-001")
    @pytest.mark.parametrize("verb", ["Accept", "Reject"])
    def test_answers_skip_on_a_partial_replica(
        self, bridge: BTBridge, verb: str
    ) -> None:
        result = _replay_answer(bridge, verb, PARTICIPANT_ACTOR_ID)
        assert result.status == Status.SUCCESS


# ---------------------------------------------------------------------------
# The add-log-entry tree reaches every relay node (EP-09-007, RSH-08-004)
# ---------------------------------------------------------------------------


@pytest.mark.spec("EP-09-007")
@pytest.mark.spec("RSH-08-004")
def test_add_log_entry_tree_carries_a_slot_per_relay_semantic_type() -> None:
    names = {
        node.name
        for node in create_add_log_entry_tree(
            sender_rule=AddLedgerEntryReceivedUseCase.sender_entitlement
        ).iterate()
    }
    for label in (
        "EmbargoProposal",
        "EmbargoInviteRelay",
        "EmbargoAcceptance",
        "EmbargoRejection",
        "EmbargoAbandonment",
        "EmbargoActivation",
        "EmbargoProposalRejection",
    ):
        assert any(label in name for name in names), label


@pytest.mark.spec("EP-09-007")
@pytest.mark.parametrize(
    "node_cls", [IsEmbargoProposalEventNode, IsEmbargoInviteRelayEventNode]
)
def test_classifying_an_invite_entry_without_a_store_is_a_wiring_fault(
    node_cls: type[IsEmbargoInviteRelayEventNode | IsEmbargoProposalEventNode],
) -> None:
    """FAILURE would read as "not this slot" in both Inverters (#3915)."""
    node = node_cls(name=node_cls.__name__)
    node.activity = _make_event(
        _entry(EMBARGO_INVITE_SEMANTIC_TYPE, _invite_snapshot()),
        actor_id=MANAGER_ACTOR_ID,
    )
    node.datalayer = None

    with pytest.raises(VultronWiringError):
        node.update()
