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
"""An author states a product status, and the CASE_MANAGER admits it (CM-37).

``Add(ProductStatus)[target=CaseParticipant]`` states one author's status of
a product a vendor's record holds, for one of the case's vulnerability
items.  The CASE_MANAGER admits it whole or refuses it whole, on checks
alone (CM-37-003), and every author's statuses stay side by side
(CM-37-002).
"""

from typing import Any

import pytest

from test.core.use_cases.received.conftest import seed_case_participant
from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    HELD_ITEM_ID,
    OFFERER_ID,
    OWNER_ID,
    STRANGER_ID,
    entries,
    ports,
    seed_held_item,
    semantic_types,
)
from test.support.objects import authored_at, make
from test.support.products import (
    OFFERER_RECORD,
    PRODUCT_ID,
    VENDOR_ID,
    VENDOR_RECORD,
    hold_product,
    product,
    product_store,
)
from test.support.received import received_event
from test.support.refusal_notice import (
    assert_no_refusal_notice,
    assert_refusal_notice,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.use_cases.received.case import (
    AddProductStatusToParticipantReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    add_product_status_to_participant_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add

_ADD = "add_product_status_to_participant"
COORDINATOR_ID = "https://example.org/actors/coordinator-org"


def _store() -> SqliteDataLayer:
    """The product store, with a coordinator, a held product and an item."""
    dl = product_store()
    case = dl.read_case(CASE_ID)
    assert case is not None
    seed_case_participant(
        dl, case, COORDINATOR_ID, roles=[CVDRole.COORDINATOR]
    )
    dl.save(case)
    hold_product(dl, VENDOR_RECORD, product())
    seed_held_item(dl)
    return dl


def _status(author: str, *lists: str, **fields: Any) -> ProductStatus:
    content: dict[str, Any] = {
        "attributed_to": author,
        "context": CASE_ID,
        "product": PRODUCT_ID,
        "vulnerability_item": HELD_ITEM_ID,
        "product_status": list(lists),
    }
    content.update(fields)
    return make(ProductStatus, **content)


def _add(
    status: ProductStatus,
    sender: str | None = None,
    record_id: str = VENDOR_RECORD,
) -> as_Add:
    return add_product_status_to_participant_activity(
        status,
        record_id,
        CASE_ID,
        actor=sender or status.attributed_to,
        to=[CASE_MANAGER_ID],
        id_=f"{status.id_}/add",
        at=authored_at(),
    )


def _deliver(dl: SqliteDataLayer, activity: as_Add) -> HandlerResult:
    event: Any = received_event(
        activity, receiving_actor_id=dl.actor_id, at=dl
    )
    return run_in_act(
        AddProductStatusToParticipantReceivedUseCase(dl, event, **ports(dl))
    )


def _record(
    dl: SqliteDataLayer, record_id: str = VENDOR_RECORD
) -> CaseParticipant:
    record = dl.read(record_id)
    assert isinstance(record, CaseParticipant)
    return record


@pytest.mark.spec("CM-37-003", "CM-37-002", "CLP-07-013", "RSH-09-001")
def test_an_admitted_status_is_committed_and_appended_to_the_vendor_record() -> (
    None
):
    dl = _store()
    status = _status(VENDOR_ID, "known_affected")

    result = _deliver(dl, _add(status))

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(dl) == [_ADD]
    entry = entries(dl)[-1].payload_snapshot
    assert entry["target"] == VENDOR_RECORD
    assert entry["context"] == CASE_ID
    assert entry["object"]["productStatus"] == ["known_affected"]
    assert [s.id_ for s in _record(dl).product_statuses] == [status.id_]


@pytest.mark.spec("CM-37-002", "CM-37-003")
def test_a_vendor_and_a_coordinator_disagree_and_both_are_kept() -> None:
    dl = _store()
    vendors = _status(
        VENDOR_ID,
        "known_not_affected",
        flags=[{"label": "vulnerable_code_not_present"}],
    )
    coordinators = _status(COORDINATOR_ID, "known_affected")

    _deliver(dl, _add(vendors))
    _deliver(dl, _add(coordinators))

    record = _record(dl)
    assert [s.id_ for s in record.product_statuses] == [
        vendors.id_,
        coordinators.id_,
    ]
    assert record.product_status_history(VENDOR_ID, PRODUCT_ID, HELD_ITEM_ID)[
        -1
    ].product_status == ["known_not_affected"]
    assert record.product_status_history(
        COORDINATOR_ID, PRODUCT_ID, HELD_ITEM_ID
    )[-1].product_status == ["known_affected"]


@pytest.mark.spec("CM-37-002")
def test_an_authors_later_status_supersedes_only_its_own() -> None:
    dl = _store()
    first = _status(VENDOR_ID, "under_investigation")
    other = _status(COORDINATOR_ID, "known_affected")
    later = _status(
        VENDOR_ID,
        "known_affected",
        remediations=[
            {"category": "no_fix_planned", "details": "End of life."}
        ],
    )

    for status in (first, other, later):
        _deliver(dl, _add(status))

    record = _record(dl)
    vendor_history = record.product_status_history(
        VENDOR_ID, PRODUCT_ID, HELD_ITEM_ID
    )
    assert [s.id_ for s in vendor_history] == [first.id_, later.id_]
    assert record.product_status_history(
        COORDINATOR_ID, PRODUCT_ID, HELD_ITEM_ID
    ) == [other]


@pytest.mark.spec("CM-37-003")
def test_the_case_owner_states_the_statuses_of_an_inert_vendor() -> None:
    dl = _store()
    vendor = _record(dl)
    vendor.joined = False
    dl.save(vendor)
    status = _status(OWNER_ID, "known_affected")

    result = _deliver(dl, _add(status))

    assert result.disposition is HandlerDisposition.APPLIED
    assert [s.attributed_to for s in _record(dl).product_statuses] == [
        OWNER_ID
    ]


@pytest.mark.spec("CM-37-003", "RSH-09-002", "RSH-09-011")
def test_a_refusal_names_every_failed_check_and_changes_nothing() -> None:
    dl = _store()
    status = _status(
        COORDINATOR_ID,
        "known_affected",
        product="https://vendor.example/products/unheld",
        vulnerability_item=f"{CASE_ID}/items/unheld",
    )
    activity = _add(status, sender=OFFERER_ID)

    result = _deliver(dl, activity)

    assert result.disposition is HandlerDisposition.REFUSED
    assert semantic_types(dl) == []
    assert _record(dl).product_statuses == []
    body = assert_refusal_notice(
        dl,
        manager=CASE_MANAGER_ID,
        refused_id=activity.id_,
        asserter=OFFERER_ID,
        reason="refused for participant",
        case_id=CASE_ID,
    )
    for reason in (
        "names 'https://example.org/actors/coordinator-org' as its author",
        "holds no product 'https://vendor.example/products/unheld'",
        f"holds no vulnerability item '{CASE_ID}/items/unheld'",
    ):
        assert reason in body["summary"]


@pytest.mark.spec("CM-37-006", "CM-37-003")
def test_a_status_on_a_record_that_is_not_a_vendors_is_refused() -> None:
    dl = _store()
    status = _status(VENDOR_ID, "known_affected")

    result = _deliver(dl, _add(status, record_id=OFFERER_RECORD))

    assert result.disposition is HandlerDisposition.REFUSED
    assert semantic_types(dl) == []
    assert _record(dl, OFFERER_RECORD).product_statuses == []


@pytest.mark.spec("CM-37-003")
def test_an_inert_participant_may_not_state_an_active_vendors_status() -> None:
    dl = _store()
    coordinator = _record(dl, f"{CASE_ID}/participants/coordinator-org")
    coordinator.joined = False
    dl.save(coordinator)
    status = _status(COORDINATOR_ID, "known_affected")

    result = _deliver(dl, _add(status))

    assert result.disposition is HandlerDisposition.REFUSED
    assert _record(dl).product_statuses == []


@pytest.mark.spec("CM-37-003", "HP-01-006")
def test_a_status_from_a_stranger_is_refused_unanswered() -> None:
    dl = _store()
    status = _status(STRANGER_ID, "known_affected")
    activity = _add(status)

    result = _deliver(dl, activity)

    assert result.disposition is HandlerDisposition.REFUSED
    assert semantic_types(dl) == []
    assert_no_refusal_notice(
        dl, manager=CASE_MANAGER_ID, refused_id=activity.id_
    )


@pytest.mark.spec("CM-37-003")
def test_no_check_judges_whether_the_status_is_true() -> None:
    dl = _store()
    # The vendor says the product is fixed; nothing it holds says so.
    status = _status(VENDOR_ID, "fixed")

    result = _deliver(dl, _add(status))

    assert result.disposition is HandlerDisposition.APPLIED


@pytest.mark.spec("CM-37-003")
def test_an_add_carrying_no_status_in_full_is_refused() -> None:
    dl = _store()
    event: Any = received_event(
        _add(_status(VENDOR_ID, "known_affected")),
        receiving_actor_id=dl.actor_id,
        at=dl,
    )
    bare = event.model_copy(update={"object_": None})

    result = run_in_act(
        AddProductStatusToParticipantReceivedUseCase(dl, bare, **ports(dl))
    )

    assert result.disposition is HandlerDisposition.REFUSED
    assert semantic_types(dl) == []


@pytest.mark.spec("CLP-07-015", "CM-37-002")
def test_an_append_that_fails_rolls_the_act_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Past a guard that passed, a record that cannot take the status
    fails the act: neither the entry nor the status is kept."""
    monkeypatch.setattr(
        "vultron.core.behaviors.case.nodes.product_status"
        ".product_status_refusals",
        lambda *args, **kwargs: [],
    )
    dl = _store()
    status = _status(
        VENDOR_ID,
        "known_affected",
        product="https://vendor.example/products/unheld",
    )

    result = _deliver(dl, _add(status))

    assert result.disposition is not HandlerDisposition.APPLIED
    assert semantic_types(dl) == []
    assert _record(dl).product_statuses == []
