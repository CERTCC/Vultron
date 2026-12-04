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

"""The one definition of a valid PURL and of a canonical VERS range.

A product names its packages by Package URL (PURL) in its identification
helper, and a ``product_version_range`` step of its branch path names its
versions by a VERS string or a vls (CM-36-003).  CSAF 2.1 CS01 refuses a
document whose PURL is not valid by ECMA-427 and its package type's rules
(mandatory test 6.1.13), or whose VERS is not in normalised canonical form
(6.1.50).  The product's field types check both (:mod:`vultron.core.models.product`),
so every model that holds a product refuses an invalid one and a CSAF
projection never receives one; each edge chooses what an invalid value
does (ADR-0032).

The parsers are ``packageurl-python`` (ECMA-427) and ``univers`` (VERS).
A vls, a range with no ``vers:`` scheme, is not a VERS string, so its rules
stay with the projection's other branch name tests
(:mod:`vultron.wire.csaf.conformance`).
"""

import logging
import re
from itertools import pairwise

from packageurl import PackageURL, ValidationSeverity
from packageurl.validate import DEFINITIONS_BY_TYPE
from univers.version_constraint import (
    VersionConstraint,
    validate_comparators,
)
from univers.version_range import RANGE_CLASS_BY_SCHEMES

logger = logging.getLogger(__name__)

#: The CSAF 2.1 schema's pattern of a PURL and its shortest length, which
#: the generated ``Purl`` type does not carry.  It refuses ``pkg://``: CSAF
#: uses only the canonical form of a PURL (RFC 3986 section 3.3).
_CSAF_PURL_PATTERN = re.compile(r"pkg:[a-z][a-z0-9.\-]*/.+")
_CSAF_PURL_MIN_LENGTH = 7

#: The VERS string that conveys "all versions", the one VERS with a ``*``.
VERS_ALL = "vers:all/*"
#: A VERS versioning type: lowercase letters, digits, ``.``, ``+``, ``-``.
_VERS_TYPE = re.compile(r"[a-z0-9][a-z0-9.+\-]*")


def purl_refusal(value: str) -> str | None:
    """Why *value* is not a valid PURL (6.1.13), or ``None`` when it is.

    A valid PURL matches the CSAF schema's pattern, parses by ECMA-427, and
    breaks no error-level rule of its package type.  A package type
    ``packageurl-python`` does not know has no rules of its own to break,
    so the ECMA-427 parse is its whole test.
    """
    if len(value) < _CSAF_PURL_MIN_LENGTH or not _CSAF_PURL_PATTERN.match(
        value
    ):
        return (
            "it is not of the form 'pkg:<type>/<name>' the CSAF schema"
            " requires"
        )
    try:
        purl = PackageURL.from_string(value)
    except ValueError as exc:
        return str(exc)
    if purl.type not in DEFINITIONS_BY_TYPE:
        return None
    errors = [
        message.message
        for message in purl.validate()
        if message.severity is ValidationSeverity.ERROR
    ]
    return "; ".join(errors) or None


def require_purl(value: str) -> str:
    """Return *value* when it is a valid PURL (6.1.13).

    Raises:
        ValueError: naming *value* and why it is not one.
    """
    reason = purl_refusal(value)
    if reason is not None:
        raise ValueError(
            f"{value!r} is not a valid PURL (CSAF 2.1 test 6.1.13): {reason}"
        )
    return value


def is_vers(name: str) -> bool:
    """Whether the range *name* is a VERS string, by its ``vers:`` scheme
    in any case; any other range is a vls."""
    return name[:5].lower() == "vers:"


def vers_refusal(value: str) -> str | None:
    """Why the VERS *value* is not in normalised canonical form (6.1.50),
    or ``None`` when it is.

    Canonical form, as CSAF 2.1 reads the VERS specification: a lowercase
    ``vers`` scheme and versioning type, no space, ``vers:all/*`` the one
    way to say "all versions", no ``=`` comparator written, no version
    twice, the constraints in version order and their comparators in the
    alternation that leaves none redundant.  A versioning type ``univers``
    does not support is logged as a warning naming the type, as 6.1.50
    asks, and checked for all but the order of its versions.
    """
    if value == VERS_ALL:
        return None
    scheme, _, rest = value.partition(":")
    vers_type, slash, constraints = rest.partition("/")
    if scheme != "vers" or not slash or not _VERS_TYPE.fullmatch(vers_type):
        return (
            "it does not start 'vers:<type>/' with a lowercase scheme and"
            " versioning type"
        )
    if not value.isascii() or not value.isprintable() or " " in value:
        return "it holds a space or a character that is not printable ASCII"
    if vers_type == "all" or "*" in constraints:
        return f"'{VERS_ALL}' is the one way to state all versions"
    written = constraints.split("|")
    try:
        split = [VersionConstraint.split(c) for c in written]
    except ValueError as exc:
        return str(exc)
    if any(not version for _, version in split):
        return "a constraint states no version"
    if any(constraint.startswith("=") for constraint in written):
        return "the canonical form writes no '=' comparator"
    range_class = RANGE_CLASS_BY_SCHEMES.get(vers_type)
    if range_class is None:
        logger.warning(
            "VERS versioning type %r is not supported, so the order of the"
            " versions in %r is not checked (CSAF 2.1 test 6.1.50)",
            vers_type,
            value,
        )
        versions = [version for _, version in split]
        if len(set(versions)) != len(versions):
            return "it states a version twice"
        return None
    return _ordered_refusal(range_class.version_class, written)


def _ordered_refusal(version_class: type, written: list[str]) -> str | None:
    """Why the constraints *written*, of a supported versioning type, are
    not unique, in version order and alternating, or ``None``."""
    try:
        parsed = [
            VersionConstraint.from_string(constraint, version_class)
            for constraint in written
        ]
        ordered = sorted(zip(parsed, written, strict=True), key=lambda p: p[0])
        if any(a.version == b.version for (a, _), (b, _) in pairwise(ordered)):
            return "it states a version twice"
        validate_comparators([constraint for constraint, _ in ordered])
    # A version string ``univers`` cannot read raises ``InvalidVersion``, a
    # ``ValueError``, as does a comparator sequence it refuses.
    except ValueError as exc:
        return str(exc)
    canonical = [text for _, text in ordered]
    if canonical != written:
        return (
            "its constraints are not in version order; in canonical form"
            f" they are {'|'.join(canonical)!r}"
        )
    return None


def require_vers_range(value: str) -> str:
    """Return *value* when it is a VERS in normalised canonical form (6.1.50).

    Raises:
        ValueError: naming *value* and why it is not one.
    """
    reason = vers_refusal(value)
    if reason is not None:
        raise ValueError(
            f"{value!r} is not a VERS in normalised canonical form"
            f" (CSAF 2.1 test 6.1.50): {reason}"
        )
    return value


__all__ = [
    "VERS_ALL",
    "is_vers",
    "purl_refusal",
    "require_purl",
    "require_vers_range",
    "vers_refusal",
]
