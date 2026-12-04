#!/usr/bin/env python
# pyright: reportGeneralTypeIssues=false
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
"""A participant's offer of case content, and the CASE_MANAGER's answers.

A participant proposes a new vulnerability item or case reference by
offering the act itself: ``Offer(Add(VulnerabilityItem, target=<case>))``
or ``Offer(Add(CaseReference, target=<case>))``, sent to the CASE_MANAGER
(CM-34-001, CM-34-003, ADR-0187).  It proposes a change to an item the
case holds as ``Offer(Update(VulnerabilityItem), target=<case>)``
(CM-34-002).  It proposes a new product as
``Offer(Add(Product, target=<participant>), target=<case>)`` and a change
to a held product as ``Offer(Update(Product), target=<case>)``
(CM-36-005).  The CASE_MANAGER answers each with an
``Accept`` when it admits the offer and a ``Reject`` when it declines it
(CM-34-004); each answer embeds the offer as it arrived.
"""

from pydantic import Field

from vultron.wire.as2.vocab.activities.base import (
    DeferredBuild,
    RepliesToObject,
)
from vultron.wire.as2.vocab.activities.case.content import (
    _AddCaseReferenceToCaseActivity,
    _AddProductToParticipantActivity,
    _AddVulnerabilityItemToCaseActivity,
    _UpdateProductActivity,
    _UpdateVulnerabilityItemActivity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Offer,
    as_Reject,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCaseRef,
)


class _OfferVulnerabilityItemToCaseActivity(DeferredBuild, as_Offer):
    """A participant offers a new vulnerability item for a case (CM-34-001).

    object_: the ``Add(VulnerabilityItem)[target=VulnerabilityCase]`` the
    participant proposes, carrying the new item in full.
    """

    object_: _AddVulnerabilityItemToCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _OfferCaseReferenceToCaseActivity(DeferredBuild, as_Offer):
    """A participant offers a new case reference for a case (CM-34-003).

    object_: the ``Add(CaseReference)[target=VulnerabilityCase]`` the
    participant proposes, carrying the reference object with its id and its
    ``url`` Link, not the bare Link (CM-34-003).
    """

    object_: _AddCaseReferenceToCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _OfferVulnerabilityItemUpdateActivity(DeferredBuild, as_Offer):
    """A participant offers a change to one of a case's items (CM-34-002).

    object_: the ``Update(VulnerabilityItem)`` the participant proposes,
    carrying the item's id and only the fields it changes.  An ``Update``
    has no target, so the case is the Offer's ``target``.
    """

    object_: _UpdateVulnerabilityItemActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_VulnerabilityCaseRef = None


class _AcceptVulnerabilityItemOfferActivity(
    DeferredBuild, RepliesToObject, as_Accept
):
    """The CASE_MANAGER admits a participant's item offer (CM-34-004)."""

    object_: _OfferVulnerabilityItemToCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _RejectVulnerabilityItemOfferActivity(
    DeferredBuild, RepliesToObject, as_Reject
):
    """The CASE_MANAGER declines a participant's item offer (CM-34-004)."""

    object_: _OfferVulnerabilityItemToCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _AcceptCaseReferenceOfferActivity(
    DeferredBuild, RepliesToObject, as_Accept
):
    """The CASE_MANAGER admits a participant's reference offer (CM-34-004)."""

    object_: _OfferCaseReferenceToCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _RejectCaseReferenceOfferActivity(
    DeferredBuild, RepliesToObject, as_Reject
):
    """The CASE_MANAGER declines a participant's reference offer (CM-34-004)."""

    object_: _OfferCaseReferenceToCaseActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _AcceptVulnerabilityItemUpdateOfferActivity(
    DeferredBuild, RepliesToObject, as_Accept
):
    """The CASE_MANAGER admits a participant's item update (CM-34-004)."""

    object_: _OfferVulnerabilityItemUpdateActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _RejectVulnerabilityItemUpdateOfferActivity(
    DeferredBuild, RepliesToObject, as_Reject
):
    """The CASE_MANAGER declines a participant's item update (CM-34-004)."""

    object_: _OfferVulnerabilityItemUpdateActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _OfferProductToParticipantActivity(DeferredBuild, as_Offer):
    """A participant offers a new product for a vendor (CM-36-005).

    object_: the ``Add(Product)`` the participant proposes, carrying the
    product in full, with the vendor's participant record as the ``Add``'s
    target.  The record is not the case, so the case is the Offer's
    ``target``.
    """

    object_: _AddProductToParticipantActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_VulnerabilityCaseRef = None


class _OfferProductUpdateActivity(DeferredBuild, as_Offer):
    """A participant offers a change to a held product (CM-36-005).

    object_: the ``Update(Product)`` the participant proposes, carrying the
    product's id, its name and only the other fields it changes.  An
    ``Update`` has no target, so the case is the Offer's ``target``.
    """

    object_: _UpdateProductActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_VulnerabilityCaseRef = None


class _AcceptProductOfferActivity(DeferredBuild, RepliesToObject, as_Accept):
    """The CASE_MANAGER admits a participant's product offer (CM-34-004)."""

    object_: _OfferProductToParticipantActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _RejectProductOfferActivity(DeferredBuild, RepliesToObject, as_Reject):
    """The CASE_MANAGER declines a participant's product offer (CM-34-004)."""

    object_: _OfferProductToParticipantActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _AcceptProductUpdateOfferActivity(
    DeferredBuild, RepliesToObject, as_Accept
):
    """The CASE_MANAGER admits a participant's product update (CM-34-004)."""

    object_: _OfferProductUpdateActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _RejectProductUpdateOfferActivity(
    DeferredBuild, RepliesToObject, as_Reject
):
    """The CASE_MANAGER declines a participant's product update (CM-34-004)."""

    object_: _OfferProductUpdateActivity = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
