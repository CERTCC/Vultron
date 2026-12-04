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
"""Factories for activities that create, update, announce or add to a case.

Spec: ``specs/activity-factories.yaml`` AF-01-001 through AF-04-003.
"""

from datetime import datetime
from typing import Any

from vultron.core.models.status_history import status_history_id
from vultron.wire.as2.context_agreement import case_uri_of
from vultron.wire.as2.factories._construct import build_activity
from vultron.wire.as2.factories._context import (
    case_target_ref,
    with_case_context,
)
from vultron.wire.as2.vocab.activities.case.content import (
    _AddCaseReferenceToCaseActivity,
    _AddNoteToCaseActivity,
    _AddProductStatusToParticipantActivity,
    _AddProductToParticipantActivity,
    _AddReportToCaseActivity,
    _AddStatusToCaseActivity,
    _AddVulnerabilityItemToCaseActivity,
    _AnnounceVulnerabilityCaseActivity,
    _CreateCaseActivity,
    _UpdateCaseActivity,
    _UpdateProductActivity,
    _UpdateVulnerabilityItemActivity,
)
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


def add_report_to_case_activity(
    report: as_VulnerabilityReport,
    target: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Add:
    """Build an Add(VulnerabilityReport)[target=VulnerabilityCase].

    Args:
        report: The ``as_VulnerabilityReport`` to add to the case.
        target: The ``as_VulnerabilityCase`` (or its URI) to which the
            report is being added.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``).

    Returns:
        An ``as_Add`` whose ``object_`` is the report and
        ``target`` is the case reference.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "add_report_to_case_activity",
        _AddReportToCaseActivity,
        at,
        lambda: {
            "object_": report,
            "target": case_target_ref(target),
            **kwargs,
        },
    )


def add_status_to_case_activity(
    status: as_CaseStatus,
    case: as_VulnerabilityCaseRef,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Add:
    """Build an Add(CaseStatus, target=<case>/statuses).

    The ``target`` is the case's status history, an ordered collection whose
    newest item is the case's current status, and ``context`` is the case
    (ADR-0204).

    Args:
        status: The ``as_CaseStatus`` to add.
        case: The ``as_VulnerabilityCase`` (or its URI) whose status history
            the status joins.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``).

    Returns:
        An ``as_Add`` whose ``object_`` is the status and whose ``target`` is
        ``<case>/statuses``.

    Raises:
        VultronActivityConstructionError: If *case* names no case, or
            Pydantic validation fails.
    """
    return build_activity(
        "add_status_to_case_activity",
        _AddStatusToCaseActivity,
        at,
        lambda: {
            "object_": status,
            "target": status_history_id(case_uri_of(case) or ""),
            **with_case_context(kwargs, case),
        },
        also=(ValueError,),
    )


def create_case_activity(
    case: as_VulnerabilityCase,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Create:
    """Build a Create(VulnerabilityCase).

    Args:
        case: The ``as_VulnerabilityCase`` being created.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Create`` whose ``object_`` is the case.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "create_case_activity",
        _CreateCaseActivity,
        at,
        lambda: {"object_": case, **kwargs},
    )


def add_note_to_case_activity(
    note: as_Note,
    target: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Add:
    """Build an Add(Note)[target=VulnerabilityCase].

    The note travels inline as the ``Add``'s ``object``: the ``object``
    field takes an ``as_Note`` and refuses a URI or a ``Link``, so this is
    the single message that both brings the note to its receiver and
    attaches it to the case (VAM-07-002, VAM-01-015).  ``context`` defaults
    to the case, so a CASE_MANAGER entry's sealed snapshot carries it
    (CLP-07-007).

    Args:
        note: The ``as_Note`` to add to the case, carried inline.
        target: The ``as_VulnerabilityCase`` (or its URI) to which the
            note is being added.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``).

    Returns:
        An ``as_Add`` whose ``object_`` is the note.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "add_note_to_case_activity",
        _AddNoteToCaseActivity,
        at,
        lambda: {
            "object_": note,
            "target": case_target_ref(target),
            **with_case_context(kwargs, target),
        },
    )


def add_vulnerability_item_to_case_activity(
    item: as_VulnerabilityItem,
    target: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Add:
    """Build an Add(VulnerabilityItem)[target=VulnerabilityCase].

    The snapshot shape of a CASE_MANAGER-authored ledger entry carrying the
    item in full (CLP-07-021): the case lists its items, so this one ``Add``
    both brings the item to a replica and attaches it to the case.
    ``context`` defaults to the case (CLP-07-007).

    Args:
        item: The item added to the case, carried inline.
        target: The case (or its URI) the item is added to.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``id_``).

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "add_vulnerability_item_to_case_activity",
        _AddVulnerabilityItemToCaseActivity,
        at,
        lambda: {
            "object_": item,
            "target": case_target_ref(target),
            **with_case_context(kwargs, target),
        },
    )


