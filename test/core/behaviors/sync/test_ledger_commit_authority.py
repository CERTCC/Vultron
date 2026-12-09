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

"""Who writes the canonical ledger, and what a committed entry is.

The CASE_MANAGER's commit tree is the one writer: it assigns each entry's
``log_index``, records its hash, and announces it only once it is stored.
An ``Add(CaseLedgerEntry)`` from any other party writes nothing, at the
CASE_MANAGER or at a replica.
"""

from datetime import timedelta
from itertools import pairwise
from typing import Any, cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.core.use_cases.received.conftest import (
    seed_case_manager_participant,
    seed_case_participant,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_in_act, run_tree
from test.support.inbox_replay import ledger_announce_event
from test.support.ledger import ledger_entries
from test.support.ledger_commit import seeded_commit_tree
from test.support.objects import authored_at, make
from test.support.received import received_event
from test.support.signatures import signature_of
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.bridge.leadership import _default_is_leader
from vultron.core.behaviors.sync.commit_tree import (
    create_commit_log_entry_tree,
)
from vultron.core.behaviors.sync.nodes import CreateLogEntryNode, chain
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import (
    HashChainLedgerRecord,
    ledger_entry_hash_intact,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.events.note import AddNoteToCaseReceivedEvent
from vultron.core.models.events.sync import AddLogEntryReceivedEvent
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.models.wire_keys import wire_key
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.sync_helpers.ledger_position import store_ledger_entry
from vultron.core.use_cases.received.note import AddNoteToCaseReceivedUseCase
from vultron.core.use_cases.received.sync import (
    AddLedgerEntryReceivedUseCase,
)
from vultron.errors import VultronEntryRefusedError, VultronNotFoundError
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
)
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

MANAGER = "https://example.org/actors/case-manager"
VENDOR = "https://example.org/actors/vendor"
REPLICA = "https://example.org/actors/replica"
CASE_ID = "https://example.org/cases/commit-authority"


def _note_snapshot(actor_id: str, n: int, **extra: Any) -> dict[str, Any]:
    """A participant's ``Add(Note)`` as received: a canonical assertion."""
    return {
        "id": f"https://example.org/activities/add-note-{n}",
        "type": "Add",
        "actor": actor_id,
        "published": now_utc().isoformat(),
        "object": {
            "type": "Note",
            "id": f"https://example.org/notes/note-{n}",
            "context": CASE_ID,
        },
        "context": CASE_ID,
        **extra,
    }


def _seed_case(dl: SqliteDataLayer) -> VulnerabilityCase:
    """*dl* holding the case: MANAGER its CASE_MANAGER, VENDOR and REPLICA
    its participants."""
    case = make(as_VulnerabilityCase, id_=CASE_ID, attributed_to=VENDOR)
    seed_case_manager_participant(dl, case, MANAGER)
    seed_case_participant(dl, case, VENDOR)
    seed_case_participant(dl, case, REPLICA)
    dl.create(case)
    stored = dl.read(CASE_ID)
    assert isinstance(stored, VulnerabilityCase)
    return stored


@pytest.fixture
def manager_dl() -> SqliteDataLayer:
    """The CASE_MANAGER's own store, which holds the canonical ledger."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=MANAGER)
    _seed_case(dl)
    return dl


@pytest.fixture
def replica_dl() -> SqliteDataLayer:
    """A participant's replica store of the case."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=REPLICA)
    _seed_case(dl)
    return dl


def _run_commit(
    dl: SqliteDataLayer,
    snapshot: dict[str, Any],
    *,
    sync_port: SyncActivityPort | None = None,
    bridge: BTBridge | None = None,
) -> BTExecutionResult:
    """Run the CASE_MANAGER's commit of *snapshot* in *dl*."""
    tree = seeded_commit_tree(
        case_id=CASE_ID,
        object_id=snapshot["id"],
        semantic_type="add_note_to_case",
        payload_snapshot=snapshot,
    )
    result = run_tree(
        bridge or BTBridge(datalayer=dl),
        tree=tree,
        actor_id=MANAGER,
        sync_port=sync_port or MagicMock(spec=SyncActivityPort),
    )
    return result


def _commit(
    dl: SqliteDataLayer,
    snapshot: dict[str, Any],
    *,
    sync_port: SyncActivityPort | None = None,
    bridge: BTBridge | None = None,
) -> Status:
    """The status of the CASE_MANAGER's commit of *snapshot* in *dl*."""
    return _run_commit(dl, snapshot, sync_port=sync_port, bridge=bridge).status


def _commit_three(dl: SqliteDataLayer) -> list[CaseLedgerEntry]:
    for n in range(3):
        assert _commit(dl, _note_snapshot(VENDOR, n)) == Status.SUCCESS
    return ledger_entries(dl, CASE_ID)


def _announce(
    entry: CaseLedgerEntry, sender: str, to: str
) -> AddLogEntryReceivedEvent:
    """*sender*'s ``Add(CaseLedgerEntry)`` carrying *entry*, addressed to *to*."""
    return ledger_announce_event(entry, actor=sender, to=to)


def _deliver(
    dl: SqliteDataLayer, event: AddLogEntryReceivedEvent
) -> HandlerDisposition:
    py_trees.blackboard.Blackboard.storage.clear()
    result = run_in_act(
        AddLedgerEntryReceivedUseCase(
            dl,
            event,
            sync_port=SyncActivityAdapter(dl),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
        )
    )
    return result.disposition


# ---------------------------------------------------------------------------
# log_index: present on every entry, assigned by the commit alone
# ---------------------------------------------------------------------------


@pytest.mark.spec("CLP-02-006")
@pytest.mark.spec("CLP-14-001")
def test_every_committed_entry_carries_its_log_index(
    manager_dl: SqliteDataLayer,
) -> None:
    """Each committed entry states its position, on the wire too, so a
    replica can tell a gap from the end of the ledger (SYNC-01-002)."""
    entries = _commit_three(manager_dl)

    assert [entry.log_index for entry in entries] == [0, 1, 2]
    for entry in entries:
        wire = entry.model_dump(mode="json", by_alias=True)
        assert wire[wire_key("log_index", CaseLedgerEntry)] == entry.log_index
        assert entry.id_ == f"{CASE_ID}/log/{entry.log_index}"


@pytest.mark.spec("CLP-02-008")
def test_the_commit_assigns_the_log_index_from_its_own_chain(
    manager_dl: SqliteDataLayer,
) -> None:
    """The index is the CASE_MANAGER's tail plus one, set as it commits;
    an index the asserted body states is not read."""
    claimed = {"logIndex": 41, "log_index": 41}

    assert (
        _commit(manager_dl, _note_snapshot(VENDOR, 0, **claimed))
        == Status.SUCCESS
    )
    assert (
        _commit(manager_dl, _note_snapshot(VENDOR, 1, **claimed))
        == Status.SUCCESS
    )

    assert [e.log_index for e in ledger_entries(manager_dl, CASE_ID)] == [0, 1]


@pytest.mark.spec("CLP-02-008")
def test_no_caller_hands_the_commit_an_index() -> None:
    """The commit takes no index from whoever builds it: neither the tree
    factory nor its minting node has a parameter or input for one."""
    factory = signature_of(create_commit_log_entry_tree)
    assert not {"log_index", "logIndex", "index"} & set(factory.parameters)
    assert "log_index" not in CreateLogEntryNode.INPUT_PORTS
    assert "log_index" not in signature_of(CreateLogEntryNode).parameters


@pytest.mark.spec("CLP-02-009", "SYNC-01-004")
def test_a_participant_announced_entry_is_not_written_by_the_case_manager(
    manager_dl: SqliteDataLayer,
) -> None:
    """A participant cannot place an entry in the canonical ledger by
    announcing one with an index of its choosing."""
    case = manager_dl.read_case(CASE_ID)
    assert case is not None
    forged = _forged_entry(case.genesis_hash)

    disposition = _deliver(manager_dl, _announce(forged, VENDOR, MANAGER))

    assert disposition == HandlerDisposition.REFUSED
    assert ledger_entries(manager_dl, CASE_ID) == []


@pytest.mark.spec("CLP-02-009", "SYNC-01-004", "SYNC-13-005")
def test_a_replica_writes_only_the_case_managers_entries(
    replica_dl: SqliteDataLayer,
) -> None:
    """A replica's copy of the ledger takes no entry from a participant,
    whatever index it names; the same entry from the CASE_MANAGER lands."""
    case = replica_dl.read_case(CASE_ID)
    assert case is not None
    forged = _forged_entry(case.genesis_hash)

    refused = _deliver(replica_dl, _announce(forged, VENDOR, REPLICA))

    assert refused == HandlerDisposition.REFUSED
    assert ledger_entries(replica_dl, CASE_ID) == []

    applied = _deliver(replica_dl, _announce(forged, MANAGER, REPLICA))

    assert applied == HandlerDisposition.APPLIED
    assert [e.entry_hash for e in ledger_entries(replica_dl, CASE_ID)] == [
        forged.entry_hash
    ]


def _forged_entry(genesis_hash: str) -> CaseLedgerEntry:
    """A well-formed entry at index 0, as a participant could build one."""
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="https://example.org/activities/forged",
            semantic_type="add_note_to_case",
            payload_snapshot=_note_snapshot(VENDOR, 99),
            prev_log_hash=genesis_hash,
            received_at=ACT_AT,
        )
    )


