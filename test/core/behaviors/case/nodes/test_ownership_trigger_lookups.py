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
"""The lookups the ownership-transfer triggers run first (BT-25-009).

The use-case tests run them inside their triggers; these run each node
alone, so a declaration or a branch is pinned where it lives.
"""

import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.case_manager import (
    CASE_MANAGER_ID,
    make_case_with_case_manager,
)
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import authored_at, with_times
from test.support.received import archive_received
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.act_keys import CASE_ID, OFFER_ID, TRANSFEREE_ID
from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.case.nodes.ownership_trigger_lookups import (
    FindOwnOwnershipOfferCaseNode,
    FindReceivedOwnershipOfferCaseNode,
    RequireOfferableTransfereeNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.errors import VultronNotFoundError, VultronValidationError
from vultron.wire.as2.factories.case import (
    offer_case_ownership_transfer_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

ACTOR_ID = "https://example.org/actors/vendor"
TRANSFEREE = "https://example.org/actors/transferee"


def _offer(case: VulnerabilityCase, actor: str, to: str) -> as_Offer:
    """An ``Offer(VulnerabilityCase)`` of *case* from *actor* to *to*."""
    return offer_case_ownership_transfer_activity(
        case=as_VulnerabilityCase.model_validate(
            with_times(
                as_VulnerabilityCase,
                {
                    "attributed_to": CASE_OWNER_ID,
                    "id": case.id_,
                    "name": case.name,
                },
            )
        ),
        target=TRANSFEREE,
        actor=actor,
        to=[to],
        at=authored_at(),
    )


@pytest.fixture
def case(bt_scenario: BTTestScenario) -> VulnerabilityCase:
    return make_case_with_case_manager(bt_scenario.dl)


# ---------------------------------------------------------------------------
# Declarations (BT-25-007, BT-25-011)
# ---------------------------------------------------------------------------


@pytest.mark.spec("BT-25-011")
def test_the_transferee_check_is_seeded_its_transferee() -> None:
    assert RequireOfferableTransfereeNode.SEEDED == (TRANSFEREE_ID,)
    assert RequireOfferableTransfereeNode.READS == (CASE_ID, TRANSFEREE_ID)
    assert RequireOfferableTransfereeNode.PUBLISHED == ()


@pytest.mark.spec("BT-25-011")
@pytest.mark.parametrize(
    "node", [FindReceivedOwnershipOfferCaseNode, FindOwnOwnershipOfferCaseNode]
)
def test_an_offer_lookup_is_seeded_the_offer_and_publishes_its_case(
    node: type[FindReceivedOwnershipOfferCaseNode],
) -> None:
    assert node.SEEDED == (OFFER_ID,)
    assert node.PUBLISHED == (CASE_ID,)
    assert "trigger_activity_factory" in node.INPUT_PORTS


# ---------------------------------------------------------------------------
# RequireOfferableTransfereeNode
# ---------------------------------------------------------------------------


@pytest.mark.spec("CM-21-026")
def test_the_case_manager_is_not_an_offerable_transferee(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireOfferableTransfereeNode(out),
        case_id=case.id_,
        transferee_id=CASE_MANAGER_ID,
    )
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert "the case's CASE_MANAGER" in str(out["error"])
    assert "CM-21-026" in str(out["error"])


@pytest.mark.spec("CM-21-021")
def test_a_transferee_off_the_roster_is_refused(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    out: dict[str, object] = {}
    result = bt_scenario.run(
        RequireOfferableTransfereeNode(out),
        case_id=case.id_,
        transferee_id=TRANSFEREE,
    )
    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronValidationError)
    assert "is not a participant of the case" in str(out["error"])
    assert "CM-21-021" in str(out["error"])


# ---------------------------------------------------------------------------
# FindReceivedOwnershipOfferCaseNode
# ---------------------------------------------------------------------------


@pytest.mark.spec("BT-25-009")
def test_a_received_offer_publishes_its_case(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    offer = _offer(case, CASE_MANAGER_ID, ACTOR_ID)
    archive_received(bt_scenario.dl, offer)
    out: dict[str, object] = {}

    result, published = bt_scenario.run_capturing(
        FindReceivedOwnershipOfferCaseNode(out),
        CASE_ID.name,
        offer_id=offer.id_,
    )

    bt_scenario.assert_success(result)
    assert published == case.id_
    assert "error" not in out


@pytest.mark.spec("BT-25-009")
def test_an_offer_never_received_is_not_found(
    bt_scenario: BTTestScenario,
) -> None:
    missing = "https://example.org/activities/never-received"
    out: dict[str, object] = {}

    result = bt_scenario.run(
        FindReceivedOwnershipOfferCaseNode(out), offer_id=missing
    )

    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronNotFoundError)
    assert missing in str(out["error"])


@pytest.mark.spec("BT-25-009")
def test_a_run_with_no_trigger_port_is_a_wiring_fault(
    bt_scenario: BTTestScenario,
) -> None:
    """A run that carries no loader is a composition fault, not a refusal."""
    bt_scenario.bridge = BTBridge(
        datalayer=bt_scenario.dl,
        is_leader=lambda: True,
        wire_render_port=As2WireRenderAdapter(),
        sync_port=SyncActivityAdapter(bt_scenario.dl),
    )
    out: dict[str, object] = {}

    result = bt_scenario.run(
        FindReceivedOwnershipOfferCaseNode(out),
        offer_id="https://example.org/activities/any",
    )

    assert result.internal_error
    assert "trigger_activity_factory not available" in " ".join(
        result.errors or []
    )
    assert "error" not in out


# ---------------------------------------------------------------------------
# FindOwnOwnershipOfferCaseNode
# ---------------------------------------------------------------------------


@pytest.mark.spec("BT-25-009")
def test_the_owners_own_offer_publishes_its_case(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    offer = _offer(case, ACTOR_ID, CASE_MANAGER_ID)
    bt_scenario.dl.create(offer)
    out: dict[str, object] = {}

    result, published = bt_scenario.run_capturing(
        FindOwnOwnershipOfferCaseNode(out), CASE_ID.name, offer_id=offer.id_
    )

    bt_scenario.assert_success(result)
    assert published == case.id_


@pytest.mark.spec("BT-25-009")
def test_an_offer_another_actor_sent_is_not_the_owners_own(
    bt_scenario: BTTestScenario, case: VulnerabilityCase
) -> None:
    offer = _offer(case, CASE_MANAGER_ID, ACTOR_ID)
    bt_scenario.dl.create(offer)
    out: dict[str, object] = {}

    result = bt_scenario.run(
        FindOwnOwnershipOfferCaseNode(out), offer_id=offer.id_
    )

    bt_scenario.assert_failure(result)
    assert isinstance(out["error"], VultronNotFoundError)
    assert "this actor sent" in str(out["error"])
