#!/usr/bin/env python
"""Unit tests for sync replay and fan-out nodes."""

from datetime import UTC, datetime
from typing import cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BlackboardKeyProbe
from test.core.behaviors.sync.nodes.conftest import (
    CASE_ID,
    OWNER_ACTOR_ID,
    PARTICIPANT_ACTOR_ID,
    _make_entry,
)
from test.support.act_runner import run_tree
from test.support.objects import authored_at, make, with_times
from test.support.received import extract_stamped, peer_position
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.core.behaviors import act_keys
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.sync.nodes import (
    CollectAndSortCaseLedgerEntriesNode,
    CollectLogEntryRecipientsNode,
    FanOutLogEntryNode,
    FindCaseActorNode,
    FindDivergenceIndexNode,
    LogEntryCommittedBeforeNode,
    ReplayMissingEntriesNode,
    SendLogEntryToEachNode,
    SendMissingEntriesNode,
)
from vultron.core.behaviors.sync.nodes.replay_case import CaseNamedReplayNode
from vultron.core.behaviors.sync.nodes.replay_guard import (
    read_replication_state,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import compute_genesis_hash
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.sync import RejectLogEntryReceivedEvent
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import reject_log_entry_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry as WireCaseLedgerEntry,
)

_ZERO_HASH: str = "0" * 64  # arbitrary hash for test chains
_GENESIS_HASH: str = compute_genesis_hash(
    CASE_ID, datetime(2024, 1, 1, tzinfo=UTC), OWNER_ACTOR_ID
)


def _make_reject_event(
    *, tail_hash: str, entry_log_index: int = 1
) -> RejectLogEntryReceivedEvent:
    prev_hash = _ZERO_HASH if entry_log_index == 0 else "deadbeef" * 8
    entry = _make_entry(entry_log_index, prev_hash)
    wire_entry = WireCaseLedgerEntry.model_validate(
        with_times(WireCaseLedgerEntry, entry.model_dump(mode="json"))
    )
    activity = reject_log_entry_activity(
        entry=wire_entry,
        ledger_position=peer_position(tail_hash),
        actor=PARTICIPANT_ACTOR_ID,
        to=[OWNER_ACTOR_ID],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    return cast(RejectLogEntryReceivedEvent, extract_stamped(activity))


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    """The owner's own store: replay runs as the owner (OWNER_ACTOR_ID).

    Shadows the package fixture, which is the participant's store.
    """
    return SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER_ACTOR_ID)


@pytest.fixture
def case_actor(datalayer: SqliteDataLayer) -> VultronService:
    """The CASE_MANAGER the replay sends as: the store's own actor.

    Shadows the package fixture, whose actor has a minted id.  A replay's
    Announce is signed by its sender, and an outbox signs only its own
    actor's activities (SIG-05-004), so the sender is the store's owner.
    """
    actor = make(
        VultronService, id_=OWNER_ACTOR_ID, name="Case Actor", context=CASE_ID
    )
    datalayer.create(actor)
    return actor


@pytest.fixture
def case_obj(datalayer: SqliteDataLayer) -> VulnerabilityCase:
    """A case that seats the replaying peer as a joined participant.

    Shadows the package fixture: replay is case content, so a peer outside
    the roster is refused (CM-10-004).
    """
    participant = make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/reporter",
        attributed_to=PARTICIPANT_ACTOR_ID,
        context=CASE_ID,
    )
    datalayer.create(participant)
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    case.add_participant(participant)
    datalayer.save(case)
    return case


@pytest.mark.spec("SYNC-03-002")
def test_replay_missing_entries_node_is_sequence_with_named_leaf_nodes() -> (
    None
):
    tree = ReplayMissingEntriesNode(name="ReplayMissingEntries")
    assert isinstance(tree, py_trees.composites.Sequence)
    assert len(tree.children) == 3
    assert isinstance(tree.children[0], CollectAndSortCaseLedgerEntriesNode)
    assert isinstance(tree.children[1], FindDivergenceIndexNode)
    assert isinstance(tree.children[2], SendMissingEntriesNode)


