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

from pydantic import Field, model_validator

from vultron.core.models.base import NonEmptyString
from vultron.core.models.case_reference import CaseReferenceLink
from vultron.core.models.csaf import ProductIdentificationHelper
from vultron.core.models.product import ProductBranch, ProductSubpath
from vultron.core.models.vulnerability_item import (
    VulnerabilityItemId,
    VulnerabilityItemNote,
)
from vultron.core.use_cases.triggers.request_bodies._base import (
    CaseTriggerRequest,
)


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
    optionally ``name``, ``mediaType`` and ``rel``) and an optional ``name``
    (CM-05-005, CM-34-003).
    """

    url: CaseReferenceLink
    name: NonEmptyString | None = None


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
    product_identification_helper: ProductIdentificationHelper | None = None
    beginning_product_reference: NonEmptyString | None = None
    subpaths: list[ProductSubpath] = Field(default_factory=list)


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
