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

import pytest
from pydantic import BaseModel, ValidationError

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
    OS_VENDOR_RECORD,
    OTHER_PRODUCT_ID,
    PRODUCT_ID,
    VENDOR_RECORD,
    combined_product,
    helpers,
    hold_product,
    product,
    product_store,
)
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.csaf import BranchesTItem, SubpathT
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


def _trigger(dl: SqliteDataLayer, use_case: type, request: object) -> object:
    return run_in_act(use_case(dl, request, **ports(dl), clock=SystemClock()))


@pytest.mark.spec("CM-36-005")
def test_the_product_offer_trigger_queues_one_offer_to_the_case_manager() -> (
    None
):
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
def test_the_product_update_trigger_queues_one_update_offer() -> None:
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


def test_the_product_offer_trigger_refuses_a_record_that_is_not_a_vendors() -> (
    None
):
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


def test_the_product_update_trigger_refuses_an_unheld_product() -> None:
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


def test_the_product_offer_trigger_refuses_a_vendor_branch() -> None:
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


@pytest.mark.spec("CM-36-008", "CM-36-009")
@pytest.mark.parametrize(
    ("request_class", "fields", "field"),
    [
        (
            OfferProductToParticipantTriggerRequest,
            {
                "participant_id": VENDOR_RECORD,
                "name": "Widget 2.1",
                "product_identification_helper": helpers(
                    purls=["pkg:maven/@1.3.4"]
                ),
            },
            "product_identification_helper",
        ),
        (
            OfferProductUpdateTriggerRequest,
            {
                "product_id": PRODUCT_ID,
                "branches": [
                    _branch("product_version_range", "vers:npm/<3.0.0|>=2.0.0")
                ],
            },
            "branches",
        ),
        # A range marked as read from a report is never a vendor's own
        # statement (CM-36-009).
        (
            OfferProductUpdateTriggerRequest,
            {
                "product_id": PRODUCT_ID,
                "branches": [
                    {
                        "category": "product_version_range",
                        "name": "vers:npm/>=one",
                        "parsed": False,
                    }
                ],
            },
            "branches",
        ),
    ],
    ids=["offer-invalid-purl", "update-non-canonical-vers", "reported-range"],
)
def test_a_product_offer_request_refuses_an_invalid_identifier(
    request_class: type[BaseModel], fields: dict[str, object], field: str
) -> None:
    """The vendor's own offer is refused before anything is built, naming
    the field, as the CASE_MANAGER would refuse it (RSH-09)."""
    with pytest.raises(ValidationError) as raised:
        request_class.model_validate(
            {"actor_id": OFFERER_ID, "case_id": CASE_ID, **fields}
        )

    [error] = raised.value.errors()
    assert error["loc"][0] == field


def test_the_update_trigger_restates_a_combinations_beginning() -> None:
    """Only the steps change, so the held beginning product is restated."""
    dl = product_store(OFFERER_ID)
    hold_product(dl, VENDOR_RECORD, product())
    hold_product(
        dl,
        OS_VENDOR_RECORD,
        product(OTHER_PRODUCT_ID, name="OS 11", branches=[]),
    )
    hold_product(dl, VENDOR_RECORD, combined_product())

    _trigger(
        dl,
        SvcOfferProductUpdateUseCase,
        OfferProductUpdateTriggerRequest(
            actor_id=OFFERER_ID,
            case_id=CASE_ID,
            product_id=combined_product().id_,
            subpaths=[
                SubpathT.model_validate(
                    {
                        "category": "installed_with",
                        "next_product_reference": OTHER_PRODUCT_ID,
                    }
                )
            ],
        ),
    )

    (offer,) = answers(dl)
    update = offer["object"]["object"]
    assert update["beginningProductReference"] == PRODUCT_ID
    assert update["subpaths"][0]["category"] == "installed_with"


@pytest.mark.parametrize(
    ("record_id", "match"),
    [(VENDOR_RECORD, "does not hold"), (OS_VENDOR_RECORD, "beginning")],
    ids=["unheld-part", "other-vendor"],
)
def test_the_offer_trigger_refuses_a_combination_it_would_see_declined(
    record_id: str, match: str
) -> None:
    dl = product_store(OFFERER_ID)
    hold_product(dl, VENDOR_RECORD, product())
    if match == "beginning":
        hold_product(
            dl,
            OS_VENDOR_RECORD,
            product(OTHER_PRODUCT_ID, name="OS 11", branches=[]),
        )

    with pytest.raises(VultronValidationError, match=match):
        _trigger(
            dl,
            SvcOfferProductToParticipantUseCase,
            OfferProductToParticipantTriggerRequest(
                actor_id=OFFERER_ID,
                case_id=CASE_ID,
                participant_id=record_id,
                name="Widget 2.1 on OS 11",
                beginning_product_reference=PRODUCT_ID,
                subpaths=[
                    SubpathT.model_validate(
                        {
                            "category": "installed_on",
                            "next_product_reference": OTHER_PRODUCT_ID,
                        }
                    )
                ],
            ),
        )
    assert answers(dl) == []


def _hold_combination(dl: SqliteDataLayer) -> None:
    hold_product(dl, VENDOR_RECORD, product())
    hold_product(
        dl,
        OS_VENDOR_RECORD,
        product(OTHER_PRODUCT_ID, name="OS 11", branches=[]),
    )
    hold_product(dl, VENDOR_RECORD, combined_product())


@pytest.mark.parametrize(
    ("next_product", "match"),
    [
        ("https://other.example/products/unheld", "does not hold"),
        ("https://vendor.example/products/widget-on-os", "valid CSAF"),
    ],
    ids=["unheld-part", "names-itself"],
)
def test_the_update_trigger_refuses_a_revision_it_would_see_declined(
    next_product: str, match: str
) -> None:
    """The update is judged as the held product it would make (RSH-09)."""
    dl = product_store(OFFERER_ID)
    _hold_combination(dl)

    with pytest.raises(VultronValidationError, match=match):
        _trigger(
            dl,
            SvcOfferProductUpdateUseCase,
            OfferProductUpdateTriggerRequest(
                actor_id=OFFERER_ID,
                case_id=CASE_ID,
                product_id=combined_product().id_,
                subpaths=[
                    SubpathT.model_validate(
                        {
                            "category": "installed_with",
                            "next_product_reference": next_product,
                        }
                    )
                ],
            ),
        )
    assert answers(dl) == []
