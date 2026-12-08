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
"""A node commits a run-time number of entries in its act's tree (#6552).

:class:`~vultron.core.behaviors.sync.commit_entries.ComposesLedgerCommits`
publishes a work list and a loop runs the one commit subtree per entry
(BT-25-001, BT-25-002, BT-25-003).
"""

from typing import cast
from unittest.mock import MagicMock

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.ledger import fail_commits
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.sync import commit_entries, commit_tree
from vultron.core.behaviors.sync.commit_entries import (
    LEDGER_ENTRIES_TO_COMMIT_KEY,
    ComposesLedgerCommits,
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
CASE_ID = "https://example.org/cases/case-entries"


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=OWNER_ACTOR_ID)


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


def _entry(n: int) -> LedgerEntryToCommit:
    return LedgerEntryToCommit(
        case_id=CASE_ID,
        object_id=f"https://example.org/activities/entries-{n}",
        semantic_type="add_note_to_case",
        payload_snapshot={
            "type": "Add",
            "actor": PEER_ID,
            "published": now_utc().isoformat(),
            "object": {
                "type": "Note",
                "id": f"https://example.org/notes/entries-{n}",
                "context": CASE_ID,
            },
            "context": CASE_ID,
        },
    )


class _AuthorsNode(ComposesLedgerCommits):
    """Queue a marker activity, then commit *entries* as the node's child."""

    def __init__(self, entries: list[LedgerEntryToCommit]) -> None:
        super().__init__(name="Authors")
        self._entries = entries
        self.after_commit_runs = 0
        self.refused: tuple[int | None, LedgerEntryToCommit | None] = (
            None,
            None,
        )

    def update(self) -> Status:
        assert self.datalayer is not None
        cast(SqliteDataLayer, self.datalayer).outbox_append("marker")
        self._publish_entries(self._entries)
        return Status.SUCCESS

    def _after_commit(self) -> Status:
        self.after_commit_runs += 1
        return Status.SUCCESS

    def _on_commit_refused(self, reason: str) -> Status:
        self.refused = (self._refused_index(), self._refused_entry())
        self.feedback_message = f"authors declined: {reason}"
        return Status.FAILURE


def _stored(datalayer: SqliteDataLayer) -> list[CaseLedgerEntry]:
    entries = [
        cast(CaseLedgerEntry, e)
        for e in datalayer.list_objects("CaseLedgerEntry")
    ]
    return sorted(entries, key=lambda e: e.log_index)


def _run(
    bridge: BTBridge, node: py_trees.behaviour.Behaviour
) -> tuple[Status, bool, str]:
    result = run_tree(
        bridge,
        tree=node,
        actor_id=OWNER_ACTOR_ID,
        sync_port=MagicMock(spec=SyncActivityPort),
    )
    return result.status, result.internal_error, result.feedback_message or ""