@pytest.mark.spec("SYNC-01-004")
@pytest.mark.spec("SYNC-13-005")
@pytest.mark.parametrize(
    ("receiver", "entries", "disposition"),
    [
        (MANAGER, 1, HandlerDisposition.APPLIED),
        (REPLICA, 0, HandlerDisposition.REFUSED),
    ],
)
def test_only_the_case_manager_commits_a_participant_assertion(
    receiver: str, entries: int, disposition: HandlerDisposition
) -> None:
    """A participant's ``Add(Note)`` becomes an entry where the CASE_MANAGER
    receives it, and nowhere else: a replica that receives the same act
    writes no entry of its own."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=receiver)
    case = _seed_case(dl)
    note = make(
        as_Note,
        id_="https://example.org/notes/sync-01-004",
        content="A note",
        context=CASE_ID,
    )
    activity = add_note_to_case_activity(
        note, target=case, actor=VENDOR, to=[receiver], at=authored_at()
    )
    event = cast(
        AddNoteToCaseReceivedEvent,
        received_event(activity, receiving_actor_id=receiver, at=dl),
    )

    py_trees.blackboard.Blackboard.storage.clear()
    result = run_in_act(
        AddNoteToCaseReceivedUseCase(
            dl,
            event,
            wire_render_port=As2WireRenderAdapter(),
            sync_port=SyncActivityAdapter(dl),
        )
    )

    assert result.disposition is disposition, result.reason
    assert len(ledger_entries(dl, CASE_ID)) == entries


# ---------------------------------------------------------------------------
# Single-node leadership
# ---------------------------------------------------------------------------


@pytest.mark.spec("SYNC-06-003")
def test_the_single_node_case_manager_is_the_leader_with_no_election(
    manager_dl: SqliteDataLayer,
) -> None:
    """A bridge built with no leadership guard is the single-node
    deployment: the CASE_MANAGER is the leader on every call, so every
    commit it makes lands, with nothing elected first."""
    bridge = BTBridge(datalayer=manager_dl)

    assert bridge.is_leader is _default_is_leader
    assert all(bridge.is_leader() for _ in range(5))
    for n in range(3):
        assert (
            _commit(manager_dl, _note_snapshot(VENDOR, n), bridge=bridge)
            == Status.SUCCESS
        )
    assert [e.log_index for e in ledger_entries(manager_dl, CASE_ID)] == [
        0,
        1,
        2,
    ]


@pytest.mark.spec("SYNC-06-003")
def test_write_authority_is_the_leaders(manager_dl: SqliteDataLayer) -> None:
    """The leadership guard is what grants the write: a node that is not the
    leader commits nothing, so the always-leader default is the authority."""
    follower = BTBridge(datalayer=manager_dl, is_leader=lambda: False)

    result = _run_commit(
        manager_dl, _note_snapshot(VENDOR, 0), bridge=follower
    )

    assert result.status == Status.FAILURE
    assert "not the replication leader" in result.feedback_message
    assert ledger_entries(manager_dl, CASE_ID) == []


# ---------------------------------------------------------------------------
# Committed: durably written with its hash, and then immutable
# ---------------------------------------------------------------------------


@pytest.mark.spec("SYNC-09-001")
def test_an_entry_is_announced_only_once_stored_with_its_hash(
    manager_dl: SqliteDataLayer,
) -> None:
    """The fan-out, which treats the entry as committed, finds it already in
    the authoritative store, carrying a hash its content reproduces."""
    seen: list[CaseLedgerEntry | None] = []

    def _at_announcement(**kwargs: Any) -> None:
        entry = cast(CaseLedgerEntry, kwargs["entry"])
        stored = manager_dl.read(entry.id_)
        seen.append(stored if isinstance(stored, CaseLedgerEntry) else None)

    sync_port = MagicMock(spec=SyncActivityPort)
    sync_port.send_add_log_entry.side_effect = _at_announcement

    status = _commit(
        manager_dl, _note_snapshot(VENDOR, 0), sync_port=sync_port
    )

    assert status == Status.SUCCESS
    assert seen, "the commit announced its entry"
    for stored in seen:
        assert stored is not None
        assert stored.entry_hash
        assert ledger_entry_hash_intact(stored)


@pytest.mark.spec("SYNC-09-001")
def test_an_entry_that_could_not_be_written_is_never_announced(
    manager_dl: SqliteDataLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write that fails leaves no entry and no announcement: nothing
    treats it as committed.  The case is in the store and the entry is
    minted, so the persist step itself is what fails."""
    attempted: list[CaseLedgerEntry] = []

    def _failing_store(
        entry: CaseLedgerEntry, dl: SqliteDataLayer
    ) -> VulnerabilityCase:
        attempted.append(entry)
        raise VultronNotFoundError("VulnerabilityCase", entry.context)

    monkeypatch.setattr(chain, "store_ledger_entry", _failing_store)
    sync_port = MagicMock(spec=SyncActivityPort)

    status = _commit(
        manager_dl, _note_snapshot(VENDOR, 0), sync_port=sync_port
    )

    assert status == Status.FAILURE
    assert len(attempted) == 1, "the commit reached its write"
    assert ledger_entries(manager_dl, CASE_ID) == []
    sync_port.send_add_log_entry.assert_not_called()


