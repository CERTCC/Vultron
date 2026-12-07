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

"""What the CSAF 2.1 Security Advisory and Vulnerability Report profiles
require of a projection's products and vulnerabilities.

The pinned draft's profile section and its profile tests (6.1.27) state the
requirements; each check below names its test.  A check reads the CSAF JSON
a projection renders, before its category is set, so the category can be
chosen from what the document holds.  A requirement this module cannot
show is met counts as unmet: a projection falls back to a lower category
rather than claim a profile it may break.

- **Security Advisory**: a ``product_tree`` (6.1.27.4) and
  ``vulnerabilities`` (6.1.27.11); each vulnerability has a ``cve`` or
  ``ids`` (6.1.27.8), ``notes`` (6.1.27.5), a ``product_status`` (6.1.27.6)
  with ``known_affected`` (6.1.27.12), and each fixed product a
  corresponding affected version in the same vulnerability (6.1.27.13): a
  ``product_version`` or ``product_version_range`` branch with the same
  parent branch.
- **Vulnerability Report**: a ``product_tree`` and ``vulnerabilities``; each
  vulnerability has a ``cve`` or ``ids``, a note titled ``Vulnerability
  Summary`` of category ``summary`` or ``CVE Description`` of category
  ``description`` (6.1.27.20), and a ``product_status`` with
  ``known_affected``, as the profile states.

This module imports nothing of the case: it reads CSAF only.
"""

from collections.abc import Iterator, Mapping, Sequence
from typing import Literal

from pydantic import JsonValue

#: The categories a projection can have, the most specific first after
#: ``csaf_base``, which every projection meets.
type CsafCategory = Literal[
    "csaf_base", "csaf_vulnerability_report", "csaf_security_advisory"
]

#: The categories a projection may take beside ``csaf_base``, in the order
#: a selection tries them.
PROFILE_CATEGORIES: tuple[CsafCategory, ...] = (
    "csaf_security_advisory",
    "csaf_vulnerability_report",
)

#: The status lists of CSAF's "affected" group (6.1.6).
AFFECTED_LISTS = ("first_affected", "known_affected", "last_affected")
#: The status lists of CSAF's "fixed" group (6.1.6).
FIXED_LISTS = ("first_fixed", "fixed")
#: The branch categories that name a version of a product (6.1.27.13).
VERSION_BRANCH_CATEGORIES = frozenset(
    {"product_version", "product_version_range"}
)

#: The vulnerability notes the Vulnerability Report profile accepts as its
#: description of the vulnerability (6.1.27.20), as (category, title).
VULNERABILITY_REPORT_NOTES = frozenset(
    {("summary", "Vulnerability Summary"), ("description", "CVE Description")}
)


