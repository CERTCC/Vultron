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

"""Divergence recovery: a diverged replica reports, the CASE_MANAGER re-seeds.

The tests of the replica's side of a repair, the ledger position a case
copy names and how a replica that holds the case judges the copy by it
(SYNC-16-005 through SYNC-16-007, SYNC-16-023 through SYNC-16-029), are
behaviour tests.  The divergence
fault's class and its wire form are pinned here (SYNC-16-001, SYNC-16-002);
the replica's emission of it is behaviour-tested in
``test/core/use_cases/received/test_embargo_consent_copy.py``.  The
CASE_MANAGER's re-seed (SYNC-16-003, SYNC-16-004, SYNC-16-008) is
behaviour-tested in ``test/core/use_cases/received/test_case_diverged_reseed.py``;
its refusal of a sender with no case and its stored record are pinned here.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.inbox_replay import ledger_announce_event
from test.support.ledger_rebuild import run_use_case
from test.support.objects import authored_at, make
from test.support.received import received_event
from test.support.signing import signed_body
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driving.fastapi.inbox_handler import make_dispatcher
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    FastAPIDispatchAdapter,
    FastAPIIngressAdapter,
    FastAPIQueuePort,
)
from vultron.adapters.inbox_holding import InboxHolding
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.core.behaviors.inbox import (
    InboxOutcome,
    InboxOutcomeStatus,
    process_payload,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models import fault_classes
from vultron.core.models.case_ledger import CaseLedger, HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.events.actor import (
    AnnounceVulnerabilityCaseReceivedEvent,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.events.fault import CreateProcessingFaultReceivedEvent
from vultron.core.models.events.sync import ReadLedgerReceivedEvent
from vultron.core.models.ledger_position import (
    EMPTY_LEDGER_LOG_INDEX,
    LedgerPosition,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.pending_case_inbox import VultronPendingCaseInbox
from vultron.core.models.replication_state import VultronReplicationState
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.services.case_copy import records_a_reflected_entry_adds
from vultron.core.services.case_replica_seeding import (
    store_embedded_participants,
)
from vultron.core.services.held_case_copies import (
    entry_reflected_by_held_copy,
    held_case_copy,
)
from vultron.core.states.rm import RM
from vultron.core.sync_helpers import store_ledger_entry
from vultron.core.use_cases.received.actor.announce import (
    AnnounceVulnerabilityCaseReceivedUseCase,
)
from vultron.core.use_cases.received.fault import (
    CreateProcessingFaultReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.errors import VultronBTInternalError, VultronEntryRefusedError
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories import (
    announce_vulnerability_case_activity,
    create_processing_fault_activity,
    read_ledger_position_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Create
from vultron.wire.as2.vocab.objects.processing_fault import as_ProcessingFault
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_CASE_ID = "https://example.org/cases/case-diverged-001"
_CASE_ACTOR_ID = "https://example.org/actors/case-actor"
_REPLICA_ID = "https://example.org/actors/replica"
_STRANGER_ID = "https://example.org/actors/stranger"
_CASE_DIVERGED = "https://certcc.github.io/Vultron/ns/errors/LedgerEntryRefused/CaseDiverged"
_PUBLISHED = datetime(2026, 10, 1, tzinfo=UTC)


@pytest.mark.spec("SYNC-16-001")
def test_case_diverged_failure_class_is_defined() -> None:
    """The replica's fault names the divergence by its own failure class.

    It is a sub-path of ``LedgerEntryRefused``, the parent it shares with
    the hash-mismatch fault (SYNC-03-007).  The replica's emission is
    behaviour-tested in
    ``test/core/use_cases/received/test_embargo_consent_copy.py``.
    """
    constant = fault_classes.VULTRON_FAILURE_LEDGER_ENTRY_REFUSED_CASE_DIVERGED
    assert constant == _CASE_DIVERGED
    assert constant.startswith(
        f"{fault_classes.VULTRON_FAILURE_LEDGER_ENTRY_REFUSED}/"
    )


@pytest.mark.spec("SYNC-16-001")
@pytest.mark.spec("ASK-07-005")
def test_the_wire_vocabulary_carries_the_case_diverged_class() -> None:
    """A sealed fault of the class parses back from its wire form unchanged."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_REPLICA_ID)
    fault_id = TriggerActivityAdapter(dl).emit_processing_fault(
        actor=_REPLICA_ID,
        failed_activity_id=f"{_CASE_ID}/ledger/entries/7/announce",
        failure_class=_CASE_DIVERGED,
        to=[_CASE_ACTOR_ID],
        at=authored_at(),
    )
    body = read_sealed_body_dict(dl, fault_id)
    assert body is not None

    fault = cast(
        as_ProcessingFault, cast(as_Create, parse_activity(body)).object_
    )

    assert fault.failure_class == _CASE_DIVERGED


@pytest.mark.spec("SYNC-16-002")
def test_case_manager_does_not_ledger_a_divergence_fault() -> None:
    """The CASE_MANAGER commits no ledger entry for a divergence fault.

    Here the fault names no announce this store sent, so it is refused.  The
    replica side, and
    both sides end to end, are tested in
    ``test/core/use_cases/received/test_embargo_consent_copy.py``.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_ID)
    dl.create(
        make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=_CASE_ID,
            name="current copy",
        )
    )
    activity = create_processing_fault_activity(
        actor=_REPLICA_ID,
        fault=make(
            as_ProcessingFault,
            failure_class=_CASE_DIVERGED,
            in_reply_to=f"{_CASE_ID}/ledger/entries/7/announce",
        ),
        to=[_CASE_ACTOR_ID],
        at=authored_at(),
    )

    run_in_act(
        CreateProcessingFaultReceivedUseCase(
            dl,
            cast(
                CreateProcessingFaultReceivedEvent,
                received_event(activity, at=dl),
            ),
            **use_case_ports(dl),
        )
    )

    assert list(dl.list_objects("CaseLedgerEntry")) == []


@pytest.mark.spec("SYNC-16-003")
def test_case_diverged_fault_from_a_non_participant_is_refused() -> None:
    """Only an active participant's divergence fault earns a re-seed.

    This store holds no case for the stranger to belong to, so nothing is
    recorded or sent.  The re-seed itself, its rate bound (SYNC-16-004) and
    its repeat check (SYNC-16-008) are behaviour-tested end to end in
    ``test/core/use_cases/received/test_case_diverged_reseed.py``.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_ID)
    activity = create_processing_fault_activity(
        actor=_STRANGER_ID,
        fault=make(
            as_ProcessingFault,
            failure_class=_CASE_DIVERGED,
            in_reply_to=f"{_CASE_ID}/ledger/entries/7/announce",
        ),
        to=[_CASE_ACTOR_ID],
        at=authored_at(),
    )

    result = run_in_act(
        CreateProcessingFaultReceivedUseCase(
            dl,
            cast(
                CreateProcessingFaultReceivedEvent,
                received_event(activity, at=dl),
            ),
            **use_case_ports(dl),
        )
    )

    assert result.disposition == HandlerDisposition.REFUSED
    assert dl.outbox_list() == []
    assert list(dl.list_objects("ReplicationState")) == []


