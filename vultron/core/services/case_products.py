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
"""The products a case holds, on its vendors' participant records (CM-36).

A product sits on the participant record of its vendor (CM-36-001), so the
case holds a product exactly when one of its participant records does.
These are the one read and the one write of a held product: the
CASE_MANAGER's, once it has committed the ``Add`` or ``Update`` of an
admitted offer (CM-34-005), and a replica's, as it copies the same entry
from the ledger (CM-23-044).
"""

from collections.abc import Iterable, Iterator

from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.product import Product
from vultron.core.participants._lookup import iter_case_participants
from vultron.core.ports.case_persistence import CasePersistence
from vultron.enums.roles import CVDRole


def participant_record(
    dl: CasePersistence, case: VulnerabilityCase, participant_id: str
) -> CaseParticipant | None:
    """The participant record of *case* whose id is *participant_id*."""
    return next(
        (
            record
            for record in iter_case_participants(case, dl)
            if record.id_ == participant_id
        ),
        None,
    )


def vendor_record(
    dl: CasePersistence, case: VulnerabilityCase, participant_id: str
) -> CaseParticipant | None:
    """The record *participant_id* names, when it holds the VENDOR role.

    ``None`` for a record the case does not hold and for one whose
    participant is not a vendor: neither may hold a product (CM-36-002).
    """
    record = participant_record(dl, case, participant_id)
    if record is None or CVDRole.VENDOR not in record.case_roles:
        return None
    return record


def _held(
    dl: CasePersistence, case: VulnerabilityCase
) -> Iterator[tuple[CaseParticipant, Product]]:
    """Each product *case* holds, with the record that holds it."""
    for record in iter_case_participants(case, dl):
        for product in record.products:
            yield record, product


def product_holder(
    dl: CasePersistence, case: VulnerabilityCase, product_id: str
) -> CaseParticipant | None:
    """The participant record of *case* that holds *product_id*, if any."""
    return next(
        (record for record, p in _held(dl, case) if p.id_ == product_id),
        None,
    )


def held_product(
    dl: CasePersistence, case: VulnerabilityCase, product_id: str
) -> Product | None:
    """The product *case* holds under *product_id*, or ``None``."""
    return next(
        (p for _record, p in _held(dl, case) if p.id_ == product_id), None
    )


def unheld_parts(
    dl: CasePersistence, case: VulnerabilityCase, product: Product
) -> list[str]:
    """The ids of the parts of *product* that *case* holds no product for.

    Empty for a product that is not combined (CM-36-004).
    """
    held = {p.id_ for _record, p in _held(dl, case)}
    return [part for part in product.part_ids() if part not in held]


def combination_holder_id(
    dl: CasePersistence, case: VulnerabilityCase, product: Product
) -> str | None:
    """The id of the record a combined *product* belongs on (CM-36-004).

    A combined product is held on the record of its beginning product's
    vendor; ``None`` when *product* is not combined or the case holds no
    beginning product.
    """
    if product.beginning_product_reference is None:
        return None
    holder = product_holder(dl, case, product.beginning_product_reference)
    return None if holder is None else holder.id_


def combines_itself(
    dl: CasePersistence,
    case: VulnerabilityCase,
    product: Product,
    also: Iterable[Product] = (),
) -> bool:
    """Whether *product*'s parts lead back to *product* (CM-36-004).

    A combined product names other products, so following its parts, and
    the parts of each held combined product among them, never reaches it
    again.  *product* stands in for the held copy of its own id, so a
    revision is judged as it would be held.  *also* are products about to
    be held with it, such as those one record is seated with, judged as if
    held already.
    """
    held = {p.id_: p for _record, p in _held(dl, case)}
    held.update({p.id_: p for p in also})
    held[product.id_] = product
    seen: set[str] = set()
    pending = product.part_ids()
    while pending:
        part = pending.pop()
        if part == product.id_:
            return True
        if part in seen or part not in held:
            continue
        seen.add(part)
        pending.extend(held[part].part_ids())
    return False


def attach_product(
    dl: CasePersistence,
    case: VulnerabilityCase,
    participant_id: str,
    product: Product,
) -> bool:
    """List *product* on the record *participant_id*; ``True`` if it was new.

    A product the record already holds is not listed twice, so applying the
    same entry again changes nothing.  A record the case does not hold, or
    that is not a VENDOR's (CM-36-002), is left alone (``False``): the
    CASE_MANAGER checks both before it commits, so only a replica whose copy
    of the record is behind meets them.
    """
    record = vendor_record(dl, case, participant_id)
    if record is None or any(p.id_ == product.id_ for p in record.products):
        return False
    record.products = [*record.products, product]
    dl.save(record)
    return True


def replace_held_product(
    dl: CasePersistence, case: VulnerabilityCase, product: Product
) -> bool:
    """Replace the held product with *product*'s id; ``True`` if it did."""
    record = product_holder(dl, case, product.id_)
    if record is None:
        return False
    record.products = [
        product if held.id_ == product.id_ else held
        for held in record.products
    ]
    dl.save(record)
    return True


__all__ = [
    "attach_product",
    "combination_holder_id",
    "combines_itself",
    "held_product",
    "participant_record",
    "product_holder",
    "replace_held_product",
    "unheld_parts",
    "vendor_record",
]
