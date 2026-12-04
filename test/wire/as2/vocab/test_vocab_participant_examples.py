#  Copyright (c) 2024-2025 Carnegie Mellon University and Contributors.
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
import unittest
from collections.abc import Sequence
from typing import cast

import vultron.wire.as2.vocab.examples.vocab_examples as examples
from vultron.core.models._helpers import _as_id
from vultron.core.states.cs import CS_pxa, CS_vf
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.wire.as2.typed_reference import as_TypedReference
from vultron.wire.as2.vocab.activities.actor import _RecommendActorActivity
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Add,
    as_Announce,
    as_Invite,
    as_Offer,
    as_Reject,
    as_Remove,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import as_CaseParticipant
from vultron.wire.as2.vocab.objects.case_preview import as_CasePreview
from vultron.wire.as2.vocab.objects.case_status import (
    as_CaseStatus,
    as_ParticipantStatus,
)


class TestVocabParticipantExamples(unittest.TestCase):
    def test_case_participant(self) -> None:
        obj = examples.case_participant()
        assert isinstance(obj, as_CaseParticipant)

        assert obj.id_ is not None
        assert obj.name is not None
        assert obj.attributed_to is not None
        assert obj.context is not None

        assert isinstance(obj.participant_statuses, Sequence)
        assert len(obj.participant_statuses) >= 1
        for status in obj.participant_statuses:
            assert isinstance(status, as_ParticipantStatus)

    def test_add_participant_to_case(self) -> None:
        activity = examples.add_participant_to_case()
        assert isinstance(activity, as_Activity)
        case_actor = examples.case_actor()
        case = examples.case()
        coordinator = examples.coordinator()

        assert isinstance(activity, as_Add)
        assert activity.type_ == "Add"

        assert activity.actor == case_actor.id_
        assert activity.content is None
        assert activity.target == case.id_
        assert activity.context == case.id_
        participant = cast(as_CaseParticipant, activity.object_)
        assert participant.attributed_to == coordinator.id_
        assert participant.context == case.id_
        assert participant.name == coordinator.name

    def test_participant_status(self) -> None:
        obj = examples.participant_status()
        assert isinstance(obj, as_ParticipantStatus)

        assert obj.attributed_to is not None
        assert obj.context is not None

        assert obj.rm.state in RM
        if obj.vf is not None:
            assert obj.vf.state in CS_vf

        if obj.case_status is not None:
            assert isinstance(obj.case_status, as_CaseStatus)
            assert obj.case_status.em.state in EM
            assert obj.case_status.pxa.state in CS_pxa

    def test_add_status_to_participant(self) -> None:
        activity = examples.add_status_to_participant()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        status = examples.participant_status()

        assert isinstance(activity, as_Add)
        assert activity.type_ == "Add"

        assert activity.actor == vendor.id_
        # The participant's status history, with the case in context
        # (ADR-0204).
        assert (
            activity.target
            == "https://vultron.example/cases/1/participants/vendor/statuses"
        )
        assert activity.context == examples.case().id_
        # The status names its case, not the participant (HP-08-008).
        assert status.context == examples.case().id_
        assert activity.object_ == status

    def test_add_status_to_participant2(self) -> None:
        activity = examples.add_status_to_participant()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        status = examples.participant_status()

        assert isinstance(activity, as_Add)
        assert activity.type_ == "Add"

        assert activity.actor == vendor.id_
        assert activity.target is not None
        assert activity.object_ == status

    def test_rm_invite_to_case(self) -> None:
        activity = examples.rm_invite_to_case()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()
        coordinator = examples.coordinator()

        assert isinstance(activity, as_Invite)
        assert activity.type_ == "Invite"

        assert activity.actor == vendor.id_
        assert activity.target == coordinator
        reference = activity.object_
        assert isinstance(reference, as_TypedReference)
        assert reference.id_ == case.id_
        assert isinstance(reference.preview, as_CasePreview)
        assert activity.context == case.id_
        assert activity.to == coordinator.id_

    def test_accept_invite_to_case(self) -> None:
        activity = examples.accept_invite_to_case()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        coordinator = examples.coordinator()
        invite = examples.rm_invite_to_case()

        assert isinstance(activity, as_Accept)
        assert activity.type_ == "Accept"

        assert activity.actor == coordinator.id_
        accepted_invite = cast(as_Invite, activity.object_)
        assert accepted_invite.id_ == invite.id_
        assert activity.to == vendor.id_

    def test_reject_invite_to_case(self) -> None:
        activity = examples.reject_invite_to_case()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        coordinator = examples.coordinator()
        invite = examples.rm_invite_to_case()

        assert isinstance(activity, as_Reject)
        assert activity.type_ == "Reject"

        assert activity.actor == coordinator.id_
        rejected_invite = cast(as_Invite, activity.object_)
        assert rejected_invite.id_ == invite.id_
        assert activity.to == vendor.id_

    def test_invite_to_case(self) -> None:
        activity = examples.invite_to_case()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()
        coordinator = examples.coordinator()

        assert isinstance(activity, as_Invite)
        assert activity.type_ == "Invite"

        assert activity.actor == vendor.id_
        assert activity.target == coordinator
        reference = activity.object_
        assert isinstance(reference, as_TypedReference)
        assert reference.id_ == case.id_
        assert isinstance(reference.preview, as_CasePreview)
        assert activity.context == case.id_
        assert activity.to == coordinator.id_

    def test_recommend_actor(self) -> None:
        activity = examples.recommend_actor()
        assert isinstance(activity, as_Activity)
        case = examples.case()
        finder = examples.finder()
        coordinator = examples.coordinator()

        assert isinstance(activity, as_Offer)
        assert activity.type_ == "Offer"

        assert activity.actor == finder.id_
        assert activity.object_ == coordinator
        assert activity.target == case.id_
        assert activity.to == examples.case_actor().id_

    def test_accept_actor_recommendation(self) -> None:
        activity = examples.accept_actor_recommendation()
        assert isinstance(activity, as_Activity)
        case_actor = examples.case_actor()
        case = examples.case()
        finder = examples.finder()

        assert isinstance(activity, as_Accept)
        assert activity.type_ == "Accept"

        assert activity.actor == case_actor.id_
        assert activity.context == case.id_

        assert isinstance(activity.object_, _RecommendActorActivity)
        assert activity.target == case.id_
        assert activity.to == finder.id_

    def test_reject_actor_recommendation(self) -> None:
        activity = examples.reject_actor_recommendation()
        assert isinstance(activity, as_Activity)
        case_actor = examples.case_actor()
        case = examples.case()
        finder = examples.finder()

        assert isinstance(activity, as_Reject)
        assert activity.type_ == "Reject"

        assert activity.actor == case_actor.id_
        assert activity.context == case.id_

        assert isinstance(activity.object_, _RecommendActorActivity)
        assert activity.target == case.id_
        assert activity.to == finder.id_

    def test_case_actor(self) -> None:
        ca = examples.case_actor()
        assert isinstance(ca, as_Service)
        assert ca.id_ is not None
        assert ca.name is not None

    def test_offer_case_participant(self) -> None:
        activity = examples.offer_case_participant()
        assert isinstance(activity, as_Activity)
        ca = examples.case_actor()
        v = examples.vendor()
        coordinator = examples.coordinator()
        c = examples.case()

        assert isinstance(activity, as_Offer)
        assert activity.type_ == "Offer"

        # CaseActor sends the transformed offer to the Case Owner
        assert activity.actor == ca.id_
        assert activity.to == [v.id_]

        participant = cast(as_CaseParticipant, activity.object_)
        assert isinstance(participant, as_CaseParticipant)
        attr = participant.attributed_to
        attr_id = getattr(attr, "id_", None) or attr
        assert attr_id == coordinator.id_
        assert activity.target == c.id_
        assert activity.context == c.id_
        # CM-16-004: the forward answers the recommendation, so it names it
        # in inReplyTo and sets no origin.
        assert activity.in_reply_to is not None
        assert activity.origin is None

    def test_accept_case_participant_offer(self) -> None:
        activity = examples.accept_case_participant_offer()
        assert isinstance(activity, as_Activity)
        ca = examples.case_actor()
        v = examples.vendor()
        c = examples.case()

        assert isinstance(activity, as_Accept)
        assert activity.type_ == "Accept"

        # Case Owner accepts and sends back to CaseActor
        assert activity.actor == v.id_
        assert activity.to == [ca.id_]
        assert activity.target == c.id_
        assert activity.context == c.id_

        offer = cast(as_Offer, activity.object_)
        assert isinstance(offer, as_Offer)

    def test_reject_case_participant_offer(self) -> None:
        activity = examples.reject_case_participant_offer()
        assert isinstance(activity, as_Activity)
        ca = examples.case_actor()
        v = examples.vendor()
        c = examples.case()

        assert isinstance(activity, as_Reject)
        assert activity.type_ == "Reject"

        # Case Owner rejects and sends back to CaseActor
        assert activity.actor == v.id_
        assert activity.to == [ca.id_]
        assert activity.target == c.id_
        assert activity.context == c.id_

        offer = cast(as_Offer, activity.object_)
        assert isinstance(offer, as_Offer)

    def test_remove_participant_from_case(self) -> None:
        """The Owner's own act names the actor and the case it leaves."""
        activity = examples.remove_participant_from_case()
        vendor = examples.vendor()
        case = examples.case()
        coord_p = examples.coordinator_participant()

        assert isinstance(activity, as_Remove)
        assert activity.actor == vendor.id_
        assert activity.to == [examples.case_actor().id_]
        assert _as_id(activity.object_) == coord_p.attributed_to
        assert activity.origin == case.id_
        assert activity.target is None

    def test_reinstate_participant_in_case(self) -> None:
        activity = examples.reinstate_participant_in_case()
        coord_p = examples.coordinator_participant()

        assert isinstance(activity, as_Add)
        assert activity.actor == examples.vendor().id_
        assert _as_id(activity.object_) == coord_p.attributed_to
        assert activity.target == examples.case().id_

    def test_announce_participant_removal(self) -> None:
        """The CASE_MANAGER's Announce carries the Owner's act as received."""
        activity = examples.announce_participant_removal()
        removal = examples.remove_participant_from_case()

        assert isinstance(activity, as_Announce)
        assert activity.actor == examples.case_actor().id_
        assert _as_id(activity.object_) == removal.id_
        assert activity.in_reply_to == removal.id_
        assert activity.to == [examples.coordinator().id_]


if __name__ == "__main__":
    unittest.main()
