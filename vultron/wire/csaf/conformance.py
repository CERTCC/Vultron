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

"""The CSAF 2.1 mandatory tests a projection's products and statuses must
pass that the schema does not check.

A product and a product status hold CSAF's own record format (ADR-0220),
and their models refuse only some of what a CSAF document may not hold:
a contradicting product status (6.1.6, CM-37-005) and a ``vendor`` step in
a product's path (CM-36-003).  A projection renders a product or statement
only when it also passes the tests below, each named by its number in the
pinned draft, so the document it renders is conformant, not only
schema-valid.

- A **branch path** (the ``vendor`` branch and the product's own steps):
  no category twice but ``product_family`` (6.1.57), not both
  ``product_version`` and ``product_version_range`` (6.1.58), and at most
  30 levels of ``branches`` (6.1.34).
- A **statement** of one product for one vulnerability: at most one flag
  with a VEX justification code (6.1.33), no two contradicting remediation
  categories (6.1.35), and no remediation category its status lists
  prohibit (6.1.36).
"""

from collections.abc import Iterable, Sequence
from itertools import combinations

from vultron.core.models.csaf import Label1
from vultron.core.models.product_status import CONTRADICTING_STATUS_GROUPS

#: The branch category a path may repeat (6.1.57).
REPEATABLE_BRANCH_CATEGORY = "product_family"
#: The branch categories one path may not hold both of (6.1.58).
EXCLUSIVE_VERSION_CATEGORIES = frozenset(
    {"product_version", "product_version_range"}
)
#: The most levels of ``branches`` the path to a product may hold (6.1.34).
MAX_BRANCH_DEPTH = 30

#: The flag labels that are VEX justification codes: every label of the
#: pinned draft (6.1.33).
VEX_JUSTIFICATIONS = frozenset(label.value for label in Label1)

#: The remediation categories one product may not have together (6.1.35,
#: the draft's "Remediation Combinations" table).
PROHIBITED_REMEDIATION_PAIRS: frozenset[frozenset[str]] = frozenset(
    frozenset(pair)
    for pair in (
        ("workaround", "optional_patch"),
        ("workaround", "none_available"),
        ("mitigation", "optional_patch"),
        ("mitigation", "none_available"),
        ("vendor_fix", "optional_patch"),
        ("vendor_fix", "none_available"),
        ("vendor_fix", "fix_planned"),
        ("vendor_fix", "no_fix_planned"),
        ("optional_patch", "none_available"),
        ("optional_patch", "fix_planned"),
        ("optional_patch", "no_fix_planned"),
        ("none_available", "fix_planned"),
        ("none_available", "no_fix_planned"),
        ("fix_planned", "no_fix_planned"),
    )
)

#: The remediation categories each status group prohibits for a product in
#: it (6.1.36, the draft's "Product Status Remediation Category
#: Combinations" table).  ``recommended`` and the groups not listed
#: prohibit none.
PROHIBITED_STATUS_REMEDIATIONS: dict[str, frozenset[str]] = {
    "affected": frozenset({"optional_patch"}),
    "not affected": frozenset(
        {"workaround", "mitigation", "vendor_fix", "none_available"}
    ),
    "fixed": frozenset(
        {
            "workaround",
            "mitigation",
            "vendor_fix",
            "none_available",
            "fix_planned",
            "no_fix_planned",
        }
    ),
}


def path_faults(categories: Sequence[str]) -> list[str]:
    """Each test the branch path of *categories*, from the ``vendor``
    branch down to the product's own, fails."""
    faults: list[str] = []
    counted = [c for c in categories if c != REPEATABLE_BRANCH_CATEGORY]
    if repeated := sorted({c for c in counted if counted.count(c) > 1}):
        faults.append(f"branch categories {repeated} repeat (6.1.57)")
    if set(categories) >= EXCLUSIVE_VERSION_CATEGORIES:
        faults.append(
            "both product_version and product_version_range (6.1.58)"
        )
    if len(categories) > MAX_BRANCH_DEPTH:
        faults.append(
            f"{len(categories)} levels of branches, over"
            f" {MAX_BRANCH_DEPTH} (6.1.34)"
        )
    return faults


def statement_faults(
    lists: Iterable[str],
    remediation_categories: Iterable[str],
    flag_labels: Iterable[str],
) -> list[str]:
    """Each test a statement putting one product in *lists*, with
    remediations of *remediation_categories* and flags of *flag_labels*,
    fails."""
    faults: list[str] = []
    if len([f for f in flag_labels if f in VEX_JUSTIFICATIONS]) > 1:
        faults.append("more than one VEX justification flag (6.1.33)")
    categories = sorted(set(remediation_categories))
    if clashes := [
        pair
        for pair in combinations(categories, 2)
        if frozenset(pair) in PROHIBITED_REMEDIATION_PAIRS
    ]:
        faults.append(f"contradicting remediations {clashes} (6.1.35)")
    held = set(lists)
    for group, members in CONTRADICTING_STATUS_GROUPS.items():
        prohibited = PROHIBITED_STATUS_REMEDIATIONS.get(group, frozenset())
        if members & held and (clash := sorted(prohibited & set(categories))):
            faults.append(
                f"remediations {clash} with a product {group} (6.1.36)"
            )
    return faults


__all__ = [
    "EXCLUSIVE_VERSION_CATEGORIES",
    "MAX_BRANCH_DEPTH",
    "PROHIBITED_REMEDIATION_PAIRS",
    "PROHIBITED_STATUS_REMEDIATIONS",
    "REPEATABLE_BRANCH_CATEGORY",
    "VEX_JUSTIFICATIONS",
    "path_faults",
    "statement_faults",
]
