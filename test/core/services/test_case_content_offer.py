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
"""Reading a content offer's facts from its ledger snapshot (CM-34).

An offer's snapshot that names no sender, or whose ``Add`` carries no
record with an id, cannot be decided: the read raises rather than answer an
empty addressee or decide on no record.
"""

from typing import Any

import pytest

from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    HELD_ITEM_ID,
    ITEM_UPDATE,
    deliver,
    seed_held_item,
    store,
    update_offer_of,
)
from test.support.objects import make
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case_content_offer import (
    CASE_CONTENT_OFFER_KINDS,
    VULNERABILITY_ITEM_UPDATE_OFFER,
)
from vultron.core.services.case_content_offer import (
    _offered_record_id,
    _offerer_id,
    offer_is_answered,
    recorded_content_offer,
)
from vultron.core.services.content_offer_admission import (
    held_updated_record,
)
from vultron.errors import VultronValidationError

_OFFER = "https://example.org/cases/c1/offers/o1"
_ITEM = next(iter(CASE_CONTENT_OFFER_KINDS.values()))


def test_the_offerer_is_the_snapshots_actor() -> None:
    snapshot = {"actor": {"id": "https://example.org/actors/finder"}}
    assert _offerer_id(snapshot, _OFFER) == "https://example.org/actors/finder"


@pytest.mark.parametrize("actor", [None, ""])
def test_a_snapshot_naming_no_sender_is_refused(actor: Any) -> None:
    with pytest.raises(VultronValidationError, match="names no sender"):
        _offerer_id({"actor": actor}, _OFFER)


@pytest.mark.parametrize(
    "add",
    [None, "https://example.org/adds/a1", {"type": "Add"}, {"object": None}],
    ids=["no-add", "add-by-id", "add-without-object", "object-none"],
)
def test_an_add_carrying_no_record_id_is_refused(add: Any) -> None:
    with pytest.raises(VultronValidationError, match="carries no"):
        _offered_record_id(_ITEM, {"object": add}, _OFFER)


def test_an_update_needs_an_item_the_store_holds_as_an_item() -> None:
    """A listed id whose stored object is no item: the case holds no item to
    change (CM-34-008)."""

    dl = store(CASE_MANAGER_ID)
    seed_held_item(dl)
    offer = update_offer_of()
    deliver(dl, ITEM_UPDATE, offer)
    case = dl.read_case(CASE_ID)
    assert case is not None
    recorded = recorded_content_offer(dl, CASE_ID, offer.id_)
    assert recorded.kind is VULNERABILITY_ITEM_UPDATE_OFFER
    assert held_updated_record(dl, case, recorded) is not None

    dl.delete("VulnerabilityItem", HELD_ITEM_ID)
    dl.create(make(VultronOrganization, id_=HELD_ITEM_ID, name="Other"))

    assert held_updated_record(dl, case, recorded) is None


def test_an_offer_the_ledger_does_not_hold_is_not_answered() -> None:

    assert not offer_is_answered(
        store(CASE_MANAGER_ID), CASE_ID, f"{CASE_ID}/offers/never"
    )
