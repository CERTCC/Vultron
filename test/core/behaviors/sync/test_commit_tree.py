#!/usr/bin/env python
"""Integration tests for CommitLogEntryBT."""

from typing import cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.behaviour import Behaviour
from py_trees.common import Status

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.ledger_commit import seeded_commit_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.act_transaction import ActTransaction
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.sync.commit_tree import (
    ComposesLedgerCommit,
    create_commit_log_entry_tree,
)
from vultron.core.behaviors.sync.ledger_entry_input import (
    LEDGER_ENTRY_TO_COMMIT_KEY,
    LedgerEntryScope,
    LedgerEntryToCommit,
    consume_ledger_entry,
    held_ledger_entry,
)
from vultron.core.behaviors.sync.nodes import (
    CheckLedgerFreshnessNode,
    DeclineForeignLedgerCommitNode,
    FanOutLogEntryNode,
    PersistLogEntryNode,
    RequireSyncPortNode,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.behaviors.work_list_loop import WorkListLoop
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.errors import (
    VultronNotFoundError,
    VultronUnhostedActorError,
    VultronWiringError,
)

_ZERO_HASH: str = "0" * 64  # arbitrary hash for test chains

OWNER_ACTOR_ID = "https://example.org/actors/vendor"
PEER_ID = "https://example.org/actors/reporter"
CASE_ID = "https://example.org/cases/case-sync"


def _canonical_note_snapshot(actor_id: str, note_id: str) -> dict[str, object]:
    return {
        "type": "Add",
        "actor": actor_id,
        # CLP-07-011: recorded snapshots carry the asserter's claimed timestamp.
        "published": now_utc().isoformat(),
        "object": {
            "type": "Note",
            "id": note_id,
            "context": CASE_ID,
        },
        "context": CASE_ID,
    }


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    return SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=OWNER_ACTOR_ID,
    )


@pytest.fixture
def bridge(datalayer: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=datalayer)


@pytest.fixture
def case_obj(datalayer: SqliteDataLayer) -> VulnerabilityCase:
    case = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=OWNER_ACTOR_ID,
        actor_participant_index={
            OWNER_ACTOR_ID: f"{CASE_ID}/participants/vendor",
            PEER_ID: f"{CASE_ID}/participants/reporter",
        },
    )
    # The fan-out reads each roster entry's record (CM-10-007).
    for actor_id, pid in case.actor_participant_index.items():
        datalayer.save(
            make(
                CaseParticipant,
                id_=pid,
                attributed_to=actor_id,
                context=CASE_ID,
            )
        )
    datalayer.save(case)
    return case


def _stored_entries(datalayer: SqliteDataLayer) -> list[CaseLedgerEntry]:
    """Every record in the store's ledger-entry table, each checked."""
    entries: list[CaseLedgerEntry] = []
    for entry in datalayer.list_objects("CaseLedgerEntry"):
        assert isinstance(entry, CaseLedgerEntry)
        entries.append(entry)
    return entries


def _make_entry(log_index: int, prev_hash: str) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=f"https://example.org/activities/log-{log_index}",
            semantic_type="test_event",
            payload_snapshot={},
            prev_log_hash=prev_hash,
            received_at=ACT_AT,
        )
    )


@pytest.mark.spec("CLP-02-001")
@pytest.mark.spec("BT-05-006")
def test_create_commit_log_entry_tree_guards_the_mint() -> None:
    """The commit nodes sit behind the ledger-authority guard (ADR-0073).

    The port guard runs first in the mint, before anything is written
    (SYNC-02-003, #4113).
    """
    tree = create_commit_log_entry_tree()
    assert tree.name == "CommitLogEntryBT"
    assert isinstance(tree, LedgerEntryScope)
    guard, mint = tree.decorated.children
    assert isinstance(guard, DeclineForeignLedgerCommitNode)
    assert mint.name == "MintAndFanOutLogEntry"
    port_guard, freshness_node = mint.children[:2]
    assert isinstance(port_guard, RequireSyncPortNode)
    assert isinstance(freshness_node, CheckLedgerFreshnessNode)
    assert len(mint.children) == 6


