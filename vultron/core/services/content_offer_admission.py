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
"""Whether the CASE_MANAGER may admit a recorded content offer (CM-34, CM-36).

Each kind of offer meets its own checks, in order (:data:`OFFER_CHECKS`):
the first that refuses the offer declines it, with that check's reason as
the ``Reject``'s (CM-34-004).  The received tree declines on them before it
holds or admits an offer, and every admission asks them again
(:func:`require_admissible`), the trigger's and an automatic one alike
(CM-34-005, CM-34-010).  One table serves every kind, so a new kind is new
rows, not a new tree (CS-22-001).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import (
    CASE_REFERENCE_OFFER,
    PRODUCT_OFFER,
    PRODUCT_UPDATE_OFFER,
    VULNERABILITY_ITEM_OFFER,
    VULNERABILITY_ITEM_UPDATE_OFFER,
    CaseContentOfferKind,
    OfferedContent,
)
from vultron.core.models.product import Product, holds_reported_range
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.case_content import case_lists, listed_item
from vultron.core.services.case_content_offer import (
    RecordedContentOffer,
    require_offered_record,
)
from vultron.core.services.case_products import (
    combination_holder_id,
    combines_itself,
    held_product,
    product_holder,
    unheld_parts,
    vendor_record,
)
from vultron.core.services.product_update import (
    product_update_changes,
    revised_product,
)
from vultron.core.services.vulnerability_item_update import (
    item_update_changes,
    revised_item,
)
from vultron.errors import VultronInvalidStateTransitionError


def held_updated_record(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
) -> VulnerabilityItem | Product | None:
    """The record an update *offer* changes, as *case* holds it, or ``None``.

    An item the case lists, inline or by the id of an item the store holds
    (CM-34-008, :func:`listed_item`), or a product one of its participant
    records holds (CM-36-006).
    """
    if offer.kind.record_class is Product:
        return held_product(dl, case, offer.record_id)
    return listed_item(dl, case, offer.record_id)


def require_held_record(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
) -> VulnerabilityItem | Product:
    """The record update *offer* changes, as *case* holds it.

    Raises:
        VultronInvalidStateTransitionError: The case does not hold it
            (CM-34-008, CM-36-006).
    """
    held = held_updated_record(dl, case, offer)
    if held is None:
        raise VultronInvalidStateTransitionError(
            f"case '{offer.case_id}' holds no {offer.kind.record_class.__name__}"
            f" '{offer.record_id}' for update offer '{offer.offer_id}' to"
            " change (CM-34-008, CM-36-006)"
        )
    return held


def update_changes(
    held: VulnerabilityItem | Product, update: OfferedContent
) -> dict[str, Any]:
    """The values admitting *update* would give *held*, by field name."""
    if isinstance(held, Product):
        return product_update_changes(held, cast(Product, update))
    return item_update_changes(held, cast(VulnerabilityItem, update))


def revised_record(
    held: VulnerabilityItem | Product, update: OfferedContent
) -> VulnerabilityItem | Product:
    """*held* with *update* admitted (CM-34-007, CM-34-011, CM-36-007)."""
    if isinstance(held, Product):
        return revised_product(held, cast(Product, update))
    return revised_item(held, cast(VulnerabilityItem, update))


#: Whether a check refuses the offer of a record, as the case holds what
#: the offer names.
type OfferRefusal = Callable[
    [CasePersistence, VulnerabilityCase, RecordedContentOffer, OfferedContent],
    bool,
]


@dataclass(frozen=True, slots=True)
class OfferCheck:
    """One reason the CASE_MANAGER declines a content offer.

    Attributes:
        name: The check, for the tree's node names.
        reason: The ``Reject``'s reason when the check refuses the offer.
        refuses: Whether the check refuses the offer.
    """

    name: str
    reason: str
    refuses: OfferRefusal


def _already_listed(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> bool:
    return case_lists(case, offer.kind.list_field, offer.record_id)


def _not_held(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> bool:
    return held_updated_record(dl, case, offer) is None


def _changes_nothing(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> bool:
    held = held_updated_record(dl, case, offer)
    return held is not None and not update_changes(held, record)


def _target_is_not_a_vendor(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> bool:
    return (
        offer.target_id is None
        or vendor_record(dl, case, offer.target_id) is None
    )


def _product_is_held(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> bool:
    return held_product(dl, case, offer.record_id) is not None


def _states_a_reported_range(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> bool:
    return holds_reported_range(cast(Product, record).branches)


#: A product offer states its path in CSAF branches; a range marked as
#: read from a reporter's document is the CSAF reader's (CM-36-009).
_REPORTED_RANGE_CHECK = OfferCheck(
    name="StatesAReportedRange",
    reason=(
        "an offered product's branch path holds CSAF branches only; a"
        " version range marked as read from a report is not a vendor's"
        " statement (CM-36-009)"
    ),
    refuses=_states_a_reported_range,
)


def _revision(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> Product | None:
    """The held product with *record* admitted, or ``None`` if it is invalid.

    ``None`` too when the case does not hold the product; the checks before
    the revision's decline that offer first.
    """
    held = held_product(dl, case, offer.record_id)
    if held is None:
        return None
    try:
        return revised_product(held, cast(Product, record))
    except ValueError:
        return None


def _revision_is_invalid(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> bool:
    return (
        held_product(dl, case, offer.record_id) is not None
        and _revision(dl, case, offer, record) is None
    )


#: Whether a combined product, held on a record, breaks a rule of its path:
#: the case, the product and the id of the record that holds it or would.
type CombinationRefusal = Callable[
    [CasePersistence, VulnerabilityCase, Product, str | None], bool
]


def _names_an_unheld_part(
    dl: CasePersistence,
    case: VulnerabilityCase,
    product: Product,
    holder_id: str | None,
) -> bool:
    return bool(unheld_parts(dl, case, product))


def _off_its_beginning_vendor(
    dl: CasePersistence,
    case: VulnerabilityCase,
    product: Product,
    holder_id: str | None,
) -> bool:
    return (
        product.is_combined
        and combination_holder_id(dl, case, product) != holder_id
    )


def _combines_itself(
    dl: CasePersistence,
    case: VulnerabilityCase,
    product: Product,
    holder_id: str | None,
) -> bool:
    return combines_itself(dl, case, product)


#: The rules of a combined product's path, in order: a name for the tree's
#: node, the ``Reject``'s reason, and the test (CM-36-004, CM-36-006).
_COMBINATION_CHECKS: tuple[tuple[str, str, CombinationRefusal], ...] = (
    (
        "NamesAnUnheldPart",
        "this combined product names a product the case does not hold"
        " (CM-36-006)",
        _names_an_unheld_part,
    ),
    (
        "OffItsBeginningVendor",
        "a combined product belongs on the record of its beginning"
        " product's vendor (CM-36-004)",
        _off_its_beginning_vendor,
    ),
    (
        "CombinesItself",
        "a combined product names other products, never itself, directly or"
        " through the products it names (CM-36-004)",
        _combines_itself,
    ),
)


def combination_refusal(
    dl: CasePersistence,
    case: VulnerabilityCase,
    product: Product,
    holder_id: str | None,
) -> str | None:
    """Why the CASE_MANAGER would decline *product* on *holder_id*, if it would.

    The reason of the first rule of a combined product's path that *product*,
    held on the record *holder_id*, breaks (CM-36-004, CM-36-006); ``None``
    when it breaks none, as a product that is not combined never does.  The
    admission checks and a trigger's early refusal (RSH-09) both ask it.
    """
    return next(
        (
            reason
            for _name, reason, refuses in _COMBINATION_CHECKS
            if refuses(dl, case, product, holder_id)
        ),
        None,
    )


def _offered_combination(refuses: CombinationRefusal) -> OfferRefusal:
    """*refuses*, asked of an offered new product on the record it targets."""

    def check(
        dl: CasePersistence,
        case: VulnerabilityCase,
        offer: RecordedContentOffer,
        record: OfferedContent,
    ) -> bool:
        return refuses(dl, case, cast(Product, record), offer.target_id)

    return check


def _revised_combination(refuses: CombinationRefusal) -> OfferRefusal:
    """*refuses*, asked of a held product as an offered update revises it.

    Refuses nothing when the revision is invalid or the product is not
    held: the update's earlier checks decline those offers.
    """

    def check(
        dl: CasePersistence,
        case: VulnerabilityCase,
        offer: RecordedContentOffer,
        record: OfferedContent,
    ) -> bool:
        revised = _revision(dl, case, offer, record)
        holder = product_holder(dl, case, offer.record_id)
        if revised is None or holder is None:
            return False
        return refuses(dl, case, revised, holder.id_)

    return check


def _combination_checks(
    side: Callable[[CombinationRefusal], OfferRefusal],
) -> tuple[OfferCheck, ...]:
    return tuple(
        OfferCheck(name=name, reason=reason, refuses=side(refuses))
        for name, reason, refuses in _COMBINATION_CHECKS
    )


def _already_listed_check(kind: CaseContentOfferKind) -> OfferCheck:
    return OfferCheck(
        name="AlreadyListed",
        reason=f"the case already lists this {kind.label} (CM-34-004)",
        refuses=_already_listed,
    )


#: Each kind's checks, in order, keyed by its offer's semantic type: the
#: first that refuses an offer declines it (CM-34-004).
OFFER_CHECKS: dict[str, tuple[OfferCheck, ...]] = {
    VULNERABILITY_ITEM_OFFER.offer.value: (
        _already_listed_check(VULNERABILITY_ITEM_OFFER),
    ),
    CASE_REFERENCE_OFFER.offer.value: (
        _already_listed_check(CASE_REFERENCE_OFFER),
    ),
    VULNERABILITY_ITEM_UPDATE_OFFER.offer.value: (
        OfferCheck(
            name="NotHeld",
            reason=(
                "the case does not hold this vulnerability item (CM-34-008)"
            ),
            refuses=_not_held,
        ),
        OfferCheck(
            name="ChangesNothing",
            reason=(
                "the vulnerability item already holds every value this"
                " update supplies (CM-34-007)"
            ),
            refuses=_changes_nothing,
        ),
    ),
    PRODUCT_OFFER.offer.value: (
        OfferCheck(
            name="TargetIsNotAVendor",
            reason=(
                "the participant this product is offered for does not hold"
                " the VENDOR role in the case (CM-36-002)"
            ),
            refuses=_target_is_not_a_vendor,
        ),
        OfferCheck(
            name="AlreadyHeld",
            reason="the case already holds this product (CM-34-004)",
            refuses=_product_is_held,
        ),
        _REPORTED_RANGE_CHECK,
        *_combination_checks(_offered_combination),
    ),
    PRODUCT_UPDATE_OFFER.offer.value: (
        OfferCheck(
            name="NotHeld",
            reason="the case does not hold this product (CM-36-006)",
            refuses=_not_held,
        ),
        _REPORTED_RANGE_CHECK,
        OfferCheck(
            name="ChangesNothing",
            reason=(
                "the product already holds every value this update"
                " supplies (CM-36-007)"
            ),
            refuses=_changes_nothing,
        ),
        OfferCheck(
            name="RevisionIsInvalid",
            reason=(
                "the updated product would not be a valid CSAF full product"
                " name (CM-36-003, CM-36-004)"
            ),
            refuses=_revision_is_invalid,
        ),
        *_combination_checks(_revised_combination),
    ),
}


def offer_refusal(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> OfferCheck | None:
    """The first of *offer*'s checks that refuses it, if any."""
    return next(
        (
            check
            for check in OFFER_CHECKS[offer.kind.offer.value]
            if check.refuses(dl, case, offer, record)
        ),
        None,
    )


