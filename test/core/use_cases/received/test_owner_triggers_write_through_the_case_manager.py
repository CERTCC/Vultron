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
"""The rest of the Case Owner's case-changing triggers leave its copy alone.

``test_replica_writes_through_the_case_manager.py`` runs six of a Case
Owner's triggers and the demo stub-summary verb.  This file runs every other
case-changing trigger a Case Owner that is not the CASE_MANAGER can run
(PCR-03-002), each in a :class:`LedgerNetwork`, one store per actor.  A
trigger that asks the CASE_MANAGER must leave the Owner's case file as it
was and address everything it sends to the CASE_MANAGER alone: the Owner's
copy changes only from the CASE_MANAGER's ledger entry.  A trigger the case
owner may not run (withdrawing from an embargo, suggesting an actor,
deciding a content offer) must be refused and write nothing.
"""

import pytest

from vultron.core.states.em import EM

from ._owner_triggers import (
    OwnerTrigger,
    Setup,
    accept_content_offer,
    accept_embargo,
    accept_recommendation,
    add_object,
    add_on_behalf_status,
    add_product_status,
    assert_the_owner_asks_the_case_manager,
    assert_the_owner_is_refused,
    bystander_is_a_vendor,
    bystander_recommends,
    bystander_removed,
    case_has_a_summary,
    defer,
    engage,
    invite_actor,
    leave_case,
    nothing,
    offer_case_reference,
    offer_item_update,
    offer_ownership_transfer,
    offer_participant_role,
    offer_product,
    offer_product_update,
    offer_vulnerability_item,
    owner_is_a_vendor_of_the_item,
    owner_network,
    owner_validated,
    ownership_transfer_offered,
    propose_embargo,
    proposer_revises,
    reinstate_participant,
    reject_content_offer,
    reject_embargo,
    reject_recommendation,
    suggest_actor,
    withdraw_embargo,
    withdraw_ownership_transfer,
)


def _case_id(trigger: OwnerTrigger) -> str:
    return f"https://example.org/cases/owner-other-triggers-{trigger.__name__}"


@pytest.mark.spec("PCR-03-002")
@pytest.mark.parametrize(
    ("trigger", "em_state", "setup"),
    [
        pytest.param(propose_embargo, EM.NONE, nothing, id="propose-embargo"),
        pytest.param(
            accept_embargo, EM.ACTIVE, proposer_revises, id="accept-embargo"
        ),
        pytest.param(
            reject_embargo, EM.ACTIVE, proposer_revises, id="reject-embargo"
        ),
        pytest.param(
            invite_actor, EM.ACTIVE, case_has_a_summary, id="invite-actor"
        ),
        pytest.param(
            reinstate_participant,
            EM.ACTIVE,
            bystander_removed,
            id="reinstate-participant",
        ),
        pytest.param(add_object, EM.ACTIVE, nothing, id="add-object"),
        pytest.param(
            offer_participant_role,
            EM.ACTIVE,
            nothing,
            id="offer-participant-role",
        ),
        pytest.param(engage, EM.ACTIVE, owner_validated, id="engage"),
        pytest.param(defer, EM.ACTIVE, owner_validated, id="defer"),
        pytest.param(
            accept_recommendation,
            EM.ACTIVE,
            bystander_recommends,
            id="accept-recommendation",
        ),
        pytest.param(
            reject_recommendation,
            EM.ACTIVE,
            bystander_recommends,
            id="reject-recommendation",
        ),
        pytest.param(
            offer_ownership_transfer,
            EM.ACTIVE,
            nothing,
            id="offer-ownership-transfer",
        ),
        # The Case Owner leaves only a case with no embargo in force
        # (CM-23-011).
        pytest.param(leave_case, EM.NONE, nothing, id="leave-case"),
        pytest.param(
            add_on_behalf_status,
            EM.ACTIVE,
            bystander_is_a_vendor,
            id="on-behalf-status",
        ),
        pytest.param(
            add_product_status,
            EM.ACTIVE,
            owner_is_a_vendor_of_the_item,
            id="product-status",
        ),
        pytest.param(
            offer_vulnerability_item,
            EM.ACTIVE,
            nothing,
            id="offer-vulnerability-item",
        ),
        pytest.param(
            offer_case_reference, EM.ACTIVE, nothing, id="offer-case-reference"
        ),
        pytest.param(
            offer_item_update,
            EM.ACTIVE,
            owner_is_a_vendor_of_the_item,
            id="offer-item-update",
        ),
        pytest.param(
            offer_product,
            EM.ACTIVE,
            owner_is_a_vendor_of_the_item,
            id="offer-product",
        ),
        pytest.param(
            offer_product_update,
            EM.ACTIVE,
            owner_is_a_vendor_of_the_item,
            id="offer-product-update",
        ),
        pytest.param(
            withdraw_ownership_transfer,
            EM.ACTIVE,
            ownership_transfer_offered,
            id="withdraw-ownership-transfer",
        ),
    ],
)
def test_the_owners_other_triggers_ask_the_case_manager_and_leave_its_copy_alone(
    trigger: OwnerTrigger, em_state: EM, setup: Setup
) -> None:
    """The Owner's case file is unchanged, and what the trigger sent is
    addressed to the CASE_MANAGER alone, which is the only actor that
    records the change (PCR-03-002, PCR-08-001).

    An embargo answer, an engage, a defer or a leave changes the Owner's own
    participant record once it is recorded; until the CASE_MANAGER's ledger
    entry for it arrives, the Owner's copy still shows the state before it.
    """
    net = owner_network(_case_id(trigger), em_state)
    setup(net)

    assert_the_owner_asks_the_case_manager(net, trigger)


@pytest.mark.spec("PCR-03-002")
@pytest.mark.parametrize(
    ("trigger", "reason"),
    [
        # The case owner ends an embargo by terminating it (MSM-07-036).
        pytest.param(withdraw_embargo, "case owner", id="withdraw-embargo"),
        # The case owner invites; it does not suggest (CM-17-007).
        pytest.param(suggest_actor, "Case Owner", id="suggest-actor"),
        # Only the CASE_MANAGER decides a content offer (CM-34-004).
        pytest.param(
            accept_content_offer, "CASE_MANAGER", id="accept-content-offer"
        ),
        pytest.param(
            reject_content_offer, "CASE_MANAGER", id="reject-content-offer"
        ),
    ],
)
def test_the_owners_refused_triggers_write_nothing(
    trigger: OwnerTrigger, reason: str
) -> None:
    """A case-changing trigger the case owner may not run is refused, and
    the Owner's case file and outbox are unchanged."""
    net = owner_network(_case_id(trigger))

    assert_the_owner_is_refused(net, trigger, reason)
