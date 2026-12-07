#!/usr/bin/env python
"""End-to-end: a held ledger entry's effects, applied once and only when due.

A replica holds an ``Add(CaseLedgerEntry)`` it cannot apply yet: one that
arrives ahead of its predecessor (SYNC-14) or before the case that anchors
its genesis hash (SYNC-15).  The held ``Add`` is replayed through the inbox
once it can extend the chain (SYNC-14-009).  These tests drive the real
chain (``run_inbox_pipeline``, the FastAPI adapters, the production
dispatcher and the received use cases) and watch the one effect slot the
entries reach, the note attachment, to show *when* each entry's effect runs
relative to the entry's own storage.
"""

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

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

import pytest
from py_trees.common import Status

from test.adapters.driving.fastapi._ledger_inbox import (
    ReplicaInbox,
    case_with_roster,
    replica_inbox,
)
from test.support.act_clock import ACT_AT
from test.support.case_manager import add_case_manager_participant
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.behaviors.sync.nodes.note_effect import (
    ApplyNoteFromLedgerNode,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.services.held_ledger_announces import held_ledger_announces
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import announce_vulnerability_case_activity

_CASE_MANAGER = "https://example.org/actors/case-manager-he"
_RECEIVER = "https://example.org/actors/receiver-he"
_CASE_ID = "https://example.org/cases/case-held-effects"


@pytest.fixture
def inbox() -> Iterator[ReplicaInbox]:
    """The receiving replica's own store, behind the production dispatcher."""
    with replica_inbox(_RECEIVER, _CASE_MANAGER) as replica:
        yield replica


def _note_id(index: int) -> str:
    return f"https://example.org/notes/held-effects-{index}"


def _note_chain(genesis_hash: str, length: int) -> list[CaseLedgerEntry]:
    """*length* ``add_note_to_case`` entries, each attaching its own note."""
    entries: list[CaseLedgerEntry] = []
    prev = genesis_hash
    for index in range(length):
        act_id = f"https://example.org/activities/he-{index}"
        record = HashChainLedgerRecord(
            case_id=_CASE_ID,
            log_index=index,
            object_id=act_id,
            semantic_type="add_note_to_case",
            payload_snapshot={
                "id": act_id,
                "type": "Add",
                "actor": _CASE_MANAGER,
                "object": {
                    "id": _note_id(index),
                    "type": "Note",
                    "content": f"note {index}",
                    "published": "2026-01-01T00:00:00+00:00",
                    "context": _CASE_ID,
                },
                "target": _CASE_ID,
            },
            prev_log_hash=prev,
            received_at=ACT_AT,
        )
        entry = _to_persistable_entry(record)
        entries.append(entry)
        prev = entry.entry_hash
    return entries


@dataclass
class _EffectRun:
    """One run of the note-attachment effect, as the store stood then."""

    entry_id: str
    entry_already_stored: bool


@dataclass
class _EffectLog:
    runs: list[_EffectRun] = field(default_factory=list)

    def runs_for(self, entry: CaseLedgerEntry) -> list[_EffectRun]:
        return [run for run in self.runs if run.entry_id == entry.id_]


@pytest.fixture
def effects(monkeypatch: pytest.MonkeyPatch) -> _EffectLog:
    """Record each run of the note-attachment effect, and what was stored.

    The effect node is the real one; the wrapper only notes, before it runs,
    whether the entry it applies is already in the replica's ledger.
    """
    log = _EffectLog()
    real_update = ApplyNoteFromLedgerNode.update

    def _recording(self: ApplyNoteFromLedgerNode) -> Status:
        entry = self._get_entry()
        assert self.datalayer is not None
        log.runs.append(
            _EffectRun(
                entry_id=entry.id_,
                entry_already_stored=self.datalayer.read(entry.id_)
                is not None,
            )
        )
        return real_update(self)

    monkeypatch.setattr(ApplyNoteFromLedgerNode, "update", _recording)
    return log


def _attached_notes(dl: SqliteDataLayer) -> list[str]:
    case = dl.read(_CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    return [str(_as_id(note)) for note in case.notes]


def _seeded_case(dl: SqliteDataLayer) -> VulnerabilityCase:
    case = make(VulnerabilityCase, id_=_CASE_ID, attributed_to=_CASE_MANAGER)
    add_case_manager_participant(dl, case, _CASE_MANAGER)
    return case


@pytest.mark.spec("SYNC-14-004")
def test_a_drained_entry_has_its_effect_applied_before_it_is_stored(
    inbox: ReplicaInbox, effects: _EffectLog
) -> None:
    """The held successor's effect runs while its entry is not yet stored,
    and the drain leaves both the effect and the entry in the replica."""
    case = _seeded_case(inbox.dl)
    e0, e1 = _note_chain(case.genesis_hash, 2)

    # e1 arrives first: a forward gap, so its Add is held (SYNC-14-001)
    # and its effect does not run.
    add_e1 = inbox.add_entry(e1)
    inbox.deliver(add_e1)
    inbox.assert_held(add_e1)
    assert len(held_ledger_announces(inbox.dl, _CASE_ID)) == 1
    assert effects.runs_for(e1) == []

    # e0 closes the gap; its commit drains the held e1.
    add_e0 = inbox.add_entry(e0)
    inbox.deliver(add_e0)

    inbox.assert_applied(add_e0)
    inbox.assert_applied(add_e1)
    assert inbox.stored([e0, e1]) == [True, True]
    assert held_ledger_announces(inbox.dl, _CASE_ID) == []
    # The drained entry's effect ran once, before the entry was persisted.
    assert effects.runs_for(e1) == [
        _EffectRun(entry_id=e1.id_, entry_already_stored=False)
    ]
    assert _attached_notes(inbox.dl) == [_note_id(0), _note_id(1)]


@pytest.mark.spec("SYNC-14-007")
def test_the_drain_does_not_reapply_an_entry_stored_since_it_was_held(
    inbox: ReplicaInbox, effects: _EffectLog
) -> None:
    """An entry committed between its hold and its replay is skipped.

    The held ``Add`` of e1 is queued for replay by e0's commit, but before
    the queue runs a second ``Add`` of the same entry (the CASE_MANAGER's
    replay after the gap Reject) is delivered and applied.  The queued
    replay then reaches an entry already in the local ledger.
    """
    case = _seeded_case(inbox.dl)
    e0, e1 = _note_chain(case.genesis_hash, 2)

    inbox.deliver(inbox.add_entry(e1))
    assert len(held_ledger_announces(inbox.dl, _CASE_ID)) == 1

    # e0's commit queues the held Add for replay, which has not run yet.
    inbox.deliver_only(inbox.add_entry(e0))
    assert len(inbox.dl.inbox_list()) == 1
    assert inbox.stored([e0, e1]) == [True, False]

    # A second Add of e1 applies it in order.
    second_e1 = inbox.add_entry(e1)
    inbox.deliver_only(second_e1)
    inbox.assert_applied(second_e1)
    assert inbox.stored([e0, e1]) == [True, True]
    assert len(effects.runs_for(e1)) == 1

    # The drain's queued replay now finds e1 stored and applies nothing.
    inbox.replay_queue()

    assert inbox.dl.inbox_list() == []
    assert len(effects.runs_for(e1)) == 1
    assert _attached_notes(inbox.dl) == [_note_id(0), _note_id(1)]


def _announced_case() -> VulnerabilityCase:
    """The case as the CASE_MANAGER announces it: its roster inline."""
    return case_with_roster(
        _CASE_ID, _CASE_MANAGER, {_CASE_MANAGER: CVDRole.CASE_MANAGER}
    )


@pytest.mark.spec("SYNC-15-006")
def test_an_entry_before_the_genesis_hash_is_not_treated_as_committed(
    inbox: ReplicaInbox, effects: _EffectLog
) -> None:
    """With no genesis hash the entry is not stored in the local ledger, so
    nothing treats it as committed: once the case is seeded, the drain
    applies its effect rather than skipping it as already stored."""
    case = _announced_case()
    (e0,) = _note_chain(case.genesis_hash, 1)
    inbox.expect_case_from(_CASE_ID, _CASE_MANAGER)

    add_e0 = inbox.add_entry(e0)
    inbox.deliver(add_e0)

    inbox.assert_held(add_e0)
    assert inbox.dl.read(_CASE_ID) is None, "the genesis hash is unavailable"
    assert inbox.stored([e0]) == [False]
    assert list(inbox.dl.list_objects("CaseLedgerEntry")) == []

    seed = delivered_body(
        announce_vulnerability_case_activity(
            case,
            actor=_CASE_MANAGER,
            to=[_RECEIVER],
            context=_CASE_ID,
            at=authored_at(),
        )
    )
    inbox.deliver(seed)

    inbox.assert_applied(seed)
    inbox.assert_applied(add_e0)

    # Not skipped by the already-stored check (SYNC-12-003): its effect
    # runs, with the entry not yet in the ledger, and then it is stored.
    assert effects.runs_for(e0) == [
        _EffectRun(entry_id=e0.id_, entry_already_stored=False)
    ]
    assert inbox.stored([e0]) == [True]
    assert _attached_notes(inbox.dl) == [_note_id(0)]


@pytest.mark.spec("SYNC-15-007")
def test_no_effect_of_an_entry_runs_before_the_genesis_hash(
    inbox: ReplicaInbox, effects: _EffectLog
) -> None:
    """Entries received before the case arrives reach no effect slot, and
    write nothing the note effect writes: no case, no note."""
    case = _announced_case()
    entries = _note_chain(case.genesis_hash, 2)
    inbox.expect_case_from(_CASE_ID, _CASE_MANAGER)

    adds = [inbox.add_entry(entry) for entry in entries]
    for body in adds:
        inbox.deliver(body)

    for body in adds:
        inbox.assert_held(body)
    assert len(held_ledger_announces(inbox.dl, _CASE_ID)) == 2
    assert effects.runs == []
    assert inbox.dl.read(_CASE_ID) is None
    assert [inbox.dl.read(_note_id(i)) for i in range(2)] == [None, None]
