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
"""The content-offer adapter methods (CM-34-004, CM-36-005).

An answer or an admission reads the offer as this actor received it, so an
id held as some other activity, or an Offer that carries no item, reference
or product, is refused rather than answered.  A held product offer yields
its product, and its answers take the product offer's kind.
"""

import json
from collections.abc import Callable
from typing import Any

import pytest

from test.support.act_clock import ACT_AT
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
    content_offers,
)
from vultron.core.models.product import Product
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.errors import VultronValidationError
from vultron.wire.as2.factories import (
    offer_product_to_participant_activity,
    offer_product_update_activity,
    recommend_actor_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Add
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

_CASE = "https://example.org/cases/c1"
_MANAGER = "https://example.org/actors/case-actor"
_OFFERER = "https://example.org/actors/finder"
_OFFER_ID = "https://example.org/activities/offer"
_VENDOR_RECORD = f"{_CASE}/participants/vendor"


def _adapter_holding(
    monkeypatch: pytest.MonkeyPatch, held: as_Activity
) -> TriggerActivityAdapter:
    """An adapter whose store holds *held* as the received *_OFFER_ID*."""
    monkeypatch.setattr(
        content_offers,
        "read_received_as_received",
        lambda dl, activity_id, resource_type: held,
    )
    return TriggerActivityAdapter(
        SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    )


def test_an_id_held_as_another_activity_is_no_offer_to_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held = make(
        as_Add,
        actor=_OFFERER,
        object_=make(as_Note, content="a note"),
        target=_CASE,
    )
    adapter = _adapter_holding(monkeypatch, held)

    with pytest.raises(VultronValidationError, match="not as an Offer"):
        adapter.held_offered_content(_OFFER_ID)


def test_an_offer_of_no_item_or_reference_has_no_offered_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held = recommend_actor_activity(
        _MANAGER, target=_CASE, actor=_OFFERER, to=[_MANAGER], at=authored_at()
    )
    adapter = _adapter_holding(monkeypatch, held)

    with pytest.raises(
        VultronValidationError,
        match="no vulnerability item, case reference or product",
    ):
        adapter.held_offered_content(_OFFER_ID)


def _product() -> Product:
    return make(
        Product, id_=f"{_VENDOR_RECORD}/products/1", name="Widget 2.4.1"
    )


def _offer_product() -> as_Activity:
    return offer_product_to_participant_activity(
        _product(),
        _VENDOR_RECORD,
        target=_CASE,
        actor=_OFFERER,
        to=[_MANAGER],
        at=authored_at(),
    )


def _offer_product_update() -> as_Activity:
    return offer_product_update_activity(
        _product(),
        target=_CASE,
        actor=_OFFERER,
        to=[_MANAGER],
        at=authored_at(),
    )


def _held_manager() -> TriggerActivityAdapter:
    return TriggerActivityAdapter(
        SqliteDataLayer("sqlite:///:memory:", actor_id=_MANAGER)
    )


def _hold(adapter: TriggerActivityAdapter, offer: as_Activity) -> None:
    """Record *offer* as the CASE_MANAGER received it."""
    adapter._dl.create(
        ReceivedActivityRecord(
            activity_id=offer.id_,
            received_body=parse_activity(
                delivered_body(offer)
            ).received_evidence_json,
            received_at=ACT_AT,
        )
    )


@pytest.mark.spec("CM-36-005")
@pytest.mark.parametrize("make_offer", [_offer_product, _offer_product_update])
def test_a_held_product_offer_offers_its_product(
    make_offer: Callable[..., Any],
) -> None:
    adapter = _held_manager()
    offer = make_offer()
    _hold(adapter, offer)

    record = adapter.held_offered_content(offer.id_)

    assert isinstance(record, Product)
    assert record.id_ == _product().id_
    assert record.name == "Widget 2.4.1"


@pytest.mark.spec("CM-36-005")
@pytest.mark.parametrize(
    ("make_offer", "accept_type", "reject_type"),
    [
        (
            _offer_product,
            "_AcceptProductOfferActivity",
            "_RejectProductOfferActivity",
        ),
        (
            _offer_product_update,
            "_AcceptProductUpdateOfferActivity",
            "_RejectProductUpdateOfferActivity",
        ),
    ],
)
def test_the_answers_to_a_product_offer_take_its_kind(
    monkeypatch: pytest.MonkeyPatch,
    make_offer: Callable[..., Any],
    accept_type: str,
    reject_type: str,
) -> None:
    """The Accept and the Reject embed the held offer, in its own kind."""
    adapter = _held_manager()
    offer = make_offer()
    _hold(adapter, offer)
    built: dict[str, str] = {}
    monkeypatch.setattr(
        content_offers,
        "_create_and_seal",
        lambda dl, activity, label: built.setdefault(
            label, type(activity).__name__
        ),
    )

    adapter.emit_accept_case_content_offer(
        offer.id_,
        _CASE,
        _MANAGER,
        [_OFFERER],
        f"{offer.id_}/accept",
        at=authored_at(),
    )
    adapter.emit_reject_case_content_offer(
        offer.id_,
        _CASE,
        _MANAGER,
        [_OFFERER],
        f"{offer.id_}/reject",
        "not this vendor's product",
        at=authored_at(),
    )

    assert built == {
        "emit_accept_case_content_offer": accept_type,
        "emit_reject_case_content_offer": reject_type,
    }


@pytest.mark.spec("CM-36-005")
def test_a_product_answer_embeds_the_offer_with_its_vendor_record() -> None:
    adapter = _held_manager()
    offer = _offer_product()
    _hold(adapter, offer)

    _, sealed = adapter.emit_accept_case_content_offer(
        offer.id_,
        _CASE,
        _MANAGER,
        [_OFFERER],
        f"{offer.id_}/accept",
        at=authored_at(),
    )

    body = json.loads(sealed)
    assert body["type"] == "Accept"
    assert body["inReplyTo"] == offer.id_
    assert body["object"]["target"] == _CASE
    assert body["object"]["object"]["target"] == _VENDOR_RECORD
    assert body["object"]["object"]["object"]["type"] == "Product"
