#!/usr/bin/env python
# pyright: reportGeneralTypeIssues=false
#  Copyright (c) 2023-2025 Carnegie Mellon University and Contributors.
#  - see Contributors.md for a full list of Contributors
#  - see ContributionInstructions.md for information on how you can Contribute to this project
#  Vultron Multiparty Coordinated Vulnerability Disclosure Protocol Prototype is
#  licensed under a MIT (SEI)-style license, please see LICENSE.md distributed
#  with this Software or contact permission@sei.cmu.edu for full terms.
#  Created, in part, with funding and support from the United States Government
#  (see Acknowledgments file). This program may include and/or can make use of
#  certain third party source code, object code, documentation and other files
#  (“Third Party Software”). See LICENSE.md for more details.
#  Carnegie Mellon®, CERT® and CERT Coordination Center® are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University
"""Case activities that create, update, announce or add content to a case."""

from typing import ClassVar, Self

from pydantic import Field, model_validator

from vultron.primitives import NonEmptyString
from vultron.wire.as2.vocab.activities._status_history import (
    require_status_history_add,
)
from vultron.wire.as2.vocab.activities.base import DeferredBuild
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Add,
    as_Announce,
    as_Create,
    as_Update,
)
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipantRef,
)
from vultron.wire.as2.vocab.objects.case_reference import as_CaseReference
from vultron.wire.as2.vocab.objects.case_status import as_CaseStatus
from vultron.wire.as2.vocab.objects.product import as_Product
from vultron.wire.as2.vocab.objects.product_status import as_ProductStatus
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
    as_VulnerabilityCaseRef,
)
from vultron.wire.as2.vocab.objects.vulnerability_item import (
    as_VulnerabilityItem,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

########################################################################################
# Activities in which the VulnerabilityCase is a target
########################################################################################


class _AddReportToCaseActivity(DeferredBuild, as_Add):
    """Add a VulnerabilityReport to a VulnerabilityCase
    object_: as_VulnerabilityReport
    target: as_VulnerabilityCase
    """

    object_: as_VulnerabilityReport = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_VulnerabilityCaseRef = None
    # The id of the Offer(VulnerabilityReport) the report arrived in, carried
    # on the CASE_MANAGER's ``add_report_to_case`` entry for the case's
    # participants, who were never sent the Offer (CP-01-007, CM-11-020).
    # By id only: the entry fans out to every participant, and the Offer is
    # the Reporter's message to its receiver.  The Offer's sender is the
    # report's ``attributedTo``.  AS2's ``inReplyTo`` names it, as on
    # ``as_CaseProposal`` (#6419).
    in_reply_to: NonEmptyString | None = Field(
        default=None,
        validation_alias="inReplyTo",
        serialization_alias="inReplyTo",
        description="Id of the Offer(VulnerabilityReport) the report arrived in.",
    )


# add CaseStatus to <case>/statuses
class _AddStatusToCaseActivity(DeferredBuild, as_Add):
    """Add a CaseStatus to the case's status history (ADR-0204).

    Only the CASE_MANAGER sends it (RSH-04-001).  ``target`` is
    ``<case>/statuses``, the ordered history whose newest item is the case's
    current status, and ``context`` is that same case.  A participant reports
    a case status inside its own ``Add(ParticipantStatus)`` (RSH-04-007).
    """

    object_: as_CaseStatus = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: NonEmptyString

    @model_validator(mode="after")
    def _names_its_case_status_history(self) -> Self:
        require_status_history_add(self, case_history=True)
        return self


# add a VulnerabilityItem or a CaseReference to a VulnerabilityCase
class _AddVulnerabilityItemToCaseActivity(DeferredBuild, as_Add):
    """The CASE_MANAGER added a vulnerability item to a VulnerabilityCase.

    The snapshot shape of a CASE_MANAGER-authored ledger entry carrying the
    item in full, labelled ``add_vulnerability_item_to_case`` (CLP-07-021):
    the case lists its items, so the one ``Add`` both brings the item and
    attaches it.  The registry recognizes it, but no received use case
    handles it (ADR-0140): a participant takes the item from the ledger.

    object_: as_VulnerabilityItem
    target: as_VulnerabilityCase
    """

    object_: as_VulnerabilityItem = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_VulnerabilityCaseRef = None


class _AddCaseReferenceToCaseActivity(DeferredBuild, as_Add):
    """The CASE_MANAGER added a case reference to a VulnerabilityCase.

    The snapshot shape of a CASE_MANAGER-authored ledger entry carrying the
    reference in full, labelled ``add_case_reference_to_case``
    (CLP-07-021).  The registry recognizes it, but no received use case
    handles it (ADR-0140).

    object_: as_CaseReference
    target: as_VulnerabilityCase
    """

    object_: as_CaseReference = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_VulnerabilityCaseRef = None


class _UpdateVulnerabilityItemActivity(DeferredBuild, as_Update):
    """A change to one of a case's vulnerability items (CM-34-002, CM-34-007).

    Two acts take this shape.  A participant's proposed change, carried
    inside its ``Offer`` to the CASE_MANAGER, states only the fields it
    changes (CM-34-002).  The CASE_MANAGER's own record of a change it
    admitted, labelled ``update_vulnerability_item``, carries the revised
    item in full (CLP-07-021).  ``context`` names the case.  The registry
    recognizes it, but no received use case handles it (ADR-0140): a
    participant takes the revised item from the ledger.

    object_: as_VulnerabilityItem
    """

    object_: as_VulnerabilityItem = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _AddProductToParticipantActivity(DeferredBuild, as_Add):
    """A product added to its vendor's participant record (CM-36-001).

    The ``Add`` targets the vendor's participant record, which holds the
    product, and ``context`` names the case.  Two acts take this shape.  A
    participant's proposed product, carried in full inside its ``Offer`` to
    the CASE_MANAGER (CM-36-005).  The CASE_MANAGER's own record of a
    product it admitted, labelled ``add_product_to_participant``
    (CLP-07-021).  The registry recognizes it, but no received use case
    handles it (ADR-0140): a participant takes the product from the ledger.

    object_: as_Product
    target: as_CaseParticipant
    """

    object_: as_Product = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_CaseParticipantRef = None


class _AddProductStatusToParticipantActivity(DeferredBuild, as_Add):
    """A product status added to its vendor's participant record (CM-37-003).

    ``Add(ProductStatus)[target=CaseParticipant]``: an author's status of a
    product the vendor's record holds, carried in full, sent to the
    CASE_MANAGER, which admits it whole or refuses it whole.  ``context``
    names the case.  The admitted ``Add`` is the act's own ledger entry, so
    a participant takes the status from the ledger (CLP-07-013).

    object_: as_ProductStatus
    target: as_CaseParticipant
    """

    object_: as_ProductStatus = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_CaseParticipantRef = None


class _UpdateProductActivity(DeferredBuild, as_Update):
    """A change to a product a vendor's participant record holds (CM-36-007).

    Two acts take this shape.  A participant's proposed change, carried
    inside its ``Offer`` to the CASE_MANAGER, carries the product's id, its
    name and only the other fields it changes (CM-36-005).  The
    CASE_MANAGER's own record of a change it admitted, labelled
    ``update_product``, carries the revised product in full (CLP-07-021).
    ``context`` names the case.  The registry recognizes it, but no received
    use case handles it (ADR-0140): a participant takes the revised product
    from the ledger.

    object_: as_Product
    """

    object_: as_Product = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


########################################################################################
# Activities in which the VulnerabilityCase is an object #
########################################################################################


# create a VulnerabilityCase
class _CreateCaseActivity(DeferredBuild, as_Create):
    """Create a VulnerabilityCase.
    object_: as_VulnerabilityCase
    """

    object_: as_VulnerabilityCase = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


# Add a Note to a VulnerabilityCase
class _AddNoteToCaseActivity(DeferredBuild, as_Add):
    """Add a Note to a VulnerabilityCase.
    object_: Note
    target: as_VulnerabilityCase
    """

    object_: as_Note = Field(
        ..., validation_alias="object", serialization_alias="object"
    )
    target: as_VulnerabilityCaseRef = None


# update a VulnerabilityCase
class _UpdateCaseActivity(DeferredBuild, as_Update):
    """Update a VulnerabilityCase.

    The CASE_MANAGER's own act naming a new Case Owner, committed as its
    ``update_case_owner`` ledger entry (CM-21-024, CLP-07-013).  The registry
    recognizes it, but no received use case handles it, so an inbox reports
    a received one as "no use case found" (ADR-0140).

    object_: as_VulnerabilityCase
    """

    object_: as_VulnerabilityCase = Field(
        ..., validation_alias="object", serialization_alias="object"
    )


class _AnnounceVulnerabilityCaseActivity(DeferredBuild, as_Announce):
    """The case owner announces full case details to a newly accepted invitee.

    Sent by the case owner after an ``Accept(Invite)`` is received and the
    invitee's embargo consent has been verified (MV-10-003 through MV-10-005,
    CM-11-001).
    The full :class:`VulnerabilityCase` is sent as the inline object so the
    recipient can seed their local DataLayer.

    ``object_``: :class:`VulnerabilityCase` — the complete case object.

    Declares ``object_`` in :attr:`inline_required_refs` (DL-08-001): the
    copy is the message, not a reference to the case the receiver already
    holds.  Collapsed to an id, the receiver's rebuild of the activity read
    back its own stored case instead of the copy, so a replica holding the
    case could never be updated by one, and the copy's ledger position was
    lost (SYNC-16-005, SYNC-16-006).
    """

    object_: as_VulnerabilityCase = Field(
        ..., validation_alias="object", serialization_alias="object"
    )

    inline_required_refs: ClassVar[frozenset[str]] = frozenset({"object_"})
