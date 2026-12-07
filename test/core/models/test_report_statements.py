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
"""The values that carry a report's statements to a vendor's record.

``ProposedCaseInputs.owner_products`` with each item's reporter statuses
(case creation), and ``ReportStatements`` on the Case Owner's Invite
(invitation), each refusing a status of a product it does not carry
(CM-37-006, ADR-0220).
"""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from test.support.objects import make
from vultron.core.models.case_proposal import (
    ProposedCaseInputs,
    ProposedProduct,
    ProposedProductStatus,
    ProposedVulnerabilityItem,
)
from vultron.core.models.product import Product
from vultron.core.models.product_status import ProductStatus
from vultron.core.models.report_claims import ClaimedProductStatus
from vultron.core.models.report_statements import ReportStatements
from vultron.core.models.vulnerability_item import VulnerabilityItemId
from vultron.core.services.report_statements import statements_from_proposed

AT = datetime(2026, 11, 1, 12, tzinfo=UTC)
CASE = "https://example.org/cases/1"
ITEM = f"{CASE}/items/1"
REPORTER = "https://finder.example.org/actors/finder"


def _item(*keys: str) -> ProposedVulnerabilityItem:
    return ProposedVulnerabilityItem(
        ids=[
            VulnerabilityItemId(system_name="CVE", identifier="CVE-2026-0001")
        ],
        reporter_statuses=[
            ProposedProductStatus(
                product_key=key, product_status=["known_affected"]
            )
            for key in keys
        ],
    )


def _status(product: str) -> ProductStatus:
    return make(
        ProductStatus,
        attributed_to=REPORTER,
        context=CASE,
        product=product,
        vulnerability_item=ITEM,
        product_status=["known_affected"],
    )


def test_case_inputs_take_statuses_of_their_owner_products() -> None:
    inputs = ProposedCaseInputs(
        owner_products=[ProposedProduct(product_key="W", name="Widget")],
        proposed_items=[_item("W")],
    )
    assert [p.product_key for p in inputs.owner_products] == ["W"]


def test_case_inputs_refuse_a_status_of_a_product_they_do_not_propose() -> (
    None
):
    with pytest.raises(ValidationError, match="CM-37-006"):
        ProposedCaseInputs(proposed_items=[_item("W")])


def test_case_inputs_refuse_a_repeated_product_key() -> None:
    with pytest.raises(ValidationError, match="more than once"):
        ProposedCaseInputs(
            owner_products=[
                ProposedProduct(product_key="W", name="Widget"),
                ProposedProduct(product_key="W", name="Widget again"),
            ]
        )


@pytest.mark.parametrize(
    "model",
    [ProposedProductStatus, ClaimedProductStatus],
    ids=lambda m: m.__name__,
)
def test_a_status_that_states_nothing_is_refused(model: type) -> None:
    """A status is one CSAF statement; an empty one says nothing."""
    key = "product_key" if model is ProposedProductStatus else "product_id"
    with pytest.raises(ValidationError):
        model.model_validate({key: "W"})


def test_report_statements_refuse_a_status_of_a_product_not_carried() -> None:
    widget = make(Product, name="Widget")
    with pytest.raises(ValidationError, match="CM-37-006"):
        ReportStatements(
            invitee_products=[widget],
            reporter_statuses=[_status("https://example.org/products/none")],
        )


def test_report_statements_carry_at_least_one_product() -> None:
    with pytest.raises(ValidationError):
        ReportStatements(invitee_products=[])


def test_proposed_statements_become_the_reporters_on_minted_products() -> None:
    """Each status names the product minted for its key, its item, the
    case and the reporter, stamped at the act's instant (ADR-0176)."""
    products, statuses = statements_from_proposed(
        [ProposedProduct(product_key="W", name="Widget")],
        [(ITEM, _item("W", "unknown").reporter_statuses)],
        reporter_id=REPORTER,
        case_id=CASE,
        at=AT,
    )

    [product] = products
    [status] = statuses
    assert product.name == "Widget"
    assert product.published == AT
    assert status.product == product.id_
    assert status.vulnerability_item == ITEM
    assert status.attributed_to == REPORTER
    assert status.context == CASE
    assert status.published == AT


def test_report_statements_refuse_a_repeated_product_id() -> None:
    widget = make(Product, name="Widget")
    with pytest.raises(ValidationError, match="product id more than once"):
        ReportStatements(invitee_products=[widget, widget])


def test_report_statements_refuse_a_repeated_status_id() -> None:
    widget = make(Product, name="Widget")
    status = _status(widget.id_)
    with pytest.raises(ValidationError, match="status id more than once"):
        ReportStatements(
            invitee_products=[widget], reporter_statuses=[status, status]
        )
