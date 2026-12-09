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
"""Tests for CaseActor lazy invite expiry (#2212, ADR-0118) and late-Accept
compatibility (#2213)."""

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Never, cast

import py_trees
import pytest
from _pytest.monkeypatch import MonkeyPatch
from py_trees.common import Status

from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
    seed_store_owner_as_case_manager,
)
from test.support.act_runner import run_in_act, run_tree
from test.support.embargo_register import (
    activate,
    propose,
    reject,
    terminate,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.ledger import (
    committed_semantic_types,
    consent_row_updates,
    fail_commits,
    is_consent_row_update,
)
from test.support.misrouted_invite import readdressed
from test.support.objects import authored_at, make
from test.support.owner_decision import (
    SEEDED_PROPOSAL_ID,
    index_seeded_proposals,
)
from test.support.received import MakePayload
from test.support.refusal_notice import (
    assert_refusal_notice,
    refusal_notice_id,
)
from test.support.relayed_invite import (
    COORD as _COORD,
    INVITEE as _INVITEE,
    answers_in_outbox,
    deliver_relayed_invite,
    seed_invitee_case,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.behaviors.act_key_scope import seeded_value
from vultron.core.behaviors.act_keys import SENDER_ID
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.embargo.expiry_tree import (
    create_commit_and_record_expiry_tree,
)
from vultron.core.behaviors.sync import commit_entries
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_apply import ConsentRowChange
from vultron.core.models.embargo_apply.apply import EmbargoCaseFile
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.embargo_consent_semantic_types import (
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.embargo import (
    AcceptInviteToEmbargoOnCaseReceivedEvent,
    InviteToEmbargoOnCaseReceivedEvent,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
from vultron.core.states.em import EM
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
    PEC_Trigger,
)
from vultron.core.use_cases.received.embargo import (
    AcceptInviteToEmbargoOnCaseReceivedUseCase,
    ActivateEmbargoOnCaseReceivedUseCase,
    InviteToEmbargoOnCaseReceivedUseCase,
    RejectInviteToEmbargoOnCaseReceivedUseCase,
    resolve_invitee_id,
)
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronActivityConstructionError,
    VultronProtocolViolationError,
)
from vultron.wire.as2.factories import (
    activate_embargo_activity,
    em_accept_embargo_activity,
    em_propose_embargo_activity,
    em_reject_embargo_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Invite
from vultron.wire.as2.vocab.base.registry import resolved_wire_type_name
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipant as WireCP,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (  # noqa: F401
    as_VulnerabilityCase,
)

CoreCase = VulnerabilityCase

_NOW = datetime.now(tz=UTC).replace(microsecond=0)
_PAST = _NOW - timedelta(days=1)
# _FUTURE must stay above the EP-07-002 minimum window floor (~3 days from
# datetime.now()).  The original hardcoded date (2026-09-03) has since fallen
# within the floor; use a rolling offset instead.
_FUTURE = datetime.now(tz=UTC) + timedelta(days=7)


def _published_now() -> datetime:
    """An Invite's ``published``, read when the test runs, never at import.

    The factory needs the caller's ``published`` with a deadline (ADR-0176).
    The ledger judges it against a case created when the test runs
    (CLP-14-013), so an import-time instant drifts out of tolerance on a
    slow run.  Second resolution keeps the deadline exactly a week after it.
    """
    return now_utc().replace(microsecond=0)


_OTHER = "https://example.org/actors/other-vendor"


def _case_entries(dl: SqliteDataLayer, case_id: str) -> list[str]:
    """The ids of *case_id*'s ledger entries in *dl*, sorted."""
    return sorted(
        obj.id_
        for obj in dl.list_objects("CaseLedgerEntry")
        if isinstance(obj, CaseLedgerEntry) and obj.context == case_id
    )


def _relayed_deadline_to(dl: SqliteDataLayer, invitee_id: str) -> datetime:
    """The ``end_time`` the CASE_MANAGER stamped on its Invite to *invitee_id*.

    The manager authors the deadline (CM-28-012), so the record it keeps is
    the one its outbound Invite carries — not the proposer's ``endTime``.
    """
    deadlines = [
        getattr(activity, "end_time", None)
        for activity in (dl.read(i) for i in dl.outbox_list())
        if getattr(activity, "type_", None) == "Invite"
        and getattr(activity, "to", None) == [invitee_id]
    ]
    assert len(deadlines) == 1, deadlines
    deadline = deadlines[0]
    assert isinstance(deadline, datetime)
    return deadline


def _rows(
    consents: dict[str, EmbargoConsentState | None],
    rsvp_deadline: datetime | None = None,
) -> list[EmbargoConsent]:
    """Consent rows for the embargoes in *consents* (ADR-0122).

    A ``None`` state is a never-asked ``UNINVITED`` row: every register entry
    has a row on every participant.  *rsvp_deadline* goes on each ``INVITED``
    row, the only state that carries one (CM-28-013).
    """
    return [
        EmbargoConsent(
            embargo_id=embargo_id,
            state=state or EmbargoConsentState.UNINVITED,
            rsvp_deadline=(
                rsvp_deadline if state == EmbargoConsentState.INVITED else None
            ),
        )
        for embargo_id, state in consents.items()
    ]


def _make_dl(actor_id: str = _COORD) -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)


def _run_as_manager(
    dl: SqliteDataLayer, tree: py_trees.behaviour.Behaviour
) -> BTExecutionResult:
    """Run *tree* as the CASE_MANAGER with the ports production wires."""
    return run_tree(
        BTBridge(
            datalayer=dl,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        ),
        tree=tree,
        actor_id=_COORD,
        # Read when the test runs, never at import: the case and its stamps
        # read the clock until their defaults go (#5758), and the ledger
        # refuses a stamp more than its tolerance past the act's instant
        # (CLP-14-007), so an import-time instant drifts out on a slow run.
        at=now_utc(),
    )


def _invitee_consent(
    dl: SqliteDataLayer, case_id: str, embargo_id: str
) -> EmbargoConsentState:
    case = cast(CoreCase, dl.read(case_id))
    record = cast(
        CaseParticipant, dl.read(case.actor_participant_index[_INVITEE])
    )
    return record.consent_for(embargo_id)


def _make_active_embargo_case(
    dl: SqliteDataLayer,
    case_id: str,
    embargo_id: str,
    invitee_consent: EmbargoConsentState | None = EmbargoConsentState.INVITED,
    invitee_deadline: datetime | None = None,
    *,
    em_active: bool = True,
) -> tuple[VulnerabilityCase, EmbargoEvent, str]:
    """Create and persist a case with an active embargo and one invitee participant.

    With ``em_active=False`` the embargo record is stored but the case's
    register holds no entry for it (EM NONE).

    ``_COORD`` holds the CASE_MANAGER role in every store, since the role is
    never unfilled (CM-02-014) and only its holder evaluates lapse (CM-28-014).

    Returns (case, embargo, invitee_participant_id).
    """
    case = make(
        VulnerabilityCase,
        id_=case_id,
        name="Expiry Test Case",
        attributed_to=_COORD,
    )
    embargo = make(
        as_EmbargoEvent,
        id_=embargo_id,
        context=case_id,
        end_time=days_from_now(45),
    )
    if em_active:
        activate(case, embargo_id)

    # The invitee holds a row only for an embargo the register holds; the
    # deadline belongs to the INVITED row (CM-28-013).
    invitee_cp = make(
        WireCP,
        attributed_to=_INVITEE,
        context=case_id,
        embargo_consents=(
            _rows({embargo_id: invitee_consent}, invitee_deadline)
            if em_active
            else []
        ),
        case_roles=[CVDRole.VENDOR],
    )
    invitee_cp_core = invitee_cp

    seed_case_manager_participant(dl, case, _COORD)
    dl.create(case)
    dl.create(embargo)
    dl.create(invitee_cp_core)
    case.actor_participant_index[_INVITEE] = invitee_cp_core.id_
    case.case_participants.append(invitee_cp_core.id_)
    dl.save(case)
    return case, embargo, invitee_cp_core.id_


# ---------------------------------------------------------------------------
# Unit tests — EmbargoLifecycle.detect_and_apply_expiry
# ---------------------------------------------------------------------------


class TestDetectAndApplyExpiry:
    """Direct unit tests for EmbargoLifecycle.detect_and_apply_expiry."""

    @pytest.mark.spec("CM-18-002")
    @pytest.mark.spec("CM-28-005")
    @pytest.mark.spec("CM-18-022")
    def test_expiry_invited_past_deadline(self) -> None:
        """INVITED times out to TIMED_OUT, not DECLINED, past its deadline."""
        dl = _make_dl()
        case_id = "https://example.org/cases/lapse1"
        embargo_id = "https://example.org/cases/lapse1/embargos/e1"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )

        service = EmbargoLifecycle(persistence=dl)
        result = service.detect_and_apply_expiry(
            case_id=case_id,
            actor_id=_INVITEE,
            embargo_id=embargo_id,
            now=_NOW,
        )

        assert result.is_expired is True
        assert len(result.participant_changes) == 1
        change = result.participant_changes[0]
        assert change.embargo_id == embargo_id
        assert change.consent_before == EmbargoConsentState.INVITED.value
        assert change.consent_after == EmbargoConsentState.TIMED_OUT.value

        # Verify persistence
        case = dl.read(case_id)
        assert isinstance(case, CoreCase)
        participant_id = case.actor_participant_index[_INVITEE]
        participant = dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(embargo_id)
            == EmbargoConsentState.TIMED_OUT
        )

    def test_no_expiry_future_deadline(self) -> None:
        """Participant does NOT expire when deadline is in the future."""
        dl = _make_dl()
        case_id = "https://example.org/cases/lapse2"
        embargo_id = "https://example.org/cases/lapse2/embargos/e2"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_FUTURE,
        )

        service = EmbargoLifecycle(persistence=dl)
        result = service.detect_and_apply_expiry(
            case_id=case_id,
            actor_id=_INVITEE,
            embargo_id=embargo_id,
            now=_NOW,
        )

        assert result.is_expired is False
        assert result.participant_changes == []

        case = dl.read(case_id)
        assert isinstance(case, CoreCase)
        participant_id = case.actor_participant_index[_INVITEE]
        participant = dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(embargo_id) == EmbargoConsentState.INVITED
        )

    def test_no_expiry_no_deadline(self) -> None:
        """Participant never times out when its INVITED row has no deadline."""
        dl = _make_dl()
        case_id = "https://example.org/cases/lapse3"
        embargo_id = "https://example.org/cases/lapse3/embargos/e3"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=None,
        )

        service = EmbargoLifecycle(persistence=dl)
        result = service.detect_and_apply_expiry(
            case_id=case_id,
            actor_id=_INVITEE,
            embargo_id=embargo_id,
            now=_NOW,
        )

        assert result.is_expired is False
        assert result.participant_changes == []

    @pytest.mark.parametrize(
        "settled",
        [EmbargoConsentState.DECLINED, EmbargoConsentState.TIMED_OUT],
    )
    def test_expiry_idempotent_once_settled(
        self, settled: EmbargoConsentState
    ) -> None:
        """detect_and_apply_expiry changes nothing once DECLINED or TIMED_OUT.

        The deadline belongs to the INVITED row and leaves with it
        (CM-28-013), but a settled row is a closed invitation all the same,
        so the result still reads expired and EMB-17 routes a late Accept.
        """
        dl = _make_dl()
        case_id = "https://example.org/cases/lapse4"
        embargo_id = "https://example.org/cases/lapse4/embargos/e4"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=settled,
            invitee_deadline=_PAST,
        )

        service = EmbargoLifecycle(persistence=dl)
        result = service.detect_and_apply_expiry(
            case_id=case_id,
            actor_id=_INVITEE,
            embargo_id=embargo_id,
            now=_NOW,
        )

        # The settled row's invitation is closed, so it reads expired for
        # EMB-17 routing, and nothing moves.
        assert result.is_expired is True
        assert result.participant_changes == []

    def test_expiry_no_background_task(self) -> None:
        """Expiry is derived on read without any background scheduler (AC-6)."""
        dl = _make_dl()
        case_id = "https://example.org/cases/lapse5"
        embargo_id = "https://example.org/cases/lapse5/embargos/e5"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )

        # No scheduler; call detect_and_apply_expiry directly to expire it.
        service = EmbargoLifecycle(persistence=dl)
        result = service.detect_and_apply_expiry(
            case_id=case_id,
            actor_id=_INVITEE,
            embargo_id=embargo_id,
            now=_NOW,
        )

        assert result.is_expired is True
        # The row changed without any background task.
        assert any(
            c.consent_after == EmbargoConsentState.TIMED_OUT.value
            for c in result.participant_changes
        )


# ---------------------------------------------------------------------------
# Integration tests — InviteToEmbargoOnCaseReceivedUseCase stores no deadline
# ---------------------------------------------------------------------------


_RECEIPT_CASE = "https://example.org/cases/store1"


