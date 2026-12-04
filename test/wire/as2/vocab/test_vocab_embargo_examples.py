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
import datetime
import unittest
from typing import cast

import vultron.wire.as2.vocab.examples.vocab_examples as examples
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.states.embargo_register import EmbargoRegisterStatus
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Announce,
    as_Invite,
    as_Offer,
    as_Reject,
    as_Update,
)


class TestVocabEmbargoExamples(unittest.TestCase):
    def test_embargo_event(self) -> None:
        obj = examples.embargo_event()
        assert isinstance(obj, EmbargoEvent)

        assert obj.id_ is not None
        assert obj.name is not None
        assert obj.context is not None

        assert obj.end_time is not None
        assert isinstance(obj.end_time, datetime.datetime)
        assert obj.end_time.tzinfo is not None

        if obj.start_time is not None:
            assert obj.start_time is not None
            assert isinstance(obj.start_time, datetime.datetime)
            assert obj.start_time.tzinfo is not None
            assert obj.start_time <= obj.end_time

    def test_propose_embargo(self) -> None:
        activity = examples.propose_embargo()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()
        embargo = examples.embargo_event()

        assert isinstance(activity, as_Invite)
        assert activity.type_ == "Invite"

        assert activity.actor == vendor.id_
        assert activity.object_ == embargo
        assert activity.context == case.id_

    def test_accept_embargo(self) -> None:
        activity = examples.accept_embargo()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        proposal = examples.propose_embargo()

        assert isinstance(activity, as_Accept)
        assert activity.type_ == "Accept"

        assert activity.actor == vendor.id_
        assert activity.context is not None
        assert activity.to is not None
        accepted_proposal = cast(as_Offer, activity.object_)
        assert accepted_proposal.id_ == proposal.id_

    def test_reject_embargo(self) -> None:
        activity = examples.reject_embargo()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        proposal = examples.propose_embargo()

        assert isinstance(activity, as_Reject)
        assert activity.type_ == "Reject"

        assert activity.actor == vendor.id_
        assert activity.context is not None
        assert activity.to is not None
        rejected_proposal = cast(as_Offer, activity.object_)
        assert rejected_proposal.id_ == proposal.id_

    def _assert_owner_update(
        self, activity: as_Activity, status: EmbargoRegisterStatus
    ) -> None:
        """The owner's Update of the EmbargoEvent, its status set (ADR-0199)."""
        vendor = examples.vendor()
        case = examples.case()
        embargo = examples.embargo_event()

        assert isinstance(activity, as_Update)
        assert activity.type_ == "Update"
        assert activity.in_reply_to == examples.propose_embargo().id_

        assert activity.actor == vendor.id_
        assert activity.context == case.id_
        assert activity.target is None
        assert activity.object_ == embargo.with_register_state(status)

    def test_activate_embargo(self) -> None:
        """EA: the owner's Update setting the embargo ACTIVE (ADR-0199)."""
        self._assert_owner_update(
            examples.activate_embargo(), EmbargoRegisterStatus.ACTIVE
        )

    def test_reject_embargo_proposal(self) -> None:
        """ER: the owner's Update setting the embargo REJECTED (ADR-0199)."""
        self._assert_owner_update(
            examples.reject_embargo_proposal(), EmbargoRegisterStatus.REJECTED
        )

    def test_revision_decisions_name_the_revision_invite(self) -> None:
        """An owner decision on a revision names the revision's Invite (ADR-0199)."""
        revision = examples.propose_embargo_revision()
        for activity in (
            examples.activate_embargo_revision(),
            examples.reject_embargo_revision_proposal(),
        ):
            with self.subTest(type_=activity.type_):
                assert activity.in_reply_to == revision.id_
                assert activity.in_reply_to != examples.propose_embargo().id_

    def test_announce_embargo(self) -> None:
        activity = examples.announce_embargo()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()
        embargo = examples.embargo_event(days=90)

        assert isinstance(activity, as_Announce)
        assert activity.type_ == "Announce"

        assert activity.actor == vendor.id_
        assert activity.context == case.id_
        assert activity.object_ == embargo
        assert activity.to is not None

    def test_announce_embargo_termination(self) -> None:
        """The CASE_MANAGER's announcement after it applies a termination."""
        activity = examples.announce_embargo_termination()
        assert isinstance(activity, as_Announce)

        assert activity.actor == examples.case_actor().id_
        assert activity.to == [
            examples.vendor().id_,
            examples.coordinator().id_,
            examples.finder().id_,
        ]
        assert activity.context == examples.case().id_
        assert activity.object_ == examples.embargo_event(90)

    def test_terminate_embargo(self) -> None:
        """The Case Owner's own Update ending the embargo (ADR-0203)."""
        activity = examples.terminate_embargo()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()

        assert isinstance(activity, as_Update)
        assert activity.type_ == "Update"

        assert activity.actor == vendor.id_
        assert activity.context == case.id_
        assert activity.origin is None
        assert activity.target is None
        # Extract the embargo from the returned activity rather than
        # recreating it independently to avoid flakiness from time-based
        # ID generation (BUG-FLAKY-1).
        embargo_raw = activity.object_
        assert embargo_raw is not None
        assert isinstance(embargo_raw, EmbargoEvent)
        embargo = cast(EmbargoEvent, embargo_raw)
        assert embargo.context == case.id_
        assert embargo.status == EmbargoRegisterStatus.TERMINATED
        assert embargo.termination is not None
        assert embargo.termination.caused_by == activity.id_

    def test_relay_embargo_proposal(self) -> None:
        """The CASE_MANAGER's relay of a proposal to one participant."""
        activity = examples.relay_embargo_proposal()
        assert isinstance(activity, as_Invite)
        case = examples.case()
        embargo = examples.embargo_event()

        assert activity.actor == examples.case_actor().id_
        assert activity.attributed_to == examples.vendor().id_
        assert activity.to == [examples.coordinator().id_]
        assert activity.context == case.id_
        assert activity.object_ == embargo
        # The relay always carries the RSVP deadline the CASE_MANAGER
        # stamped, inside the embargo (CM-28-012, EP-07-006).
        assert activity.end_time is not None
        assert activity.published is not None
        assert activity.end_time > activity.published
        assert activity.end_time <= embargo.end_time

    def test_notify_embargo_termination(self) -> None:
        """The CASE_MANAGER's termination notice to one participant."""
        activity = examples.notify_embargo_termination()
        assert isinstance(activity, as_Update)
        case = examples.case()

        assert activity.actor == examples.case_actor().id_
        # It credits no other actor, and follows the act that ended the
        # embargo, which its termination names (EMB-13-010).
        assert activity.attributed_to is None
        assert activity.in_reply_to is not None
        assert activity.in_reply_to != activity.id_
        assert activity.to == [examples.coordinator().id_]
        assert activity.context == case.id_
        assert isinstance(activity.object_, EmbargoEvent)
        termination = cast(EmbargoEvent, activity.object_).termination
        assert termination is not None
        assert termination.caused_by == activity.in_reply_to


if __name__ == "__main__":
    unittest.main()