@pytest.mark.spec("SYNC-16-004")
@pytest.mark.spec("SYNC-16-008")
def test_replication_state_records_the_last_reseed() -> None:
    """The re-seed rate bound and the repeat check read per-peer state."""
    state = VultronReplicationState(
        case_id=_CASE_ID,
        peer_id=_REPLICA_ID,
        last_reseeded_at=_PUBLISHED,
        last_reseed_position=LedgerPosition(log_index=3, entry_hash="a" * 64),
        last_acknowledged_hash="a" * 64,
        last_acknowledged_published=_PUBLISHED,
        updated_at=ACT_AT,
    )

    restored = VultronReplicationState.model_validate(
        state.model_dump(mode="json", by_alias=True)
    )

    assert restored.last_reseeded_at == _PUBLISHED
    assert restored.last_reseed_position == state.last_reseed_position
    assert restored.last_acknowledged_published == _PUBLISHED


_MANAGER_PARTICIPANT_ID = f"{_CASE_ID}/participants/case-manager"


def _replica_holding(
    name: str, actor_id: str = _REPLICA_ID
) -> SqliteDataLayer:
    """A replica that holds the case, whose roster names its CASE_MANAGER."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor_id)
    dl.create(
        make(
            CaseParticipant,
            id_=_MANAGER_PARTICIPANT_ID,
            attributed_to=_CASE_ACTOR_ID,
            context=_CASE_ID,
            case_roles=[CVDRole.CASE_MANAGER],
        )
    )
    dl.create(_owned_case(name))
    return dl


def _owned_case(name: str) -> as_VulnerabilityCase:
    """The case, with an owner so it has a genesis hash to anchor its chain."""
    return make(
        as_VulnerabilityCase,
        id_=_CASE_ID,
        name=name,
        attributed_to=_CASE_ACTOR_ID,
        published=_PUBLISHED,
        case_participants=[_MANAGER_PARTICIPANT_ID],
        actor_participant_index={_CASE_ACTOR_ID: _MANAGER_PARTICIPANT_ID},
    )


def _chain(
    dl: SqliteDataLayer, snapshots: list[dict[str, Any]]
) -> list[CaseLedgerEntry]:
    """The case's chain of entries carrying *snapshots*, built, not stored."""
    case = cast(as_VulnerabilityCase, dl.read(_CASE_ID))
    ledger = CaseLedger(case_id=_CASE_ID, genesis_hash=case.genesis_hash)
    for index, snapshot in enumerate(snapshots):
        ledger.append(
            object_id=f"{_CASE_ID}/notes/{index}",
            semantic_type="add_note_to_case",
            payload_snapshot={"id": f"{_CASE_ID}/notes/{index}", **snapshot},
            at=ACT_AT,
        )
    return [record.to_ledger_entry() for record in ledger.entries]


def _store_chain(dl: SqliteDataLayer, length: int) -> list[CaseLedgerEntry]:
    """Store a chain of *length* entries for the case, as a replica holds it."""
    entries = _chain(
        dl,
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": index,
            }
            for index in range(length)
        ],
    )
    for entry in entries:
        store_ledger_entry(entry, dl)
    return entries


def _at(
    case: as_VulnerabilityCase, position: LedgerPosition
) -> as_VulnerabilityCase:
    """*case* as a copy at *position*, as its sender's store holds it."""
    return case.model_copy(update={"ledger_position": position})


def _position(dl: SqliteDataLayer) -> LedgerPosition | None:
    return cast(as_VulnerabilityCase, dl.read(_CASE_ID)).ledger_position


_COPY_ANNOUNCE_ID = "https://example.org/activities/announce-case-copy"


def _announce(
    copy: as_VulnerabilityCase,
    dl: SqliteDataLayer,
    *,
    receiver: str = _REPLICA_ID,
    announce_id: str | None = None,
) -> HandlerResult:
    activity = announce_vulnerability_case_activity(
        copy,
        actor=_CASE_ACTOR_ID,
        to=[receiver],
        context=_CASE_ID,
        **({"id_": announce_id} if announce_id else {}),
        at=authored_at(),
    )
    return run_in_act(
        AnnounceVulnerabilityCaseReceivedUseCase(
            dl,
            cast(
                AnnounceVulnerabilityCaseReceivedEvent,
                received_event(activity, receiving_actor_id=receiver, at=dl),
            ),
            **use_case_ports(dl),
        )
    )


def _case_name(dl: SqliteDataLayer) -> str | None:
    return cast(as_VulnerabilityCase, dl.read(_CASE_ID)).name


@pytest.mark.spec("SYNC-16-005")
def test_a_case_copy_names_the_position_of_the_last_commit() -> None:
    """A case read after a commit carries that commit's index and hash."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_CASE_ACTOR_ID)
    case = _stored_owned_case(dl, "current copy")
    entry = _commit(dl, case, 0, case.genesis_hash)
    stored = dl.read_case(_CASE_ID)
    assert stored is not None
    activity = announce_vulnerability_case_activity(
        stored, actor=_CASE_ACTOR_ID, context=_CASE_ID, at=authored_at()
    )

    sent = activity.model_dump(by_alias=True, exclude_none=True, mode="json")

    assert sent["object"]["ledgerPosition"] == {
        "logIndex": entry.log_index,
        "entryHash": entry.entry_hash,
    }


@pytest.mark.spec("SYNC-16-020")
@pytest.mark.spec("SYNC-16-006")
@pytest.mark.spec("SYNC-16-007")
def test_a_copy_behind_the_replica_chain_is_skipped() -> None:
    """A stale copy leaves the replica's case unchanged and reports SKIPPED.

    The copy is the case at its empty ledger; the replica has stored entry 0,
    which moved its case past the copy (SYNC-16-005).
    """
    dl = _replica_store()
    case = _stored_owned_case(dl, "replica at entry 0")
    stale = case.model_copy(update={"name": "stale copy"})
    _commit(dl, case, 0, case.genesis_hash)
    activity = announce_vulnerability_case_activity(
        stale,
        actor=_CASE_ACTOR_ID,
        to=[_REPLICA_ID],
        context=_CASE_ID,
        at=authored_at(),
    )

    result = run_in_act(
        AnnounceVulnerabilityCaseReceivedUseCase(
            dl,
            cast(
                AnnounceVulnerabilityCaseReceivedEvent,
                received_event(activity, at=dl),
            ),
            **use_case_ports(dl),
        )
    )

    assert result.disposition == HandlerDisposition.SKIPPED
    assert cast(Any, dl.read(_CASE_ID)).name == "replica at entry 0"


def _stored_owned_case(dl: SqliteDataLayer, name: str) -> as_VulnerabilityCase:
    """An owned case stored in *dl*, at its empty ledger (SYNC-16-005)."""
    case = make(
        as_VulnerabilityCase,
        id_=_CASE_ID,
        name=name,
        attributed_to=_CASE_ACTOR_ID,
    )
    dl.create(case)
    return case


def _commit(
    dl: SqliteDataLayer, case: as_VulnerabilityCase, index: int, prev: str
) -> CaseLedgerEntry:
    """Store one entry for *case* in *dl*, moving its position to it."""
    entry = _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=case.id_,
            log_index=index,
            object_id=f"{case.id_}/activities/{index}",
            semantic_type="test_event",
            payload_snapshot={
                "id": f"{case.id_}/activities/{index}",
                "log_index": index,
            },
            prev_log_hash=prev,
            received_at=ACT_AT,
        )
    )
    store_ledger_entry(entry, dl)
    return entry


def _replica_store() -> SqliteDataLayer:
    """The replica's store, expecting the case from the CASE_MANAGER."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_REPLICA_ID)
    dl.save(
        VultronPendingCaseInbox(
            case_id=_CASE_ID,
            case_actor_id=_CASE_ACTOR_ID,
            invite_anchored=True,
            queued_at=ACT_AT,
        )
    )
    return dl


