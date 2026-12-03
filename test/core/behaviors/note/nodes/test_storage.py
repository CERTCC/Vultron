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

"""Tests for note.nodes.storage."""

from typing import Never

import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.note.nodes.storage import (
    AttachNoteToCaseNode,
    SaveNoteNode,
    StoreNoteIfAbsentNode,
)
from vultron.core.models.note import VultronNote
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

ACTOR_ID = "https://example.org/actors/finder"
CASE_ID = "https://example.org/cases/case-01"
NOTE_ID = "https://example.org/notes/note-01"


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=ACTOR_ID,
    )


@pytest.fixture
def bridge(dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=dl)


@pytest.fixture
def note() -> VultronNote:
    return make(VultronNote, id_=NOTE_ID, content="Test note content")


class TestSaveNoteNode:
    def test_saves_note_to_datalayer(
        self, bridge: BTBridge, dl: SqliteDataLayer, note: VultronNote
    ) -> None:
        tree = SaveNoteNode(note_obj=note)
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        assert dl.read(NOTE_ID) is not None

    def test_idempotent_on_duplicate(
        self, bridge: BTBridge, dl: SqliteDataLayer, note: VultronNote
    ) -> None:
        dl.create(note)
        tree = SaveNoteNode(note_obj=note)
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS

    @pytest.mark.spec("BTND-09-004")
    def test_a_store_fault_leaves_the_tree_as_internal(
        self,
        bridge: BTBridge,
        dl: SqliteDataLayer,
        note: VultronNote,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A failed save is our fault: the bridge marks it internal (ADR-0223)."""

        def save(_obj: VultronNote) -> Never:
            raise RuntimeError("database is locked")

        monkeypatch.setattr(dl, "save", save)
        result = run_tree(
            bridge, tree=SaveNoteNode(note_obj=note), actor_id=ACTOR_ID
        )
        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "database is locked" in result.feedback_message


class TestStoreNoteIfAbsentNode:
    def test_stores_an_absent_note(
        self, bridge: BTBridge, dl: SqliteDataLayer, note: VultronNote
    ) -> None:
        tree = StoreNoteIfAbsentNode(note_obj=note)
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        assert (
            getattr(dl.read(NOTE_ID), "content", None) == "Test note content"
        )

    @pytest.mark.spec("HP-08-006")
    def test_keeps_a_stored_note_as_stored(
        self, bridge: BTBridge, dl: SqliteDataLayer, note: VultronNote
    ) -> None:
        """A note already stored under the id keeps every field (#4706)."""
        dl.create(note.model_copy(update={"summary": "stored summary"}))
        tree = StoreNoteIfAbsentNode(
            note_obj=note.model_copy(update={"summary": "carried summary"})
        )
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        assert getattr(dl.read(NOTE_ID), "summary", None) == "stored summary"


class TestAttachNoteToCaseNode:
    @pytest.mark.spec("CM-02-007")
    def test_attaches_note_to_case(
        self, bridge: BTBridge, dl: SqliteDataLayer, note: VultronNote
    ) -> None:
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID,
            name="Test Case",
        )
        dl.create(case)
        dl.save(note)
        tree = AttachNoteToCaseNode(note_id=NOTE_ID, case_id=CASE_ID)
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        refreshed = dl.read(CASE_ID)
        assert isinstance(refreshed, as_VulnerabilityCase)
        assert NOTE_ID in refreshed.notes

    @pytest.mark.spec("CM-13-010")
    def test_idempotent_when_note_already_attached(
        self, bridge: BTBridge, dl: SqliteDataLayer, note: VultronNote
    ) -> None:
        case = make(
            as_VulnerabilityCase,
            attributed_to=CASE_OWNER_ID,
            id_=CASE_ID,
            name="Test Case",
            notes=[NOTE_ID],
        )
        dl.create(case)
        dl.save(note)
        tree = AttachNoteToCaseNode(note_id=NOTE_ID, case_id=CASE_ID)
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        refreshed = dl.read(CASE_ID)
        assert isinstance(refreshed, as_VulnerabilityCase)
        assert refreshed.notes.count(NOTE_ID) == 1

    def test_succeeds_when_case_id_is_none(
        self, bridge: BTBridge, dl: SqliteDataLayer, note: VultronNote
    ) -> None:
        dl.save(note)
        tree = AttachNoteToCaseNode(note_id=NOTE_ID, case_id=None)
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS

    def test_fails_when_case_not_in_datalayer(
        self, bridge: BTBridge, dl: SqliteDataLayer, note: VultronNote
    ) -> None:
        dl.save(note)
        tree = AttachNoteToCaseNode(
            note_id=NOTE_ID,
            case_id="https://example.org/cases/does-not-exist",
        )
        result = run_tree(bridge, tree=tree, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE
