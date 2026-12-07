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
"""The CSAF mandatory tests a projection's paths, names, helpers and
statements pass."""

from typing import Any

import pytest

from vultron.wire.csaf.conformance import (
    MAX_BRANCH_DEPTH,
    VERS_ALL,
    branch_name_faults,
    helper_faults,
    path_faults,
    statement_faults,
)


@pytest.mark.parametrize(
    ("categories", "test_id"),
    [
        (["vendor", "product_name", "product_name"], "6.1.57"),
        (["vendor", "product_version", "product_version_range"], "6.1.58"),
        (["vendor", *["product_family"] * MAX_BRANCH_DEPTH], "6.1.34"),
    ],
)
def test_a_path_failing_a_branch_test_names_it(
    categories: list[str], test_id: str
) -> None:
    assert any(test_id in fault for fault in path_faults(categories))


def test_a_conformant_path_has_no_fault() -> None:
    categories = [
        "vendor",
        "product_family",
        "product_family",
        "product_version",
    ]

    assert path_faults(categories) == []


@pytest.mark.parametrize(
    ("lists", "remediations", "flags", "test_id"),
    [
        (
            [],
            [],
            ["component_not_present", "vulnerable_code_not_present"],
            "6.1.33",
        ),
        (["known_affected"], ["vendor_fix", "no_fix_planned"], [], "6.1.35"),
        (["known_affected"], ["optional_patch"], [], "6.1.36"),
        (["known_not_affected"], ["vendor_fix"], [], "6.1.36"),
        (["fixed"], ["fix_planned"], [], "6.1.36"),
    ],
)
def test_a_statement_failing_a_test_names_it(
    lists: list[str], remediations: list[str], flags: list[str], test_id: str
) -> None:
    faults = statement_faults(lists, remediations, flags)

    assert any(test_id in fault for fault in faults)


@pytest.mark.parametrize(
    ("lists", "remediations", "flags"),
    [
        (["known_affected"], ["vendor_fix", "workaround"], []),
        (
            ["known_not_affected"],
            ["optional_patch"],
            ["component_not_present"],
        ),
        (["under_investigation"], ["vendor_fix"], []),
        (["recommended"], ["vendor_fix"], []),
    ],
)
def test_an_allowed_or_discouraged_statement_has_no_fault(
    lists: list[str], remediations: list[str], flags: list[str]
) -> None:
    assert statement_faults(lists, remediations, flags) == []


@pytest.mark.parametrize(
    ("category", "name", "test_id"),
    [
        ("product_version", "prior to 4.2", "6.1.31"),
        ("product_version", "<=4.2", "6.1.31"),
        ("product_version", "All Versions", "6.1.31"),
        ("product_version_range", "all versions < 4.2.0", "6.1.50"),
        ("product_version_range", "*", "6.1.50"),
        ("product_version_range", "vers:intdot/4.2.0", "6.1.59"),
        ("product_version_range", "vers:intdot/=4.2.0", "6.1.59"),
        # A version the vls syntax cannot read is still one version.
        ("product_version_range", "vers:pypi/1!2.0", "6.1.59"),
        ("product_version_range", "4.2.0", "6.1.59"),
    ],
)
def test_a_branch_name_failing_a_test_names_it(
    category: str, name: str, test_id: str
) -> None:
    assert any(
        test_id in fault for fault in branch_name_faults(category, name)
    )


@pytest.mark.parametrize(
    ("category", "name"),
    [
        ("product_version", "4.2"),
        ("product_version", "Widget Allround 2"),
        ("product_version_range", VERS_ALL),
        ("product_version_range", "vers:gem/>=2.2.0|!=2.2.1|<2.3.0"),
        ("product_version_range", "vers:pypi/0.0.0|0.0.1|1.0"),
        ("product_version_range", "<4.2"),
        ("product_version_range", ">10.9a|!=10.9c|<=10.9k"),
        ("product_name", "prior to everything"),
    ],
)
def test_a_conformant_branch_name_has_no_fault(
    category: str, name: str
) -> None:
    assert branch_name_faults(category, name) == []


def test_a_vers_strings_form_is_the_models_to_check() -> None:
    """6.1.13 and the VERS part of 6.1.50 live in the product's validated
    types (``vultron/core/models/package_identifiers.py``), so a projection
    never receives a VERS the model refuses, and its tests read a VERS only
    for 6.1.59."""
    assert (
        branch_name_faults("product_version_range", "vers:npm/<5.0.0|>=2.0.0")
        == []
    )


_SHA256 = "0" * 64


@pytest.mark.parametrize(
    ("helper", "field", "test_id"),
    [
        (
            {
                "hashes": [
                    {
                        "file_hashes": [
                            {"algorithm": "sha256", "value": _SHA256},
                            {"algorithm": "sha256", "value": "1" * 64},
                        ],
                        "filename": "a.so",
                    }
                ]
            },
            "hashes",
            "6.1.25",
        ),
        (
            {
                "purls": [
                    "pkg:maven/com.example/logging@1.3.4",
                    "pkg:maven/com.example/audit@1.3.4",
                ]
            },
            "purls",
            "6.1.42",
        ),
        ({"model_numbers": ["P*A*"]}, "model_numbers", "6.1.43"),
        ({"serial_numbers": ["P*A*"]}, "serial_numbers", "6.1.44"),
        ({"skus": ["NL*12*"]}, "skus", "6.1.61"),
        (
            {
                "hashes": [
                    {
                        "file_hashes": [
                            {"algorithm": "sha256", "value": _SHA256 + "d0"}
                        ],
                        "filename": "a.so",
                    }
                ]
            },
            "hashes",
            "6.1.63",
        ),
    ],
)
def test_a_helper_field_failing_a_test_names_it(
    helper: dict[str, Any], field: str, test_id: str
) -> None:
    faults = helper_faults(helper)

    assert list(faults) == [field]
    assert any(test_id in fault for fault in faults[field])


def test_a_conformant_helper_has_no_fault() -> None:
    helper: dict[str, Any] = {
        "purls": [
            "pkg:maven/com.example/logging@1.3.4?type=jar",
            "pkg:maven/com.example/logging@1.3.4?classifier=sources",
        ],
        "model_numbers": ["P\\*A*"],
        "skus": ["NL*"],
        "hashes": [
            {
                "file_hashes": [
                    {"algorithm": "sha256", "value": _SHA256},
                    {"algorithm": "shake256", "value": "2" * 40},
                    {"algorithm": "x-local", "value": "3" * 33},
                ],
                "filename": "a.so",
            }
        ],
    }

    assert helper_faults(helper) == {}