@pytest.mark.spec("SBT-04-004")
@pytest.mark.spec("SBT-04-002")
def test_commit_tree_fans_out_only_after_it_persists() -> None:
    """The fan-out is a node of its own, after the persist step (SBT-04-004).

    A failed write stops the Sequence before the fan-out runs, so no entry
    that was never stored is announced.
    """
    tree = create_commit_log_entry_tree()
    assert isinstance(tree, LedgerEntryScope)
    _, mint = tree.decorated.children
    # A Sequence runs a child only after the one before it succeeds; the
    # mint is one transaction (#5047).
    assert type(mint) is ActTransaction
    kinds = [type(child) for child in mint.children]
    assert kinds.index(PersistLogEntryNode) < kinds.index(FanOutLogEntryNode)
    assert kinds[-1] is FanOutLogEntryNode


@pytest.mark.spec("SYNC-01-007")
@pytest.mark.spec("CLP-02-001")
@pytest.mark.spec("SYNC-01-002")
@pytest.mark.spec("SYNC-02-001")
@pytest.mark.spec("SYNC-02-003")
@pytest.mark.spec("CLP-08-004")
def test_commit_tree_persists_entry_and_fans_out(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    sync_port = MagicMock(spec=SyncActivityPort)
    tree = seeded_commit_tree(
        case_id=CASE_ID,
        object_id="https://example.org/activities/act-1",
        semantic_type="case_created",
        payload_snapshot=_canonical_note_snapshot(
            PEER_ID, "https://example.org/notes/note-1"
        ),
    )

    result = run_tree(
        bridge,
        tree=tree,
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
    )

    assert result.status == Status.SUCCESS
    entries = _stored_entries(datalayer)
    assert len(entries) == 1
    assert entries[0].log_index == 0
    assert entries[0].prev_log_hash == case_obj.genesis_hash
    assert len(entries[0].prev_log_hash) == 64
    sync_port.send_add_log_entry.assert_called_once()
    call_kwargs = sync_port.send_add_log_entry.call_args.kwargs
    assert call_kwargs["to"] == [PEER_ID]


@pytest.mark.spec("SYNC-02-003")
@pytest.mark.spec("BT-14-001")
def test_commit_tree_without_sync_port_is_a_wiring_fault(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """A commit with no sync port fails loudly, before minting (#4113).

    An entry persisted but never announced reaches the replicas only through
    catch-up replay.  That is the silent skip BT-14-001 rules out, and a
    missing port is a composition fault, so the bridge reports an internal
    error naming the port rather than SUCCESS, and no entry is written.
    """
    tree = seeded_commit_tree(
        case_id=CASE_ID,
        object_id="https://example.org/activities/act-1",
        semantic_type="case_created",
        payload_snapshot=_canonical_note_snapshot(
            PEER_ID, "https://example.org/notes/note-1"
        ),
    )

    result = run_tree(bridge, tree=tree, actor_id=OWNER_ACTOR_ID)

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "sync_port" in result.feedback_message
    assert datalayer.list_objects("CaseLedgerEntry") == []


@pytest.mark.spec("SYNC-01-007")
@pytest.mark.spec("SYNC-01-002")
def test_commit_tree_uses_existing_tail_hash(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    first_entry = _make_entry(0, case_obj.genesis_hash)
    datalayer.save(first_entry)
    sync_port = MagicMock(spec=SyncActivityPort)

    result = run_tree(
        bridge,
        tree=seeded_commit_tree(
            case_id=CASE_ID,
            object_id="https://example.org/activities/act-2",
            semantic_type="case_updated",
            payload_snapshot=_canonical_note_snapshot(
                PEER_ID, "https://example.org/notes/note-2"
            ),
        ),
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
    )

    assert result.status == Status.SUCCESS
    entries = sorted(
        _stored_entries(datalayer),
        key=lambda entry: entry.log_index,
    )
    assert len(entries) == 2
    assert entries[1].log_index == 1
    assert entries[1].prev_log_hash == first_entry.entry_hash


@pytest.mark.spec("SYNC-03-003")
@pytest.mark.spec("CLP-07-002")
def test_commit_tree_reuses_equivalent_entry(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    sync_port = MagicMock(spec=SyncActivityPort)
    tree = seeded_commit_tree(
        case_id=CASE_ID,
        object_id="https://example.org/activities/act-3",
        semantic_type="case_updated",
        payload_snapshot=_canonical_note_snapshot(
            PEER_ID, "https://example.org/notes/note-3"
        ),
    )

    first = run_tree(
        bridge,
        tree=tree,
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
    )
    second = run_tree(
        bridge,
        tree=seeded_commit_tree(
            case_id=CASE_ID,
            object_id="https://example.org/activities/act-3",
            semantic_type="case_updated",
            payload_snapshot=_canonical_note_snapshot(
                PEER_ID, "https://example.org/notes/note-3"
            ),
        ),
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
    )

    assert first.status == Status.SUCCESS
    assert second.status == Status.SUCCESS
    entries = [
        entry
        for entry in _stored_entries(datalayer)
        if entry.context == CASE_ID
    ]
    assert len(entries) == 1


@pytest.mark.spec("SYNC-09-002", "OX-06-002")
def test_a_reused_entry_is_not_announced_again(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """A commit that finds its entry recorded announces nothing (#5047).

    The entry was announced when it was committed.  A second announcement
    would go out under a new id, which a receiver cannot tell from a new
    message, so a re-run that rebuilds the act sends nothing new.
    """
    sync_port = MagicMock(spec=SyncActivityPort)

    def _commit() -> Status:
        result = run_tree(
            bridge,
            tree=seeded_commit_tree(
                case_id=CASE_ID,
                object_id="https://example.org/activities/act-4",
                semantic_type="case_updated",
                payload_snapshot=_canonical_note_snapshot(
                    PEER_ID, "https://example.org/notes/note-4"
                ),
            ),
            actor_id=OWNER_ACTOR_ID,
            sync_port=sync_port,
        )
        return cast(Status, result.status)

    assert _commit() == Status.SUCCESS
    sync_port.send_add_log_entry.assert_called_once()

    assert _commit() == Status.SUCCESS
    sync_port.send_add_log_entry.assert_called_once()


@pytest.mark.spec("SYNC-09-002", "OX-06-002")
def test_an_entry_whose_fan_out_raises_is_not_recorded(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The entry is stored only with its announcements queued (#5047).

    A commit that finds its entry recorded announces nothing, which is safe
    only because no entry is ever recorded without its fan-out: the mint is
    one transaction, so a fan-out that raises takes the entry back.
    """
    sync_port = MagicMock(spec=SyncActivityPort)
    sync_port.send_add_log_entry.side_effect = RuntimeError("lost")

    result = run_tree(
        bridge,
        tree=seeded_commit_tree(
            case_id=CASE_ID,
            object_id="https://example.org/activities/act-5",
            semantic_type="case_updated",
            payload_snapshot=_canonical_note_snapshot(
                PEER_ID, "https://example.org/notes/note-5"
            ),
        ),
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
    )

    assert result.internal_error is True
    assert datalayer.list_objects("CaseLedgerEntry") == []


@pytest.mark.spec("SYNC-09-002", "OX-06-002")
def test_an_entry_whose_fan_out_fails_is_not_recorded(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fan-out that returns FAILURE also takes the entry back (#5047).

    A failed step is the other way the mint's transaction rolls back: an
    undecidable embargo gate fails the fan-out without raising, and the
    entry it persisted must not stay recorded with no announcements.
    """

    def _undecidable(*_args: object, **_kwargs: object) -> object:
        raise VultronNotFoundError("VulnerabilityCase", CASE_ID)

    monkeypatch.setattr(
        "vultron.core.behaviors.sync.nodes.fanout.backfill_admitted_peers",
        _undecidable,
    )
    sync_port = MagicMock(spec=SyncActivityPort)

    result = run_tree(
        bridge,
        tree=seeded_commit_tree(
            case_id=CASE_ID,
            object_id="https://example.org/activities/act-6",
            semantic_type="case_updated",
            payload_snapshot=_canonical_note_snapshot(
                PEER_ID, "https://example.org/notes/note-6"
            ),
        ),
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
    )

    assert result.status == Status.FAILURE
    assert result.internal_error is False
    sync_port.send_add_log_entry.assert_not_called()
    assert datalayer.list_objects("CaseLedgerEntry") == []


_FOREIGN_CASE_ACTOR = "https://other.example.net/actors/case-actor"


def _tick_with_blackboard(
    tree: Behaviour | DeclineForeignLedgerCommitNode,
    datalayer: SqliteDataLayer,
    actor_id: str,
    sync_port: MagicMock,
) -> None:
    """Tick *tree* with the blackboard written directly, bypassing BTBridge.

    ``BTBridge`` already refuses a foreign executing actor before any tree
    ticks (BT-05-005), so reaching the guard as one needs the blackboard set
    by hand — the shape of a node that misused it.
    """
    blackboard = py_trees.blackboard.Client(name="ForeignCommitTest")
    for key, value in (
        ("datalayer", datalayer),
        ("actor_id", actor_id),
        ("sync_port", sync_port),
    ):
        blackboard.register_key(key=key, access=py_trees.common.Access.WRITE)
        setattr(blackboard, key, value)
    bt = py_trees.trees.BehaviourTree(root=tree)
    bt.setup()
    try:
        bt.tick()
    finally:
        for key in ("datalayer", "actor_id", "sync_port"):
            py_trees.blackboard.Blackboard.storage.pop(f"/{key}", None)


@pytest.mark.spec("BT-05-006")
@pytest.mark.spec("CLP-08-005")
@pytest.mark.spec("CLP-10-014")
@pytest.mark.spec("CLP-10-035")
def test_commit_tree_raises_for_a_foreign_ledger(
    datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """A commit as an actor this store does not host raises, writing nothing.

    This was the post-handoff shape from #2626: the case owner emitted as a
    CaseActor on another container, and the commit declined silently while a
    ``cc:`` copy carried the activity to the real log.  ADR-0109 retired both:
    no sanctioned path executes a tree as an unhosted actor, so the guard
    raises (CLP-10-035), before the port guard, the persist or the fan-out.
    """
    sync_port = MagicMock(spec=SyncActivityPort)
    tree = seeded_commit_tree(
        case_id=CASE_ID,
        object_id="https://example.org/activities/act-remote",
        semantic_type="invite_actor_to_case",
        payload_snapshot=_canonical_note_snapshot(
            PEER_ID, "https://example.org/notes/note-remote"
        ),
    )

    with pytest.raises(VultronUnhostedActorError):
        _tick_with_blackboard(tree, datalayer, _FOREIGN_CASE_ACTOR, sync_port)

    assert list(datalayer.list_objects("CaseLedgerEntry")) == []
    sync_port.send_add_log_entry.assert_not_called()


@pytest.mark.spec("CLP-10-014")
def test_commit_tree_as_a_foreign_actor_is_an_internal_error(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """Through the bridge the refusal is an internal error, still writing nothing."""
    sync_port = MagicMock(spec=SyncActivityPort)
    tree = seeded_commit_tree(
        case_id=CASE_ID,
        object_id="https://example.org/activities/act-remote",
        semantic_type="invite_actor_to_case",
    )

    result = run_tree(
        bridge, tree=tree, actor_id=_FOREIGN_CASE_ACTOR, sync_port=sync_port
    )

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert list(datalayer.list_objects("CaseLedgerEntry")) == []
    sync_port.send_add_log_entry.assert_not_called()


@pytest.mark.spec("BT-05-006")
@pytest.mark.spec("CLP-10-014")
@pytest.mark.parametrize(
    "actor_id",
    [
        # This store's own actor, and a CaseActor co-hosted with it: the bridge
        # can hand the tree that actor's store, so the mint is this store's to
        # make and the guard stands aside.
        OWNER_ACTOR_ID,
        "https://example.org/actors/case-actor",
    ],
)
def test_ledger_store_guard_stands_aside_for_a_hosted_actor(
    bridge: BTBridge, actor_id: str
) -> None:
    """SUCCESS means "this store holds the log — go commit"."""
    result = run_tree(
        bridge,
        tree=DeclineForeignLedgerCommitNode(name="Guard"),
        actor_id=actor_id,
    )

    assert result.status == Status.SUCCESS


@pytest.mark.spec("CLP-10-014")
def test_ledger_store_guard_raises_for_a_foreign_actor(
    datalayer: SqliteDataLayer,
) -> None:
    """The guard itself is the fail-fast invariant, not a decline."""
    with pytest.raises(VultronUnhostedActorError):
        _tick_with_blackboard(
            DeclineForeignLedgerCommitNode(name="Guard"),
            datalayer,
            _FOREIGN_CASE_ACTOR,
            MagicMock(spec=SyncActivityPort),
        )


@pytest.mark.spec("SYNC-10-001")
@pytest.mark.spec("SYNC-10-002")
def test_commit_tree_blocked_when_ledger_has_gap(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """CommitLogEntryBT MUST NOT mint a new entry when the committed prefix has a gap.

    Simulates a post-restart scenario where the DataLayer contains entries
    0 and 2 but is missing entry 1, leaving a gap in the hash-chain prefix.
    CheckLedgerFreshnessNode returns FAILURE and no new entry is persisted.
    """
    entry0 = _make_entry(0, case_obj.genesis_hash)
    datalayer.save(entry0)
    # Skip index 1 — create a gap by writing entry 2 with a fabricated prev hash.
    entry2 = _make_entry(2, _ZERO_HASH)
    datalayer.save(entry2)

    sync_port = MagicMock(spec=SyncActivityPort)
    tree = seeded_commit_tree(
        case_id=CASE_ID,
        object_id="https://example.org/activities/act-gap",
        semantic_type="case_updated",
    )

    result = run_tree(
        bridge,
        tree=tree,
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
    )

    assert result.status == Status.FAILURE
    # No new entry was appended; still just entries 0 and 2.
    entries = sorted(
        _stored_entries(datalayer),
        key=lambda e: e.log_index,
    )
    assert len(entries) == 2
    sync_port.send_add_log_entry.assert_not_called()


# ---------------------------------------------------------------------------
# One fixed subtree, its entry read from the blackboard (BT-25-003, #6551)
# ---------------------------------------------------------------------------


def _note_entry(n: int) -> LedgerEntryToCommit:
    return LedgerEntryToCommit(
        case_id=CASE_ID,
        object_id=f"https://example.org/activities/loop-{n}",
        semantic_type="add_note_to_case",
        payload_snapshot=_canonical_note_snapshot(
            PEER_ID, f"https://example.org/notes/loop-{n}"
        ),
    )


@pytest.mark.spec("BT-25-003")
def test_one_built_subtree_records_each_entry_under_its_own_index(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The subtree is built once and handed two entries in turn.

    A work-list loop writes each entry to the key the subtree reads, so one
    subtree commits both, each under its own index, with nothing of the
    first entry baked into the second commit.
    """
    first, second = _note_entry(1), _note_entry(2)
    tree = WorkListLoop(
        create_commit_log_entry_tree(),
        work_list_key="entries_to_commit",
        item_key=LEDGER_ENTRY_TO_COMMIT_KEY,
    )

    result = run_tree(
        bridge,
        tree=tree,
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
        entries_to_commit=[first, second],
    )

    assert result.status == Status.SUCCESS
    entries = sorted(_stored_entries(datalayer), key=lambda e: e.log_index)
    assert [(e.log_index, e.log_object_id) for e in entries] == [
        (0, first.object_id),
        (1, second.object_id),
    ]
    assert entries[1].prev_log_hash == entries[0].entry_hash
    assert entries[0].payload_snapshot == first.payload_snapshot
    assert entries[1].payload_snapshot == second.payload_snapshot


@pytest.mark.spec("BT-25-003")
def test_the_subtree_with_no_entry_is_a_wiring_fault(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """A commit no node handed an entry raises; it is never a refusal."""
    result = run_tree(
        bridge,
        tree=create_commit_log_entry_tree(),
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.internal_error is True
    assert LEDGER_ENTRY_TO_COMMIT_KEY in (result.feedback_message or "")
    assert datalayer.list_objects("CaseLedgerEntry") == []


@pytest.mark.spec("CM-23-002")
def test_an_entry_that_waives_freshness_commits_over_a_gapped_prefix(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The freshness choice is the entry's: a waiving entry is not blocked."""
    datalayer.save(_make_entry(0, case_obj.genesis_hash))
    datalayer.save(_make_entry(2, _ZERO_HASH))

    result = run_tree(
        bridge,
        tree=seeded_commit_tree(
            case_id=CASE_ID,
            object_id="https://example.org/activities/act-closure",
            semantic_type="case_updated",
            payload_snapshot=_canonical_note_snapshot(
                PEER_ID, "https://example.org/notes/closure"
            ),
            check_freshness=False,
        ),
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.status == Status.SUCCESS
    assert len(_stored_entries(datalayer)) == 3


@pytest.mark.spec("BT-25-003")
def test_the_subtree_puts_back_the_act_keys_it_seeds(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The act's own ``/case_id`` reaches the node after the commit.

    The subtree seeds the entry's case for its own tick, puts the act's back
    when it ends, and consumes the entry.
    """
    seen: dict[str, object] = {}

    class _Read(py_trees.behaviour.Behaviour):
        def update(self) -> Status:
            storage = py_trees.blackboard.Blackboard.storage
            seen["case_id"] = storage.get("/case_id")
            seen["entry"] = storage.get(f"/{LEDGER_ENTRY_TO_COMMIT_KEY}")
            return Status.SUCCESS

    tree = py_trees.composites.Sequence(
        name="Act",
        memory=False,
        children=[
            seeded_commit_tree(**_note_entry(3).model_dump()),
            _Read(name="Read"),
        ],
    )

    result = run_tree(
        bridge,
        tree=tree,
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
        case_id="https://example.org/cases/the-act-s-own",
    )

    assert result.status == Status.SUCCESS
    assert seen == {
        "case_id": "https://example.org/cases/the-act-s-own",
        "entry": None,
    }


class _AuthorNode(ComposesLedgerCommit):
    """Queue an activity, then commit its entry as the node's child."""

    def __init__(self, entry: LedgerEntryToCommit) -> None:
        super().__init__(name="Author")
        self._entry = entry

    def update(self) -> Status:
        assert self.datalayer is not None
        cast(SqliteDataLayer, self.datalayer).outbox_append(
            self._entry.object_id
        )
        self._publish_entry(self._entry)
        return Status.SUCCESS


@pytest.mark.spec("SYNC-09-002", "OX-06-002")
def test_a_composed_commit_whose_fan_out_fails_takes_the_act_back(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed fan-out takes back the entry and the send it records.

    Composed as the act's child, the commit is still one transaction with
    its announcements, so ``FanOutLogEntryNode``'s recorded-entry skip stays
    safe; and the node's refusal rolls back the activity it queued, so a
    redelivery rebuilds both (SYNC-09-002).
    """

    def _undecidable(*_args: object, **_kwargs: object) -> object:
        raise VultronNotFoundError("VulnerabilityCase", CASE_ID)

    monkeypatch.setattr(
        "vultron.core.behaviors.sync.nodes.fanout.backfill_admitted_peers",
        _undecidable,
    )
    sync_port = MagicMock(spec=SyncActivityPort)

    result = run_tree(
        bridge,
        tree=_AuthorNode(_note_entry(4)),
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
    )

    assert result.status == Status.FAILURE
    assert "VultronLedgerCommitRefusedError" in (result.feedback_message or "")
    sync_port.send_add_log_entry.assert_not_called()
    assert datalayer.list_objects("CaseLedgerEntry") == []
    assert datalayer.outbox_list() == []


@pytest.mark.spec("BT-25-001")
def test_a_composed_commit_with_no_sync_port_is_the_act_s_internal_error(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The commit runs in the act's tree, so its raise is the act's own."""
    result = run_tree(
        bridge, tree=_AuthorNode(_note_entry(5)), actor_id=OWNER_ACTOR_ID
    )

    assert result.internal_error is True
    assert "sync_port" in (result.feedback_message or "")
    assert datalayer.list_objects("CaseLedgerEntry") == []
    assert datalayer.outbox_list() == []


class _AuthorThenFailNode(_AuthorNode):
    """Commit the entry, then fail the step that follows the commit."""

    def _after_commit(self) -> Status:
        return Status.FAILURE


@pytest.mark.spec("SYNC-09-002")
def test_a_failed_step_after_the_commit_takes_the_entry_back(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """An entry whose effects failed does not stand (ADR-0146)."""
    result = run_tree(
        bridge,
        tree=_AuthorThenFailNode(_note_entry(6)),
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.status == Status.FAILURE
    assert result.internal_error is False
    assert datalayer.list_objects("CaseLedgerEntry") == []
    assert datalayer.outbox_list() == []


class _PublishTwiceNode(_AuthorNode):
    def update(self) -> Status:
        self._publish_entry(self._entry)
        self._publish_entry(_note_entry(8))
        return Status.SUCCESS


@pytest.mark.spec("BT-25-008")
def test_a_second_entry_in_one_tick_is_a_wiring_fault(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """A composed commit records one entry; a second would replace it."""
    result = run_tree(
        bridge,
        tree=_PublishTwiceNode(_note_entry(7)),
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.internal_error is True
    assert "second entry" in (result.feedback_message or "")
    assert datalayer.list_objects("CaseLedgerEntry") == []


@pytest.mark.spec("BT-25-008")
def test_a_wrong_typed_held_entry_is_a_wiring_fault() -> None:
    """Only a ``LedgerEntryToCommit`` may sit on ``/ledger_entry_to_commit``."""
    storage = py_trees.blackboard.Blackboard.storage
    storage[f"/{LEDGER_ENTRY_TO_COMMIT_KEY}"] = {"case_id": CASE_ID}
    try:
        with pytest.raises(
            VultronWiringError, match="not a LedgerEntryToCommit"
        ):
            held_ledger_entry()
    finally:
        consume_ledger_entry()


@pytest.mark.spec("BT-13-001")
def test_a_refused_composed_commit_names_the_ledger_s_reason(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The refusal carries the failing leaf's reason, not a stock phrase."""
    datalayer.save(_make_entry(0, case_obj.genesis_hash))
    datalayer.save(_make_entry(2, _ZERO_HASH))

    result = run_tree(
        bridge,
        tree=_AuthorNode(_note_entry(9)),
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    message = result.feedback_message or ""
    assert "VultronLedgerCommitRefusedError" in message
    # The freshness gate carries no message, so its class name is the reason.
    assert "CheckEntryFreshnessNode" in message
    assert "the ledger refused the entry" not in message
    assert datalayer.outbox_list() == []


class _OwnRefusalAuthorNode(_AuthorNode):
    """An author whose refusal is a plain FAILURE with its own message."""

    def _on_commit_refused(self, reason: str) -> Status:
        self.feedback_message = f"author declined: {reason}"
        return Status.FAILURE


@pytest.mark.spec("BT-13-001")
def test_an_override_s_refusal_message_is_the_reported_reason(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The failure walk stops at the node, so its own message is reported.

    The received runner names a refusal by walking the failed nodes
    (``BTBridge.get_failure_reason``); the refused commit child must not
    carry that walk past the node to the inner leaf.
    """
    datalayer.save(_make_entry(0, case_obj.genesis_hash))
    datalayer.save(_make_entry(2, _ZERO_HASH))
    node = _OwnRefusalAuthorNode(_note_entry(9))

    result = run_tree(
        bridge,
        tree=node,
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
    )

    assert result.status == Status.FAILURE
    reason = BTBridge.get_failure_reason(node)
    assert reason.startswith("author declined: ")
    assert "CheckEntryFreshnessNode" in reason
    assert datalayer.outbox_list() == []
