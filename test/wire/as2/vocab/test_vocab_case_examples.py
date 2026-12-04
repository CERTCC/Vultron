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
import re
import unittest
from itertools import pairwise
from typing import cast

import pytest

import vultron.wire.as2.vocab.examples.vocab_examples as examples
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.wire.as2.typed_reference import case_reference
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Add,
    as_Announce,
    as_Create,
    as_Ignore,
    as_Join,
    as_Leave,
    as_Offer,
    as_Reject,
    as_Update,
)
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.base.objects.object_types import as_Note
from vultron.wire.as2.vocab.objects.case_status import as_CaseStatus
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)


class TestVocabCaseObjectExamples(unittest.TestCase):
    def test_case(self) -> None:
        case = examples.case()
        assert isinstance(case, as_VulnerabilityCase)

        json = case.model_dump_json(exclude_none=True, by_alias=True)
        assert isinstance(json, str)

    def test_case_has_genesis_hash(self) -> None:
        case = examples.case()
        assert isinstance(case, as_VulnerabilityCase)
        assert case.genesis_hash, (
            "examples.case() genesis_hash must be non-empty (CLP-08-003)"
        )

    def test_case_fresh_id_has_genesis_hash(self) -> None:
        case = examples.case(fresh_id=True)
        assert isinstance(case, as_VulnerabilityCase)
        assert case.genesis_hash, (
            "examples.case(fresh_id=True) genesis_hash must be non-empty (CLP-08-003)"
        )

    def test_create_case(self) -> None:
        create_case = examples.create_case()
        assert isinstance(create_case, as_Activity)
        vendor = examples.vendor()
        report = examples.gen_report()

        assert isinstance(create_case, as_Create)
        assert create_case.type_ == "Create"
        assert create_case.actor == vendor.id_

        case_from_activity = cast(as_VulnerabilityCase, create_case.object_)
        # Each call to create_case() uses a fresh random-ID case, so we assert
        # the id is non-empty rather than equal to the shared singleton.
        assert case_from_activity.id_
        # The example carries the report inline too, a prototype choice: the
        # protocol lets a bootstrap name the report its receiver offered by
        # id (CBT-01-007), but an example an implementer copies shows the
        # report in full (AKM-02-004).
        carried_report = case_from_activity.vulnerability_reports[0]
        assert isinstance(carried_report, as_VulnerabilityReport)
        assert cast(as_VulnerabilityReport, carried_report).id_ == report.id_
        # Inline participants, not bare URIs: CBT-01-007 requires them inline
        # here, and use_cases/received/case/create.py refuses one.
        # The as-delivered change asserted ``str`` to match an example that had
        # been switched to IDs in order to dodge a validation failure.
        assert len(case_from_activity.case_participants) > 0
        assert isinstance(
            case_from_activity.case_participants[0], CaseParticipant
        )

    def test_create_case_multiple_calls_do_not_raise(self) -> None:
        # Regression: create_case() must not raise VultronValidationError when
        # called more than once in the same process (issue #1328 — shared
        # _CASE singleton was mutated, causing add_participant to fail on the
        # second call).
        examples.create_case()
        examples.create_case()
        examples.create_case()

    def test_add_report_to_case(self) -> None:
        add_report_to_case = examples.add_report_to_case()
        assert isinstance(add_report_to_case, as_Activity)
        vendor = examples.vendor()
        case = examples.case()
        report = examples.gen_report()

        assert isinstance(add_report_to_case, as_Add)
        assert add_report_to_case.type_ == "Add"
        assert add_report_to_case.actor == vendor.id_
        assert add_report_to_case.object_ == report
        assert add_report_to_case.target == case.id_


