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

"""A content offer as the CASE_MANAGER's ledger records it (CM-34).

Every decision on an offer reads the offer from its ledger entry, the
CASE_MANAGER's record of what arrived: the action an answer authorizes comes
from the ask, never from anything else (ASK-01-004), and whether an offer is
still open is the ledger's to say (ASK-02-004).  The entry names the offer's
sender, its kind and the id of the record it offers; the record itself, in
full, is read from the offer as it was received, through the trigger port
(``held_offered_content``), where the parse edge set aside every key the
record does not define (MV-11, DL-06-007).

A product offer adds a product to a vendor's participant record, not to a
list of the case's own (CM-36-001), so its checks are its own
(:data:`PRODUCT_OFFER_CHECKS`); the rest of the decision is shared.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_content_offer import (
    CASE_CONTENT_OFFER_KINDS,
    CaseContentOfferKind,
    OfferedContent,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.product import Product
from vultron.core.models.vulnerability_item import VulnerabilityItem
from vultron.core.models.wire_keys import wire_key
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.case_content import case_lists, listed_item
from vultron.core.services.case_products import (
    combination_holder_id,
    held_product,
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
from vultron.core.sync_helpers.recorded_entries import (
    recorded_entries_for_case,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
)
from vultron.primitives import normalise_actor_id

#: The snapshot key an answer names the offer it answers in.
_IN_REPLY_TO = wire_key("in_reply_to")


@dataclass(frozen=True, slots=True)
class RecordedContentOffer:
    """A content offer the case ledger holds, and its answer if it has one.

    Attributes:
        offer_id: The offer's activity id.
        case_id: The case the offer is about.
        offerer_id: The participant that sent it.
        kind: What kind of content it offers.
        record_id: The id of the item, reference or product the offered
            ``Add`` or ``Update`` carries.
        target_id: The id the offered ``Add`` targets, the participant
            record a product joins (CM-36-005); ``None`` for an ``Update``
            and for a target the snapshot does not name.
        answer: The CASE_MANAGER's ``Accept`` or ``Reject`` entry for it, or
            ``None`` while the offer is open.
    """

    offer_id: str
    case_id: str
    offerer_id: str
    kind: CaseContentOfferKind
    record_id: str
    answer: CaseLedgerEntry | None
    target_id: str | None = None

    @property
    def is_open(self) -> bool:
        """Whether the CASE_MANAGER has not answered the offer yet."""
        return self.answer is None


def recorded_content_offer(
    dl: CasePersistence, case_id: str, offer_id: str
) -> RecordedContentOffer:
    """The content offer *offer_id* as *case_id*'s ledger records it.

    Raises:
        VultronNotFoundError: The ledger holds no content offer *offer_id*.
        VultronValidationError: The recorded offer names no sender, or its
            ``Add`` carries no record with an id.
    """
    entries = recorded_entries_for_case(case_id=case_id, dl=dl)
    offer_entry = next(
        (
            entry
            for entry in entries
            if entry.log_object_id == offer_id
            and entry.semantic_type in CASE_CONTENT_OFFER_KINDS
        ),
        None,
    )
    if offer_entry is None:
        raise VultronNotFoundError(
            "case content offer", f"{offer_id} (in case '{case_id}')"
        )
    kind = CASE_CONTENT_OFFER_KINDS[offer_entry.semantic_type]
    snapshot = offer_entry.payload_snapshot
    answer = next(
        (
            entry
            for entry in entries
            if _answers_offer(entry, kind.answers, offer_id)
        ),
        None,
    )
    return RecordedContentOffer(
        offer_id=offer_id,
        case_id=case_id,
        offerer_id=_offerer_id(snapshot, offer_id),
        kind=kind,
        record_id=_offered_record_id(kind, snapshot, offer_id),
        answer=answer,
        target_id=_offered_target_id(snapshot),
    )


def offer_is_answered(
    dl: CasePersistence, case_id: str, offer_id: str
) -> bool:
    """Whether *case_id*'s ledger holds the CASE_MANAGER's answer to *offer_id*.

    An offer is decided once (ASK-02-002), so a run that meets an answered
    offer has nothing left to decide; one the ledger does not hold, or
    holds unanswered, is still open.
    """
    answers = frozenset(
        answer
        for kind in CASE_CONTENT_OFFER_KINDS.values()
        for answer in kind.answers
    )
    return any(
        _answers_offer(entry, answers, offer_id)
        for entry in recorded_entries_for_case(case_id=case_id, dl=dl)
    )


def _answers_offer(
    entry: CaseLedgerEntry, answers: frozenset[str], offer_id: str
) -> bool:
    """Whether *entry* is one of *answers*, replying to *offer_id*."""
    return (
        entry.semantic_type in answers
        and _as_id(entry.payload_snapshot.get(_IN_REPLY_TO)) == offer_id
    )


def has_offered_record(
    dl: CasePersistence, case_id: str, sender_id: str, record_id: str
) -> bool:
    """Whether *case_id*'s ledger holds an offer of *record_id* by *sender_id*.

    Tells a sender's repeat of its own offer of a listed record, which is
    ``SKIPPED``, from another sender's offer of it, which is declined so
    that sender is answered (CM-34-004).  Only offers of a new record
    count: an update offer names a record the case lists by design.
    """
    sender = normalise_actor_id(sender_id)
    for entry in recorded_entries_for_case(case_id=case_id, dl=dl):
        kind = CASE_CONTENT_OFFER_KINDS.get(entry.semantic_type)
        if kind is None or kind.updates:
            continue
        snapshot = entry.payload_snapshot
        offer_id = entry.log_object_id
        if (
            _offerer_id(snapshot, offer_id) == sender
            and _offered_record_id(kind, snapshot, offer_id) == record_id
        ):
            return True
    return False


def _offerer_id(snapshot: dict, offer_id: str) -> str:
    """The sender the offer in *snapshot* names, its answer's addressee.

    Raises:
        VultronValidationError: The offer names no sender.
    """
    actor_id = _as_id(snapshot.get("actor"))
    if not actor_id:
        raise VultronValidationError(
            f"content offer '{offer_id}' names no sender to answer"
        )
    return normalise_actor_id(actor_id)


def _offered_record_id(
    kind: CaseContentOfferKind, snapshot: dict, offer_id: str
) -> str:
    """The id of the record the offered act in *snapshot* carries.

    The offered ``Add`` or ``Update`` is the offer's object, and the record
    is that act's object (CM-34-001 to CM-34-003).

    Raises:
        VultronValidationError: The act carries no record with an id.
    """
    add = snapshot.get("object")
    record_id = _as_id(add.get("object")) if isinstance(add, dict) else None
    if not record_id:
        raise VultronValidationError(
            f"content offer '{offer_id}' carries no {kind.label} with an id"
        )
    return record_id


def _offered_target_id(snapshot: dict) -> str | None:
    """The id the offered act in *snapshot* targets, if it names one."""
    act = snapshot.get("object")
    return _as_id(act.get("target")) if isinstance(act, dict) else None


def require_offered_record(
    offer: RecordedContentOffer, record: object
) -> OfferedContent:
    """Check *record*, as the held offer carries it, is the one *offer* names.

    The kind and the record id come from the ledger entry (ASK-01-004); the
    record, in full, from the offer as received.  Both describe one offer,
    so a mismatch is a broken store, never a choice to make.

    Raises:
        VultronValidationError: The record is not of the offer's kind, or
            has another id.
    """
    if not isinstance(record, offer.kind.record_class):
        raise VultronValidationError(
            f"offer '{offer.offer_id}' is recorded as a {offer.kind.label}"
            f" offer, but the held offer carries a {type(record).__name__}"
        )
    if record.id_ != offer.record_id:
        raise VultronValidationError(
            f"offer '{offer.offer_id}' is recorded as offering"
            f" '{offer.record_id}', but the held offer carries '{record.id_}'"
        )
    return record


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


def holds_updated_record(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
) -> bool:
    """Whether *case* holds the record an update *offer* changes."""
    return held_updated_record(dl, case, offer) is not None


def require_held_record(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
) -> VulnerabilityItem | Product:
    """The record update *offer* changes, as *case* holds it.

    An update needs a record to change: one the case does not hold would
    be created by a path meant only for changes (CM-34-008, CM-36-006).

    Raises:
        VultronInvalidStateTransitionError: The case does not hold it.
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


