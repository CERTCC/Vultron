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
"""

from datetime import datetime
from typing import Literal, Self

from pydantic import Field, model_validator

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

#: A step of a product's branch path below its vendor: a CSAF branch
#: (``branches_t`` item), with its ``category`` and ``name``.
type ProductBranch = BranchesTItem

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


def require_branch_path(branches: list[ProductBranch]) -> None:
    """Refuse a branch path that is a tree, or that names its vendor.

    A step of a product's branch path is one CSAF branch, so it nests no
    branches and names no product, and the path starts below the vendor, so
    no step is a ``vendor`` branch (CM-36-003).  Shared by the product and by
    a product a case proposer states, which becomes one (CP-01-022).

    Raises:
        ValueError: a step breaks one of those rules.
    """
    for step in branches:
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
      ``product_version``) and ``name``.  The vendor branch is the record's
      own vendor, so the path does not repeat it, and a step is one branch,
      never a tree of them.
    - ``product_identification_helper`` holds CSAF's helpers, such as a
      ``cpe`` and ``purls``.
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
    name: NonEmptyString  # pyright: ignore[reportIncompatibleVariableOverride, reportGeneralTypeIssues]

    branches: list[ProductBranch] = Field(
        default_factory=list,
        json_schema_extra=PRODUCT_BRANCHES_PROPERTY,
    )
    product_identification_helper: ProductIdentificationHelper | None = Field(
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
    "ProductSubpath",
    "require_branch_path",
]
