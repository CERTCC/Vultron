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

"""Request bodies for a participant's offer of case content (CM-34, CM-36).

TRIG-03-001: each body names its case (``case_id``).
TRIG-03-002: unknown fields are silently ignored (``extra="ignore"``).
"""

from typing import Self

from pydantic import AliasChoices, Field, model_validator

from vultron.core.models.base import NonEmptyString
from vultron.core.models.case_reference import (
    CaseReferenceLink,
    require_disclosure_only_when_public,
)
from vultron.core.models.product import (
    ProductBranch,
    ProductHelper,
    ProductSubpath,
)
from vultron.core.models.vulnerability_item import (
    VulnerabilityItemId,
    VulnerabilityItemNote,
)
from vultron.core.models.wire_keys import input_keys
from vultron.core.use_cases.triggers.request_bodies._base import (
    CaseTriggerRequest,
)

#: The CSAF full product name fields other than ``name`` a product offer may
#: supply (CM-36-003).
_PRODUCT_CONTENT_FIELDS = (
    "branches",
    "product_identification_helper",
    "beginning_product_reference",
    "subpaths",
)


def _item_fields(
    name: str | None,
    ids: list[VulnerabilityItemId],
    vul_notes: list[VulnerabilityItemNote],
) -> dict[str, object]:
    """A vulnerability item's offered fields, by field name."""
    return {"name": name, "ids": list(ids), "vul_notes": list(vul_notes)}


class OfferVulnerabilityItemToCaseRequest(CaseTriggerRequest):
    """Request body for the offer-vulnerability-item-to-case trigger.

    The fields of the item the participant proposes (CM-05-018): a ``name``
    (CSAF's ``title``), its tracking ``ids`` and its ``vul_notes``.  An item
    must name its vulnerability or identify it, so ``name`` or ``ids`` is
    required.
    """

    name: NonEmptyString | None = None
    ids: list[VulnerabilityItemId] = Field(default_factory=list)
    vul_notes: list[VulnerabilityItemNote] = Field(default_factory=list)

    @property
    def offered_fields(self) -> dict[str, object]:
        """The item's content, by field name, for the tree that builds it."""
        return _item_fields(self.name, self.ids, self.vul_notes)

    @model_validator(mode="after")
    def _names_or_identifies_the_vulnerability(self) -> Self:
        """Refuse an item that neither names nor identifies its vulnerability."""
        if self.name is None and not self.ids:
            raise ValueError(
                "an offered vulnerability item needs a name or at least one"
                " of its ids (CM-05-018)"
            )
        return self


class OfferCaseReferenceToCaseRequest(CaseTriggerRequest):
    """Request body for the offer-case-reference-to-case trigger.

    The reference the participant proposes: its ``url`` Link (``href``, and
    optionally ``name``, ``mediaType`` and ``rel``), an optional ``name``,
    whether the resource is ``public`` and, for a public one, whether it
    ``discloses_vul`` (CM-05-005, CM-05-022, CM-05-024, CM-34-003).  The
    ``href`` may be the id of a Note of the case (CM-05-027).
    """

    url: CaseReferenceLink
    name: NonEmptyString | None = None
    public: bool
    # The wire spelling too, as the Link's own fields take theirs: a body
    # copied from a reference must not lose its disclosure claim to
    # ``extra="ignore"`` (CM-05-026).
    discloses_vul: bool = Field(
        default=False,
        validation_alias=AliasChoices("discloses_vul", "disclosesVul"),
    )

    @model_validator(mode="before")
    @classmethod
    def _one_disclosure_claim(cls, data: object) -> object:
        """Refuse a body that spells the disclosure marker both ways with two
        values: the alias would keep one and drop the other unread
        (CM-05-026).
        """
        if not isinstance(data, dict):
            return data
        stated = [
            data[key]
            for key in input_keys(cls, "discloses_vul")
            if key in data
        ]
        if any(value != stated[0] for value in stated[1:]):
            raise ValueError(
                "the body states discloses_vul and disclosesVul with"
                " different values; state the disclosure marker once"
            )
        return data

    @model_validator(mode="after")
    def _discloses_only_when_public(self) -> Self:
        """Refuse a reference that is not public and claims to disclose the
        vul, at the request edge, before anything is built (CM-05-026).
        """
        require_disclosure_only_when_public(self.public, self.discloses_vul)
        return self

    @property
    def offered_fields(self) -> dict[str, object]:
        """The reference's content, by field name, for the tree that builds it."""
        return {
            "url": self.url,
            "name": self.name,
            "public": self.public,
            "discloses_vul": self.discloses_vul,
        }


