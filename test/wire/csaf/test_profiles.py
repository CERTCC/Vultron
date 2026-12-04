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
"""The Security Advisory and Vulnerability Report profile requirements, each
checked on its own over CSAF JSON (CSAF-06-004)."""

import copy
from collections.abc import Callable
from typing import Any

import pytest

from vultron.wire.csaf.profiles import (
    profile_faults,
    security_advisory_faults,
    vulnerability_report_faults,
)


def _content() -> dict[str, Any]:
    """CSAF content that meets both profiles."""
    return {
        "product_tree": {
            "branches": [
                {
                    "category": "vendor",
                    "name": "Example Vendor",
                    "branches": [
                        {
                            "category": "product_name",
                            "name": "Widget",
                            "branches": [
                                {
                                    "category": "product_version",
                                    "name": "1.2",
                                    "product": {
                                        "name": "Widget 1.2",
                                        "product_id": "CSAFPID-1",
                                    },
                                },
                                {
                                    "category": "product_version",
                                    "name": "1.3",
                                    "product": {
                                        "name": "Widget 1.3",
                                        "product_id": "CSAFPID-2",
                                    },
                                },
                            ],
                        },
                        {
                            "category": "product_name",
                            "name": "Gadget",
                            "product": {
                                "name": "Gadget",
                                "product_id": "CSAFPID-3",
                            },
                        },
                    ],
                }
            ]
        },
        "vulnerabilities": [
            {
                "cve": "CVE-2026-1234",
                "notes": [
                    {
                        "category": "summary",
                        "title": "Vulnerability Summary",
                        "text": "The parser overflows its buffer.",
                    }
                ],
                "product_status": {
                    "known_affected": ["CSAFPID-1"],
                    "fixed": ["CSAFPID-2"],
                },
            }
        ],
    }


def _vulnerability(content: dict[str, Any]) -> dict[str, Any]:
    vulnerability: dict[str, Any] = content["vulnerabilities"][0]
    return vulnerability


def test_the_content_meets_both_profiles() -> None:
    assert security_advisory_faults(_content()) == []
    assert vulnerability_report_faults(_content()) == []


def test_csaf_base_has_no_requirement_to_check() -> None:
    assert list(profile_faults({}, "csaf_base")) == []


@pytest.mark.spec("CSAF-06-004")
@pytest.mark.parametrize(
    ("change", "test_id"),
    [
        (lambda c: c.pop("product_tree"), "6.1.27.4"),
        (lambda c: c.pop("vulnerabilities"), "6.1.27.11"),
        (lambda c: _vulnerability(c).pop("cve"), "6.1.27.8"),
        (
            lambda c: _vulnerability(c)["product_status"].pop(
                "known_affected"
            ),
            "6.1.27.12",
        ),
    ],
    ids=["product-tree", "vulnerabilities", "vul-id", "known-affected"],
)
def test_each_shared_requirement_fails_both_profiles(
    change: Callable[[dict[str, Any]], object], test_id: str
) -> None:
    content = copy.deepcopy(_content())
    change(content)

    for faults in (
        security_advisory_faults(content),
        vulnerability_report_faults(content),
    ):
        assert any(test_id in fault for fault in faults)


def test_ids_stand_in_for_a_cve() -> None:
    content = copy.deepcopy(_content())
    vulnerability = _vulnerability(content)
    del vulnerability["cve"]
    vulnerability["ids"] = [{"system_name": "Example", "text": "EX-17"}]

    assert security_advisory_faults(content) == []


@pytest.mark.spec("CSAF-06-004")
def test_an_advisory_needs_vulnerability_notes() -> None:
    content = copy.deepcopy(_content())
    del _vulnerability(content)["notes"]

    assert any("6.1.27.5" in f for f in security_advisory_faults(content))


@pytest.mark.spec("CSAF-06-004")
@pytest.mark.parametrize(
    ("fixed", "affected", "meets"),
    [
        ("CSAFPID-2", "CSAFPID-1", True),
        ("CSAFPID-3", "CSAFPID-1", False),
        ("CSAFPID-2", "CSAFPID-3", False),
        ("CSAFPID-9", "CSAFPID-1", False),
    ],
    ids=["sibling-version", "other-product", "no-version-affected", "unknown"],
)
def test_an_advisorys_fixed_product_needs_a_corresponding_affected_version(
    fixed: str, affected: str, meets: bool
) -> None:
    content = copy.deepcopy(_content())
    _vulnerability(content)["product_status"] = {
        "known_affected": [affected],
        "fixed": [fixed],
    }

    faults = security_advisory_faults(content)

    assert (faults == []) is meets
    assert meets or any("6.1.27.13" in f for f in faults)


@pytest.mark.spec("CSAF-06-004")
@pytest.mark.parametrize(
    ("category", "title", "meets"),
    [
        ("summary", "Vulnerability Summary", True),
        ("description", "CVE Description", True),
        ("description", "Vulnerability Summary", False),
        ("summary", "What goes wrong", False),
    ],
)
def test_a_vulnerability_report_needs_its_summary_note(
    category: str, title: str, meets: bool
) -> None:
    content = copy.deepcopy(_content())
    _vulnerability(content)["notes"] = [
        {"category": category, "title": title, "text": "The overflow."}
    ]

    faults = vulnerability_report_faults(content)

    assert (faults == []) is meets
    assert meets or any("6.1.27.20" in f for f in faults)
