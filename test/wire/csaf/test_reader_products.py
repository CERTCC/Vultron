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

import pytest

from test.support.objects import make
from test.wire.csaf._documents import vulnerability_report_document
from vultron.core.models.attached_document import AttachedDocument
from vultron.core.models.csaf import BranchesTItem
from vultron.core.models.report_claims import (
    ClaimedProduct,
    ClaimsReading,
    ReportClaims,
)
from vultron.core.models.reported_version_range import (
    RewrittenVersionRange,
    UnparsedVersionRange,
)
from vultron.wire.csaf.reader import read_report_attachments


def _claims(data: dict[str, Any]) -> ReportClaims:
    return _reading(data).claims


def _reading(data: dict[str, Any]) -> ClaimsReading:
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
    return reading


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


def test_a_product_below_an_unnamed_vendor_branch_names_no_vendor() -> None:
    """A product is a vendor's only below a vendor branch that names it."""
    data = _nested()
    data["product_tree"]["branches"][1].pop("name")

    claims = _claims(data)

    assert [p.product_id for p in claims.products] == ["WIDGET-1"]


def test_a_repeated_product_id_is_read_once() -> None:
    """A ``product_id`` names one product inside its document."""
    data = _nested()
    gadget = data["product_tree"]["branches"][1]["branches"][0]["branches"][0]
    gadget["product"]["product_id"] = "WIDGET-1"

    claims = _claims(data)

    assert [(p.product_id, p.vendor) for p in claims.products] == [
        ("WIDGET-1", "Example Vendor")
    ]


def test_a_product_whose_branch_step_is_invalid_is_skipped() -> None:
    data = _nested()
    data["product_tree"]["branches"][1]["branches"][0]["category"] = "bogus"

    claims = _claims(data)

    assert "GADGET-1.0" not in {p.product_id for p in claims.products}


def test_contradicting_lists_give_the_product_no_status() -> None:
    """CSAF test 6.1.6: a product both affected and fixed states nothing a
    status can hold, so it is skipped; the other product's status stays."""
    data = _nested()
    data["vulnerabilities"][0]["product_status"]["fixed"].append("WIDGET-1")

    [vul] = _claims(data).vulnerabilities

    assert [s.product_id for s in vul.product_statuses] == ["GADGET-1.0"]


def test_a_remediation_the_model_refuses_is_skipped() -> None:
    data = _nested()
    data["vulnerabilities"][0]["remediations"][0]["category"] = "bogus"

    [vul] = _claims(data).vulnerabilities

    widget = next(
        s for s in vul.product_statuses if s.product_id == "WIDGET-1"
    )
    assert widget.remediations == []
    assert [str(s) for s in widget.product_status] == ["known_affected"]


#: The reporter's valid PURL and one CSAF 2.1 test 6.1.13 refuses.
_VALID_PURL = "pkg:pypi/example-widget@1.0"
_INVALID_PURL = "pkg:maven/@1.3.4"
_WIDGET = "$.product_tree.branches[0].branches[0]"


def _widget(data: dict[str, Any]) -> dict[str, Any]:
    return data["product_tree"]["branches"][0]["branches"][0]


def _skipped(reading: ClaimsReading) -> dict[str, str]:
    return {s.path: s.reason for s in reading.skipped}


@pytest.mark.spec("CSAF-02-014")
def test_an_invalid_purl_is_left_out_and_its_product_kept() -> None:
    """The product keeps its name, path and valid PURL; the invalid one is
    named as skipped, with the test it fails."""
    data = _nested()
    _widget(data)["product"]["product_identification_helper"] = {
        "cpe": "cpe:2.3:a:example:widget:1.0:*:*:*:*:*:*:*",
        "purls": [_INVALID_PURL, _VALID_PURL],
    }

    reading = _reading(data)

    [widget] = [
        p for p in reading.claims.products if p.product_id == "WIDGET-1"
    ]
    helper = widget.product_identification_helper
    assert helper is not None
    assert [str(p.root) for p in helper.purls or []] == [_VALID_PURL]
    assert helper.cpe == "cpe:2.3:a:example:widget:1.0:*:*:*:*:*:*:*"
    reason = _skipped(reading)[
        f"{_WIDGET}.product.product_identification_helper.purls[0]"
    ]
    assert "6.1.13" in reason
    assert _INVALID_PURL in reason