def require_admissible(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    record: OfferedContent,
) -> None:
    """Refuse to admit *offer*, which offers *record*, unless it is admissible.

    An offer is admissible when none of its kind's checks refuses it
    (:data:`OFFER_CHECKS`).  An offer of a new record proposes it under an
    id its sender chose, so an id that already names an object this store
    holds is not new either: admitting it would list that object while the
    ledger records the offered one.

    Raises:
        VultronValidationError: *record* is not the record *offer* names.
        VultronInvalidStateTransitionError: The offer is not admissible.
    """
    require_offered_record(offer, record)
    refusal = offer_refusal(dl, case, offer, record)
    if refusal is not None:
        raise VultronInvalidStateTransitionError(
            f"offer '{offer.offer_id}' of {offer.kind.label}"
            f" '{offer.record_id}' in case '{offer.case_id}' is not"
            f" admissible: {refusal.reason}"
        )
    if not offer.kind.updates and dl.read(offer.record_id) is not None:
        raise VultronInvalidStateTransitionError(
            f"offer '{offer.offer_id}' proposes {offer.kind.label}"
            f" '{offer.record_id}', an id that already names an object"
            " this CASE_MANAGER holds"
        )


__all__ = [
    "OFFER_CHECKS",
    "CombinationRefusal",
    "OfferCheck",
    "OfferRefusal",
    "combination_refusal",
    "held_updated_record",
    "offer_refusal",
    "require_admissible",
    "require_held_record",
    "revised_record",
    "update_changes",
]
