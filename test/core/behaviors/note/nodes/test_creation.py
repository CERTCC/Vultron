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
from test.support.error_sides import NON_REFUSAL_VULTRON_ERRORS
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.note.nodes.creation import (
    AttachNoteFromResultNode,
    CreateNoteNode,
)
from vultron.errors import (
    VultronError,
    VultronValidationError,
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


class _RaisingTriggerFactory:
    """A trigger factory whose ``create_note`` raises *error*."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def create_note(self, **_kwargs: object) -> tuple[str, str]:
        raise self._error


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

    @pytest.mark.spec("BTND-09-004")
    def test_a_refused_note_build_fails_as_a_protocol_outcome(
        self, bridge: BTBridge
    ) -> None:
        """A domain error building the note fails the node, not as internal."""
        result_out: dict[str, object] = {}
        result = run_tree(
            bridge,
            tree=CreateNoteNode(
                note_name="Test note",
                note_content="content",
                case_id=CASE_ID,
                result_out=result_out,
            ),
            actor_id=ACTOR_ID,
            trigger_activity_factory=_RaisingTriggerFactory(
                VultronValidationError("content is not allowed")
            ),
        )
        assert result.status == Status.FAILURE
        assert result.internal_error is False
        assert "note_id" not in result_out

    @pytest.mark.spec("BTND-09-004")
    def test_an_unexpected_error_building_the_note_is_internal(
        self, bridge: BTBridge
    ) -> None:
        """Any other error leaves the tree, and the bridge marks it internal."""
        result = run_tree(
            bridge,
            tree=CreateNoteNode(
                note_name="Test note",
                note_content="content",
                case_id=CASE_ID,
                result_out={},
            ),
            actor_id=ACTOR_ID,
            trigger_activity_factory=_RaisingTriggerFactory(
                RuntimeError("store is gone")
            ),
        )
        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "store is gone" in result.feedback_message

    @pytest.mark.spec("BTND-09-004")
    @pytest.mark.parametrize(
        "fault", NON_REFUSAL_VULTRON_ERRORS, ids=lambda t: t.__name__
    )
    def test_our_own_fault_building_the_note_is_internal(
        self, bridge: BTBridge, fault: type[VultronError]
    ) -> None:
        """A ``VultronError`` that is not a refusal still escapes.

        The node catches only refusals, so the sender never reads our wiring
        fault as one (BTND-09-004).
        """
        result_out: dict[str, object] = {}
        result = run_tree(
            bridge,
            tree=CreateNoteNode(
                note_name="Test note",
                note_content="content",
                case_id=CASE_ID,
                result_out=result_out,
            ),
            actor_id=ACTOR_ID,
            trigger_activity_factory=_RaisingTriggerFactory(
                fault("port is not wired")
            ),
        )
        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "port is not wired" in result.feedback_message
        assert "note_id" not in result_out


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
