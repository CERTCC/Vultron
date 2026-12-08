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
"""Direct tests for the held case copy service (SYNC-16-007, SYNC-16-023).

The use-case tests in ``test/core/use_cases/received/test_replica_projection.py``
reach these through the Announce and add-log-entry trees; these pin each
operation on its own.
"""

from collections.abc import Iterator

import pytest

from test.support.act_clock import ACT_AT
from test.support.objects import make
from test.support.received import received_record
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.held_case_copy import HeldCaseCopy
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
    ReceivedStage,
)
from vultron.core.services.held_case_copies import (
    chain_reached_held_copy,
    entry_ahead_of_held_copy,
    entry_conflicts_with_held_copy,
    entry_reflected_by_held_copy,
    forget_held_case_copy,
    held_case_copy,
    hold_case_copy,
    named_record_ids,
)
from vultron.core.services.received_holding import discard_holding
from vultron.core.sync_helpers import (
    chain_genesis_hash,
    stated_ledger_position,
    store_ledger_entry,
)
from vultron.errors import VultronValidationError, VultronWiringError

_CASE = "https://example.org/cases/held-copy-service"
_OWNER = "https://example.org/actors/owner"
_RECEIVER = "https://example.org/actors/receiver"
_FIRST = "https://example.org/activities/announce-1"
_SECOND = "https://example.org/activities/announce-2"


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    db = SqliteDataLayer("sqlite:///:memory:", actor_id=_RECEIVER)
    yield db
    db.close()


def _copy(
    position: LedgerPosition | None = None, **names: object
) -> VulnerabilityCase:
    case = make(VulnerabilityCase, id_=_CASE, attributed_to=_OWNER)
    update: dict[str, object] = dict(names)
    if position is not None:
        update["ledger_position"] = position
    return case.model_copy(update=update)


def _intake(dl: SqliteDataLayer, activity_id: str) -> None:
    """Record *activity_id* as intake does, in holding, owing nothing."""
    dl.save(
        ReceivedActivityRecord(
            activity_id=activity_id,
            received_body="{}",
            stage=ReceivedStage.HELD,
            replay_owed=False,
            received_at=ACT_AT,
        )
    )


def _chain(genesis: str, length: int) -> list[CaseLedgerEntry]:
    entries: list[CaseLedgerEntry] = []
    prev = genesis
    for index in range(length):
        entry = HashChainLedgerRecord(
            case_id=_CASE,
            log_index=index,
            object_id=f"https://example.org/activities/e-{index}",
            semantic_type="test_event",
            payload_snapshot={
                "id": f"https://example.org/activities/e-{index}",
                "index": index,
            },
            prev_log_hash=prev,
            received_at=ACT_AT,
        ).to_ledger_entry()
        entries.append(entry)
        prev = entry.entry_hash
    return entries


def _hold(
    dl: SqliteDataLayer,
    position: LedgerPosition,
    activity_id: str = _FIRST,
    *,
    base: VulnerabilityCase | None = None,
) -> VulnerabilityCase:
    """Hold *base*, or a fresh copy, at *position* as the Announce tree does."""
    copy = (base or _copy()).model_copy(update={"ledger_position": position})
    _intake(dl, activity_id)
    hold_case_copy(dl, copy, activity_id)
    return copy


@pytest.mark.spec("SYNC-16-007")
def test_a_held_copy_is_found_by_its_case_and_owes_its_replay(
    dl: SqliteDataLayer,
) -> None:
    at = LedgerPosition(log_index=2, entry_hash="ab" * 32)
    copy = _hold(dl, at)

    held = held_case_copy(dl, _CASE)

    assert held is not None
    assert held.position == at
    assert held.genesis_hash == copy.genesis_hash
    record = received_record(dl, _FIRST)
    assert record is not None
    assert record.replay_owed


@pytest.mark.spec("SYNC-16-007")
def test_a_row_whose_announce_owes_no_replay_is_no_held_copy(
    dl: SqliteDataLayer,
) -> None:
    """The replay released the body, or a replay that did not adopt left the
    row behind: nothing will replay it, so nothing waits on it."""
    _hold(dl, LedgerPosition(log_index=2, entry_hash="ab" * 32))
    discard_holding(dl, _FIRST)

    assert isinstance(dl.read(HeldCaseCopy.build_id(_CASE)), HeldCaseCopy)
    assert held_case_copy(dl, _CASE) is None