@pytest.mark.spec("SYNC-08-001")
def test_committed_entries_do_not_change_as_the_ledger_grows(
    manager_dl: SqliteDataLayer,
) -> None:
    """Later commits, and a repeat of an already-committed act, leave every
    committed entry exactly as it was committed."""
    committed = _commit_three(manager_dl)
    before = [entry.model_dump(mode="json") for entry in committed]

    # A repeat of act 0 and a new act 3.
    assert _commit(manager_dl, _note_snapshot(VENDOR, 0)) == Status.SUCCESS
    assert _commit(manager_dl, _note_snapshot(VENDOR, 3)) == Status.SUCCESS

    after = ledger_entries(manager_dl, CASE_ID)
    assert [e.log_index for e in after] == [0, 1, 2, 3]
    assert [e.model_dump(mode="json") for e in after[:3]] == before
    assert all(ledger_entry_hash_intact(entry) for entry in after)


@pytest.mark.spec("SYNC-08-001")
def test_an_announced_rewrite_of_a_committed_entry_changes_nothing(
    manager_dl: SqliteDataLayer,
) -> None:
    """An ``Add`` naming a committed index with other content, even one
    that names the CASE_MANAGER as its sender, does not replace the entry
    the CASE_MANAGER committed."""
    committed = _commit_three(manager_dl)
    case = manager_dl.read_case(CASE_ID)
    assert case is not None
    rewrite = _forged_entry(case.genesis_hash)
    assert rewrite.id_ == committed[0].id_
    assert rewrite.entry_hash != committed[0].entry_hash

    for sender in (MANAGER, VENDOR):
        _deliver(manager_dl, _announce(rewrite, sender, MANAGER))

    assert ledger_entries(manager_dl, CASE_ID) == committed