class TestVocabCaseLifecycleExamples(unittest.TestCase):
    def test_engage_case(self) -> None:
        activity = examples.engage_case()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()

        assert isinstance(activity, as_Join)
        assert activity.type_ == "Join"

        assert activity.actor == vendor.id_
        # The act names the case by typed reference (ADR-0165).
        assert activity.object_ == case_reference(case.id_)

    def test_close_case(self) -> None:
        activity = examples.close_case()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()

        assert isinstance(activity, as_Leave)
        assert activity.type_ == "Leave"

        assert activity.actor == vendor.id_
        # The act names the case by typed reference (ADR-0165).
        assert activity.object_ == case_reference(case.id_)

    def test_defer_case(self) -> None:
        activity = examples.defer_case()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()

        assert isinstance(activity, as_Ignore)
        assert activity.type_ == "Ignore"

        assert activity.actor == vendor.id_
        # The act names the case by typed reference (ADR-0165).
        assert activity.object_ == case_reference(case.id_)

    def test_reengage_case(self) -> None:
        activity = examples.reengage_case()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        case = examples.case()

        assert isinstance(activity, as_Join)
        assert activity.type_ == "Join"

        assert activity.actor == vendor.id_
        # The act names the case by typed reference (ADR-0165).
        assert activity.object_ == case_reference(case.id_)

    def test_update_case(self) -> None:
        activity = examples.update_case()
        assert isinstance(activity, as_Activity)
        case_actor = examples.case_actor()
        case = examples.case()

        assert isinstance(activity, as_Update)
        assert activity.type_ == "Update"

        assert activity.actor == case_actor.id_
        assert activity.object_ == case
        assert activity.content is None


class TestVocabCaseNoteExamples(unittest.TestCase):
    def test_note(self) -> None:
        note = examples.note()
        assert isinstance(note, as_Note)

        assert hasattr(note, "to_json")
        assert note.content is not None
        assert "This is a note" in note.content

    def test_add_note_to_case(self) -> None:
        activity = examples.add_note_to_case()
        assert isinstance(activity, as_Activity)
        finder = examples.finder()
        case = examples.case()
        note = examples.note()

        assert isinstance(activity, as_Add)
        assert activity.type_ == "Add"

        assert activity.actor == finder.id_
        assert activity.target == case.id_

        add_note = cast(as_Note, activity.object_)
        assert add_note.context == case.id_
        assert add_note.content == note.content


class TestVocabCaseOwnershipExamples(unittest.TestCase):
    def test_propose_case_ownership_transfer(self) -> None:
        """The owner's own Offer of the case, sent to the CASE_MANAGER alone
        (ADR-0199)."""
        activity = examples.propose_case_ownership_transfer()
        vendor = examples.vendor()
        coordinator = examples.coordinator()
        case = examples.case()

        assert isinstance(activity, as_Offer)
        assert activity.actor == vendor.id_
        assert activity.context == case.id_
        assert activity.to == [examples.case_actor().id_]
        assert isinstance(activity.target, as_Actor)
        assert cast(as_Actor, activity.target).id_ == coordinator.id_
        assert activity.object_ == case_reference(case.id_)
        # The Owner's Offer is its own: it credits and answers nobody.
        assert activity.attributed_to is None
        assert activity.in_reply_to is None

    def test_offer_case_ownership_transfer(self) -> None:
        activity = examples.offer_case_ownership_transfer()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()
        coordinator = examples.coordinator()
        case = examples.case()

        assert isinstance(activity, as_Offer)
        assert activity.type_ == "Offer"

        # The CASE_MANAGER makes the Offer on the owner's behalf (CM-24-001,
        # CM-24-002, ADR-0148).
        assert activity.actor == examples.case_actor().id_
        assert activity.attributed_to == vendor.id_
        # DL-08-003: the transferee travels inline, not as a bare id.
        assert isinstance(activity.target, as_Actor)
        assert cast(as_Actor, activity.target).id_ == coordinator.id_

        # The Offer names the case by typed reference (ADR-0165).
        assert activity.object_ == case_reference(case.id_)

    def test_accept_case_ownership_transfer(self) -> None:
        activity = examples.accept_case_ownership_transfer()
        assert isinstance(activity, as_Activity)
        coordinator = examples.coordinator()

        assert isinstance(activity, as_Accept)
        assert activity.type_ == "Accept"

        assert activity.actor == coordinator.id_
        assert isinstance(activity.object_, as_Offer)

    def test_reject_case_ownership_transfer(self) -> None:
        activity = examples.reject_case_ownership_transfer()
        assert isinstance(activity, as_Activity)
        coordinator = examples.coordinator()

        assert isinstance(activity, as_Reject)
        assert activity.type_ == "Reject"

        assert activity.actor == coordinator.id_
        assert isinstance(activity.object_, as_Offer)

    def test_undo_case_ownership_transfer(self) -> None:
        activity = examples.undo_case_ownership_transfer()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()

        assert activity.type_ == "Undo"
        # The owner withdraws its own Offer (CM-21-036, ADR-0199).
        assert activity.actor == vendor.id_
        owner_offer = activity.object_
        assert isinstance(owner_offer, as_Offer)
        assert owner_offer.actor == vendor.id_
        assert owner_offer.object_ == case_reference(examples.case().id_)

    def test_announce_case(self) -> None:
        activity = examples.announce_case()
        assert isinstance(activity, as_Activity)
        vendor = examples.vendor()

        assert isinstance(activity, as_Announce)
        assert activity.type_ == "Announce"
        assert activity.actor == vendor.id_
        assert isinstance(activity.object_, as_VulnerabilityCase)


