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

"""Read what a store's canonical case ledger holds, for test assertions."""

from collections.abc import Callable, Iterator
from typing import Any, Protocol, cast

import py_trees
import pytest

from test.support.act_clock import ACT_AT
from test.support.objects import with_times
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_consent_semantic_types import (
    UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE,
)
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.ledger_position import (
    EMPTY_LEDGER_LOG_INDEX,
    LedgerPosition,
)
from vultron.core.models.protocols import PersistableModel
from vultron.core.participants.authority import resolve_case_manager_id
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.datalayer import DataLayer
from vultron.core.predicates.addressing import snapshot_actor_id
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM


def committed_semantic_types(dl: DataLayer, case_id: str) -> list[str]:
    """``semantic_type`` of every ledger entry committed for *case_id*."""
    return [
        str(entry.semantic_type)
        for entry in dl.list_objects("CaseLedgerEntry")
        if isinstance(entry, CaseLedgerEntry) and entry.context == case_id
    ]


def ledger_entries(dl: DataLayer, case_id: str) -> list[CaseLedgerEntry]:
    """Every ledger entry committed for *case_id*, in chain order."""
    entries = [
        entry
        for entry in dl.list_objects("CaseLedgerEntry")
        if isinstance(entry, CaseLedgerEntry) and entry.context == case_id
    ]
    return sorted(entries, key=lambda entry: entry.log_index)


def chain_tail(dl: CasePersistence, case: VulnerabilityCase) -> LedgerPosition:
    """The position of *dl*'s last entry for *case*: index -1 and its genesis
    hash when it holds none (CLP-08-004)."""
    entries = ledger_entries(cast(DataLayer, dl), case.id_)
    if not entries:
        return LedgerPosition(
            log_index=EMPTY_LEDGER_LOG_INDEX, entry_hash=case.genesis_hash
        )
    last = entries[-1]
    return LedgerPosition(log_index=last.log_index, entry_hash=last.entry_hash)


_CASE_SLOTS = ("object", "target")
"""The snapshot members a carried case can sit in."""


def case_snapshot_position_violations(
    entries: list[CaseLedgerEntry], manager_id: str
) -> list[str]:
    """Each entry whose snapshot carries the case at a position it may not name.

    No entry's snapshot may name the entry itself or a later one, or its hash
    would depend on itself; one the CASE_MANAGER authors names exactly the
    position before it (SYNC-16-005).  A received activity carries the
    sender's copy, at whatever position the sender held.
    """
    found: list[str] = []
    for entry in entries:
        before = LedgerPosition(
            log_index=entry.log_index - 1, entry_hash=entry.prev_log_hash
        )
        authored = (
            snapshot_actor_id(entry.payload_snapshot.get("actor"))
            == manager_id
        )
        # A case travels as the activity's object (Create, Update) or its
        # target (the full-case Invite).
        for slot in _CASE_SLOTS:
            carried = entry.payload_snapshot.get(slot)
            if not (
                isinstance(carried, dict)
                and carried.get("type") == "VulnerabilityCase"
                and isinstance(carried.get("ledgerPosition"), dict)
            ):
                continue
            named = LedgerPosition.model_validate(carried["ledgerPosition"])
            if named.log_index >= entry.log_index:
                found.append(
                    f"entry {entry.log_index} ({entry.semantic_type}) carries"
                    f" the case as its {slot} at its own or a later position"
                    f" {named.log_index}"
                )
            elif authored and named != before:
                found.append(
                    f"entry {entry.log_index} ({entry.semantic_type}) carries"
                    f" the case as its {slot} at {named.log_index}, not the"
                    " position before it"
                )
    return found


def case_position_mismatch(dl: CasePersistence, case_id: str) -> str | None:
    """Why *dl*'s case does not name its chain tail, or ``None`` when it does."""
    case = dl.read_case(case_id)
    if case is None:
        return f"case '{case_id}' is not stored"
    tail = chain_tail(dl, case)
    if case.ledger_position == tail:
        return None
    return (
        f"case '{case_id}' in the store of '{getattr(dl, 'actor_id', '?')}'"
        f" names {case.ledger_position}, but its chain ends at {tail}"
    )


def assert_case_at_chain_tail(dl: CasePersistence, case_id: str) -> None:
    """The stored case names the tail of *dl*'s chain (SYNC-16-005)."""
    mismatch = case_position_mismatch(dl, case_id)
    assert mismatch is None, mismatch


class LedgerStore(Protocol):
    """The signature of :func:`~vultron.core.sync_helpers.store_ledger_entry`."""

    def __call__(
        self,
        entry: CaseLedgerEntry,
        dl: CasePersistence,
        *,
        replica: bool = True,
    ) -> None: ...


