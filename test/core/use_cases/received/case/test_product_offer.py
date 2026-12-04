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
"""A participant offers a product, and the CASE_MANAGER decides (CM-36).

``Offer(Add(Product)[target=CaseParticipant])[target=VulnerabilityCase]``
proposes a new product for a vendor's participant record, and
``Offer(Update(Product))[target=VulnerabilityCase]`` a change to a held one
(CM-36-005).  The CASE_MANAGER records each, then declines it at once when a
product check refuses it (CM-36-006), admits it at once when the deployment
says so, or holds it for its own decision (CM-34-010).
"""

import json
from typing import Any

import pytest

from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    OFFERER_ID,
    STRANGER_ID,
    answers,
    decide,
    entries,
    ports,
    semantic_types,
)
from test.support.objects import authored_at, make
from test.support.products import (
    HELD_PURL,
    NEW_PURL,
    OFFERER_RECORD,
    OS_VENDOR_RECORD,
    OTHER_PRODUCT_ID,
    PRODUCT_ID,
    VENDOR_RECORD,
    combined_product,
    helpers,
    hold_product,
    product,
    product_store,
)
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.call_out.bundles.case_content_offer import (
    CASE_CONTENT_OFFER_AUTO_ADMIT,
    CaseContentOfferCallOutBundle,
)
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.product import Product
from vultron.core.models.reported_version_range import (
    RewrittenVersionRange,
    UnparsedVersionRange,
)
from vultron.core.models.use_case_result import (
    HandlerDisposition,
    HandlerResult,
)
from vultron.core.services.case_products import held_product
from vultron.core.use_cases.received.case import (
    OfferProductToParticipantReceivedUseCase,
    OfferProductUpdateReceivedUseCase,
)
from vultron.wire.as2.errors import VultronParseValidationError
from vultron.wire.as2.factories import (
    offer_product_to_participant_activity,
    offer_product_update_activity,
)
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer

_ADD = "offer_product_to_participant"
_UPDATE = "offer_product_update"


def _record(dl: SqliteDataLayer, record_id: str) -> CaseParticipant:
    record = dl.read(record_id)
    assert isinstance(record, CaseParticipant)
    return record


def _add_offer(
    offered: Product,
    record_id: str = VENDOR_RECORD,
    sender: str = OFFERER_ID,
    offer_id: str = f"{CASE_ID}/offers/product",
) -> as_Offer:
    return offer_product_to_participant_activity(
        offered,
        record_id,
        CASE_ID,
        actor=sender,
        to=[CASE_MANAGER_ID],
        id_=offer_id,
        at=authored_at(),
    )


def _update_offer(update: Product, sender: str = OFFERER_ID) -> as_Offer:
    return offer_product_update_activity(
        update,
        CASE_ID,
        actor=sender,
        to=[CASE_MANAGER_ID],
        id_=f"{CASE_ID}/offers/product-update",
        at=authored_at(),
    )


def _deliver(
    dl: SqliteDataLayer,
    offer: as_Offer,
    call_out: CaseContentOfferCallOutBundle | None = None,
) -> HandlerResult:
    event = received_event(offer, receiving_actor_id=dl.actor_id, at=dl)
    use_case: Any = (
        OfferProductUpdateReceivedUseCase
        if event.semantic_type.value == _UPDATE
        else OfferProductToParticipantReceivedUseCase
    )
    policy = {} if call_out is None else {"call_out": call_out}
    return run_in_act(use_case(dl, event, **ports(dl), **policy))


def _answer_types(dl: SqliteDataLayer) -> list[str]:
    return [body["type"] for body in answers(dl)]


# ---------------------------------------------------------------------------
# A new product
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-36-005", "CM-34-010")
def test_a_product_offer_is_recorded_and_held_unanswered() -> None:
    dl = product_store()

    result = _deliver(dl, _add_offer(product()))

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(dl) == [_ADD]
    assert answers(dl) == []
    assert _record(dl, VENDOR_RECORD).products == []


@pytest.mark.spec("CM-36-005", "CM-36-001", "CLP-07-021", "CM-34-005")
def test_an_admitted_product_joins_its_vendor_record_after_the_answer() -> (
    None
):
    dl = product_store()
    offer = _add_offer(product())
    _deliver(dl, offer)

    decide(dl, offer.id_, admit=True)

    assert semantic_types(dl) == [
        _ADD,
        "accept_product_offer",
        "add_product_to_participant",
    ]
    add = entries(dl)[-1].payload_snapshot
    assert add["type"] == "Add"
    assert add["target"] == VENDOR_RECORD
    assert add["context"] == CASE_ID
    assert add["object"]["name"] == "Widget 2.1"
    assert [p.id_ for p in _record(dl, VENDOR_RECORD).products] == [PRODUCT_ID]
    assert _answer_types(dl) == ["Accept"]


