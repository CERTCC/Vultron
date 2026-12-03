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
"""The content-offer factories (CM-34-001, CM-34-003, CM-34-004, CM-36-005)."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from test.support.objects import make
from vultron.core.models.product import Product
from vultron.core.models.vulnerability_item import (
    VulnerabilityItem,
    VulnerabilityItemId,
)
from vultron.wire.as2.factories import (
    VultronActivityConstructionError,
    accept_case_content_offer_activity,
    add_product_to_participant_activity,
    offer_product_to_participant_activity,
    offer_product_update_activity,
    offer_vulnerability_item_to_case_activity,
    offer_vulnerability_item_update_activity,
    recommend_actor_activity,
    reject_case_content_offer_activity,
    update_product_activity,
    update_vulnerability_item_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Add,
    as_Offer,
    as_Update,
)
from vultron.wire.as2.vocab.objects.product import as_Product
from vultron.wire.as2.vocab.objects.vulnerability_item import (
    as_VulnerabilityItem,
)

_CASE = "https://example.org/cases/c1"
_ACTOR = "https://example.org/actors/finder"
_MANAGER = "https://example.org/actors/case-actor"
_AT = datetime(2026, 6, 1, tzinfo=UTC)
_VENDOR_RECORD = f"{_CASE}/participants/vendor"


def test_the_offer_carries_the_add_and_the_add_carries_the_item() -> None:
    item = make(
        VulnerabilityItem,
        name="Overflow",
        ids=[VulnerabilityItemId.cve("CVE-2026-0002")],
    )

    offer = offer_vulnerability_item_to_case_activity(
        item,
        target=_CASE,
        add_id=f"{_CASE}/add",
        actor=_ACTOR,
        to=[_MANAGER],
        at=_AT,
    )

    add = offer.object_
    assert isinstance(add, as_Add)
    assert add.id_ == f"{_CASE}/add"
    assert add.actor == _ACTOR
    assert add.target == _CASE
    assert isinstance(add.object_, as_VulnerabilityItem)
    assert add.object_.id_ == item.id_
    assert offer.context == _CASE


@pytest.mark.parametrize(
    "answer",
    [accept_case_content_offer_activity, reject_case_content_offer_activity],
)
def test_an_answer_names_the_offer_it_answers(
    answer: Callable[..., Any],
) -> None:
    offer = offer_vulnerability_item_to_case_activity(
        make(VulnerabilityItem, name="Overflow"),
        target=_CASE,
        actor=_ACTOR,
        to=[_MANAGER],
        at=_AT,
    )

    built = answer(offer, actor=_MANAGER, to=[_ACTOR], at=_AT)

    assert built.in_reply_to == offer.id_
    assert built.object_.id_ == offer.id_


@pytest.mark.parametrize(
    "answer",
    [accept_case_content_offer_activity, reject_case_content_offer_activity],
)
def test_an_answer_to_an_offer_of_no_content_is_refused(
    answer: Callable[..., Any],
) -> None:
    """An Offer whose object is no Add of an item or reference has no answer."""
    not_content = recommend_actor_activity(
        _MANAGER, target=_CASE, actor=_ACTOR, to=[_MANAGER], at=_AT
    )

    with pytest.raises(VultronActivityConstructionError, match="no Add"):
        answer(not_content, actor=_MANAGER, to=[_ACTOR], at=_AT)


def _update_offer() -> tuple[VulnerabilityItem, as_Offer]:
    item = make(
        VulnerabilityItem,
        id_=f"{_CASE}/items/1",
        ids=[VulnerabilityItemId.cve("CVE-2026-0002")],
    )
    return item, offer_vulnerability_item_update_activity(
        item,
        target=_CASE,
        update_id=f"{_CASE}/update",
        actor=_ACTOR,
        to=[_MANAGER],
        at=_AT,
    )


@pytest.mark.spec("CM-34-002")
def test_the_update_offer_targets_the_case_and_carries_the_update() -> None:
    """The case is the Offer's target, since an Update has none."""
    item, offer = _update_offer()

    update = offer.object_
    assert isinstance(update, as_Update)
    assert update.id_ == f"{_CASE}/update"
    assert update.actor == _ACTOR
    assert update.context == _CASE
    assert isinstance(update.object_, as_VulnerabilityItem)
    assert update.object_.id_ == item.id_
    assert offer.target == _CASE
    assert offer.context == _CASE


@pytest.mark.parametrize(
    ("answer", "answer_type"),
    [
        (accept_case_content_offer_activity, "Accept"),
        (reject_case_content_offer_activity, "Reject"),
    ],
)
def test_an_answer_to_an_update_offer_takes_the_update_kind(
    answer: Callable[..., Any], answer_type: str
) -> None:
    _, offer = _update_offer()

    built = answer(offer, actor=_MANAGER, to=[_ACTOR], at=_AT)

    assert built.type_ == answer_type
    assert built.in_reply_to == offer.id_
    assert isinstance(built.object_.object_, as_Update)


