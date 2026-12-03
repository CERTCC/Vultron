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
    def test_embargo_event(self):
        obj = examples.embargo_event()
        self.assertIsInstance(obj, EmbargoEvent)

        self.assertIsNotNone(obj.id_)
        self.assertIsNotNone(obj.name)
        self.assertIsNotNone(obj.context)

        self.assertIsNotNone(obj.end_time)
        self.assertIsInstance(obj.end_time, datetime.datetime)
        self.assertIsNotNone(obj.end_time.tzinfo)

        if obj.start_time is not None:
            self.assertIsNotNone(obj.start_time)
            self.assertIsInstance(obj.start_time, datetime.datetime)
            self.assertIsNotNone(obj.start_time.tzinfo)
            self.assertLessEqual(obj.start_time, obj.end_time)

    def test_propose_embargo(self):
        activity = examples.propose_embargo()
        self.assertIsInstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()
        embargo = examples.embargo_event()

        self.assertIsInstance(activity, as_Invite)
        self.assertEqual(activity.type_, "Invite")

        self.assertEqual(activity.actor, vendor.id_)
        self.assertEqual(activity.object_, embargo)
        self.assertEqual(activity.context, case.id_)

    def test_accept_embargo(self):
        activity = examples.accept_embargo()
        self.assertIsInstance(activity, as_Activity)
        vendor = examples.vendor()
        proposal = examples.propose_embargo()

        self.assertIsInstance(activity, as_Accept)
        self.assertEqual(activity.type_, "Accept")

        self.assertEqual(activity.actor, vendor.id_)
        self.assertIsNotNone(activity.context)
        self.assertIsNotNone(activity.to)
        accepted_proposal = cast(as_Offer, activity.object_)
        self.assertEqual(accepted_proposal.id_, proposal.id_)

    def test_reject_embargo(self):
        activity = examples.reject_embargo()
        self.assertIsInstance(activity, as_Activity)
        vendor = examples.vendor()
        proposal = examples.propose_embargo()

        self.assertIsInstance(activity, as_Reject)
        self.assertEqual(activity.type_, "Reject")

        self.assertEqual(activity.actor, vendor.id_)
        self.assertIsNotNone(activity.context)
        self.assertIsNotNone(activity.to)
        rejected_proposal = cast(as_Offer, activity.object_)
        self.assertEqual(rejected_proposal.id_, proposal.id_)

    def _assert_owner_update(self, activity, status):
        """The owner's Update of the EmbargoEvent, its status set (ADR-0199)."""
        vendor = examples.vendor()
        case = examples.case()
        embargo = examples.embargo_event()

        self.assertIsInstance(activity, as_Update)
        self.assertEqual(activity.type_, "Update")
        self.assertEqual(activity.in_reply_to, examples.propose_embargo().id_)

        self.assertEqual(activity.actor, vendor.id_)
        self.assertEqual(activity.context, case.id_)
        self.assertIsNone(activity.target)
        self.assertEqual(activity.object_, embargo.with_register_state(status))

    def test_activate_embargo(self):
        """EA: the owner's Update setting the embargo ACTIVE (ADR-0199)."""
        self._assert_owner_update(
            examples.activate_embargo(), EmbargoRegisterStatus.ACTIVE
        )

    def test_reject_embargo_proposal(self):
        """ER: the owner's Update setting the embargo REJECTED (ADR-0199)."""
        self._assert_owner_update(
            examples.reject_embargo_proposal(), EmbargoRegisterStatus.REJECTED
        )

    def test_revision_decisions_name_the_revision_invite(self):
        """An owner decision on a revision names the revision's Invite (ADR-0199)."""
        revision = examples.propose_embargo_revision()
        for activity in (
            examples.activate_embargo_revision(),
            examples.reject_embargo_revision_proposal(),
        ):
            with self.subTest(type_=activity.type_):
                self.assertEqual(activity.in_reply_to, revision.id_)
                self.assertNotEqual(
                    activity.in_reply_to, examples.propose_embargo().id_
                )

    def test_announce_embargo(self):
        activity = examples.announce_embargo()
        self.assertIsInstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()
        embargo = examples.embargo_event(days=90)

        self.assertIsInstance(activity, as_Announce)
        self.assertEqual(activity.type_, "Announce")

        self.assertEqual(activity.actor, vendor.id_)
        self.assertEqual(activity.context, case.id_)
        self.assertEqual(activity.object_, embargo)
        self.assertIsNotNone(activity.to)

    def test_announce_embargo_termination(self):
        """The CASE_MANAGER's announcement after it applies a termination."""
        activity = examples.announce_embargo_termination()
        self.assertIsInstance(activity, as_Announce)

        self.assertEqual(activity.actor, examples.case_actor().id_)
        self.assertEqual(
            activity.to,
            [
                examples.vendor().id_,
                examples.coordinator().id_,
                examples.finder().id_,
            ],
        )
        self.assertEqual(activity.context, examples.case().id_)
        self.assertEqual(activity.object_, examples.embargo_event(90))

    def test_terminate_embargo(self):
        """The Case Owner's own Update ending the embargo (ADR-0203)."""
        activity = examples.terminate_embargo()
        self.assertIsInstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()

        self.assertIsInstance(activity, as_Update)
        self.assertEqual(activity.type_, "Update")

        self.assertEqual(activity.actor, vendor.id_)
        self.assertEqual(activity.context, case.id_)
        self.assertIsNone(activity.origin)
        self.assertIsNone(activity.target)
        # Extract the embargo from the returned activity rather than
        # recreating it independently to avoid flakiness from time-based
        # ID generation (BUG-FLAKY-1).
        embargo_raw = activity.object_
        self.assertIsNotNone(embargo_raw)
        self.assertIsInstance(embargo_raw, EmbargoEvent)
        embargo = cast(EmbargoEvent, embargo_raw)
        self.assertEqual(embargo.context, case.id_)
        self.assertEqual(embargo.status, EmbargoRegisterStatus.TERMINATED)
        assert embargo.termination is not None
        self.assertEqual(embargo.termination.caused_by, activity.id_)

    def test_relay_embargo_proposal(self):
        """The CASE_MANAGER's relay of a proposal to one participant."""
        activity = examples.relay_embargo_proposal()
        self.assertIsInstance(activity, as_Invite)
        case = examples.case()
        embargo = examples.embargo_event()

        self.assertEqual(activity.actor, examples.case_actor().id_)
        self.assertEqual(activity.attributed_to, examples.vendor().id_)
        self.assertEqual(activity.to, [examples.coordinator().id_])
        self.assertEqual(activity.context, case.id_)
        self.assertEqual(activity.object_, embargo)
        # The relay always carries the RSVP deadline the CASE_MANAGER
        # stamped, inside the embargo (CM-28-012, EP-07-006).
        assert activity.end_time is not None
        assert activity.published is not None
        self.assertGreater(activity.end_time, activity.published)
        self.assertLessEqual(activity.end_time, embargo.end_time)

    def test_notify_embargo_termination(self):
        """The CASE_MANAGER's termination notice to one participant."""
        activity = examples.notify_embargo_termination()
        self.assertIsInstance(activity, as_Update)
        case = examples.case()

        self.assertEqual(activity.actor, examples.case_actor().id_)
        # It credits no other actor, and follows the act that ended the
        # embargo, which its termination names (EMB-13-010).
        self.assertIsNone(activity.attributed_to)
        self.assertIsNotNone(activity.in_reply_to)
        self.assertNotEqual(activity.in_reply_to, activity.id_)
        self.assertEqual(activity.to, [examples.coordinator().id_])
        self.assertEqual(activity.context, case.id_)
        self.assertIsInstance(activity.object_, EmbargoEvent)
        termination = cast(EmbargoEvent, activity.object_).termination
        assert termination is not None
        self.assertEqual(termination.caused_by, activity.in_reply_to)


if __name__ == "__main__":
    unittest.main()