@pytest.mark.spec("SYNC-16-006")
@pytest.mark.spec("SYNC-16-007")
def test_a_newer_copy_replaces_the_held_one_body_and_all(
    dl: SqliteDataLayer,
) -> None:
    _hold(dl, LedgerPosition(log_index=2, entry_hash="ab" * 32))
    newer = LedgerPosition(log_index=4, entry_hash="cd" * 32)

    _hold(dl, newer, _SECOND)

    held = held_case_copy(dl, _CASE)
    assert held is not None
    assert held.activity_id == _SECOND
    assert held.position == newer
    assert received_record(dl, _FIRST) is None


@pytest.mark.spec("SYNC-16-007")
def test_a_copy_intake_did_not_record_cannot_be_held(
    dl: SqliteDataLayer,
) -> None:
    with pytest.raises(VultronWiringError, match="not in holding"):
        hold_case_copy(
            dl,
            _copy(LedgerPosition(log_index=1, entry_hash="ab" * 32)),
            _FIRST,
        )
    assert dl.read(HeldCaseCopy.build_id(_CASE)) is None


@pytest.mark.spec("CM-23-016")
def test_the_held_copy_keeps_the_ids_its_case_names_but_does_not_carry() -> (
    None
):
    note = f"{_CASE}/notes/n-1"
    status = f"{_CASE}/statuses/s-1"
    proposal = f"{_CASE}/embargo_events/proposal"
    copy = _copy(
        notes=[note],
        case_statuses=[status],
        pending_embargo_proposal_index={"proposer": proposal},
    )

    assert named_record_ids(copy) == sorted([note, status, proposal])


@pytest.mark.spec("SYNC-16-023")
@pytest.mark.spec("SYNC-16-025")
def test_the_entries_judged_against_a_held_copy(dl: SqliteDataLayer) -> None:
    """Before and at the copy's position: reflected; at it with another
    hash: a conflict; past it: ahead, waiting for the adoption."""
    base = _copy()
    entries = _chain(base.genesis_hash, 4)
    _hold(
        dl,
        LedgerPosition(log_index=2, entry_hash=entries[2].entry_hash),
        base=base,
    )
    rival = entries[2].model_copy(update={"entry_hash": "ef" * 32})

    assert [entry_reflected_by_held_copy(e, dl) for e in entries] == [
        True,
        True,
        True,
        False,
    ]
    assert entry_conflicts_with_held_copy(rival, dl)
    assert not entry_conflicts_with_held_copy(entries[2], dl)
    assert entry_ahead_of_held_copy(entries[3], dl)
    assert not entry_ahead_of_held_copy(entries[2], dl)


@pytest.mark.spec("SYNC-16-005")
@pytest.mark.spec("SYNC-16-024")
@pytest.mark.spec("CLP-08-004")
def test_a_chain_stored_for_a_held_copy_has_no_case_to_move(
    dl: SqliteDataLayer,
) -> None:
    """Before the participant holds the case, the held copy's genesis hash
    anchors the chain, each reflected entry is stored with no case to move,
    and the participant states the empty ledger's position."""
    base = _copy()
    genesis = base.genesis_hash
    entries = _chain(genesis, 3)
    at = LedgerPosition(log_index=2, entry_hash=entries[2].entry_hash)
    _hold(dl, at, base=base)

    assert chain_genesis_hash(_CASE, dl) == genesis
    for entry in entries:
        assert store_ledger_entry(entry, dl) is None

    assert dl.read_case(_CASE) is None
    assert stated_ledger_position(_CASE, dl) == LedgerPosition(
        log_index=-1, entry_hash=genesis
    )
    assert chain_reached_held_copy(
        dl, _CASE, entries[2].log_index, entries[2].entry_hash
    )
    assert not chain_reached_held_copy(
        dl, _CASE, entries[1].log_index, entries[1].entry_hash
    )
    forget_held_case_copy(dl, _CASE)
    assert dl.read(HeldCaseCopy.build_id(_CASE)) is None


@pytest.mark.spec("SYNC-18-001")
def test_a_store_with_neither_case_nor_copy_states_its_chain_or_nothing(
    dl: SqliteDataLayer,
) -> None:
    """With no case and no copy there is no genesis anchor to state."""
    with pytest.raises(VultronValidationError):
        stated_ledger_position(_CASE, dl)
    entry = _chain(_copy().genesis_hash, 1)[0]
    dl.save(entry)

    assert stated_ledger_position(_CASE, dl) == LedgerPosition(
        log_index=entry.log_index, entry_hash=entry.entry_hash
    )
