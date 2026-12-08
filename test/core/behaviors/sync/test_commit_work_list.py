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
"""A node that commits a run-time number of entries does so in its own tree.

``ComposesLedgerEntryCommits`` holds a work-list loop over the fixed commit
subtree as its one child (BT-25-001, BT-25-002, #6552): the step plans the
entries, the loop builds and commits each in order, and the act's one
transaction keeps all of them or none (ADR-0146).
"""

from collections.abc import Callable
from typing import ClassVar, cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.ledger import fail_commits
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.bridge.result import BTExecutionResult
from vultron.core.behaviors.sync.commit_work_list import (
    PLANNED_LEDGER_ENTRIES_KEY,
    PLANNED_LEDGER_ENTRY_KEY,
    ComposesLedgerEntryCommits,
    PlannedLedgerEntry,
)
from vultron.core.behaviors.sync.ledger_entry_input import LedgerEntryToCommit
from vultron.core.models._helpers import now_utc
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.ports.sync_activity import SyncActivityPort

OWNER_ACTOR_ID = "https://example.org/actors/vendor"
PEER_ID = "https://example.org/actors/reporter"
CASE_ID = "https://example.org/cases/case-work-list"


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER_ACTOR_ID)


@pytest.fixture
def bridge(datalayer: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=datalayer)


@pytest.fixture(autouse=True)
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


def _entry(n: int, cause: str | None = None) -> LedgerEntryToCommit:
    object_id = f"https://example.org/activities/work-{n}"
    return LedgerEntryToCommit(
        case_id=CASE_ID,
        object_id=object_id,
        semantic_type="add_note_to_case",
        payload_snapshot={
            "type": "Add",
            "id": object_id,
            "actor": PEER_ID,
            "published": now_utc().isoformat(),
            "inReplyTo": cause,
            "object": {"type": "Note", "id": f"{object_id}/note"},
            "context": CASE_ID,
        },
    )


def _ledger(datalayer: SqliteDataLayer) -> list[CaseLedgerEntry]:
    entries = [
        e
        for e in datalayer.list_objects("CaseLedgerEntry")
        if isinstance(e, CaseLedgerEntry)
    ]
    return sorted(entries, key=lambda e: e.log_index)


class _ChainNode(ComposesLedgerEntryCommits):
    """Queue an activity, then plan *count* entries, each naming the last.

    Each entry is built from the id the one before it committed under, so
    the test sees when each is built relative to the commits.
    """

    built: ClassVar[list[str]]

    def __init__(self, count: int) -> None:
        super().__init__(name="Chain")
        self._count = count
        self.committed: list[str] = []
        self.after: list[list[str]] = []

    def _planned(self, n: int) -> PlannedLedgerEntry:
        def _build() -> LedgerEntryToCommit:
            _ChainNode.built.append(f"build {n}")
            cause = self.committed[-1] if self.committed else None
            return _entry(n, cause)

        def _committed(entry: LedgerEntryToCommit) -> None:
            _ChainNode.built.append(f"committed {n}")
            self.committed.append(entry.object_id)

        return PlannedLedgerEntry(build=_build, on_commit=_committed)

    def update(self) -> Status:
        _ChainNode.built = []
        cast(SqliteDataLayer, self.datalayer).outbox_append(
            "https://example.org/activities/queued"
        )
        self._publish_entries([self._planned(n) for n in range(self._count)])
        return Status.SUCCESS

    def _after_commit(self) -> Status:
        self.after.append(list(self.committed))
        return Status.SUCCESS


def _run(
    bridge: BTBridge, node: py_trees.behaviour.Behaviour
) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=node,
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
    )


