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
"""The reader's products and product statuses (ADR-0220, #6783).

A report's statements about a vendor's products reach that vendor's record
when it joins the case, so the claims reading holds each full product name
below a vendor branch, and each vulnerability's statuses of products by
their CSAF ``product_id``.
"""

import json
from typing import Any

from test.support.objects import make
from test.wire.csaf._documents import vulnerability_report_document
from vultron.core.models.attached_document import AttachedDocument
from vultron.core.models.report_claims import ReportClaims
from vultron.wire.csaf.reader import read_report_attachments


def _claims(data: dict[str, Any]) -> ReportClaims:
    [reading] = read_report_attachments(
        [
            make(
                AttachedDocument,
                id_="https://reporter.example.org/reports/1/csaf",
                media_type="application/json",
                content=json.dumps(data),
            )
        ],
        activity_id="https://reporter.example.org/activities/offer-1",
        actor_id="https://reporter.example.org/actors/reporter",
    )
    return reading.claims


def _nested() -> dict[str, Any]:
    """Two vendors; the second's product two branches below it."""
    data = vulnerability_report_document()
    data["product_tree"]["branches"].append(
        {
            "category": "vendor",
            "name": "Other Co",
            "branches": [
                {
                    "category": "product_name",
                    "name": "Gadget",
                    "branches": [
                        {
                            "category": "product_version",
                            "name": "1.0",
                            "product": {
                                "name": "Other Co Gadget 1.0",
                                "product_id": "GADGET-1.0",
                            },
                        }
                    ],
                }
            ],
        }
    )
    vul = data["vulnerabilities"][0]
    vul["product_status"] = {
        "known_affected": ["WIDGET-1"],
        "fixed": ["GADGET-1.0"],
    }
    vul["remediations"] = [
        {
            "category": "vendor_fix",
            "details": "Update the widget.",
            "product_ids": ["WIDGET-1"],
        },
        {
            "category": "workaround",
            "details": "Applies to a group only.",
            "group_ids": ["SOME-GROUP"],
        },
    ]
    vul["flags"] = [
        {"label": "component_not_present", "product_ids": ["GADGET-1.0"]}
    ]
    return data


def test_the_reader_holds_each_product_with_its_vendor_and_branch_path() -> (
    None
):
    claims = _claims(_nested())

    assert [(p.product_id, p.vendor, p.name) for p in claims.products] == [
        ("WIDGET-1", "Example Vendor", "Example Vendor Example Widget"),
        ("GADGET-1.0", "Other Co", "Other Co Gadget 1.0"),
    ]
    gadget = claims.products[1]
    assert [(b.category.value, b.name) for b in gadget.branches] == [
        ("product_name", "Gadget"),
        ("product_version", "1.0"),
    ]


def test_products_of_matches_a_vendor_name_without_case_or_spaces() -> None:
    claims = _claims(_nested())

    assert [p.product_id for p in claims.products_of([" other co "])] == [
        "GADGET-1.0"
    ]
    assert claims.products_of(["Nobody"]) == []


def test_the_reader_holds_each_product_status_with_its_remediations() -> None:
    """A status names its product, the lists it is in, and the remediations
    and flags that name it directly; one naming only groups is ignored."""
    [vul] = _claims(_nested()).vulnerabilities

    by_product = {s.product_id: s for s in vul.product_statuses}
    assert set(by_product) == {"WIDGET-1", "GADGET-1.0"}
    widget = by_product["WIDGET-1"]
    assert [str(s) for s in widget.product_status] == ["known_affected"]
    assert [r.category.value for r in widget.remediations] == ["vendor_fix"]
    assert widget.flags == []
    gadget = by_product["GADGET-1.0"]
    assert [str(s) for s in gadget.product_status] == ["fixed"]
    assert gadget.remediations == []
    assert [f.label.value for f in gadget.flags] == ["component_not_present"]


def test_the_known_affected_vendors_still_read_from_the_status_lists() -> None:
    """CSAF-04-007's candidate parties keep every vendor's product (AC-3)."""
    data = _nested()
    data["vulnerabilities"][0]["product_status"]["known_affected"].append(
        "GADGET-1.0"
    )
    data["vulnerabilities"][0]["product_status"].pop("fixed")
    claims = _claims(data)

    assert set(claims.known_affected_vendors) == {"Example Vendor", "Other Co"}


def test_a_product_with_no_name_is_skipped_and_a_bad_helper_dropped() -> None:
    """A product the reader cannot hold is passed over; one whose helper is
    malformed is held without it (CSAF-02-006: lenient on what arrives)."""
    data = _nested()
    widget = data["product_tree"]["branches"][0]["branches"][0]["product"]
    widget["product_identification_helper"] = {"cpe": 17}
    gadget_branch = data["product_tree"]["branches"][1]["branches"][0]
    gadget_branch["branches"][0]["product"].pop("name")

    claims = _claims(data)

    [widget_claim] = [p for p in claims.products if p.product_id == "WIDGET-1"]
    assert widget_claim.product_identification_helper is None
    assert "GADGET-1.0" not in {p.product_id for p in claims.products}