@pytest.mark.spec("SYNC-16-020")
@pytest.mark.spec("SYNC-16-006")
@pytest.mark.spec("HP-01-003")
def test_a_copy_the_chain_is_past_is_skipped() -> None:
    """A late, older copy leaves the case unchanged and reads ``SKIPPED``."""
    dl = _replica_holding("replica case")
    entries = _store_chain(dl, 3)

    result = _announce(
        _at(
            _owned_case("old copy"),
            LedgerPosition(log_index=1, entry_hash=entries[1].entry_hash),
        ),
        dl,
    )

    assert result.disposition is HandlerDisposition.SKIPPED, result.reason
    assert _case_name(dl) == "replica case"


@pytest.mark.spec("SYNC-16-006", "CLP-04-008")
def test_a_copy_that_conflicts_with_the_chain_is_refused_at_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A different entry at the position's index: ``REFUSED``, ERROR, unchanged."""
    dl = _replica_holding("replica case")
    _store_chain(dl, 3)

    with caplog.at_level(logging.ERROR):
        result = _announce(
            _at(
                _owned_case("conflicting copy"),
                LedgerPosition(log_index=2, entry_hash="cd" * 32),
            ),
            dl,
        )

    assert result.disposition is HandlerDisposition.REFUSED
    assert "conflict" in (result.reason or "")
    assert _case_name(dl) == "replica case"
    assert any(
        r.levelno == logging.ERROR and "conflicts" in r.getMessage()
        for r in caplog.records
    )


@pytest.mark.spec("SYNC-16-022")
@pytest.mark.spec("PCR-02-004")
@pytest.mark.spec("PCR-07-002")
@pytest.mark.spec("SYNC-16-006")
def test_a_copy_at_the_replicas_tail_replaces_its_case() -> None:
    """A current copy from the CASE_MANAGER replaces the replica's case file,
    and sends no Reject: the chain is not short of it."""
    dl = _replica_holding("diverged copy")
    entries = _store_chain(dl, 2)

    result = _announce(
        _at(
            _owned_case("current copy"),
            LedgerPosition(log_index=1, entry_hash=entries[1].entry_hash),
        ),
        dl,
    )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert _case_name(dl) == "current copy"
    assert _position(dl) == LedgerPosition(
        log_index=1, entry_hash=entries[1].entry_hash
    )
    assert dl.outbox_list() == []


@pytest.mark.spec("SYNC-16-007")
@pytest.mark.spec("RF-08-004")
def test_a_copy_ahead_of_the_chain_asks_for_the_rest() -> None:
    """The copy is ahead of the chain, so it is held, not adopted: the case
    stays at its chain's tail (SYNC-16-005), and the replica sends
    ``Reject(CaseLedgerEntry)`` naming that tail, so the CASE_MANAGER
    replays from there."""
    dl = _replica_holding("short replica")
    entries = _store_chain(dl, 2)

    result = _announce(
        _at(
            _owned_case("copy ahead"),
            LedgerPosition(log_index=5, entry_hash="ef" * 32),
        ),
        dl,
        announce_id=_COPY_ANNOUNCE_ID,
    )

    assert result.disposition is HandlerDisposition.DEFERRED, result.reason
    assert _case_name(dl) == "short replica"
    assert _position(dl) == LedgerPosition(
        log_index=entries[-1].log_index, entry_hash=entries[-1].entry_hash
    )
    held = held_case_copy(dl, _CASE_ID)
    assert held is not None
    assert held.position == LedgerPosition(log_index=5, entry_hash="ef" * 32)
    (reject_id,) = dl.outbox_list()
    reject = read_sealed_body_dict(dl, reject_id)
    assert reject is not None
    assert reject["type"] == "Reject"
    assert reject["to"] == [_CASE_ACTOR_ID]
    # The tail the replay starts after travels as the Reject's position
    # (SYNC-18-001); ``context`` names the case.
    assert reject["ledgerPosition"] == {
        "logIndex": entries[-1].log_index,
        "entryHash": entries[-1].entry_hash,
    }
    assert reject["context"] == _CASE_ID
    # It answers the Announce that carried the copy (RF-08-004).
    assert reject["inReplyTo"] == _COPY_ANNOUNCE_ID


@pytest.mark.spec("SYNC-16-027")
@pytest.mark.spec("RF-08-004")
def test_a_replica_with_no_entry_asks_for_a_replay_from_genesis() -> None:
    """With no stored entry there is nothing for a Reject to name, so the
    replica states the empty chain's position in ``Read(<case>/ledger)``,
    which parses back to a position statement asking for every entry."""
    dl = _replica_holding("empty replica")

    result = _announce(
        _at(
            _owned_case("copy ahead"),
            LedgerPosition(log_index=3, entry_hash="ef" * 32),
        ),
        dl,
        announce_id=_COPY_ANNOUNCE_ID,
    )

    assert result.disposition is HandlerDisposition.DEFERRED, result.reason
    assert _case_name(dl) == "empty replica"
    (read_id,) = dl.outbox_list()
    body = read_sealed_body_dict(dl, read_id)
    assert body is not None
    assert body["type"] == "Read"
    assert body["object"] == {
        "id": f"{_CASE_ID}/ledger",
        "type": "OrderedCollection",
    }
    assert body["ledgerPosition"] == {
        "logIndex": EMPTY_LEDGER_LOG_INDEX,
        "entryHash": _owned_case("any").genesis_hash,
    }
    assert body["context"] == _CASE_ID
    assert "target" not in body
    assert body["to"] == [_CASE_ACTOR_ID]
    assert body["inReplyTo"] == _COPY_ANNOUNCE_ID  # RF-08-004
    event = cast(
        ReadLedgerReceivedEvent,
        received_event(parse_activity(body), at=dl),
    )
    assert event.semantic_type is MessageSemantics.READ_CASE_LEDGER
    assert event.replay_case_id == _CASE_ID
    assert event.ledger_id == f"{_CASE_ID}/ledger"
    assert event.last_accepted_hash == ""