def test_the_case_managers_update_carries_the_item_with_the_case_as_context() -> (
    None
):
    item = make(VulnerabilityItem, id_=f"{_CASE}/items/1", name="Overflow")

    update = update_vulnerability_item_activity(
        item, _CASE, actor=_MANAGER, at=_AT
    )

    assert isinstance(update, as_Update)
    assert update.context == _CASE
    assert isinstance(update.object_, as_VulnerabilityItem)
    assert update.object_.id_ == item.id_


def _product() -> Product:
    return make(
        Product, id_=f"{_VENDOR_RECORD}/products/1", name="Widget 2.4.1"
    )


def _product_offer() -> tuple[Product, as_Offer]:
    product = _product()
    return product, offer_product_to_participant_activity(
        product,
        _VENDOR_RECORD,
        target=_CASE,
        add_id=f"{_CASE}/add-product",
        actor=_ACTOR,
        to=[_MANAGER],
        at=_AT,
    )


def _product_update_offer() -> tuple[Product, as_Offer]:
    product = _product()
    return product, offer_product_update_activity(
        product,
        target=_CASE,
        update_id=f"{_CASE}/update-product",
        actor=_ACTOR,
        to=[_MANAGER],
        at=_AT,
    )


@pytest.mark.spec("CM-36-005")
def test_the_product_offer_adds_to_the_vendor_record_and_targets_the_case() -> (
    None
):
    """The Add targets the vendor's record, so the case is the Offer's target."""
    product, offer = _product_offer()

    add = offer.object_
    assert isinstance(add, as_Add)
    assert add.id_ == f"{_CASE}/add-product"
    assert add.actor == _ACTOR
    assert add.target == _VENDOR_RECORD
    assert add.context == _CASE
    assert isinstance(add.object_, as_Product)
    assert add.object_.id_ == product.id_
    assert offer.target == _CASE
    assert offer.context == _CASE


@pytest.mark.spec("CM-36-005")
def test_the_product_update_offer_targets_the_case_and_carries_the_update() -> (
    None
):
    product, offer = _product_update_offer()

    update = offer.object_
    assert isinstance(update, as_Update)
    assert update.id_ == f"{_CASE}/update-product"
    assert update.actor == _ACTOR
    assert update.context == _CASE
    assert isinstance(update.object_, as_Product)
    assert update.object_.id_ == product.id_
    assert offer.target == _CASE
    assert offer.context == _CASE


@pytest.mark.parametrize(
    ("make_offer", "answer", "answer_class"),
    [
        (
            _product_offer,
            accept_case_content_offer_activity,
            "_AcceptProductOfferActivity",
        ),
        (
            _product_offer,
            reject_case_content_offer_activity,
            "_RejectProductOfferActivity",
        ),
        (
            _product_update_offer,
            accept_case_content_offer_activity,
            "_AcceptProductUpdateOfferActivity",
        ),
        (
            _product_update_offer,
            reject_case_content_offer_activity,
            "_RejectProductUpdateOfferActivity",
        ),
    ],
)
def test_an_answer_to_a_product_offer_takes_the_product_kind(
    make_offer: Callable[..., Any],
    answer: Callable[..., Any],
    answer_class: str,
) -> None:
    """Add(Product) and Update(Product) each pick their own answer class."""
    _, offer = make_offer()

    built = answer(offer, actor=_MANAGER, to=[_ACTOR], at=_AT)

    assert type(built).__name__ == answer_class
    assert built.in_reply_to == offer.id_
    assert built.object_.id_ == offer.id_


@pytest.mark.parametrize(
    ("answer", "answer_class"),
    [
        (
            accept_case_content_offer_activity,
            "_AcceptVulnerabilityItemOfferActivity",
        ),
        (
            reject_case_content_offer_activity,
            "_RejectVulnerabilityItemOfferActivity",
        ),
    ],
)
def test_an_item_offer_is_not_answered_as_a_product_offer(
    answer: Callable[..., Any], answer_class: str
) -> None:
    """Both are an Offer of an Add; the record the Add carries decides."""
    offer = offer_vulnerability_item_to_case_activity(
        make(VulnerabilityItem, name="Overflow"),
        target=_CASE,
        actor=_ACTOR,
        to=[_MANAGER],
        at=_AT,
    )

    built = answer(offer, actor=_MANAGER, to=[_ACTOR], at=_AT)

    assert type(built).__name__ == answer_class


def test_the_case_managers_add_puts_the_product_on_the_vendor_record() -> None:
    product = _product()

    add = add_product_to_participant_activity(
        product, _VENDOR_RECORD, _CASE, actor=_MANAGER, at=_AT
    )

    assert isinstance(add, as_Add)
    assert add.target == _VENDOR_RECORD
    assert add.context == _CASE
    assert isinstance(add.object_, as_Product)
    assert add.object_.id_ == product.id_


def test_the_case_managers_update_carries_the_product_with_the_case_as_context() -> (
    None
):
    product = _product()

    update = update_product_activity(product, _CASE, actor=_MANAGER, at=_AT)

    assert isinstance(update, as_Update)
    assert update.context == _CASE
    assert isinstance(update.object_, as_Product)
    assert update.object_.id_ == product.id_
