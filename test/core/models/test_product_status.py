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
"""A product status is one author's CSAF statement about a product (CM-37)."""

from typing import Any

import pytest
from pydantic import ValidationError

from test.support.objects import make
from test.support.products import PRODUCT_ID, product, vendor_record
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.csaf import (
    Flag,
    ProductStatus as CsafProductStatus,
    Remediation,
)
from vultron.core.models.product_status import (
    CONTRADICTING_STATUS_GROUPS,
    CSAF_STATUS_LISTS,
    ProductStatus,
)

_VENDOR = "https://vendor.example/actor"
_CASE = "https://example.org/cases/c1"
_ITEM = f"{_CASE}/items/1"


def _status(**fields: Any) -> ProductStatus:
    content: dict[str, Any] = {
        "attributed_to": _VENDOR,
        "context": _CASE,
        "product": PRODUCT_ID,
        "vulnerability_item": _ITEM,
        "product_status": ["known_affected"],
    }
    content.update(fields)
    return make(ProductStatus, **content)


@pytest.mark.spec("CM-37-001")
@pytest.mark.parametrize(
    "missing", ["attributed_to", "product", "vulnerability_item", "context"]
)
def test_a_status_names_its_author_product_item_and_case(missing: str) -> None:
    content = {
        "attributed_to": _VENDOR,
        "context": _CASE,
        "product": PRODUCT_ID,
        "vulnerability_item": _ITEM,
        "product_status": ["known_affected"],
    }
    del content[missing]
    with pytest.raises(ValidationError, match="Field required"):
        make(ProductStatus, **content)


@pytest.mark.spec("CM-37-004")
def test_a_status_is_csafs_record_format_in_the_generated_models() -> None:
    status = _status(
        product_status=["known_not_affected"],
        remediations=[
            {"category": "no_fix_planned", "details": "End of life."}
        ],
        flags=[{"label": "vulnerable_code_not_present"}],
    )

    assert set(CsafProductStatus.model_fields) == CSAF_STATUS_LISTS
    assert set(status.product_status) <= CSAF_STATUS_LISTS
    assert all(isinstance(r, Remediation) for r in status.remediations)
    assert all(isinstance(f, Flag) for f in status.flags)
    # Given its product's token, the content is a CSAF product status.
    lists = {name: ["CSAFPID-1"] for name in status.product_status}
    CsafProductStatus.model_validate(lists)
    dumped = status.model_dump(mode="json", by_alias=True, exclude_none=True)
    assert dumped["remediations"] == [
        {"category": "no_fix_planned", "details": "End of life."}
    ]
    assert dumped["productStatus"] == ["known_not_affected"]


@pytest.mark.spec("CM-37-004")
@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"product_status": ["affected"]}, "not a CSAF product status list"),
        ({"product_status": []}, "at least one CSAF product status list"),
        (
            {
                "remediations": [
                    {
                        "category": "vendor_fix",
                        "details": "Upgrade.",
                        "product_ids": ["CSAFPID-1"],
                    }
                ]
            },
            "remediation is about its own product",
        ),
        (
            {
                "flags": [
                    {
                        "label": "component_not_present",
                        "group_ids": ["CSAFGID-1"],
                    }
                ]
            },
            "flag is about its own product",
        ),
        ({"product_status": ["fixed", "fixed"]}, "names each CSAF product"),
    ],
    ids=[
        "not-a-csaf-list",
        "states-nothing",
        "remediation-names-products",
        "flag-names-groups",
        "a-list-twice",
    ],
)
def test_a_status_outside_csafs_format_is_refused(
    fields: dict[str, Any], reason: str
) -> None:
    with pytest.raises(ValidationError, match=reason):
        _status(**fields)


@pytest.mark.spec("CM-37-004")
def test_a_status_may_state_only_a_remediation() -> None:
    status = _status(
        product_status=[],
        remediations=[{"category": "workaround", "details": "Disable it."}],
    )
    assert status.product_status == []


def _contradicting_pairs() -> list[tuple[str, str]]:
    groups = list(CONTRADICTING_STATUS_GROUPS.values())
    return [
        (sorted(a)[0], sorted(b)[0])
        for i, a in enumerate(groups)
        for b in groups[i + 1 :]
    ]


@pytest.mark.spec("CM-37-005")
@pytest.mark.parametrize("pair", _contradicting_pairs())
def test_contradicting_status_lists_are_refused(pair: tuple[str, str]) -> None:
    with pytest.raises(ValidationError, match=r"6\.1\.6"):
        _status(product_status=list(pair))


@pytest.mark.spec("CM-37-005")
def test_lists_of_one_group_and_recommended_do_not_contradict() -> None:
    status = _status(product_status=["first_fixed", "fixed", "recommended"])
    assert status.product_status == ["first_fixed", "fixed", "recommended"]


@pytest.mark.spec("CM-37-005")
def test_the_contradiction_groups_name_csaf_lists() -> None:
    named = set().union(*CONTRADICTING_STATUS_GROUPS.values())
    assert named <= CSAF_STATUS_LISTS
    assert CSAF_STATUS_LISTS - named == {"recommended"}


@pytest.mark.spec("CM-37-006")
def test_a_record_refuses_a_status_of_a_product_it_does_not_hold() -> None:
    with pytest.raises(ValidationError, match="CM-37-006"):
        make(
            type(vendor_record(_VENDOR)),
            attributed_to=_VENDOR,
            context=_CASE,
            product_statuses=[_status()],
        )


@pytest.mark.spec("CM-37-002", "CM-37-006")
def test_a_vendor_record_round_trips_every_authors_statuses() -> None:
    other = "https://coordinator.example/actor"
    record = vendor_record(_VENDOR, products=[product()])
    record.product_statuses = [
        _status(),
        _status(attributed_to=other, product_status=["known_not_affected"]),
    ]

    wire = record.model_dump(mode="json", by_alias=True, exclude_none=True)
    back = CaseParticipant.model_validate(wire)

    assert [s.attributed_to for s in back.product_statuses] == [_VENDOR, other]
    assert back.product_status_history(other, PRODUCT_ID, _ITEM)[
        -1
    ].product_status == ["known_not_affected"]


@pytest.mark.spec("CM-37-002")
def test_a_record_refuses_one_status_id_twice() -> None:
    status = _status()
    with pytest.raises(ValidationError, match="product status id twice"):
        make(
            type(vendor_record(_VENDOR)),
            attributed_to=_VENDOR,
            context=_CASE,
            products=[product()],
            product_statuses=[status, status],
        )


def test_a_record_holds_no_product_statuses_by_default() -> None:
    assert vendor_record(_VENDOR).product_statuses == []
