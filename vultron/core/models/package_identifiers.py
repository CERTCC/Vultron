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
from functools import cache
from itertools import pairwise

from packageurl import PackageURL, ValidationSeverity
from packageurl.validate import DEFINITIONS_BY_TYPE
from univers.nuget import InvalidNuGetVersion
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
#: The branch category whose name is a version range.
PRODUCT_VERSION_RANGE = "product_version_range"
#: A VERS versioning type: lowercase letters, digits, ``.``, ``+``, ``-``.
_VERS_TYPE = re.compile(r"[a-z0-9][a-z0-9.+\-]*")
#: What ``univers`` raises for a version it cannot read: a ``ValueError``
#: (``InvalidVersion``) for most types, but nuget's own error is not one.
_UNREADABLE_VERSION = (ValueError, InvalidNuGetVersion)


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


def is_vers_range(category: str, name: str) -> bool:
    """Whether a branch of *category* named *name* is a VERS range, the
    one kind of branch whose name :func:`require_vers_range` checks."""
    return category == PRODUCT_VERSION_RANGE and is_vers(name)


#: The characters a VERS version may not hold unencoded: they would read
#: as a comparator or a separator.
_VERS_RESERVED = frozenset("<>=!|*")


def vers_constraints(value: str) -> list[tuple[str, str]]:
    """Each constraint of the VERS *value*, as its comparator (``=`` when
    none is written) and its version as written.

    Raises:
        ValueError: a constraint starts with a comparator VERS does not
            have, such as ``<<``.
    """
    constraints = value.partition("/")[2]
    try:
        return [VersionConstraint.split(c) for c in constraints.split("|")]
    except ValueError as exc:
        raise ValueError(
            f"a constraint of {value!r} has an unknown comparator"
        ) from exc


@cache
def _warn_unsupported(vers_type: str) -> None:
    """Log, once per versioning type, that its version order is not
    checked: 6.1.50 asks for a warning that names the type, and a product
    is validated each time it is read."""
    logger.warning(
        "VERS versioning type %r is not supported, so the order of its"
        " versions is not checked (CSAF 2.1 test 6.1.50)",
        vers_type,
    )


def _form_refusal(value: str) -> str | None:
    """Why the VERS *value*'s scheme, type and characters are not
    canonical, or ``None``."""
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
    return None


def vers_refusal(value: str) -> str | None:
    """Why the VERS *value* is not in normalised canonical form (6.1.50),
    or ``None`` when it is.

    Canonical form, as CSAF 2.1 reads the VERS specification: a lowercase
    ``vers`` scheme and versioning type, no space, ``vers:all/*`` the one
    way to say "all versions", no ``=`` comparator written, no reserved
    character in a version, no version twice, the constraints in version
    order and their comparators in the alternation that leaves none
    redundant.  A versioning type ``univers`` does not support is logged as
    a warning naming the type, as 6.1.50 asks, and checked for all but the
    order of its versions.
    """
    if value == VERS_ALL:
        return None
    if (reason := _form_refusal(value)) is not None:
        return reason
    vers_type, _, constraints = value.removeprefix("vers:").partition("/")
    written = constraints.split("|")
    try:
        split = vers_constraints(value)
    except ValueError as exc:
        return str(exc)
    if any(not version for _, version in split):
        return "a constraint states no version"
    if any(constraint.startswith("=") for constraint in written):
        return "the canonical form writes no '=' comparator"
    if any(_VERS_RESERVED & set(version) for _, version in split):
        return "a version holds a comparator or separator character"
    versions = [version for _, version in split]
    if len(set(versions)) != len(versions):
        return "it states a version twice"
    range_class = RANGE_CLASS_BY_SCHEMES.get(vers_type)
    if range_class is None:
        _warn_unsupported(vers_type)
        return None
    return _ordered_refusal(vers_type, range_class.version_class, split)


