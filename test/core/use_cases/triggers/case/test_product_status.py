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
"""An author's trigger states a product status (CM-37-003).

It queues one ``Add(ProductStatus)[target=CaseParticipant]`` to the case's
CASE_MANAGER, and refuses before anything is built a status that breaks its
CSAF format or that the CASE_MANAGER would refuse (CM-37-004, CM-37-005,
RSH-09).
"""

from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    HELD_ITEM_ID,
    OFFERER_ID,
    answers,
    ports,
    seed_held_item,
)
from test.support.objects import make
from test.support.products import (
    OFFERER_RECORD,
    PRODUCT_ID,
    VENDOR_ID,
    VENDOR_RECORD,
    hold_product,
    product,
    product_store,
)
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import ActivityResult
from vultron.core.use_cases.triggers.case import SvcAddProductStatusUseCase
from vultron.core.use_cases.triggers.requests import (
    AddProductStatusTriggerRequest,
)
from vultron.errors import VultronValidationError


def _store(actor_id: str = VENDOR_ID) -> SqliteDataLayer:
    dl = product_store(actor_id)
    dl.create(make(VultronOrganization, id_=VENDOR_ID, name="Widget Co"))
    hold_product(dl, VENDOR_RECORD, product())
    seed_held_item(dl)
    return dl


def _request(**fields: Any) -> AddProductStatusTriggerRequest:
    content: dict[str, Any] = {
        "actor_id": VENDOR_ID,
        "case_id": CASE_ID,
        "participant_id": VENDOR_RECORD,
        "product_id": PRODUCT_ID,
        "vulnerability_item_id": HELD_ITEM_ID,
        "product_status": ["known_affected"],
        "remediations": [
            {"category": "fix_planned", "details": "Fixed in 2.2."}
        ],
    }
    content.update(fields)
    return AddProductStatusTriggerRequest.model_validate(content)


def _trigger(
    dl: SqliteDataLayer, request: AddProductStatusTriggerRequest
) -> ActivityResult:
    return run_in_act(
        SvcAddProductStatusUseCase(
            dl, request, **ports(dl), clock=SystemClock()
        )
    )


@pytest.mark.spec("CM-37-007", "CM-37-001")
def test_the_trigger_queues_one_add_to_the_case_manager() -> None:
    dl = _store()

    _trigger(dl, _request())

    (add,) = answers(dl)
    assert add["type"] == "Add"
    assert add["to"] == [CASE_MANAGER_ID]
    assert add["target"] == VENDOR_RECORD
    assert add["context"] == CASE_ID
    status = add["object"]
    assert status["type"] == "ProductStatus"
    assert status["attributedTo"] == VENDOR_ID
    assert status["product"] == PRODUCT_ID
    assert status["vulnerabilityItem"] == HELD_ITEM_ID
    assert status["productStatus"] == ["known_affected"]
    assert status["remediations"] == [
        {"category": "fix_planned", "details": "Fixed in 2.2."}
    ]


@pytest.mark.spec("CM-37-005")
def test_the_trigger_refuses_contradicting_lists() -> None:
    dl = _store()

    with pytest.raises(VultronValidationError, match=r"6\.1\.6"):
        _trigger(dl, _request(product_status=["known_affected", "fixed"]))
    assert answers(dl) == []


@pytest.mark.spec("CM-37-003", "CM-37-006")
def test_the_trigger_refuses_what_the_case_manager_would_refuse() -> None:
    dl = _store()

    with pytest.raises(VultronValidationError) as refused:
        _trigger(
            dl,
            _request(
                participant_id=OFFERER_RECORD,
                vulnerability_item_id=f"{CASE_ID}/items/unheld",
            ),
        )
    assert "CM-37-006" in str(refused.value)
    assert "holds no vulnerability item" in str(refused.value)
    assert answers(dl) == []


@pytest.mark.spec("CM-37-003", "CM-10-004")
def test_the_trigger_refuses_an_inert_author() -> None:
    dl = _store(OFFERER_ID)
    record = dl.read(OFFERER_RECORD)
    assert isinstance(record, CaseParticipant)
    record.joined = False
    dl.save(record)

    with pytest.raises(VultronValidationError, match="not an active"):
        _trigger(dl, _request(actor_id=OFFERER_ID))
