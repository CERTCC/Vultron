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

"""Builders for the content-offer semantics (CM-34).

A participant's offer of a vulnerability item, a case reference or an item
update, received by the CASE_MANAGER, which records it and holds it; and the
CASE_MANAGER's answers to it, received by the offerer, which records them and
nothing else.
"""

from typing import Any

from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    ITEM_UPDATE,
    KINDS,
    OFFERER_ID,
    OfferKind,
    offer_of,
    seed_held_item,
    store,
)
from test.support.objects import authored_at, make
from test.support.products import (
    VENDOR_ID,
    VENDOR_RECORD,
    hold_product,
    product,
    product_store,
)
from test.support.received import received_event
from vultron.core.models.events.base import MessageSemantics
from vultron.core.models.product_status import ProductStatus
from vultron.wire.as2.factories import (
    accept_case_content_offer_activity,
    add_product_status_to_participant_activity,
    offer_product_to_participant_activity,
    offer_product_update_activity,
    reject_case_content_offer_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer

from . import Scenario, applied, refused
from .actor import _receipt_recorded

_ITEM, _REFERENCE = KINDS


def _offer_received(kind: OfferKind) -> Scenario:
    """The CASE_MANAGER receives a fresh offer: committed and held."""
    dl = store(CASE_MANAGER_ID)
    if kind is ITEM_UPDATE:
        seed_held_item(dl)
    return Scenario(
        dl=dl,
        event=received_event(
            offer_of(kind), receiving_actor_id=CASE_MANAGER_ID, at=dl
        ),
    )


def _answer_received(kind: OfferKind, *, accept: bool) -> Scenario:
    """The offerer receives the CASE_MANAGER's answer to its offer."""
    dl = store(OFFERER_ID)
    extra: dict[str, Any] = {} if accept else {"summary": "Declined."}
    build = (
        accept_case_content_offer_activity
        if accept
        else reject_case_content_offer_activity
    )
    answer = build(
        offer_of(kind),
        context=CASE_ID,
        actor=CASE_MANAGER_ID,
        to=[OFFERER_ID],
        at=authored_at(),
        **extra,
    )
    event = received_event(answer, receiving_actor_id=OFFERER_ID, at=dl)
    return Scenario(
        dl=dl,
        event=event,
        reached=lambda held: _receipt_recorded(held, event.activity_id),
    )


@applied(MessageSemantics.OFFER_VULNERABILITY_ITEM_TO_CASE)
def offer_vulnerability_item_to_case() -> Scenario:
    return _offer_received(_ITEM)


@applied(MessageSemantics.OFFER_CASE_REFERENCE_TO_CASE)
def offer_case_reference_to_case() -> Scenario:
    return _offer_received(_REFERENCE)


@applied(MessageSemantics.ACCEPT_VULNERABILITY_ITEM_OFFER)
def accept_vulnerability_item_offer() -> Scenario:
    return _answer_received(_ITEM, accept=True)


@applied(MessageSemantics.REJECT_VULNERABILITY_ITEM_OFFER)
def reject_vulnerability_item_offer() -> Scenario:
    return _answer_received(_ITEM, accept=False)


@applied(MessageSemantics.ACCEPT_CASE_REFERENCE_OFFER)
def accept_case_reference_offer() -> Scenario:
    return _answer_received(_REFERENCE, accept=True)


@applied(MessageSemantics.REJECT_CASE_REFERENCE_OFFER)
def reject_case_reference_offer() -> Scenario:
    return _answer_received(_REFERENCE, accept=False)


@applied(MessageSemantics.OFFER_VULNERABILITY_ITEM_UPDATE)
def offer_vulnerability_item_update() -> Scenario:
    return _offer_received(ITEM_UPDATE)


@applied(MessageSemantics.ACCEPT_VULNERABILITY_ITEM_UPDATE_OFFER)
def accept_vulnerability_item_update_offer() -> Scenario:
    return _answer_received(ITEM_UPDATE, accept=True)


@applied(MessageSemantics.REJECT_VULNERABILITY_ITEM_UPDATE_OFFER)
def reject_vulnerability_item_update_offer() -> Scenario:
    return _answer_received(ITEM_UPDATE, accept=False)


def _product_offer(update: bool) -> as_Offer:
    """A finder's offer of a new product, or of a change to the held one."""
    if update:
        return offer_product_update_activity(
            product(name="Widget 2.1.0"),
            CASE_ID,
            actor=OFFERER_ID,
            to=[CASE_MANAGER_ID],
            id_=f"{CASE_ID}/offers/product-update",
            at=authored_at(),
        )
    return offer_product_to_participant_activity(
        product(),
        VENDOR_RECORD,
        CASE_ID,
        actor=OFFERER_ID,
        to=[CASE_MANAGER_ID],
        id_=f"{CASE_ID}/offers/product",
        at=authored_at(),
    )


def _product_offer_received(update: bool) -> Scenario:
    """The CASE_MANAGER receives a fresh product offer: committed and held."""
    dl = product_store()
    if update:
        hold_product(dl, VENDOR_RECORD, product())
    return Scenario(
        dl=dl,
        event=received_event(
            _product_offer(update), receiving_actor_id=CASE_MANAGER_ID, at=dl
        ),
    )


def _product_answer_received(update: bool, *, accept: bool) -> Scenario:
    """The offerer receives the CASE_MANAGER's answer to its product offer."""
    dl = product_store(OFFERER_ID)
    extra: dict[str, Any] = {} if accept else {"summary": "Declined."}
    build = (
        accept_case_content_offer_activity
        if accept
        else reject_case_content_offer_activity
    )
    answer = build(
        _product_offer(update),
        context=CASE_ID,
        actor=CASE_MANAGER_ID,
        to=[OFFERER_ID],
        at=authored_at(),
        **extra,
    )
    event = received_event(answer, receiving_actor_id=OFFERER_ID, at=dl)
    return Scenario(
        dl=dl,
        event=event,
        reached=lambda held: _receipt_recorded(held, event.activity_id),
    )


@applied(MessageSemantics.OFFER_PRODUCT_TO_PARTICIPANT)
def offer_product_to_participant() -> Scenario:
    return _product_offer_received(update=False)


@applied(MessageSemantics.OFFER_PRODUCT_UPDATE)
def offer_product_update() -> Scenario:
    return _product_offer_received(update=True)


@applied(MessageSemantics.ACCEPT_PRODUCT_OFFER)
def accept_product_offer() -> Scenario:
    return _product_answer_received(update=False, accept=True)


@applied(MessageSemantics.REJECT_PRODUCT_OFFER)
def reject_product_offer() -> Scenario:
    return _product_answer_received(update=False, accept=False)


@applied(MessageSemantics.ACCEPT_PRODUCT_UPDATE_OFFER)
def accept_product_update_offer() -> Scenario:
    return _product_answer_received(update=True, accept=True)


@applied(MessageSemantics.REJECT_PRODUCT_UPDATE_OFFER)
def reject_product_update_offer() -> Scenario:
    return _product_answer_received(update=True, accept=False)


def _product_status_received(product_id: str) -> Scenario:
    """The CASE_MANAGER receives a vendor's status of *product_id*."""
    dl = product_store()
    hold_product(dl, VENDOR_RECORD, product())
    item = seed_held_item(dl)
    status = make(
        ProductStatus,
        attributed_to=VENDOR_ID,
        context=CASE_ID,
        product=product_id,
        vulnerability_item=item.id_,
        product_status=["known_affected"],
    )
    activity = add_product_status_to_participant_activity(
        status,
        VENDOR_RECORD,
        CASE_ID,
        actor=VENDOR_ID,
        to=[CASE_MANAGER_ID],
        id_=f"{CASE_ID}/statuses/product",
        at=authored_at(),
    )
    return Scenario(
        dl=dl,
        event=received_event(
            activity, receiving_actor_id=CASE_MANAGER_ID, at=dl
        ),
    )


@applied(MessageSemantics.ADD_PRODUCT_STATUS_TO_PARTICIPANT)
def add_product_status_to_participant() -> Scenario:
    """An admissible status: committed and appended (CM-37-003)."""
    return _product_status_received(product().id_)


@refused(MessageSemantics.ADD_PRODUCT_STATUS_TO_PARTICIPANT)
def add_product_status_of_an_unheld_product() -> Scenario:
    """A status of a product the record does not hold: refused with a notice."""
    return _product_status_received("https://vendor.example/products/unheld")