def checking_each_commit(
    store: LedgerStore,
    failures: list[str],
) -> LedgerStore:
    """*store* (the CASE_MANAGER's commit) checking the case before each entry.

    Before each commit the stored case must still name the chain tail the
    last commit left, so a write between two commits that put the position
    back is caught at the next commit, not hidden by it (SYNC-16-005).  Each
    mismatch is appended to *failures*, naming the entry about to commit.
    """

    def _checked(
        entry: CaseLedgerEntry, dl: CasePersistence, *, replica: bool = True
    ) -> None:
        mismatch = case_position_mismatch(dl, entry.context)
        if mismatch is not None:
            failures.append(
                f"before committing entry {entry.log_index}"
                f" ({entry.semantic_type}): {mismatch}"
            )
        store(entry, dl, replica=replica)

    return _checked


def with_genesis(
    case: VulnerabilityCase, genesis_hash: str
) -> VulnerabilityCase:
    """*case* re-anchored on *genesis_hash*, still at its empty ledger.

    A test that seeds a replica a clock tick after the manager's store gives
    it the manager's genesis hash; the empty ledger's position names that hash
    (CLP-08-004), so both move together, validated.
    """
    return VulnerabilityCase.model_validate(
        with_times(
            VulnerabilityCase,
            {
                **case.model_dump(),
                "genesis_hash": genesis_hash,
                "ledger_position": {
                    "log_index": EMPTY_LEDGER_LOG_INDEX,
                    "entry_hash": genesis_hash,
                },
            },
        )
    )


def is_consent_row_update(
    entry: CaseLedgerEntry,
    state: EmbargoConsentState,
    participant_id: str | None = None,
) -> bool:
    """Whether *entry* is the CASE_MANAGER's ``Update(EmbargoConsent)`` to *state*.

    An invitation expiry is the ``TIMED_OUT`` row's ``Update`` and an
    honoured late Accept the ``AGREED`` row's (CM-28-009, EMB-17-002,
    ADR-0140).  *participant_id*, when given, must be the row's participant.
    """
    if entry.semantic_type != UPDATE_EMBARGO_CONSENT_SEMANTIC_TYPE:
        return False
    row = entry.payload_snapshot.get("object")
    if not isinstance(row, dict) or row.get("state") != state.value:
        return False
    return participant_id is None or (
        snapshot_actor_id(row.get("attributedTo")) == participant_id
    )


def consent_row_updates(
    dl: DataLayer,
    case_id: str,
    state: EmbargoConsentState,
    participant_id: str | None = None,
) -> list[CaseLedgerEntry]:
    """*case_id*'s ``Update(EmbargoConsent)`` entries to *state*, in order."""
    return [
        entry
        for entry in ledger_entries(dl, case_id)
        if is_consent_row_update(entry, state, participant_id)
    ]


def commit_case_manager_closure(dl: DataLayer, case_id: str) -> None:
    """Append the CASE_MANAGER's own ``RM.CLOSED`` status entry to *case_id*.

    That entry is the owner-close write boundary (CM-23-002 step 2,
    CM-23-013): once the ledger holds it the case is fully closed.  The
    CASE_MANAGER is the one *dl*'s case names.  Only the entry is written:
    every closure check reads the ledger, never the CASE_MANAGER's
    participant record.  Chained to the current tail, so the case's ledger
    stays a valid chain.
    """
    case = dl.read(case_id)
    assert isinstance(case, VulnerabilityCase), f"no case '{case_id}' held"
    manager_id = resolve_case_manager_id(case, cast(CasePersistence, dl))
    assert manager_id is not None, f"case '{case_id}' names no CASE_MANAGER"
    entries = ledger_entries(dl, case_id)
    dl.create(
        _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=case_id,
                log_index=entries[-1].log_index + 1 if entries else 0,
                object_id=f"{case_id}/activities/case-manager-closed",
                semantic_type=(
                    MessageSemantics.ADD_PARTICIPANT_STATUS_TO_PARTICIPANT.value
                ),
                payload_snapshot={
                    "id": f"{case_id}/activities/case-manager-closed",
                    "type": "Add",
                    "actor": manager_id,
                    "object": {
                        "type": "ParticipantStatus",
                        "attributedTo": manager_id,
                        "rmState": RM.CLOSED.value,
                    },
                },
                prev_log_hash=entries[-1].entry_hash if entries else "0" * 64,
                received_at=ACT_AT,
            )
        )
    )


