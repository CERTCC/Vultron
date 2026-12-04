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

"""Direct tests for ``ReplayHeldSuccessorNode`` (SYNC-14-009).

The use-case tests reach the node through the add-log-entry trees; these pin the
branches those trees never reach: a held ``Announce`` for a case with no
genesis anchor, a successor with no replay port, a port that refuses the
replay, and a release that fails after the replay was queued.
"""

from typing import Never

import pytest
from py_trees.common import Status

from test.core.behaviors.sync.nodes.conftest import (
    CASE_ID,
    PARTICIPANT_ACTOR_ID,
    _make_entry,
    _make_event,
)
from test.support.act_runner import run_tree
from test.support.case_manager import CASE_MANAGER_ID
from test.support.inbox_replay import (
    RecordingInboxReplay,
    held_depth,
    hold_received,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.inbox_replay_adapter import InboxReplayAdapter
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.sync.nodes import (
    ReplayHeldSuccessorNode,
    replay_held as replay_held_mod,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.held_ledger_announce import HeldLedgerAnnounce
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.received_holding import (
    discard_holding,
    owes_replay,
)
from vultron.errors import VultronWiringError


@pytest.fixture
def replay() -> RecordingInboxReplay:
    return RecordingInboxReplay()


def _run(
    bridge: BTBridge,
    replay: RecordingInboxReplay | _RefusingInboxReplay | InboxReplayAdapter,
) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=with_case_id(ReplayHeldSuccessorNode(), CASE_ID),
        actor_id=PARTICIPANT_ACTOR_ID,
        inbox_replay=replay,
    )


@pytest.mark.spec("SYNC-14-009")
def test_no_genesis_anchor_replays_nothing(
    bridge: BTBridge, datalayer: SqliteDataLayer, replay: RecordingInboxReplay
) -> None:
    """With the case not stored, no held Add can extend the chain."""
    hold_received(datalayer, _make_event(_make_entry(0), CASE_MANAGER_ID))

    result = _run(bridge, replay)

    assert result.status == Status.SUCCESS
    assert replay.replayed == []
    assert held_depth(datalayer, CASE_ID) == 1


@pytest.mark.spec("SYNC-14-009")
def test_nothing_held_replays_nothing(
    bridge: BTBridge, case_obj: VulnerabilityCase, replay: RecordingInboxReplay
) -> None:
    result = _run(bridge, replay)

    assert result.status == Status.SUCCESS
    assert replay.replayed == []


@pytest.mark.spec("SYNC-14-009")
def test_no_successor_of_the_tail_replays_nothing(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    replay: RecordingInboxReplay,
) -> None:
    """A held Add that does not extend the tail stays held."""
    hold_received(
        datalayer, _make_event(_make_entry(3, "ab" * 32), CASE_MANAGER_ID)
    )

    result = _run(bridge, replay)

    assert result.status == Status.SUCCESS
    assert replay.replayed == []
    assert held_depth(datalayer, CASE_ID) == 1


@pytest.mark.spec("SYNC-14-009")
def test_successor_with_no_replay_port_is_a_wiring_error(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """A successor with no port to replay it is a composition fault, and the
    Announce stays held."""
    hold_received(
        datalayer,
        _make_event(
            _make_entry(0, prev_hash=case_obj.genesis_hash), CASE_MANAGER_ID
        ),
    )

    result = run_tree(
        bridge,
        tree=with_case_id(ReplayHeldSuccessorNode(), CASE_ID),
        actor_id=PARTICIPANT_ACTOR_ID,
    )

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "inbox_replay" in (result.feedback_message or "")
    assert held_depth(datalayer, CASE_ID) == 1


@pytest.mark.spec("SYNC-14-009")
def test_successor_is_replayed_then_released(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    replay: RecordingInboxReplay,
) -> None:
    """The node replays the held Add by its own id, then drops the
    index row."""
    event = _make_event(
        _make_entry(0, prev_hash=case_obj.genesis_hash), CASE_MANAGER_ID
    )
    hold_received(datalayer, event)

    result = _run(bridge, replay)

    assert result.status == Status.SUCCESS
    assert replay.replayed == [event.activity_id]
    assert held_depth(datalayer, CASE_ID) == 0


@pytest.mark.spec("SYNC-14-002")
@pytest.mark.spec("SYNC-14-009")
def test_successor_with_no_held_body_is_dropped_not_wedged(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    replay: RecordingInboxReplay,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An index row that owes no replay can never replay: the node drops it
    with a warning instead of failing every later drain of the case."""
    event = _make_event(
        _make_entry(0, prev_hash=case_obj.genesis_hash), CASE_MANAGER_ID
    )
    hold_received(datalayer, event)
    # Give up the replay claim the index row needs, as an eviction does.  The
    # archive intake wrote stays behind it (CLP-10-018, ADR-0154).
    discard_holding(datalayer, event.activity_id)
    assert not owes_replay(datalayer, event.activity_id)

    with caplog.at_level("WARNING"):
        result = _run(bridge, replay)

    assert result.status == Status.SUCCESS
    assert replay.replayed == []
    assert held_depth(datalayer, CASE_ID) == 0
    assert "has no held body" in caplog.text


class _RefusingInboxReplay:
    """``InboxReplayPort`` double that refuses every replay."""

    def replay_held(self, activity_id: str) -> None:
        raise VultronWiringError(f"nothing holds activity '{activity_id}'")


@pytest.mark.spec("SYNC-14-009")
def test_a_port_that_refuses_the_replay_leaves_the_announce_held(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The index row is dropped only once the port has queued the replay:
    a port that raises leaves the Announce held for a later drain."""
    hold_received(
        datalayer,
        _make_event(
            _make_entry(0, prev_hash=case_obj.genesis_hash), CASE_MANAGER_ID
        ),
    )

    result = _run(bridge, _RefusingInboxReplay())

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert held_depth(datalayer, CASE_ID) == 1


@pytest.mark.spec("SYNC-14-006")
@pytest.mark.spec("SYNC-14-009")
def test_a_failed_release_unqueues_the_replay(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Queueing the replay and dropping the index row commit together: a
    release that fails also un-queues the replay, so the Announce stays held
    rather than leaving a row keyed on a tail the replay moved past."""
    event = _make_event(
        _make_entry(0, prev_hash=case_obj.genesis_hash), CASE_MANAGER_ID
    )
    hold_received(datalayer, event)

    def _failing_release(
        dl: CasePersistence, held: HeldLedgerAnnounce
    ) -> Never:
        dl.delete("HeldLedgerAnnounce", held.id_)
        raise RuntimeError("release failed")

    monkeypatch.setattr(replay_held_mod, "release_held", _failing_release)

    result = _run(bridge, InboxReplayAdapter(datalayer))

    assert result.status == Status.FAILURE
    assert event.activity_id not in datalayer.inbox_list()
    assert held_depth(datalayer, CASE_ID) == 1
