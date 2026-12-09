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

"""Whole accept or reject of a received ParticipantStatus (RSH-09, ADR-0107).

An inbound ``Add(ParticipantStatus, target=<participant>/statuses)`` states the
sender's whole status. The CASE_MANAGER records it exactly as received, or
refuses all of it and tells the sender every reason; it never records a status
nobody sent. This replaced the per-dimension partial accept of RSH-05 (#3741).

Per specs/received-status-handling.yaml RSH-09.
"""

import dataclasses
import logging
from collections.abc import Callable, Iterable
from typing import Any, cast

import pytest
from py_trees.behaviour import Behaviour
from py_trees.common import Status

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import authored_at, make, with_times
from test.support.received import (
    MakePayload,
    delivered_body,
    received_event,
)
from test.support.rm_declaration import (
    ACTOR_ID,
    CASE_ID,
    CASE_MANAGER_ID,
    PARTICIPANT_ID,
    STRANGER_ID,
    RMAnomalyProbe,
    RMDeclarationCase,
    assert_anomaly_flagged_and_noted,
    current_status as _current_status,
    received_cases,
    recorded_rm,
    seed_case as _seed_case,
)
from test.support.signing import resigned
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.status.add_participant_status_tree import (
    add_participant_status_tree,
)
from vultron.core.behaviors.status.nodes.participant_status_acceptance import (
    CheckParticipantStatusAcceptableNode,
    participant_status_refusals,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.behaviors.sync.nodes.participant_status_effect import (
    ApplyParticipantStatusFromLedgerNode,
)
from vultron.core.models._helpers.inbound import without_proofs
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import (
    DDimension,
    EmDimension,
    PxaDimension,
    RmDimension,
    VfDimension,
)
from vultron.core.models.events.sync import AddLogEntryReceivedEvent
from vultron.core.models.participant_status import (
    ParticipantStatus,
    ParticipantTrackingId,
)
from vultron.core.states.composite_state_invariants import EntailmentViolation
from vultron.core.states.cs import CS_d, CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.status import (
    AddParticipantStatusToParticipantReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2 import signing
from vultron.wire.as2.factories import (
    add_log_entry_activity,
    add_status_to_participant_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry as WireCaseLedgerEntry,
)
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_status import (
    as_CaseStatus,
    as_ParticipantStatus,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

#: The ``store_for`` fixture: opens the store of a given actor.
StoreFor = Callable[[str], SqliteDataLayer]

# The case, its participants and ``store_for`` are shared with the
# activity-typed RM handler tests, so both paths run against one table of
# cases (RSH-06-006) — see ``test/support/rm_declaration.py``.
ASSERTED_STATUS_ID = f"{PARTICIPANT_ID}/statuses/asserted"

_ZERO_HASH = "0" * 64

_VENDOR = [CVDRole.VENDOR]
_VENDOR_DEPLOYER = [CVDRole.VENDOR, CVDRole.DEPLOYER]


# ---------------------------------------------------------------------------
# Shape-agnostic accessors
#
# ``SqliteDataLayer.read`` returns core models while wire-shaped ledger
# snapshots use the flat ``rmState``/``vfState`` form.  These readers accept
# either and normalize to the enum member name, which both serializations
# carry, so the assertions describe protocol state, not serialization shape.
# ---------------------------------------------------------------------------


def _state_name(value: object) -> str | None:
    if value is None:
        return None
    return getattr(value, "name", None) or str(value)


def _dim_state(obj: object, core_field: str, wire_field: str) -> str | None:
    if isinstance(obj, dict):
        nested = obj.get(core_field)
        if isinstance(nested, dict):
            return _state_name(nested.get("state"))
        return _state_name(nested or obj.get(wire_field))
    nested = getattr(obj, core_field, None)
    if nested is not None and hasattr(nested, "state"):
        return _state_name(nested.state)
    return None


def _rm_of(obj: object) -> str | None:
    return _dim_state(obj, "rm", "rmState")


def _vf_of(obj: object) -> str | None:
    return _dim_state(obj, "vf", "vfState")


def _case_status_of(obj: object) -> object:
    if isinstance(obj, dict):
        return obj.get("case_status") or obj.get("caseStatus")
    return getattr(obj, "case_status", None)


def _pxa_of(obj: object) -> str | None:
    cs = _case_status_of(obj)
    return None if cs is None else _dim_state(cs, "pxa", "pxaState")


def _latest_status(
    dl: SqliteDataLayer, participant_id: str
) -> ParticipantStatus:
    participant = cast(CaseParticipant, dl.read(participant_id))
    assert participant is not None
    assert participant.participant_statuses
    return participant.participant_statuses[-1]


def _status_ids(dl: SqliteDataLayer, participant_id: str) -> list[str]:
    participant = cast(CaseParticipant, dl.read(participant_id))
    assert participant is not None
    return [
        str(getattr(s, "id_", s)) for s in participant.participant_statuses
    ]


def _ledger_entries(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    entries = [
        cast(CaseLedgerEntry, obj)
        for obj in dl.list_objects("CaseLedgerEntry")
        if isinstance(obj, CaseLedgerEntry)
        and cast(CaseLedgerEntry, obj).context == CASE_ID
    ]
    return sorted(entries, key=lambda e: e.log_index)


def _receipt_entries(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    """Return only the participant-status receipt entries, sorted."""
    return [
        e
        for e in _ledger_entries(dl)
        if e.semantic_type == "add_participant_status_to_participant"
    ]


def _case_status_count(dl: SqliteDataLayer) -> int:
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    return len(case.case_statuses)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _asserted_status(
    rm_state: RM,
    vf_state: CS_vf | None,
    pxa_state: CS_pxa | None,
    status_id: str = ASSERTED_STATUS_ID,
    d_state: CS_d | None = None,
) -> as_ParticipantStatus:
    """The inbound status from the sender.

    ``pxa_state=None`` builds a status with **no** ``case_status`` at all — the
    normal shape when the sender has nothing to say about the case.
    """
    case_status = (
        None
        if pxa_state is None
        else make(
            as_CaseStatus,
            id_=f"{status_id}/cs",
            context=CASE_ID,
            em=EmDimension(state=EM.NONE),
            pxa=PxaDimension(state=pxa_state),
        )
    )
    return make(
        as_ParticipantStatus,
        id_=status_id,
        context=CASE_ID,
        rm=RmDimension(state=rm_state),
        vf=(VfDimension(state=vf_state) if vf_state is not None else None),
        d=(DDimension(state=d_state) if d_state is not None else None),
        case_status=case_status,
    )


def _with_d(
    status: as_ParticipantStatus, d_state: CS_d | None
) -> as_ParticipantStatus:
    return status.model_copy(
        update={"d": None if d_state is None else DDimension(state=d_state)}
    )


def _run_tree(
    dl: SqliteDataLayer,
    asserted: as_ParticipantStatus,
    executing_actor_id: str,
    make_payload: MakePayload,
    anomaly: dict | None = None,
    omitted: tuple[str, ...] = (),
) -> BTExecutionResult:
    """Run the full ``add_participant_status_tree`` for *asserted*.

    When *anomaly* is provided, the tree is wrapped in an
    :class:`RMAnomalyProbe` that records the ``BB_RM_ANOMALY`` the run
    published under ``anomaly["anomaly"]``.  *omitted* names keys the
    delivered status leaves out of its wire form, as a sender that never
    states them would (CM-35-004).
    """
    activity = add_status_to_participant_activity(
        status=asserted,
        participant=make(
            as_CaseParticipant,
            id_=PARTICIPANT_ID,
            context=CASE_ID,
            attributed_to=ACTOR_ID,
        ),
        actor=ACTOR_ID,
        to=[executing_actor_id],
        context=make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID,
            name="Issue 2235 Case",
        ),
        at=authored_at(),
    )
    if omitted:

        def _drop(body: dict[str, Any]) -> None:
            for key in omitted:
                del body["object"][key]

        sent = resigned(delivered_body(activity, at=dl), alter=_drop)
        event = make_payload(parse_activity(sent), as_sent=True)
    else:
        event = make_payload(activity, at=dl)
    bridge = BTBridge(
        datalayer=dl,
        trigger_activity=TriggerActivityAdapter(dl),
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(dl),
    )
    tree: Any = add_participant_status_tree(
        request=event,
        case_id=CASE_ID,
        sender_rule=AddParticipantStatusToParticipantReceivedUseCase.sender_entitlement,
    )
    if anomaly is not None:
        tree = RMAnomalyProbe(tree, anomaly)
    result = run_tree(
        bridge, tree=tree, actor_id=executing_actor_id, activity=event
    )
    # The bridge reports no reason of its own; the refusal reason is the one
    # the failing guard left, which the refusal notice carries (CLP-05-001).
    if result.status == Status.FAILURE and not result.feedback_message:
        result = dataclasses.replace(
            result, feedback_message=BTBridge.get_failure_reason(tree)
        )
    return result


def _refused(
    current: ParticipantStatus,
    asserted: ParticipantStatus,
    roles: Iterable[CVDRole] = (),
    *,
    history: Iterable[ParticipantStatus] = (),
) -> list[str]:
    """Return the refused dimension names, in report order.

    *history* is any earlier recorded statuses, oldest first; *current* is
    the latest.
    """
    return [
        r.dimension
        for r in participant_status_refusals(
            [*history, current], asserted, recorded_roles=list(roles)
        )
    ]


# ---------------------------------------------------------------------------
# RSH-09-001: an accepted status is recorded exactly as received
# ---------------------------------------------------------------------------


class TestAcceptedStatusIsRecordedAsSent:
    """An accepted status reaches the participant and the ledger unchanged."""

    @pytest.mark.spec("RSH-09-001")
    @pytest.mark.spec("RSH-09-010")
    def test_the_participant_and_the_ledger_hold_the_received_status(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.Pxa)
        _seed_case(dl, current, asserted)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)
        assert result.status == Status.SUCCESS, result.feedback_message

        latest = _latest_status(dl, PARTICIPANT_ID)
        assert latest.id_ == ASSERTED_STATUS_ID
        assert (_rm_of(latest), _vf_of(latest), _pxa_of(latest)) == (
            RM.ACCEPTED.name,
            CS_vf.VF.name,
            CS_pxa.Pxa.name,
        )

        (entry,) = _receipt_entries(dl)
        snap = entry.payload_snapshot["object"]
        assert isinstance(snap, dict)
        assert snap["rmState"] == RM.ACCEPTED.name
        assert snap["vfState"] == CS_vf.VF.name
        assert snap["caseStatus"]["pxaState"] == CS_pxa.Pxa.name
        assert snap["caseStatus"].get("id") == f"{ASSERTED_STATUS_ID}/cs"
        assert snap.get("type") == "ParticipantStatus"
        # Nothing in the recorded object differs from the status as sent.  It
        # was sent nested in the activity, so it carries no ``@context`` of
        # its own (VM-10-004) but the one its author's own proof needs
        # (SIG-01-005); a stand-alone render of it does.
        sent = As2WireRenderAdapter().render(asserted)
        assert without_proofs(snap) == {
            k: v for k, v in sent.items() if k != "@context"
        }

    @pytest.mark.spec("RSH-09-010")
    def test_an_omitted_dimension_is_recorded_as_omitted(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """The receiver's own values are not filled into what the sender left
        out: the recorded status is the one sent (ADR-0075, CLP-07-013)."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pXa)
        asserted = _asserted_status(RM.DEFERRED, None, None)
        _seed_case(dl, current, asserted)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)
        assert result.status == Status.SUCCESS, result.feedback_message

        latest = _latest_status(dl, PARTICIPANT_ID)
        assert latest.id_ == ASSERTED_STATUS_ID
        assert latest.vf is None, "no vf was sent, so none is recorded"
        assert latest.case_status is None, (
            "no case status was sent, so none is recorded"
        )
        (entry,) = _receipt_entries(dl)
        snap = entry.payload_snapshot["object"]
        assert "vfState" not in snap
        assert "caseStatus" not in snap

    @pytest.mark.spec("RSH-09-010")
    @pytest.mark.spec("CLP-07-011")
    def test_an_omitted_tracking_id_list_is_recorded_as_received(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """A received status with no ``trackingIds`` is stored and ledgered
        exactly as sent, so its sender's proof still verifies (SIG-04-002).

        The CASE_MANAGER fills nothing in: the received-claim carry-over of
        the previous set is #6654's, so until then the
        stored status holds no tracking IDs."""
        current = make(
            as_ParticipantStatus,
            id_=f"{PARTICIPANT_ID}/statuses/current-tracked",
            context=CASE_ID,
            rm=RmDimension(state=RM.ACCEPTED),
            vf=VfDimension(state=CS_vf.Vf),
            tracking_ids=[{"value": "SEC-1234", "tracker": "PSIRT"}],
        )
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.VF, None)
        dl = store_for(CASE_MANAGER_ID)
        _seed_case(dl, current, asserted)

        result = _run_tree(
            dl,
            asserted,
            CASE_MANAGER_ID,
            make_payload,
            omitted=("trackingIds",),
        )
        assert result.status == Status.SUCCESS, result.feedback_message

        latest = _latest_status(dl, PARTICIPANT_ID)
        assert latest.id_ == ASSERTED_STATUS_ID
        assert latest.tracking_ids == []
        (entry,) = _receipt_entries(dl)
        snapshot = entry.payload_snapshot
        assert "trackingIds" not in snapshot["object"]
        assert "proof" in snapshot
        signing.verify(
            snapshot,
            signing.seeded_signing_key(ACTOR_ID).public_key_multibase,
        )

    @pytest.mark.spec("CM-35-005")
    @pytest.mark.spec("RSH-09-010")
    @pytest.mark.parametrize(
        "sent_ids", [[{"value": "48812"}], []], ids=["replaced", "cleared"]
    )
    def test_a_sent_tracking_id_list_is_recorded_as_sent(
        self,
        store_for: StoreFor,
        make_payload: Callable[..., Any],
        sent_ids: list[dict[str, str]],
    ) -> None:
        """A sent list, ``[]`` included, replaces the set: nothing is filled."""
        current = make(
            as_ParticipantStatus,
            id_=f"{PARTICIPANT_ID}/statuses/current-tracked",
            context=CASE_ID,
            rm=RmDimension(state=RM.ACCEPTED),
            vf=VfDimension(state=CS_vf.Vf),
            tracking_ids=[{"value": "SEC-1234", "tracker": "PSIRT"}],
        )
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.VF, None)
        asserted.tracking_ids = [
            ParticipantTrackingId.model_validate(i) for i in sent_ids
        ]
        dl = store_for(CASE_MANAGER_ID)
        _seed_case(dl, current, asserted)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)
        assert result.status == Status.SUCCESS, result.feedback_message

        latest = _latest_status(dl, PARTICIPANT_ID)
        assert latest.id_ == ASSERTED_STATUS_ID
        assert [
            e.model_dump(exclude_none=True) for e in latest.tracking_ids
        ] == sent_ids
        (entry,) = _receipt_entries(dl)
        assert entry.payload_snapshot["object"]["trackingIds"] == sent_ids

    @pytest.mark.spec("RSH-09-001")
    def test_a_status_reaching_closed_records_its_vf_advance(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """A vendor whose fix is ready as it closes has both recorded."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.CLOSED, CS_vf.VF, CS_pxa.pxa)
        _seed_case(dl, current, asserted)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)
        assert result.status == Status.SUCCESS, result.feedback_message

        latest = _latest_status(dl, PARTICIPANT_ID)
        assert (_rm_of(latest), _vf_of(latest)) == (
            RM.CLOSED.name,
            CS_vf.VF.name,
        )


def _reseat_sender(dl: SqliteDataLayer, roles: list[CVDRole]) -> None:
    """Re-seat the seeded sender as a participant holding *roles* only."""
    sender = dl.read(PARTICIPANT_ID)
    assert isinstance(sender, CaseParticipant)
    dl.save(sender.model_copy(update={"case_roles": roles}))
    case = dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    case.case_participants = [
        (
            p.model_copy(update={"case_roles": roles})
            if isinstance(p, CaseParticipant) and p.id_ == PARTICIPANT_ID
            else p
        )
        for p in case.case_participants
    ]
    dl.save(case)


def _make_sender_observer(dl: SqliteDataLayer) -> None:
    """Re-seat the seeded sender as a participant holding OBSERVER only."""
    _reseat_sender(dl, [CVDRole.OBSERVER])


class TestPxaReportFromAnyRole:
    """The received tree accepts a P/X/A report from an Observer (RSH-09-009)."""

    @pytest.mark.spec("RSH-09-009")
    def test_an_observers_pxa_report_is_recorded(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, None, CS_pxa.Pxa)
        _seed_case(dl, current, asserted)
        _make_sender_observer(dl)

        _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)

        assert ASSERTED_STATUS_ID in _status_ids(dl, PARTICIPANT_ID)
        assert _pxa_of(_latest_status(dl, PARTICIPANT_ID)) == CS_pxa.Pxa.name

    @pytest.mark.spec("RSH-09-009", "RSH-09-003")
    def test_the_same_observer_is_refused_a_fix_readiness_claim(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """Control: the sender really is judged as an Observer."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.Pxa)
        _seed_case(dl, current, asserted)
        _make_sender_observer(dl)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)

        assert result.status == Status.FAILURE
        assert "the sender does not hold the VENDOR role" in (
            result.feedback_message
        )
        assert ASSERTED_STATUS_ID not in _status_ids(dl, PARTICIPANT_ID)


class TestRoleUnionAtTheCaseManager:
    """The CASE_MANAGER judges a sender by the union of its roles (CM-26-001).

    An Observer may assert no VF or D value (CM-25-005).  That MUST NOT gives
    way when the same participant also holds the VENDOR or DEPLOYER role,
    whose transitions it then asserts.  Each test runs the received tree on
    the sender's status, once with the Observer's role alone and once with
    the co-role beside it.
    """

    @pytest.mark.spec("CM-26-001")
    @pytest.mark.parametrize(
        ("roles", "admitted"),
        [
            ([CVDRole.OBSERVER], False),
            ([CVDRole.OBSERVER, CVDRole.VENDOR], True),
        ],
        ids=["observer", "observer-vendor"],
    )
    def test_a_vendor_co_role_admits_an_observers_fix_readiness(
        self,
        store_for: StoreFor,
        make_payload: Callable[..., Any],
        roles: list[CVDRole],
        admitted: bool,
    ) -> None:
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.pxa)
        _seed_case(dl, current, asserted)
        _reseat_sender(dl, roles)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)

        assert (result.status == Status.SUCCESS) is admitted, (
            result.feedback_message
        )
        assert (ASSERTED_STATUS_ID in _status_ids(dl, PARTICIPANT_ID)) is (
            admitted
        )
        expected_vf = CS_vf.VF if admitted else CS_vf.Vf
        assert _vf_of(_latest_status(dl, PARTICIPANT_ID)) == expected_vf.name

    @pytest.mark.spec("CM-26-001")
    @pytest.mark.parametrize(
        ("roles", "admitted"),
        [
            ([CVDRole.OBSERVER], False),
            ([CVDRole.OBSERVER, CVDRole.DEPLOYER], True),
        ],
        ids=["observer", "observer-deployer"],
    )
    def test_a_deployer_co_role_admits_an_observers_deployment(
        self,
        store_for: StoreFor,
        make_payload: Callable[..., Any],
        roles: list[CVDRole],
        admitted: bool,
    ) -> None:
        """The note's example: an Observer that is also a Deployer emits D."""
        dl = store_for(CASE_MANAGER_ID)
        current = _with_d(
            _current_status(RM.ACCEPTED, None, CS_pxa.pxa), CS_d.d
        )
        asserted = _asserted_status(
            RM.ACCEPTED, None, CS_pxa.pxa, d_state=CS_d.D
        )
        _seed_case(dl, current, asserted)
        _reseat_sender(dl, roles)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)

        assert (result.status == Status.SUCCESS) is admitted, (
            result.feedback_message
        )
        assert (ASSERTED_STATUS_ID in _status_ids(dl, PARTICIPANT_ID)) is (
            admitted
        )
        latest = _latest_status(dl, PARTICIPANT_ID)
        assert _dim_state(latest, "d", "dState") == (
            CS_d.D.name if admitted else CS_d.d.name
        )


# ---------------------------------------------------------------------------
# RSH-09-002: a refused status is refused whole
# ---------------------------------------------------------------------------


class TestRefusedStatusIsRefusedWhole:
    """One refused dimension refuses the update; nothing of it is kept."""

    @pytest.mark.spec("RSH-09-002")
    def test_a_regressive_rm_refuses_the_forward_vf_and_pxa_with_it(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """No part of the update is appended, committed or adopted.  The one
        entry is the CASE_MANAGER's own RSH-06-004 note on the regression
        (CLP-10-022)."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.VALID, CS_vf.VF, CS_pxa.Pxa)
        _seed_case(dl, current, asserted)
        statuses_before = _case_status_count(dl)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)

        assert result.status == Status.FAILURE
        assert ASSERTED_STATUS_ID not in _status_ids(dl, PARTICIPANT_ID)
        latest = _latest_status(dl, PARTICIPANT_ID)
        assert (_rm_of(latest), _vf_of(latest), _pxa_of(latest)) == (
            RM.ACCEPTED.name,
            CS_vf.Vf.name,
            CS_pxa.pxa.name,
        )
        assert _receipt_entries(dl) == []
        assert [e.semantic_type for e in _ledger_entries(dl)] == [
            "add_note_to_case"
        ]
        assert _case_status_count(dl) == statuses_before, (
            "a refused status adopts nothing into the case"
        )

    @pytest.mark.spec("RSH-09-011")
    def test_the_refusal_names_every_refused_dimension_and_why(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.Pxa)
        asserted = _asserted_status(RM.VALID, CS_vf.Vf, CS_pxa.pxa)
        _seed_case(dl, current, asserted)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)

        assert result.status == Status.FAILURE
        reason = result.feedback_message
        for fragment in (
            "rm: ACCEPTED → VALID moves RM backwards",
            "vf: VF → Vf is not a forward move",
            "pxa: Pxa → pxa is not a forward move",
        ):
            assert fragment in reason, reason

    @pytest.mark.spec("SL-03-003", "SL-03-004")
    def test_the_refusal_is_one_debug_fact_from_the_check(
        self,
        store_for: StoreFor,
        make_payload: Callable[..., Any],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The acceptance check logs the refused dimensions as a DEBUG fact;
        the received runner logs the refusal (#6477)."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.Pxa)
        asserted = _asserted_status(RM.VALID, CS_vf.Vf, CS_pxa.pxa)
        _seed_case(dl, current, asserted)

        with caplog.at_level(logging.DEBUG):
            result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)

        assert result.status == Status.FAILURE
        lines = [
            r
            for r in caplog.records
            if r.name.endswith(".CheckParticipantStatusAcceptableNode")
            and "refused for participant" in r.getMessage()
        ]
        assert [r.levelno for r in lines] == [logging.DEBUG]
        assert "rm: ACCEPTED → VALID moves RM backwards" in (
            lines[0].getMessage()
        )

    @pytest.mark.spec("RSH-09-002", "CM-23-018")
    def test_a_closed_participants_later_update_is_refused(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.CLOSED, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.CLOSED, CS_vf.VF, CS_pxa.pxa)
        _seed_case(dl, current, asserted)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)

        assert result.status == Status.FAILURE
        assert ASSERTED_STATUS_ID not in _status_ids(dl, PARTICIPANT_ID)
        assert _vf_of(_latest_status(dl, PARTICIPANT_ID)) == CS_vf.Vf.name
        assert _ledger_entries(dl) == []

    @pytest.mark.spec("RSH-09-004", "CSB-18-001")
    def test_an_impossible_status_is_never_committed(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """#2906 end-to-end: a ready fix before the report is accepted never
        reaches the hash-chained ledger, so no replica is asked to apply a
        state it would refuse (RSH-09-006)."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.VALID, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.VALID, CS_vf.VF, CS_pxa.Pxa)
        _seed_case(dl, current, asserted)

        result = _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload)

        assert result.status == Status.FAILURE
        assert "vf:" in result.feedback_message
        assert _receipt_entries(dl) == []
        assert ASSERTED_STATUS_ID not in _status_ids(dl, PARTICIPANT_ID)


# ---------------------------------------------------------------------------
# CheckParticipantStatusAcceptableNode: when there is nothing to judge
# ---------------------------------------------------------------------------


class TestNothingToJudge:
    """The guard passes when it has nothing to judge the status against;
    the append subtree reports a missing participant or status itself."""

    @staticmethod
    def _node(
        fallback: ParticipantStatus | None = None,
    ) -> CheckParticipantStatusAcceptableNode:
        return CheckParticipantStatusAcceptableNode(
            participant_id=PARTICIPANT_ID,
            status_id=ASSERTED_STATUS_ID,
            status_obj_fallback=fallback,
        )

    @staticmethod
    def _tick(dl: SqliteDataLayer, node: Behaviour) -> Status:
        bridge = BTBridge(datalayer=dl)
        return run_tree(bridge, tree=node, actor_id=CASE_MANAGER_ID).status

    @pytest.mark.spec("RSH-09-001")
    def test_an_unknown_participant_passes(self, store_for: StoreFor) -> None:
        dl = store_for(CASE_MANAGER_ID)
        assert self._tick(dl, self._node()) == Status.SUCCESS

    @pytest.mark.spec("RSH-09-001")
    def test_a_redelivered_status_passes(self, store_for: StoreFor) -> None:
        """Idempotent re-delivery: the status is already on the participant."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, None, CS_pxa.pxa)
        _seed_case(dl, current, None)
        node = CheckParticipantStatusAcceptableNode(
            participant_id=PARTICIPANT_ID, status_id=current.id_
        )
        assert self._tick(dl, node) == Status.SUCCESS

    @pytest.mark.spec("RSH-09-001")
    def test_an_unresolvable_assertion_passes(
        self, store_for: StoreFor
    ) -> None:
        dl = store_for(CASE_MANAGER_ID)
        _seed_case(dl, _current_status(RM.ACCEPTED, None, CS_pxa.pxa), None)
        assert self._tick(dl, self._node()) == Status.SUCCESS

    @pytest.mark.spec("RSH-09-003")
    def test_the_inline_status_is_judged_when_not_stored(
        self, store_for: StoreFor
    ) -> None:
        """The fallback object is what the activity carried inline."""
        dl = store_for(CASE_MANAGER_ID)
        _seed_case(dl, _current_status(RM.ACCEPTED, None, CS_pxa.pxa), None)
        regressing = _asserted_status(RM.VALID, None, None)
        node = self._node(fallback=regressing)
        assert self._tick(dl, node) == Status.FAILURE
        assert "rm: ACCEPTED → VALID" in node.feedback_message


# ---------------------------------------------------------------------------
# RSH-09-003: the per-dimension acceptance rules
# ---------------------------------------------------------------------------


class TestAcceptanceRules:
    """Each rule refuses the whole status; an omission is not a claim."""

    @pytest.mark.spec("RSH-09-003")
    def test_a_forward_status_is_accepted(self) -> None:
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.PXa)
        assert _refused(current, asserted, _VENDOR) == []

    @pytest.mark.spec("RSH-09-003", "RSH-06-001")
    def test_a_non_adjacent_forward_rm_move_is_accepted(self) -> None:
        current = _current_status(RM.RECEIVED, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, None, None)
        assert _refused(current, asserted) == []

    @pytest.mark.spec("RSH-09-003", "RSH-06-002")
    def test_a_backward_rm_move_is_refused(self) -> None:
        current = _current_status(RM.ACCEPTED, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.VALID, None, None)
        assert _refused(current, asserted) == ["rm"]

    @pytest.mark.spec("RSH-09-003")
    def test_any_status_from_a_closed_participant_is_refused(self) -> None:
        """``CLOSED`` is terminal, a restated ``CLOSED`` included."""
        current = _current_status(RM.CLOSED, CS_vf.VF, CS_pxa.pxa)
        asserted = _asserted_status(RM.CLOSED, CS_vf.VF, CS_pxa.pxa)
        assert _refused(current, asserted, _VENDOR) == ["rm"]

    @pytest.mark.spec("RSH-09-003")
    def test_a_vf_value_needs_the_vendor_role(self) -> None:
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.pxa)
        assert _refused(current, asserted, [CVDRole.COORDINATOR]) == ["vf"]
        assert _refused(current, asserted, _VENDOR) == []

    @pytest.mark.spec("RSH-09-003")
    @pytest.mark.spec("CM-26-001")
    def test_a_d_value_needs_the_deployer_role(self) -> None:
        current = _with_d(
            _current_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.pxa), CS_d.d
        )
        asserted = _asserted_status(
            RM.ACCEPTED, CS_vf.VF, CS_pxa.pxa, d_state=CS_d.D
        )
        assert _refused(current, asserted, _VENDOR) == ["d"]
        assert _refused(current, asserted, _VENDOR_DEPLOYER) == []

    @pytest.mark.spec("RSH-09-003")
    def test_a_vf_regression_is_refused(self) -> None:
        current = _current_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        assert _refused(current, asserted, _VENDOR) == ["vf"]

    @pytest.mark.spec("RSH-09-003")
    def test_a_d_regression_is_refused(self) -> None:
        current = _with_d(
            _current_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.pxa), CS_d.D
        )
        asserted = _asserted_status(
            RM.ACCEPTED, CS_vf.VF, CS_pxa.pxa, d_state=CS_d.d
        )
        assert _refused(current, asserted, _VENDOR_DEPLOYER) == ["d"]

    @pytest.mark.spec("RSH-09-003")
    def test_a_pxa_regression_is_refused(self) -> None:
        current = _current_status(RM.ACCEPTED, None, CS_pxa.Pxa)
        asserted = _asserted_status(RM.ACCEPTED, None, CS_pxa.pxa)
        assert _refused(current, asserted) == ["pxa"]

    @pytest.mark.spec("RSH-09-009")
    @pytest.mark.parametrize(
        "roles",
        [[CVDRole.OBSERVER], [CVDRole.COORDINATOR], []],
        ids=["observer", "coordinator", "no-role"],
    )
    @pytest.mark.parametrize(
        "asserted_pxa",
        [CS_pxa.Pxa, CS_pxa.pXa, CS_pxa.pxA],
        ids=["public", "exploit", "attacks"],
    )
    def test_a_pxa_report_needs_no_role(
        self, roles: list[CVDRole], asserted_pxa: CS_pxa
    ) -> None:
        """P, X and A are world state: no role is needed to report them."""
        current = _current_status(RM.ACCEPTED, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, None, asserted_pxa)
        assert _refused(current, asserted, roles) == []

    @pytest.mark.spec("RSH-09-003")
    def test_a_multi_step_pxa_advance_is_accepted(self) -> None:
        current = _current_status(RM.ACCEPTED, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, None, CS_pxa.PXA)
        assert _refused(current, asserted) == []

    @pytest.mark.spec("RSH-09-003")
    def test_an_omitted_dimension_is_not_refused(self) -> None:
        """A sender that says nothing about vf, d or the case makes no claim
        to refuse, whatever the receiver holds for them."""
        current = _with_d(
            _current_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.PXa), CS_d.D
        )
        asserted = _asserted_status(RM.ACCEPTED, None, None)
        assert _refused(current, asserted, _VENDOR_DEPLOYER) == []

    @pytest.mark.spec("RSH-09-003")
    def test_an_omission_does_not_reset_the_baseline(self) -> None:
        """``VF`` recorded, then a status without ``vf``: a later ``vf`` is
        still a backward move from the last recorded ``VF``, and a P/X/A
        regression likewise reaches past a status that omitted it."""
        earlier = _current_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.Pxa)
        latest = _asserted_status(
            RM.ACCEPTED, None, None, status_id=f"{ASSERTED_STATUS_ID}-0"
        )
        assert latest.vf is None
        assert latest.case_status is None
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        assert _refused(latest, asserted, _VENDOR, history=[earlier]) == [
            "vf",
            "pxa",
        ]

    @pytest.mark.spec("RSH-09-003")
    def test_an_omitted_deployment_does_not_reset_the_baseline(self) -> None:
        """``D`` recorded, then a status without ``d``: a later ``d`` is still
        a backward move from the last recorded ``D``."""
        earlier = _asserted_status(
            RM.ACCEPTED,
            CS_vf.VF,
            CS_pxa.pxa,
            status_id=f"{ASSERTED_STATUS_ID}-earlier",
            d_state=CS_d.D,
        )
        latest = _asserted_status(
            RM.ACCEPTED,
            CS_vf.VF,
            CS_pxa.pxa,
            status_id=f"{ASSERTED_STATUS_ID}-0",
        )
        assert latest.d is None
        asserted = _asserted_status(
            RM.ACCEPTED, CS_vf.VF, CS_pxa.pxa, d_state=CS_d.d
        )
        assert _refused(
            latest, asserted, _VENDOR_DEPLOYER, history=[earlier]
        ) == ["d"]

    @pytest.mark.spec("RSH-09-003", "RSH-06-002")
    def test_a_status_without_rm_states_start_and_is_refused(self) -> None:
        """Every status carries an RM state: one that leaves ``rmState`` out
        states ``START``, so after acceptance it is a backward move.  Filling
        in the recorded RM instead would record a status nobody sent, and a
        replica copying it would read ``START`` (RSH-09-001)."""
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        asserted = ParticipantStatus.model_validate(
            with_times(
                ParticipantStatus,
                {
                    "id": ASSERTED_STATUS_ID,
                    "context": CASE_ID,
                    "vfState": "VF",
                },
            )
        )
        assert asserted.rm.state is RM.START
        # The ready fix is refused too: it entails an accepted report, and
        # the status as received states START (RSH-09-004).
        assert _refused(current, asserted, _VENDOR) == ["rm", "vf"]

    @pytest.mark.spec("RSH-09-003")
    def test_a_first_observation_has_nothing_to_regress_from(self) -> None:
        current = _current_status(RM.ACCEPTED, None, CS_pxa.pxa)
        asserted = _asserted_status(
            RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa, d_state=CS_d.d
        )
        assert _refused(current, asserted, _VENDOR_DEPLOYER) == []

    @pytest.mark.spec("RSH-09-011", "RSH-09-003")
    def test_every_failing_rule_is_reported(self) -> None:
        current = _current_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.Pxa)
        asserted = _asserted_status(RM.VALID, CS_vf.Vf, CS_pxa.pxa)
        assert _refused(current, asserted, _VENDOR) == ["rm", "vf", "pxa"]


# ---------------------------------------------------------------------------
# RSH-09-004: cross-machine entailments on the status as received
# ---------------------------------------------------------------------------


class TestCrossMachineEntailments:
    """An impossible combination refuses the status, whichever side moved."""

    @pytest.mark.spec("RSH-09-004", "CSB-18-001")
    def test_a_ready_fix_before_acceptance_is_refused(self) -> None:
        """Multi-step advances are legal (CSB-16-001), but a fix cannot be
        ready for a report the vendor has not accepted."""
        current = _current_status(RM.VALID, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.VALID, CS_vf.VF, CS_pxa.pxa)
        assert _refused(current, asserted, _VENDOR) == ["vf"]

    @pytest.mark.spec("RSH-09-004")
    def test_a_ready_fix_after_acceptance_is_accepted(self) -> None:
        current = _current_status(RM.ACCEPTED, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, CS_vf.VF, CS_pxa.pxa)
        assert _refused(current, asserted, _VENDOR) == []

    @pytest.mark.spec("RSH-09-004", "CSB-18-001")
    def test_a_deployed_fix_before_acceptance_is_refused(self) -> None:
        current = _with_d(_current_status(RM.VALID, None, CS_pxa.pxa), CS_d.d)
        asserted = _asserted_status(RM.VALID, None, CS_pxa.pxa, d_state=CS_d.D)
        assert _refused(current, asserted, [CVDRole.DEPLOYER]) == ["d"]

    @pytest.mark.spec("RSH-09-004", "CSB-17-001")
    def test_a_deployed_fix_that_is_not_ready_is_refused(self) -> None:
        """Refused whether ``d`` moved or ``vf`` did: the status as received
        is impossible either way."""
        for current_d, asserted_d in ((CS_d.d, CS_d.D), (CS_d.D, CS_d.D)):
            current = _with_d(
                _current_status(RM.ACCEPTED, None, CS_pxa.pxa), current_d
            )
            asserted = _asserted_status(
                RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa, d_state=asserted_d
            )
            assert _refused(current, asserted, _VENDOR_DEPLOYER) == ["d"]

    @pytest.mark.spec("RSH-09-004", "CSB-18-001")
    def test_a_batched_advance_through_acceptance_is_accepted(self) -> None:
        """A peer advances ``VALID → ACCEPTED → DEFERRED`` and reports fix
        readiness in one message; ``DEFERRED`` is post-acceptance reachable,
        so the update is accepted (sound, not complete)."""
        current = _current_status(RM.VALID, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(RM.DEFERRED, CS_vf.VF, CS_pxa.pxa)
        assert _refused(current, asserted, _VENDOR) == []

    @pytest.mark.spec("RSH-09-004")
    def test_an_absent_dimension_is_unconstrained(self) -> None:
        """No entailment applies through a dimension the sender omitted."""
        current = _with_d(
            _current_status(RM.DEFERRED, None, CS_pxa.pxa), CS_d.D
        )
        asserted = _asserted_status(RM.DEFERRED, CS_vf.vf, CS_pxa.pxa)
        assert _refused(current, asserted, _VENDOR_DEPLOYER) == []

    @pytest.mark.spec("RSH-09-012")
    def test_the_emit_and_receive_paths_evaluate_one_entailment_set(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Both paths ask the one evaluator about the same state.

        The emit path (``participant_transition_violations``) and the receive
        path (``participant_status_refusals``) each call
        ``composite_state_violations`` with the status's RM, VF and D, and
        each refuses the impossible state it reports.
        """
        from vultron.core.behaviors.status.nodes import (
            participant_status_acceptance as receive_path,
        )
        from vultron.core.states import (
            composite_state_invariants,
            participant_transitions as emit_path,
        )

        real = composite_state_invariants.composite_state_violations
        asked: dict[str, list[tuple[Any, ...]]] = {"emit": [], "receive": []}

        def spy(path: str) -> Callable[..., list[EntailmentViolation]]:
            def _spy(*args: Any) -> list[EntailmentViolation]:
                asked[path].append(args)
                return real(*args)

            return _spy

        monkeypatch.setattr(
            emit_path, "composite_state_violations", spy("emit")
        )
        monkeypatch.setattr(
            receive_path, "composite_state_violations", spy("receive")
        )

        current = _current_status(RM.VALID, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.VALID, CS_vf.VF, CS_pxa.pxa)
        assert _refused(current, asserted, _VENDOR) == ["vf"]
        emitted = emit_path.participant_transition_violations(
            current_rm=RM.VALID,
            current_vf=None,
            current_d=None,
            current_pxa=CS_pxa.pxa,
            requested_vf=CS_vf.VF,
            actor_roles=_VENDOR,
        )
        assert emitted, "the emit path refuses the state the receive path does"

        assert (
            asked["emit"] == asked["receive"] == [(RM.VALID, CS_vf.VF, None)]
        )


# ---------------------------------------------------------------------------
# RSH-06: RM anomaly detection (BB_RM_ANOMALY)
# ---------------------------------------------------------------------------


class TestRMGapAnomalyFlag:
    """CheckParticipantStatusAcceptableNode publishes BB_RM_ANOMALY (RSH-06)."""

    @pytest.mark.spec("RSH-06-001")
    def test_nonadjacent_forward_jump_sets_gap_anomaly(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """RECEIVED → ACCEPTED (non-adjacent) sets BB_RM_ANOMALY='gap' (RSH-06-001)."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.RECEIVED, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.ACCEPTED, None, None)
        _seed_case(dl, current, asserted)

        seen: dict = {}
        result = _run_tree(
            dl, asserted, CASE_MANAGER_ID, make_payload, anomaly=seen
        )

        assert result.status == Status.SUCCESS
        anomaly = seen["anomaly"]
        assert anomaly is not None, (
            "BB_RM_ANOMALY not set for non-adjacent RM gap"
        )
        assert anomaly["anomaly_type"] == "gap"
        assert anomaly["from_rm"] == RM.RECEIVED
        assert anomaly["to_rm"] == RM.ACCEPTED

    def test_adjacent_forward_transition_no_anomaly(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """RECEIVED → VALID (adjacent) sets no BB_RM_ANOMALY (happy path)."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.RECEIVED, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.VALID, None, None)
        _seed_case(dl, current, asserted)

        seen: dict = {}
        _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload, anomaly=seen)

        anomaly = seen["anomaly"]
        assert anomaly is None, (
            f"Expected no anomaly for adjacent transition, got {anomaly}"
        )

    @pytest.mark.spec("RSH-06-002")
    def test_backward_regression_refused_sets_regression_anomaly(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """ACCEPTED → RECEIVED (backward) sets BB_RM_ANOMALY='regression' (RSH-06-002)."""
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(RM.ACCEPTED, None, CS_pxa.pxa)
        asserted = _asserted_status(RM.RECEIVED, None, None)
        _seed_case(dl, current, asserted)

        seen: dict = {}
        _run_tree(dl, asserted, CASE_MANAGER_ID, make_payload, anomaly=seen)

        anomaly = seen["anomaly"]
        assert anomaly is not None, (
            "BB_RM_ANOMALY not set for backward regression"
        )
        assert anomaly["anomaly_type"] == "regression"
        assert anomaly["from_rm"] == RM.ACCEPTED
        assert anomaly["to_rm"] == RM.RECEIVED


class TestSharedRMAcceptanceRule:
    """The ``Add(ParticipantStatus)`` half of the shared RM table (RSH-06-006).

    ``test/core/behaviors/report/test_rm_declaration_adjudication.py`` runs the
    activity-typed handlers against the same rows; both must record the same
    RM state and flag the same anomaly.
    """

    @pytest.mark.spec("RSH-06-001")
    @pytest.mark.spec("RSH-06-002")
    @pytest.mark.spec("RSH-06-003")
    @pytest.mark.spec("RSH-06-004")
    @pytest.mark.spec("RSH-06-006")
    @pytest.mark.parametrize("case", received_cases())
    def test_status_path_applies_the_shared_rule(
        self,
        case: RMDeclarationCase,
        store_for: StoreFor,
        make_payload: Callable[..., Any],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        dl = store_for(CASE_MANAGER_ID)
        current = _current_status(case.current, CS_vf.Vf, CS_pxa.pxa)
        asserted = _asserted_status(case.declared, CS_vf.Vf, None)
        _seed_case(dl, current, asserted)

        seen: dict = {}
        with caplog.at_level(logging.WARNING):
            _run_tree(
                dl, asserted, CASE_MANAGER_ID, make_payload, anomaly=seen
            )

        assert recorded_rm(dl) == case.expected_rm
        assert (seen["anomaly"] or {}).get("anomaly_type") == case.anomaly
        # The anomaly is logged at WARNING (RSH-06-003), and the note follows
        # an accepted gap from the effect stage and a refused regression from
        # the refusal-effects stage (RSH-06-004, CLP-10-022).
        assert_anomaly_flagged_and_noted(case, dl, caplog.records)


# ---------------------------------------------------------------------------
# Ledger-apply path (replica side)
# ---------------------------------------------------------------------------


def _status_snapshot_entry(rm_state: str, vf_state: str) -> CaseLedgerEntry:
    """A canonical ``add_participant_status_to_participant`` entry."""
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="https://example.org/activities/add-status-2235",
            semantic_type="add_participant_status_to_participant",
            payload_snapshot={
                "id": "https://example.org/activities/add-status-2235",
                "object": {
                    "id": ASSERTED_STATUS_ID,
                    "type": "ParticipantStatus",
                    "published": "2026-01-01T00:00:00+00:00",
                    "context": CASE_ID,
                    "rmState": rm_state,
                    "vfState": vf_state,
                },
                # The participant's status history (ADR-0204).
                "target": f"{PARTICIPANT_ID}/statuses",
                "context": CASE_ID,
            },
            prev_log_hash=_ZERO_HASH,
            received_at=ACT_AT,
        )
    )


def _announce_event(
    entry: CaseLedgerEntry,
) -> AddLogEntryReceivedEvent:
    wire_entry = WireCaseLedgerEntry.model_validate(
        with_times(WireCaseLedgerEntry, entry.model_dump(mode="json"))
    )
    activity = add_log_entry_activity(
        entry=wire_entry, actor=CASE_MANAGER_ID, at=authored_at()
    )
    return cast(AddLogEntryReceivedEvent, received_event(activity))


class TestLedgerApplyCopiesTheStatus:
    """A replicated entry's status is copied as carried (CM-23-016, ADR-0124)."""

    @staticmethod
    def _apply(
        dl: SqliteDataLayer,
        actor_id: str = ACTOR_ID,
        entry: CaseLedgerEntry | None = None,
    ) -> Status:
        if entry is None:
            entry = _status_snapshot_entry(rm_state="VALID", vf_state="Vf")
        bridge = BTBridge(
            datalayer=dl,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
        return run_tree(
            bridge,
            tree=ApplyParticipantStatusFromLedgerNode(
                name="ApplyParticipantStatusFromLedger"
            ),
            actor_id=actor_id,
            activity=_announce_event(entry),
        ).status

    @pytest.mark.spec("CM-23-016")
    def test_the_replicas_own_rm_is_never_carried_over_the_entrys(
        self, store_for: StoreFor
    ) -> None:
        """Replica at ACCEPTED + VF; the entry records VALID + Vf.

        The replica writes what the entry carries.  Carrying its own RM
        forward would give it a status no entry records, so two replicas at
        the same ledger position could disagree.
        """
        dl = store_for(ACTOR_ID)
        _seed_case(
            dl, _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa), None
        )

        assert self._apply(dl) == Status.SUCCESS

        latest = _latest_status(dl, PARTICIPANT_ID)
        assert latest.id_ == ASSERTED_STATUS_ID
        assert _rm_of(latest) == RM.VALID.name
        assert _vf_of(latest) == CS_vf.Vf.name

    @pytest.mark.spec("CM-23-016")
    @pytest.mark.spec("CM-23-044")
    def test_two_fresh_replicas_write_identical_records(
        self, store_for: StoreFor
    ) -> None:
        """One entry applied to two replicas: the same record, ids and times.

        A minted id or a clock read in the apply would make them differ.
        """
        current = _current_status(RM.RECEIVED, CS_vf.Vf, CS_pxa.pxa)
        replicas = [store_for(ACTOR_ID), store_for(STRANGER_ID)]
        for dl in replicas:
            _seed_case(dl, current.model_copy(deep=True), None)

        for dl, owner in zip(replicas, (ACTOR_ID, STRANGER_ID), strict=True):
            assert self._apply(dl, owner) == Status.SUCCESS

        # The seed gives each record its own birth status; what the entry
        # wrote is the status appended last.
        first, second = (
            _latest_status(dl, PARTICIPANT_ID).model_dump(mode="json")
            for dl in replicas
        )
        assert first == second
        assert first["id_"] == ASSERTED_STATUS_ID

    @pytest.mark.spec("CM-35-006")
    def test_an_admitted_statuss_tracking_ids_reach_another_replica(
        self, store_for: StoreFor, make_payload: Callable[..., Any]
    ) -> None:
        """The CASE_MANAGER admits a status with tracking IDs; the entry it
        commits carries them, and another participant's replica stores them."""
        tracking_ids = [{"value": "SEC-1234", "tracker": "PSIRT"}]
        current = _current_status(RM.ACCEPTED, CS_vf.Vf, CS_pxa.pxa)
        asserted = make(
            as_ParticipantStatus,
            id_=ASSERTED_STATUS_ID,
            context=CASE_ID,
            rm=RmDimension(state=RM.ACCEPTED),
            tracking_ids=tracking_ids,
        )
        manager_dl = store_for(CASE_MANAGER_ID)
        _seed_case(manager_dl, current, asserted)
        result = _run_tree(manager_dl, asserted, CASE_MANAGER_ID, make_payload)
        assert result.status == Status.SUCCESS, result.feedback_message
        (entry,) = _receipt_entries(manager_dl)

        replica_dl = store_for(STRANGER_ID)
        _seed_case(replica_dl, current.model_copy(deep=True), None)
        assert self._apply(replica_dl, STRANGER_ID, entry) == Status.SUCCESS

        latest = _latest_status(replica_dl, PARTICIPANT_ID)
        assert latest.id_ == ASSERTED_STATUS_ID
        wire = latest.model_dump(by_alias=True, exclude_none=True, mode="json")
        assert wire["trackingIds"] == tracking_ids

    @pytest.mark.spec("CM-23-044")
    def test_a_replica_fills_no_tracking_ids_the_entry_omits(
        self, store_for: StoreFor
    ) -> None:
        """A replica copies the status an entry carries and derives nothing,
        so an entry without the key records an empty set, not the replica's
        own previous set (CM-23-016)."""
        dl = store_for(ACTOR_ID)
        current = make(
            as_ParticipantStatus,
            id_=f"{PARTICIPANT_ID}/statuses/current-tracked",
            context=CASE_ID,
            rm=RmDimension(state=RM.RECEIVED),
            vf=VfDimension(state=CS_vf.Vf),
            tracking_ids=[{"value": "SEC-1234"}],
        )
        _seed_case(dl, current, None)

        assert self._apply(dl) == Status.SUCCESS

        latest = _latest_status(dl, PARTICIPANT_ID)
        assert latest.id_ == ASSERTED_STATUS_ID
        assert latest.tracking_ids == []

    @pytest.mark.spec("CM-23-016")
    def test_a_status_already_stored_locally_is_appended_as_carried(
        self, store_for: StoreFor
    ) -> None:
        """A status object stored but not yet on the participant is attached.

        An out-of-order ``Announce`` of the object itself, or a replayed
        entry, can leave the object stored without the participant holding
        it; the entry still attaches the status it carries.
        """
        dl = store_for(ACTOR_ID)
        _seed_case(
            dl, _current_status(RM.RECEIVED, CS_vf.Vf, CS_pxa.pxa), None
        )
        dl.create(_asserted_status(RM.VALID, CS_vf.Vf, CS_pxa.pxa))
        assert ASSERTED_STATUS_ID not in _status_ids(dl, PARTICIPANT_ID)

        assert self._apply(dl) == Status.SUCCESS

        assert _status_ids(dl, PARTICIPANT_ID)[-1] == ASSERTED_STATUS_ID
        latest = _latest_status(dl, PARTICIPANT_ID)
        assert _rm_of(latest) == RM.VALID.name


class TestCompositeStateViolationsSharedHelper:
    """The emit, receive, and replica-apply paths share one entailment evaluator (#2906).

    ``composite_state_violations()`` is the single place the RM↔VF, RM↔D and
    VF↔D rules are composed, so the three protocol paths cannot drift apart.
    """

    @staticmethod
    def _violations(
        rm: RM, vf: CS_vf | None, d: CS_d | None
    ) -> list[EntailmentViolation]:
        from vultron.core.states.composite_state_invariants import (
            composite_state_violations,
        )

        return composite_state_violations(rm, vf, d)

    def test_no_violations_for_a_consistent_state(self) -> None:

        assert self._violations(RM.ACCEPTED, CS_vf.VF, CS_d.D) == []

    def test_names_the_vf_dimension_for_an_rm_vf_violation(self) -> None:
        violations = self._violations(RM.VALID, CS_vf.VF, None)

        assert [v.dimension for v in violations] == ["vf"]
        assert "RM" in violations[0].message

    def test_names_the_d_dimension_for_an_rm_d_violation(self) -> None:

        violations = self._violations(RM.VALID, None, CS_d.D)

        assert [v.dimension for v in violations] == ["d"]

    def test_names_the_d_dimension_for_a_vf_d_violation(self) -> None:
        """VF↔D disqualifies D: deployment cannot precede readiness."""

        violations = self._violations(RM.ACCEPTED, CS_vf.Vf, CS_d.D)

        assert [v.dimension for v in violations] == ["d"]

    def test_absent_dimensions_are_unconstrained(self) -> None:
        """An absent dimension carries no claim, so no rule can be violated."""
        assert self._violations(RM.START, None, None) == []

    def test_reports_every_violated_rule_not_just_the_first(self) -> None:
        """Every violated rule is reported, across distinct dimensions.

        Both paths refuse the whole status, and the receive path names every
        violated rule in its refusal notice (RSH-09-011, EH-07-001).
        """
        violations = self._violations(RM.VALID, CS_vf.VF, CS_d.D)

        assert [v.dimension for v in violations] == ["vf", "d"], (
            "rm=VALID disqualifies both the F bit (RM↔VF) and the D bit"
            f" (RM↔D): {violations}"
        )

    def test_one_dimension_can_be_named_by_two_rules(self) -> None:
        """``d`` violates RM↔D and VF↔D at once; both are reported."""
        violations = self._violations(RM.VALID, CS_vf.Vf, CS_d.D)

        assert {v.dimension for v in violations} == {"d"}
        assert len(violations) == 2, (
            "RM↔D and VF↔D both disqualify d here; the refusal notice names"
            " each rule"
        )

    def test_emit_path_uses_the_shared_helper(self) -> None:
        """Regression guard: the emit path must not re-implement the rules.

        Since ADR-0086 the emit path reaches the entailments one level further
        out — ``participant_transition_violations()`` composes them alongside
        the per-dimension and role rules — so the guard is asserted there.  The
        per-node half of the ratchet lives in
        ``test/architecture/test_participant_status_validation.py``.
        """
        import inspect

        from vultron.core.states import participant_transitions

        source = inspect.getsource(participant_transitions)

        assert "composite_state_violations" in source
        for rule in (
            "violation_rm_vf_entailment",
            "violation_rm_d_entailment",
            "violation_vf_d_entailment",
        ):
            assert rule not in source, (
                f"{rule} is composed by composite_state_violations(); calling it"
                " directly here re-introduces the emit/receive/replica-apply divergence"
                " that #2906 fixed"
            )