def creation_entry_sequence(
    dl: DataLayer, case: VulnerabilityCase
) -> list[tuple[str, str]]:
    """The ``(semantic_type, object id)`` entries creating *case* commits.

    One rule for every creation path, read off the resulting case file: the
    genesis ``create_case``, each embargo the register names (#5122), each
    linked report, each vulnerability item and case reference (CLP-07-021),
    each participant's record
    created with its first status and then its later statuses, in roster
    order, then each case status (CLP-07-013, CM-23-007).  Two paths that
    produce the same case therefore commit the same sequence.
    """
    sequence = [("create_case", case.id_)]
    sequence += [
        ("create_embargo_event", embargo.id_)
        for embargo in case.embargo_register
    ]
    sequence += [
        ("add_report_to_case", str(_as_id(report)))
        for report in case.vulnerability_reports
    ]
    sequence += [
        ("add_vulnerability_item_to_case", str(_as_id(item)))
        for item in case.vulnerability_items
    ]
    sequence += [
        ("add_case_reference_to_case", str(_as_id(reference)))
        for reference in case.case_references
    ]
    for participant_ref in case.case_participants:
        participant = dl.read(str(_as_id(participant_ref)))
        assert isinstance(participant, CaseParticipant), participant_ref
        sequence.append(("add_case_participant_to_case", participant.id_))
        sequence += [
            ("add_participant_status_to_participant", status.id_)
            for status in participant.participant_statuses[1:]
        ]
    sequence += [
        ("add_case_status_to_case", str(_as_id(status)))
        for status in case.case_statuses
    ]
    return sequence


def fail_commits(
    monkeypatch: pytest.MonkeyPatch,
    *,
    allowed: int = 0,
    when: Callable[[dict[str, Any]], bool] = lambda _entry: True,
    raises: Exception | None = None,
) -> list[str]:
    """Make the actor's own ledger commits fail, after *allowed* succeed.

    Every commit runs the one commit subtree, so its
    :class:`~vultron.core.behaviors.sync.ledger_entry_input.LedgerEntryScope`
    is replaced with one that fails, as a refused commit fails, without
    recording the entry.  Only entries whose fields
    (:class:`~vultron.core.behaviors.sync.ledger_entry_input.LedgerEntryToCommit`,
    as a dict) satisfy *when* are counted and failed; any other commit runs
    as normal.  A received act's own entry
    (:class:`~vultron.core.behaviors.case.nodes.lifecycle.CommitCaseLedgerEntryNode`)
    is never counted: the helper fails the entries an act commits of its
    own.  With *raises*, a counted commit past *allowed* raises it instead,
    as a store fault inside the commit does.

    Returns:
        The ``object_id`` of every counted commit, in order, as it is made.
    """
    from vultron.core.behaviors.case.nodes.lifecycle import (
        CommitCaseLedgerEntryNode,
    )
    from vultron.core.behaviors.sync import ledger_entry_input

    scope = ledger_entry_input.LedgerEntryScope
    original = scope.tick
    seen: list[str] = []

    def _tick(
        self: ledger_entry_input.LedgerEntryScope,
    ) -> Iterator[py_trees.behaviour.Behaviour]:
        entry = ledger_entry_input.held_ledger_entry()
        received = isinstance(self.parent, CommitCaseLedgerEntryNode)
        if entry is not None and not received and when(entry.model_dump()):
            seen.append(entry.object_id)
            if len(seen) > allowed:
                ledger_entry_input.consume_ledger_entry()
                if raises is not None:
                    raise raises
                self.stop(py_trees.common.Status.FAILURE)
                self.feedback_message = "ForcedCommitFailure"
                yield self
                return
        yield from original(self)

    monkeypatch.setattr(scope, "tick", _tick)
    return seen


def record_sends_and_commits(
    monkeypatch: pytest.MonkeyPatch, actor_id: str
) -> list[tuple[str, str]]:
    """Record, in order, what *actor_id*'s store queues and commits.

    Each outbox append that queues an activity adds ``("queued", activity
    id)``; each ledger entry the store commits adds ``(semantic_type, object
    id)``.  The one list shows whether a sent activity reached the outbox
    before the entry recording it (ADR-0119).

    Returns:
        The list, filled in as the code under test runs.
    """
    from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer

    events: list[tuple[str, str]] = []
    original_append = SqliteDataLayer.outbox_append
    original_save = SqliteDataLayer.save

    def _append(self: SqliteDataLayer, activity_id: str) -> bool:
        queued = original_append(self, activity_id)
        if queued and self.actor_id == actor_id:
            events.append(("queued", activity_id))
        return queued

    def _save(self: SqliteDataLayer, obj: PersistableModel) -> None:
        is_new_entry = (
            isinstance(obj, CaseLedgerEntry)
            and self.actor_id == actor_id
            and self.read(obj.id_) is None
        )
        result = original_save(self, obj)
        if is_new_entry:
            assert isinstance(obj, CaseLedgerEntry)
            events.append((str(obj.semantic_type), str(obj.log_object_id)))
        return result

    monkeypatch.setattr(SqliteDataLayer, "outbox_append", _append)
    monkeypatch.setattr(SqliteDataLayer, "save", _save)
    return events
