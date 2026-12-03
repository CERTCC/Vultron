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
"""Domain representation of an authored product status (CM-37, ADR-0220).

A product status is one author's statement of the status of one vendor's
product for one of the case's vulnerability items.  Its content is the
per-product slice of a CSAF 2.1 vulnerability entry, in CSAF's own
structure, field names and values, in the types generated from the pinned
schema (:mod:`vultron.core.models.csaf`, ADR-0225):

- ``product_status`` names the CSAF product status lists the product is in,
  each by its CSAF field name (``known_affected``, ``fixed``, and the rest
  of the generated :class:`~vultron.core.models.csaf.ProductStatus`'s
  fields);
- ``remediations`` holds CSAF remediations, and ``flags`` CSAF flags.

Vultron adds only the author, the product and the vulnerability item.  In
CSAF a list names its products by ``product_id``, a token that names a
product inside one document; a product status is about one product, which
it names by its Vultron id, so a list holds no ids and a remediation or flag
names no products or groups of its own.
"""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, model_validator

from vultron.core.models.base import (
    CoreObject,
    NonEmptyString,
    PropertyValueKind,
    vultron_property,
)
from vultron.core.models.csaf import (
    Flag,
    ProductStatus as CsafProductStatus,
    Remediation,
)

#: The CSAF product status lists, by their field names in the generated
#: model of the pinned schema, so a draft that changes them is one
#: regeneration (CSAF-05-002).
CSAF_STATUS_LISTS: frozenset[str] = frozenset(CsafProductStatus.model_fields)

#: CSAF mandatory test 6.1.6, "Contradicting Product Status": the groups a
#: product may be in only one of, each the status lists that form it.
#: ``recommended`` belongs to no group.
CONTRADICTING_STATUS_GROUPS: dict[str, frozenset[str]] = {
    "affected": frozenset(
        {"first_affected", "known_affected", "last_affected"}
    ),
    "not affected": frozenset({"known_not_affected"}),
    "fixed": frozenset({"first_fixed", "fixed"}),
    "under investigation": frozenset({"under_investigation"}),
    "unknown": frozenset({"unknown"}),
}


def _csaf_status_list(name: str) -> str:
    """Refuse a name that is not a CSAF product status list."""
    if name not in CSAF_STATUS_LISTS:
        raise ValueError(
            f"'{name}' is not a CSAF product status list; one of"
            f" {sorted(CSAF_STATUS_LISTS)}"
        )
    return name


#: One CSAF product status list, by its CSAF field name.
type ProductStatusList = Annotated[str, AfterValidator(_csaf_status_list)]

#: The one declaration of ``productStatus``, ``remediations`` and ``flags``,
#: shared by the product status and by the statuses a case proposer states,
#: so each wire name means one thing (VM-10-012).
PRODUCT_STATUS_LISTS_PROPERTY = vultron_property(
    (
        "The CSAF product status lists a product status puts its "
        "product in, each by its CSAF field name"
    ),
    PropertyValueKind.SET,
)
REMEDIATIONS_PROPERTY = vultron_property(
    (
        "The CSAF remediations a product status states for its "
        "product, with no product or group ids of their own"
    ),
    PropertyValueKind.JSON,
)
FLAGS_PROPERTY = vultron_property(
    (
        "The CSAF flags a product status states for its product, "
        "with no product or group ids of their own"
    ),
    PropertyValueKind.JSON,
)
#: The one declaration of ``reporterStatuses``: the statuses an original
#: report's sender states of a vendor's products, carried on a case proposal
#: or on the Case Owner's Invite for the CASE_MANAGER to put on the vendor's
#: record, each authored by that reporter (ADR-0220).
REPORTER_STATUSES_PROPERTY = vultron_property(
    (
        "The statuses a case's original report states of a vendor's "
        "products, each authored by that report's sender"
    ),
    PropertyValueKind.LIST,
)


def contradicting_groups(lists: list[str]) -> list[str]:
    """The CSAF 6.1.6 groups *lists* puts one product in, when more than one.

    Empty when the lists contradict nothing: a product is in at most one of
    the groups, whatever lists outside them it is in too.
    """
    groups = [
        group
        for group, members in CONTRADICTING_STATUS_GROUPS.items()
        if members.intersection(lists)
    ]
    return groups if len(groups) > 1 else []