def add_case_reference_to_case_activity(
    reference: as_CaseReference,
    target: as_VulnerabilityCaseRef | None = None,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Add:
    """Build an Add(CaseReference)[target=VulnerabilityCase].

    The snapshot shape of a CASE_MANAGER-authored ledger entry carrying the
    reference in full (CLP-07-021), as
    :func:`add_vulnerability_item_to_case_activity` carries an item.

    Args:
        reference: The reference added to the case, carried inline.
        target: The case (or its URI) the reference is added to.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``id_``).

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "add_case_reference_to_case_activity",
        _AddCaseReferenceToCaseActivity,
        at,
        lambda: {
            "object_": reference,
            "target": case_target_ref(target),
            **with_case_context(kwargs, target),
        },
    )


def update_vulnerability_item_activity(
    item: as_VulnerabilityItem,
    case: as_VulnerabilityCaseRef,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Update:
    """Build an Update(VulnerabilityItem) with the case as its ``context``.

    The participant's proposed change, offered to the CASE_MANAGER, carries
    the item's id and only the fields it changes (CM-34-002).  The
    CASE_MANAGER's ``update_vulnerability_item`` ledger entry carries the
    revised item in full (CM-34-005, CLP-07-021); no received use case
    handles it (ADR-0140).

    Args:
        item: The ``as_VulnerabilityItem`` the update states, inline.
        case: The ``as_VulnerabilityCase`` (or its URI) that holds the item.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``id_``).

    Returns:
        An ``as_Update`` whose ``object_`` is the item.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "update_vulnerability_item_activity",
        _UpdateVulnerabilityItemActivity,
        at,
        lambda: {"object_": item, **with_case_context(kwargs, case)},
    )


def add_product_to_participant_activity(
    product: as_Product,
    participant: as_CaseParticipantRef,
    case: as_VulnerabilityCaseRef,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Add:
    """Build an Add(Product)[target=CaseParticipant] with the case as ``context``.

    A product is held on its vendor's participant record (CM-36-001), so the
    ``Add`` targets that record, and ``context`` names the case
    (CLP-07-007).  A participant's proposed product, offered to the
    CASE_MANAGER, carries it in full (CM-36-005); so does the CASE_MANAGER's
    ``add_product_to_participant`` ledger entry (CLP-07-021), which no
    received use case handles (ADR-0140).

    Args:
        product: The product added to the record, carried inline.
        participant: The vendor's participant record (or its URI).
        case: The case (or its URI) whose participant record it is.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``id_``).

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "add_product_to_participant_activity",
        _AddProductToParticipantActivity,
        at,
        lambda: {
            "object_": product,
            "target": participant,
            **with_case_context(kwargs, case),
        },
    )


def add_product_status_to_participant_activity(
    status: as_ProductStatus,
    participant: as_CaseParticipantRef,
    case: as_VulnerabilityCaseRef,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Add:
    """Build an Add(ProductStatus)[target=CaseParticipant], ``context`` the case.

    An author's status of a product the vendor's participant record holds
    (CM-37-007): the ``Add`` targets that record, carries the status in
    full, and ``context`` names the case (CLP-07-007).  The author sends it
    to the CASE_MANAGER, which admits it whole or refuses it whole.

    Args:
        status: The product status added to the record, carried inline.
        participant: The vendor's participant record (or its URI).
        case: The case (or its URI) whose participant record it is.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``, ``id_``).

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "add_product_status_to_participant_activity",
        _AddProductStatusToParticipantActivity,
        at,
        lambda: {
            "object_": status,
            "target": participant,
            **with_case_context(kwargs, case),
        },
    )


def update_product_activity(
    product: as_Product,
    case: as_VulnerabilityCaseRef,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Update:
    """Build an Update(Product) with the case as its ``context``.

    As :func:`update_vulnerability_item_activity`, for a product a vendor's
    participant record holds (CM-36-007): the participant's proposed change
    carries the product's id, its name and only the other fields it
    changes (CM-36-005), and the CASE_MANAGER's ``update_product`` ledger
    entry carries the revised product in full (CLP-07-021).  No received
    use case handles it (ADR-0140).

    Args:
        product: The ``as_Product`` the update states, inline.
        case: The case (or its URI) whose participant record holds it.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``id_``).

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "update_product_activity",
        _UpdateProductActivity,
        at,
        lambda: {"object_": product, **with_case_context(kwargs, case)},
    )


def update_case_activity(
    case: as_VulnerabilityCase,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Update:
    """Build an Update(VulnerabilityCase).

    The CASE_MANAGER's ``update_case_owner`` ledger entry naming a new Case
    Owner (CM-21-024, CLP-07-013); no received use case handles it
    (ADR-0140).  ``context`` defaults to the case's URI (CLP-07-007).

    Args:
        case: The updated ``as_VulnerabilityCase``.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``, ``id_``).

    Returns:
        An ``as_Update`` whose ``object_`` is the case.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "update_case_activity",
        _UpdateCaseActivity,
        at,
        lambda: {"object_": case, **with_case_context(kwargs, case)},
    )


def announce_vulnerability_case_activity(
    case: as_VulnerabilityCase,
    *,
    at: datetime,
    **kwargs: Any,
) -> as_Announce:
    """Build an Announce(VulnerabilityCase) — sent by the case owner.

    Sent after an ``Accept(Invite)`` is received and the invitee's
    embargo consent has been verified.  The full case object is sent
    inline so the recipient can seed their local DataLayer.

    Args:
        case: The complete ``as_VulnerabilityCase`` being announced.
        **kwargs: Optional AS2 fields forwarded to the constructor
            (e.g. ``actor``, ``to``).

    Returns:
        An ``as_Announce`` whose ``object_`` is the case.

    Raises:
        VultronActivityConstructionError: If Pydantic validation fails.
    """
    return build_activity(
        "announce_vulnerability_case_activity",
        _AnnounceVulnerabilityCaseActivity,
        at,
        lambda: {"object_": case, **kwargs},
    )
