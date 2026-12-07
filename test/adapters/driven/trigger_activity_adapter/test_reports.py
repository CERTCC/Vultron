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

"""Unit tests for TriggerActivityAdapter report-domain methods."""

import json
from collections.abc import Callable
from typing import Any, Never

import pytest

from test.support.objects import authored_at, make
from test.support.received import archive_received
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.offer_record import VultronOfferRecord
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.report import VulnerabilityReport
from vultron.core.ports.datalayer import StorableRecord
from vultron.core.services.received_activity import held_received_body
from vultron.errors import (
    VultronAlreadyExistsError,
    VultronNotFoundError,
    VultronOwnRecordMissingError,
)
from vultron.wire.as2.factories import rm_submit_report_activity
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_ACTOR = "https://example.org/actors/reporter"
#: The actor whose store the adapter writes to (SIG-05-004).
STORE_OWNER = _ACTOR
_COORDINATOR = "https://example.org/actors/coordinator"
_CASE_ID = "https://example.org/cases/case-001"


def _make_report(dl: SqliteDataLayer) -> as_VulnerabilityReport:
    report = make(
        as_VulnerabilityReport, name="CVE-2025-001", content="PoC details"
    )
    dl.create(report)
    return report


def _make_offer(adapter: TriggerActivityAdapter, dl: SqliteDataLayer) -> str:
    report = _make_report(dl)
    offer_id, _ = adapter.submit_report(
        report_id=report.id_,
        actor=_ACTOR,
        to=_COORDINATOR,
        target=_CASE_ID,
        at=authored_at(),
    )
    return offer_id