@pytest.mark.spec("SYNC-16-028")
def test_a_reject_naming_no_entry_is_refused_at_parse() -> None:
    """No ``Reject`` may name no object, whatever position it states."""
    body = {
        "type": "Reject",
        "id": "https://example.org/activities/objectless-reject",
        "actor": _REPLICA_ID,
        "to": [_CASE_ACTOR_ID],
        "context": _CASE_ID,
        "target": _CASE_ID,
        "inReplyTo": "https://example.org/activities/prompting-announce",
        "published": "2026-01-01T00:00:00+00:00",
    }
    empty = {"logIndex": EMPTY_LEDGER_LOG_INDEX, "entryHash": "00" * 32}
    named = {"logIndex": 0, "entryHash": "ab" * 32}
    for position in (empty, named, None):
        stated = (
            body if position is None else {**body, "ledgerPosition": position}
        )
        with pytest.raises(VultronParseValidationError, match="object"):
            parse_activity(stated)
        with pytest.raises(VultronParseValidationError, match="object"):
            parse_activity({**stated, "type": "TentativeReject"})


@pytest.mark.spec("SYNC-16-024")
@pytest.mark.spec("SYNC-16-016")
def test_storing_an_entry_the_held_copy_reflects_leaves_the_case() -> None:
    """The entries a held copy reflects are stored without moving the case:
    their effects are in the copy, which the case has not yet become."""
    dl = _replica_holding("replica")
    entries = _chain(
        dl,
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": i,
            }
            for i in range(3)
        ],
    )
    before = _position(dl)
    ahead = LedgerPosition(log_index=2, entry_hash=entries[2].entry_hash)
    held = _announce(_at(_owned_case("held copy"), ahead), dl)
    assert held.disposition is HandlerDisposition.DEFERRED, held.reason

    for entry in entries:
        store_ledger_entry(entry, dl)
        assert _position(dl) == before

    assert all(dl.read(entry.id_) is not None for entry in entries)


@pytest.mark.spec("SYNC-16-023")
@pytest.mark.spec("PCR-02-003")
def test_a_first_seed_waits_for_its_backfill_and_is_adopted_with_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A joining replica's first copy at entry 2 waits for its chain: entries
    0 to 2, as the replay brings them, are stored without their effects, and
    the last adopts the copy, at the copy's position (ADR-0124)."""
    dl = _replica_store()
    dl.create(
        make(
            CaseParticipant,
            id_=_MANAGER_PARTICIPANT_ID,
            attributed_to=_CASE_ACTOR_ID,
            context=_CASE_ID,
            case_roles=[CVDRole.CASE_MANAGER],
        )
    )
    entries = _chain(
        _replica_holding("source", actor_id=_CASE_ACTOR_ID),
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": i,
            }
            for i in range(3)
        ],
    )
    at = LedgerPosition(log_index=2, entry_hash=entries[2].entry_hash)

    seeded = _announce(_at(_owned_case("seeded copy"), at), dl)

    assert seeded.disposition is HandlerDisposition.DEFERRED, seeded.reason
    assert dl.read(_CASE_ID) is None
    with caplog.at_level(logging.INFO):
        for entry in entries:
            result = run_use_case(
                dl,
                ledger_announce_event(
                    entry, actor=_CASE_ACTOR_ID, to=_REPLICA_ID
                ),
            )
            assert result.disposition is HandlerDisposition.APPLIED, (
                result.reason
            )
    assert _position(dl) == at
    reflected = [
        r for r in caplog.records if "without its effects" in r.getMessage()
    ]
    assert len(reflected) == len(entries)
    assert _case_name(dl) == "seeded copy"
    assert all(dl.read(entry.id_) is not None for entry in entries)


@pytest.mark.spec("SYNC-16-020")
@pytest.mark.spec("SYNC-16-006")
def test_a_copy_behind_the_held_copy_is_stale() -> None:
    """Until the chain catches up, the replica holds the newer copy, so an
    older copy cannot replace it (SYNC-16-006, SYNC-16-007)."""
    dl = _replica_holding("short replica")
    _store_chain(dl, 1)
    assert (
        _announce(
            _at(
                _owned_case("newer copy"),
                LedgerPosition(log_index=6, entry_hash="ef" * 32),
            ),
            dl,
        ).disposition
        is HandlerDisposition.DEFERRED
    )

    result = _announce(
        _at(
            _owned_case("older copy"),
            LedgerPosition(log_index=4, entry_hash="12" * 32),
        ),
        dl,
    )

    assert result.disposition is HandlerDisposition.SKIPPED, result.reason
    assert _case_name(dl) == "short replica"
    held = held_case_copy(dl, _CASE_ID)
    assert held is not None
    assert held.log_index == 6


@pytest.mark.spec("SYNC-16-006")
@pytest.mark.spec("IO-03-004")
def test_the_inbox_routes_the_copy_not_the_held_case() -> None:
    """Through the real inbox the use case judges the copy that arrived.

    Ingress stores nothing (IO-03-004), and its rebuild keeps the copy inline
    rather than reading back the case the replica holds, so a stale copy
    leaves the case unchanged and a current one replaces it (AC-7).
    """
    dl = _replica_holding("replica case")
    entries = _store_chain(dl, 2)

    def deliver(copy: as_VulnerabilityCase) -> InboxOutcome:
        activity = announce_vulnerability_case_activity(
            copy,
            actor=_CASE_ACTOR_ID,
            to=[_REPLICA_ID],
            context=_CASE_ID,
            at=authored_at(),
        )
        holding = InboxHolding(dl)
        return process_payload(
            signed_body(
                activity.model_dump(
                    mode="json", by_alias=True, exclude_none=True
                )
            ),
            FastAPIIngressAdapter(dl=dl, holding=holding),
            FastAPIDispatchAdapter(
                dl=dl, actor_id=_REPLICA_ID, dispatcher=make_dispatcher()
            ),
            FastAPIQueuePort(dl=dl, actor_dl=dl, holding=holding),
            arrived_at=SystemClock().now(),
        )

    stale = deliver(
        _at(
            _owned_case("stale copy"),
            LedgerPosition(log_index=0, entry_hash=entries[0].entry_hash),
        )
    )
    assert _case_name(dl) == "replica case", stale

    current = deliver(
        _at(
            _owned_case("current copy"),
            LedgerPosition(log_index=1, entry_hash=entries[1].entry_hash),
        )
    )
    assert current.status is InboxOutcomeStatus.PROCESSED, current
    assert _case_name(dl) == "current copy"


