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
"""A replica copies an admitted product status onto its vendor's record (CM-37).

The CASE_MANAGER commits an admitted product status as the author's own
``Add``, with the vendor's participant record as its target (CLP-07-013).
The replica appends it to that record, as the entry states, beside every
other author's statuses (CM-37-002, CM-23-016).
"""

import logging
from typing import Any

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
from test.support.products import PRODUCT_ID, product, vendor_record
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.sync.nodes import ApplyProductStatusFromLedgerNode
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant

VENDOR_ACTOR_ID = "https://example.org/actors/widget-vendor"
COORDINATOR_ACTOR_ID = "https://example.org/actors/coordinator"
ITEM_ID = f"{CASE_ID}/items/1"

_STAMP = {"published": ACT_AT.isoformat(), "updated": ACT_AT.isoformat()}


def _status(status_id: str, author: str, *lists: str) -> dict[str, Any]:
    return {
        "type": "ProductStatus",
        "id": status_id,
        "attributedTo": author,
        "context": CASE_ID,
        "product": PRODUCT_ID,
        "vulnerabilityItem": ITEM_ID,
        "productStatus": list(lists),
        **_STAMP,
    }


def _entry(
    record: dict[str, Any] | str, target: str, author: str
) -> CaseLedgerEntry:
    status_id = record["id"] if isinstance(record, dict) else record
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=1,
            object_id=status_id,
            semantic_type="add_product_status_to_participant",
            payload_snapshot={
                "type": "Add",
                "id": f"{status_id}/add",
                "actor": author,
                "context": CASE_ID,
                "target": target,
                "object": record,
            },
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )


@pytest.fixture
def vendor(datalayer: SqliteDataLayer) -> CaseParticipant:
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    record = vendor_record(VENDOR_ACTOR_ID, products=[product()])
    case.add_participant(record)
    datalayer.save(record)
    datalayer.save(case)
    return record


def _run(bridge: BTBridge, entry: CaseLedgerEntry) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=ApplyProductStatusFromLedgerNode(name="ProductStatus"),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=_make_event(entry, actor_id=OWNER_ACTOR_ID),
    )


def _statuses(
    datalayer: SqliteDataLayer, record: CaseParticipant
) -> list[Any]:
    stored = datalayer.read(record.id_)
    assert isinstance(stored, CaseParticipant)
    return stored.product_statuses


@pytest.mark.spec("CM-37-002", "CM-23-016")
def test_each_authors_status_is_appended_beside_the_others(
    datalayer: SqliteDataLayer, bridge: BTBridge, vendor: CaseParticipant
) -> None:
    vendors = _status(f"{PRODUCT_ID}/s/1", VENDOR_ACTOR_ID, "known_affected")
    coordinators = _status(
        f"{PRODUCT_ID}/s/2", COORDINATOR_ACTOR_ID, "known_not_affected"
    )

    for status, author in (
        (vendors, VENDOR_ACTOR_ID),
        (coordinators, COORDINATOR_ACTOR_ID),
    ):
        result = _run(bridge, _entry(status, vendor.id_, author))
        assert result.status == Status.SUCCESS, result.feedback_message

    assert [s.attributed_to for s in _statuses(datalayer, vendor)] == [
        VENDOR_ACTOR_ID,
        COORDINATOR_ACTOR_ID,
    ]


def test_a_replayed_add_appends_the_status_once(
    datalayer: SqliteDataLayer,
    bridge: BTBridge,
    vendor: CaseParticipant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A replay is an idempotent no-op, so it warns of nothing."""
    entry = _entry(
        _status(f"{PRODUCT_ID}/s/1", VENDOR_ACTOR_ID, "fixed"),
        vendor.id_,
        VENDOR_ACTOR_ID,
    )
    _run(bridge, entry)

    with caplog.at_level(logging.DEBUG):
        result = _run(bridge, entry)

    assert result.status == Status.SUCCESS, result.feedback_message
    assert len(_statuses(datalayer, vendor)) == 1
    assert "idempotent no-op" in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_an_add_targeting_no_held_record_writes_nothing(
    datalayer: SqliteDataLayer, bridge: BTBridge, vendor: CaseParticipant
) -> None:
    entry = _entry(
        _status(f"{PRODUCT_ID}/s/1", VENDOR_ACTOR_ID, "fixed"),
        "https://example.org/participants/unknown",
        VENDOR_ACTOR_ID,
    )

    result = _run(bridge, entry)

    assert result.status == Status.SUCCESS, result.feedback_message
    assert _statuses(datalayer, vendor) == []


@pytest.mark.spec("SYNC-12-004")
def test_an_add_naming_its_status_by_id_only_fails(
    datalayer: SqliteDataLayer, bridge: BTBridge, vendor: CaseParticipant
) -> None:
    result = _run(
        bridge, _entry(f"{PRODUCT_ID}/s/1", vendor.id_, VENDOR_ACTOR_ID)
    )

    assert result.status == Status.FAILURE
    assert _statuses(datalayer, vendor) == []