@pytest.mark.spec("CM-34-010")
def test_a_deployment_may_admit_a_product_offer_at_once() -> None:
    dl = product_store()

    _deliver(dl, _add_offer(product()), call_out=CASE_CONTENT_OFFER_AUTO_ADMIT)

    assert semantic_types(dl)[-1] == "add_product_to_participant"
    assert [p.id_ for p in _record(dl, VENDOR_RECORD).products] == [PRODUCT_ID]


@pytest.mark.spec("CM-36-006", "CM-36-002", "CM-34-006")
@pytest.mark.parametrize(
    "record_id",
    [OFFERER_RECORD, f"{CASE_ID}/participants/unknown"],
    ids=["not-a-vendor", "not-a-record"],
)
def test_a_product_for_a_record_that_is_not_a_vendors_is_declined(
    record_id: str,
) -> None:
    dl = product_store()

    _deliver(dl, _add_offer(product(), record_id=record_id))

    assert semantic_types(dl) == [_ADD, "reject_product_offer"]
    assert _answer_types(dl) == ["Reject"]
    assert "VENDOR" in answers(dl)[0]["summary"]
    assert _record(dl, OFFERER_RECORD).products == []


_RANGED = "vers:npm/>=2.0.0|<3.0.0"


@pytest.mark.spec("CM-36-008")
@pytest.mark.parametrize(
    ("valid", "invalid", "field"),
    [
        (HELD_PURL, "pkg:maven/@1.3.4", "purls[0]"),
        (_RANGED, "vers:npm/<3.0.0|>=2.0.0", "branches"),
    ],
    ids=["invalid-purl", "non-canonical-vers"],
)
def test_a_received_product_offer_with_an_invalid_identifier_is_refused(
    valid: str, invalid: str, field: str
) -> None:
    """The CASE_MANAGER's inbox parse refuses the offer, naming the field
    and the CSAF test, as it refuses a product with a vendor branch: no
    product with the identifier is ever built (ADR-0032)."""
    offered = product(
        branches=[
            {"category": "product_name", "name": "Widget"},
            {"category": "product_version_range", "name": _RANGED},
        ]
    )
    wire = json.dumps(
        _add_offer(offered).model_dump(
            mode="json", by_alias=True, exclude_none=True
        )
    )
    parse_activity(json.loads(wire))  # the valid offer parses

    with pytest.raises(VultronParseValidationError) as raised:
        parse_activity(json.loads(wire.replace(valid, invalid)))

    assert field in str(raised.value)
    assert invalid in str(raised.value)


@pytest.mark.spec("CM-36-009")
def test_a_product_offer_stating_a_reported_range_is_declined() -> None:
    """A range marked as read from a report is the CSAF reader's, never a
    vendor's own statement, so the CASE_MANAGER declines the offer."""
    dl = product_store()
    offered = product(
        branches=[
            {"category": "product_name", "name": "Widget"},
            UnparsedVersionRange(name="vers:npm/>=one"),
        ]
    )

    _deliver(dl, _add_offer(offered))

    assert semantic_types(dl) == [_ADD, "reject_product_offer"]
    assert "CM-36-009" in answers(dl)[0]["summary"]
    assert _record(dl, VENDOR_RECORD).products == []


@pytest.mark.spec("CM-36-009")
def test_a_product_update_stating_a_reported_range_is_declined() -> None:
    dl = product_store()
    hold_product(dl, VENDOR_RECORD, product())
    update = product(
        name="Widget 2.1",
        branches=[
            RewrittenVersionRange(
                name="vers:npm/>=1.0.0|<2.0.0",
                as_written="vers:npm/<2.0.0|>=1.0.0",
            )
        ],
    )

    _deliver(dl, _update_offer(update))

    assert semantic_types(dl) == [_UPDATE, "reject_product_update_offer"]
    assert "CM-36-009" in answers(dl)[0]["summary"]


@pytest.mark.spec("CM-34-009", "CM-36-005")
def test_a_product_offer_from_a_stranger_is_refused_unanswered() -> None:
    dl = product_store()

    result = _deliver(dl, _add_offer(product(), sender=STRANGER_ID))

    assert result.disposition is HandlerDisposition.REFUSED
    assert semantic_types(dl) == []
    assert answers(dl) == []


@pytest.mark.spec("CM-34-004")
def test_the_offerers_second_offer_of_its_admitted_product_is_skipped() -> (
    None
):
    """It was answered the first time, so this one records nothing."""
    dl = product_store()
    first = _add_offer(product())
    _deliver(dl, first)
    decide(dl, first.id_, admit=True)
    recorded = semantic_types(dl)

    result = _deliver(
        dl, _add_offer(product(), offer_id=f"{CASE_ID}/offers/again")
    )

    assert result.disposition is HandlerDisposition.SKIPPED
    assert semantic_types(dl) == recorded