def require_one_statement(
    product_status: list[str],
    remediations: list[Remediation],
    flags: list[Flag],
) -> None:
    """Refuse an empty, repeated, contradicting or re-targeted statement.

    A status states at least one list, remediation or flag.  A list is
    named once.  The lists do not contradict each other (CSAF test 6.1.6,
    CM-37-005).  A remediation or flag is about the status's own product, so
    it names no products or groups (CM-37-004).  Shared by the product
    status and by the statuses a case proposer or a Case Owner's Invite
    states, which become ones (CP-01-022).

    Raises:
        ValueError: the statement breaks one of those rules.
    """
    if not (product_status or remediations or flags):
        raise ValueError(
            "a product status states at least one CSAF product status"
            " list, remediation or flag (CM-37-004)"
        )
    if len(set(product_status)) != len(product_status):
        raise ValueError(
            "a product status names each CSAF product status list once:"
            f" {product_status}"
        )
    if groups := contradicting_groups(product_status):
        raise ValueError(
            "a product status puts its product in contradicting CSAF"
            f" product status groups {groups} (CSAF test 6.1.6,"
            " CM-37-005)"
        )
    for kind, entries in (("remediation", remediations), ("flag", flags)):
        for entry in entries:
            if entry.product_ids is not None or entry.group_ids is not None:
                raise ValueError(
                    f"a product status's {kind} is about its own product,"
                    " so it names no product_ids or group_ids (CM-37-004)"
                )


class ProductStatus(CoreObject):
    """One author's status of a product for one vulnerability item (CM-37-001).

    ``attributed_to`` is always set, the vendor's own status included: an
    absent author is not a way of saying "the vendor" (ADR-0220).
    ``product`` is the id of a product the vendor's participant record holds
    and ``vulnerability_item`` the id of a vulnerability item the case holds;
    ``context`` names the case.

    The content is CSAF's (CM-37-004): ``product_status`` the status lists
    the product is in, by their CSAF field names, ``remediations`` CSAF
    remediations and ``flags`` CSAF flags, each with no ``product_ids`` or
    ``group_ids``, which the status's own ``product`` replaces.  End of
    life is a ``no_fix_planned`` remediation whose ``details`` says so, and
    a fixed version is a product of its own, in ``fixed``.  A status whose
    lists contradict each other (CSAF mandatory test 6.1.6) is refused at
    construction (CM-37-005).

    ``type_`` is ``"ProductStatus"`` to match the wire value and to
    auto-register this class in :data:`CORE_VOCABULARY`.
    """

    # Every author states it (ADR-0176), and a receiver refuses a received
    # one without it (CLP-15-011).
    published: datetime

    type_: Literal["ProductStatus"] = Field(
        default="ProductStatus",
        validation_alias="type",
        serialization_alias="type",
    )
    # A product status always names its author and its case (CM-37-001).
    attributed_to: NonEmptyString  # pyright: ignore[reportIncompatibleVariableOverride, reportGeneralTypeIssues]
    context: NonEmptyString  # pyright: ignore[reportGeneralTypeIssues]
    product: NonEmptyString = Field(
        json_schema_extra=vultron_property(
            "The id of the product a product status is about",
            PropertyValueKind.IRI,
        ),
    )
    vulnerability_item: NonEmptyString = Field(
        json_schema_extra=vultron_property(
            "The id of the vulnerability item a product status is about",
            PropertyValueKind.IRI,
        ),
    )
    product_status: list[ProductStatusList] = Field(
        default_factory=list,
        json_schema_extra=PRODUCT_STATUS_LISTS_PROPERTY,
    )
    remediations: list[Remediation] = Field(
        default_factory=list,
        json_schema_extra=REMEDIATIONS_PROPERTY,
    )
    flags: list[Flag] = Field(
        default_factory=list,
        json_schema_extra=FLAGS_PROPERTY,
    )

    @model_validator(mode="after")
    def _one_consistent_csaf_statement(self) -> Self:
        """Refuse an empty, repeated, contradicting or re-targeted statement.

        A status states at least one list, remediation or flag.  A list is
        named once.  The lists do not contradict each other (CSAF test
        6.1.6, CM-37-005).  A remediation or flag is about the status's own
        product, so it names no products or groups (CM-37-004).
        """
        require_one_statement(
            self.product_status, self.remediations, self.flags
        )
        return self

    def states_about(
        self, author: str, product: str, vulnerability_item: str
    ) -> bool:
        """Whether this is *author*'s status of *product* for that item."""
        return (
            self.attributed_to == author
            and self.product == product
            and self.vulnerability_item == vulnerability_item
        )


__all__ = [
    "CONTRADICTING_STATUS_GROUPS",
    "FLAGS_PROPERTY",
    "PRODUCT_STATUS_LISTS_PROPERTY",
    "REMEDIATIONS_PROPERTY",
    "REPORTER_STATUSES_PROPERTY",
    "CSAF_STATUS_LISTS",
    "ProductStatus",
    "ProductStatusList",
    "contradicting_groups",
    "require_one_statement",
]
