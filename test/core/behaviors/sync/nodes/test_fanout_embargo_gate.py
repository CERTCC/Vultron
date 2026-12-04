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
"""Ledger fan-out and replay apply the CM-10-004 embargo content gate (CM-10-005).

A participant that has not accepted the active embargo is sent no
``Add(CaseLedgerEntry)`` -- neither by fan-out nor by a Reject-driven
replay -- and its stream is paused from the first entry withheld, so that the
backfill which admits it starts there (CM-10-006). Embargo Invites are not
ledger fan-out and still reach it (CM-10-005).
"""

from typing import cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BlackboardKeyProbe
from test.core.behaviors.sync.nodes.conftest import (
    CASE_ID,
    _make_entry,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.objects import authored_at, with_times
from test.support.received import peer_position, received_event
from vultron.adapters.driven.datalayer_sqlite.datalayer import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.embargo.nodes import (
    CollectEmbargoInviteRecipientsNode,
)
from vultron.core.behaviors.sync.nodes import (
    AnnounceCaseOnGenesisRejectNode,
    FindCaseActorNode,
    SendMissingEntriesNode,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.behaviors.sync.nodes.embargo_pause import (
    embargo_paused_from_index,
)
from vultron.core.behaviors.sync.nodes.fanout import (
    CollectLogEntryRecipientsNode,
)
from vultron.core.behaviors.sync.reject_tree import (
    create_reject_log_entry_tree,
)
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.sync import RejectLogEntryReceivedEvent
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.core.use_cases.received.sync import (
    RejectLedgerEntryReceivedUseCase,
)
from vultron.wire.as2.factories import reject_log_entry_activity
from vultron.wire.as2.vocab.objects.case_ledger_entry import (
    as_CaseLedgerEntry as WireCaseLedgerEntry,
)

from ._embargo_gate_support import (
    MANAGER_ID,
    NON_SIGNATORY_ID,
    SIGNATORY_ID,
    accept_embargo,
    close,
    collect_recipients,
    collect_recipients_and_withheld,
    fan_out,
    manager_datalayer,
    paused_from,
    replay,
    seed_case,
    seed_ledger,
    sends,
)


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    """The CASE_MANAGER's store, shadowing the package's participant store."""
    return manager_datalayer()


_COLLECTORS = pytest.mark.parametrize(
    "node_cls", [CollectLogEntryRecipientsNode]
)


@pytest.mark.spec("CM-10-005")
@_COLLECTORS
def test_fanout_includes_non_signatory_without_active_embargo(
    bridge: BTBridge, datalayer: SqliteDataLayer, node_cls: type
) -> None:
    """Control: with no active embargo, the gate withholds nothing."""
    seed_case(datalayer, embargo_active=False)

    recipients = collect_recipients(bridge, node_cls)

    assert SIGNATORY_ID in recipients
    assert NON_SIGNATORY_ID in recipients


@pytest.mark.spec("CM-10-005")
@_COLLECTORS
def test_fanout_withholds_entries_from_non_signatory(
    bridge: BTBridge, datalayer: SqliteDataLayer, node_cls: type
) -> None:
    seed_case(datalayer, embargo_active=True)

    recipients, withheld = collect_recipients_and_withheld(bridge, node_cls)

    assert SIGNATORY_ID in recipients
    assert NON_SIGNATORY_ID not in recipients
    assert withheld == [NON_SIGNATORY_ID]


@pytest.mark.spec("CM-10-005")
def test_replay_sends_nothing_to_non_signatory(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """A paused participant's Reject must not replay the withheld entries."""
    seed_case(datalayer, embargo_active=True)
    first = _make_entry(0)
    second = _make_entry(1, first.entry_hash)
    sync_port = MagicMock(spec=SyncActivityPort)

    result = run_tree(
        bridge,
        tree=SendMissingEntriesNode(name="SendMissingEntries"),
        actor_id=MANAGER_ID,
        sync_port=sync_port,
        case_actor_id=MANAGER_ID,
        replay_case_id=second.context,
        replay_peer_id=NON_SIGNATORY_ID,
        replay_case_ledger_entries=[first, second],
        replay_from_index=0,
    )

    assert result.status == Status.SUCCESS
    sync_port.send_add_log_entry.assert_not_called()
    assert (
        embargo_paused_from_index(
            datalayer, case_id=CASE_ID, peer_id=NON_SIGNATORY_ID
        )
        == 1
    )


@pytest.mark.spec("CM-10-005")
@pytest.mark.spec("CM-10-006")
def test_fanout_pauses_a_withheld_peer_at_the_first_entry_withheld(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """A later withheld entry keeps the pause at the first one."""
    seed_case(datalayer, embargo_active=True)
    entries = seed_ledger(datalayer, 3)
    sync_port = MagicMock(spec=SyncActivityPort)

    fan_out(bridge, entries[1], sync_port)
    fan_out(bridge, entries[2], sync_port)

    assert all(NON_SIGNATORY_ID not in to for _, to in sends(sync_port))
    assert (
        embargo_paused_from_index(
            datalayer, case_id=CASE_ID, peer_id=NON_SIGNATORY_ID
        )
        == 1
    )


@pytest.mark.spec("CM-10-006")
def test_fanout_backfills_an_admitted_peer_before_the_new_entry(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """Once admitted, the peer gets every withheld entry in order, then the new one.

    The fan-out admission point: the state change precedes the commit whose
    fan-out notices it. Signatories get the new entry once, and the manager
    never mails itself.
    """
    seed_case(datalayer, embargo_active=True)
    entries = seed_ledger(datalayer, 4)
    sync_port = MagicMock(spec=SyncActivityPort)
    fan_out(bridge, entries[1], sync_port)
    fan_out(bridge, entries[2], sync_port)
    sync_port.reset_mock()

    accept_embargo(datalayer, NON_SIGNATORY_ID)
    fan_out(bridge, entries[3], sync_port)

    to_peer = [
        index for index, to in sends(sync_port) if to == [NON_SIGNATORY_ID]
    ]
    assert to_peer == [1, 2, 3]
    to_signatory = [
        index for index, to in sends(sync_port) if SIGNATORY_ID in to
    ]
    assert to_signatory == [3]
    assert all(MANAGER_ID not in to for _, to in sends(sync_port))
    assert paused_from(datalayer) is None


@pytest.mark.spec("CM-10-005")
@pytest.mark.spec("CM-10-006")
def test_fanout_does_not_backfill_a_closed_withheld_peer(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """The collector's RM.CLOSED filter must not read a withheld peer as admitted.

    The collector drops closed peers before it gates, so its withheld list
    never names one; the backfill decides the gate itself, and a closed peer
    is sent nothing further (CM-23-004).
    """
    seed_case(datalayer, embargo_active=True)
    entries = seed_ledger(datalayer, 3)
    sync_port = MagicMock(spec=SyncActivityPort)
    fan_out(bridge, entries[1], sync_port)
    close(datalayer, NON_SIGNATORY_ID)
    sync_port.reset_mock()

    fan_out(bridge, entries[2], sync_port)

    assert all(NON_SIGNATORY_ID not in to for _, to in sends(sync_port))
    assert paused_from(datalayer) == 1


@pytest.mark.spec("CM-10-005")
def test_an_admitted_replay_covering_the_pause_clears_it(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """Replay of the whole withheld suffix leaves nothing to backfill."""
    seed_case(datalayer, embargo_active=True)
    entries = seed_ledger(datalayer, 3)
    sync_port = MagicMock(spec=SyncActivityPort)
    fan_out(bridge, entries[1], sync_port)
    accept_embargo(datalayer, NON_SIGNATORY_ID)
    sync_port.reset_mock()

    result = run_tree(
        bridge,
        tree=SendMissingEntriesNode(name="SendMissingEntries"),
        actor_id=MANAGER_ID,
        sync_port=sync_port,
        case_actor_id=MANAGER_ID,
        replay_case_id=entries[2].context,
        replay_peer_id=NON_SIGNATORY_ID,
        replay_case_ledger_entries=entries,
        replay_from_index=0,
    )

    assert result.status == Status.SUCCESS
    assert [index for index, _ in sends(sync_port)] == [1, 2]
    assert (
        embargo_paused_from_index(
            datalayer, case_id=CASE_ID, peer_id=NON_SIGNATORY_ID
        )
        is None
    )


@pytest.mark.spec("CM-10-006")
def test_an_admitted_replay_past_the_pause_clears_it(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """A Reject reports a contiguous prefix, so entries below it are already held.

    The replay sends only the suffix past that prefix, and nothing withheld is
    left for a later backfill to send.
    """
    seed_case(datalayer, embargo_active=True)
    entries = seed_ledger(datalayer, 3)
    sync_port = MagicMock(spec=SyncActivityPort)
    fan_out(bridge, entries[1], sync_port)
    accept_embargo(datalayer, NON_SIGNATORY_ID)
    sync_port.reset_mock()

    result = replay(
        bridge,
        entries,
        peer_id=NON_SIGNATORY_ID,
        from_index=1,
        sync_port=sync_port,
    )

    assert result.status == Status.SUCCESS
    assert sends(sync_port) == [(2, [NON_SIGNATORY_ID])]
    assert paused_from(datalayer) is None


@pytest.mark.spec("CM-10-005")
def test_replay_for_an_unknown_case_fails_without_sending(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """Without the case the gate cannot be decided, so nothing is replayed."""
    entries = seed_ledger(datalayer, 2)
    sync_port = MagicMock(spec=SyncActivityPort)

    result = replay(
        bridge,
        entries,
        peer_id=NON_SIGNATORY_ID,
        from_index=0,
        sync_port=sync_port,
    )

    assert result.status == Status.FAILURE
    sync_port.send_add_log_entry.assert_not_called()


@pytest.mark.spec("CM-10-004")
@pytest.mark.spec("CM-10-005")
def test_genesis_reject_from_non_signatory_seeds_no_case(
    datalayer: SqliteDataLayer,
) -> None:
    """The case object is case content: a withheld peer's genesis Reject gets nothing."""
    seed_case(datalayer, embargo_active=True)
    (entry,) = seed_ledger(datalayer, 1)
    activity = reject_log_entry_activity(
        entry=WireCaseLedgerEntry.model_validate(
            with_times(WireCaseLedgerEntry, entry.model_dump(mode="json"))
        ),
        actor=NON_SIGNATORY_ID,
        to=[MANAGER_ID],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    event = cast(
        RejectLogEntryReceivedEvent, received_event(activity, at=datalayer)
    )
    sync_port = MagicMock(spec=SyncActivityPort)
    trigger_activity = MagicMock(spec=TriggerActivityPort)

    result = run_tree(
        BTBridge(
            datalayer=datalayer,
            sync_port=sync_port,
            trigger_activity=trigger_activity,
        ),
        tree=create_reject_log_entry_tree(
            CASE_ID,
            sender_rule=RejectLedgerEntryReceivedUseCase.sender_entitlement,
        ),
        actor_id=MANAGER_ID,
        activity=event,
        sync_port=sync_port,
    )

    # The sender guard (SYNC-03-005) now halts the tree before anything is
    # written or sent, so the withheld peer gets nothing.
    assert result.status == Status.FAILURE
    trigger_activity.announce_vulnerability_case.assert_not_called()
    sync_port.send_add_log_entry.assert_not_called()


@pytest.mark.spec("CM-10-004")
@pytest.mark.spec("CM-10-005")
@pytest.mark.spec("PCR-02-006")
def test_genesis_pre_seed_itself_withholds_case_from_non_signatory(
    datalayer: SqliteDataLayer,
) -> None:
    """The pre-seed gate holds on its own, behind the sender guard (defence in depth)."""
    seed_case(datalayer, embargo_active=True)
    (entry,) = seed_ledger(datalayer, 1)
    activity = reject_log_entry_activity(
        entry=WireCaseLedgerEntry.model_validate(
            with_times(WireCaseLedgerEntry, entry.model_dump(mode="json"))
        ),
        actor=NON_SIGNATORY_ID,
        to=[MANAGER_ID],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    event = cast(
        RejectLogEntryReceivedEvent, received_event(activity, at=datalayer)
    )
    sync_port = MagicMock(spec=SyncActivityPort)
    trigger_activity = MagicMock(spec=TriggerActivityPort)
    tree = py_trees.composites.Sequence(
        name="PreSeedWithoutSenderGuard",
        memory=False,
        children=[
            FindCaseActorNode(name="FindCaseActor"),
            AnnounceCaseOnGenesisRejectNode(
                name="AnnounceCaseOnGenesisReject"
            ),
        ],
    )

    result = run_tree(
        BTBridge(
            datalayer=datalayer,
            sync_port=sync_port,
            trigger_activity=trigger_activity,
        ),
        tree=tree,
        actor_id=MANAGER_ID,
        activity=event,
        sync_port=sync_port,
    )

    assert result.status == Status.SUCCESS
    trigger_activity.announce_vulnerability_case.assert_not_called()


@pytest.mark.spec("CM-10-008")
def test_embargo_invite_still_reaches_non_signatory(
    datalayer: SqliteDataLayer,
) -> None:
    """Embargo meta-protocol is not case content: the relayed Invite goes out."""
    seed_case(datalayer, embargo_active=True)

    tree, probe = BlackboardKeyProbe.after(
        CollectEmbargoInviteRecipientsNode(case_id=CASE_ID),
        "/embargo_invite_recipients",
    )
    result = run_tree(
        BTBridge(
            datalayer=datalayer,
            trigger_activity=MagicMock(spec=TriggerActivityPort),
        ),
        tree=tree,
        actor_id=MANAGER_ID,
        embargo_proposer_id=SIGNATORY_ID,
    )

    assert result.status == Status.SUCCESS
    assert NON_SIGNATORY_ID in probe.value


def _remove(datalayer: SqliteDataLayer, actor_id: str) -> None:
    """Record the removal fact on *actor_id*'s participant (CM-31-001)."""
    participant = datalayer.read(f"{actor_id}/participant")
    assert isinstance(participant, CaseParticipant)
    participant.removal_activity = f"{CASE_ID}/activities/remove-{actor_id}"
    datalayer.save(participant)


@pytest.mark.spec("CM-31-017", "CM-10-005")
@pytest.mark.parametrize("embargo_active", [False, True])
def test_fanout_pauses_a_removed_signatory(
    bridge: BTBridge, datalayer: SqliteDataLayer, embargo_active: bool
) -> None:
    """A removed signatory gets no entry, and its stream is paused.

    It is joined but not active, so the collectors name it as withheld
    whatever the embargo, and the send node pauses it from this entry.
    """
    seed_case(datalayer, embargo_active=embargo_active)
    _remove(datalayer, SIGNATORY_ID)
    entries = seed_ledger(datalayer, 2)
    sync_port = MagicMock(spec=SyncActivityPort)

    fan_out(bridge, entries[1], sync_port)

    assert all(SIGNATORY_ID not in to for _, to in sends(sync_port))
    assert paused_from(datalayer, SIGNATORY_ID) == 1


@pytest.mark.spec("CM-31-017", "CM-10-005")
def test_replay_sends_nothing_to_a_removed_signatory(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """A removed peer's Reject replays nothing and pauses its stream there."""
    seed_case(datalayer, embargo_active=True)
    _remove(datalayer, SIGNATORY_ID)
    entries = seed_ledger(datalayer, 2)
    sync_port = MagicMock(spec=SyncActivityPort)

    result = replay(
        bridge,
        entries,
        peer_id=SIGNATORY_ID,
        from_index=0,
        sync_port=sync_port,
    )

    assert result.status == Status.SUCCESS
    sync_port.send_add_log_entry.assert_not_called()
    assert paused_from(datalayer, SIGNATORY_ID) == 1


# ---------------------------------------------------------------------------
# CM-23-004, CM-23-031: a closed participant receives its own closure
# entries only
# ---------------------------------------------------------------------------


def _closure_status_entry(
    datalayer: SqliteDataLayer,
    actor_id: str,
    log_index: int,
    prev: CaseLedgerEntry,
) -> CaseLedgerEntry:
    """A status entry recording *actor_id*'s own (already written) closure."""
    participant = datalayer.read(f"{actor_id}/participant")
    assert isinstance(participant, CaseParticipant)
    status_id = participant.participant_statuses[-1].id_
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=log_index,
            object_id=status_id,
            semantic_type="add_participant_status_to_participant",
            payload_snapshot={
                "id": status_id,
                "type": "Add",
                "actor": MANAGER_ID,
            },
            prev_log_hash=prev.entry_hash,
            received_at=ACT_AT,
        )
    )


@pytest.mark.spec("CM-23-004")
def test_fanout_sends_a_closed_signatory_only_its_own_closure(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """The closing step reaches the leaver; the entry after it does not."""
    seed_case(datalayer, embargo_active=True)
    entries = seed_ledger(datalayer, 2)
    close(datalayer, SIGNATORY_ID)
    own_closure = _closure_status_entry(
        datalayer, SIGNATORY_ID, 2, entries[-1]
    )
    later = _make_entry(3, own_closure.entry_hash)
    sync_port = MagicMock(spec=SyncActivityPort)

    fan_out(bridge, own_closure, sync_port)
    fan_out(bridge, later, sync_port)

    assert sends(sync_port) == [(2, [SIGNATORY_ID])]


@pytest.mark.spec("CM-23-004")
def test_replay_to_a_closed_peer_stops_at_its_own_closure(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """A closed peer's Reject is answered through its closure entry only."""
    seed_case(datalayer, embargo_active=True)
    entries = seed_ledger(datalayer, 2)
    close(datalayer, SIGNATORY_ID)
    own_closure = _closure_status_entry(
        datalayer, SIGNATORY_ID, 2, entries[-1]
    )
    later = _make_entry(3, own_closure.entry_hash)
    ledger = [*entries, own_closure, later]
    sync_port = MagicMock(spec=SyncActivityPort)

    result = replay(
        bridge, ledger, peer_id=SIGNATORY_ID, from_index=0, sync_port=sync_port
    )

    assert result.status == Status.SUCCESS
    assert sends(sync_port) == [(1, [SIGNATORY_ID]), (2, [SIGNATORY_ID])]


@pytest.mark.spec("CM-23-004")
def test_replay_to_a_closed_peer_past_its_closure_sends_nothing(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    seed_case(datalayer, embargo_active=True)
    entries = seed_ledger(datalayer, 2)
    close(datalayer, SIGNATORY_ID)
    own_closure = _closure_status_entry(
        datalayer, SIGNATORY_ID, 2, entries[-1]
    )
    ledger = [*entries, own_closure, _make_entry(3, own_closure.entry_hash)]
    sync_port = MagicMock(spec=SyncActivityPort)

    result = replay(
        bridge, ledger, peer_id=SIGNATORY_ID, from_index=2, sync_port=sync_port
    )

    assert result.status == Status.SUCCESS
    assert sends(sync_port) == []


@pytest.mark.spec("CM-23-018", "CM-23-004", "SYNC-03-005")
@pytest.mark.spec("CM-23-048")
def test_a_closed_peers_reject_is_answered_up_to_its_own_closure(
    datalayer: SqliteDataLayer,
) -> None:
    """The whole reject tree, sender guard included, answers a closed peer.

    A closed participant keeps its resync request (CM-23-048): the guard is
    the bare active check (SYNC-03-005), and the replay stops at the
    entries that record its own closure (CM-23-004).
    """
    seed_case(datalayer, embargo_active=True)
    entries = seed_ledger(datalayer, 2)
    close(datalayer, SIGNATORY_ID)
    own_closure = _closure_status_entry(
        datalayer, SIGNATORY_ID, 2, entries[-1]
    )
    later = _make_entry(3, own_closure.entry_hash)
    datalayer.save(own_closure)
    datalayer.save(later)
    activity = reject_log_entry_activity(
        entry=WireCaseLedgerEntry.model_validate(
            with_times(WireCaseLedgerEntry, later.model_dump(mode="json"))
        ),
        ledger_position=peer_position(entries[0].entry_hash),
        actor=SIGNATORY_ID,
        to=[MANAGER_ID],
        in_reply_to="https://example.org/activities/prompting-announce",
        at=authored_at(),
    )
    event = cast(
        RejectLogEntryReceivedEvent, received_event(activity, at=datalayer)
    )
    sync_port = MagicMock(spec=SyncActivityPort)

    result = run_tree(
        BTBridge(
            datalayer=datalayer,
            sync_port=sync_port,
            trigger_activity=MagicMock(spec=TriggerActivityPort),
        ),
        tree=create_reject_log_entry_tree(
            CASE_ID,
            sender_rule=RejectLedgerEntryReceivedUseCase.sender_entitlement,
        ),
        actor_id=MANAGER_ID,
        activity=event,
        sync_port=sync_port,
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    assert sends(sync_port) == [(1, [SIGNATORY_ID]), (2, [SIGNATORY_ID])]