@pytest.mark.spec("BT-25-001", "BT-25-002", "BT-25-003")
def test_each_entry_commits_in_order_under_its_own_index(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """One built subtree commits every entry, in the order published."""
    entries = [_entry(1), _entry(2), _entry(3)]
    node = _AuthorsNode(entries)

    status, internal, _ = _run(bridge, node)

    assert (status, internal) == (Status.SUCCESS, False)
    stored = _stored(datalayer)
    assert [(e.log_index, e.log_object_id) for e in stored] == [
        (i, entry.object_id) for i, entry in enumerate(entries)
    ]
    assert node.after_commit_runs == 1
    storage = py_trees.blackboard.Blackboard.storage
    assert f"/{LEDGER_ENTRIES_TO_COMMIT_KEY}" not in storage, (
        "no work list outlives the node that wrote it"
    )


@pytest.mark.spec("BT-25-002", "CLP-07-013")
def test_a_refused_entry_stops_the_loop_and_takes_the_act_back(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No later entry is tried, and nothing the tick wrote is kept."""
    entries = [_entry(4), _entry(5), _entry(6)]
    attempted = fail_commits(monkeypatch, allowed=1)
    node = _AuthorsNode(entries)

    status, internal, message = _run(bridge, node)

    assert (status, internal) == (Status.FAILURE, False)
    assert attempted == [entries[0].object_id, entries[1].object_id]
    assert node.refused == (1, entries[1])
    assert message.startswith("authors declined: ")
    assert node.after_commit_runs == 0
    assert _stored(datalayer) == [], "the first entry is taken back too"
    assert datalayer.outbox_list() == []


@pytest.mark.spec("BT-25-001", "BTND-09-004")
def test_an_internal_error_on_any_entry_is_the_act_s(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crash committing the second entry raises out of the act's run."""
    fail_commits(
        monkeypatch, allowed=1, raises=RuntimeError("database is locked")
    )
    node = _AuthorsNode([_entry(7), _entry(8)])

    status, internal, message = _run(bridge, node)

    assert (status, internal) == (Status.FAILURE, True)
    assert "database is locked" in message
    assert node.refused == (None, None), "an internal error is no refusal"
    assert _stored(datalayer) == []
    assert datalayer.outbox_list() == []


@pytest.mark.spec("BT-25-002")
def test_an_empty_work_list_commits_nothing_and_finishes(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """The step's writes stand and the after-commit step still runs."""
    node = _AuthorsNode([])

    status, internal, _ = _run(bridge, node)

    assert (status, internal) == (Status.SUCCESS, False)
    assert _stored(datalayer) == []
    assert node.after_commit_runs == 1
    assert datalayer.outbox_list() != []


class _PublishListTwiceNode(_AuthorsNode):
    def update(self) -> Status:
        self._publish_entries(self._entries)
        self._publish_entry(_entry(10))
        return Status.SUCCESS


@pytest.mark.spec("BT-25-008")
def test_a_second_work_list_in_one_tick_is_a_wiring_fault(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """A second publish would replace the first list."""
    status, internal, message = _run(
        bridge, _PublishListTwiceNode([_entry(9)])
    )

    assert (status, internal) == (Status.FAILURE, True)
    assert "second work list" in message
    assert _stored(datalayer) == []


# --- Planned entries: built when their turn comes --------------------------


class _PlannedAuthorsNode(_AuthorsNode):
    """Publish planned entries whose builds read what was committed so far."""

    def __init__(
        self, items: list[LedgerEntryToCommit | PlannedLedgerEntry]
    ) -> None:
        super().__init__([])
        self._items = items

    def update(self) -> Status:
        self._publish_entries(self._items)
        return Status.SUCCESS


@pytest.mark.spec("BT-25-002")
def test_a_planned_entry_is_built_after_the_earlier_ones_commit(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """A build sees the entries before it committed; on_commit follows its own."""
    events: list[tuple[str, int]] = []

    def _build_third() -> LedgerEntryToCommit:
        events.append(("build", len(_stored(datalayer))))
        return _entry(13)

    def _on_commit(entry: LedgerEntryToCommit) -> None:
        stored = [e.log_object_id for e in _stored(datalayer)]
        events.append(("on_commit", stored.index(entry.object_id)))

    node = _PlannedAuthorsNode(
        [
            PlannedLedgerEntry(build=lambda: _entry(11)),
            _entry(12),  # a ready entry mixes with planned ones
            PlannedLedgerEntry(build=_build_third, on_commit=_on_commit),
        ]
    )

    status, internal, _ = _run(bridge, node)

    assert (status, internal) == (Status.SUCCESS, False)
    assert [e.log_object_id for e in _stored(datalayer)] == [
        _entry(n).object_id for n in (11, 12, 13)
    ]
    assert events == [("build", 2), ("on_commit", 2)]


@pytest.mark.spec("BT-25-001", "BTND-09-004")
def test_a_build_that_raises_is_the_act_s_internal_error(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_obj: VulnerabilityCase
) -> None:
    """Nothing the tick wrote is kept, the first entry included."""

    def _broken() -> LedgerEntryToCommit:
        raise RuntimeError("factory fault")

    node = _PlannedAuthorsNode(
        [
            PlannedLedgerEntry(build=lambda: _entry(14)),
            PlannedLedgerEntry(build=_broken),
        ]
    )

    status, internal, message = _run(bridge, node)

    assert (status, internal) == (Status.FAILURE, True)
    assert "factory fault" in message
    assert _stored(datalayer) == []


@pytest.mark.spec("BT-25-002", "CLP-07-013")
def test_a_refused_commit_stops_the_loop_before_later_builds(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_obj: VulnerabilityCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No later builder runs, the refused one's on_commit never fires."""
    calls: list[str] = []
    fail_commits(monkeypatch, allowed=1)

    def _plan(n: int) -> PlannedLedgerEntry:
        def _build() -> LedgerEntryToCommit:
            calls.append(f"build {n}")
            return _entry(n)

        def _committed(_entry: LedgerEntryToCommit) -> None:
            calls.append(f"committed {n}")

        return PlannedLedgerEntry(build=_build, on_commit=_committed)

    node = _PlannedAuthorsNode([_plan(15), _plan(16), _plan(17)])

    status, internal, _ = _run(bridge, node)

    assert (status, internal) == (Status.FAILURE, False)
    assert calls == ["build 15", "committed 15", "build 16"]
    index, refused = node.refused
    assert index == 1
    assert refused is not None
    assert refused.object_id == _entry(16).object_id
    assert _stored(datalayer) == []


def test_the_node_builds_no_commit_child_it_then_discards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every commit subtree built for the node is one its loop holds.

    The parent's single-entry commit child is not built only to be replaced
    by the loop (``_build_commit_child``), so no discarded subtree names the
    node as its parent.
    """
    built: list[py_trees.behaviour.Behaviour] = []
    real = commit_tree.create_commit_log_entry_tree

    def _spy() -> py_trees.behaviour.Behaviour:
        tree = real()
        built.append(tree)
        return tree

    monkeypatch.setattr(commit_tree, "create_commit_log_entry_tree", _spy)
    monkeypatch.setattr(commit_entries, "create_commit_log_entry_tree", _spy)

    node = _AuthorsNode([])

    held = {id(n) for n in node.iterate()}
    assert len(built) == 1
    assert all(id(tree) in held for tree in built)
    assert not [
        tree
        for tree in built
        if tree.parent is node and tree not in node.children
    ]