@pytest.mark.spec("SYNC-16-021")
@pytest.mark.spec("SYNC-16-006")
def test_a_genesis_copy_naming_another_genesis_hash_is_refused() -> None:
    """At index -1 the hash compared is the case's genesis hash: a copy whose
    own genesis differs, from another ``published`` time, conflicts."""
    dl = _replica_holding("replica case")
    foreign = make(
        as_VulnerabilityCase,
        id_=_CASE_ID,
        name="foreign copy",
        attributed_to=_CASE_ACTOR_ID,
        published=datetime(2026, 10, 2, tzinfo=UTC),
        case_participants=[_MANAGER_PARTICIPANT_ID],
        actor_participant_index={_CASE_ACTOR_ID: _MANAGER_PARTICIPANT_ID},
    )
    assert foreign.genesis_hash != _owned_case("x").genesis_hash

    result = _announce(foreign, dl)

    assert result.disposition is HandlerDisposition.REFUSED
    assert "conflict" in (result.reason or "")
    assert _case_name(dl) == "replica case"


@pytest.mark.spec("SYNC-16-006")
def test_a_genesis_copy_the_chain_is_past_is_skipped() -> None:
    dl = _replica_holding("replica case")
    _store_chain(dl, 1)
    genesis = cast(as_VulnerabilityCase, dl.read(_CASE_ID)).genesis_hash

    result = _announce(
        _at(
            _owned_case("genesis copy"),
            LedgerPosition(log_index=-1, entry_hash=genesis),
        ),
        dl,
    )

    assert result.disposition is HandlerDisposition.SKIPPED, result.reason
    assert _case_name(dl) == "replica case"


@pytest.mark.spec("SYNC-16-021")
@pytest.mark.spec("SYNC-16-006")
def test_a_copy_conflicting_with_the_held_copy_is_refused() -> None:
    """While the chain is short of the copy it holds, that copy names the
    entry at its index, so a copy naming another hash there conflicts."""
    dl = _replica_holding("short replica")
    _store_chain(dl, 1)
    _announce(
        _at(
            _owned_case("first copy"),
            LedgerPosition(log_index=4, entry_hash="ef" * 32),
        ),
        dl,
    )

    result = _announce(
        _at(
            _owned_case("rival copy"),
            LedgerPosition(log_index=4, entry_hash="12" * 32),
        ),
        dl,
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert _case_name(dl) == "short replica"
    held = held_case_copy(dl, _CASE_ID)
    assert held is not None
    assert held.entry_hash == "ef" * 32


@pytest.mark.spec("SYNC-16-023")
def test_only_the_entry_the_held_copy_names_is_reflected() -> None:
    dl = _replica_holding("short replica")
    entries = _chain(
        dl,
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": i,
            }
            for i in range(3)
        ],
    )
    store_ledger_entry(entries[0], dl)
    held = _announce(
        _at(
            _owned_case("copy ahead"),
            LedgerPosition(log_index=2, entry_hash=entries[2].entry_hash),
        ),
        dl,
    )
    assert held.disposition is HandlerDisposition.DEFERRED, held.reason
    other = entries[2].model_copy(update={"entry_hash": "34" * 32})
    past = entries[2].model_copy(update={"log_index": 3})

    assert entry_reflected_by_held_copy(entries[1], dl)
    assert entry_reflected_by_held_copy(entries[2], dl)
    assert not entry_reflected_by_held_copy(other, dl)
    assert not entry_reflected_by_held_copy(past, dl)


@pytest.mark.spec("SYNC-16-023")
@pytest.mark.spec("CM-23-016")
def test_a_reflected_entry_stores_the_record_the_copy_names(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The copy names its note by id; the reflected entry that carries the
    note is stored without effects, and the note itself is copied (#5052)."""
    note_id = f"{_CASE_ID}/notes/n-1"
    dl = _replica_holding("short replica")
    entries = _chain(
        dl,
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": 0,
            },
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "object": {
                    "id": note_id,
                    "type": "Note",
                    "published": "2026-01-01T00:00:00+00:00",
                    "content": "a note the copy names",
                    "context": _CASE_ID,
                },
                "target": _CASE_ID,
            },
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": 2,
            },
        ],
    )
    store_ledger_entry(entries[0], dl)
    copy = _owned_case("copy ahead").model_copy(update={"notes": [note_id]})
    assert (
        _announce(
            _at(
                copy,
                LedgerPosition(log_index=2, entry_hash=entries[2].entry_hash),
            ),
            dl,
        ).disposition
        is HandlerDisposition.DEFERRED
    )

    with caplog.at_level(logging.INFO):
        result = run_use_case(
            dl,
            ledger_announce_event(
                entries[1], actor=_CASE_ACTOR_ID, to=_REPLICA_ID
            ),
        )

    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    assert any("without its effects" in r.getMessage() for r in caplog.records)
    assert dl.read(entries[1].id_) is not None
    note = dl.read(note_id)
    assert note is not None
    assert getattr(note, "content", None) == "a note the copy names"


@pytest.mark.spec("SYNC-16-006")
def test_the_case_managers_own_copy_is_skipped() -> None:
    """The CASE_MANAGER receives its own broadcast as a participant; its case
    is the copy's source, so the copy changes nothing (ADR-0124)."""
    dl = _replica_holding("manager case", actor_id=_CASE_ACTOR_ID)

    result = _announce(
        _at(
            _owned_case("its own copy"),
            LedgerPosition(log_index=4, entry_hash="ef" * 32),
        ),
        dl,
        receiver=_CASE_ACTOR_ID,
    )

    assert result.disposition is HandlerDisposition.SKIPPED, result.reason
    assert _case_name(dl) == "manager case"
    assert _position(dl) == LedgerPosition(
        log_index=-1, entry_hash=_owned_case("x").genesis_hash
    )
    assert dl.outbox_list() == []