@pytest.mark.spec("SYNC-08-001")
def test_a_replica_keeps_the_entry_it_stored_under_a_reused_index() -> None:
    """A replica that stored the CASE_MANAGER's entry 0 keeps it when an
    ``Add`` from the CASE_MANAGER carries different content at index 0: the
    stored entry is not replaced."""
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=REPLICA)
    case = _seed_case(dl)
    first = _forged_entry(case.genesis_hash)
    assert (
        _deliver(dl, _announce(first, MANAGER, REPLICA))
        is HandlerDisposition.APPLIED
    )
    other = _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="https://example.org/activities/other",
            semantic_type="add_note_to_case",
            payload_snapshot=_note_snapshot(VENDOR, 77),
            prev_log_hash=case.genesis_hash,
            received_at=ACT_AT,
        )
    )
    assert other.id_ == first.id_
    assert other.entry_hash != first.entry_hash

    _deliver(dl, _announce(other, MANAGER, REPLICA))

    assert [e.entry_hash for e in ledger_entries(dl, CASE_ID)] == [
        first.entry_hash
    ]


@pytest.mark.spec("SYNC-08-001")
def test_the_one_entry_writer_refuses_to_replace_a_stored_entry(
    manager_dl: SqliteDataLayer,
) -> None:
    """``store_ledger_entry``, through which every entry is stored, refuses
    a different entry under a stored entry's id below the case's position,
    and leaves the stored entry as it was.  Storing the same entry again
    writes nothing, even when a field outside its hash differs."""
    committed = _commit_three(manager_dl)
    case = manager_dl.read_case(CASE_ID)
    assert case is not None
    assert case.ledger_position.log_index == 2
    rewrite = _forged_entry(case.genesis_hash)

    with pytest.raises(VultronEntryRefusedError, match="SYNC-08-001"):
        store_ledger_entry(rewrite, manager_dl)
    store_ledger_entry(committed[0], manager_dl)
    # The same hash with a field the hash leaves out changed: still the
    # stored entry, so the stored row keeps its own value.
    restamped = committed[1].model_copy(
        update={"published": committed[1].published + timedelta(days=1)}
    )
    assert restamped.entry_hash == committed[1].entry_hash
    store_ledger_entry(restamped, manager_dl)

    assert ledger_entries(manager_dl, CASE_ID) == committed
    stored = manager_dl.read_case(CASE_ID)
    assert stored is not None
    assert stored.ledger_position == case.ledger_position


