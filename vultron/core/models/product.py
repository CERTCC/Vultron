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

"""Domain representation of a vendor's product (CM-36-003, ADR-0220).

A product is a CSAF 2.1 full product name, held on the participant record of
its vendor.  Its content is CSAF's own structure, in the types generated from
the pinned schema (:mod:`vultron.core.models.csaf`, ADR-0225), so a CSAF
product tree maps in and out with no translation table.  Vultron adds only
the object's id, which statements about the product point at.

CSAF's ``product_id`` is a token that names a product inside one document,
so it is not part of the product: a CSAF projection gives each product the
token its document uses.  For the same reason a combined product's parts are
named by their Vultron ids, in CSAF's own product path fields.

A product's identifier fields are of the types :data:`ProductBranch` and
:data:`ProductHelper`, which refuse a VERS range that is not in canonical
form and a PURL that is not valid (CSAF 2.1 tests 6.1.50 and 6.1.13,
:mod:`vultron.core.models.package_identifiers`).  Every model that holds a
product's content uses them, so each edge that builds one decides what an
invalid identifier does (ADR-0032).  A held product's path
(:data:`ProductPathStep`) may also hold a reporter's range that was not
canonical, rewritten or marked unparsed by a CSAF reader
(:mod:`vultron.core.models.reported_version_range`); a vendor's own offer
never states one (CM-36-009).
"""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Discriminator, Field, Tag, model_validator

from vultron.core.models.base import (
    CoreObject,
    NonEmptyString,
    PropertyValueKind,
    vultron_property,
)
from vultron.core.models.csaf import (
    BranchesTItem,
    Category6,
    ProductIdentificationHelper,
    SubpathT,
)
from vultron.core.models.package_identifiers import (
    is_vers_range,
    require_purl,
    require_vers_range,
)
from vultron.core.models.reported_version_range import (
    RewrittenVersionRange,
    UnparsedVersionRange,
)


def require_canonical_vers(branch: BranchesTItem) -> BranchesTItem:
    """Return *branch* unless it is a ``product_version_range`` whose VERS
    is not in normalised canonical form (CSAF 2.1 test 6.1.50).

    A range with no ``vers:`` scheme is a vls, which the CSAF projection's
    branch name tests check (:mod:`vultron.wire.csaf.conformance`).

    Raises:
        ValueError: naming the VERS and why it is not canonical.
    """
    if is_vers_range(branch.category.value, branch.name):
        require_vers_range(branch.name)
    return branch


def require_valid_purls(
    helper: ProductIdentificationHelper,
) -> ProductIdentificationHelper:
    """Return *helper* when each of its PURLs is valid (CSAF 2.1 test 6.1.13).

    Raises:
        ValueError: naming the first invalid PURL, by its index in
            ``purls``, and why it is not valid.
    """
    for index, purl in enumerate(helper.purls or []):
        try:
            require_purl(str(purl.root))
        except ValueError as exc:
            raise ValueError(f"purls[{index}]: {exc}") from exc
    return helper


#: A step of a product's branch path below its vendor: a CSAF branch
#: (``branches_t`` item), with its ``category`` and ``name``, whose VERS
#: range, if it names one, is in canonical form.
type ProductBranch = Annotated[
    BranchesTItem, AfterValidator(require_canonical_vers)
]


def _step_kind(step: object) -> str:
    """Which kind of path step *step* is: a reported range by its
    ``parsed`` mark, else a CSAF branch."""
    parsed = (
        step.get("parsed")
        if isinstance(step, dict)
        else getattr(step, "parsed", None)
    )
    if parsed is True:
        return "rewritten"
    if parsed is False:
        return "unparsed"
    return "csaf"


#: A step of a held product's path: a CSAF branch, or a reporter's version
#: range that was not canonical, rewritten or kept unparsed (CSAF-02-015,
#: CSAF-02-016).  A vendor's own offer states only CSAF branches
#: (:data:`ProductBranch`); the marked ranges are a CSAF reader's.
type ProductPathStep = Annotated[
    Annotated[ProductBranch, Tag("csaf")]
    | Annotated[RewrittenVersionRange, Tag("rewritten")]
    | Annotated[UnparsedVersionRange, Tag("unparsed")],
    Discriminator(_step_kind),
]


def holds_reported_range(branches: list[ProductPathStep]) -> bool:
    """Whether *branches* hold a range marked as read from a reporter's
    document, which a vendor's own offer never states (CM-36-009)."""
    return any(
        isinstance(step, RewrittenVersionRange | UnparsedVersionRange)
        for step in branches
    )


#: A product's CSAF identification helpers, every PURL of them valid.
type ProductHelper = Annotated[
    ProductIdentificationHelper, AfterValidator(require_valid_purls)
]

#: A step of a combined product's path: a CSAF relationship category and the
#: next product (``product_paths`` ``subpaths``).
type ProductSubpath = SubpathT

#: The one declaration of ``branches`` and of
#: ``productIdentificationHelper``, shared by the product and by a product a
#: case proposer states, so each wire name means one thing (VM-10-012).
PRODUCT_BRANCHES_PROPERTY = vultron_property(
    (
        "A product's path in its vendor's product hierarchy, the CSAF "
        "branches below the vendor"
    ),
    PropertyValueKind.JSON,
)
PRODUCT_HELPER_PROPERTY = vultron_property(
    (
        "The CSAF product identification helpers of a product, such "
        "as a CPE or package URLs"
    ),
    PropertyValueKind.JSON,
)