@dataclass(frozen=True, slots=True)
class ProductOfferCheck:
    """One reason the CASE_MANAGER declines a product offer (CM-36-006).

    Attributes:
        name: The check, for the tree's node names.
        reason: The ``Reject``'s reason when the check refuses the offer.
        refuses: Whether the check refuses the offer of the product, as
            the case holds what it names.
    """

    name: str
    reason: str
    refuses: Callable[
        [CasePersistence, VulnerabilityCase, RecordedContentOffer, Product],
        bool,
    ]


def _target_is_not_a_vendor(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    product: Product,
) -> bool:
    return (
        offer.target_id is None
        or vendor_record(dl, case, offer.target_id) is None
    )


def _product_is_held(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    product: Product,
) -> bool:
    return held_product(dl, case, offer.record_id) is not None


def _names_an_unheld_part(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    product: Product,
) -> bool:
    return bool(unheld_parts(dl, case, product))


def _not_on_the_beginning_vendor(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    product: Product,
) -> bool:
    if not product.is_combined:
        return False
    return combination_holder_id(dl, case, product) != offer.target_id


def _product_is_not_held(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    product: Product,
) -> bool:
    return held_product(dl, case, offer.record_id) is None


def _update_changes_nothing(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    product: Product,
) -> bool:
    held = held_product(dl, case, offer.record_id)
    return held is not None and not product_update_changes(held, product)