@pytest.mark.spec("CSAF-02-014")
def test_a_helper_of_only_invalid_purls_is_left_out() -> None:
    """A helper with nothing left names no product, so the product is held
    without one (CSAF requires a helper to state something)."""
    data = _nested()
    _widget(data)["product"]["product_identification_helper"] = {
        "purls": [_INVALID_PURL]
    }

    reading = _reading(data)

    [widget] = [
        p for p in reading.claims.products if p.product_id == "WIDGET-1"
    ]
    assert widget.product_identification_helper is None
    assert widget.name == "Example Vendor Example Widget"
    assert (
        f"{_WIDGET}.product.product_identification_helper.purls[0]"
        in _skipped(reading)
    )


def test_valid_purls_are_held_as_written() -> None:
    data = _nested()
    _widget(data)["product"]["product_identification_helper"] = {
        "purls": [_VALID_PURL]
    }

    reading = _reading(data)

    [widget] = [
        p for p in reading.claims.products if p.product_id == "WIDGET-1"
    ]
    helper = widget.product_identification_helper
    assert helper is not None
    assert [str(p.root) for p in helper.purls or []] == [_VALID_PURL]
    assert reading.skipped == []


def _ranged(name: str) -> dict[str, Any]:
    """Gadget's version branch made a ``product_version_range`` *name*."""
    data = _nested()
    gadget = data["product_tree"]["branches"][1]["branches"][0]["branches"][0]
    gadget["category"] = "product_version_range"
    gadget["name"] = name
    return data


_RANGE_PATH = "$.product_tree.branches[1].branches[0].branches[0].name"


def _gadget(reading: ClaimsReading) -> ClaimedProduct:
    [gadget] = [
        p for p in reading.claims.products if p.product_id == "GADGET-1.0"
    ]
    return gadget


@pytest.mark.spec("CSAF-02-015")
def test_a_non_canonical_vers_is_held_rewritten_with_what_was_written() -> (
    None
):
    """The product keeps its range, in canonical form, so nothing is
    broadened; the reporter's text is kept beside it, and the range is
    still named as skipped, with the test it failed."""
    written = "vers:npm/<2.0.0|>=1.0.0"

    reading = _reading(_ranged(written))

    product_name, step = _gadget(reading).branches
    assert isinstance(product_name, BranchesTItem)
    assert step == RewrittenVersionRange(
        name="vers:npm/>=1.0.0|<2.0.0", as_written=written
    )
    reason = _skipped(reading)[_RANGE_PATH]
    assert "6.1.50" in reason
    assert "held in canonical form 'vers:npm/>=1.0.0|<2.0.0'" in reason


@pytest.mark.spec("CSAF-02-016")
@pytest.mark.parametrize(
    "written",
    [
        "vers:npm/>=1.0.0|<=1.0.0",
        "vers:npm/>=one",
        "vers:npm/<<2.0.0",
        "vers:NUGET/abc",
    ],
    ids=[
        "contradictory",
        "unreadable-version",
        "unknown-comparator",
        "unreadable-nuget-version",
    ],
)
def test_an_unreadable_vers_is_held_as_written_and_marked_unparsed(
    written: str,
) -> None:
    """A range the reader cannot read is neither dropped nor guessed at:
    the product keeps the reporter's text in its place, marked unparsed,
    so a person can read it."""
    reading = _reading(_ranged(written))

    _, step = _gadget(reading).branches
    assert isinstance(step, UnparsedVersionRange)
    assert step == UnparsedVersionRange(name=written)
    assert step.parsed is False
    assert "marked unparsed" in _skipped(reading)[_RANGE_PATH]


@pytest.mark.parametrize(
    "name", ["vers:npm/>=1.0.0|<2.0.0", ">=1.0|<2.0"], ids=["vers", "vls"]
)
def test_a_canonical_vers_or_a_vls_branch_is_held(name: str) -> None:
    """A canonical VERS passes the model, and a vls is not a VERS: its
    rules are the projection's (``vultron/wire/csaf/conformance.py``)."""
    reading = _reading(_ranged(name))

    assert [(b.category.value, b.name) for b in _gadget(reading).branches] == [
        ("product_name", "Gadget"),
        ("product_version_range", name),
    ]
    assert reading.skipped == []