def _receive_invite_at_invitee(
    make_payload: MakePayload, published: datetime, at: datetime | None = None
) -> SqliteDataLayer:
    """Deliver a relayed Invite with an RSVP deadline to the invitee's store.

    The Invite is published at *published* with the manager's deadline a
    week later (CM-28-012), and processed as one act at *at*.  Returns the
    invitee's store.
    """
    dl = _make_dl(actor_id=_INVITEE)
    embargo_id = f"{_RECEIPT_CASE}/embargos/e1"

    case = make(
        VulnerabilityCase,
        id_=_RECEIPT_CASE,
        name="Store Deadline",
        attributed_to=_COORD,
    )
    embargo = make(
        as_EmbargoEvent,
        id_=embargo_id,
        context=_RECEIPT_CASE,
        end_time=published + timedelta(days=45),
    )
    propose(case, embargo_id)

    invitee_cp = make(
        WireCP,
        attributed_to=_INVITEE,
        context=_RECEIPT_CASE,
        case_roles=[CVDRole.VENDOR],
    )
    # The CASE_MANAGER role is never unfilled (CM-02-014); the invitee
    # addresses its answer to the holder.
    coord_cp = make(
        WireCP,
        attributed_to=_COORD,
        context=_RECEIPT_CASE,
        case_roles=[CVDRole.CASE_MANAGER],
    )

    dl.create(case)
    dl.create(embargo)
    dl.create(invitee_cp)
    dl.create(coord_cp)
    case.actor_participant_index[_INVITEE] = invitee_cp.id_
    case.actor_participant_index[_COORD] = coord_cp.id_
    dl.save(case)

    invite = em_propose_embargo_activity(
        embargo=embargo,
        context=case.id_,
        actor=_COORD,
        to=[_INVITEE],
        at=published,
        rsvp_deadline=published + timedelta(days=7),
    )
    event = make_payload(invite, receiving_actor_id=_INVITEE, at=dl)

    run_in_act(
        InviteToEmbargoOnCaseReceivedUseCase(
            dl,
            event,
            trigger_activity=TriggerActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        ),
        at=at,
    )
    return dl