def test_another_senders_offer_of_a_held_product_is_declined() -> None:
    dl = product_store()
    hold_product(dl, VENDOR_RECORD, product())

    _deliver(dl, _add_offer(product()))

    assert semantic_types(dl) == [_ADD, "reject_product_offer"]
    assert "already holds" in answers(dl)[0]["summary"]


# ---------------------------------------------------------------------------
# A combined product
# ---------------------------------------------------------------------------


def _hold_both_parts(dl: SqliteDataLayer) -> None:
    hold_product(dl, VENDOR_RECORD, product())
    hold_product(
        dl,
        OS_VENDOR_RECORD,
        product(OTHER_PRODUCT_ID, name="OS 11", branches=[]),
    )


@pytest.mark.spec("CM-36-004")
def test_a_combined_product_of_two_vendors_lands_on_the_beginning_vendor() -> (
    None
):
    dl = product_store()
    _hold_both_parts(dl)
    offer = _add_offer(combined_product())
    _deliver(dl, offer)

    decide(dl, offer.id_, admit=True)

    assert [p.id_ for p in _record(dl, VENDOR_RECORD).products] == [
        PRODUCT_ID,
        combined_product().id_,
    ]
    assert len(_record(dl, OS_VENDOR_RECORD).products) == 1


@pytest.mark.spec("CM-36-004")
def test_a_combined_product_on_another_vendors_record_is_declined() -> None:
    dl = product_store()
    _hold_both_parts(dl)

    _deliver(dl, _add_offer(combined_product(), record_id=OS_VENDOR_RECORD))

    assert semantic_types(dl) == [_ADD, "reject_product_offer"]
    assert "beginning product" in answers(dl)[0]["summary"]


@pytest.mark.spec("CM-36-006")
def test_a_combined_product_naming_an_unheld_product_is_declined() -> None:
    dl = product_store()
    hold_product(dl, VENDOR_RECORD, product())

    _deliver(dl, _add_offer(combined_product()))

    assert semantic_types(dl) == [_ADD, "reject_product_offer"]
    assert "does not hold" in answers(dl)[0]["summary"]
    assert len(_record(dl, VENDOR_RECORD).products) == 1


# ---------------------------------------------------------------------------
# A product update
# ---------------------------------------------------------------------------


def _update(**fields: Any) -> Product:
    return make(
        Product,
        id_=PRODUCT_ID,
        name=fields.pop("name", "Widget 2.1"),
        **fields,
    )


@pytest.mark.spec("CM-36-007", "CM-36-005", "CM-34-005")
def test_an_admitted_update_replaces_the_name_and_merges_the_helpers() -> None:
    dl = product_store()
    hold_product(dl, VENDOR_RECORD, product())
    offer = _update_offer(
        _update(
            name="Widget 2.1.0",
            product_identification_helper=helpers(purls=[NEW_PURL]),
        )
    )
    _deliver(dl, offer)

    decide(dl, offer.id_, admit=True)

    assert semantic_types(dl) == [
        _UPDATE,
        "accept_product_update_offer",
        "update_product",
    ]
    held = _record(dl, VENDOR_RECORD).products[0]
    assert held.name == "Widget 2.1.0"
    helper = held.product_identification_helper
    assert helper is not None
    assert helper.purls is not None
    assert [str(p.root) for p in helper.purls] == [HELD_PURL, NEW_PURL]
    assert entries(dl)[-1].payload_snapshot["object"]["name"] == "Widget 2.1.0"


@pytest.mark.spec("CM-36-006", "CM-34-006")
def test_an_update_of_a_product_the_case_does_not_hold_is_declined() -> None:
    dl = product_store()

    _deliver(dl, _update_offer(_update(name="Widget 3")))

    assert semantic_types(dl) == [_UPDATE, "reject_product_update_offer"]
    assert "does not hold" in answers(dl)[0]["summary"]


def test_an_update_that_changes_nothing_is_declined() -> None:
    dl = product_store()
    hold_product(dl, VENDOR_RECORD, product())

    _deliver(
        dl,
        _update_offer(
            _update(product_identification_helper=helpers(purls=[HELD_PURL]))
        ),
    )

    assert semantic_types(dl) == [_UPDATE, "reject_product_update_offer"]


def test_a_held_product_reads_back_through_the_case() -> None:
    dl = product_store()
    hold_product(dl, VENDOR_RECORD, product())
    case = dl.read_case(CASE_ID)
    assert case is not None

    held = held_product(dl, case, PRODUCT_ID)

    assert held is not None
    assert held.name == "Widget 2.1"