@pytest.mark.spec("SYNC-16-027")
def test_an_empty_chain_read_for_a_later_copy_is_its_own_activity() -> None:
    """The ``Read`` answering a copy takes its id from the copy's position, so
    a repeat of the same copy, sent again under another ``Announce``, asks
    again with the same request, queued once, while a request after a later
    copy is not deduplicated as a repeat of the first (ID-04-004)."""
    dl = _replica_holding("empty replica")
    first = _announce(
        _at(
            _owned_case("first copy"),
            LedgerPosition(log_index=3, entry_hash="ef" * 32),
        ),
        dl,
    )
    assert first.disposition is HandlerDisposition.DEFERRED, first.reason
    first_read = dl.outbox_list()
    assert len(first_read) == 1

    again = _announce(
        _at(
            _owned_case("first copy again"),
            LedgerPosition(log_index=3, entry_hash="ef" * 32),
        ),
        dl,
    )

    # The repeat is current, not stale: it is held in the first one's place
    # and asks again, under the first request's id.
    assert again.disposition is HandlerDisposition.DEFERRED, again.reason
    assert dl.outbox_list() == first_read
    held = held_case_copy(dl, _CASE_ID)
    assert held is not None
    assert held.log_index == 3

    _announce(
        _at(
            _owned_case("later copy"),
            LedgerPosition(log_index=5, entry_hash="cd" * 32),
        ),
        dl,
    )

    reads = dl.outbox_list()
    assert len(set(reads)) == 2
    for read_id in reads:
        body = read_sealed_body_dict(dl, read_id)
        assert body is not None
        assert body["type"] == "Read"
        assert body["ledgerPosition"]["logIndex"] == EMPTY_LEDGER_LOG_INDEX


@pytest.mark.spec("SYNC-16-027")
@pytest.mark.spec("SYNC-17-002")
def test_the_empty_chain_read_survives_the_inbox_rebuild() -> None:
    """The inbox rebuilds an activity's object before routing; the ledger a
    ``Read`` names is identity only, and the ``Read`` still reaches its
    handler, whose sender guard refuses a stranger and records no replay
    state."""
    # The roster must name the receiver as CASE_MANAGER: the tree declares
    # that path alone, so the path door would otherwise refuse the delivery
    # before the sender guard this test is about ran (HP-01-038).
    dl = _replica_holding("manager case", actor_id=_CASE_ACTOR_ID)
    body = signed_body(
        read_ledger_position_activity(
            _CASE_ID,
            LedgerPosition(
                log_index=EMPTY_LEDGER_LOG_INDEX,
                entry_hash=_owned_case("any").genesis_hash,
            ),
            actor=_STRANGER_ID,
            to=[_CASE_ACTOR_ID],
            at=authored_at(),
        ).model_dump(mode="json", by_alias=True, exclude_none=True)
    )
    holding = InboxHolding(dl)

    outcome = process_payload(
        body,
        FastAPIIngressAdapter(dl=dl, holding=holding),
        FastAPIDispatchAdapter(
            dl=dl, actor_id=_CASE_ACTOR_ID, dispatcher=make_dispatcher()
        ),
        FastAPIQueuePort(dl=dl, actor_dl=dl, holding=holding),
        arrived_at=SystemClock().now(),
    )

    # Routed and judged: the stranger is no participant, so the sender
    # guard refuses it; the rebuild did not drop it.
    assert outcome.status is InboxOutcomeStatus.REJECTED, outcome
    assert outcome.failure_reason is not None
    assert "ReadLedgerReceivedBT" in outcome.failure_reason
    assert "is not a participant" in outcome.failure_reason
    assert list(dl.list_objects("ReplicationState")) == []


@pytest.mark.spec("PCR-02-004")
def test_a_current_copy_replaces_a_participant_the_replica_holds_ahead() -> (
    None
):
    """A copy judged current is authoritative: its participant replaces the
    stored one even where the stored RM state is further along, which is
    how a diverged replica is repaired (ADR-0142)."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_REPLICA_ID)
    participant_id = f"{_CASE_ID}/participants/vendor"

    def participant(rm: RM) -> CaseParticipant:
        return make(
            CaseParticipant,
            id_=participant_id,
            attributed_to=_REPLICA_ID,
            context=_CASE_ID,
            participant_statuses=[
                make(
                    ParticipantStatus,
                    context=_CASE_ID,
                    attributed_to=_REPLICA_ID,
                    rm=RmDimension(state=rm),
                )
            ],
        )

    dl.create(participant(RM.ACCEPTED))
    copy = _owned_case("copy").model_copy(
        update={"case_participants": [participant(RM.VALID)]}
    )

    store_embedded_participants(copy, dl, _CASE_ID)
    kept = cast(CaseParticipant, dl.read(participant_id))
    store_embedded_participants(copy, dl, _CASE_ID, authoritative=True)
    replaced = cast(CaseParticipant, dl.read(participant_id))

    assert kept.participant_status is not None
    assert replaced.participant_status is not None
    assert kept.participant_status.rm.state is RM.ACCEPTED
    assert replaced.participant_status.rm.state is RM.VALID


@pytest.mark.spec("AKM-03-005")
@pytest.mark.parametrize(
    "wrap",
    [
        pytest.param(
            lambda case: {
                "type": "Join",
                "published": "2026-01-01T00:00:00+00:00",
                "object": case,
            },
            id="Join",
        ),
        pytest.param(
            lambda case: {
                "type": "Ignore",
                "published": "2026-01-01T00:00:00+00:00",
                "object": case,
            },
            id="Ignore",
        ),
        pytest.param(
            lambda case: {
                "type": "Leave",
                "published": "2026-01-01T00:00:00+00:00",
                "object": case,
            },
            id="Leave",
        ),
        pytest.param(
            lambda case: {
                "type": "Offer",
                "published": "2026-01-01T00:00:00+00:00",
                "object": case,
            },
            id="Offer",
        ),
        pytest.param(
            lambda case: {
                "type": "Offer",
                "published": "2026-01-01T00:00:00+00:00",
                "object": {
                    "type": "Offer",
                    "published": "2026-01-01T00:00:00+00:00",
                    "id": "urn:x",
                    "object": case,
                },
            },
            id="Offer(Offer)",
        ),
    ],
)
def test_a_reflected_entry_copies_nothing_from_a_case_an_act_names(
    wrap: Callable[[dict[str, Any]], dict[str, Any]],
) -> None:
    """A participant's act names its case; a full case another sender still
    carries there is that sender's copy, so nothing is taken from it
    (ADR-0165)."""
    dl = _replica_holding("replaced replica")
    status_id = f"{_CASE_ID}/statuses/s-carried"
    _hold_naming(dl, case_statuses=[status_id])
    carried = {
        "id": _CASE_ID,
        "type": "VulnerabilityCase",
        "published": "2026-01-01T00:00:00+00:00",
        "caseStatuses": [
            make(CaseStatus, id_=status_id, context=_CASE_ID).model_dump(
                mode="json", by_alias=True
            )
        ],
    }
    (entry,) = _chain(dl, [wrap(carried)])

    assert records_a_reflected_entry_adds(entry, dl) == []


@pytest.mark.spec("SYNC-16-023")
@pytest.mark.spec("CM-23-016")
def test_a_reflected_entry_copies_each_record_the_copy_names_and_no_other() -> (
    None
):
    """An embargo proposal and a nested case status the held copy names by
    id are copied from the entry; a record the copy does not name is not
    (#5052)."""
    dl = _replica_holding("replaced replica")
    proposal_id = f"{_CASE_ID}/embargo_events/proposal"
    status_id = f"{_CASE_ID}/statuses/s-1"
    stray_id = f"{_CASE_ID}/notes/removed"
    _hold_naming(
        dl,
        pending_embargo_proposal_index={"proposer": proposal_id},
        case_statuses=[status_id],
    )
    proposal = make(
        EmbargoEvent,
        id_=proposal_id,
        context=_CASE_ID,
        end_time=datetime(2026, 12, 1, tzinfo=UTC),
    )
    status = make(CaseStatus, id_=status_id, context=_CASE_ID)
    (entry,) = _chain(
        dl,
        [
            {
                "type": "Offer",
                "published": "2026-01-01T00:00:00+00:00",
                "object": proposal.model_dump(mode="json", by_alias=True),
                "result": {
                    "status": status.model_dump(mode="json", by_alias=True),
                    "note": {
                        "id": stray_id,
                        "type": "Note",
                        "published": "2026-01-01T00:00:00+00:00",
                        "content": "named by no one",
                        "context": _CASE_ID,
                    },
                },
            }
        ],
    )

    records = records_a_reflected_entry_adds(entry, dl)

    assert sorted(r.id_ for r in records) == sorted([proposal_id, status_id])
    dl.create(proposal)
    assert [r.id_ for r in records_a_reflected_entry_adds(entry, dl)] == [
        status_id
    ]


def _hold_naming(dl: SqliteDataLayer, **names: Any) -> None:
    """Hold a copy ahead of *dl*'s chain that names the records in *names*."""
    copy = _owned_case("held copy").model_copy(update=names)
    held = _announce(
        _at(copy, LedgerPosition(log_index=5, entry_hash="ef" * 32)), dl
    )
    assert held.disposition is HandlerDisposition.DEFERRED, held.reason


def _hold_ahead(
    dl: SqliteDataLayer,
    entries: list[CaseLedgerEntry],
    stored: int,
    position: LedgerPosition,
) -> LedgerPosition:
    """Store *entries* up to *stored* in *dl*, then hold a copy at *position*.

    Returns the case's own position, which the held copy leaves unchanged.
    """
    for entry in entries[:stored]:
        store_ledger_entry(entry, dl)
    held = _announce(_at(_owned_case("held copy"), position), dl)
    assert held.disposition is HandlerDisposition.DEFERRED, held.reason
    position_held = _position(dl)
    assert position_held is not None
    return position_held


@pytest.mark.spec("SYNC-16-025")
def test_storing_another_entry_at_the_held_copys_position_is_refused() -> None:
    """The store never leaves the chain naming one entry at the held copy's
    position and the copy another: it refuses, storing nothing."""
    dl = _replica_holding("replaced replica")
    entries = _chain(
        dl,
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": i,
            }
            for i in range(3)
        ],
    )
    named = LedgerPosition(log_index=2, entry_hash="ab" * 32)
    case_at = _hold_ahead(dl, entries, 2, named)

    with pytest.raises(VultronEntryRefusedError, match="SYNC-16-025"):
        store_ledger_entry(entries[2], dl)

    assert dl.read(entries[2].id_) is None
    assert _position(dl) == case_at