def _revision_names_an_unheld_part(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    product: Product,
) -> bool:
    held = held_product(dl, case, offer.record_id)
    if held is None or not product_update_changes(held, product):
        return False
    return bool(unheld_parts(dl, case, revised_product(held, product)))


#: The checks a product offer meets, in order, by its kind's action: the
#: first that refuses declines the offer (CM-36-006).  Every admission
#: asks them too (:func:`require_admissible`).
PRODUCT_OFFER_CHECKS: dict[str, tuple[ProductOfferCheck, ...]] = {
    "add": (
        ProductOfferCheck(
            name="TargetIsNotAVendor",
            reason=(
                "the participant this product is offered for does not hold"
                " the VENDOR role in the case (CM-36-002)"
            ),
            refuses=_target_is_not_a_vendor,
        ),
        ProductOfferCheck(
            name="AlreadyHeld",
            reason="the case already holds this product (CM-34-004)",
            refuses=_product_is_held,
        ),
        ProductOfferCheck(
            name="NamesAnUnheldPart",
            reason=(
                "this combined product names a product the case does not"
                " hold (CM-36-006)"
            ),
            refuses=_names_an_unheld_part,
        ),
        ProductOfferCheck(
            name="NotOnTheBeginningVendor",
            reason=(
                "a combined product belongs on the record of its beginning"
                " product's vendor (CM-36-004)"
            ),
            refuses=_not_on_the_beginning_vendor,
        ),
    ),
    "update": (
        ProductOfferCheck(
            name="NotHeld",
            reason="the case does not hold this product (CM-36-006)",
            refuses=_product_is_not_held,
        ),
        ProductOfferCheck(
            name="ChangesNothing",
            reason=(
                "the product already holds every value this update"
                " supplies (CM-36-007)"
            ),
            refuses=_update_changes_nothing,
        ),
        ProductOfferCheck(
            name="NamesAnUnheldPart",
            reason=(
                "the updated combined product would name a product the case"
                " does not hold (CM-36-006)"
            ),
            refuses=_revision_names_an_unheld_part,
        ),
    ),
}


def product_offer_refusal(
    dl: CasePersistence,
    case: VulnerabilityCase,
    offer: RecordedContentOffer,
    product: Product,
) -> ProductOfferCheck | None:
    """The first of *offer*'s product checks that refuses it, if any."""
    return next(
        (
            check
            for check in PRODUCT_OFFER_CHECKS[offer.kind.action]
            if check.refuses(dl, case, offer, product)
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

    An offer of a new record is admissible when the record is new to
    *case*.  A record the case already lists gains the case nothing, and an
    answer would claim a change it did not make.  The offer proposes a new
    record under an id its sender chose, so an id that already names an
    object this store holds is not new either: admitting it would list that
    object while the ledger records the offered one.

    An update is admissible when the case holds the item (CM-34-008) and
    the update changes it (CM-34-007, CM-34-011): one the item already
    reflects would commit an entry that changes nothing.

    A product offer is admissible when none of its checks refuses it
    (:data:`PRODUCT_OFFER_CHECKS`, CM-36-006); a new product's id must also
    name no object this store holds.

    Every admission asks this, the trigger's and an automatic one alike
    (CM-34-005, CM-34-010).

    Raises:
        VultronValidationError: *record* is not the record *offer* names.
        VultronInvalidStateTransitionError: The offer is not admissible.
    """
    require_offered_record(offer, record)
    if isinstance(record, Product):
        refusal = product_offer_refusal(dl, case, offer, record)
        if refusal is not None:
            raise VultronInvalidStateTransitionError(
                f"offer '{offer.offer_id}' of product '{offer.record_id}' is"
                f" not admissible: {refusal.reason}"
            )
        if offer.kind.updates:
            return
    elif offer.kind.updates:
        held = require_held_record(dl, case, offer)
        if not update_changes(held, record):
            raise VultronInvalidStateTransitionError(
                f"vulnerability item '{offer.record_id}' already holds every"
                f" value update offer '{offer.offer_id}' supplies"
            )
        return
    elif case_lists(case, offer.kind.list_field, offer.record_id):
        raise VultronInvalidStateTransitionError(
            f"case '{offer.case_id}' already lists {offer.kind.label}"
            f" '{offer.record_id}' that offer '{offer.offer_id}' proposes"
        )
    if dl.read(offer.record_id) is not None:
        raise VultronInvalidStateTransitionError(
            f"offer '{offer.offer_id}' proposes {offer.kind.label}"
            f" '{offer.record_id}', an id that already names an object"
            " this CASE_MANAGER holds"
        )


__all__ = [
    "PRODUCT_OFFER_CHECKS",
    "ProductOfferCheck",
    "RecordedContentOffer",
    "has_offered_record",
    "held_updated_record",
    "holds_updated_record",
    "product_offer_refusal",
    "require_held_record",
    "revised_record",
    "update_changes",
    "offer_is_answered",
    "recorded_content_offer",
    "require_admissible",
    "require_offered_record",
]