def require_branch_path(branches: list[ProductPathStep]) -> None:
    """Refuse a branch path that is a tree, or that names its vendor.

    A step of a product's branch path is one CSAF branch, so it nests no
    branches and names no product, and the path starts below the vendor, so
    no step is a ``vendor`` branch (CM-36-003).  Shared by the product and by
    a product a case proposer states, which becomes one (CP-01-022).

    Raises:
        ValueError: a step breaks one of those rules.
    """
    for step in branches:
        if not isinstance(step, BranchesTItem):
            continue  # a reported range, a product_version_range step
        if step.branches is not None or step.product is not None:
            raise ValueError(
                "a product's branch path is a list of branches, each"
                " with no branches or product of its own"
            )
        if step.category is Category6.vendor:
            raise ValueError(
                "a product's branch path starts below its vendor, which"
                " is the vendor whose participant record holds it"
            )


class Product(CoreObject):
    """A vendor's product, a CSAF 2.1 full product name (CM-36-003).

    The full product name's ``name`` is the product's inherited AS2
    ``name``, which means the same; a Vultron term never duplicates an AS2
    one (VM-10-009).  Every other field carries the CSAF field of the same
    name, in the generated CSAF type:

    - ``branches`` is the product's path in its vendor's product hierarchy,
      the CSAF branches from below the vendor down to the product, each
      with its ``category`` (such as ``product_name`` or
      ``product_version``) and ``name``, a VERS range in canonical form
      (6.1.50), or a reporter's range marked as a CSAF reader read it
      (CSAF-02-015, CSAF-02-016).  The vendor branch is the record's
      own vendor, so the path does not repeat it, and a step is one branch,
      never a tree of them.
    - ``product_identification_helper`` holds CSAF's helpers, such as a
      ``cpe`` and ``purls``, each PURL valid (6.1.13).
    - A combined product is a CSAF product path (CM-36-004): its
      ``beginning_product_reference`` and each of its ``subpaths``' next
      product name held products by their ids, joined by CSAF's
      relationship categories.  It has no branch path of its own, as a CSAF
      product path's full product name sits outside the branch tree.

    ``type_`` is ``"Product"`` to match the wire value and to auto-register
    this class in :data:`CORE_VOCABULARY`.
    """

    # Every author states it (ADR-0176), and a receiver refuses a received
    # one without it (CLP-15-011).
    published: datetime

    type_: Literal["Product"] = Field(
        default="Product",
        validation_alias="type",
        serialization_alias="type",
    )
    # CSAF's full product name requires its name (CM-36-003).
    name: NonEmptyString  # pyright: ignore[reportGeneralTypeIssues]

    branches: list[ProductPathStep] = Field(
        default_factory=list,
        json_schema_extra=PRODUCT_BRANCHES_PROPERTY,
    )
    product_identification_helper: ProductHelper | None = Field(
        default=None,
        json_schema_extra=PRODUCT_HELPER_PROPERTY,
    )
    beginning_product_reference: NonEmptyString | None = Field(
        default=None,
        json_schema_extra=vultron_property(
            "The id of the product a combined product's CSAF product path begins with",
            PropertyValueKind.IRI,
        ),
    )
    subpaths: list[ProductSubpath] = Field(
        default_factory=list,
        json_schema_extra=vultron_property(
            (
                "The CSAF relationship category and next product of each step "
                "of a combined product's path"
            ),
            PropertyValueKind.JSON,
        ),
    )

    @model_validator(mode="after")
    def _a_path_or_a_combination(self) -> Self:
        """Refuse a branch tree, a vendor branch and a half-stated combination.

        A step of the branch path is one CSAF branch, so it nests no
        branches and names no product.  The vendor is the record's own, so
        no step is a ``vendor`` branch.  A combined product states both its
        beginning product and at least one step after it, and has no branch
        path (CM-36-004).
        """
        require_branch_path(self.branches)
        if (self.beginning_product_reference is None) != (not self.subpaths):
            raise ValueError(
                "a combined product states its beginning product and at"
                " least one subpath, or neither"
            )
        if self.is_combined and self.branches:
            raise ValueError(
                "a combined product has no branch path of its own"
            )
        if self.id_ in self.part_ids():
            raise ValueError(
                "a combined product names other products, never itself"
            )
        return self

    @property
    def is_combined(self) -> bool:
        """Whether this product is a combination of held products (CM-36-004)."""
        return self.beginning_product_reference is not None

    def part_ids(self) -> list[str]:
        """The ids of the held products a combined product names, in order."""
        if self.beginning_product_reference is None:
            return []
        return [
            self.beginning_product_reference,
            *(step.next_product_reference.root for step in self.subpaths),
        ]


__all__ = [
    "PRODUCT_BRANCHES_PROPERTY",
    "PRODUCT_HELPER_PROPERTY",
    "Product",
    "ProductBranch",
    "ProductHelper",
    "ProductPathStep",
    "ProductSubpath",
    "holds_reported_range",
    "require_branch_path",
    "require_canonical_vers",
    "require_valid_purls",
]
