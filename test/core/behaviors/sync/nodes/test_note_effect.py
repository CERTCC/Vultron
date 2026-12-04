#!/usr/bin/env python
"""Tests for ApplyNoteFromLedgerNode.

Covers add_note_to_case ledger event application to the local case replica.
Per SYNC-02-001, ADR-0022.
"""

import pytest
from py_trees.common import Status

from test.core.behaviors.sync.nodes.conftest import (
    CASE_ID,
    OWNER_ACTOR_ID,
    PARTICIPANT_ACTOR_ID,
    _make_event,
    _to_persistable_entry,
)
from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.sync.nodes.note_effect import (
    ApplyNoteFromLedgerNode,
    ApplyRemoveNoteFromLedgerNode,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

NOTE_ID = "https://example.org/notes/note-01"


def _make_note_entry(note_id: str = NOTE_ID) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="https://example.org/activities/add-note",
            semantic_type="add_note_to_case",
            payload_snapshot={
                "id": "https://example.org/activities/add-note",
                "object": {"id": note_id},
            },
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )


@pytest.fixture
def case_with_notes(datalayer: SqliteDataLayer) -> VulnerabilityCase:
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="Test Case",
        attributed_to=OWNER_ACTOR_ID,
    )
    datalayer.save(case)
    return case


@pytest.mark.spec("SYNC-12-001")
@pytest.mark.spec("SYNC-12-002")
def test_apply_note_adds_to_case(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_with_notes: VulnerabilityCase,
) -> None:
    """Note ID is appended to the case's notes list."""
    assert case_with_notes is not None
    entry = _make_note_entry(NOTE_ID)
    event = _make_event(entry, actor_id=case_actor.id_)

    result = run_tree(
        bridge,
        tree=ApplyNoteFromLedgerNode(name="ApplyNote"),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
    )

    assert result.status == Status.SUCCESS
    updated = datalayer.read(CASE_ID)
    assert isinstance(updated, VulnerabilityCase)
    note_ids = [
        n if isinstance(n, str) else getattr(n, "id_", str(n))
        for n in updated.notes
    ]
    assert NOTE_ID in note_ids


@pytest.mark.spec("SYNC-12-003")
def test_apply_note_idempotent(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_with_notes: VulnerabilityCase,
) -> None:
    """Applying the same note twice does not duplicate it."""
    assert case_with_notes is not None
    entry = _make_note_entry(NOTE_ID)
    event = _make_event(entry, actor_id=case_actor.id_)

    for _ in range(2):
        result = run_tree(
            bridge,
            tree=ApplyNoteFromLedgerNode(name="ApplyNote"),
            actor_id=PARTICIPANT_ACTOR_ID,
            activity=event,
        )
        assert result.status == Status.SUCCESS

    updated = datalayer.read(CASE_ID)
    assert isinstance(updated, VulnerabilityCase)
    note_ids = [
        n if isinstance(n, str) else getattr(n, "id_", str(n))
        for n in updated.notes
    ]
    assert note_ids.count(NOTE_ID) == 1


@pytest.mark.spec("SYNC-12-001")
def test_apply_note_skips_missing_case(
    bridge: BTBridge, case_actor: VultronService
) -> None:
    """Node returns SUCCESS when the case is not in the local DataLayer."""
    entry = _make_note_entry(NOTE_ID)
    event = _make_event(entry, actor_id=case_actor.id_)

    result = run_tree(
        bridge,
        tree=ApplyNoteFromLedgerNode(name="ApplyNote"),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
    )

    assert result.status == Status.SUCCESS


def _make_remove_note_entry(note_id: str = NOTE_ID) -> CaseLedgerEntry:
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="https://example.org/activities/remove-note",
            semantic_type="remove_note_from_case",
            payload_snapshot={
                "id": "https://example.org/activities/remove-note",
                "object": {"id": note_id},
            },
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )


def _run_remove(
    bridge: BTBridge, case_actor: VultronService
) -> BTExecutionResult:
    event = _make_event(_make_remove_note_entry(), actor_id=case_actor.id_)
    return run_tree(
        bridge,
        tree=ApplyRemoveNoteFromLedgerNode(name="ApplyRemoveNote"),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=event,
    )


@pytest.mark.spec("SYNC-12-001")
@pytest.mark.spec("RSH-08-004")
def test_apply_remove_note_detaches_from_case(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_with_notes: VulnerabilityCase,
) -> None:
    """The note id leaves the replica's notes; other notes stay."""
    other = "https://example.org/notes/other"
    case_with_notes.notes.extend([NOTE_ID, other])
    datalayer.save(case_with_notes)

    assert _run_remove(bridge, case_actor).status == Status.SUCCESS

    updated = datalayer.read(CASE_ID)
    assert isinstance(updated, VulnerabilityCase)
    assert list(updated.notes) == [other]


@pytest.mark.spec("SYNC-12-003")
def test_apply_remove_note_idempotent_when_absent(
    bridge: BTBridge,
    datalayer: SqliteDataLayer,
    case_actor: VultronService,
    case_with_notes: VulnerabilityCase,
) -> None:
    assert case_with_notes is not None

    for _ in range(2):
        assert _run_remove(bridge, case_actor).status == Status.SUCCESS

    updated = datalayer.read(CASE_ID)
    assert isinstance(updated, VulnerabilityCase)
    assert list(updated.notes) == []


@pytest.mark.spec("SYNC-12-001")
def test_apply_remove_note_skips_missing_case(
    bridge: BTBridge, case_actor: VultronService
) -> None:
    assert _run_remove(bridge, case_actor).status == Status.SUCCESS


@pytest.mark.spec("CM-23-016")
def test_apply_note_stores_a_note_the_seeded_case_already_names(
    bridge: BTBridge, datalayer: SqliteDataLayer, case_actor: VultronService
) -> None:
    """A replica seeded from a case copy holds the note's id but not the note,
    which the copy names by id only; the replayed entry stores it (#5052)."""
    datalayer.save(
        make(
            as_VulnerabilityCase,
            id_=CASE_ID,
            name="Seeded case",
            attributed_to=OWNER_ACTOR_ID,
            notes=[NOTE_ID],
        )
    )
    entry = _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=0,
            object_id="https://example.org/activities/add-note",
            semantic_type="add_note_to_case",
            payload_snapshot={
                "id": "https://example.org/activities/add-note",
                "object": {
                    "id": NOTE_ID,
                    "type": "Note",
                    "published": "2026-01-01T00:00:00+00:00",
                    "content": "seeded note",
                    "context": CASE_ID,
                },
            },
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )

    result = run_tree(
        bridge,
        tree=ApplyNoteFromLedgerNode(name="ApplyNote"),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=_make_event(entry, actor_id=case_actor.id_),
    )

    assert result.status == Status.SUCCESS
    note = datalayer.read(NOTE_ID)
    assert note is not None
    assert getattr(note, "content", None) == "seeded note"
    case = datalayer.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    assert case.notes == [NOTE_ID]