class TestVocabCaseStatusExamples(unittest.TestCase):
    def test_case_status(self) -> None:
        obj = examples.case_status()
        assert isinstance(obj, as_CaseStatus)
        assert obj.em.state in EM
        assert obj.pxa.state in CS_pxa

    def test_case_status_published_rises_with_its_number(self) -> None:
        # The examples show a history the CASE_MANAGER appended (CM-29-005),
        # and an authored status carries no ``updated`` (CM-29-006).
        statuses = [examples.case_status(number=n) for n in range(1, 8)]
        for earlier, later in pairwise(statuses):
            assert earlier.published < later.published
        for status in statuses:
            assert status.updated is None

    def test_add_case_status_to_case(self) -> None:
        activity = examples.add_status_to_case()
        assert isinstance(activity, as_Activity)
        # Only the CASE_MANAGER sends it, to a participant (RSH-04-005).
        case_actor = examples.case_actor()
        finder = examples.finder()
        case = examples.case()
        status = examples.case_status()

        assert isinstance(activity, as_Add)
        assert activity.type_ == "Add"

        assert activity.actor == case_actor.id_
        assert activity.to == [finder.id_]
        # The case's status history, with the case in context (ADR-0204).
        assert activity.target == f"{case.id_}/statuses"
        assert activity.context == case.id_
        assert activity.object_ == status


class TestCaseKwargsOverlapGuard(unittest.TestCase):
    def test_case_kwargs_overlap_name_raises_value_error(self) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape(
                "kwargs must not override identity fields: ['name']"
            ),
        ):
            examples.case(name="My Vuln")

    def test_case_kwargs_overlap_id_raises_value_error(self) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape(
                "kwargs must not override identity fields: ['id_']"
            ),
        ):
            examples.case(id_="custom-id")

    def test_case_kwargs_overlap_attributed_to_raises_value_error(
        self,
    ) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape(
                "kwargs must not override identity fields: ['attributed_to']"
            ),
        ):
            examples.case(
                attributed_to="urn:uuid:00000000-0000-0000-0000-000000000000"
            )

    def test_case_fresh_id_kwargs_overlap_name_raises_value_error(
        self,
    ) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape(
                "kwargs must not override identity fields: ['name']"
            ),
        ):
            examples.case(fresh_id=True, name="My Vuln")

    def test_case_fresh_id_kwargs_overlap_id_raises_value_error(self) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape(
                "kwargs must not override identity fields: ['id_']"
            ),
        ):
            examples.case(fresh_id=True, id_="custom-id")

    def test_case_fresh_id_kwargs_overlap_attributed_to_raises_value_error(
        self,
    ) -> None:
        with pytest.raises(
            ValueError,
            match=re.escape(
                "kwargs must not override identity fields: ['attributed_to']"
            ),
        ):
            examples.case(
                fresh_id=True,
                attributed_to="urn:uuid:00000000-0000-0000-0000-000000000000",
            )


if __name__ == "__main__":
    unittest.main()