class OfferVulnerabilityItemUpdateRequest(CaseTriggerRequest):
    """Request body for the offer-vulnerability-item-update trigger.

    ``item_id`` names an item the case holds, and the other fields are the
    change the participant proposes (CM-34-002): a new ``name``, and
    ``ids`` and ``vul_notes`` entries to add.  An admitted update replaces
    the name and appends each entry the item lacks; it removes nothing
    (CM-34-007, CM-34-011).  An update that supplies none of them would
    change nothing, so one of them is required.
    """

    item_id: NonEmptyString
    name: NonEmptyString | None = None
    ids: list[VulnerabilityItemId] = Field(default_factory=list)
    vul_notes: list[VulnerabilityItemNote] = Field(default_factory=list)

    @property
    def offered_fields(self) -> dict[str, object]:
        """The fields the update supplies, by field name (CM-34-007).

        A field the request leaves out stays absent or empty, which supplies
        nothing, so the update states only what it changes.
        """
        return _item_fields(self.name, self.ids, self.vul_notes)

    @model_validator(mode="after")
    def _supplies_a_change(self) -> Self:
        """Refuse an update that supplies no field to change."""
        if self.name is None and not self.ids and not self.vul_notes:
            raise ValueError(
                "an offered vulnerability item update needs a name, an id or"
                " a note to supply (CM-34-007)"
            )
        return self


class _ProductContent(CaseTriggerRequest):
    """The CSAF full product name fields a product offer carries (CM-36-003).

    Each is CSAF's own field, in the type generated from the pinned schema:
    the ``name``, the ``branches`` below the vendor, the
    ``product_identification_helper``, and, for a combined product, the
    ``beginning_product_reference`` and ``subpaths`` that name held
    products by id (CM-36-004).
    """

    name: NonEmptyString | None = None
    branches: list[ProductBranch] = Field(default_factory=list)
    product_identification_helper: ProductHelper | None = None
    beginning_product_reference: NonEmptyString | None = None
    subpaths: list[ProductSubpath] = Field(default_factory=list)

    @property
    def offered_fields(self) -> dict[str, object]:
        """The product's ``name`` and every other CSAF field this body supplies.

        A field the body leaves out is not named, so an update states only
        what it changes (CM-36-007).  ``name`` is always named, ``None``
        when the body gives none.
        """
        return {
            "name": self.name,
            **{
                field: getattr(self, field)
                for field in _PRODUCT_CONTENT_FIELDS
                if field in self.model_fields_set
            },
        }


class OfferProductToParticipantRequest(_ProductContent):
    """Request body for the offer-product-to-participant trigger.

    ``participant_id`` names the vendor's participant record the product
    joins (CM-36-001, CM-36-005); a product needs its ``name``.
    """

    participant_id: NonEmptyString

    @model_validator(mode="after")
    def _names_the_product(self) -> Self:
        """Refuse a product with no name: CSAF requires one (CM-36-003)."""
        if self.name is None:
            raise ValueError("an offered product needs a name (CM-36-003)")
        return self


class OfferProductUpdateRequest(_ProductContent):
    """Request body for the offer-product-update trigger.

    ``product_id`` names a product the case holds, and the other fields are
    the change the participant proposes (CM-36-005).  An admitted update
    replaces each single-valued field it supplies and merges the
    identification helpers, removing none (CM-36-007).  An update that
    supplies none of them would change nothing, so one is required.
    """

    product_id: NonEmptyString

    @model_validator(mode="after")
    def _supplies_a_change(self) -> Self:
        """Refuse an update that supplies no field to change."""
        if (
            self.name is None
            and not self.branches
            and self.product_identification_helper is None
            and self.beginning_product_reference is None
            and not self.subpaths
        ):
            raise ValueError(
                "an offered product update needs a field to supply (CM-36-007)"
            )
        return self


class AcceptCaseContentOfferRequest(CaseTriggerRequest):
    """Request body for the accept-case-content-offer trigger.

    The CASE_MANAGER admits the content offer ``offer_id`` (CM-34-004,
    CM-34-005).
    """

    offer_id: NonEmptyString


class RejectCaseContentOfferRequest(CaseTriggerRequest):
    """Request body for the reject-case-content-offer trigger.

    The CASE_MANAGER declines the content offer ``offer_id``; ``reason``
    travels in the ``Reject``'s ``summary`` (CM-34-004, CM-34-006).
    """

    offer_id: NonEmptyString
    reason: NonEmptyString | None = None


__all__ = [
    "AcceptCaseContentOfferRequest",
    "OfferProductToParticipantRequest",
    "OfferProductUpdateRequest",
    "OfferCaseReferenceToCaseRequest",
    "OfferVulnerabilityItemToCaseRequest",
    "OfferVulnerabilityItemUpdateRequest",
    "RejectCaseContentOfferRequest",
]
