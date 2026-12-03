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

"""Tests for note.nodes.creation."""

import pytest
from py_trees.common import Status

from test.support.act_runner import run_tree
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.note.nodes.creation import (
    AttachNoteFromResultNode,
    CreateNoteNode,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

ACTOR_ID = "https://example.org/actors/finder"
CASE_ID = "https://example.org/cases/case-01"
NOTE_ID = "https://example.org/notes/note-01"


class _FakeTriggerFactory:
    def create_note(
        self,
        *,
        name: str,
        content: str,
        context_id: str,
        attributed_to: str,
        in_reply_to: str | None,
        at: object = None,
    ) -> tuple[str, str]:
        import json

        return (
            NOTE_ID,
            json.dumps(
                {
                    "id": NOTE_ID,
                    "name": name,
                    "content": content,
                    "context": context_id,
                    "attributedTo": attributed_to,
                    "inReplyTo": in_reply_to or "",
                }
            ),
        )


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id=ACTOR_ID,
    )


@pytest.fixture
def bridge(dl: SqliteDataLayer) -> BTBridge:
    return BTBridge(datalayer=dl)


class TestCreateNoteNode:
    def test_writes_note_result_payload(self, bridge: BTBridge) -> None:
        result_out: dict[str, object] = {}
        node = CreateNoteNode(
            note_name="Test note",
            note_content="content",
            case_id=CASE_ID,
            result_out=result_out,
        )
        result = run_tree(
            bridge,
            tree=node,
            actor_id=ACTOR_ID,
            trigger_activity_factory=_FakeTriggerFactory(),
        )
        assert result.status == Status.SUCCESS
        assert result_out["note_id"] == NOTE_ID
        assert isinstance(result_out["note_dict"], dict)

    def test_fails_without_trigger_factory(self, bridge: BTBridge) -> None:
        result_out: dict[str, object] = {}
        node = CreateNoteNode(
            note_name="Test note",
            note_content="content",
            case_id=CASE_ID,
            result_out=result_out,
        )
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE


class TestAttachNoteFromResultNode:
    @pytest.mark.spec("CM-02-007")
    def test_attaches_note_id_from_result_out(
        self, bridge: BTBridge, dl: SqliteDataLayer
    ) -> None:
        dl.create(
            make(
                as_VulnerabilityCase,
                attributed_to=CASE_OWNER_ID,
                id_=CASE_ID,
                name="Test Case",
            )
        )
        result_out = {"note_id": NOTE_ID}
        node = AttachNoteFromResultNode(case_id=CASE_ID, result_out=result_out)
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.SUCCESS
        refreshed = dl.read(CASE_ID)
        assert isinstance(refreshed, as_VulnerabilityCase)
        assert NOTE_ID in refreshed.notes

    def test_fails_without_note_id(self, bridge: BTBridge) -> None:
        node = AttachNoteFromResultNode(case_id=CASE_ID, result_out={})
        result = run_tree(bridge, tree=node, actor_id=ACTOR_ID)
        assert result.status == Status.FAILURE