@pytest.mark.spec("SYNC-03-002")
def test_send_missing_entries_node_replays_entries_after_divergence(
    bridge: BTBridge, case_actor: VultronService, case_obj: VulnerabilityCase
) -> None:
    first_entry = _make_entry(0)
    second_entry = _make_entry(1, first_entry.entry_hash)
    sync_port = MagicMock(spec=SyncActivityPort)

    result = run_tree(
        bridge,
        tree=SendMissingEntriesNode(name="SendMissingEntries"),
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
        case_actor_id=case_actor.id_,
        replay_case_id=second_entry.context,
        replay_peer_id=PARTICIPANT_ACTOR_ID,
        replay_case_ledger_entries=[first_entry, second_entry],
        replay_from_index=0,
    )

    assert result.status == Status.SUCCESS
    sync_port.send_add_log_entry.assert_called_once()
    kwargs = sync_port.send_add_log_entry.call_args.kwargs
    assert kwargs["entry"].id_ == second_entry.id_
    assert kwargs["actor_id"] == case_actor.id_
    assert kwargs["to"] == [PARTICIPANT_ACTOR_ID]


@pytest.mark.spec("SYNC-15-003")
@pytest.mark.spec("CS-13-002")
def test_send_missing_entries_node_stamps_the_replay_with_the_acts_instant(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_obj: VulnerabilityCase,
) -> None:
    """The replay record carries the act's instant, not a clock read."""
    first_entry = _make_entry(0)
    second_entry = _make_entry(1, first_entry.entry_hash)
    at = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)

    result = run_tree(
        bridge,
        tree=SendMissingEntriesNode(name="SendMissingEntries"),
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
        case_actor_id=case_actor.id_,
        replay_case_id=second_entry.context,
        replay_peer_id=PARTICIPANT_ACTOR_ID,
        replay_case_ledger_entries=[first_entry, second_entry],
        replay_from_index=0,
        at=at,
    )

    assert result.status == Status.SUCCESS
    state = read_replication_state(
        datalayer, case_id=CASE_ID, peer_id=PARTICIPANT_ACTOR_ID
    )
    assert state is not None
    assert state.last_replayed_at == at
    assert state.updated_at == at


#: A CASE_MANAGER that is deliberately *not* the store owner or the executing
#: actor.  When all three collapse onto one id, publishing ``self.actor_id``
#: instead of resolving the role passes every assertion here — verified by
#: mutation, 34 tests stayed green — so the role resolution ADR-0088 introduces
#: would be untested.
MANAGER_ACTOR_ID = "https://example.org/actors/the-case-manager"


def _seed_case_with_manager(
    datalayer: SqliteDataLayer, manager_actor_id: str
) -> None:
    """Seed a case whose CASE_MANAGER is *manager_actor_id*."""
    participant = make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/manager",
        attributed_to=manager_actor_id,
        context=CASE_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    datalayer.create(participant)
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    case.add_participant(participant)
    datalayer.save(case)