class TestSubmitReport:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        report = _make_report(dl)

        offer_id, offer_dict = adapter.submit_report(
            report_id=report.id_,
            actor=_ACTOR,
            to=_COORDINATOR,
            target=_CASE_ID,
            at=authored_at(),
        )

        assert offer_id
        assert isinstance(offer_dict, str)
        assert "id" in json.loads(offer_dict)

    def test_persists_offer_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        report = _make_report(dl)

        offer_id, _ = adapter.submit_report(
            report_id=report.id_,
            actor=_ACTOR,
            to=_COORDINATOR,
            target=_CASE_ID,
            at=authored_at(),
        )

        assert dl.read(offer_id) is not None

    def test_persists_offer_record(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        report = _make_report(dl)

        offer_id, _ = adapter.submit_report(
            report_id=report.id_,
            actor=_ACTOR,
            to=_COORDINATOR,
            target=_CASE_ID,
            at=authored_at(),
        )

        record_id = VultronOfferRecord.build_id(offer_id)
        record = dl.read(record_id)
        assert record is not None
        assert isinstance(record, VultronOfferRecord)
        assert record.offer_id == offer_id
        assert record.report_id == report.id_
        assert record.offer_actor_id == _ACTOR
        assert _COORDINATOR in record.offer_to

    def test_compensating_delete_on_offer_record_failure(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Offer activity is rolled back when VultronOfferRecord creation fails."""
        report = _make_report(dl)

        original_create = dl.create

        def failing_create(record: StorableRecord | PersistableModel) -> None:
            if isinstance(record, VultronOfferRecord):
                raise RuntimeError("simulated DB failure")  # noqa: TRY004  # ruff-baseline #3353
            return original_create(record)

        dl.create = failing_create

        with pytest.raises(RuntimeError, match="simulated DB failure"):
            adapter.submit_report(
                report_id=report.id_,
                actor=_ACTOR,
                to=_COORDINATOR,
                target=_CASE_ID,
                at=authored_at(),
            )

        # The Offer activity must have been rolled back — list_objects("Offer")
        # should return no entries after the compensating delete.
        activities = list(dl.list_objects("Offer"))
        assert len(activities) == 0, (
            "Offer activity should have been deleted by compensating rollback"
        )

    def test_no_compensating_delete_on_duplicate_offer_record(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """A duplicate offer record does not trigger a compensating delete.

        The double raises the exception ``crud.create`` actually raises for a
        duplicate.  It used to be a bare ``ValueError``, which the idempotent
        guard caught — but so was every *other* fault from that call, so a real
        projection failure was swallowed as "already exists" too.  The guard now
        matches ``VultronAlreadyExistsError`` specifically; simulating a
        duplicate with a bare ``ValueError`` would no longer reach it, and this
        test would be asserting against a fault that never happens in production.
        """
        report = _make_report(dl)

        original_create = dl.create

        def offer_record_already_exists(
            record: StorableRecord | PersistableModel,
        ) -> None:
            if isinstance(record, VultronOfferRecord):
                raise VultronAlreadyExistsError("already exists")
            return original_create(record)

        dl.create = offer_record_already_exists

        # Call succeeds (the duplicate is swallowed by the idempotent guard).
        offer_id, _ = adapter.submit_report(
            report_id=report.id_,
            actor=_ACTOR,
            to=_COORDINATOR,
            target=_CASE_ID,
            at=authored_at(),
        )

        # The Offer activity MUST still be present — no compensating delete.
        assert dl.read(offer_id) is not None

    def test_original_error_raised_when_compensating_delete_also_fails(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """Original RuntimeError propagates even when compensating delete raises."""
        report = _make_report(dl)

        original_create = dl.create
        original_delete = dl.delete

        def failing_create(record: StorableRecord | PersistableModel) -> None:
            if isinstance(record, VultronOfferRecord):
                raise RuntimeError("simulated DB failure")  # noqa: TRY004  # ruff-baseline #3353
            return original_create(record)

        def failing_delete(table: str, id_: str) -> Never:
            raise OSError("delete also broken")

        dl.create = failing_create
        dl.delete = failing_delete

        with pytest.raises(RuntimeError, match="simulated DB failure"):
            adapter.submit_report(
                report_id=report.id_,
                actor=_ACTOR,
                to=_COORDINATOR,
                target=_CASE_ID,
                at=authored_at(),
            )

        dl.delete = original_delete


@pytest.mark.parametrize("store_owner", [_COORDINATOR])
class TestCloseReport:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        offer_id, _ = _received_offer(dl)

        reject_id, reject_dict = adapter.close_report(
            offer_id=offer_id,
            report_id="unused",
            actor=_COORDINATOR,
            to=[_ACTOR],
            at=authored_at(),
        )

        assert reject_id
        assert isinstance(reject_dict, str)

    def test_persists_reject_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        offer_id, _ = _received_offer(dl)

        reject_id, _ = adapter.close_report(
            offer_id=offer_id,
            report_id="unused",
            actor=_COORDINATOR,
            at=authored_at(),
        )

        assert dl.read(reject_id) is not None


@pytest.mark.parametrize("store_owner", [_COORDINATOR])
class TestInvalidateReport:
    def test_returns_id_and_dict(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        offer_id, _ = _received_offer(dl)

        activity_id, activity_dict = adapter.invalidate_report(
            offer_id=offer_id,
            actor=_COORDINATOR,
            to=[_ACTOR],
            at=authored_at(),
        )

        assert activity_id
        assert isinstance(activity_dict, str)

    def test_persists_tentative_reject_activity(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        offer_id, _ = _received_offer(dl)

        activity_id, _ = adapter.invalidate_report(
            offer_id=offer_id,
            actor=_COORDINATOR,
            at=authored_at(),
        )

        assert dl.read(activity_id) is not None


class TestSubmitReportProposedEmbargo:
    """``proposed_embargo_id`` names the Reporter's stored terms (EP-04-004)."""

    def _terms(
        self, dl: SqliteDataLayer, report: VulnerabilityReport
    ) -> EmbargoEvent:
        from test.support.future_dates import days_from_now
        from vultron.core.models.embargo_event import EmbargoEvent

        terms = make(
            EmbargoEvent, context=report.id_, end_time=days_from_now(10)
        )
        dl.create(terms)
        return terms

    def test_the_offer_carries_the_stored_terms(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        report = _make_report(dl)
        terms = self._terms(dl, report)

        _, offer_json = adapter.submit_report(
            report_id=report.id_,
            actor=_ACTOR,
            to=_COORDINATOR,
            target=_CASE_ID,
            proposed_embargo_id=terms.id_,
            at=authored_at(),
        )

        proposed = json.loads(offer_json)["proposedEmbargo"]
        assert proposed["id"] == terms.id_
        assert proposed["context"] == report.id_

    def test_no_id_means_no_terms(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        report = _make_report(dl)

        _, offer_json = adapter.submit_report(
            report_id=report.id_,
            actor=_ACTOR,
            to=_COORDINATOR,
            target=_CASE_ID,
            at=authored_at(),
        )

        assert "proposedEmbargo" not in json.loads(offer_json)

    def test_an_unknown_id_is_a_fault_not_a_dropped_proposal(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        from vultron.errors import VultronOwnRecordMissingError

        report = _make_report(dl)

        with pytest.raises(VultronOwnRecordMissingError):
            adapter.submit_report(
                report_id=report.id_,
                actor=_ACTOR,
                to=_COORDINATOR,
                target=_CASE_ID,
                proposed_embargo_id="urn:uuid:00000000-0000-0000-0000-000000000000",
                at=authored_at(),
            )
        assert list(dl.list_objects("Offer")) == []

    def test_terms_about_another_subject_are_refused(
        self, adapter: TriggerActivityAdapter, dl: SqliteDataLayer
    ) -> None:
        """The factory's EP-04-009 rule holds through the adapter."""
        from test.support.future_dates import days_from_now
        from vultron.core.models.embargo_event import EmbargoEvent
        from vultron.errors import VultronActivityConstructionError

        report = _make_report(dl)
        foreign = make(
            EmbargoEvent,
            context="https://example.org/reports/someone-elses",
            end_time=days_from_now(10),
        )
        dl.create(foreign)

        with pytest.raises(VultronActivityConstructionError):
            adapter.submit_report(
                report_id=report.id_,
                actor=_ACTOR,
                to=_COORDINATOR,
                target=_CASE_ID,
                proposed_embargo_id=foreign.id_,
                at=authored_at(),
            )


def _received_offer(dl: SqliteDataLayer) -> tuple[str, str]:
    """Archive a finder's ``Offer(VulnerabilityReport)`` as the receiver's intake
    keeps it.

    Nothing is held under the Offer's own id (DL-06-006).  Returns
    ``(offer_id, report_id)``.
    """
    report = make(as_VulnerabilityReport, name="CVE-2025-002", content="PoC")
    offer = rm_submit_report_activity(
        report=report, to=_COORDINATOR, actor=_ACTOR, at=authored_at()
    )
    archive_received(dl, offer)
    assert dl.read(offer.id_) is None
    return offer.id_, report.id_


def _validate(
    adapter: TriggerActivityAdapter, offer_id: str, report_id: str
) -> tuple[str, str]:
    return adapter.validate_report(
        offer_id=offer_id,
        report_id=report_id,
        actor=_COORDINATOR,
        at=authored_at(),
    )


def _close(
    adapter: TriggerActivityAdapter, offer_id: str, report_id: str
) -> tuple[str, str]:
    return adapter.close_report(
        offer_id=offer_id,
        report_id=report_id,
        actor=_COORDINATOR,
        at=authored_at(),
    )


def _invalidate(
    adapter: TriggerActivityAdapter, offer_id: str, report_id: str
) -> tuple[str, str]:
    return adapter.invalidate_report(
        offer_id=offer_id, actor=_COORDINATOR, at=authored_at()
    )


def _ack(
    adapter: TriggerActivityAdapter, offer_id: str, report_id: str
) -> tuple[str, str]:
    return adapter.ack_report(
        offer_id=offer_id, actor=_COORDINATOR, at=authored_at()
    )


_REPLIES = [
    pytest.param(_validate, "Accept", id="validate"),
    pytest.param(_close, "Reject", id="close"),
    pytest.param(_invalidate, "TentativeReject", id="invalidate"),
    pytest.param(_ack, "Read", id="ack"),
]


@pytest.mark.parametrize("store_owner", [_COORDINATOR])
class TestReplyToReceivedOffer:
    """A reply reads the received Offer from its archive (DL-06-006)."""

    @pytest.mark.spec("DL-06-006")
    @pytest.mark.spec("DL-06-004")
    @pytest.mark.parametrize(("reply", "verb"), _REPLIES)
    def test_an_offer_held_only_as_received_is_answered(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        reply: Callable[..., Any],
        verb: str,
    ) -> None:
        offer_id, report_id = _received_offer(dl)

        _, blob = reply(adapter, offer_id, report_id)

        body = json.loads(blob)
        assert body["type"] == verb
        assert body["object"]["id"] == offer_id
        assert body["object"]["object"]["id"] == report_id
        assert dl.read(offer_id) is None

    @pytest.mark.spec("DL-06-004")
    @pytest.mark.parametrize(("reply", "verb"), _REPLIES)
    def test_the_reply_embeds_the_received_offer_as_received(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        reply: Callable[..., Any],
        verb: str,
    ) -> None:
        """The embedded Offer is the archived body, ``published`` included."""
        offer_id, report_id = _received_offer(dl)
        archived = held_received_body(dl, offer_id)

        _, blob = reply(adapter, offer_id, report_id)

        embedded = json.loads(blob)["object"]
        assert embedded == archived
        assert embedded["published"] == archived["published"]

    @pytest.mark.spec("AKM-02-006")
    @pytest.mark.parametrize(("reply", "verb"), _REPLIES)
    def test_an_offer_not_held_is_refused_not_rebuilt(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        reply: Callable[..., Any],
        verb: str,
    ) -> None:
        """Only a record of the Offer is held: nothing is rebuilt from it."""
        report = _make_report(dl)
        offer_id = "https://example.org/activities/offer-known-by-record"
        dl.create(
            VultronOfferRecord(
                offer_id=offer_id,
                report_id=report.id_,
                offer_actor_id=_ACTOR,
                offer_to=[_COORDINATOR],
            )
        )

        with pytest.raises(VultronNotFoundError):
            reply(adapter, offer_id, report.id_)

        assert list(dl.list_objects(verb)) == []

    @pytest.mark.parametrize(("reply", "verb"), _REPLIES)
    def test_a_held_object_that_is_not_an_offer_is_no_offer(
        self,
        adapter: TriggerActivityAdapter,
        dl: SqliteDataLayer,
        reply: Callable[..., Any],
        verb: str,
    ) -> None:
        """An id that names a held report, not an Offer, is not found."""
        report = _make_report(dl)

        with pytest.raises(
            VultronOwnRecordMissingError, match=r"Offer\(VulnerabilityReport\)"
        ):
            reply(adapter, report.id_, report.id_)

        assert list(dl.list_objects(verb)) == []
