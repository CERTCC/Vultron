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

"""Where a received participant status lands, and what it leaves alone (CM-04).

Each test sends an ``Add(ParticipantStatus)`` to the CASE_MANAGER through
:class:`AddParticipantStatusToParticipantReceivedUseCase`, the use case the
inbox dispatcher runs, and reads the CASE_MANAGER's store afterwards.  Only
the CASE_MANAGER writes the record directly; every replica takes it from the
CASE_MANAGER's ledger (RSH-08-003), so the CASE_MANAGER is the receiver whose
store these tests read.

The case seats a vendor (the Case Owner), a deployer, a reporter and the
CASE_MANAGER, so a status recorded on the wrong participant, or a case-level
value moved by a participant-specific transition, shows up against a
participant or a value that should not have changed.

Per specs/case-management.yaml CM-04-001, CM-04-002, CM-04-004, CM-04-006,
CM-04-007.
"""

from dataclasses import dataclass

import pytest

from test.support.act_runner import run_in_act, run_tree
from test.support.embargo_register import (
    activate,
    agree_to_active_embargo,
    write_consent_rows,
)
from test.support.future_dates import days_from_now
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import (
    DDimension,
    EmDimension,
    PxaDimension,
    RmDimension,
    VfDimension,
)
from vultron.core.models.events.status import (
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import add_status_to_participant_activity
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import (
    as_CaseStatus,
    as_ParticipantStatus,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

CASE_MANAGER_ID = "https://example.org/actors/cm04-case-manager"
VENDOR_ID = "https://example.org/actors/cm04-vendor"
DEPLOYER_ID = "https://example.org/actors/cm04-deployer"
REPORTER_ID = "https://example.org/actors/cm04-reporter"
CASE_ID = "https://example.org/cases/cm04"
EMBARGO_ID = f"{CASE_ID}/embargo_events/e1"


@dataclass(frozen=True)
class _Seat:
    """One participant seated on the case, with its first status."""

    actor_id: str
    roles: tuple[CVDRole, ...]
    rm: RM
    vf: CS_vf | None = None
    d: CS_d | None = None

    @property
    def participant_id(self) -> str:
        return f"{CASE_ID}/participants/{self.actor_id.rsplit('/', 1)[-1]}"


VENDOR = _Seat(
    VENDOR_ID, (CVDRole.CASE_OWNER, CVDRole.VENDOR), RM.ACCEPTED, vf=CS_vf.Vf
)
DEPLOYER = _Seat(DEPLOYER_ID, (CVDRole.DEPLOYER,), RM.ACCEPTED, d=CS_d.d)
REPORTER = _Seat(REPORTER_ID, (CVDRole.REPORTER,), RM.VALID)
MANAGER = _Seat(CASE_MANAGER_ID, (CVDRole.CASE_MANAGER,), RM.ACCEPTED)
SEATS = (VENDOR, DEPLOYER, REPORTER, MANAGER)


def _status(
    status_id: str,
    *,
    rm: RM,
    vf: CS_vf | None = None,
    d: CS_d | None = None,
    pxa: CS_pxa | None = None,
) -> as_ParticipantStatus:
    """A participant status; *pxa* given embeds a case-level P/X/A report."""
    return make(
        as_ParticipantStatus,
        id_=status_id,
        context=CASE_ID,
        rm=RmDimension(state=rm),
        vf=VfDimension(state=vf) if vf is not None else None,
        d=DDimension(state=d) if d is not None else None,
        case_status=(
            None
            if pxa is None
            else make(
                as_CaseStatus,
                id_=f"{status_id}/cs",
                context=CASE_ID,
                em=EmDimension(state=EM.NONE),
                pxa=PxaDimension(state=pxa),
            )
        ),
    )


def _seed_case(
    *, embargoed: bool, pxa: CS_pxa = CS_pxa.pxa
) -> SqliteDataLayer:
    """The CASE_MANAGER's store holding the four-participant case.

    *embargoed* puts an embargo in force that every participant agreed to,
    so the case-level EM state is ``ACTIVE`` before the status arrives.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=CASE_MANAGER_ID)
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        name="CM-04 Case",
        attributed_to=CASE_MANAGER_ID,
    )
    for seat in SEATS:
        participant = make(
            as_CaseParticipant,
            id_=seat.participant_id,
            context=CASE_ID,
            attributed_to=seat.actor_id,
            case_roles=list(seat.roles),
        )
        first = _status(
            f"{seat.participant_id}/statuses/first",
            rm=seat.rm,
            vf=seat.vf,
            d=seat.d,
        )
        participant.participant_statuses.append(first)
        case.add_participant(participant)
        dl.create(participant)
        dl.create(first)
    if pxa is not CS_pxa.pxa:
        case.append_case_status(authored_at(), pxa=pxa)
    embargo = make(
        as_EmbargoEvent,
        id_=EMBARGO_ID,
        context=CASE_ID,
        end_time=days_from_now(45),
    )
    if embargoed:
        activate(case, embargo)
        dl.create(embargo)
    dl.create(case)
    if embargoed:
        write_consent_rows(dl, case)
        agree_to_active_embargo(dl, case, *(s.actor_id for s in SEATS))
    return dl


def _send(
    dl: SqliteDataLayer,
    status: as_ParticipantStatus,
    *,
    sender: _Seat,
    target: _Seat | None = None,
) -> HandlerResult:
    """Deliver *sender*'s ``Add(ParticipantStatus)`` to the CASE_MANAGER.

    *target* is the participant whose status history the Add names; it
    defaults to the sender's own.
    """
    target = target or sender
    activity = add_status_to_participant_activity(
        status=status,
        participant=make(
            as_CaseParticipant,
            id_=target.participant_id,
            context=CASE_ID,
            attributed_to=target.actor_id,
        ),
        actor=sender.actor_id,
        to=[CASE_MANAGER_ID],
        context=make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="CM-04 Case",
            attributed_to=CASE_MANAGER_ID,
        ),
        at=authored_at(),
    )
    event = received_event(activity, at=dl)
    assert isinstance(event, AddParticipantStatusToParticipantReceivedEvent)
    return run_in_act(
        AddParticipantStatusToParticipantReceivedUseCase(
            dl,
            event,
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
        )
    )


def _statuses(dl: SqliteDataLayer, seat: _Seat) -> list[ParticipantStatus]:
    participant = dl.read(seat.participant_id)
    assert isinstance(participant, CaseParticipant), seat.participant_id
    return list(participant.participant_statuses)


def _latest(dl: SqliteDataLayer, seat: _Seat) -> ParticipantStatus:
    return _statuses(dl, seat)[-1]


def _assert_admitted(result: HandlerResult) -> None:
    """The status was admitted: recorded, whether or not its P/X/A was adopted.

    A non-owner's status is recorded on its participant but its case-level
    report is withheld until the Case Owner approves (RSH-01-002), which the
    use case reports as ``SKIPPED``; only ``REFUSED`` keeps nothing.
    """
    assert result.disposition in (
        HandlerDisposition.APPLIED,
        HandlerDisposition.SKIPPED,
    ), result


def _status_histories(dl: SqliteDataLayer) -> dict[str, list[str]]:
    """Each participant's recorded status ids, oldest first."""
    return {
        seat.actor_id: [str(s.id_) for s in _statuses(dl, seat)]
        for seat in SEATS
    }


def _case(dl: SqliteDataLayer) -> VulnerabilityCase:
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    return case


def _case_level(dl: SqliteDataLayer) -> tuple[EM, EM, CS_pxa, str | None]:
    """The case-level state: derived EM, stamped EM, PXA, embargo in force."""
    case = _case(dl)
    return (
        case.em_state,
        case.current_status.em.state,
        case.current_status.pxa.state,
        case.active_embargo_id,
    )


def _ledgered_types(dl: SqliteDataLayer) -> list[str]:
    return sorted(
        e.semantic_type
        for e in dl.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry)
    )


def _assert_only_seat_changed(
    before: dict[str, list[str]],
    after: dict[str, list[str]],
    seat: _Seat,
    status_id: str,
) -> None:
    """*seat*'s history gained *status_id*; every other history is unchanged."""
    assert after[seat.actor_id] == [*before[seat.actor_id], status_id]
    for other in SEATS:
        if other is not seat:
            assert after[other.actor_id] == before[other.actor_id], other


# ---------------------------------------------------------------------------
# CM-04-001: the declared RM state lands on the sender's own participant
# ---------------------------------------------------------------------------


class TestDeclaredRmLandsOnTheSender:
    @pytest.mark.spec("CM-04-001")
    def test_the_senders_participant_records_the_declared_rm(self) -> None:
        dl = _seed_case(embargoed=False)
        before = _status_histories(dl)
        status_id = f"{REPORTER.participant_id}/statuses/accepted"

        result = _send(dl, _status(status_id, rm=RM.ACCEPTED), sender=REPORTER)

        _assert_admitted(result)
        assert _latest(dl, REPORTER).rm.state == RM.ACCEPTED
        _assert_only_seat_changed(
            before, _status_histories(dl), REPORTER, status_id
        )

    @pytest.mark.spec("CM-04-001")
    def test_an_rm_declared_on_another_participants_record_is_not_recorded(
        self,
    ) -> None:
        """Even the Case Owner cannot declare another participant's RM: RM is
        self-declared, so the reporter's record keeps its own state."""
        dl = _seed_case(embargoed=False)
        before = _status_histories(dl)
        status_id = f"{REPORTER.participant_id}/statuses/by-owner"

        result = _send(
            dl,
            _status(status_id, rm=RM.ACCEPTED),
            sender=VENDOR,
            target=REPORTER,
        )

        assert result.disposition == HandlerDisposition.REFUSED, result
        assert _status_histories(dl) == before
        assert _latest(dl, REPORTER).rm.state == RM.VALID


# ---------------------------------------------------------------------------
# CM-04-002: a VFD transition lands on the sender's own participant status
# ---------------------------------------------------------------------------


class TestVfdTransitionLandsOnTheSender:
    @pytest.mark.spec("CM-04-002")
    def test_a_vendors_fix_readiness_is_recorded_on_the_vendor(self) -> None:
        dl = _seed_case(embargoed=False)
        before = _status_histories(dl)
        status_id = f"{VENDOR.participant_id}/statuses/fix-ready"

        result = _send(
            dl,
            _status(status_id, rm=RM.ACCEPTED, vf=CS_vf.VF),
            sender=VENDOR,
        )

        assert result.disposition == HandlerDisposition.APPLIED, result
        recorded = _latest(dl, VENDOR).vf
        assert recorded is not None
        assert recorded.state == CS_vf.VF
        _assert_only_seat_changed(
            before, _status_histories(dl), VENDOR, status_id
        )

    @pytest.mark.spec("CM-04-002")
    def test_a_deployers_deployment_is_recorded_on_the_deployer(self) -> None:
        dl = _seed_case(embargoed=False)
        before = _status_histories(dl)
        status_id = f"{DEPLOYER.participant_id}/statuses/deployed"

        result = _send(
            dl,
            _status(status_id, rm=RM.ACCEPTED, d=CS_d.D),
            sender=DEPLOYER,
        )

        _assert_admitted(result)
        recorded = _latest(dl, DEPLOYER).d
        assert recorded is not None
        assert recorded.state == CS_d.D
        _assert_only_seat_changed(
            before, _status_histories(dl), DEPLOYER, status_id
        )


# ---------------------------------------------------------------------------
# CM-04-004: an adopted P, X or A is recorded on the case's CaseStatus
# ---------------------------------------------------------------------------


class TestAdoptedPxaIsRecordedOnTheCaseStatus:
    @pytest.mark.spec("CM-04-004")
    @pytest.mark.parametrize(
        "reported",
        [
            pytest.param(CS_pxa.Pxa, id="public-disclosure"),
            # A published exploit makes the public aware (pX -> PX), so
            # the exploit report is PXa, not the ephemeral pXa.
            pytest.param(CS_pxa.PXa, id="exploit-publication"),
            pytest.param(CS_pxa.pxA, id="attack-observation"),
        ],
    )
    def test_the_case_status_records_the_adopted_pxa(
        self, reported: CS_pxa
    ) -> None:
        """The Case Owner's report is adopted, so the case-level PXA the
        CASE_MANAGER's ``CaseStatus`` records is the reported one, and the
        CASE_MANAGER commits that ``CaseStatus`` for the replicas."""
        dl = _seed_case(embargoed=False)
        status_id = f"{VENDOR.participant_id}/statuses/{reported.name}"

        result = _send(
            dl,
            _status(status_id, rm=RM.ACCEPTED, vf=CS_vf.Vf, pxa=reported),
            sender=VENDOR,
        )

        assert result.disposition == HandlerDisposition.APPLIED, result
        assert _case(dl).current_status.pxa.state == reported
        assert "add_case_status_to_case" in _ledgered_types(dl)


# ---------------------------------------------------------------------------
# CM-04-006: an RM or VFD transition leaves EM and PXA as they were
# ---------------------------------------------------------------------------


#: The two case-level baselines a participant transition must leave alone.
#: An embargo in force excludes any P, X or A latch (CSB-18-002 to
#: CSB-18-004), so the case that has a latch set has no embargo.
_BASELINES = [
    pytest.param(True, CS_pxa.pxa, id="embargo-active"),
    pytest.param(False, CS_pxa.PXa, id="public-and-exploited"),
]

_TRANSITIONS = [
    pytest.param(REPORTER, RM.ACCEPTED, None, None, id="rm"),
    pytest.param(VENDOR, RM.CLOSED, CS_vf.Vf, None, id="owner-rm-closed"),
    pytest.param(VENDOR, RM.ACCEPTED, CS_vf.VF, None, id="owner-vf"),
    pytest.param(DEPLOYER, RM.ACCEPTED, None, CS_d.D, id="d"),
]


class TestParticipantTransitionLeavesCaseLevelState:
    @pytest.mark.spec("CM-04-006")
    @pytest.mark.parametrize(("embargoed", "pxa"), _BASELINES)
    @pytest.mark.parametrize(("seat", "rm", "vf", "d"), _TRANSITIONS)
    def test_em_and_pxa_are_unchanged(
        self,
        embargoed: bool,
        pxa: CS_pxa,
        seat: _Seat,
        rm: RM,
        vf: CS_vf | None,
        d: CS_d | None,
    ) -> None:
        """A participant's RM, VF or D move, carrying no P/X/A report, leaves
        the derived and the stamped EM, the embargo in force and the case's
        PXA as they were.  The Case Owner's moves are included: its status
        is adopted, so the CASE_MANAGER runs the case-level adoption for it,
        which must still change nothing."""
        dl = _seed_case(embargoed=embargoed, pxa=pxa)
        before = _case_level(dl)
        em = EM.ACTIVE if embargoed else EM.NONE
        assert before == (em, em, pxa, EMBARGO_ID if embargoed else None)
        status_id = f"{seat.participant_id}/statuses/moved"

        result = _send(dl, _status(status_id, rm=rm, vf=vf, d=d), sender=seat)

        _assert_admitted(result)
        assert str(_latest(dl, seat).id_) == status_id
        assert _case_level(dl) == before


# ---------------------------------------------------------------------------
# CM-04-007: CLOSED is terminal before any same-state shortcut
# ---------------------------------------------------------------------------


class TestClosedIsTerminalBeforeSameState:
    @pytest.mark.spec("CM-04-007")
    def test_a_duplicate_close_appends_no_status(self) -> None:
        """A retried ``CLOSED`` from a participant already at ``CLOSED`` is
        the same state, yet it is not taken as a fresh, admissible change:
        no status is appended and nothing is ledgered for it."""
        dl = _seed_case(embargoed=False)
        closed_id = f"{REPORTER.participant_id}/statuses/closed"
        first = _send(dl, _status(closed_id, rm=RM.CLOSED), sender=REPORTER)
        _assert_admitted(first)
        assert _latest(dl, REPORTER).rm.state == RM.CLOSED
        histories = _status_histories(dl)
        ledgered = _ledgered_types(dl)

        retry = _send(
            dl,
            _status(f"{closed_id}-retry", rm=RM.CLOSED),
            sender=REPORTER,
        )

        assert retry.disposition == HandlerDisposition.REFUSED, retry
        assert _status_histories(dl) == histories
        assert _ledgered_types(dl) == ledgered

    @pytest.mark.spec("CM-04-007")
    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="CM-04-007: the participant-status write rule takes"
        " CLOSED -> CLOSED as a same-state confirmation before any terminal"
        " check, so CreateParticipantStatusNode appends a duplicate CLOSED"
        " status. Tracked by #6978.",
    )
    def test_a_duplicate_close_write_appends_no_status(self) -> None:
        """The status writer every local RM move goes through holds the same
        rule: a ``CLOSED`` write for a participant already at ``CLOSED``
        appends nothing.  Its RM check (``participant_transition_violations``
        under ``RMRule.TRANSITION``) passes a same-state write before it asks
        whether the state is terminal, and the writer then records the
        restated ``CLOSED`` as a new status."""
        dl = _seed_case(embargoed=False)
        closed = _status(
            f"{REPORTER.participant_id}/statuses/closed", rm=RM.CLOSED
        )
        participant = dl.read(REPORTER.participant_id)
        assert isinstance(participant, CaseParticipant)
        participant.add_participant_status(closed)
        dl.create(closed)
        dl.save(participant)
        assert _latest(dl, REPORTER).rm.state == RM.CLOSED
        histories = _status_histories(dl)

        run_tree(
            BTBridge(datalayer=dl),
            tree=CreateParticipantStatusNode(
                actor_id=REPORTER_ID,
                rm_state=RM.CLOSED,
                vf_state=None,
                d_state=None,
                pxa_state=None,
            ),
            actor_id=CASE_MANAGER_ID,
            case_id=CASE_ID,
        )

        assert _status_histories(dl) == histories
