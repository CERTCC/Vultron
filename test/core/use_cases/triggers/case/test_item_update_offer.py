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
"""The participant's ``offer-vulnerability-item-update`` trigger (CM-34-002).

It sends ``Offer(Update(VulnerabilityItem))[target=<case>]`` to the
CASE_MANAGER alone, carrying the item's id and only the fields the request
supplies (CM-34-007).  The CASE_MANAGER's ``accept-case-content-offer``
refuses an update the item already reflects.
"""

import pytest

from test.core.use_cases.received.conftest import queued_bodies
from test.support.act_runner import run_in_act
from test.support.content_offer import (
    CASE_ID,
    CASE_MANAGER_ID,
    CVE_ID,
    HELD_ITEM_ID,
    INVITEE_ID,
    ITEM_UPDATE,
    OFFERER_ID,
    answers,
    decide,
    deliver,
    item_update,
    ports,
    run_offer_trigger,
    seed_held_item,
    seed_inline_item,
    semantic_types,
    store,
    stored_item,
    update_offer_of,
)
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.vulnerability_item import (
    NoteCategory,
    VulnerabilityItemNote,
)
from vultron.core.use_cases.triggers.case import (
    SvcAcceptCaseContentOfferUseCase,
    SvcOfferVulnerabilityItemUpdateUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptCaseContentOfferTriggerRequest,
    OfferVulnerabilityItemUpdateTriggerRequest,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
    VultronWiringError,
)


@pytest.mark.spec("CM-34-002")
def test_the_update_trigger_sends_the_update_to_the_case_manager() -> None:
    """One queued Offer of the Update, to the CASE_MANAGER, targeting the
    case, carrying the item's id and the supplied field alone."""
    dl = store(OFFERER_ID)
    held = seed_held_item(dl)

    run_offer_trigger(dl, ITEM_UPDATE, OFFERER_ID)

    (offer,) = queued_bodies(dl)
    assert offer["type"] == "Offer"
    assert offer["actor"] == OFFERER_ID
    assert offer["to"] == [CASE_MANAGER_ID]
    assert offer["target"] == CASE_ID
    update = offer["object"]
    assert isinstance(update, dict)
    assert update["type"] == "Update"
    assert update["context"] == CASE_ID
    item = update["object"]
    assert item["type"] == "VulnerabilityItem"
    assert item["id"] == HELD_ITEM_ID
    assert item["ids"] == [
        {"systemName": "CVE", "identifier": "CVE-2026-0002"}
    ]
    # Only the supplied field: the held name and note are not restated (an
    # empty list supplies nothing, CM-34-011).
    assert "name" not in item
    assert not item.get("vulNotes")
    # The sender changes nothing on its own replica (CM-34-005).
    assert stored_item(dl).ids == held.ids


@pytest.mark.spec("CM-34-009")
def test_an_actor_that_may_not_act_on_the_case_cannot_offer_an_update() -> (
    None
):
    dl = store(INVITEE_ID)
    seed_held_item(dl)
    dl.create(make(VultronOrganization, id_=INVITEE_ID, name="Coordinator"))

    with pytest.raises(VultronValidationError, match="CM-34-009"):
        run_offer_trigger(dl, ITEM_UPDATE, INVITEE_ID)

    assert dl.outbox_list() == []


@pytest.mark.spec("CM-34-008")
def test_an_update_of_an_item_the_replica_does_not_hold_is_refused() -> None:
    """There is no item to name: the trigger refuses, queuing nothing."""
    dl = store(OFFERER_ID)

    with pytest.raises(VultronValidationError, match="CM-34-008"):
        run_offer_trigger(dl, ITEM_UPDATE, OFFERER_ID)

    assert dl.outbox_list() == []


def test_an_update_request_must_supply_a_field() -> None:
    with pytest.raises(ValueError, match="needs a name, an id or a note"):
        OfferVulnerabilityItemUpdateTriggerRequest(
            actor_id=OFFERER_ID, case_id=CASE_ID, item_id=HELD_ITEM_ID
        )


def test_the_update_trigger_offers_a_name_and_notes_too() -> None:
    dl = store(OFFERER_ID)
    seed_held_item(dl)

    run_in_act(
        SvcOfferVulnerabilityItemUpdateUseCase(
            dl,
            OfferVulnerabilityItemUpdateTriggerRequest(
                actor_id=OFFERER_ID,
                case_id=CASE_ID,
                item_id=HELD_ITEM_ID,
                name="Use after free",
                vul_notes=[
                    VulnerabilityItemNote(
                        category=NoteCategory.SUMMARY, content="RCE."
                    )
                ],
            ),
            **ports(dl),
            clock=SystemClock(),
        )
    )

    (offer,) = queued_bodies(dl)
    update = offer["object"]
    assert isinstance(update, dict)
    item = update["object"]
    assert item["name"] == "Use after free"
    assert item["vulNotes"] == [{"category": "summary", "content": "RCE."}]
    assert not item.get("ids")


def test_the_case_manager_cannot_admit_an_update_the_item_now_reflects() -> (
    None
):
    """Two held offers of one change: once one is admitted, the other would
    change nothing, so its admission is refused and nothing is sent."""
    dl = store(CASE_MANAGER_ID)
    seed_held_item(dl)
    first = update_offer_of(item_update(ids=[CVE_ID]))
    second = update_offer_of(
        item_update(ids=[CVE_ID]), offer_id=f"{CASE_ID}/offers/second"
    )
    deliver(dl, ITEM_UPDATE, first)
    deliver(dl, ITEM_UPDATE, second)
    decide(dl, first.id_, admit=True)
    recorded = semantic_types(dl)
    queued = answers(dl)

    with pytest.raises(
        VultronInvalidStateTransitionError, match="already holds every value"
    ):
        decide(dl, second.id_, admit=True)

    assert semantic_types(dl) == recorded
    assert answers(dl) == queued

    decide(dl, second.id_, admit=False)

    assert semantic_types(dl)[-1] == ITEM_UPDATE.reject_type


@pytest.mark.spec("CM-34-002")
def test_a_replica_that_holds_the_item_inline_can_offer_an_update() -> None:
    """An Announce seeds a replica's case with its items inline and no
    record of their own: the item is held all the same."""
    dl = store(OFFERER_ID)
    seed_inline_item(dl)

    run_offer_trigger(dl, ITEM_UPDATE, OFFERER_ID)

    (offer,) = queued_bodies(dl)
    update = offer["object"]
    assert isinstance(update, dict)
    assert update["object"]["id"] == HELD_ITEM_ID


def test_the_accept_trigger_without_a_trigger_port_is_a_wiring_error() -> None:
    """It reads the offer as received through the port before any act."""
    dl = store(CASE_MANAGER_ID)
    seed_held_item(dl)
    offer = update_offer_of()
    deliver(dl, ITEM_UPDATE, offer)
    wired = {k: v for k, v in ports(dl).items() if k != "trigger_activity"}

    with pytest.raises(VultronWiringError, match="TriggerActivityPort"):
        run_in_act(
            SvcAcceptCaseContentOfferUseCase(
                dl,
                AcceptCaseContentOfferTriggerRequest(
                    actor_id=CASE_MANAGER_ID,
                    case_id=CASE_ID,
                    offer_id=offer.id_,
                ),
                **wired,
                clock=SystemClock(),
            )
        )

    assert answers(dl) == []
