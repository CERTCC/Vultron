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

"""The one derivation of the recommend-actor roles key (CONCERN-1335)."""

import pytest

from vultron.core.behaviors.case.nodes.actor import (
    EvaluateDefaultRolesNode,
)
from vultron.core.behaviors.case.nodes.participant.roles import (
    suggested_roles_key,
)
from vultron.core.behaviors.case.nodes.suggest_actor import (
    EmitOfferCaseParticipantToOwnerNode,
)
from vultron.core.behaviors.case.nodes.suggest_actor.recorded_offer import (
    recorded_offer_answer_key,
)
from vultron.core.models.activity_ids import derived_object_id


@pytest.mark.parametrize(
    "recommendation_id",
    ["https://example.org/activities/offer-1", "urn:uuid:abc"],
)
def test_key_is_scoped_by_the_whole_id(recommendation_id: str) -> None:
    """``suggested_roles_`` plus a hash of the whole id: no ``/``, no raw URI."""
    key = suggested_roles_key(recommendation_id)

    assert key == f"suggested_roles_{derived_object_id(recommendation_id)}"
    assert "/" not in key
    assert recommendation_id not in key


@pytest.mark.spec("MV-05-002")
@pytest.mark.spec("BTND-03-004")
def test_two_offers_whose_ids_end_alike_get_two_keys() -> None:
    """Concurrent recommendations from two hosts keep their roles apart.

    Both Offer ids end in ``/activities/1``; ids are opaque, so a shared
    last segment shares no key.
    """
    first = "https://a.example/activities/1"
    second = "https://b.example/activities/1"

    assert suggested_roles_key(first) != suggested_roles_key(second)
    assert recorded_offer_answer_key(first) != recorded_offer_answer_key(
        second
    )


def test_the_writer_and_the_offer_reader_agree_on_the_key() -> None:
    offer_id = "https://example.org/activities/offer-2"
    writer = EvaluateDefaultRolesNode(
        suggested_actor_id="https://example.org/actors/v",
        case_id="https://example.org/cases/c",
        recommendation_id=offer_id,
    )
    reader = EmitOfferCaseParticipantToOwnerNode(
        recommendation_id=offer_id,
        recommender_id="https://example.org/actors/r",
        recommended_id="https://example.org/actors/v",
        case_id="https://example.org/cases/c",
    )
    assert writer._roles_key == suggested_roles_key(offer_id)
    assert reader.bound_port_remappings()["suggested_roles"] == (
        f"/{suggested_roles_key(offer_id)}"
    )
