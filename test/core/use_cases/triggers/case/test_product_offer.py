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
"""A participant's triggers offer a product or a product update (CM-36-005).

Each queues one ``Offer`` to the case's CASE_MANAGER, with the case as its
``target``, and refuses before anything is built what the CASE_MANAGER
would decline (CM-36-002, CM-36-006, RSH-09).
"""

from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    OFFERER_ID,
    answers,
    ports,
)
from test.support.products import (
    NEW_PURL,
    OFFERER_RECORD,
    PRODUCT_ID,
    VENDOR_RECORD,
    helpers,
    hold_product,
    product,
    product_store,
)
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.csaf import BranchesTItem
from vultron.core.use_cases.triggers.case import (
    SvcOfferProductToParticipantUseCase,
    SvcOfferProductUpdateUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    OfferProductToParticipantTriggerRequest,
    OfferProductUpdateTriggerRequest,
)
from vultron.errors import VultronValidationError

# ---------------------------------------------------------------------------


def _branch(category: str, name: str) -> BranchesTItem:
    return BranchesTItem.model_validate({"category": category, "name": name})


def _trigger(dl: SqliteDataLayer, use_case: type, request: Any) -> Any:
    return run_in_act(use_case(dl, request, **ports(dl), clock=SystemClock()))


@pytest.mark.spec("CM-36-005")
def test_the_product_offer_trigger_queues_one_offer_to_the_case_manager():
    dl = product_store(OFFERER_ID)

    _trigger(
        dl,
        SvcOfferProductToParticipantUseCase,
        OfferProductToParticipantTriggerRequest(
            actor_id=OFFERER_ID,
            case_id=CASE_ID,
            participant_id=VENDOR_RECORD,
            name="Widget 2.1",
            branches=[_branch("product_name", "Widget")],
        ),
    )

    (offer,) = answers(dl)
    assert offer["type"] == "Offer"
    assert offer["to"] == [CASE_MANAGER_ID]
    assert offer["target"] == CASE_ID
    assert offer["object"]["type"] == "Add"
    assert offer["object"]["target"] == VENDOR_RECORD
    assert offer["object"]["object"]["type"] == "Product"


@pytest.mark.spec("CM-36-005")
def test_the_product_update_trigger_queues_one_update_offer():
    dl = product_store(OFFERER_ID)
    hold_product(dl, VENDOR_RECORD, product())

    _trigger(
        dl,
        SvcOfferProductUpdateUseCase,
        OfferProductUpdateTriggerRequest(
            actor_id=OFFERER_ID,
            case_id=CASE_ID,
            product_id=PRODUCT_ID,
            product_identification_helper=helpers(purls=[NEW_PURL]),
        ),
    )

    (offer,) = answers(dl)
    assert offer["target"] == CASE_ID
    update = offer["object"]
    assert update["type"] == "Update"
    assert update["object"]["id"] == PRODUCT_ID
    assert update["object"]["name"] == "Widget 2.1"
    assert (
        "branches" not in update["object"]
        or update["object"]["branches"] == []
    )


def test_the_product_offer_trigger_refuses_a_record_that_is_not_a_vendors():
    dl = product_store(OFFERER_ID)

    with pytest.raises(VultronValidationError, match="CM-36-002"):
        _trigger(
            dl,
            SvcOfferProductToParticipantUseCase,
            OfferProductToParticipantTriggerRequest(
                actor_id=OFFERER_ID,
                case_id=CASE_ID,
                participant_id=OFFERER_RECORD,
                name="Widget 2.1",
            ),
        )
    assert answers(dl) == []


def test_the_product_update_trigger_refuses_an_unheld_product():
    dl = product_store(OFFERER_ID)

    with pytest.raises(VultronValidationError, match="CM-36-006"):
        _trigger(
            dl,
            SvcOfferProductUpdateUseCase,
            OfferProductUpdateTriggerRequest(
                actor_id=OFFERER_ID,
                case_id=CASE_ID,
                product_id=PRODUCT_ID,
                name="Widget 3",
            ),
        )


def test_the_product_offer_trigger_refuses_a_vendor_branch():
    dl = product_store(OFFERER_ID)

    with pytest.raises(VultronValidationError, match="branch path"):
        _trigger(
            dl,
            SvcOfferProductToParticipantUseCase,
            OfferProductToParticipantTriggerRequest(
                actor_id=OFFERER_ID,
                case_id=CASE_ID,
                participant_id=VENDOR_RECORD,
                name="Widget 2.1",
                branches=[_branch("vendor", "Widget Inc.")],
            ),
        )
