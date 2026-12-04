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

"""A version range read from a reporter's CSAF document that was not canonical.

A ``product_version_range`` branch of a product's path names its versions
by a VERS string, which a product holds only in normalised canonical form
(CSAF 2.1 test 6.1.50, CM-36-008).  A reporter's document may hold one that
is not, and the reader keeps the product either way (CSAF-02-014):

- :class:`RewrittenVersionRange`, a range the reader could read: ``name``
  is its canonical form, so the range means what the reporter wrote, and
  ``as_written`` keeps the reporter's text (CSAF-02-015).
- :class:`UnparsedVersionRange`, a range the reader could not read:
  ``name`` is the reporter's text, kept as written and marked
  ``parsed: false``, so a person can read what the reporter meant and a
  later update can state it plainly (CSAF-02-016).

Each is a step of the product's path in the place of the CSAF branch it was
read from, with that branch's ``category`` and ``name``.  ``parsed`` tells
the two apart on the wire, and a plain CSAF branch has no ``parsed``.
"""

from typing import Literal, Self

from pydantic import ConfigDict, model_validator

from vultron.core.models.base.record import ValidatedAssignmentMixin
from vultron.core.models.csaf import Category6
from vultron.core.models.package_identifiers import (
    canonical_vers,
    is_vers,
    vers_refusal,
)
from vultron.primitives import NonEmptyString


class _ReportedVersionRange(ValidatedAssignmentMixin):
    """A ``product_version_range`` step read from a reporter's document."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    category: Literal[Category6.product_version_range] = (
        Category6.product_version_range
    )
    name: NonEmptyString


class RewrittenVersionRange(_ReportedVersionRange):
    """A reporter's VERS range, held in its canonical form (CSAF-02-015).

    ``name`` is the canonical form of ``as_written``, the reporter's text,
    which differs from it.
    """

    as_written: NonEmptyString
    parsed: Literal[True] = True

    @model_validator(mode="after")
    def _the_canonical_form_of_what_was_written(self) -> Self:
        try:
            canonical = canonical_vers(self.as_written)
        except ValueError as exc:
            raise ValueError(
                f"a rewritten version range is read from a VERS: {exc}"
            ) from exc
        if canonical != self.name or canonical == self.as_written:
            raise ValueError(
                f"a rewritten version range's name is the canonical form"
                f" {canonical!r} of the reporter's {self.as_written!r},"
                " which differs from it"
            )
        return self


class UnparsedVersionRange(_ReportedVersionRange):
    """A reporter's VERS range the reader could not read (CSAF-02-016).

    ``name`` is the reporter's text, as written; it is a VERS by its scheme
    and not in canonical form.  A CSAF projection leaves out a product
    whose path holds one, so its statuses are never read as about versions
    the reporter did not name.
    """

    parsed: Literal[False] = False

    @model_validator(mode="after")
    def _a_vers_not_in_canonical_form(self) -> Self:
        if not is_vers(self.name) or vers_refusal(self.name) is None:
            raise ValueError(
                "an unparsed version range is a VERS, by its scheme, that is"
                " not in canonical form"
            )
        return self


#: A step of a product's path read from a reporter's non-canonical range.
type ReportedVersionRange = RewrittenVersionRange | UnparsedVersionRange


def reported_version_range(name: str) -> ReportedVersionRange:
    """The step a reader holds for a reporter's VERS *name* that is not in
    canonical form: rewritten when it can be read, else unparsed.

    Raises:
        ValueError: *name* is already canonical, or is no VERS.
    """
    try:
        canonical = canonical_vers(name)
    except ValueError:
        return UnparsedVersionRange(name=name)
    return RewrittenVersionRange(name=canonical, as_written=name)


__all__ = [
    "ReportedVersionRange",
    "RewrittenVersionRange",
    "UnparsedVersionRange",
    "reported_version_range",
]
