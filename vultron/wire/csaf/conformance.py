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
a contradicting product status (6.1.6, CM-37-005), a ``vendor`` step in
a product's path (CM-36-003), and an invalid identifier (CM-36-008).  The
PURL test (6.1.13) and the VERS part of the version range test (6.1.50)
live in the product's shared validated types, at the edge, not here
(:mod:`vultron.core.models.package_identifiers`): every model that holds a
product refuses a PURL that is not valid by ECMA-427 and its package type's
rules and a VERS that is not in normalised canonical form, so a projection
never receives one.  A reporter's range a CSAF reader could not make
canonical is held marked unparsed, and the projection leaves its product out
(CSAF-02-016, CSAF-06-019).  A projection renders a product, statement or helper
field only when it also passes the tests below, each named by its number in
the pinned CSAF 2.1 CS01.

- A **branch path** (the ``vendor`` branch and the product's own steps):
  no category twice but ``product_family`` (6.1.57), not both
  ``product_version`` and ``product_version_range`` (6.1.58), and at most
  30 levels of ``branches`` (6.1.34).
- A **branch name**: a ``product_version`` names no range (6.1.31, by
  CS01's "deemed sufficient" operators and keywords), and a
  ``product_version_range`` that is a vls, not a VERS string, is a vls by
  its syntax (6.1.50), and names more than one version (6.1.59).
- A **product identification helper**: no hash algorithm twice in one item
  of file hashes (6.1.25), PURLs that differ only in their qualifiers
  (6.1.42), at most one unescaped ``*`` in a model number, serial number or
  SKU (6.1.43, 6.1.44, 6.1.61), and a hash value as long as its fixed-length
  algorithm gives (6.1.63).
- A **statement** of one product for one vulnerability: at most one flag
  with a VEX justification code (6.1.33), no two contradicting remediation
  categories (6.1.35), and no remediation category its status lists
  prohibit (6.1.36).
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from itertools import combinations

from pydantic import JsonValue

from vultron.core.models.csaf import Label1
from vultron.core.models.package_identifiers import (
    VERS_ALL,
    is_vers,
    vers_constraints,
)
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
#: pinned CS01 (6.1.33).
VEX_JUSTIFICATIONS = frozenset(label.value for label in Label1)

#: The remediation categories one product may not have together (6.1.35,
#: CS01's "Remediation Combinations" table).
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
#: it (6.1.36, CS01's "Product Status Remediation Category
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


#: The operators a ``product_version`` name may not contain (6.1.31).
VERSION_RANGE_OPERATORS = ("<", ">")
#: The words a ``product_version`` name may not contain (6.1.31).
VERSION_RANGE_KEYWORDS = frozenset(
    {"after", "all", "before", "earlier", "later", "prior", "versions"}
)
_CONSTRAINT = re.compile(
    r"(?P<comparator><=|>=|!=|<|>|=)?(?P<version>[^\s|<>=!*]+)"
)

#: The value length, in hexadecimal digits, of each fixed-length hash
#: algorithm the pinned CS01 lists (6.1.63).  ``shake128`` and
#: ``shake256`` are of variable length and are not checked, nor is an
#: algorithm CS01 does not list.
HASH_VALUE_LENGTHS: dict[str, int] = {
    "blake2b512": 128,
    "blake2s256": 64,
    "md4": 32,
    "md5": 32,
    "md5-sha1": 72,
    "mdc2": 32,
    "ripemd": 40,
    "ripemd160": 40,
    "rmd160": 40,
    "sha1": 40,
    "sha224": 56,
    "sha256": 64,
    "sha3-224": 56,
    "sha3-256": 64,
    "sha3-384": 96,
    "sha3-512": 128,
    "sha384": 96,
    "sha512": 128,
    "sha512-224": 56,
    "sha512-256": 64,
    "sm3": 64,
    "ssl3-md5": 32,
    "ssl3-sha1": 40,
    "whirlpool": 128,
}

#: The helper fields that may hold at most one unescaped ``*``, with the
#: test of each.
STARRED_HELPER_FIELDS = {
    "model_numbers": "6.1.43",
    "serial_numbers": "6.1.44",
    "skus": "6.1.61",
}


def _version_range_faults(name: str) -> list[str]:
    """Each test the ``product_version_range`` *name* fails.

    A VERS string's form is the product model's to check (6.1.50, CM-36-008),
    so it is read here, by the model's own parser, only for 6.1.59; a vls is
    checked by its syntax too.
    """
    if name == VERS_ALL:
        return []
    if is_vers(name):
        comparators = [comparator for comparator, _ in vers_constraints(name)]
    else:
        parsed = [_CONSTRAINT.fullmatch(c) for c in name.split("|")]
        if not all(parsed):
            return [f"{name!r} is no vls string (6.1.50)"]
        comparators = [m.group("comparator") or "=" for m in parsed if m]
    if comparators == ["="]:
        return [f"{name!r} names a single version (6.1.59)"]
    return []


def branch_name_faults(category: str, name: str) -> list[str]:
    """Each test a branch of *category* named *name* fails."""
    if category == "product_version":
        lowered = name.lower()
        if any(op in lowered for op in VERSION_RANGE_OPERATORS) or (
            VERSION_RANGE_KEYWORDS & set(lowered.split())
        ):
            return [f"product_version {name!r} names a range (6.1.31)"]
    if category == "product_version_range":
        return _version_range_faults(name)
    return []


def _unescaped_stars(value: str) -> int:
    stars, escaped = 0, False
    for char in value:
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == "*":
            stars += 1
    return stars


def _purl_without_qualifiers(purl: str) -> str:
    base, _, subpath = purl.partition("#")
    return f"{base.partition('?')[0]}#{subpath}"


def _hash_item_faults(item: JsonValue) -> list[str]:
    if not isinstance(item, dict) or not isinstance(
        file_hashes := item.get("file_hashes"), list
    ):
        return []
    faults: list[str] = []
    algorithms = [
        h.get("algorithm") for h in file_hashes if isinstance(h, dict)
    ]
    if repeated := sorted(
        {str(a) for a in algorithms if algorithms.count(a) > 1}
    ):
        faults.append(f"hash algorithms {repeated} repeat (6.1.25)")
    for held in file_hashes:
        if not isinstance(held, dict):
            continue
        expected = HASH_VALUE_LENGTHS.get(str(held.get("algorithm")))
        value = str(held.get("value", ""))
        if expected is not None and len(value) != expected:
            faults.append(
                f"a {held.get('algorithm')} value of {len(value)} digits,"
                f" not {expected} (6.1.63)"
            )
    return faults


def helper_faults(helper: Mapping[str, JsonValue]) -> dict[str, list[str]]:
    """Each test the CSAF product identification *helper* fails, by the
    helper field that fails it."""
    faults: dict[str, list[str]] = {}
    purls = helper.get("purls")
    if isinstance(purls, list) and (
        len({_purl_without_qualifiers(str(p)) for p in purls}) > 1
    ):
        faults["purls"] = ["PURLs differ beyond their qualifiers (6.1.42)"]
    for field_name, test_id in STARRED_HELPER_FIELDS.items():
        values = helper.get(field_name)
        if isinstance(values, list) and any(
            _unescaped_stars(str(v)) > 1 for v in values
        ):
            faults[field_name] = [
                f"a {field_name} entry with several unescaped stars"
                f" ({test_id})"
            ]
    hashes = helper.get("hashes")
    if isinstance(hashes, list) and (
        hash_faults := [f for item in hashes for f in _hash_item_faults(item)]
    ):
        faults["hashes"] = hash_faults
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
    "HASH_VALUE_LENGTHS",
    "MAX_BRANCH_DEPTH",
    "PROHIBITED_REMEDIATION_PAIRS",
    "PROHIBITED_STATUS_REMEDIATIONS",
    "REPEATABLE_BRANCH_CATEGORY",
    "STARRED_HELPER_FIELDS",
    "VERSION_RANGE_KEYWORDS",
    "VERSION_RANGE_OPERATORS",
    "VERS_ALL",
    "VEX_JUSTIFICATIONS",
    "branch_name_faults",
    "helper_faults",
    "path_faults",
    "statement_faults",
]