def _ordered_refusal(
    vers_type: str, version_class: type, split: list[tuple[str, str]]
) -> str | None:
    """Why the constraints *split*, of the supported *vers_type*, are not
    unique, in version order and alternating, or ``None``."""
    parsed: list[tuple[VersionConstraint, str]] = []
    for comparator, version in split:
        text = version if comparator == "=" else f"{comparator}{version}"
        try:
            parsed.append(
                (VersionConstraint.from_string(text, version_class), text)
            )
        except _UNREADABLE_VERSION:
            return f"{version!r} is not a valid {vers_type} version"
    ordered = sorted(parsed, key=lambda pair: pair[0])
    if any(a.version == b.version for (a, _), (b, _) in pairwise(ordered)):
        return "it states a version twice"
    try:
        validate_comparators([constraint for constraint, _ in ordered])
    except ValueError:
        return (
            "its comparators do not alternate between lower and upper"
            " bounds, so a constraint is redundant or contradictory"
        )
    canonical = [text for _, text in ordered]
    if canonical != [text for _, text in parsed]:
        return (
            "its constraints are not in version order; in canonical form"
            f" they are {'|'.join(canonical)!r}"
        )
    return None


def canonical_vers(value: str) -> str:
    """*value* rewritten into normalised canonical form (6.1.50).

    The rewrite keeps what the range means and each version as written: it
    removes spaces, lowercases the scheme and the versioning type, writes
    ``vers:all/*`` for a range of every version, drops a written ``=``, an
    empty constraint and a repeated one, orders the constraints by version
    and leaves out the redundant ones, as the VERS specification's
    simplification does.  A versioning type ``univers`` does not support
    keeps its order.  A *value* already canonical is returned unchanged.

    Raises:
        ValueError: *value* cannot be read as a VERS, so it has no
            canonical form; the message says why.
    """
    if vers_refusal(value) is None:
        return value
    text = "".join(value.split())
    scheme, _, rest = text.partition(":")
    vers_type, slash, constraints = rest.partition("/")
    vers_type = vers_type.lower()
    if scheme.lower() != "vers" or not slash:
        raise ValueError("it does not start 'vers:<type>/'")
    if constraints == "*":
        return VERS_ALL
    written = [c.removeprefix("=") for c in constraints.split("|") if c]
    candidate = f"vers:{vers_type}/{'|'.join(dict.fromkeys(written))}"
    range_class = RANGE_CLASS_BY_SCHEMES.get(vers_type)
    if range_class is not None and _form_refusal(candidate) is None:
        candidate = _simplified(candidate, range_class.version_class)
    if (reason := vers_refusal(candidate)) is not None:
        raise ValueError(reason)
    return candidate


class _Hashable:
    """A version constraint ``VersionConstraint.simplify`` can put in a set.

    ``simplify`` deduplicates through a set, and the version classes of
    some types (such as ``apk``, ``ebuild`` and ``intdot``) are not
    hashable.  Each constraint's hash is its comparator alone, which equal
    constraints share; equality and order are the constraint's own.
    """

    __slots__ = ("comparator", "constraint")

    def __init__(self, constraint: VersionConstraint) -> None:
        self.constraint = constraint
        self.comparator = constraint.comparator

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, _Hashable)
            and self.constraint == other.constraint
        )

    def __hash__(self) -> int:
        return hash(self.comparator)

    def __lt__(self, other: _Hashable) -> bool:
        return self.constraint < other.constraint


def _simplified(value: str, version_class: type) -> str:
    """The VERS *value* with its constraints in version order and none
    redundant, each kept as written; *value* when one cannot be read."""
    try:
        held = [
            (VersionConstraint.from_string(c, version_class), c)
            for c in value.partition("/")[2].split("|")
        ]
    except _UNREADABLE_VERSION:
        return value
    kept = VersionConstraint.simplify(sorted(_Hashable(c) for c, _ in held))
    texts = [next(t for c, t in held if c == k.constraint) for k in kept]
    return f"{value.partition('/')[0]}/{'|'.join(texts)}"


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
    "PRODUCT_VERSION_RANGE",
    "VERS_ALL",
    "canonical_vers",
    "is_vers",
    "is_vers_range",
    "purl_refusal",
    "require_purl",
    "require_vers_range",
    "vers_constraints",
    "vers_refusal",
]