# ---------------------------------------------------------------------------
# An update of a combined product
# ---------------------------------------------------------------------------

_COMBINED_ID = "https://vendor.example/products/widget-on-os"
_THIRD_ID = "https://other.example/products/os-12"


def _hold_combined(dl: SqliteDataLayer) -> None:
    _hold_both_parts(dl)
    hold_product(
        dl,
        OS_VENDOR_RECORD,
        product(_THIRD_ID, name="OS 12", branches=[]),
    )
    hold_product(dl, VENDOR_RECORD, combined_product())


def _combined_update(**fields: Any) -> Product:
    return make(
        Product, id_=_COMBINED_ID, name="Widget 2.1 on OS 11", **fields
    )


@pytest.mark.spec("CM-36-004", "CM-36-007")
def test_an_admitted_update_replaces_a_combined_products_steps() -> None:
    dl = product_store()
    _hold_combined(dl)
    offer = _update_offer(
        _combined_update(
            beginning_product_reference=PRODUCT_ID,
            subpaths=[
                {
                    "category": "installed_with",
                    "next_product_reference": _THIRD_ID,
                }
            ],
        )
    )
    _deliver(dl, offer)

    decide(dl, offer.id_, admit=True)

    combined = _record(dl, VENDOR_RECORD).products[-1]
    assert combined.part_ids() == [PRODUCT_ID, _THIRD_ID]


@pytest.mark.spec("CM-36-006", "CM-36-003")
def test_an_update_giving_a_combined_product_a_branch_path_is_declined() -> (
    None
):
    """The revision would be invalid, so the sender is answered with a
    Reject rather than the run failing (CM-34-004)."""
    dl = product_store()
    _hold_combined(dl)

    result = _deliver(
        dl,
        _update_offer(
            _combined_update(
                branches=[{"category": "product_name", "name": "Widget"}]
            )
        ),
    )

    assert result.disposition is HandlerDisposition.APPLIED
    assert semantic_types(dl) == [_UPDATE, "reject_product_update_offer"]
    assert "valid CSAF" in answers(dl)[0]["summary"]


@pytest.mark.spec("CM-36-004")
def test_an_update_moving_a_combinations_beginning_vendor_is_declined() -> (
    None
):
    """A combination stays on its beginning product's vendor's record, so a
    new beginning product of another vendor is declined."""
    dl = product_store()
    _hold_combined(dl)

    _deliver(
        dl,
        _update_offer(
            _combined_update(
                beginning_product_reference=OTHER_PRODUCT_ID,
                subpaths=[
                    {
                        "category": "installed_on",
                        "next_product_reference": PRODUCT_ID,
                    }
                ],
            )
        ),
    )

    assert semantic_types(dl) == [_UPDATE, "reject_product_update_offer"]
    assert "beginning product" in answers(dl)[0]["summary"]


@pytest.mark.spec("CM-36-006")
def test_an_update_naming_an_unheld_product_is_declined() -> None:
    dl = product_store()
    _hold_combined(dl)

    _deliver(
        dl,
        _update_offer(
            _combined_update(
                beginning_product_reference=PRODUCT_ID,
                subpaths=[
                    {
                        "category": "installed_on",
                        "next_product_reference": (
                            "https://other.example/products/unheld"
                        ),
                    }
                ],
            )
        ),
    )

    assert semantic_types(dl) == [_UPDATE, "reject_product_update_offer"]
    assert "does not hold" in answers(dl)[0]["summary"]
    combined = _record(dl, VENDOR_RECORD).products[-1]
    assert combined.part_ids() == [PRODUCT_ID, OTHER_PRODUCT_ID]


@pytest.mark.spec("CM-36-004", "CM-36-006")
def test_an_update_combining_a_product_through_its_own_combination_is_declined() -> (
    None
):
    """A second combination on the widget's vendor names the first, so a
    first that names the second would name itself through it; a product
    naming itself directly is no valid product at all."""
    dl = product_store()
    _hold_combined(dl)
    second = combined_product(
        next_product=_COMBINED_ID,
        product_id="https://vendor.example/products/widget-on-widget-on-os",
    )
    hold_product(dl, VENDOR_RECORD, second)

    _deliver(
        dl,
        _update_offer(
            _combined_update(
                beginning_product_reference=PRODUCT_ID,
                subpaths=[
                    {
                        "category": "installed_with",
                        "next_product_reference": second.id_,
                    }
                ],
            )
        ),
    )

    assert semantic_types(dl) == [_UPDATE, "reject_product_update_offer"]
    assert "never itself" in answers(dl)[0]["summary"]
    combined = _record(dl, VENDOR_RECORD).products[1]
    assert combined.part_ids() == [PRODUCT_ID, OTHER_PRODUCT_ID]
