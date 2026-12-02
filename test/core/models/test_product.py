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
"""A product is a CSAF full product name on its vendor's record (CM-36)."""

import pytest
from pydantic import ValidationError

from test.support.objects import make
from test.support.products import (
    OTHER_PRODUCT_ID,
    PRODUCT_ID,
    combined_product,
    product,
    vendor_record,
)
from vultron.core.models.case_participant import (
    CaseParticipant,
    CoordinatorParticipant,
)
from vultron.core.models.csaf import BranchesTItem, FullProductNameT
from vultron.core.models.product import Product

_VENDOR = "https://vendor.example/actor"


@pytest.mark.spec("CM-36-001")
def test_a_vendor_record_holds_its_products_through_its_wire_form():
    record = vendor_record(_VENDOR, [product()])

    restored = CaseParticipant.model_validate(
        record.model_dump(mode="json", by_alias=True)
    )

    assert restored.products == record.products
    assert [p.id_ for p in restored.products] == [PRODUCT_ID]


@pytest.mark.spec("CM-36-001")
def test_a_record_holds_no_products_by_default():
    assert vendor_record(_VENDOR).products == []


@pytest.mark.spec("CM-36-002")
def test_a_record_without_the_vendor_role_refuses_a_product():
    with pytest.raises(ValidationError, match="CM-36-002"):
        make(
            CoordinatorParticipant,
            attributed_to=_VENDOR,
            context="https://example.org/cases/c1",
            products=[product()],
        )


def test_a_record_refuses_one_product_id_twice():
    with pytest.raises(ValidationError, match="twice"):
        vendor_record(_VENDOR, [product(), product(name="Widget")])


@pytest.mark.spec("CM-36-003")
def test_a_product_is_a_csaf_full_product_name_in_the_generated_models():
    held = product()
    content = held.model_dump(mode="json", exclude_none=True)

    full_name = FullProductNameT.model_validate(
        {
            "name": content["name"],
            "product_id": "CSAFPID-0001",
            "product_identification_helper": content[
                "product_identification_helper"
            ],
        }
    )
    branches = [BranchesTItem.model_validate(b) for b in content["branches"]]

    assert full_name.name == "Widget 2.1"
    assert [b.name for b in branches] == ["Widget", "2.1"]


@pytest.mark.spec("CM-36-003")
def test_a_product_has_no_field_of_its_own_beside_csafs():
    own = set(Product.model_fields) - set(
        Product.__mro__[1].model_fields  # CoreObject's AS2 fields
    )

    assert own == {
        "branches",
        "product_identification_helper",
        "beginning_product_reference",
        "subpaths",
    }


@pytest.mark.spec("CM-36-003")
@pytest.mark.parametrize(
    "branch",
    [
        {"category": "vendor", "name": "Vendor Inc."},
        {
            "category": "product_name",
            "name": "Widget",
            "branches": [{"category": "product_version", "name": "2.1"}],
        },
    ],
    ids=["vendor-branch", "branch-tree"],
)
def test_a_branch_path_refuses_a_vendor_branch_and_a_tree(branch):
    with pytest.raises(ValidationError, match="branch path"):
        product(branches=[branch])


def test_a_product_needs_its_name():
    with pytest.raises(ValidationError):
        make(Product, id_=PRODUCT_ID)


@pytest.mark.spec("CM-36-004")
def test_a_combined_product_names_its_parts_in_order():
    combined = combined_product()

    assert combined.is_combined
    assert combined.part_ids() == [PRODUCT_ID, OTHER_PRODUCT_ID]


@pytest.mark.spec("CM-36-004")
def test_a_combined_product_needs_a_step_after_its_beginning():
    with pytest.raises(ValidationError, match="subpath"):
        make(
            Product,
            name="Widget alone",
            beginning_product_reference=PRODUCT_ID,
        )


def test_a_combined_product_has_no_branch_path():
    with pytest.raises(ValidationError, match="branch path"):
        combined_product().model_validate(
            {
                **combined_product().model_dump(),
                "branches": [{"category": "product_name", "name": "W"}],
            }
        )
