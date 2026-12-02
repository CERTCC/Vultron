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
from typing import cast

import vultron.wire.as2.vocab.examples.vocab_examples as examples
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Create,
    as_Offer,
    as_Read,
    as_Reject,
    as_TentativeReject,
)
from vultron.wire.as2.vocab.base.objects.actors import (
    as_Actor,
    as_Organization,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)


class TestVocabActorExamples(unittest.TestCase):
    def test_finder(self) -> None:
        finder = examples.finder()
        assert isinstance(finder, as_Actor)

    def test_vendor(self) -> None:
        vendor = examples.vendor()
        assert isinstance(vendor, as_Actor)

    def test_coordinator(self) -> None:
        coordinator = examples.coordinator()
        assert isinstance(coordinator, as_Actor)

        assert hasattr(coordinator, "to_json")
        assert isinstance(coordinator, as_Organization)
        assert coordinator.name is not None
        assert "coordinator" in coordinator.name.lower()


class TestVocabReportExamples(unittest.TestCase):
    def test_report(self) -> None:
        report = examples.gen_report()
        assert isinstance(report, as_VulnerabilityReport)

        json = report.model_dump_json(exclude_none=True, by_alias=True)
        assert isinstance(json, str)

    def test_create_report(self) -> None:
        create_report = examples.create_report()
        assert isinstance(create_report, as_Activity)
        finder = examples.finder()
        report = examples.gen_report()

        assert isinstance(create_report, as_Create)
        assert create_report.type_ == "Create"
        assert create_report.actor == finder.id_
        assert create_report.object_ == report

    def test_submit_report(self) -> None:
        submit_report = examples.submit_report()
        assert isinstance(submit_report, as_Activity)
        finder = examples.finder()
        report = examples.gen_report()

        assert isinstance(submit_report, as_Offer)
        assert submit_report.type_ == "Offer"
        assert submit_report.actor == finder.id_
        assert submit_report.object_ == report

    def test_read_report(self) -> None:
        read_report = examples.read_report()
        assert isinstance(read_report, as_Activity)
        vendor = examples.vendor()
        report = examples.gen_report()

        assert isinstance(read_report, as_Read)
        assert read_report.type_ == "Read"
        assert read_report.actor == vendor.id_
        assert isinstance(read_report.object_, as_Offer)
        offer_obj = cast(as_Offer, read_report.object_)
        assert offer_obj.object_ == report

    def test_validate_report(self) -> None:
        activity = examples.validate_report(verbose=True)
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        finder = examples.finder()
        report = examples.gen_report()

        assert isinstance(activity, as_Accept)
        assert activity.type_ == "Accept"
        assert activity.actor == vendor

        offer = cast(as_Offer, activity.object_)
        assert offer.type_ == "Offer"
        assert offer.actor == finder

        report_ = cast(as_VulnerabilityReport, offer.object_)
        assert report == report_

    def test_invalidate_report(self) -> None:
        activity = examples.invalidate_report(verbose=True)
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        finder = examples.finder()
        report = examples.gen_report()

        assert isinstance(activity, as_TentativeReject)
        assert activity.type_ == "TentativeReject"
        assert activity.actor == vendor

        offer = cast(as_Offer, activity.object_)
        assert offer.type_ == "Offer"
        assert offer.actor == finder

        report_ = cast(as_VulnerabilityReport, offer.object_)
        assert report == report_

    def test_close_report(self) -> None:
        activity = examples.close_report(verbose=True)
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        finder = examples.finder()
        report = examples.gen_report()

        assert isinstance(activity, as_Reject)
        assert activity.type_ == "Reject"
        assert vendor == activity.actor

        offer = cast(as_Offer, activity.object_)
        assert offer.type_ == "Offer"
        assert offer.actor == finder

        report_ = cast(as_VulnerabilityReport, offer.object_)
        assert report == report_


if __name__ == "__main__":
    unittest.main()