# ---------------------------------------------------------------------------
# Merkle-ready entry hashes
# ---------------------------------------------------------------------------


@pytest.mark.spec("SYNC-01-005")
def test_each_entry_hash_is_a_leaf_hash_of_that_entry_alone(
    manager_dl: SqliteDataLayer,
) -> None:
    """A Merkle tree is built over per-entry leaf hashes.  Each entry's
    hash is reproducible from that one entry, with no other entry at hand,
    and no later entry changes it, so the stored hashes can serve as the
    leaves without rewriting any stored ledger."""
    first_two = [entry.entry_hash for entry in _commit_three(manager_dl)[:2]]
    assert _commit(manager_dl, _note_snapshot(VENDOR, 3)) == Status.SUCCESS

    entries = ledger_entries(manager_dl, CASE_ID)
    assert [e.entry_hash for e in entries[:2]] == first_two
    for entry in entries:
        alone = CaseLedgerEntry.model_validate(
            entry.model_dump(mode="json", by_alias=True)
        )
        assert ledger_entry_hash_intact(alone)
        assert len(entry.entry_hash) == 64
        wire = entry.model_dump(mode="json", by_alias=True)
        for field in ("log_index", "prev_log_hash", "entry_hash"):
            assert wire_key(field, CaseLedgerEntry) in wire
    # Each leaf names its predecessor's leaf, so the chain order is kept.
    for earlier, later in pairwise(entries):
        assert later.prev_log_hash == earlier.entry_hash


# ---------------------------------------------------------------------------
# Nothing but protocol assertions
# ---------------------------------------------------------------------------


_DIAGNOSTICS: dict[str, dict[str, Any]] = {
    "processing fault": {
        "type": "Create",
        "object": {"type": "ProcessingFault"},
    },
    "demo checkpoint note": {"type": "Create", "object": {"type": "Note"}},
    "verification marker": {"type": "Announce", "object": {"type": "Note"}},
    "trace event": {"type": "Read", "object": {"type": "VulnerabilityCase"}},
}


@pytest.mark.spec("CLP-07-004")
@pytest.mark.parametrize("label", sorted(_DIAGNOSTICS))
def test_the_commit_refuses_a_diagnostic_payload(
    manager_dl: SqliteDataLayer, label: str
) -> None:
    """A runtime diagnostic, checkpoint or marker is not a protocol
    assertion, so the commit boundary writes no entry for it."""
    shape = _DIAGNOSTICS[label]
    snapshot = {
        "id": f"https://example.org/activities/{label.replace(' ', '-')}",
        "type": shape["type"],
        "actor": MANAGER,
        "published": now_utc().isoformat(),
        "object": {
            **shape["object"],
            "id": f"https://example.org/objects/{label.replace(' ', '-')}",
        },
        "context": CASE_ID,
    }
    sync_port = MagicMock(spec=SyncActivityPort)

    result = _run_commit(manager_dl, snapshot, sync_port=sync_port)

    assert result.status == Status.FAILURE
    assert "is not canonical" in result.feedback_message
    assert ledger_entries(manager_dl, CASE_ID) == []
    sync_port.send_add_log_entry.assert_not_called()
