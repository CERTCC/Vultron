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
"""
Per-function unit tests for the six actor vocab example functions in
``vultron.wire.as2.vocab.examples.actor``.

Each test asserts:
- Return type matches the declared return annotation.
- ``actor`` field is set to the expected actor ID.
- ``to`` field is set to the expected recipient(s).
- ``object_`` references the expected actor or as_CaseParticipant.
"""

import unittest
from typing import cast

from vultron.wire.as2.vocab.activities.actor import (
    _OfferCaseParticipantActivity,
    _RecommendActorActivity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Invite,
    as_Offer,
    as_Reject,
)
from vultron.wire.as2.vocab.examples._base import (
    _CASE_ACTOR,
    _COORDINATOR,
    case,
    case_actor,
    finder,
    vendor,
)
from vultron.wire.as2.vocab.examples.actor import (
    accept_actor_recommendation,
    accept_case_participant_offer,
    offer_case_participant,
    owner_invite_actor_to_case,
    recommend_actor,
    reject_actor_recommendation,
    reject_case_participant_offer,
)
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant


class TestRecommendActor(unittest.TestCase):
    def setUp(self) -> None:
        self.activity = recommend_actor()
        self.finder = finder()
        self.vendor = vendor()
        self.coordinator = _COORDINATOR
        self.case = case()

    def test_return_type(self) -> None:
        assert isinstance(self.activity, as_Offer)

    def test_actor_is_finder(self) -> None:
        assert self.activity.actor == self.finder.id_

    def test_to_is_the_case_manager(self) -> None:
        assert self.activity.to == _CASE_ACTOR.id_

    def test_object_is_recommended_actor(self) -> None:
        assert self.activity.object_ == self.coordinator

    def test_target_is_case(self) -> None:
        assert self.activity.target == self.case.id_


class TestOwnerInviteActorToCase(unittest.TestCase):
    """The Case Owner's own Invite to the CASE_MANAGER (CM-17-007, ADR-0199)."""

    def setUp(self) -> None:
        self.activity = owner_invite_actor_to_case()

    def test_wire_form_is_the_stub_invite(self) -> None:
        assert isinstance(self.activity, as_Invite)

    def test_sent_by_the_case_owner_to_the_case_manager(self) -> None:
        assert self.activity.actor == vendor().id_
        assert self.activity.to == _CASE_ACTOR.id_

    def test_names_the_case_and_the_invitee(self) -> None:
        invited_to = self.activity.object_
        invitee = self.activity.target
        assert invited_to is not None
        assert not isinstance(invited_to, str)
        assert invitee is not None
        assert not isinstance(invitee, str)
        assert invited_to.id_ == case().id_
        assert invitee.id_ == _COORDINATOR.id_

    def test_carries_the_offered_roles(self) -> None:
        assert self.activity.roles == ["coordinator"]


class TestAcceptActorRecommendation(unittest.TestCase):
    def setUp(self) -> None:
        self.activity = accept_actor_recommendation()
        self.case_actor = case_actor()
        self.finder = finder()
        self.case = case()

    def test_return_type(self) -> None:
        assert isinstance(self.activity, as_Accept)

    def test_actor_is_case_manager(self) -> None:
        """Only the CASE_MANAGER answers a recommendation (CM-16-006/007)."""
        assert self.activity.actor == self.case_actor.id_

    def test_to_is_finder(self) -> None:
        assert self.activity.to == self.finder.id_

    def test_in_reply_to_is_the_recommendation(self) -> None:
        recommendation = cast(_RecommendActorActivity, self.activity.object_)
        assert self.activity.in_reply_to == recommendation.id_

    def test_object_is_recommendation_offer(self) -> None:
        assert isinstance(self.activity.object_, _RecommendActorActivity)

    def test_target_is_case(self) -> None:
        assert self.activity.target == self.case.id_


class TestRejectActorRecommendation(unittest.TestCase):
    def setUp(self) -> None:
        self.activity = reject_actor_recommendation()
        self.case_actor = case_actor()
        self.finder = finder()
        self.case = case()

    def test_return_type(self) -> None:
        assert isinstance(self.activity, as_Reject)

    def test_actor_is_case_manager(self) -> None:
        """Only the CASE_MANAGER answers a recommendation (CM-16-006/007)."""
        assert self.activity.actor == self.case_actor.id_

    def test_to_is_finder(self) -> None:
        assert self.activity.to == self.finder.id_

    def test_in_reply_to_is_the_recommendation(self) -> None:
        recommendation = cast(_RecommendActorActivity, self.activity.object_)
        assert self.activity.in_reply_to == recommendation.id_

    def test_object_is_recommendation_offer(self) -> None:
        assert isinstance(self.activity.object_, _RecommendActorActivity)

    def test_target_is_case(self) -> None:
        assert self.activity.target == self.case.id_


class TestOfferCaseParticipant(unittest.TestCase):
    def setUp(self) -> None:
        self.activity = offer_case_participant()
        self.case_actor = _CASE_ACTOR
        self.vendor = vendor()
        self.coordinator = _COORDINATOR
        self.case = case()

    def test_return_type(self) -> None:
        assert isinstance(self.activity, as_Offer)

    def test_actor_is_case_actor(self) -> None:
        assert self.activity.actor == self.case_actor.id_

    def test_to_is_vendor(self) -> None:
        assert self.activity.to == [self.vendor.id_]

    def test_object_is_case_participant(self) -> None:
        participant = cast(as_CaseParticipant, self.activity.object_)
        assert isinstance(participant, as_CaseParticipant)

    def test_participant_attributed_to_coordinator(self) -> None:
        participant = cast(as_CaseParticipant, self.activity.object_)
        attr = participant.attributed_to
        attr_id = getattr(attr, "id_", None) or attr
        assert attr_id == self.coordinator.id_

    def test_target_is_case(self) -> None:
        assert self.activity.target == self.case.id_

    def test_in_reply_to_names_the_recommendation_not_origin(self) -> None:
        # CM-16-004: the forward answers the recommender's Offer(Actor).
        assert self.activity.in_reply_to is not None
        assert self.activity.origin is None


class TestAcceptCaseParticipantOffer(unittest.TestCase):
    def setUp(self) -> None:
        self.activity = accept_case_participant_offer()
        self.vendor = vendor()
        self.case_actor = _CASE_ACTOR
        self.case = case()

    def test_return_type(self) -> None:
        assert isinstance(self.activity, as_Accept)

    def test_actor_is_vendor(self) -> None:
        assert self.activity.actor == self.vendor.id_

    def test_to_is_case_actor(self) -> None:
        assert self.activity.to == [self.case_actor.id_]

    def test_object_is_case_participant_offer(self) -> None:
        assert isinstance(self.activity.object_, _OfferCaseParticipantActivity)

    def test_target_is_case(self) -> None:
        assert self.activity.target == self.case.id_


class TestRejectCaseParticipantOffer(unittest.TestCase):
    def setUp(self) -> None:
        self.activity = reject_case_participant_offer()
        self.vendor = vendor()
        self.case_actor = _CASE_ACTOR
        self.case = case()

    def test_return_type(self) -> None:
        assert isinstance(self.activity, as_Reject)

    def test_actor_is_vendor(self) -> None:
        assert self.activity.actor == self.vendor.id_

    def test_to_is_case_actor(self) -> None:
        assert self.activity.to == [self.case_actor.id_]

    def test_object_is_case_participant_offer(self) -> None:
        assert isinstance(self.activity.object_, _OfferCaseParticipantActivity)

    def test_target_is_case(self) -> None:
        assert self.activity.target == self.case.id_


if __name__ == "__main__":
    unittest.main()