@pytest.mark.spec("SYNC-16-026")
@pytest.mark.spec("SYNC-16-006")
def test_an_entry_conflicting_with_the_held_copy_is_refused_at_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An entry that extends the chain but is not the one the held copy's
    position names is from another chain: ``REFUSED`` at ERROR, neither
    applied nor stored, and the case's position stays."""
    dl = _replica_holding("replaced replica")
    entries = _chain(
        dl,
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": i,
            }
            for i in range(3)
        ],
    )
    named = LedgerPosition(log_index=2, entry_hash="ab" * 32)
    case_at = _hold_ahead(dl, entries, 2, named)

    with caplog.at_level(logging.INFO):
        result = run_use_case(
            dl,
            ledger_announce_event(
                entries[2], actor=_CASE_ACTOR_ID, to=_REPLICA_ID
            ),
        )

    assert result.disposition is HandlerDisposition.REFUSED, result.reason
    assert "SYNC-16-025" in (result.reason or "")
    # The check declares the whole reason (#5775).
    assert result.reason == (
        f"ledger entry '{entries[2].id_}' (log_index=2) is not the entry"
        f" case '{entries[2].context}', or the copy of it held for the"
        " chain, names at that ledger position; the chains conflict, so it"
        " is not stored (SYNC-16-025)"
    )
    assert dl.read(entries[2].id_) is None
    assert _position(dl) == case_at
    assert any(
        r.levelno == logging.ERROR and "chains conflict" in r.getMessage()
        for r in caplog.records
    )
    assert not any(
        "without its effects" in r.getMessage() for r in caplog.records
    )


@pytest.mark.spec("SYNC-16-005")
def test_an_entry_past_what_the_case_incorporated_is_refused_at_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """With no copy waiting, an entry that extends a chain the case never
    incorporated would move the position past effects that never ran, as a
    held copy whose replay did not adopt it would leave: ``REFUSED`` at
    ERROR, neither applied nor stored, and the position stays."""
    dl = _replica_holding("short replica")
    entries = _chain(
        dl,
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": i,
            }
            for i in range(4)
        ],
    )
    # Stored without moving the case, as no protocol path stores them.
    for entry in entries[:3]:
        dl.save(entry)
    before = _position(dl)
    assert before is not None
    assert before.log_index == EMPTY_LEDGER_LOG_INDEX

    with caplog.at_level(logging.INFO):
        result = run_use_case(
            dl,
            ledger_announce_event(
                entries[3], actor=_CASE_ACTOR_ID, to=_REPLICA_ID
            ),
        )

    assert result.disposition is HandlerDisposition.REFUSED, result.reason
    assert "SYNC-16-005" in (result.reason or "")
    assert dl.read(entries[3].id_) is None
    assert _position(dl) == before
    assert any(
        r.levelno == logging.ERROR and "has not incorporated" in r.getMessage()
        for r in caplog.records
    )


@pytest.mark.spec("SYNC-16-005")
@pytest.mark.spec("SYNC-16-006")
def test_the_extracted_copy_keeps_the_position_it_names() -> None:
    """Through the real parse and extraction, the received case carries the
    sender's position, not its empty ledger's (SYNC-16-005)."""
    sent = LedgerPosition(log_index=5, entry_hash="ef" * 32)
    activity = announce_vulnerability_case_activity(
        _at(_owned_case("copy ahead"), sent),
        actor=_CASE_ACTOR_ID,
        to=[_REPLICA_ID],
        context=_CASE_ID,
        at=authored_at(),
    )

    event = cast(
        AnnounceVulnerabilityCaseReceivedEvent,
        received_event(activity, receiving_actor_id=_REPLICA_ID),
    )

    assert event.object_ is not None
    assert cast(as_VulnerabilityCase, event.object_).ledger_position == sent
    assert (
        cast(as_VulnerabilityCase, event.activity.object_).ledger_position
        == sent
    )


