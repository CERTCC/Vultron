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
"""The product statuses a case holds, on its vendors' records (CM-37).

A product status sits on the participant record of the vendor whose product
it is about, beside every other author's (CM-37-002).  These are its checks
and its one write: the CASE_MANAGER admits a received status whole or
refuses it whole on the checks of :func:`product_status_refusals`, which
judge where the status may sit and who may state it, never whether it is
true (CM-37-003).  The trigger asks the same checks before it sends one
(RSH-09).  :func:`attach_product_status` is the CASE_MANAGER's write once it
has committed the ``Add``, and a replica's as it copies the same entry from
the ledger (CM-23-044).
"""

from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.product_status import ProductStatus
from vultron.core.participants.recipients import may_act_on_case
from vultron.core.participants.role_predicate import has_role
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.case_content import listed_item
from vultron.core.services.case_products import (
    participant_record,
    vendor_record,
)
from vultron.enums.roles import CVDRole


def _may_state(
    dl: CasePersistence,
    case: VulnerabilityCase,
    sender_id: str,
    participant_id: str,
) -> str | None:
    """Why *sender_id* may not state a status on *participant_id*'s record.

    An active participant may state one on any vendor's record.  The
    CASE_MANAGER or the Case Owner may also state one on the record of a
    vendor that is not active, which cannot state its own (CM-37-003).
    """
    if may_act_on_case(case, dl, sender_id):
        return None
    record = participant_record(dl, case, participant_id)
    target_active = record is not None and case.is_active_participant(record)
    if not target_active and any(
        has_role(sender_id, case.id_, role, dl)
        for role in (CVDRole.CASE_MANAGER, CVDRole.CASE_OWNER)
    ):
        return None
    return (
        f"sender '{sender_id}' is not an active participant of case"
        f" '{case.id_}', nor the CASE_MANAGER or Case Owner stating the"
        " status of a vendor that is not active (CM-37-003)"
    )


def product_status_refusals(
    dl: CasePersistence,
    case: VulnerabilityCase,
    status: ProductStatus,
    participant_id: str,
    sender_id: str,
) -> list[str]:
    """Every reason the CASE_MANAGER refuses *status* on *participant_id*.

    Empty when it admits the status (CM-37-003).  Each check is named, so a
    refusal tells the sender everything wrong with it at once (RSH-09-011,
    EH-07-001): the sender's standing, the author being the sender, the
    status naming this case, the target holding VENDOR, the product being
    held on that record, the status's id being new to that record, and the
    vulnerability item being held by the case.
    None judges whether the status is true.
    """
    refusals: list[str] = []
    if (
        standing := _may_state(dl, case, sender_id, participant_id)
    ) is not None:
        refusals.append(standing)
    if status.attributed_to != sender_id:
        refusals.append(
            f"the status names '{status.attributed_to}' as its author, not"
            f" its sender '{sender_id}' (CM-37-001)"
        )
    record = vendor_record(dl, case, participant_id)
    if record is None:
        refusals.append(
            f"case '{case.id_}' holds no VENDOR participant record"
            f" '{participant_id}' (CM-37-006)"
        )
    elif not any(p.id_ == status.product for p in record.products):
        refusals.append(
            f"participant record '{participant_id}' holds no product"
            f" '{status.product}' (CM-37-006)"
        )
    if record is not None and any(
        s.id_ == status.id_ and s != status for s in record.product_statuses
    ):
        # A status is appended once, so an Add reusing a held id for other
        # content would commit an entry whose change the record never takes
        # (CLP-07-013).  The same status again, as a re-run of the act
        # meets it, changes nothing and is not refused.
        refusals.append(
            f"participant record '{participant_id}' already holds a product"
            f" status '{status.id_}'; a new status needs a new id (CM-37-002)"
        )
    refusals.extend(status_placement_refusals(dl, case, status))
    return refusals


def status_placement_refusals(
    dl: CasePersistence, case: VulnerabilityCase, status: ProductStatus
) -> list[str]:
    """Why *status* does not belong to *case*: its case, and its item.

    A status names the case it is stated in and a vulnerability item that
    case holds (CM-37-001).  Every status the CASE_MANAGER admits is asked
    this, an offered one and one an Invite carries alike.
    """
    refusals: list[str] = []
    if status.context != case.id_:
        refusals.append(
            f"the status names case '{status.context}', not '{case.id_}'"
            " (CM-37-001)"
        )
    if listed_item(dl, case, status.vulnerability_item) is None:
        refusals.append(
            f"case '{case.id_}' holds no vulnerability item"
            f" '{status.vulnerability_item}' (CM-37-001)"
        )
    return refusals


def attach_product_status(
    dl: CasePersistence,
    case: VulnerabilityCase,
    participant_id: str,
    status: ProductStatus,
) -> bool:
    """Append *status* to the record *participant_id*; ``True`` if it was new.

    Appended after every status the record holds, so it is its author's
    current one for its product and item, and no other author's status
    changes (CM-37-002).  A status the record already holds is not appended
    twice, so applying the same entry again changes nothing.  A record the
    case does not hold as a VENDOR's, or that holds no such product, is left
    alone (``False``): the CASE_MANAGER checks both before it commits, so
    only a replica whose copy of the record is behind meets them.
    """
    record = vendor_record(dl, case, participant_id)
    if (
        record is None
        or not any(p.id_ == status.product for p in record.products)
        or any(s.id_ == status.id_ for s in record.product_statuses)
    ):
        return False
    record.product_statuses = [*record.product_statuses, status]
    dl.save(record)
    return True


def holds_product_status(
    dl: CasePersistence,
    case: VulnerabilityCase,
    participant_id: str,
    status_id: str,
) -> bool:
    """Whether the record *participant_id* already holds *status_id*."""
    record = participant_record(dl, case, participant_id)
    return record is not None and any(
        s.id_ == status_id for s in record.product_statuses
    )


__all__ = [
    "attach_product_status",
    "holds_product_status",
    "product_status_refusals",
    "status_placement_refusals",
]