@pytest.mark.spec("BT-25-002", "BT-25-003")
def test_each_entry_is_built_after_the_one_before_it_commits(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """AC-1: the entries commit in the planned order, one subtree tick each,
    and each is built only when the loop reaches it."""
    node = _ChainNode(3)

    result = _run(bridge, node)

    assert result.status == Status.SUCCESS
    assert _ChainNode.built == [
        "build 0",
        "committed 0",
        "build 1",
        "committed 1",
        "build 2",
        "committed 2",
    ]
    ledger = _ledger(datalayer)
    assert [e.log_object_id for e in ledger] == node.committed
    # The later entries name the one committed before them.
    assert ledger[1].payload_snapshot["inReplyTo"] == node.committed[0]
    assert ledger[2].payload_snapshot["inReplyTo"] == node.committed[1]
    assert node.after == [node.committed]


@pytest.mark.spec("BT-25-002")
def test_an_empty_work_list_still_finishes_the_act(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """A step that plans no entry commits none, and its after-step runs."""
    node = _ChainNode(0)

    result = _run(bridge, node)

    assert result.status == Status.SUCCESS
    assert _ledger(datalayer) == []
    assert node.after == [[]]
    assert datalayer.outbox_list() == ["https://example.org/activities/queued"]


@pytest.mark.spec("BT-25-002")
def test_a_refused_entry_stops_the_loop_and_keeps_nothing(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC-2: the second entry is refused, so the third is never built, and
    the act keeps neither the first entry nor the queued activity."""
    fail_commits(monkeypatch, allowed=1)
    node = _ChainNode(3)

    result = _run(bridge, node)

    # A refused commit raises past the node by default (BT-14-001), as the
    # nested commit it replaces did.
    assert result.status == Status.FAILURE
    assert "VultronLedgerCommitRefusedError" in (result.feedback_message or "")
    assert _ChainNode.built == ["build 0", "committed 0", "build 1"]
    assert _ledger(datalayer) == []
    assert datalayer.outbox_list() == []
    assert node.after == []


class _DeclineNode(_ChainNode):
    """A node whose refusal is a plain FAILURE, not a raise."""

    def _on_commit_refused(self, reason: str) -> Status:
        self.feedback_message = f"declined: {reason}"
        return Status.FAILURE


@pytest.mark.spec("BT-13-001")
def test_an_owner_may_take_a_refusal_as_failure(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The refusal reaches the node that owns the work list, with the
    ledger's reason, and nothing the act wrote is kept."""
    fail_commits(monkeypatch, allowed=0)
    node = _DeclineNode(2)

    result = _run(bridge, node)

    assert result.status == Status.FAILURE
    assert BTBridge.get_failure_reason(node).startswith("declined: ")
    assert "ForcedCommitFailure" in BTBridge.get_failure_reason(node)
    assert _ledger(datalayer) == []
    assert datalayer.outbox_list() == []


class _BrokenBuildNode(_ChainNode):
    """The second entry's build raises."""

    def _planned(self, n: int) -> PlannedLedgerEntry:
        planned = super()._planned(n)
        if n != 1:
            return planned

        def _build() -> LedgerEntryToCommit:
            raise RuntimeError("the second entry cannot be built")

        return PlannedLedgerEntry(build=_build)


@pytest.mark.spec("BT-25-001")
def test_an_internal_error_on_any_entry_is_the_act_s_own(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """AC-2: the raise leaves the act's own tree; no hop to carry it across."""
    result = _run(bridge, _BrokenBuildNode(3))

    assert result.internal_error is True
    assert "the second entry cannot be built" in (
        result.feedback_message or ""
    )
    assert _ledger(datalayer) == []
    assert datalayer.outbox_list() == []


@pytest.mark.spec("BT-25-001")
def test_a_commit_with_no_sync_port_is_the_act_s_internal_error(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """The commit subtree's own raise is the act's, as for one entry."""
    result = run_tree(bridge, tree=_ChainNode(2), actor_id=OWNER_ACTOR_ID)

    assert result.internal_error is True
    assert "sync_port" in (result.feedback_message or "")
    assert _ledger(datalayer) == []


@pytest.mark.spec("BT-17-007")
def test_the_work_list_and_its_item_leave_no_trace(bridge: BTBridge) -> None:
    """Neither key outlives the node's tick, so no later run reads them."""
    storage = py_trees.blackboard.Blackboard.storage

    result = _run(bridge, _ChainNode(2))

    assert result.status == Status.SUCCESS
    assert f"/{PLANNED_LEDGER_ENTRIES_KEY}" not in storage
    assert f"/{PLANNED_LEDGER_ENTRY_KEY}" not in storage


class _PlanTwiceNode(_ChainNode):
    def update(self) -> Status:
        self._publish_entries([self._planned(0)])
        self._publish_entries([self._planned(1)])
        return Status.SUCCESS


@pytest.mark.spec("BT-25-008")
def test_a_second_work_list_in_one_tick_is_a_wiring_fault(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    result = _run(bridge, _PlanTwiceNode(0))

    assert result.internal_error is True
    assert "second work list" in (result.feedback_message or "")
    assert _ledger(datalayer) == []


class _FailAfterBuildNode(_ChainNode):
    """Queue an activity, then fail the step without planning."""

    _KEEPS_FAILED_STEP_WRITES: ClassVar[bool] = False

    def update(self) -> Status:
        cast(SqliteDataLayer, self.datalayer).outbox_append(
            "https://example.org/activities/queued"
        )
        self.feedback_message = "refused after the build"
        return Status.FAILURE


class _KeepsFailedStepNode(_FailAfterBuildNode):
    _KEEPS_FAILED_STEP_WRITES: ClassVar[bool] = True


@pytest.mark.parametrize(
    ("node_type", "kept"),
    [(_FailAfterBuildNode, []), (_KeepsFailedStepNode, ["queued"])],
    ids=["rolls-back", "keeps"],
)
def test_a_failed_step_keeps_its_writes_only_when_the_node_says_so(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    node_type: Callable[[int], _ChainNode],
    kept: list[str],
) -> None:
    """``_KEEPS_FAILED_STEP_WRITES = False`` rolls a failed step back."""
    node = node_type(0)

    result = _run(bridge, node)

    assert result.status == Status.FAILURE
    assert [i.rsplit("/", 1)[-1] for i in datalayer.outbox_list()] == kept