class TestInviteReceiptStoresNoDeadline:
    """Receiving an Invite stores no RSVP deadline (CM-28-024, ADR-0113).

    The CASE_MANAGER records the deadline it stamped at its relay commit, and
    a replica records that same value when it replays the entry.  The Invite
    arriving in an invitee's inbox writes nothing.
    """

    @pytest.mark.spec("CM-28-024")
    def test_invite_with_deadline_stores_no_rsvp_deadline(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """An Invite carrying ``endTime`` leaves the invitee's record bare."""
        dl = _receive_invite_at_invitee(
            make_payload, published=_published_now()
        )

        # Receipt is not a record: the deadline arrives with the ledger entry.
        fresh_case = dl.read(_RECEIPT_CASE)
        assert isinstance(fresh_case, CoreCase)
        p_id = fresh_case.actor_participant_index.get(_INVITEE)
        assert p_id is not None
        participant = dl.read(p_id)
        assert isinstance(participant, CaseParticipant)
        assert all(
            r.rsvp_deadline is None for r in participant.embargo_consents
        )


class TestPastDeadlineIsWarnedByTheHandler:
    """The handler, not the extractor, says a deadline has passed (ADR-0176).

    Only the handler holds the act's instant; the extractor reads no clock.
    """

    @pytest.mark.spec("CS-13-002")
    @pytest.mark.parametrize(
        ("days_after_published", "warned"),
        [(8, True), (7, True), (6, False)],
        ids=["past", "at-the-deadline", "open"],
    )
    def test_warning_follows_the_act_instant(
        self,
        make_payload: Callable[..., Any],
        caplog: pytest.LogCaptureFixture,
        days_after_published: int,
        warned: bool,
    ) -> None:
        """The deadline is a week after ``published``; the act decides."""
        published = _published_now()
        with caplog.at_level(logging.WARNING):
            _receive_invite_at_invitee(
                make_payload,
                published=published,
                at=published + timedelta(days=days_after_published),
            )

        assert warned == any(
            r.levelno == logging.WARNING and "already past" in r.getMessage()
            for r in caplog.records
        )


@pytest.mark.spec("CLP-10-015")
class TestInviteeIsTheAddressee:
    """The invitee is the activity's ``to:`` recipient, not the receiving actor.

    ``receiving_actor_id`` answers "whose replica is this?"; the Invite's
    ``to:`` field answers "who is being invited?".  ADR-0022 requires the
    second to be threaded into the tree as leaf-node data rather than reused
    as the BT execution identity.  Conflating them writes the consent row
    and the RSVP deadline (CM-28-001, CM-28-003) onto the wrong participant
    record, so the CaseActor records an invitation it never received and the
    real invitee is left with no deadline for expiry detection to find.
    """

    def _seed_case(
        self,
        dl: SqliteDataLayer,
        case_id: str,
        embargo_id: str,
        invitee_consent: EmbargoConsentState | None = None,
        extra_actors: tuple[str, ...] = (),
        *,
        embargo_is: Literal["proposed", "active", "unknown"] = "proposed",
        invitee_accepted: tuple[str, ...] = (),
    ) -> tuple[VulnerabilityCase, EmbargoEvent, str, str]:
        """Case with the coordinator as CASE_MANAGER and a separate invitee.

        ``extra_actors`` seeds additional VENDOR participants with
        ``UNINVITED`` rows; their participant IDs are returned in a dict keyed
        by actor ID so multi-recipient tests can assert on them.

        ``embargo_is`` places the embargo on the case: ``"proposed"`` (EM
        PROPOSED, an open proposal), ``"active"`` (EM ACTIVE, the embargo
        in force) or ``"unknown"`` (EM NONE, the case has never seen
        it).  ``invitee_accepted`` seeds AGREED rows for the invitee.
        """
        case = make(
            VulnerabilityCase,
            id_=case_id,
            name="Addressee Test",
            attributed_to=_COORD,
        )
        embargo = make(
            as_EmbargoEvent,
            id_=embargo_id,
            context=case_id,
            end_time=days_from_now(45),
        )
        if embargo_is == "active":
            activate(case, embargo_id)
        elif embargo_is == "proposed":
            propose(case, embargo_id)

        coord_cp = make(
            WireCP,
            attributed_to=_COORD,
            context=case_id,
            case_roles=[CVDRole.CASE_MANAGER],
        )
        invitee_rows = {
            **dict.fromkeys(invitee_accepted, EmbargoConsentState.AGREED),
            embargo_id: invitee_consent
            or (
                EmbargoConsentState.AGREED
                if embargo_id in invitee_accepted
                else None
            ),
        }
        if embargo_is == "unknown" and invitee_rows[embargo_id] is None:
            # The register holds no entry for it, so nobody has a row.
            del invitee_rows[embargo_id]
        invitee_cp = make(
            WireCP,
            attributed_to=_INVITEE,
            context=case_id,
            embargo_consents=_rows(invitee_rows),
            case_roles=[CVDRole.VENDOR],
        )
        # Every participant holds a row for every register entry (ADR-0122).
        register_ids = [e.id_ for e in case.embargo_register]
        coord_cp.write_uninvited_rows(register_ids)

        dl.create(case)
        dl.create(embargo)
        dl.create(coord_cp)
        dl.create(invitee_cp)
        case.actor_participant_index[_COORD] = coord_cp.id_
        case.actor_participant_index[_INVITEE] = invitee_cp.id_
        case.case_participants.extend([coord_cp.id_, invitee_cp.id_])

        self.extra_participant_ids: dict[str, str] = {}
        for actor in extra_actors:
            extra_cp = make(
                WireCP,
                attributed_to=actor,
                context=case_id,
                case_roles=[CVDRole.VENDOR],
            )
            extra_cp.write_uninvited_rows(register_ids)
            dl.create(extra_cp)
            case.actor_participant_index[actor] = extra_cp.id_
            case.case_participants.append(extra_cp.id_)
            self.extra_participant_ids[actor] = extra_cp.id_

        dl.save(case)
        return case, embargo, coord_cp.id_, invitee_cp.id_

    def _read_participant(
        self, dl: SqliteDataLayer, participant_id: str
    ) -> CaseParticipant:
        participant = dl.read(participant_id)
        assert isinstance(participant, CaseParticipant)
        return participant

    def test_case_actor_receipt_targets_the_addressee(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """CaseActor processing an Invite addressed to someone else."""
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee1"
        embargo_id = "https://example.org/cases/addressee1/embargos/e1"
        case, embargo, coord_p_id, invitee_p_id = self._seed_case(
            dl, case_id, embargo_id
        )

        # actor is the coordinator, to: is the invitee — the CLP-10-001 shape.
        # Keeping them distinct is what makes this test discriminating: an
        # implementation reading the subject from `activity.actor` instead of
        # `to:` fails here rather than passing by coincidence.
        invite = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        event = make_payload(invite, receiving_actor_id=_COORD, at=dl)

        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        # The CASE_MANAGER adjudicates its own proposal and relays it: the
        # invitee's INVITED is written at the manager's commit of the relayed
        # Invite (EP-09-002, AC-3); the proposer records only its own AGREED
        # row (proposing is consenting).
        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.INVITED
        assert invitee.rsvp_deadline_for(embargo_id) == _relayed_deadline_to(
            dl, _INVITEE
        )

        coord = self._read_participant(dl, coord_p_id)
        assert coord.consent_for(embargo_id) == EmbargoConsentState.AGREED
        assert all(r.rsvp_deadline is None for r in coord.embargo_consents)

    def test_absent_receiving_actor_targets_the_addressee(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """CLI/replay dispatch: no receiving_actor_id, store owned by CaseActor."""
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee2"
        embargo_id = "https://example.org/cases/addressee2/embargos/e2"
        case, embargo, coord_p_id, invitee_p_id = self._seed_case(
            dl, case_id, embargo_id
        )

        invite = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        event = make_payload(invite, at=dl)
        assert event.receiving_actor_id is None

        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.INVITED
        assert invitee.rsvp_deadline_for(embargo_id) == _relayed_deadline_to(
            dl, _INVITEE
        )

        coord = self._read_participant(dl, coord_p_id)
        assert coord.consent_for(embargo_id) == EmbargoConsentState.AGREED
        assert all(r.rsvp_deadline is None for r in coord.embargo_consents)

    @pytest.mark.spec("EP-09-010")
    @pytest.mark.spec("HP-01-005")
    def test_missing_to_field_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """An Invite with no ``to:`` names no invitee and is refused.

        It is malformed upstream (OX-08-001); the receiving actor is not a
        stand-in for the invitee it fails to name (EP-09-010).
        """
        dl = _make_dl(actor_id=_INVITEE)
        case_id = "https://example.org/cases/addressee3"
        embargo_id = "https://example.org/cases/addressee3/embargos/e3"
        case, embargo, _, invitee_p_id = self._seed_case(
            dl, case_id, embargo_id
        )

        invite = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        # Its target names the invitee, so it is an embargo Invite
        # (VAM-05-005) with no recipient; no factory builds one.
        invite = readdressed(invite, [])
        event = make_payload(invite, receiving_actor_id=_INVITEE, at=dl)
        assert event.invitee_id is None

        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "names 0 'to' recipients" in (result.reason or "")
        assert dl.read(invite.id_) is None
        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.UNINVITED
        assert all(r.rsvp_deadline is None for r in invitee.embargo_consents)
        assert answers_in_outbox(dl, _INVITEE) == []

    def test_reject_declines_the_rejecting_actor_not_the_receiver(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The DECLINE lands on the actor who rejected, not the CaseActor.

        ``reject_invite_to_embargo_tree`` takes ``rejecting_actor_id`` but only
        logged it, so the participant lookup fell through to the BT execution
        actor and the CaseActor declined its own embargo on the rejecter's
        behalf.
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee4"
        embargo_id = "https://example.org/cases/addressee4/embargos/e4"
        case, embargo, coord_p_id, invitee_p_id = self._seed_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
        )

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)
        reject = em_reject_embargo_activity(
            proposal=proposal,
            context=case.id_,
            actor=_INVITEE,
            to=[_COORD],
            at=authored_at(),
        )
        event = make_payload(reject, receiving_actor_id=_COORD, at=dl)

        run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.DECLINED

        coord = self._read_participant(dl, coord_p_id)
        assert coord.consent_for(embargo_id) == EmbargoConsentState.UNINVITED

    @pytest.mark.spec("EP-09-010")
    @pytest.mark.spec("HP-01-005")
    @pytest.mark.spec("CLP-10-016")
    def test_multi_recipient_invite_is_refused_at_a_recipient(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """An Invite naming several recipients is refused, even at one of them.

        Every emitter sends a single-recipient Invite (EP-09-002), so several
        recipients is a misrouting: no recipient's replica answers it or
        stores a deadline, rather than each one resolving itself by
        membership (EP-09-010).
        """
        dl = _make_dl(actor_id=_INVITEE)
        case_id = "https://example.org/cases/addressee5"
        embargo_id = "https://example.org/cases/addressee5/embargos/e5"
        case, embargo, coord_p_id, invitee_p_id = self._seed_case(
            dl, case_id, embargo_id, extra_actors=(_OTHER,)
        )
        other_p_id = self.extra_participant_ids[_OTHER]

        invite = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        # No factory builds an Invite to several actors (EP-09-010).
        invite = readdressed(invite, [_OTHER, _INVITEE])
        event = make_payload(invite, receiving_actor_id=_INVITEE, at=dl)
        assert event.invitee_id is None
        assert event.to_recipients == [_OTHER, _INVITEE]

        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "names 2 'to' recipients" in (result.reason or "")
        assert dl.read(invite.id_) is None
        assert answers_in_outbox(dl, _INVITEE) == []
        for participant_id in (invitee_p_id, other_p_id, coord_p_id):
            participant = self._read_participant(dl, participant_id)
            assert (
                participant.consent_for(embargo_id)
                == EmbargoConsentState.UNINVITED
            )
            assert all(
                r.rsvp_deadline is None for r in participant.embargo_consents
            )

    @pytest.mark.spec("EP-09-026")
    def test_invite_whose_target_is_not_its_recipient_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """An Invite delivered to an actor it does not invite is a misrouting.

        Its ``target`` names the invitee (ADR-0205), which is its sole
        recipient (EP-09-010); one delivered to another actor is refused and
        answered with a fault, and no replica records an invitation.
        """
        dl = _make_dl(actor_id=_INVITEE)
        case_id = "https://example.org/cases/addressee-target"
        embargo_id = "https://example.org/cases/addressee-target/embargos/e"
        case, embargo, coord_p_id, invitee_p_id = self._seed_case(
            dl, case_id, embargo_id, extra_actors=(_OTHER,)
        )
        other_p_id = self.extra_participant_ids[_OTHER]

        invite = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_OTHER],
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        invite = readdressed(invite, [_INVITEE])
        event = make_payload(invite, receiving_actor_id=_INVITEE, at=dl)

        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert f"names '{_OTHER}' in 'target'" in (result.reason or "")
        assert answers_in_outbox(dl, _INVITEE) == []
        (queued,) = dl.outbox_list()
        sealed = read_sealed_body_dict(dl, queued)
        assert sealed is not None
        assert sealed["object"]["failureClass"].endswith(
            "MisroutedEmbargoInvite"
        )
        for participant_id in (invitee_p_id, other_p_id, coord_p_id):
            participant = self._read_participant(dl, participant_id)
            assert (
                participant.consent_for(embargo_id)
                == EmbargoConsentState.UNINVITED
            )

    def test_trailing_slash_recipient_is_this_replica(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A recipient spelled with a trailing slash still names this replica.

        The sole recipient resolves in its canonical spelling (#2667), so the
        participant lookup hits ``actor_participant_index`` rather than
        missing on the slash.
        """
        dl = _make_dl(actor_id=_INVITEE)
        case_id = "https://example.org/cases/addressee-slash"
        embargo_id = "https://example.org/cases/addressee-slash/embargos/e"
        case, embargo, _coord_p_id, invitee_p_id = self._seed_case(
            dl, case_id, embargo_id, extra_actors=(_OTHER,)
        )

        invite = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE + "/"],
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        event = make_payload(invite, receiving_actor_id=_INVITEE, at=dl)

        run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.UNINVITED
        # Receipt stores no deadline (CM-28-024).
        assert all(r.rsvp_deadline is None for r in invitee.embargo_consents)
        assert answers_in_outbox(dl, _INVITEE) == ["Accept"]

    @pytest.mark.spec("EP-09-010")
    @pytest.mark.spec("PCR-08-001")
    @pytest.mark.spec("HP-01-005")
    def test_multi_recipient_invite_is_refused_at_the_case_manager(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The CASE_MANAGER refuses a several-recipient Invite and relays none.

        A proposal goes to the CASE_MANAGER alone (PCR-08-001); one naming
        several recipients is a misrouting the manager neither adjudicates
        nor relays (EP-09-026), so no participant is INVITED.
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee6"
        embargo_id = "https://example.org/cases/addressee6/embargos/e6"
        case, embargo, coord_p_id, invitee_p_id = self._seed_case(
            dl, case_id, embargo_id, extra_actors=(_OTHER,)
        )
        other_p_id = self.extra_participant_ids[_OTHER]

        invite = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        # No factory builds an Invite to several actors (EP-09-010).
        invite = readdressed(invite, [_INVITEE, _OTHER])
        event = make_payload(invite, receiving_actor_id=_COORD, at=dl)

        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "names 2 'to' recipients" in (result.reason or "")
        # Only the ProcessingFault answers it: no Invite is relayed (MSM-05-001).
        (queued,) = dl.outbox_list()
        sealed = read_sealed_body_dict(dl, queued)
        assert sealed is not None
        assert sealed["object"]["type"] == "ProcessingFault"
        assert sealed["object"]["failureClass"].endswith(
            "MisroutedEmbargoInvite"
        )
        for participant_id in (invitee_p_id, other_p_id, coord_p_id):
            participant = self._read_participant(dl, participant_id)
            assert (
                participant.consent_for(embargo_id)
                == EmbargoConsentState.UNINVITED
            )

    @pytest.mark.spec("EP-09-010")
    @pytest.mark.spec("CM-28-003")
    def test_proposal_to_the_case_manager_puts_no_deadline_on_its_record(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The CASE_MANAGER adjudicates a proposal addressed to it; it is no invitee.

        Its record never carries the proposal's RSVP deadline: the enforcer
        of invite expiry is not the record expiry is evaluated on (CM-28-003,
        ISSUE-2762).
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee-manager"
        embargo_id = "https://example.org/cases/addressee-manager/embargos/e"
        case, embargo, coord_p_id, _ = self._seed_case(dl, case_id, embargo_id)

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_INVITEE,
            to=[_COORD],
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        event = make_payload(proposal, receiving_actor_id=_COORD, at=dl)

        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.APPLIED
        coord = self._read_participant(dl, coord_p_id)
        assert all(r.rsvp_deadline is None for r in coord.embargo_consents)

    @pytest.mark.spec("HP-01-005")
    @pytest.mark.spec("EMB-01-002")
    def test_unaddressed_copy_is_refused_at_the_door(
        self,
        make_payload: Callable[..., Any],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A misrouted copy in a third store is refused before any tree runs.

        The third participant is neither the sender nor named in ``to`` or
        ``cc``, so the door check refuses it (ADR-0118, #4132): no tree
        runs, so ``CanAnswerEmbargoInviteNode`` never warns "is not the
        invitee", nothing is written and no Reject is sent — EMB-01-002's Reject
        duty binds only the addressee.  The reason names the receiver and
        the recipients the sender chose, so the misrouting can be traced.
        """
        dl = _make_dl(actor_id=_OTHER)
        case_id = "https://example.org/cases/addressee7"
        embargo_id = "https://example.org/cases/addressee7/embargos/e7"
        case, embargo, coord_p_id, invitee_p_id = self._seed_case(
            dl, case_id, embargo_id, extra_actors=(_OTHER,)
        )

        invite = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE + "/"],  # non-canonical: trailing slash
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        event = make_payload(invite, receiving_actor_id=_OTHER, at=dl)

        caplog.set_level("WARNING")
        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        reason = result.reason or ""
        assert "neither the sender nor a recipient" in reason
        assert _OTHER in reason
        assert _INVITEE in reason
        assert not any(
            "is not the invitee" in record.message for record in caplog.records
        )
        # Nothing is written to any participant, and nothing answers.
        assert dl.read(invite.id_) is None
        assert answers_in_outbox(dl, _OTHER) == []
        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.UNINVITED
        assert all(r.rsvp_deadline is None for r in invitee.embargo_consents)
        other = self._read_participant(dl, self.extra_participant_ids[_OTHER])
        assert other.consent_for(embargo_id) == EmbargoConsentState.UNINVITED
        coord = self._read_participant(dl, coord_p_id)
        assert coord.consent_for(embargo_id) == EmbargoConsentState.UNINVITED
        other = self._read_participant(dl, self.extra_participant_ids[_OTHER])
        assert other.consent_for(embargo_id) == EmbargoConsentState.UNINVITED

    def test_reject_tree_threads_subject_to_participant_lookup(self) -> None:
        """``reject_invite_to_embargo_tree`` wires its subject to the node.

        Guards the tree factory directly: the original defect was a
        ``rejecting_actor_id`` that reached only a ``logger.info`` call, which
        is indistinguishable from never supplying one.
        """
        from vultron.core.behaviors.embargo.answer_trees import (
            reject_invite_to_embargo_tree,
        )
        from vultron.core.behaviors.embargo.nodes.proposal import (
            RecordParticipantRejectionNode,
        )

        tree = reject_invite_to_embargo_tree(
            case_id="https://example.org/cases/wiring",
            rejecting_actor_id=_INVITEE,
            invite_id="https://example.org/cases/wiring/proposals/p1",
            embargo_id="https://example.org/cases/wiring/embargos/e1",
            sender_rule=(
                RejectInviteToEmbargoOnCaseReceivedUseCase.sender_entitlement
            ),
        )

        recorders = [
            node
            for node in tree.iterate()
            if isinstance(node, RecordParticipantRejectionNode)
        ]
        assert recorders, (
            "no RecordParticipantRejectionNode in the reject tree"
        )
        assert all(
            seeded_value(node, SENDER_ID) == _INVITEE for node in recorders
        )

    @pytest.mark.spec("MSM-07-014")
    @pytest.mark.spec("CM-18-003")
    def test_reject_from_signatory_of_the_embargo_in_force_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A signatory's Reject of the *active* embargo does not withdraw it.

        Withdrawal is ``Leave(EmbargoEvent)`` (MSM-07-010), so the Reject is
        refused before the commit and nothing moves: the invitee stays a
        signatory and the case-level EM state is unchanged.
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee8"
        embargo_id = "https://example.org/cases/addressee8/embargos/e8"
        case, embargo, coord_p_id, invitee_p_id = self._seed_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.AGREED,
            embargo_is="active",
            invitee_accepted=(embargo_id,),
        )

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)
        reject = em_reject_embargo_activity(
            proposal=proposal,
            context=case.id_,
            actor=_INVITEE,
            to=[_COORD],
            at=authored_at(),
        )
        event = make_payload(reject, receiving_actor_id=_COORD, at=dl)

        result = run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.REFUSED
        assert "Leave(EmbargoEvent)" in (result.reason or "")

        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.AGREED
        assert invitee.is_signatory(embargo_id)
        # CASE_MANAGER's own consent is unaffected.
        coord = self._read_participant(dl, coord_p_id)
        assert coord.consent_for(embargo_id) == EmbargoConsentState.UNINVITED
        assert (
            cast(VulnerabilityCase, dl.read(case_id)).current_status.em.state
            == EM.ACTIVE
        )

    @pytest.mark.spec("MSM-07-004")
    @pytest.mark.spec("MSM-07-015")
    def test_reject_of_a_proposed_revision_leaves_a_signatory_bound(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The received tree applies the same rule as the trigger side.

        A signatory to active embargo A rejecting proposed revision B refuses
        B only: B leaves its list, its state stays AGREED (ADR-0093), and
        the handler reports the Reject as applied.
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee10"
        active_id = f"{case_id}/embargos/active"
        _case, _active, _coord_p_id, invitee_p_id = self._seed_case(
            dl,
            case_id,
            active_id,
            invitee_consent=EmbargoConsentState.AGREED,
            embargo_is="active",
        )
        revision = make(
            as_EmbargoEvent,
            id_=f"{case_id}/embargos/revision",
            context=case_id,
            end_time=days_from_now(90),
        )
        dl.create(revision)
        case_obj = cast(VulnerabilityCase, dl.read(case_id))
        propose(case_obj, revision)
        dl.save(case_obj)
        write_consent_rows(dl, case_obj)
        invitee = self._read_participant(dl, invitee_p_id)
        invitee.apply_pec_transition(
            revision.id_,
            PEC_Trigger.AGREE,
            entry_status=case_obj.embargo_register_status(revision.id_),
        )
        dl.save(invitee)

        proposal = em_propose_embargo_activity(
            embargo=revision,
            context=case_id,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/revision",
            at=authored_at(),
        )
        dl.create(proposal)
        reject = em_reject_embargo_activity(
            proposal=proposal,
            context=case_id,
            actor=_INVITEE,
            to=[_COORD],
            at=authored_at(),
        )
        event = make_payload(reject, receiving_actor_id=_COORD, at=dl)

        result = run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.APPLIED
        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.is_signatory(active_id)
        assert invitee.consent_for(active_id) == EmbargoConsentState.AGREED
        assert (
            invitee.consent_for(revision.id_) == EmbargoConsentState.DECLINED
        )
        # A participant's Reject is consent, not a decision (EP-08-003).
        case_after = cast(VulnerabilityCase, dl.read(case_id))
        assert case_after.proposed_embargo_ids == [revision.id_]

    @pytest.mark.spec("MSM-07-004")
    @pytest.mark.spec("MSM-07-013")
    def test_owner_reject_of_an_invite_is_only_its_own_consent(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The owner's Reject(Invite) declines its own row and decides nothing.

        The coordinator owns the case (``attributed_to``), but
        ``Reject(Invite(EmbargoEvent))`` is always the sender's consent
        (ADR-0122): its row for proposed B becomes DECLINED, its row for the
        embargo in force is untouched, and B stays open — rejecting it for
        the case is ``Update(EmbargoEvent{status: REJECTED})``.
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee11"
        active_id = f"{case_id}/embargos/active"
        _case, _active, coord_p_id, invitee_p_id = self._seed_case(
            dl,
            case_id,
            active_id,
            invitee_consent=EmbargoConsentState.AGREED,
            embargo_is="active",
            invitee_accepted=(active_id,),
        )
        revision = make(
            as_EmbargoEvent,
            id_=f"{case_id}/embargos/revision",
            context=case_id,
            end_time=days_from_now(90),
        )
        dl.create(revision)
        case_obj = cast(VulnerabilityCase, dl.read(case_id))
        # An open revision of the active embargo puts the case in REVISE.
        propose(case_obj, revision)
        case_obj.pending_embargo_proposal_index = {
            revision.id_: f"{case_id}/proposals/revision"
        }
        dl.save(case_obj)
        write_consent_rows(dl, case_obj)
        coord = self._read_participant(dl, coord_p_id)
        coord.apply_pec_transition(
            active_id,
            PEC_Trigger.AGREE,
            entry_status=case_obj.embargo_register_status(active_id),
        )
        dl.save(coord)

        proposal = em_propose_embargo_activity(
            embargo=revision,
            context=case_id,
            actor=_INVITEE,
            to=[_COORD],
            id_=f"{case_id}/proposals/revision",
            at=authored_at(),
        )
        dl.create(proposal)
        reject = em_reject_embargo_activity(
            proposal=proposal,
            context=case_id,
            actor=_COORD,
            to=[_INVITEE],
            at=authored_at(),
        )
        event = make_payload(reject, receiving_actor_id=_COORD, at=dl)

        result = run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.APPLIED
        coord = self._read_participant(dl, coord_p_id)
        assert coord.embargo_consents == [
            EmbargoConsent(
                embargo_id=active_id,
                state=EmbargoConsentState.AGREED,
                attributed_to=coord.attributed_to,
            ),
            EmbargoConsent(
                embargo_id=revision.id_,
                state=EmbargoConsentState.DECLINED,
                attributed_to=coord.attributed_to,
            ),
        ]
        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.embargo_consents == [
            EmbargoConsent(
                embargo_id=active_id,
                state=EmbargoConsentState.AGREED,
                attributed_to=invitee.attributed_to,
            ),
            EmbargoConsent(
                embargo_id=revision.id_,
                state=EmbargoConsentState.UNINVITED,
                attributed_to=invitee.attributed_to,
            ),
        ]
        case_after = cast(VulnerabilityCase, dl.read(case_id))
        assert case_after.proposed_embargo_ids == [revision.id_]
        assert case_after.active_embargo_id == active_id
        assert case_after.current_status.em.state == EM.REVISE

    def test_reject_naming_an_unknown_embargo_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A Reject of an embargo the case has never seen is a protocol error.

        Neither active nor proposed: no consent changes and the handler
        reports a refusal rather than guessing which terms were meant.
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee12"
        embargo_id = f"{case_id}/embargos/stranger"
        _case, embargo, _coord_p_id, invitee_p_id = self._seed_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            embargo_is="unknown",
        )

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case_id,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)
        reject = em_reject_embargo_activity(
            proposal=proposal,
            context=case_id,
            actor=_INVITEE,
            to=[_COORD],
            at=authored_at(),
        )
        event = make_payload(reject, receiving_actor_id=_COORD, at=dl)

        result = run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "neither the active" in (result.reason or "")
        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.INVITED

    @pytest.mark.spec("HP-01-003")
    def test_reject_of_an_unknown_embargo_from_a_declined_invitee_is_still_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """SKIPPED is keyed on the node's repeat verdict, not on the store.

        A DECLINED invitee's Reject of an embargo the case has never seen is
        a protocol error, not a duplicate of its earlier decline.
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee13"
        embargo_id = f"{case_id}/embargos/stranger"
        _case, embargo, _coord_p_id, invitee_p_id = self._seed_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.DECLINED,
            embargo_is="unknown",
        )

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case_id,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)
        reject = em_reject_embargo_activity(
            proposal=proposal,
            context=case_id,
            actor=_INVITEE,
            to=[_COORD],
            at=authored_at(),
        )
        event = make_payload(reject, receiving_actor_id=_COORD, at=dl)

        result = run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "neither the active" in (result.reason or "")
        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.DECLINED

    @pytest.mark.spec("HP-01-003")
    def test_reject_from_declined_is_skipped(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A second Reject from an already-DECLINED invitee changes nothing.

        DECLINE is not a legal consent trigger from DECLINED, so the tree fails.
        That failure is a duplicate, not a refusal of the message (#2255).
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/addressee9"
        embargo_id = "https://example.org/cases/addressee9/embargos/e9"
        case, embargo, _, invitee_p_id = self._seed_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.DECLINED,
        )

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)
        reject = em_reject_embargo_activity(
            proposal=proposal,
            context=case.id_,
            actor=_INVITEE,
            to=[_COORD],
            at=authored_at(),
        )
        event = make_payload(reject, receiving_actor_id=_COORD, at=dl)

        result = run_in_act(
            RejectInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.SKIPPED
        assert "already declined" in (result.reason or "")
        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.DECLINED

    @pytest.mark.spec("HP-01-003")
    @pytest.mark.spec("EP-09-003")
    def test_a_second_invite_to_an_invited_participant_is_answered(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A new Invite to an already-INVITED invitee is answered, not skipped.

        The replica writes no consent on receipt (EP-09-003), so there is no
        "already invited" no-op to report: a different Invite — a re-proposal
        or counter — is a new question, and the invitee answers it.  A
        redelivery of the *same* Invite is still a SKIPPED repeat
        (CLP-13-001).  Delivered into the invitee's store: at the CASE_MANAGER
        the same message is a proposal to adjudicate and relay (EP-09-001).
        """
        dl = _make_dl(actor_id=_INVITEE)
        case_id = "https://example.org/cases/addressee10"
        embargo_id = "https://example.org/cases/addressee10/embargos/e10"
        case, embargo, _, invitee_p_id = self._seed_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
        )

        invite = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            rsvp_deadline=_FUTURE,
            at=_published_now(),
        )
        event = make_payload(invite, receiving_actor_id=_INVITEE, at=dl)

        result = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.APPLIED
        invitee = self._read_participant(dl, invitee_p_id)
        assert invitee.consent_for(embargo_id) == EmbargoConsentState.INVITED
        assert answers_in_outbox(dl, _INVITEE) == ["Accept"]

        again = run_in_act(
            InviteToEmbargoOnCaseReceivedUseCase(
                dl,
                make_payload(invite, receiving_actor_id=_INVITEE, at=dl),
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert again.disposition is HandlerDisposition.SKIPPED
        assert answers_in_outbox(dl, _INVITEE) == ["Accept"]


@pytest.mark.spec("CLP-10-015")
class TestInviteeIdProperty:
    """Unit tests for the invitee accessors: ``target``, checked against ``to``."""

    def _event(
        self,
        make_payload: Callable[..., Any],
        to: list[str] | None,
        *,
        built_to: list[str] | None = None,
    ) -> InviteToEmbargoOnCaseReceivedEvent:
        """The received Invite delivered to *to*.

        It is built addressed to *built_to* (default: *to*), so its
        ``target`` names that invitee, and then readdressed to *to*: no
        factory builds a misrouted Invite (EP-09-010).
        """
        embargo = make(
            as_EmbargoEvent,
            id_="https://example.org/cases/prop/embargos/e1",
            context="https://example.org/cases/prop",
            end_time=days_from_now(45),
        )
        invite = em_propose_embargo_activity(
            embargo=embargo,
            context="https://example.org/cases/prop",
            actor=_COORD,
            to=built_to if built_to is not None else to,
            at=authored_at(),
        )
        if built_to is not None:
            invite = readdressed(invite, to or [])
        return make_payload(invite)

    @pytest.mark.spec("EP-09-010")
    def test_the_invitee_is_the_target(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The invitee is the actor the Invite's ``target`` names (ADR-0205)."""
        event = self._event(make_payload, [_INVITEE])
        assert event.target_invitee_id == _INVITEE
        assert event.invitee_id == _INVITEE

    @pytest.mark.spec("EP-09-026")
    def test_an_event_with_no_target_names_no_invitee(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """No ``target`` is no invitee, even with one recipient.

        The embargo Invite pattern does not match such an Invite
        (VAM-05-005), so this is the resolver's own guard, reached here by
        removing the received event's ``target``.
        """
        event = self._event(make_payload, [_INVITEE]).model_copy(
            update={"target": None}
        )
        assert event.target_invitee_id is None
        assert event.invitee_id is None
        with pytest.raises(
            VultronProtocolViolationError,
            match="names no invitee in 'target'",
        ):
            resolve_invitee_id(event, "invite")

    @pytest.mark.spec("EP-09-026")
    def test_a_target_that_is_not_the_recipient_is_a_misrouting(
        self, make_payload: Callable[..., Any]
    ) -> None:
        event = self._event(make_payload, [_OTHER], built_to=[_INVITEE])
        assert event.target_invitee_id == _INVITEE
        assert event.to_recipients == [_OTHER]
        assert event.invitee_id is None
        with pytest.raises(
            VultronProtocolViolationError,
            match=f"names '{_INVITEE}' in 'target' but is addressed to",
        ):
            resolve_invitee_id(event, "invite")

    @pytest.mark.spec("EP-09-010")
    def test_sole_recipient_is_the_invitee(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The invitee is the Invite's sole ``to`` recipient (EP-09-010)."""
        event = self._event(make_payload, [_INVITEE])
        assert event.to_recipients == [_INVITEE]
        assert event.invitee_id == _INVITEE

    def test_multiple_recipients_are_a_misrouting(
        self, make_payload: Callable[..., Any]
    ) -> None:
        event = self._event(
            make_payload, [_INVITEE, _OTHER], built_to=[_INVITEE]
        )
        assert event.to_recipients == [_INVITEE, _OTHER]
        # A misrouting (EP-09-026): no invitee, never a guess.
        assert event.invitee_id is None

    def test_no_recipient_yields_none(
        self, make_payload: Callable[..., Any]
    ) -> None:
        event = self._event(make_payload, None, built_to=[_INVITEE])
        assert event.to_recipients == []
        assert event.invitee_id is None

    @pytest.mark.spec("EP-09-010")
    @pytest.mark.parametrize(
        "to",
        [[_INVITEE, _INVITEE], [_INVITEE, _INVITEE + "/"]],
        ids=["repeated", "two-spellings"],
    )
    def test_one_actor_named_twice_is_one_recipient(
        self, make_payload: Callable[..., Any], to: list[str]
    ) -> None:
        """Two entries naming one actor are one recipient, not a misrouting."""
        event = self._event(make_payload, to)
        assert event.to_recipients == [_INVITEE]
        assert event.invitee_id == _INVITEE
        assert resolve_invitee_id(event, "invite") == _INVITEE

    @pytest.mark.spec("CS-08-001")
    def test_a_blank_recipient_is_refused_when_the_invite_is_built(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A blank ``to`` entry names nobody, so the Invite is never built (#3894)."""
        with pytest.raises(VultronActivityConstructionError):
            self._event(make_payload, ["", _INVITEE])

    @pytest.mark.spec("EP-09-010")
    def test_resolver_returns_the_canonical_sole_recipient(
        self, make_payload: Callable[..., Any]
    ) -> None:
        event = self._event(make_payload, [_INVITEE + "/"])
        assert resolve_invitee_id(event, "invite") == _INVITEE

    @pytest.mark.spec("EP-09-010")
    @pytest.mark.parametrize(
        ("to", "count"),
        [(None, 0), ([_INVITEE, _OTHER], 2)],
        ids=["no-recipient", "two-recipients"],
    )
    def test_resolver_raises_naming_the_recipient_count(
        self,
        make_payload: Callable[..., Any],
        to: list[str] | None,
        count: int,
    ) -> None:
        event = self._event(make_payload, to, built_to=[_INVITEE])
        with pytest.raises(
            VultronProtocolViolationError,
            match=f"names {count} 'to' recipients",
        ):
            resolve_invitee_id(event, "invite")


# ---------------------------------------------------------------------------
# Integration tests — AcceptInviteToEmbargoOnCaseReceivedUseCase (EMB-17)
# ---------------------------------------------------------------------------


def _make_accept_event(
    proposal: as_Invite,
    case: VulnerabilityCase,
    accepting_actor_id: str,
    make_payload: Callable[..., Any],
    at: SqliteDataLayer | None = None,
) -> AcceptInviteToEmbargoOnCaseReceivedEvent:
    accept = em_accept_embargo_activity(
        proposal=proposal,
        context=case.id_,
        actor=accepting_actor_id,
        to=[_COORD],
        at=authored_at(),
    )
    return make_payload(accept, receiving_actor_id=_COORD, at=at)


class TestActivationWhenTheReplacedEmbargoIsUnreadable:
    """A store missing embargo A breaks EMB-18-003: the activation is refused."""

    @pytest.mark.spec("HP-01-003")
    @pytest.mark.spec("EMB-18-003")
    @pytest.mark.spec("EP-05-001")
    def test_owner_activation_of_a_revision_is_refused(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """No path may leave a case naming an unreadable embargo (EMB-18-003).

        The owner's ``Update(EmbargoEvent{status: ACTIVE})`` must read the
        embargo it replaces to settle consent (EP-05-001); the read fails
        closed, so the handler refuses (never DEFERRED) and EM and the active
        embargo are left as they were.
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea-gap"
        missing_id = f"{case_id}/embargos/not-replicated"
        case = make(
            VulnerabilityCase,
            id_=case_id,
            name="Replica gap",
            attributed_to=_COORD,
        )
        activate(case, missing_id)
        revision = make(
            as_EmbargoEvent,
            id_=f"{case_id}/embargos/e2",
            context=case_id,
            end_time=days_from_now(90),
        )
        propose(case, revision)
        coord_cp = make(
            WireCP,
            attributed_to=_COORD,
            context=case_id,
            embargo_consents=_rows(
                {
                    missing_id: EmbargoConsentState.AGREED,
                    revision.id_: EmbargoConsentState.UNINVITED,
                }
            ),
            case_roles=[CVDRole.CASE_MANAGER, CVDRole.CASE_OWNER],
        )
        dl.create(case)
        dl.create(revision)
        dl.create(coord_cp)
        case.actor_participant_index[_COORD] = coord_cp.id_
        dl.save(case)
        index_seeded_proposals(dl, case_id)

        activation = activate_embargo_activity(
            revision,
            in_reply_to=SEEDED_PROPOSAL_ID,
            context=case_id,
            actor=_COORD,
            to=[_COORD],
            at=authored_at(),
        )
        event = make_payload(activation, receiving_actor_id=_COORD, at=dl)

        result = run_in_act(
            ActivateEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert missing_id in (result.reason or "")
        fresh = cast(CoreCase, dl.read(case_id))
        assert fresh.current_status.em.state == EM.REVISE
        assert fresh.active_embargo_id == missing_id
        assert fresh.proposed_embargo_ids == [revision.id_]


class TestAssessAndRecordInviteExpiry:
    """``assess_invite_expiry`` is read-only; the commit node is the effect.

    The guard → commit → effect pattern (CLP-10-006) requires that the assess
    step make no writes and the row be written only once its entries commit
    (ADR-0124).
    """

    @pytest.mark.spec("CLP-10-006", "BT-06-006")
    def test_assess_returns_is_expired_needs_apply_for_invited_past_deadline(
        self,
    ) -> None:
        """assess_invite_expiry returns (True, True) for an INVITED invitee past deadline."""
        dl = _make_dl()
        case_id = "https://example.org/cases/assess1"
        embargo_id = f"{case_id}/embargos/e1"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )
        is_expired, needs_apply = EmbargoLifecycle(
            persistence=dl
        ).assess_invite_expiry(
            case_id=case_id,
            actor_id=_INVITEE,
            embargo_id=embargo_id,
            now=_NOW,
        )
        assert is_expired is True
        assert needs_apply is True
        # No participant write happened
        case = dl.read(case_id)
        assert isinstance(case, CoreCase)
        p = dl.read(case.actor_participant_index[_INVITEE])
        assert isinstance(p, CaseParticipant)
        assert (
            p.consent_for(embargo_id) == EmbargoConsentState.INVITED
        )  # unchanged

    @pytest.mark.spec("CLP-10-006", "BT-06-006")
    def test_assess_returns_is_expired_false_for_invited_future_deadline(
        self,
    ) -> None:
        """assess_invite_expiry returns (False, False) when deadline is in the future."""
        dl = _make_dl()
        case_id = "https://example.org/cases/assess2"
        embargo_id = f"{case_id}/embargos/e1"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_FUTURE,
        )
        is_expired, needs_apply = EmbargoLifecycle(
            persistence=dl
        ).assess_invite_expiry(
            case_id=case_id,
            actor_id=_INVITEE,
            embargo_id=embargo_id,
            now=_NOW,
        )
        assert is_expired is False
        assert needs_apply is False

    @pytest.mark.spec("CLP-10-006", "BT-06-006", "ADR-0118", "EMB-17-001")
    @pytest.mark.parametrize(
        "settled",
        [EmbargoConsentState.DECLINED, EmbargoConsentState.TIMED_OUT],
    )
    def test_assess_reads_a_settled_row_as_expired_with_nothing_to_apply(
        self, settled: EmbargoConsentState
    ) -> None:
        """assess_invite_expiry returns (True, False) for a TIMED_OUT or DECLINED row.

        The deadline is dropped when the row leaves INVITED (CM-28-013,
        ADR-0122), but the invitation is closed, so a late Accept is routed by
        EMB-17 and there is no TIME_OUT left to apply.
        """
        dl = _make_dl()
        case_id = "https://example.org/cases/assess3"
        embargo_id = f"{case_id}/embargos/e1"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=settled,
            invitee_deadline=_PAST,
        )
        is_expired, needs_apply = EmbargoLifecycle(
            persistence=dl
        ).assess_invite_expiry(
            case_id=case_id,
            actor_id=_INVITEE,
            embargo_id=embargo_id,
            now=_NOW,
        )
        assert is_expired is True
        assert needs_apply is False  # already settled, nothing to apply

    @pytest.mark.spec("CLP-10-006", "BT-06-006", "CM-28-009", "CLP-07-013")
    def test_the_expiry_commits_then_times_the_row_out(self) -> None:
        """The commit node moves INVITED → TIMED_OUT once its entry commits.

        The CASE_MANAGER's ``Update(EmbargoConsent)`` carrying the row is the
        expiry's one entry (CM-28-009, ADR-0124, ADR-0140).
        """
        dl = _make_dl()
        case_id = "https://example.org/cases/record1"
        embargo_id = f"{case_id}/embargos/e1"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )
        result = _run_as_manager(
            dl,
            create_commit_and_record_expiry_tree(
                case_id=case_id,
                invitee_id=_INVITEE,
                invite_id=f"{case_id}/invites/i1",
                embargo_id=embargo_id,
            ),
        )
        assert result.status is py_trees.common.Status.SUCCESS
        assert committed_semantic_types(dl, case_id)[-1] == (
            UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE
        )
        (expiry,) = consent_row_updates(
            dl, case_id, EmbargoConsentState.TIMED_OUT, _INVITEE
        )
        assert expiry.payload_snapshot["actor"] == dl.actor_id
        assert _invitee_consent(dl, case_id, embargo_id) is (
            EmbargoConsentState.TIMED_OUT
        )

    @pytest.mark.spec("RF-08-005")
    def test_the_expired_row_names_the_expired_invite(self) -> None:
        """The row continues the expired invitation's thread (ADR-0204)."""
        dl = _make_dl()
        case_id = "https://example.org/cases/record-thread"
        embargo_id = f"{case_id}/embargos/e1"
        invite_id = f"{case_id}/invites/i1"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )
        result = _run_as_manager(
            dl,
            create_commit_and_record_expiry_tree(
                case_id=case_id,
                invitee_id=_INVITEE,
                invite_id=invite_id,
                embargo_id=embargo_id,
            ),
        )

        assert result.status is py_trees.common.Status.SUCCESS
        (expiry,) = consent_row_updates(
            dl, case_id, EmbargoConsentState.TIMED_OUT, _INVITEE
        )
        assert expiry.payload_snapshot["inReplyTo"] == invite_id

    @pytest.mark.spec("CLP-10-006", "BT-06-006")
    def test_failed_commit_leaves_invitee_invited(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A failed commit in the expiry decision leaves the invitee INVITED.

        The decision uses guard → commit → effect.  If the commit fails, the
        row is never written (ADR-0124), so the invitee
        stays in INVITED state rather than TIMED_OUT (CLP-10-006, BT-06-006),
        and the decision fails, which the clock-decision stage logs and
        continues past (CLP-10-059).
        """
        from vultron.core.behaviors.embargo import expiry_tree as _et_module

        dl = _make_dl()
        case_id = "https://example.org/cases/fail-commit"
        embargo_id = f"{case_id}/embargos/e1"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )
        fail_commits(
            monkeypatch,
            when=lambda kw: (
                kw["semantic_type"] == UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE
            ),
        )
        result_out2: dict = {}
        tree2 = _et_module.invite_expiry_decision(
            case_id=case_id,
            invitee_id=_INVITEE,
            invite_id=f"{case_id}/invites/i1",
            embargo_id=embargo_id,
            result_out=result_out2,
        )
        result = _run_as_manager(dl, tree2)

        assert result.status is py_trees.common.Status.FAILURE
        assert not result.internal_error
        assert result_out2[_et_module.IS_EXPIRED_KEY] is True
        # The invitee must still be INVITED — no effect was applied.
        case2 = dl.read(case_id)
        assert isinstance(case2, CoreCase)
        p = dl.read(case2.actor_participant_index[_INVITEE])
        assert isinstance(p, CaseParticipant)
        assert p.consent_for(embargo_id) == EmbargoConsentState.INVITED, (
            "Failed commit must leave invitee INVITED, not TIMED_OUT (CLP-10-006)"
        )

    @pytest.mark.spec("CLP-10-025")
    def test_a_crash_in_the_commit_ends_the_decision_as_an_internal_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A commit's internal error is never absorbed as a refusal.

        The commit runs in the node's work-list loop, in the act's own tree,
        so its raise is the act's internal error and the clock-decision stage
        ends the tree (ADR-0095).
        """
        from vultron.core.behaviors.embargo import expiry_tree as _et_module

        class _Crash(py_trees.behaviour.Behaviour):
            def update(self) -> py_trees.common.Status:
                raise ValueError("boom")

        dl = _make_dl()
        case_id = "https://example.org/cases/crash-commit"
        embargo_id = f"{case_id}/embargos/e1"
        _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )
        # The loop takes the subtree from ``commit_entries``'s own import.
        monkeypatch.setattr(
            commit_entries,
            "create_commit_log_entry_tree",
            lambda *a, **kw: _Crash(name="CrashingCommit"),
        )
        result = _run_as_manager(
            dl,
            _et_module.invite_expiry_decision(
                case_id=case_id,
                invitee_id=_INVITEE,
                invite_id=f"{case_id}/invites/i1",
                embargo_id=embargo_id,
                result_out={},
            ),
        )

        assert result.status is py_trees.common.Status.FAILURE
        assert result.internal_error
        assert _invitee_consent(dl, case_id, embargo_id) is (
            EmbargoConsentState.INVITED
        )

    @pytest.mark.spec("CLP-10-025")
    @pytest.mark.spec("CM-18-005")
    def test_a_missing_consent_row_raises_out_of_the_commit(self) -> None:
        """A participant missing a register entry's row is a broken invariant.

        Every register entry has a row on every participant (ADR-0122), so
        the commit node raises rather than return a refusal the
        clock-decision stage would log and continue past (CLP-10-059).
        """
        dl = _make_dl()
        case_id = "https://example.org/cases/missing-row"
        embargo_id = f"{case_id}/embargos/e1"
        _case, _embargo, participant_id = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )
        record = cast(CaseParticipant, dl.read(participant_id))
        dl.save(record.model_copy(update={"embargo_consents": []}))
        before = committed_semantic_types(dl, case_id)

        result = _run_as_manager(
            dl,
            create_commit_and_record_expiry_tree(
                case_id=case_id,
                invitee_id=_INVITEE,
                invite_id=f"{case_id}/invites/i1",
                embargo_id=embargo_id,
            ),
        )

        assert result.status is py_trees.common.Status.FAILURE
        # The error escaped the node rather than being returned as FAILURE.
        assert result.feedback_message.startswith("BT execution failed")
        assert "VultronOwnRecordMissingError" in result.feedback_message
        assert committed_semantic_types(dl, case_id) == before


class TestLateAcceptHandling:
    """EMB-17: late-Accept compatibility routing."""

    def test_late_accept_honored_when_embargo_current(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Late Accept with matching active embargo → the invitee a signatory (AC-2 #2213)."""
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea1"
        embargo_id = "https://example.org/cases/ea1/embargos/e1"

        case, embargo, _ = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)

        event = _make_accept_event(
            proposal, case, _INVITEE, make_payload, at=dl
        )
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        p_id = fresh_case.actor_participant_index[_INVITEE]
        participant = dl.read(p_id)
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(embargo_id) == EmbargoConsentState.AGREED
        )

    def _late_accept_with_expiry_commit(
        self,
        make_payload: Callable[..., Any],
        monkeypatch: MonkeyPatch,
        case_slug: str,
        commit_node: py_trees.behaviour.Behaviour,
    ) -> tuple[
        SqliteDataLayer,
        str,
        str,
        list[str],
        AcceptInviteToEmbargoOnCaseReceivedUseCase,
    ]:
        """Run a late Accept whose expiry commit-and-apply is *commit_node*.

        Returns the store, the case and embargo ids, the list that records
        each availability judgment the tree made, and the use case.
        """
        from vultron.core.behaviors.embargo import expiry_tree as _et_module
        from vultron.core.behaviors.embargo.nodes.expiry_commit import (
            CommitAndApplyInviteExpiryNode,
        )

        dl = _make_dl(actor_id=_COORD)
        case_id = f"https://example.org/cases/{case_slug}"
        embargo_id = f"{case_id}/embargos/e1"
        case, embargo, _ = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )
        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)
        # The one expiry path, as the Accept's own decision builds it and
        # the overdue-invitation sweep (CM-28-015) holds it in its loop.
        monkeypatch.setattr(
            _et_module,
            "create_commit_and_record_expiry_tree",
            lambda **_: commit_node,
        )
        monkeypatch.setattr(
            CommitAndApplyInviteExpiryNode,
            "update",
            lambda node: type(commit_node).update(node),
        )
        from vultron.core.behaviors.embargo.nodes.accept_availability import (
            EmbargoAvailabilityIsNode,
        )

        judged: list[str] = []
        original = EmbargoAvailabilityIsNode.update

        def _spy(self: EmbargoAvailabilityIsNode) -> Status:
            judged.append(self._case_id)
            return original(self)

        # The Accept is judged by its embargo's availability, on time or
        # late (MSM-07-012); the spy shows the guards were reached.
        monkeypatch.setattr(EmbargoAvailabilityIsNode, "update", _spy)
        use_case = AcceptInviteToEmbargoOnCaseReceivedUseCase(
            dl,
            _make_accept_event(proposal, case, _INVITEE, make_payload, at=dl),
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
            trigger_activity=TriggerActivityAdapter(dl),
        )
        return dl, case_id, embargo_id, judged, use_case

    @pytest.mark.spec("CLP-10-025", "EMB-17-001", "EMB-17-002")
    def test_late_accept_is_judged_when_the_expiry_commit_is_refused(
        self,
        make_payload: Callable[..., Any],
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A refused expiry commit warns; the late Accept is still judged.

        The clock decision's FAILURE does not end the tree (CLP-10-025), and
        the Accept is then judged by its embargo's availability, as any
        Accept is (EMB-17-001): the active embargo is available, so the
        Accept is honoured (EMB-17-002).  No expiry entry is ledgered and the
        row is not timed out.
        """
        import py_trees

        class _Refused(py_trees.behaviour.Behaviour):
            def update(self) -> Status:
                self.feedback_message = "ledger refused the expiry entry"
                return py_trees.common.Status.FAILURE

        dl, case_id, embargo_id, judged, use_case = (
            self._late_accept_with_expiry_commit(
                make_payload,
                monkeypatch,
                "late-refused",
                _Refused(name="RefusedExpiryCommit"),
            )
        )

        with caplog.at_level("WARNING"):
            result = run_in_act(use_case)

        assert result.disposition is HandlerDisposition.APPLIED
        assert judged
        assert set(judged) == {case_id}
        assert any(
            r.levelname == "WARNING"
            and "ledger refused the expiry entry" in r.getMessage()
            for r in caplog.records
        )
        assert (
            consent_row_updates(
                dl, case_id, EmbargoConsentState.TIMED_OUT, _INVITEE
            )
            == []
        )
        case = dl.read(case_id)
        assert isinstance(case, CoreCase)
        participant = dl.read(case.actor_participant_index[_INVITEE])
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(embargo_id)
            is not EmbargoConsentState.TIMED_OUT
        )

    @pytest.mark.spec("CLP-10-025")
    def test_late_accept_with_an_internal_error_raises_and_is_not_judged(
        self, make_payload: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An internal error in the expiry decision ends the handler (ADR-0095).

        The Accept must not be judged on a tree that crashed: the handler
        raises instead of reporting an answer.
        """
        import py_trees

        from vultron.errors import VultronBTInternalError

        class _Crashing(py_trees.behaviour.Behaviour):
            def update(self) -> Never:
                raise KeyError("bug")

        _, _, _, judged, use_case = self._late_accept_with_expiry_commit(
            make_payload,
            monkeypatch,
            "late-crash",
            _Crashing(name="CrashingExpiryCommit"),
        )

        with pytest.raises(VultronBTInternalError):
            run_in_act(use_case)
        assert judged == []

    @pytest.mark.spec("EMB-17-002", "CM-18-003")
    @pytest.mark.parametrize(
        ("start", "triggers"),
        [
            (EmbargoConsentState.TIMED_OUT, [PEC_Trigger.AGREE]),
            (EmbargoConsentState.DECLINED, [PEC_Trigger.AGREE]),
        ],
        ids=["timed-out-agrees-directly", "declined-agrees-directly"],
    )
    def test_late_accept_reaches_signatory_by_the_legal_path(
        self,
        make_payload: Callable[..., Any],
        monkeypatch: pytest.MonkeyPatch,
        start: EmbargoConsentState,
        triggers: list[PEC_Trigger],
    ) -> None:
        """A late Accept of the current embargo reaches AGREED by a legal path.

        ``AGREE`` is legal from ``TIMED_OUT`` (ADR-0118) and from
        ``DECLINED`` (CM-18-003), so either row agrees directly: a declined
        participant that accepts has changed its answer, and is not invited
        again first (EMB-17-002).  Neither row keeps a deadline once it
        leaves ``INVITED``; the row state itself closes the invitation.
        """
        from vultron.core.behaviors.embargo.nodes import expiry_commit
        from vultron.core.models.case_participant import (
            CaseParticipant as _CoreParticipant,
        )

        applied: list[PEC_Trigger] = []
        original = _CoreParticipant.apply_pec_transition

        def _spy(
            self: _CoreParticipant,
            embargo_id: str,
            trigger: PEC_Trigger,
            *args: Any,
            **kwargs: Any,
        ) -> None:
            applied.append(trigger)
            return original(self, embargo_id, trigger, *args, **kwargs)

        monkeypatch.setattr(_CoreParticipant, "apply_pec_transition", _spy)
        # The expiry decides its row by the consent table, then copies it
        # through the one apply function (ADR-0124).
        original_move = expiry_commit.consent_row_move

        def _move_spy(
            case_file: EmbargoCaseFile,
            actor_id: str,
            embargo_id: str,
            trigger: PEC_Trigger,
        ) -> ConsentRowChange | None:
            applied.append(trigger)
            return original_move(case_file, actor_id, embargo_id, trigger)

        monkeypatch.setattr(expiry_commit, "consent_row_move", _move_spy)

        dl = _make_dl(actor_id=_COORD)
        case_id = f"https://example.org/cases/late-{start.value.lower()}"
        embargo_id = f"{case_id}/embargos/e1"
        case, embargo, _ = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=start,
            invitee_deadline=_PAST,
        )
        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)

        event = _make_accept_event(
            proposal, case, _INVITEE, make_payload, at=dl
        )
        applied.clear()
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        participant = dl.read(fresh_case.actor_participant_index[_INVITEE])
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(embargo_id) == EmbargoConsentState.AGREED
        )
        # The honoured Accept is recorded as an on-time Accept is: its row is
        # checked before the commit and applied after it (EMB-17-002), so
        # the trigger shows up more than once, but nothing else moves first.
        assert list(dict.fromkeys(t for t in applied if t in triggers)) == (
            triggers
        )
        if start is EmbargoConsentState.TIMED_OUT:
            assert PEC_Trigger.INVITE not in applied

    @pytest.mark.spec("EMB-17-003")
    @pytest.mark.spec("EMB-17-005")
    @pytest.mark.spec("MSM-07-012")
    @pytest.mark.parametrize(
        "stale_deadline",
        [_PAST, _FUTURE],
        ids=["deadline-passed", "deadline-open"],
    )
    def test_late_accept_reinvite_when_stale_embargo(
        self, make_payload: Callable[..., Any], stale_deadline: datetime
    ) -> None:
        """An Accept of stale terms → refused, and re-invited to the current one.

        AC-3 of #2213, and AC-5 of #4291: the stale entry is final, so the
        embargo is no longer available whether or not the invitation's own
        deadline has passed.  The Accept is refused uncommitted with the
        refusal notice, and the accepter is asked about the embargo in force
        (MSM-07-012, EMB-17-003).
        """
        from unittest.mock import MagicMock

        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea2"
        current_embargo_id = "https://example.org/cases/ea2/embargos/current"
        stale_embargo_id = "https://example.org/cases/ea2/embargos/stale"

        # The invitee was invited to the stale embargo, which a revision
        # (the current one) has since superseded: its row for the stale entry
        # is frozen at INVITED with the passed deadline (ADR-0122).
        case, stale_embargo, _ = _make_active_embargo_case(
            dl,
            case_id,
            stale_embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=stale_deadline,
        )
        activate(case, current_embargo_id)
        dl.save(case)
        write_consent_rows(dl, case)
        dl.create(
            make(
                as_EmbargoEvent,
                id_=current_embargo_id,
                context=case_id,
                end_time=days_from_now(30),
            )
        )

        # Proposal was for the stale embargo
        stale_proposal = em_propose_embargo_activity(
            embargo=stale_embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/stale",
            at=authored_at(),
        )
        dl.create(stale_proposal)

        # Mock trigger_activity to capture re-invite call
        # Spy on the real factory: the CASE_MANAGER also builds the
        # invitee's Update(EmbargoConsent) entry through it (ADR-0124).
        trigger_mock = MagicMock(wraps=TriggerActivityAdapter(dl))

        def _sealed_invite(**kwargs: Any) -> tuple[str, str]:
            """What the factory returns: the id it was given (the relay's
            derived id, OX-06-002) and the sealed Invite body."""
            new_invite_id = kwargs["activity_id"]
            return new_invite_id, json.dumps(
                {
                    "id": new_invite_id,
                    "type": "Invite",
                    "actor": kwargs["actor"],
                    "to": kwargs["to"],
                    "context": kwargs["case_id"],
                    "published": kwargs["at"].isoformat(),
                    "endTime": kwargs["rsvp_deadline"].isoformat(),
                    "object": {
                        "type": "EmbargoEvent",
                        "id": kwargs["embargo_id"],
                    },
                }
            )

        trigger_mock.propose_embargo.side_effect = _sealed_invite

        event = _make_accept_event(
            stale_proposal, case, _INVITEE, make_payload
        )
        result = run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=trigger_mock,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert "no longer available" in (result.reason or "")
        assert_refusal_notice(
            dl,
            manager=_COORD,
            refused_id=event.activity_id,
            asserter=_INVITEE,
            reason="SUPERSEDED",
            case_id=case_id,
        )

        # propose_embargo should have been called with the CURRENT embargo
        trigger_mock.propose_embargo.assert_called_once()
        call_kwargs = trigger_mock.propose_embargo.call_args
        assert (
            call_kwargs.kwargs.get("embargo_id") == current_embargo_id
            or call_kwargs.args[0] == current_embargo_id
        )

        # The re-invite carries its own fresh deadline (ASK-03-004, CM-28-012).
        stamped = call_kwargs.kwargs.get("rsvp_deadline")
        published = call_kwargs.kwargs.get("at")
        assert isinstance(stamped, datetime)
        assert isinstance(published, datetime)
        assert stamped - published == timedelta(days=7)

        # Invitee consent should be INVITED (re-invited to current embargo), and
        # its record takes the re-invite's deadline, not the lapsed one.
        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        p_id = fresh_case.actor_participant_index[_INVITEE]
        participant = dl.read(p_id)
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(current_embargo_id)
            == EmbargoConsentState.INVITED
        )
        assert participant.rsvp_deadline_for(current_embargo_id) == stamped

    @pytest.mark.spec("EMB-17-004")
    @pytest.mark.spec("EMB-17-006")
    @pytest.mark.spec("EMB-17-007")
    @pytest.mark.spec("EMB-17-008")
    @pytest.mark.spec("EMB-17-015")
    @pytest.mark.spec("EMB-17-016")
    def test_late_accept_refused_when_em_exited(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Late Accept after EM EXITED → refused, actor stays in case (AC-4 #2213).

        Termination writes no consent (ADR-0122) and, with no embargo in
        force, nobody is a signatory; once EM is EXITED the terminated
        embargo is no longer available, so the Accept is refused uncommitted
        with the refusal notice alone: the case holds no terms to invite to
        (EMB-17-004, EMB-17-007).  The refusal is of the Accept, never of
        the actor's participation (EMB-17-006, EMB-17-008).
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea3"
        embargo_id = "https://example.org/cases/ea3/embargos/e3"

        case, embargo, _participant_id = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )
        # Simulate EM EXITED (embargo terminated)
        terminate(case)
        dl.save(case)

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p3",
            at=authored_at(),
        )
        dl.create(proposal)

        event = _make_accept_event(
            proposal, case, _INVITEE, make_payload, at=dl
        )
        entries_before = _case_entries(dl, case_id)
        outbox_before = list(dl.outbox_list())
        result = run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.REFUSED
        assert "TERMINATED" in (result.reason or "")

        # Actor must still be a case participant (not removed)
        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        assert _INVITEE in fresh_case.actor_participant_index

        # Consent is unchanged and nobody is bound (no embargo in force).
        p_id = fresh_case.actor_participant_index[_INVITEE]
        participant = dl.read(p_id)
        assert isinstance(participant, CaseParticipant)
        # The embargo is TERMINATED, so its rows accept no trigger (ADR-0122):
        # the overdue invitation is not timed out, nor honoured; the late
        # Accept signs nothing, and nobody is bound.
        assert (
            participant.consent_for(embargo_id) == EmbargoConsentState.INVITED
        )
        assert not participant.is_signatory(fresh_case.active_embargo_id)

        # Nothing is ledgered for the refused Accept, and the one thing sent
        # is the refusal notice (EMB-17-015, EMB-17-016).
        notice_id = refusal_notice_id(_COORD, event.activity_id)
        assert _case_entries(dl, case_id) == entries_before
        assert list(dl.outbox_list()) == [*outbox_before, notice_id]
        assert_refusal_notice(
            dl,
            manager=_COORD,
            refused_id=event.activity_id,
            asserter=_INVITEE,
            reason="no longer available",
            case_id=case_id,
        )

    @pytest.mark.spec("EMB-17-004")
    @pytest.mark.spec("CM-28-025")
    @pytest.mark.spec("EMB-17-017")
    @pytest.mark.spec("MSM-07-012")
    def test_late_accept_with_no_embargo_leaves_the_invitee_row_frozen(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Late Accept with EM NONE → refused, and the frozen row is kept.

        The invitee was invited to a proposal the owner then rejected, so EM
        is ``NONE`` and nothing is in force: the late Accept has nothing to
        sign.  The rejected entry is final, so its rows accept no trigger
        (ADR-0122): the invitation is not timed out and no expiry entry is
        committed, and the Accept is refused uncommitted with the refusal
        notice (EMB-17-004, MSM-07-012).
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea-none"
        embargo_id = "https://example.org/cases/ea-none/embargos/e1"

        case, embargo, invitee_p_id = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            em_active=False,
        )
        propose(case, embargo_id)
        reject(case, embargo_id)
        dl.save(case)
        invitee = cast(CaseParticipant, dl.read(invitee_p_id))
        invitee.embargo_consents = _rows(
            {embargo_id: EmbargoConsentState.INVITED}, _PAST
        )
        dl.save(invitee)
        assert case.em_state == EM.NONE

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)

        event = _make_accept_event(
            proposal, case, _INVITEE, make_payload, at=dl
        )
        entries_before = _case_entries(dl, case_id)
        result = run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                trigger_activity=TriggerActivityAdapter(dl),
                sync_port=SyncActivityAdapter(dl),
            )
        )
        assert result.disposition is HandlerDisposition.REFUSED
        assert_refusal_notice(
            dl,
            manager=_COORD,
            refused_id=event.activity_id,
            asserter=_INVITEE,
            reason="REJECTED",
            case_id=case_id,
        )

        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        participant = dl.read(fresh_case.actor_participant_index[_INVITEE])
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(embargo_id) == EmbargoConsentState.INVITED
        )
        assert _case_entries(dl, case_id) == entries_before
        assert (
            consent_row_updates(
                dl, case_id, EmbargoConsentState.TIMED_OUT, _INVITEE
            )
            == []
        )

    def test_late_accept_honored_when_em_revise_with_matching_embargo(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Late Accept with matching embargo in EM.REVISE → the invitee a signatory
        (EMB-17-001/issue #2875).

        When the active embargo ID matches and EM is REVISE (renegotiation in
        progress), the late Accept must be honored (consent recorded, actor
        transitions to AGREED) — not wrongly rerouted as a stale-embargo.
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea-revise"
        embargo_id = "https://example.org/cases/ea-revise/embargos/e1"

        case, embargo, _ = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )
        # An open revision puts EM in REVISE; the same embargo stays active.
        revision = make(
            as_EmbargoEvent,
            id_=f"{case_id}/embargos/e2",
            context=case_id,
            end_time=days_from_now(90),
        )
        dl.create(revision)
        propose(case, revision)
        assert case.em_state == EM.REVISE
        dl.save(case)

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)

        event = _make_accept_event(
            proposal, case, _INVITEE, make_payload, at=dl
        )
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        p_id = fresh_case.actor_participant_index[_INVITEE]
        participant = dl.read(p_id)
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(embargo_id) == EmbargoConsentState.AGREED
        )

    def test_accept_within_deadline_uses_normal_path(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Accept before deadline → normal BT path, signatory without expiry."""
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea4"
        embargo_id = "https://example.org/cases/ea4/embargos/e4"

        # Set up case with PROPOSED EM and vendor participant
        case = make(
            VulnerabilityCase,
            id_=case_id,
            name="Normal Accept",
            attributed_to=_COORD,
        )
        embargo = make(
            as_EmbargoEvent,
            id_=embargo_id,
            context=case_id,
            end_time=days_from_now(45),
        )
        propose(case, embargo_id)

        invitee_cp = make(
            WireCP,
            attributed_to=_INVITEE,
            context=case_id,
            embargo_consents=_rows(
                {embargo_id: EmbargoConsentState.INVITED}, _FUTURE
            ),
            case_roles=[CVDRole.VENDOR],
        )
        invitee_cp_core = invitee_cp

        # The receiver is the CASE_MANAGER (CM-02-014, BT-17-005).
        seed_store_owner_as_case_manager(dl, case)
        dl.create(case)
        dl.create(embargo)
        dl.create(invitee_cp_core)
        case.actor_participant_index[_INVITEE] = invitee_cp_core.id_
        dl.save(case)

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_INVITEE,
            to=[_COORD],
            id_=f"{case_id}/proposals/p4",
            at=authored_at(),
        )
        dl.create(proposal)
        case.pending_embargo_proposal_index[embargo_id] = proposal.id_
        dl.save(case)

        event = _make_accept_event(proposal, case, _COORD, make_payload, at=dl)
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        # Normal path: the coordinator's consent is recorded; its Accept of
        # the Invite decides nothing for the case (ADR-0122).
        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        assert fresh_case.current_status.em.state == EM.PROPOSED
        coord = dl.read(fresh_case.actor_participant_index[_COORD])
        assert isinstance(coord, CaseParticipant)
        assert coord.consent_for(embargo_id) == EmbargoConsentState.AGREED

    def test_accept_no_deadline_uses_normal_path(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Accept with no deadline → policy window fallback, normal path."""
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea5"
        embargo_id = "https://example.org/cases/ea5/embargos/e5"

        case = make(
            VulnerabilityCase,
            id_=case_id,
            name="No Deadline Accept",
            attributed_to=_COORD,
        )
        embargo = make(
            as_EmbargoEvent,
            id_=embargo_id,
            context=case_id,
            end_time=days_from_now(45),
        )
        propose(case, embargo_id)

        invitee_cp = make(
            WireCP,
            attributed_to=_INVITEE,
            context=case_id,
            embargo_consents=_rows({embargo_id: EmbargoConsentState.INVITED}),
            case_roles=[CVDRole.VENDOR],
        )
        invitee_cp_core = invitee_cp
        # No deadline set — the INVITED row carries none

        # The receiver is the CASE_MANAGER (CM-02-014, BT-17-005).
        seed_store_owner_as_case_manager(dl, case)
        dl.create(case)
        dl.create(embargo)
        dl.create(invitee_cp_core)
        case.actor_participant_index[_INVITEE] = invitee_cp_core.id_
        dl.save(case)

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_INVITEE,
            to=[_COORD],
            id_=f"{case_id}/proposals/p5",
            at=authored_at(),
        )
        dl.create(proposal)
        case.pending_embargo_proposal_index[embargo_id] = proposal.id_
        dl.save(case)

        event = _make_accept_event(proposal, case, _COORD, make_payload, at=dl)
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        # Normal path: the coordinator's consent is recorded; its Accept of
        # the Invite decides nothing for the case (ADR-0122).
        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        assert fresh_case.current_status.em.state == EM.PROPOSED
        coord = dl.read(fresh_case.actor_participant_index[_COORD])
        assert isinstance(coord, CaseParticipant)
        assert coord.consent_for(embargo_id) == EmbargoConsentState.AGREED

    def test_expiry_creates_distinct_ledger_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Late Accept after expiry creates a ledger entry distinct from Reject (CM-28-009)."""

        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea6"
        embargo_id = "https://example.org/cases/ea6/embargos/e6"

        case, embargo, _ = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p6",
            at=authored_at(),
        )
        dl.create(proposal)

        event = _make_accept_event(
            proposal, case, _INVITEE, make_payload, at=dl
        )
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        # The CASE_MANAGER's Update(EmbargoConsent) carrying the TIMED_OUT
        # row records the expiry (CM-28-005, CM-28-009, ADR-0140).
        expiry_entries = consent_row_updates(
            dl, case_id, EmbargoConsentState.TIMED_OUT, _INVITEE
        )
        assert expiry_entries, "Expected the TIMED_OUT row's Update entry"
        expiry_entry = expiry_entries[0]
        # Distinguishable from an explicit Reject: the CASE_MANAGER authors
        # it, and the row it carries is TIMED_OUT, not DECLINED.
        assert expiry_entry.semantic_type != "reject_invite_to_embargo_on_case"
        assert expiry_entry.payload_snapshot["actor"] == dl.actor_id

    def test_late_accept_ac2_signatory_participant_no_crash(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """AC-2: late Accept for current embargo on an AGREED participant must not crash.

        If the participant is already AGREED (reached that state without
        passing through INVITED since the last invite), calling
        record_participant_consent(PEC_Trigger.INVITE) on them would raise
        VultronInvalidStateTransitionError (AGREED → INVITED is illegal,
        CM-18-004).  The use case must guard the INVITE call and stay
        idempotent — participant remains AGREED (issue #3358).
        """
        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea-sig-ac2"
        embargo_id = "https://example.org/cases/ea-sig-ac2/embargos/e1"

        # Seed case with an AGREED participant (already accepted the embargo).
        case, embargo, _ = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.AGREED,
            invitee_deadline=_PAST,
        )

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p-sig-ac2",
            at=authored_at(),
        )
        dl.create(proposal)

        event = _make_accept_event(
            proposal, case, _INVITEE, make_payload, at=dl
        )
        # Must not raise VultronInvalidStateTransitionError (bug #3358).
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
            )
        )

        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        p_id = fresh_case.actor_participant_index[_INVITEE]
        participant = dl.read(p_id)
        assert isinstance(participant, CaseParticipant)
        # Idempotent: still AGREED (no state change for already-consenting actor).
        assert (
            participant.consent_for(embargo_id) == EmbargoConsentState.AGREED
        )

    def test_late_accept_ac3_signatory_participant_no_crash(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """AC-3: late Accept for stale embargo on an AGREED participant must not crash.

        When the participant is already AGREED for the current active embargo
        and sends an Accept for a stale (replaced) embargo, calling
        record_participant_consent(PEC_Trigger.INVITE) on them would crash
        (AGREED → INVITED is illegal).  The use case must skip the re-invite
        and leave the participant AGREED (issue #3358).
        """
        from unittest.mock import MagicMock

        dl = _make_dl(actor_id=_COORD)
        case_id = "https://example.org/cases/ea-sig-ac3"
        current_embargo_id = (
            "https://example.org/cases/ea-sig-ac3/embargos/current"
        )
        stale_embargo_id = (
            "https://example.org/cases/ea-sig-ac3/embargos/stale"
        )

        # Participant is AGREED on the current embargo.
        case, _current_embargo, _ = _make_active_embargo_case(
            dl,
            case_id,
            current_embargo_id,
            invitee_consent=EmbargoConsentState.AGREED,
            invitee_deadline=_PAST,
        )

        stale_embargo = make(
            as_EmbargoEvent,
            id_=stale_embargo_id,
            context=case_id,
            end_time=days_from_now(45),
        )
        dl.create(stale_embargo)

        stale_proposal = em_propose_embargo_activity(
            embargo=stale_embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/stale-sig",
            at=authored_at(),
        )
        dl.create(stale_proposal)

        # Spy on the real factory: the CASE_MANAGER also builds the
        # invitee's Update(EmbargoConsent) entry through it (ADR-0124).
        trigger_mock = MagicMock(wraps=TriggerActivityAdapter(dl))
        trigger_mock.propose_embargo.return_value = (
            f"{case_id}/proposals/reinvite-sig",
            {},
        )

        event = _make_accept_event(
            stale_proposal, case, _INVITEE, make_payload
        )
        # Must not raise VultronInvalidStateTransitionError (bug #3358).
        run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                trigger_activity=trigger_mock,
                wire_render_port=As2WireRenderAdapter(),
                sync_port=SyncActivityAdapter(dl),
            )
        )

        fresh_case = dl.read(case_id)
        assert isinstance(fresh_case, CoreCase)
        p_id = fresh_case.actor_participant_index[_INVITEE]
        participant = dl.read(p_id)
        assert isinstance(participant, CaseParticipant)
        # Already AGREED for current embargo — no re-invite needed.
        assert (
            participant.consent_for(current_embargo_id)
            == EmbargoConsentState.AGREED
        )


class TestExpiryIsTheManagersAlone:
    """CM-28-014: only the CASE_MANAGER evaluates expiry and commits its entry."""

    @pytest.mark.spec("CM-28-014", "CM-28-016")
    def test_non_manager_commits_no_expiry_entry(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """A replica that sees a late Accept writes no expiry entry."""

        dl = _make_dl(actor_id=_OTHER)
        case_id = "https://example.org/cases/lapse-replica"
        embargo_id = f"{case_id}/embargos/e1"
        case, embargo, _participant_id = _make_active_embargo_case(
            dl,
            case_id,
            embargo_id,
            invitee_consent=EmbargoConsentState.INVITED,
            invitee_deadline=_PAST,
        )

        proposal = em_propose_embargo_activity(
            embargo=embargo,
            context=case.id_,
            actor=_COORD,
            to=[_INVITEE],
            id_=f"{case_id}/proposals/p1",
            at=authored_at(),
        )
        dl.create(proposal)
        # The replica holds an addressed copy, so the door check (HP-01-005)
        # admits it and the expiry path is what is under test.
        accept = em_accept_embargo_activity(
            proposal=proposal,
            context=case.id_,
            actor=_INVITEE,
            to=[_COORD],
            cc=[_OTHER],
            at=authored_at(),
        )
        event = make_payload(accept, receiving_actor_id=_OTHER, at=dl)

        result = run_in_act(
            AcceptInviteToEmbargoOnCaseReceivedUseCase(
                dl,
                event,
                sync_port=SyncActivityAdapter(dl),
                trigger_activity=TriggerActivityAdapter(dl),
                wire_render_port=As2WireRenderAdapter(),
            )
        )

        expiry_entries = [
            e
            for e in dl.list_objects("CaseLedgerEntry")
            if isinstance(e, CaseLedgerEntry)
            and is_consent_row_update(e, EmbargoConsentState.TIMED_OUT)
        ]
        assert expiry_entries == []
        # Nor does it compute one: the invitee's consent is left as it was,
        # and the answer is refused as the manager's to adjudicate (HP-01-005).
        participant = dl.read(_participant_id)
        assert isinstance(participant, CaseParticipant)
        assert (
            participant.consent_for(embargo_id) == EmbargoConsentState.INVITED
        )
        assert result.disposition is HandlerDisposition.REFUSED


class TestLapseIsDerived:
    """A lapse is read from the rows and the case, never stored (CM-18-016).

    A signatory to embargo A that holds no AGREED row for the longer
    embargo B activated after it has lapsed: ``has_lapsed`` says so and the
    content gate (``is_active_participant``) excludes it.  Asking it again
    (INVITE) and its agreement (AGREE) make it a signatory to B.
    """

    @staticmethod
    def _case_with_signatory(
        dl: SqliteDataLayer, active_id: str, a_id: str
    ) -> tuple[VulnerabilityCase, str]:
        case_id = "https://example.org/cases/derived-lapse"
        case = make(
            VulnerabilityCase,
            id_=case_id,
            name="Derived lapse",
            attributed_to=_COORD,
        )
        activate(case, active_id)
        signatory = make(
            WireCP,
            attributed_to=_INVITEE,
            context=case_id,
            case_roles=[CVDRole.VENDOR],
            embargo_consents=_rows({a_id: EmbargoConsentState.AGREED}),
        )
        dl.create(case)
        dl.create(signatory)
        case.actor_participant_index[_INVITEE] = signatory.id_
        case.case_participants.append(signatory.id_)
        dl.save(case)
        return case, signatory.id_

    @pytest.mark.spec("CM-18-001")
    @pytest.mark.spec("CM-18-016")
    def test_activating_a_longer_embargo_lapses_the_silent_signatory(
        self,
    ) -> None:
        """No row for B is written, yet the signatory to A has lapsed and is inert."""
        dl = _make_dl()
        a_id = "https://example.org/cases/derived-lapse/embargos/a"
        b_id = "https://example.org/cases/derived-lapse/embargos/b"
        case, participant_id = self._case_with_signatory(dl, a_id, a_id)
        participant = cast(CaseParticipant, dl.read(participant_id))
        assert participant.is_signatory(case.active_embargo_id)
        assert case.is_active_participant(participant)

        # B is proposed (every participant gets its UNINVITED row, ADR-0122)
        # and activated; the activation writes nothing for the silent
        # signatory.
        participant.write_uninvited_rows([b_id])
        before = list(participant.embargo_consents)
        activate(case, b_id)

        assert participant.embargo_consents == before
        assert participant.consent_for(b_id) == EmbargoConsentState.UNINVITED
        assert participant.has_lapsed(case.embargo_register)
        assert not participant.is_signatory(case.active_embargo_id)
        assert not case.is_active_participant(participant)

    @pytest.mark.spec("CM-18-001")
    @pytest.mark.spec("EP-09-004")
    def test_reinvite_keeps_the_old_row_and_accept_makes_it_signatory_again(
        self,
    ) -> None:
        """INVITE to B keeps AGREED(A); AGREE of B ends the lapse."""
        dl = _make_dl()
        a_id = "https://example.org/cases/derived-lapse/embargos/a"
        b_id = "https://example.org/cases/derived-lapse/embargos/b"
        case, participant_id = self._case_with_signatory(dl, a_id, a_id)
        activate(case, b_id)
        dl.save(case)
        write_consent_rows(dl, case)

        change = EmbargoLifecycle(persistence=dl).record_embargo_invite(
            case_id=case.id_,
            invitee_id=_INVITEE,
            embargo_id=b_id,
        )
        participant = cast(CaseParticipant, dl.read(participant_id))
        assert participant.consent_for(a_id) == EmbargoConsentState.AGREED
        assert participant.consent_for(b_id) == EmbargoConsentState.INVITED
        assert [
            (c.embargo_id, c.consent_before, c.consent_after)
            for c in change.participant_changes
        ] == [
            (
                b_id,
                EmbargoConsentState.UNINVITED.value,
                EmbargoConsentState.INVITED.value,
            )
        ]
        # Asked but not yet answered: still lapsed, still inert.
        assert participant.has_lapsed(case.embargo_register)
        assert not case.is_active_participant(participant)

        assert participant.sign_embargo(b_id) is True
        assert not participant.has_lapsed(case.embargo_register)
        assert participant.is_signatory(b_id)
        assert case.is_active_participant(participant)
        # The earlier acceptance is history, not undone.
        assert participant.consent_for(a_id) == EmbargoConsentState.AGREED

    @pytest.mark.spec("CM-18-001")
    def test_declining_the_longer_embargo_is_a_refusal_not_a_lapse(
        self,
    ) -> None:
        """A DECLINED row for B is an answer: not lapsed, but inert all the same."""
        dl = _make_dl()
        a_id = "https://example.org/cases/derived-lapse/embargos/a"
        b_id = "https://example.org/cases/derived-lapse/embargos/b"
        case, participant_id = self._case_with_signatory(dl, a_id, a_id)
        activate(case, b_id)
        participant = cast(CaseParticipant, dl.read(participant_id))
        participant.write_uninvited_rows([b_id])
        participant.apply_pec_transition(
            b_id,
            PEC_Trigger.DECLINE,
            entry_status=case.embargo_register_status(b_id),
        )

        assert not participant.has_lapsed(case.embargo_register)
        assert not participant.is_signatory(b_id)
        assert not case.is_active_participant(participant)


class TestOwnerAnswerToRelayedInvite:
    """The case owner's answer to a relayed embargo Invite is its own (EP-09-005/006).

    The protocol never requires an automatic answer.  The prototype keeps one
    bounded auto-accept: the owner accepts on its own only at ``EM.NONE``, the
    Invite's own open register entry set aside (SYNC-19-001), and only for terms
    no longer than its own policy duration; in every other case — above all
    a revision Invite while an embargo is active — it holds the answer.  A
    non-owner participant's default accept is unchanged.
    """

    @pytest.mark.parametrize(
        ("em_state", "roles", "proposal_days", "policy_days", "answers"),
        [
            # The regression: a revision Invite at an active embargo.
            (EM.ACTIVE, [CVDRole.CASE_OWNER], 60, 30, []),
            (EM.ACTIVE, [CVDRole.CASE_OWNER], 10, 30, []),
            (EM.REVISE, [CVDRole.CASE_OWNER], 10, 30, []),
            # The bounded auto-accept: no embargo yet, within own policy.
            # The owner's acceptance is its activation (ADR-0199).
            (EM.NONE, [CVDRole.CASE_OWNER], 10, 30, ["Update"]),
            # Beyond the owner's policy, or no policy to bound against.
            (EM.NONE, [CVDRole.CASE_OWNER], 60, 30, []),
            (EM.NONE, [CVDRole.CASE_OWNER], 10, None, []),
            # A non-owner's default accept records its own consent only.
            (EM.ACTIVE, [CVDRole.VENDOR], 60, 30, ["Accept"]),
        ],
        ids=[
            "owner-active-longer-holds",
            "owner-active-shorter-holds",
            "owner-revise-holds",
            "owner-none-within-policy-accepts",
            "owner-none-beyond-policy-holds",
            "owner-none-no-policy-holds",
            "non-owner-active-accepts",
        ],
    )
    @pytest.mark.spec("EP-09-005", "EP-09-006")
    def test_owner_answer_is_bounded(
        self,
        make_payload: Callable[..., Any],
        em_state: EM,
        roles: list[CVDRole],
        proposal_days: int,
        policy_days: int | None,
        answers: list[str],
    ) -> None:
        dl = _make_dl(actor_id=_INVITEE)
        case, embargo = seed_invitee_case(
            dl,
            "https://example.org/cases/owner-answer",
            em_state=em_state,
            roles=roles,
            proposal_days=proposal_days,
            policy_days=policy_days,
        )

        result = deliver_relayed_invite(dl, case, embargo, make_payload)

        assert result.disposition is HandlerDisposition.APPLIED
        assert answers_in_outbox(dl, _INVITEE) == answers

    @pytest.mark.spec("EP-09-005", "SYNC-19-001")
    def test_owner_holds_while_another_proposal_is_open(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """Only the Invite's own entry is set aside, never another's (#5199)."""
        dl = _make_dl(actor_id=_INVITEE)
        case, embargo = seed_invitee_case(
            dl,
            "https://example.org/cases/owner-other-open",
            em_state=EM.NONE,
            roles=[CVDRole.CASE_OWNER],
            proposal_days=10,
            policy_days=30,
        )
        other = make(
            as_EmbargoEvent,
            id_=f"{case.id_}/embargos/e-other",
            context=case.id_,
            end_time=days_from_now(20),
        )
        dl.create(other)
        propose(case, other.id_, embargo.id_)
        dl.save(case)

        result = deliver_relayed_invite(dl, case, embargo, make_payload)

        assert result.disposition is HandlerDisposition.APPLIED
        assert answers_in_outbox(dl, _INVITEE) == []

    @pytest.mark.parametrize(
        ("em_state", "decide"),
        [
            (EM.NONE, activate),
            (EM.NONE, reject),
            # A revision activated over the prior embargo: its entry is
            # ACTIVE beside a SUPERSEDED one.
            (EM.ACTIVE, activate),
        ],
        ids=["first-activated", "first-rejected", "revision-activated"],
    )
    @pytest.mark.spec("EP-09-005", "SYNC-19-001")
    def test_owner_holds_a_late_invite_for_a_decided_proposal(
        self,
        make_payload: Callable[..., Any],
        em_state: EM,
        decide: Callable[..., Any],
    ) -> None:
        """A proposal the register already decided is not answered again.

        Only the proposal's own *open* entry is set aside; a late relayed
        Invite for a decided proposal neither raises nor sends an Activate.
        """
        dl = _make_dl(actor_id=_INVITEE)
        case, embargo = seed_invitee_case(
            dl,
            f"https://example.org/cases/owner-late-{decide.__name__}",
            em_state=em_state,
            roles=[CVDRole.CASE_OWNER],
            proposal_days=10,
            policy_days=30,
        )
        propose(case, embargo)
        decide(case, embargo.id_)
        dl.save(case)

        result = deliver_relayed_invite(dl, case, embargo, make_payload)

        assert result.disposition is HandlerDisposition.APPLIED
        assert answers_in_outbox(dl, _INVITEE) == []

    @pytest.mark.parametrize(
        ("roles", "verb", "object_type", "is_decision"),
        [
            ([CVDRole.CASE_OWNER], "Update", "EmbargoEvent", True),
            ([CVDRole.VENDOR], "Accept", "Invite", False),
        ],
        ids=["owner-sends-its-decision", "participant-sends-its-consent"],
    )
    @pytest.mark.spec("EP-09-005", "MSM-07-003", "MSM-07-008", "RF-08-001")
    def test_the_owners_auto_answer_is_its_decision_for_the_case(
        self,
        make_payload: Callable[..., Any],
        roles: list[CVDRole],
        verb: str,
        object_type: str,
        is_decision: bool,
    ) -> None:
        """The owner sets the embargo's status; a participant accepts the Invite.

        ADR-0199: the owner's answer decides the proposal, so it is
        ``Update(EmbargoEvent{status: ACTIVE})`` naming the proposer's own
        Invite in ``inReplyTo`` (here the CASE_MANAGER proposed, so the Invite
        it received); anyone else's is ``Accept(Invite(EmbargoEvent))``, its
        own consent.
        """
        from vultron.adapters.outbox_sealed_body import read_sealed_body_dict

        dl = _make_dl(actor_id=_INVITEE)
        case, embargo = seed_invitee_case(
            dl,
            "https://example.org/cases/owner-answer-shape",
            em_state=EM.NONE,
            roles=roles,
            proposal_days=10,
            policy_days=30,
        )

        invite_id = f"{case.id_}/embargo_proposals/relayed"
        result = deliver_relayed_invite(
            dl, case, embargo, make_payload, invite_id=invite_id
        )

        assert result.disposition is HandlerDisposition.APPLIED
        (answer_id,) = [
            activity_id
            for activity_id in dl.outbox_list()
            if getattr(dl.read(activity_id), "type_", None) == verb
        ]
        body = read_sealed_body_dict(dl, answer_id)
        assert body is not None
        assert resolved_wire_type_name(body["object"]["type"]) == object_type
        if is_decision:
            assert body["inReplyTo"] == invite_id
            assert body["object"]["id"] == embargo.id_
            assert body["object"]["status"] == "ACTIVE"
            assert body["context"] == case.id_
            assert "target" not in body
        else:
            assert body["object"]["object"]["id"] == embargo.id_

    @pytest.mark.spec("RF-08-001")
    def test_the_owners_decision_names_the_proposers_invite_not_the_relay(
        self, make_payload: Callable[..., Any]
    ) -> None:
        """The owner answers a relay; its decision names the proposal (#6626).

        The CASE_MANAGER relayed another participant's proposal, so the
        Invite the owner received names that proposer in ``attributedTo``
        and the proposer's own Invite in ``inReplyTo``.  The owner's
        activation names the proposer's Invite, not the relay (ADR-0199).
        """
        from vultron.adapters.outbox_sealed_body import read_sealed_body_dict

        dl = _make_dl(actor_id=_INVITEE)
        case, embargo = seed_invitee_case(
            dl,
            "https://example.org/cases/owner-answer-relay",
            em_state=EM.NONE,
            roles=[CVDRole.CASE_OWNER],
            proposal_days=10,
            policy_days=30,
        )
        proposers_invite = f"{case.id_}/embargo_proposals/finder"

        result = deliver_relayed_invite(
            dl,
            case,
            embargo,
            make_payload,
            invite_id=f"{case.id_}/embargo_proposals/relayed",
            relayed_from=(
                "https://example.org/users/finder",
                proposers_invite,
            ),
        )

        assert result.disposition is HandlerDisposition.APPLIED
        (answer_id,) = [
            activity_id
            for activity_id in dl.outbox_list()
            if getattr(dl.read(activity_id), "type_", None) == "Update"
        ]
        body = read_sealed_body_dict(dl, answer_id)
        assert body is not None
        assert body["inReplyTo"] == proposers_invite