class TestFindCaseActorNode:
    """``FindCaseActorNode`` resolves an *address* from the role (ADR-0088).

    It publishes ``case_actor_id`` for the downstream announce/replay nodes and
    ``case_id`` for later nodes.  It does not decide authority — that is the
    factory's CASE_MANAGER gate in ``create_reject_log_entry_tree``
    (ARCH-24-005).
    """

    @pytest.mark.spec("ARCH-24-001")
    @pytest.mark.spec("CM-02-011")
    def test_resolves_the_case_manager_and_publishes_both_outputs(
        self, bridge: BTBridge, datalayer: SqliteDataLayer
    ) -> None:
        _seed_case_with_manager(datalayer, MANAGER_ACTOR_ID)
        event = _make_reject_event(tail_hash="")

        # Read the outputs from a *sibling*, which is where the real
        # downstream reader sits, rather than off the blackboard after the
        # run: ``case_id`` is execution-scoped, so the bridge restores it at
        # the boundary and a post-run read sees nothing.  Asserting from
        # inside the execution is also the stronger claim — it is the moment
        # the announce node actually reads.
        seen: dict[str, object] = {}
        storage = py_trees.blackboard.Blackboard.storage

        class _ReadSiblingOutputs(py_trees.behaviour.Behaviour):
            def update(self) -> Status:
                seen["case_actor_id"] = storage.get("/case_actor_id")
                seen["case_id"] = storage.get("/case_id")
                return Status.SUCCESS

        result = run_tree(
            bridge,
            tree=py_trees.composites.Sequence(
                name="FindThenRead",
                memory=False,
                children=[
                    FindCaseActorNode(name="FindCaseActor"),
                    _ReadSiblingOutputs(name="ReadSiblingOutputs"),
                ],
            ),
            actor_id=OWNER_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.SUCCESS
        assert seen["case_actor_id"] == MANAGER_ACTOR_ID
        # The role gate downstream reads this; without it the guard's selector
        # silently took its skip branch and the announce never fired.
        assert seen["case_id"] == CASE_ID

    @pytest.mark.spec("CM-02-012")
    def test_resolves_without_any_service_object_carrying_context(
        self, bridge: BTBridge, datalayer: SqliteDataLayer
    ) -> None:
        """The bootstrap window the retired ``Service`` scan could not answer in.

        ADR-0041 writes the CaseActor ``Service`` with no ``context``, so a
        ``context == case_id`` scan found nothing here and the node failed.

        ``execute_with_setup`` now manages ``/case_actor_id`` in its fixed
        ``managed_keys`` list, so the value is verified via an in-tree probe
        rather than reading the blackboard after execution (#5803).
        """
        _seed_case_with_manager(datalayer, MANAGER_ACTOR_ID)
        datalayer.create(
            make(VultronService, id_=MANAGER_ACTOR_ID, name="CaseActor")
        )
        event = _make_reject_event(tail_hash="")

        tree, probe = BlackboardKeyProbe.after(
            FindCaseActorNode(name="FindCaseActor"), "case_actor_id"
        )
        result = run_tree(
            bridge,
            tree=tree,
            actor_id=OWNER_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.SUCCESS
        assert probe.value == MANAGER_ACTOR_ID
        assert "/case_actor_id" not in py_trees.blackboard.Blackboard.storage

    @pytest.mark.spec("ARCH-24-004")
    def test_an_unrelated_service_object_is_not_borrowed_as_the_address(
        self, bridge: BTBridge, datalayer: SqliteDataLayer
    ) -> None:
        """The retired helper returned *the first arbitrary Service* on a miss.

        That fallback made a failed lookup indistinguishable from a successful
        one: the node reported SUCCESS and published a plausible-looking address
        belonging to some other case entirely.  With no CASE_MANAGER on the
        roster the honest answer is FAILURE.
        """
        datalayer.create(
            make(
                VultronService,
                id_="https://example.org/actors/some-other-case-actor",
                name="Unrelated CaseActor",
                context="https://example.org/cases/a-different-case",
            )
        )
        datalayer.save(
            make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
        )
        event = _make_reject_event(tail_hash="")

        result = run_tree(
            bridge,
            tree=FindCaseActorNode(name="FindCaseActor"),
            actor_id=OWNER_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.FAILURE
        # The node has three FAILURE paths and a bare status assertion cannot
        # tell them apart: deleting the case seeding above still left this test
        # green, satisfied by the case-absent branch instead of the branch it
        # names.  `_require_case` sets a canonical feedback_message; the
        # no-CASE_MANAGER path does not, so its absence pins the right branch.
        assert "not found in DataLayer" not in result.feedback_message

    def test_fails_when_the_case_is_absent_from_this_store(
        self, bridge: BTBridge, datalayer: SqliteDataLayer
    ) -> None:
        """Regime 1 (ADR-0087): a peer asking us to replay a log we do not hold.

        Distinguished from the no-CASE_MANAGER failure by the canonical
        `_require_case` feedback message.
        """
        event = _make_reject_event(tail_hash="")

        result = run_tree(
            bridge,
            tree=FindCaseActorNode(name="FindCaseActor"),
            actor_id=OWNER_ACTOR_ID,
            activity=event,
        )

        assert result.status == Status.FAILURE
        assert "not found in DataLayer" in result.feedback_message


@pytest.mark.spec("SYNC-03-002")
def test_collect_and_find_replay_context_writes_blackboard(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    first_entry = _make_entry(0)
    second_entry = _make_entry(1, first_entry.entry_hash)
    datalayer.save(second_entry)
    datalayer.save(first_entry)
    event = _make_reject_event(tail_hash=first_entry.entry_hash)

    collect, entries_probe = BlackboardKeyProbe.after(
        CollectAndSortCaseLedgerEntriesNode(
            name="CollectAndSortCaseLedgerEntries"
        ),
        "/replay_case_ledger_entries",
    )
    collect, peer_probe = BlackboardKeyProbe.after(collect, "/replay_peer_id")
    collect_result = run_tree(
        bridge, tree=collect, actor_id=OWNER_ACTOR_ID, activity=event
    )

    assert collect_result.status == Status.SUCCESS
    replay_entries = entries_probe.value
    assert replay_entries is not None
    assert [entry.log_index for entry in replay_entries] == [0, 1]
    assert peer_probe.value == PARTICIPANT_ACTOR_ID

    find, index_probe = BlackboardKeyProbe.after(
        FindDivergenceIndexNode(name="FindDivergenceIndex"),
        "/replay_from_index",
    )
    find_result = run_tree(
        bridge,
        tree=find,
        actor_id=OWNER_ACTOR_ID,
        activity=event,
        replay_case_ledger_entries=replay_entries,
    )

    assert find_result.status == Status.SUCCESS
    assert index_probe.value == 0


@pytest.mark.spec("SYNC-02-001")
@pytest.mark.spec("SYNC-02-003")
def test_fanout_log_entry_node_announces_only_an_entry_newly_recorded() -> (
    None
):
    """The fan-out is skipped for an entry its commit found recorded (#5047).

    Otherwise it collects the recipients, then sends to each.
    """
    tree = FanOutLogEntryNode(name="FanOutLogEntry")
    assert isinstance(tree, py_trees.composites.Selector)
    skip, announce = tree.children
    assert isinstance(skip, LogEntryCommittedBeforeNode)
    assert isinstance(announce, py_trees.composites.Sequence)
    assert len(announce.children) == 2
    assert isinstance(announce.children[0], CollectLogEntryRecipientsNode)
    assert isinstance(announce.children[1], SendLogEntryToEachNode)


@pytest.mark.spec("SYNC-03-002")
def test_replay_missing_entries_node_replays_from_divergence(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_obj: VulnerabilityCase,
) -> None:
    first_entry = _make_entry(0)
    second_entry = _make_entry(1, first_entry.entry_hash)
    datalayer.save(first_entry)
    datalayer.save(second_entry)
    event = _make_reject_event(tail_hash=first_entry.entry_hash)
    sync_port = MagicMock(spec=SyncActivityPort)

    result = run_tree(
        bridge,
        tree=ReplayMissingEntriesNode(name="ReplayMissingEntries"),
        actor_id=OWNER_ACTOR_ID,
        activity=event,
        case_actor_id=case_actor.id_,
        sync_port=sync_port,
    )

    assert result.status == Status.SUCCESS
    sync_port.send_add_log_entry.assert_called_once()
    kwargs = sync_port.send_add_log_entry.call_args.kwargs
    assert kwargs["entry"].id_ == second_entry.id_
    assert kwargs["actor_id"] == case_actor.id_
    assert kwargs["to"] == [PARTICIPANT_ACTOR_ID]


def _seed_owner_and_participant_case(datalayer: SqliteDataLayer) -> None:
    """Seed a case whose only peer of the owner is the participant."""
    case_obj = make(
        VulnerabilityCase,
        id_=CASE_ID,
        attributed_to=OWNER_ACTOR_ID,
        actor_participant_index={
            OWNER_ACTOR_ID: f"{CASE_ID}/participants/vendor",
            PARTICIPANT_ACTOR_ID: f"{CASE_ID}/participants/reporter",
        },
    )
    for actor_id, pid in case_obj.actor_participant_index.items():
        datalayer.save(
            make(
                CaseParticipant,
                id_=pid,
                attributed_to=actor_id,
                context=CASE_ID,
            )
        )
    datalayer.save(case_obj)


@pytest.mark.spec("SYNC-02-001")
@pytest.mark.spec("SYNC-02-003")
def test_fanout_log_entry_node_sends_to_active_participants(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    _seed_owner_and_participant_case(datalayer)
    entry = _make_entry(0)
    sync_port = MagicMock(spec=SyncActivityPort)

    result = run_tree(
        bridge,
        tree=with_act_keys(
            FanOutLogEntryNode(name="FanOutLogEntry"),
            {act_keys.CASE_ID: CASE_ID},
        ),
        actor_id=OWNER_ACTOR_ID,
        log_entry=entry,
        sync_port=sync_port,
    )

    assert result.status == Status.SUCCESS
    sync_port.send_add_log_entry.assert_called_once()
    kwargs = sync_port.send_add_log_entry.call_args.kwargs
    assert kwargs["entry"].id_ == entry.id_
    assert kwargs["actor_id"] == OWNER_ACTOR_ID
    assert kwargs["to"] == [PARTICIPANT_ACTOR_ID]


@pytest.mark.spec("SYNC-02-003")
@pytest.mark.spec("BT-14-001")
def test_fanout_log_entry_node_without_sync_port_is_a_wiring_fault(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """No port is a wiring fault, never a silent SUCCESS (#4113).

    The close-case tree runs this node outside the commit tree, so its own
    check is the only guard on that path.
    """
    _seed_owner_and_participant_case(datalayer)

    result = run_tree(
        bridge,
        tree=with_act_keys(
            FanOutLogEntryNode(name="FanOutLogEntry"),
            {act_keys.CASE_ID: CASE_ID},
        ),
        actor_id=OWNER_ACTOR_ID,
        log_entry=_make_entry(0),
    )

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "sync_port" in result.feedback_message
    assert datalayer.outbox_list() == []


# ---------------------------------------------------------------------------
# SYNC-15-012: a replay does not re-queue an Announce the outbox still holds
# ---------------------------------------------------------------------------


def _adapter(datalayer: SqliteDataLayer) -> SyncActivityAdapter:
    from vultron.adapters.driven.sync_activity_adapter import (
        SyncActivityAdapter,
    )

    return SyncActivityAdapter(datalayer)


def _queued_announces(
    datalayer: SqliteDataLayer,
) -> list[tuple[str, list[str]]]:
    """``(entry id, recipients)`` for every ledger Add row in the outbox, in order."""
    rows = []
    for activity_id in datalayer.outbox_list():
        activity = datalayer.read(activity_id)
        assert isinstance(activity, as_Add)
        assert isinstance(activity.object_, CaseLedgerEntry)
        assert isinstance(activity.to, list)
        rows.append((activity.object_.id_, [str(r) for r in activity.to]))
    return rows


def _replay(
    bridge: BTBridge,
    case_actor: VultronService,
    sync_port: SyncActivityAdapter,
    entries: list[CaseLedgerEntry],
    *,
    from_index: int,
) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=SendMissingEntriesNode(name="SendMissingEntries"),
        actor_id=OWNER_ACTOR_ID,
        sync_port=sync_port,
        case_actor_id=case_actor.id_,
        replay_case_id=entries[-1].context,
        replay_peer_id=PARTICIPANT_ACTOR_ID,
        replay_case_ledger_entries=entries,
        replay_from_index=from_index,
    )


@pytest.mark.spec("SYNC-15-012")
def test_replay_skips_entries_whose_announce_to_this_peer_is_still_queued(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_obj: VulnerabilityCase,
) -> None:
    """Only the entries not already pending for the peer are queued again.

    ``second`` is still in the outbox for the participant from an earlier
    replay; ``third`` is pending for a *different* peer, which says nothing
    about this one.  The replay queues ``third`` for the participant and
    nothing else — through the real sync adapter, which is where the outbox
    is consulted (DL-06-004), not in the node (DL-06-001).
    """
    first = _make_entry(0)
    second = _make_entry(1, first.entry_hash)
    third = _make_entry(2, second.entry_hash)
    adapter = _adapter(datalayer)
    adapter.send_add_log_entry(
        entry=second,
        actor_id=case_actor.id_,
        to=[PARTICIPANT_ACTOR_ID],
        at=authored_at(),
    )
    adapter.send_add_log_entry(
        entry=third,
        actor_id=case_actor.id_,
        to=["https://example.org/actors/other"],
        at=authored_at(),
    )
    before = _queued_announces(datalayer)

    result = _replay(
        bridge, case_actor, adapter, [first, second, third], from_index=0
    )

    assert result.status == Status.SUCCESS
    added = _queued_announces(datalayer)[len(before) :]
    assert added == [(third.id_, [PARTICIPANT_ACTOR_ID])]


@pytest.mark.spec("SYNC-15-012")
@pytest.mark.spec("SYNC-15-011")
def test_replay_that_is_wholly_pending_queues_nothing_and_records_no_position(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_obj: VulnerabilityCase,
) -> None:
    """When every entry is already queued, nothing is queued and no cooldown starts."""
    from vultron.core.behaviors.sync.nodes.replay_guard import (
        read_replication_state,
    )

    first = _make_entry(0)
    second = _make_entry(1, first.entry_hash)
    adapter = _adapter(datalayer)
    adapter.send_add_log_entry(
        entry=second,
        actor_id=case_actor.id_,
        to=[PARTICIPANT_ACTOR_ID],
        at=authored_at(),
    )
    before = _queued_announces(datalayer)

    result = _replay(
        bridge, case_actor, adapter, [first, second], from_index=0
    )

    assert result.status == Status.SUCCESS
    assert _queued_announces(datalayer) == before
    assert (
        read_replication_state(
            datalayer, case_id=first.context, peer_id=PARTICIPANT_ACTOR_ID
        )
        is None
    )


@pytest.mark.parametrize(
    "from_hash",
    [_GENESIS_HASH, "f" * 64],
    ids=["genesis-hash", "unrecognized-hash"],
)
@pytest.mark.spec("CLP-08-008")
def test_a_position_that_names_no_entry_replays_from_the_start(
    bridge: BTBridge, from_hash: str
) -> None:
    """The case's genesis hash and an unknown hash both replay the whole ledger.

    The genesis hash anchors the chain as the first entry's ``prevLogHash``
    and is no entry's own hash, so it names the position before the first
    entry.
    """
    first_entry = _make_entry(0, _GENESIS_HASH)
    second_entry = _make_entry(1, first_entry.entry_hash)
    assert from_hash not in {first_entry.entry_hash, second_entry.entry_hash}
    event = _make_reject_event(tail_hash=from_hash)

    tree, probe = BlackboardKeyProbe.after(
        FindDivergenceIndexNode(name="FindDivergenceIndex"),
        "/replay_from_index",
    )
    result = run_tree(
        bridge,
        tree=tree,
        actor_id=OWNER_ACTOR_ID,
        activity=event,
        replay_case_ledger_entries=[first_entry, second_entry],
    )

    assert result.status == Status.SUCCESS
    assert probe.value == -1


@pytest.mark.spec("BTND-01-008")
def test_a_case_named_replay_subclass_gets_the_case_port_and_binding() -> None:
    """The base adds the ``/case_id`` port, so no subclass can leave it out."""

    class _Replay(CaseNamedReplayNode, register=False):
        @classmethod
        def _replay_port_remappings(cls) -> dict[str, str]:
            return {"activity": "/activity"}

    assert "named_case_id" in _Replay.INPUT_PORTS
    assert _Replay._domain_port_remappings() == {
        "named_case_id": act_keys.CASE_ID.path,
        "activity": "/activity",
    }


@pytest.mark.spec("BTND-01-008")
def test_a_case_named_replay_subclass_may_not_replace_the_case_binding() -> (
    None
):
    with pytest.raises(TypeError, match="_replay_port_remappings"):

        class _Replay(CaseNamedReplayNode, register=False):
            @classmethod
            def _domain_port_remappings(cls) -> dict[str, str]:
                return {"activity": "/activity"}
