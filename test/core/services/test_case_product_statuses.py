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
"""The CASE_MANAGER's checks of a product status, and its one write (CM-37)."""

import pytest

from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    HELD_ITEM_ID,
    OWNER_ID,
    seed_held_item,
)
from test.support.objects import make
from test.support.products import (
    PRODUCT_ID,
    VENDOR_ID,
    VENDOR_RECORD,
    hold_product,
    product,
    product_store,
)
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.product_status import ProductStatus
from vultron.core.services.case_product_statuses import (
    attach_product_status,
    product_status_refusals,
)


def _store() -> SqliteDataLayer:
    dl = product_store()
    hold_product(dl, VENDOR_RECORD, product())
    seed_held_item(dl)
    return dl


def _status(author: str = VENDOR_ID, **fields: object) -> ProductStatus:
    content: dict[str, object] = {
        "attributed_to": author,
        "context": CASE_ID,
        "product": PRODUCT_ID,
        "vulnerability_item": HELD_ITEM_ID,
        "product_status": ["known_affected"],
    }
    content.update(fields)
    return make(ProductStatus, **content)


def _refusals(
    dl: SqliteDataLayer, status: ProductStatus, sender: str
) -> list[str]:
    case = dl.read_case(CASE_ID)
    assert case is not None
    return product_status_refusals(dl, case, status, VENDOR_RECORD, sender)


@pytest.mark.spec("CM-37-003", "CM-37-001")
def test_a_status_naming_another_case_is_refused() -> None:
    dl = _store()

    refusals = _refusals(
        dl, _status(context="https://example.org/cases/other"), VENDOR_ID
    )

    assert len(refusals) == 1
    assert "names case 'https://example.org/cases/other'" in refusals[0]


_SENDER_RECORDS = {
    CASE_MANAGER_ID: f"{CASE_ID}/participants/case-manager",
    OWNER_ID: f"{CASE_ID}/participants/case-owner",
}


def _make_inert(dl: SqliteDataLayer, record_id: str) -> None:
    record = dl.read(record_id)
    assert isinstance(record, CaseParticipant)
    record.joined = False
    dl.save(record)


@pytest.mark.spec("CM-37-003", "PRM-06-001")
@pytest.mark.parametrize("sender", [CASE_MANAGER_ID, OWNER_ID])
def test_an_inert_case_manager_or_owner_may_state_an_inert_vendors_status(
    sender: str,
) -> None:
    """The role clause alone admits it: the sender is not active itself."""
    dl = _store()
    _make_inert(dl, _SENDER_RECORDS[sender])
    _make_inert(dl, VENDOR_RECORD)

    assert _refusals(dl, _status(sender), sender) == []


@pytest.mark.spec("CM-37-003")
@pytest.mark.parametrize("sender", [CASE_MANAGER_ID, OWNER_ID])
def test_an_inert_case_manager_or_owner_may_not_state_an_active_vendors(
    sender: str,
) -> None:
    dl = _store()
    _make_inert(dl, _SENDER_RECORDS[sender])

    (refusal,) = _refusals(dl, _status(sender), sender)

    assert "not an active participant" in refusal


@pytest.mark.spec("CM-37-003", "CM-37-002")
def test_a_status_reusing_a_held_id_is_refused() -> None:
    dl = _store()
    case = dl.read_case(CASE_ID)
    assert case is not None
    held = _status()
    assert attach_product_status(dl, case, VENDOR_RECORD, held)
    reused = _status(id_=held.id_, product_status=["fixed"])

    (refusal,) = _refusals(dl, reused, VENDOR_ID)

    assert "already holds a product status" in refusal


@pytest.mark.spec("CM-37-002")
def test_the_same_status_again_is_not_refused() -> None:
    """A re-run of the act meets the status it appended (CLP-10-074)."""
    dl = _store()
    case = dl.read_case(CASE_ID)
    assert case is not None
    held = _status()
    assert attach_product_status(dl, case, VENDOR_RECORD, held)

    assert _refusals(dl, held, VENDOR_ID) == []


@pytest.mark.spec("CM-37-002")
def test_the_write_appends_once_and_keeps_the_others() -> None:
    dl = _store()
    case = dl.read_case(CASE_ID)
    assert case is not None
    first, second = _status(), _status(OWNER_ID)

    assert attach_product_status(dl, case, VENDOR_RECORD, first)
    assert attach_product_status(dl, case, VENDOR_RECORD, second)
    assert not attach_product_status(dl, case, VENDOR_RECORD, first)

    record = dl.read(VENDOR_RECORD)
    assert isinstance(record, CaseParticipant)
    assert [s.id_ for s in record.product_statuses] == [first.id_, second.id_]