@pytest.mark.spec("SYNC-16-022")
@pytest.mark.spec("SYNC-16-006")
@pytest.mark.spec("SYNC-16-007")
@pytest.mark.spec("IO-03-004")
def test_the_inbox_holds_a_copy_ahead() -> None:
    """Through the real inbox a copy ahead of the chain is held, the case at
    its chain's tail, and an older copy after it is then stale."""
    dl = _replica_holding("replica case")
    entries = _store_chain(dl, 2)
    tail = LedgerPosition(
        log_index=entries[-1].log_index, entry_hash=entries[-1].entry_hash
    )
    ahead = LedgerPosition(log_index=5, entry_hash="ef" * 32)

    def deliver(copy: as_VulnerabilityCase) -> InboxOutcome:
        activity = announce_vulnerability_case_activity(
            copy,
            actor=_CASE_ACTOR_ID,
            to=[_REPLICA_ID],
            context=_CASE_ID,
            at=authored_at(),
        )
        holding = InboxHolding(dl)
        return process_payload(
            signed_body(
                activity.model_dump(
                    mode="json", by_alias=True, exclude_none=True
                )
            ),
            FastAPIIngressAdapter(dl=dl, holding=holding),
            FastAPIDispatchAdapter(
                dl=dl, actor_id=_REPLICA_ID, dispatcher=make_dispatcher()
            ),
            FastAPIQueuePort(dl=dl, actor_dl=dl, holding=holding),
            arrived_at=SystemClock().now(),
        )

    held = deliver(_at(_owned_case("copy ahead"), ahead))
    assert held.status is InboxOutcomeStatus.DEFERRED, held
    assert _case_name(dl) == "replica case"
    assert _position(dl) == tail
    waiting = held_case_copy(dl, _CASE_ID)
    assert waiting is not None
    assert waiting.position == ahead

    deliver(
        _at(
            _owned_case("older copy"),
            LedgerPosition(log_index=3, entry_hash="12" * 32),
        )
    )
    assert _case_name(dl) == "replica case"
    waiting = held_case_copy(dl, _CASE_ID)
    assert waiting is not None
    assert waiting.position == ahead


def _vendor(rm: RM) -> CaseParticipant:
    return make(
        CaseParticipant,
        id_=f"{_CASE_ID}/participants/vendor",
        attributed_to=_REPLICA_ID,
        context=_CASE_ID,
        participant_statuses=[
            make(
                ParticipantStatus,
                context=_CASE_ID,
                attributed_to=_REPLICA_ID,
                rm=RmDimension(state=rm),
            )
        ],
    )


@pytest.mark.spec("SYNC-16-006")
@pytest.mark.spec("PCR-02-004")
def test_a_replacement_that_fails_part_way_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The participants and the case at the copy's position commit together
    or not at all (ADR-0146): a store failure after both were written rolls
    both back and is reported as an internal error."""
    dl = _replica_holding("replica case")
    dl.create(_vendor(RM.ACCEPTED))
    entries = _store_chain(dl, 2)
    held = _position(dl)

    def fail(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("store failed")

    monkeypatch.setattr(
        "vultron.core.behaviors.case.nodes.announce.link_report_case_links",
        fail,
    )
    copy = _owned_case("current copy").model_copy(
        update={"case_participants": [_vendor(RM.VALID)]}
    )

    with pytest.raises(VultronBTInternalError, match="store failed"):
        _announce(
            _at(
                copy,
                LedgerPosition(log_index=1, entry_hash=entries[1].entry_hash),
            ),
            dl,
        )

    assert _case_name(dl) == "replica case"
    assert _position(dl) == held
    vendor = cast(CaseParticipant, dl.read(_vendor(RM.ACCEPTED).id_))
    assert vendor.participant_status is not None
    assert vendor.participant_status.rm.state is RM.ACCEPTED


@pytest.mark.spec("SYNC-16-023")
@pytest.mark.spec("SYNC-12-001")
def test_a_reflected_entry_whose_records_fail_is_not_stored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A reflected entry whose records cannot be copied neither falls
    through to its effects nor is stored: its next delivery tries again."""
    note_id = f"{_CASE_ID}/notes/n-1"
    dl = _replica_holding("replaced replica")
    entries = _chain(
        dl,
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "index": 0,
            },
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "object": {
                    "id": note_id,
                    "type": "Note",
                    "published": "2026-01-01T00:00:00+00:00",
                    "content": "a note the copy names",
                    "context": _CASE_ID,
                },
                "target": _CASE_ID,
            },
        ],
    )
    _hold_ahead(
        dl,
        entries,
        1,
        LedgerPosition(log_index=1, entry_hash=entries[1].entry_hash),
    )

    def fail(*_args: Any, **_kwargs: Any) -> list[Any]:
        raise RuntimeError("records failed")

    monkeypatch.setattr(
        "vultron.core.behaviors.sync.nodes.case_copy_effect"
        ".records_a_reflected_entry_adds",
        fail,
    )

    with pytest.raises(VultronBTInternalError, match="records failed"):
        run_use_case(
            dl,
            ledger_announce_event(
                entries[1], actor=_CASE_ACTOR_ID, to=_REPLICA_ID
            ),
        )

    assert dl.read(entries[1].id_) is None
    assert dl.read(note_id) is None


@pytest.mark.spec("SYNC-16-023")
def test_a_reflected_entry_copies_nothing_without_a_held_copy_or_a_valid_record(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """No held copy, nothing to copy; a carried record that does not
    validate as its type is left out with a WARNING (#5052)."""
    status_id = f"{_CASE_ID}/statuses/bad"
    dl = _replica_holding("replaced replica")
    _hold_naming(dl, case_statuses=[status_id])
    (entry,) = _chain(
        dl,
        [
            {
                "type": "Add",
                "published": "2026-01-01T00:00:00+00:00",
                "object": {
                    "id": status_id,
                    "type": "CaseStatus",
                    "emState": "NOT_A_STATE",
                },
            }
        ],
    )

    with caplog.at_level(logging.WARNING):
        assert records_a_reflected_entry_adds(entry, dl) == []
    assert any(
        r.levelno == logging.WARNING and status_id in r.getMessage()
        for r in caplog.records
    )
    elsewhere = entry.model_copy(update={"case_id": f"{_CASE_ID}-other"})
    assert records_a_reflected_entry_adds(elsewhere, dl) == []
