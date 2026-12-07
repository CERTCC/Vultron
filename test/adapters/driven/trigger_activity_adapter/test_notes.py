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

"""Unit tests for TriggerActivityAdapter note-domain methods."""

import json
from datetime import UTC, datetime

import pytest

from test.support.objects import authored_at, make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.activity_ids import derived_activity_id
from vultron.core.models.note import VultronNote
from vultron.errors import (
    VultronAlreadyExistsError,
    VultronOwnRecordMissingError,
)
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

_ACTOR = "https://example.org/actors/reporter"
#: The actor whose store the adapter writes to (SIG-05-004).
STORE_OWNER = _ACTOR
_CASE_ID = "https://example.org/cases/case-001"


class TestCreateNote:
    @pytest.mark.spec("CS-13-002")
    def test_the_note_is_authored_at_the_acts_instant(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        at = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
        _, note_dict = adapter.create_note(
            name="Bug report",
            content="Detailed findings",
            context_id=_CASE_ID,
            attributed_to=_ACTOR,
            at=at,
        )
        body = json.loads(note_dict)
        assert datetime.fromisoformat(body["published"]) == at
        assert datetime.fromisoformat(body["updated"]) == at

    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        note_id, note_dict = adapter.create_note(
            name="Bug report",
            content="Detailed findings",
            context_id=_CASE_ID,
            attributed_to=_ACTOR,
            at=authored_at(),
        )

        assert note_id
        assert isinstance(note_dict, str)
        # by_alias=True — serialized key is "id" not "id_"
        assert "id" in json.loads(note_dict)
        assert json.loads(note_dict)["id"] == note_id

    def test_persists_note_in_datalayer(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        note_id, _ = adapter.create_note(
            name="Bug report",
            content="Details",
            context_id=_CASE_ID,
            attributed_to=_ACTOR,
            at=authored_at(),
        )

        assert dl.read(note_id) is not None

    def test_in_reply_to_included_in_dict(
        self, adapter: TriggerActivityAdapter
    ) -> None:
        parent_id = "https://example.org/notes/parent"
        _, note_dict = adapter.create_note(
            name="Reply",
            content="Reply content",
            context_id=_CASE_ID,
            attributed_to=_ACTOR,
            in_reply_to=parent_id,
            at=authored_at(),
        )

        assert json.loads(note_dict).get("inReplyTo") == parent_id

    def test_idempotent_second_create_returns_same_id(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Re-creating the same note object raises ValueError; adapter logs and continues."""
        note = make(
            as_Note,
            name="Static",
            content="content",
            context=_CASE_ID,
            attributed_to=_ACTOR,
        )
        dl.create(note)

        # Simulate the adapter building the *same* note (same id_)
        # by injecting it directly; the adapter's create_note always makes
        # a fresh UUID, so we test the ValueError branch via the DL directly.
        with pytest.raises(VultronAlreadyExistsError):
            dl.create(note)


class TestAddNoteToCase:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        note_id, _ = adapter.create_note(
            name="Note",
            content="content",
            context_id=_CASE_ID,
            attributed_to=_ACTOR,
            at=authored_at(),
        )

        activity_id, activity_dict = adapter.add_note_to_case(
            note_id=note_id,
            case_id=_CASE_ID,
            actor=_ACTOR,
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)
        assert "id" in json.loads(activity_dict)

    def test_persists_add_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        note_id, _ = adapter.create_note(
            name="Note",
            content="content",
            context_id=_CASE_ID,
            attributed_to=_ACTOR,
            at=authored_at(),
        )

        activity_id, _ = adapter.add_note_to_case(
            note_id=note_id,
            case_id=_CASE_ID,
            actor=_ACTOR,
            to=[_CASE_ID],
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None

    @pytest.mark.spec("VAM-01-015")
    @pytest.mark.spec("VAM-07-002")
    def test_carries_the_note_inline_with_the_case_as_target(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """The Add names the case as its target and carries the full stored
        note as its object, never a bare URI (#4706)."""
        note_id, _ = adapter.create_note(
            name="Note",
            content="content",
            context_id=_CASE_ID,
            attributed_to=_ACTOR,
            at=authored_at(),
        )

        _, body = adapter.add_note_to_case(
            note_id=note_id, case_id=_CASE_ID, actor=_ACTOR, at=authored_at()
        )

        activity = json.loads(body)
        assert activity["type"] == "Add"
        assert activity["target"] == _CASE_ID
        assert isinstance(activity["object"], dict)
        assert activity["object"]["id"] == note_id
        assert activity["object"]["content"] == "content"

    @pytest.mark.spec("ID-04-004")
    def test_rerun_names_the_same_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """One note is attached once: a re-run hands back the first body
        under the same derived id (ID-04-004, OX-06-002)."""
        note_id, _ = adapter.create_note(
            name="Note",
            content="content",
            context_id=_CASE_ID,
            attributed_to=_ACTOR,
            at=authored_at(),
        )

        first = adapter.add_note_to_case(
            note_id=note_id,
            case_id=_CASE_ID,
            actor=_ACTOR,
            to=[_CASE_ID],
            at=authored_at(),
        )
        second = adapter.add_note_to_case(
            note_id=note_id,
            case_id=_CASE_ID,
            actor=_ACTOR,
            to=[_CASE_ID],
            at=authored_at(),
        )

        assert first == second
        assert first[0] == derived_activity_id("note-added", _ACTOR, note_id)


class TestStoredNoteCarriedAsWireNote:
    """A stored note reads back as ``VultronNote`` (DL-05-004, ISSUE-3647).

    The ``Add(Note)`` activity carries an ``as_Note``, so the adapter must render
    the core note to its wire form rather than cast it.
    """

    @pytest.mark.spec("DL-05-004", "ARCH-20-001")
    def test_add_carries_stored_core_note_as_wire_note(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        note_id, _ = adapter.create_note(
            name="Note",
            content="the content",
            context_id=_CASE_ID,
            attributed_to=_ACTOR,
            at=authored_at(),
        )
        assert isinstance(dl.read(note_id), VultronNote)

        _, activity_dict = adapter.add_note_to_case(
            note_id=note_id, case_id=_CASE_ID, actor=_ACTOR, at=authored_at()
        )

        carried = json.loads(activity_dict)["object"]
        assert carried["id"] == note_id
        assert carried["type"] == "Note"
        assert carried["content"] == "the content"

    def test_missing_note_raises_not_found(
        self, adapter: TriggerActivityAdapter
    ) -> None:
        missing = "https://example.org/notes/missing"
        with pytest.raises(VultronOwnRecordMissingError):
            adapter.add_note_to_case(
                note_id=missing,
                case_id=_CASE_ID,
                actor=_ACTOR,
                at=authored_at(),
            )
