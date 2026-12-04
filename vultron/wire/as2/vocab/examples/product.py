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

"""Examples of a participant's product offers and their answers (CM-36).

A product is a CSAF full product name held on its vendor's participant
record (CM-36-001, CM-36-003).  A participant offers a new one, or a change
to a held one, and the CASE_MANAGER answers as it does an item offer
(CM-36-005).  Also the CASE_MANAGER's own ``Add(Product)`` and
``Update(Product)`` entries, which an admitted offer commits (CM-34-005).
"""

from vultron.core.models.csaf import (
    BranchesTItem,
    ProductIdentificationHelper,
)
from vultron.wire.as2.factories import (
    accept_case_content_offer_activity,
    add_product_to_participant_activity,
    offer_product_to_participant_activity,
    offer_product_update_activity,
    reject_case_content_offer_activity,
    update_product_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Add,
    as_Offer,
    as_Reject,
    as_Update,
)
from vultron.wire.as2.vocab.examples._base import (
    EXAMPLE_TIMESTAMP,
    _example_stamp,
    case,
    case_actor,
    vendor,
)
from vultron.wire.as2.vocab.examples.participant import vendor_participant
from vultron.wire.as2.vocab.objects.product import as_Product

#: The package URL the example update adds to the vendor's product.
_ADDED_PURL = "pkg:generic/example/widget@2.4.1?arch=arm64"


def _helper(*purls: str) -> ProductIdentificationHelper:
    """CSAF identification helpers naming the widget by CPE and *purls*."""
    return ProductIdentificationHelper.model_validate(
        {
            "cpe": "cpe:2.3:a:example:widget:2.4.1:*:*:*:*:*:*:*",
            "purls": list(purls),
        }
    )


def product() -> as_Product:
    """The vendor's product the case's vulnerability affects (CM-36-003).

    A CSAF full product name: its ``name``, its branch path below the
    vendor, and its identification helpers.  The vendor's participant
    record holds it.
    """
    record_id = vendor_participant().id_
    return as_Product(
        id_=f"{record_id}/products/1",
        name="Example Widget 2.4.1",
        branches=[
            BranchesTItem.model_validate(
                {"category": "product_name", "name": "Example Widget"}
            ),
            BranchesTItem.model_validate(
                {"category": "product_version", "name": "2.4.1"}
            ),
        ],
        product_identification_helper=_helper(
            "pkg:generic/example/widget@2.4.1"
        ),
        context=case().id_,
        attributed_to=vendor().id_,
        **_example_stamp(),
    )


def offer_product_to_participant() -> as_Offer:
    """A participant offers the CASE_MANAGER a new product (CM-36-005).

    The vendor proposes the product the case's vulnerability affects: the
    Offer carries the ``Add`` of the product, in full, with the vendor's
    participant record as the ``Add``'s target and the case as the Offer's
    target, and goes to the CASE_MANAGER alone (PCR-08-001).
    """
    _product = product()
    _case = case()
    return offer_product_to_participant_activity(
        _product,
        vendor_participant().id_,
        target=_case.id_,
        add_id=f"{_product.id_}/offered-add",
        id_=f"{_product.id_}/offer",
        actor=vendor().id_,
        to=[case_actor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def accept_product_offer() -> as_Accept:
    """The CASE_MANAGER admits a participant's product offer (CM-34-004)."""
    offer = offer_product_to_participant()
    return accept_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/accept",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def reject_product_offer() -> as_Reject:
    """The CASE_MANAGER declines a participant's product offer (CM-34-004)."""
    offer = offer_product_to_participant()
    return reject_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/reject",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        summary="The vulnerability does not affect this product.",
        at=EXAMPLE_TIMESTAMP,
    )


def add_product_to_participant() -> as_Add:
    """The CASE_MANAGER's ``Add(Product)`` of an admitted product (CM-36-001).

    The product in full, with the vendor's participant record as the
    ``Add``'s target and the case as its ``context``.  The CASE_MANAGER
    commits it as its own ``add_product_to_participant`` entry after the
    offer's entry and its ``Accept`` (CM-34-005).  It is addressed to
    nobody: each participant takes the product from the ledger.
    """
    _product = product()
    _case = case()
    return add_product_to_participant_activity(
        _product,
        vendor_participant().id_,
        _case.id_,
        id_=f"{_product.id_}/add",
        actor=case_actor().id_,
        at=EXAMPLE_TIMESTAMP,
    )


def offer_product_update() -> as_Offer:
    """A participant offers the CASE_MANAGER a change to a product (CM-36-005).

    The vendor now ships the product for a second architecture, so it
    proposes that package URL as a new identification helper entry.  The
    ``Update`` carries the product's id, its name (CSAF requires one) and
    that one helper; the case is the Offer's target, and the Offer goes to
    the CASE_MANAGER alone (PCR-08-001).
    """
    held = product()
    update = as_Product(
        id_=held.id_,
        name=held.name,
        product_identification_helper=ProductIdentificationHelper.model_validate(
            {"purls": [_ADDED_PURL]}
        ),
        published=held.published,
        updated=EXAMPLE_TIMESTAMP,
    )
    return offer_product_update_activity(
        update,
        target=case().id_,
        update_id=f"{held.id_}/offered-update",
        id_=f"{held.id_}/update-offer",
        actor=vendor().id_,
        to=[case_actor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def accept_product_update_offer() -> as_Accept:
    """The CASE_MANAGER admits a participant's product update (CM-34-004)."""
    offer = offer_product_update()
    return accept_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/accept",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        at=EXAMPLE_TIMESTAMP,
    )


def reject_product_update_offer() -> as_Reject:
    """The CASE_MANAGER declines a participant's product update (CM-34-004)."""
    offer = offer_product_update()
    return reject_case_content_offer_activity(
        offer,
        id_=f"{offer.id_}/reject",
        actor=case_actor().id_,
        context=case().id_,
        to=[vendor().id_],
        summary="The package URL names another product.",
        at=EXAMPLE_TIMESTAMP,
    )


def update_product() -> as_Update:
    """The CASE_MANAGER's ``Update(Product)`` of an admitted update (CM-36-007).

    The product in full as the admission left it: its held package URL,
    then the one the vendor's offer added, the helper list merged and
    nothing removed.  The CASE_MANAGER commits it as its own
    ``update_product`` entry after the offer's entry and its ``Accept``
    (CM-34-005).  It is addressed to nobody: each participant takes the
    product from the ledger.
    """
    held = product()
    revised = held.model_copy(
        update={
            "product_identification_helper": _helper(
                "pkg:generic/example/widget@2.4.1", _ADDED_PURL
            )
        }
    )
    return update_product_activity(
        revised,
        case().id_,
        id_=f"{held.id_}/update",
        actor=case_actor().id_,
        at=EXAMPLE_TIMESTAMP,
    )


__all__ = [
    "accept_product_offer",
    "accept_product_update_offer",
    "add_product_to_participant",
    "offer_product_to_participant",
    "offer_product_update",
    "reject_product_offer",
    "reject_product_update_offer",
    "update_product",
]
