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
"""A replica copies an admitted product onto its vendor's record (CM-36).

The CASE_MANAGER records an admitted product as an ``Add`` carrying it in
full, with the vendor's participant record as its target, and an admitted
product update as an ``Update`` carrying the revised product (CM-36-001,
CM-36-007, CLP-07-021).  The replica lists or replaces it as the entry
states (CM-23-016).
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
from test.support.products import PRODUCT_ID, vendor_record
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.sync.nodes import (
    ApplyProductFromLedgerNode,
    ApplyProductUpdateFromLedgerNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.case_participant import CaseParticipant

MANAGER_ACTOR_ID = "https://example.org/actors/case-manager"
VENDOR_ACTOR_ID = "https://example.org/actors/widget-vendor"

_STAMP = {"published": ACT_AT.isoformat(), "updated": ACT_AT.isoformat()}


def _product(**fields: Any) -> dict[str, Any]:
    return {
        "type": "Product",
        "id": PRODUCT_ID,
        "name": "Widget 2.1",
        "productIdentificationHelper": {"purls": ["pkg:pypi/widget@2.1"]},
        **_STAMP,
        **fields,
    }


def _entry(
    semantic_type: str,
    activity_type: str,
    record: dict[str, Any] | str,
    target: str | None,
) -> CaseLedgerEntry:
    snapshot: dict[str, Any] = {
        "type": activity_type,
        "id": f"{PRODUCT_ID}/{activity_type.lower()}",
        "actor": MANAGER_ACTOR_ID,
        "context": CASE_ID,
        "object": record,
    }
    if target is not None:
        snapshot["target"] = target
    return _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=CASE_ID,
            log_index=1,
            object_id=PRODUCT_ID,
            semantic_type=semantic_type,
            payload_snapshot=snapshot,
            prev_log_hash="0" * 64,
            received_at=ACT_AT,
        )
    )


@pytest.fixture
def vendor(datalayer: SqliteDataLayer) -> CaseParticipant:
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    record = vendor_record(VENDOR_ACTOR_ID)
    case.add_participant(record)
    datalayer.save(record)
    datalayer.save(case)
    return record


def _run(
    bridge: BTBridge,
    node_class: type[
        ApplyProductFromLedgerNode | ApplyProductUpdateFromLedgerNode
    ],
    entry: CaseLedgerEntry,
) -> BTExecutionResult:
    return run_tree(
        bridge,
        tree=node_class(name="Product"),
        actor_id=PARTICIPANT_ACTOR_ID,
        activity=_make_event(entry, actor_id=MANAGER_ACTOR_ID),
    )


def _products(
    datalayer: SqliteDataLayer, record: CaseParticipant
) -> list[Any]:
    stored = datalayer.read(record.id_)
    assert isinstance(stored, CaseParticipant)
    return stored.products


def _add(
    record: CaseParticipant, product: dict[str, Any] | str | None = None
) -> CaseLedgerEntry:
    return _entry(
        "add_product_to_participant", "Add", product or _product(), record.id_
    )


@pytest.mark.spec("CM-36-001", "CLP-07-021", "CM-23-016")
def test_the_product_is_listed_on_the_vendor_record(
    datalayer: SqliteDataLayer, bridge: BTBridge, vendor: CaseParticipant
) -> None:
    result = _run(bridge, ApplyProductFromLedgerNode, _add(vendor))

    assert result.status == Status.SUCCESS, result.feedback_message
    assert [p.id_ for p in _products(datalayer, vendor)] == [PRODUCT_ID]


@pytest.mark.spec("CLP-07-021")
def test_a_replayed_add_lists_the_product_once(
    datalayer: SqliteDataLayer,
    bridge: BTBridge,
    vendor: CaseParticipant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A replay is an idempotent no-op, so it warns of nothing."""
    _run(bridge, ApplyProductFromLedgerNode, _add(vendor))

    with caplog.at_level(logging.DEBUG):
        result = _run(bridge, ApplyProductFromLedgerNode, _add(vendor))

    assert result.status == Status.SUCCESS, result.feedback_message
    assert [p.id_ for p in _products(datalayer, vendor)] == [PRODUCT_ID]
    assert "idempotent no-op" in caplog.text
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_an_add_targeting_no_held_record_writes_nothing(
    datalayer: SqliteDataLayer, bridge: BTBridge, vendor: CaseParticipant
) -> None:
    entry = _entry(
        "add_product_to_participant",
        "Add",
        _product(),
        "https://example.org/participants/unknown",
    )

    result = _run(bridge, ApplyProductFromLedgerNode, entry)

    assert result.status == Status.SUCCESS, result.feedback_message
    assert _products(datalayer, vendor) == []


@pytest.mark.spec("SYNC-12-004")
def test_an_add_naming_its_product_by_id_only_fails(
    datalayer: SqliteDataLayer, bridge: BTBridge, vendor: CaseParticipant
) -> None:
    result = _run(bridge, ApplyProductFromLedgerNode, _add(vendor, PRODUCT_ID))

    assert result.status == Status.FAILURE
    assert _products(datalayer, vendor) == []


@pytest.mark.spec("CM-36-007", "CM-23-016")
def test_the_revised_product_replaces_the_held_one(
    datalayer: SqliteDataLayer, bridge: BTBridge, vendor: CaseParticipant
) -> None:
    _run(bridge, ApplyProductFromLedgerNode, _add(vendor))
    revised = _product(name="Widget 2.1.0")

    result = _run(
        bridge,
        ApplyProductUpdateFromLedgerNode,
        _entry("update_product", "Update", revised, None),
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    assert [p.name for p in _products(datalayer, vendor)] == ["Widget 2.1.0"]


def test_an_update_of_an_unheld_product_writes_nothing(
    datalayer: SqliteDataLayer, bridge: BTBridge, vendor: CaseParticipant
) -> None:
    result = _run(
        bridge,
        ApplyProductUpdateFromLedgerNode,
        _entry("update_product", "Update", _product(), None),
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    assert _products(datalayer, vendor) == []


def test_an_add_on_a_record_without_the_vendor_role_writes_nothing(
    datalayer: SqliteDataLayer, bridge: BTBridge
) -> None:
    """A replica whose copy of the record is behind keeps it as it is."""
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=OWNER_ACTOR_ID)
    record = make(
        CaseParticipant,
        attributed_to=VENDOR_ACTOR_ID,
        context=CASE_ID,
    )
    case.add_participant(record)
    datalayer.save(record)
    datalayer.save(case)

    result = _run(bridge, ApplyProductFromLedgerNode, _add(record))

    assert result.status == Status.SUCCESS, result.feedback_message
    assert _products(datalayer, record) == []