def _members[T](value: object, kind: type[T]) -> list[T]:
    """The members of *value*, a JSON list, that are of *kind*."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, kind)]


def _dicts(value: object) -> list[Mapping[str, JsonValue]]:
    return _members(value, Mapping)


def _tokens(value: object) -> list[str]:
    return _members(value, str)


def _version_families(
    branches: object, parent: tuple[tuple[str, str], ...] = ()
) -> Iterator[tuple[str, tuple[tuple[str, str], ...]]]:
    """Each product of a version branch in *branches*, with the path of its
    parent branch: two products with one parent path are versions of one
    product."""
    for branch in _dicts(branches):
        category = str(branch.get("category"))
        product = branch.get("product")
        if (
            isinstance(product, Mapping)
            and category in VERSION_BRANCH_CATEGORIES
            and isinstance(product.get("product_id"), str)
        ):
            yield str(product["product_id"]), parent
        yield from _version_families(
            branch.get("branches"),
            (*parent, (category, str(branch.get("name")))),
        )


def _status(vulnerability: Mapping[str, JsonValue]) -> Mapping[str, JsonValue]:
    status = vulnerability.get("product_status")
    return status if isinstance(status, Mapping) else {}


def _identified(vulnerability: Mapping[str, JsonValue]) -> bool:
    return "cve" in vulnerability or bool(vulnerability.get("ids"))


def _fixed_without_affected(
    vulnerability: Mapping[str, JsonValue],
    families: Mapping[str, tuple[tuple[str, str], ...]],
) -> list[str]:
    """The fixed products of *vulnerability* with no corresponding affected
    version in it (6.1.27.13)."""
    status = _status(vulnerability)
    affected = {
        families[token]
        for name in AFFECTED_LISTS
        for token in _tokens(status.get(name))
        if token in families
    }
    return [
        token
        for name in FIXED_LISTS
        for token in _tokens(status.get(name))
        if families.get(token) not in affected
    ]


def _common_faults(
    content: Mapping[str, JsonValue],
) -> tuple[list[str], list[Mapping[str, JsonValue]]]:
    faults: list[str] = []
    if not content.get("product_tree"):
        faults.append("no product_tree (6.1.27.4)")
    vulnerabilities = _dicts(content.get("vulnerabilities"))
    if not vulnerabilities:
        faults.append("no vulnerabilities (6.1.27.11)")
    for index, vulnerability in enumerate(vulnerabilities):
        if not _identified(vulnerability):
            faults.append(
                f"vulnerability {index} has no cve or ids (6.1.27.8)"
            )
        if not _tokens(_status(vulnerability).get("known_affected")):
            faults.append(
                f"vulnerability {index} lists no known_affected product"
                " (6.1.27.12, and the Vulnerability Report profile)"
            )
    return faults, vulnerabilities


def security_advisory_faults(content: Mapping[str, JsonValue]) -> list[str]:
    """Each requirement of the Security Advisory profile *content*, a
    projection's CSAF JSON, does not meet; empty when it meets them all."""
    faults, vulnerabilities = _common_faults(content)
    tree = content.get("product_tree")
    families = dict(
        _version_families(
            tree.get("branches") if isinstance(tree, Mapping) else None
        )
    )
    for index, vulnerability in enumerate(vulnerabilities):
        if not vulnerability.get("notes"):
            faults.append(f"vulnerability {index} has no notes (6.1.27.5)")
        if unmatched := _fixed_without_affected(vulnerability, families):
            faults.append(
                f"vulnerability {index} lists fixed products {unmatched}"
                " with no corresponding affected version (6.1.27.13)"
            )
    return faults


def vulnerability_report_faults(
    content: Mapping[str, JsonValue],
) -> list[str]:
    """Each requirement of the Vulnerability Report profile *content*, a
    projection's CSAF JSON, does not meet; empty when it meets them all.
    The acknowledgment rule of ADR-0218 is the caller's: it needs the
    projection's inputs."""
    faults, vulnerabilities = _common_faults(content)
    for index, vulnerability in enumerate(vulnerabilities):
        notes = {
            (str(note.get("category")), str(note.get("title")))
            for note in _dicts(vulnerability.get("notes"))
        }
        if not notes & VULNERABILITY_REPORT_NOTES:
            faults.append(
                f"vulnerability {index} has no 'Vulnerability Summary' or"
                " 'CVE Description' note (6.1.27.20)"
            )
    return faults


def profile_faults(
    content: Mapping[str, JsonValue], category: CsafCategory
) -> Sequence[str]:
    """Each requirement of *category*'s profile *content* does not meet;
    always empty for ``csaf_base``."""
    if category == "csaf_security_advisory":
        return security_advisory_faults(content)
    if category == "csaf_vulnerability_report":
        return vulnerability_report_faults(content)
    return ()


__all__ = [
    "AFFECTED_LISTS",
    "FIXED_LISTS",
    "PROFILE_CATEGORIES",
    "VERSION_BRANCH_CATEGORIES",
    "VULNERABILITY_REPORT_NOTES",
    "CsafCategory",
    "profile_faults",
    "security_advisory_faults",
    "vulnerability_report_faults",
]
