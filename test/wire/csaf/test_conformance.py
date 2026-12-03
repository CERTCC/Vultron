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
"""The CSAF mandatory tests a projection's paths and statements pass."""

import pytest

from vultron.wire.csaf.conformance import (
    MAX_BRANCH_DEPTH,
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
