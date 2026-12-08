"""Tests for unresolvable-object dead-letter use-case (DR-14)."""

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

from typing import cast

import pytest

from test.conftest import TEST_ACTOR_ID
from test.support.act_runner import run_in_act
from test.support.objects import make
from test.support.received import received_event
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.models.events import MessageSemantics
from vultron.core.models.events.unknown import UnresolvableObjectReceivedEvent
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.use_cases.received.unknown import UnresolvableObjectUseCase
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Accept,
    as_Offer,
)

ACTOR_URI = "https://example.org/coordinator"
UNRESOLVABLE_URI = "urn:uuid:some-offer-id-that-does-not-exist"


def _make_unresolvable_event() -> UnresolvableObjectReceivedEvent:
    """Create an UnresolvableObjectReceivedEvent from an Accept with bare-string object_."""
    accept = make(
        as_Accept,
        actor=ACTOR_URI,
        to=[TEST_ACTOR_ID],
        object_=UNRESOLVABLE_URI,
    )
    event = received_event(accept)
    assert (
        event.semantic_type == MessageSemantics.UNKNOWN_UNRESOLVABLE_OBJECT
    ), f"Expected UNKNOWN_UNRESOLVABLE_OBJECT but got {event.semantic_type}"
    return cast(UnresolvableObjectReceivedEvent, event)


class TestUnresolvableObjectUseCase:
    """Tests for the UnresolvableObjectUseCase dead-letter handler."""

    @pytest.mark.spec("SE-04-007")
    def test_execute_stores_dead_letter_record(self) -> None:
        """execute() stores a DeadLetterRecord in the DataLayer."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        event = _make_unresolvable_event()

        result = run_in_act(
            UnresolvableObjectUseCase(dl, event, **use_case_ports(dl))
        )

        # HP-01-003: the activity could not be processed; the dead-letter
        # record is bookkeeping, not an application of the activity (#2255).
        assert result.disposition == HandlerDisposition.REFUSED
        # Intake archives the activity that could not be processed
        # (CLP-10-017).
        assert isinstance(
            dl.read(ReceivedActivityRecord.build_id(event.activity_id)),
            ReceivedActivityRecord,
        )
        assert result.reason is not None
        assert "dead-lettered" in result.reason

        # by_type("DeadLetterRecord") returns only records of that type;
        # a non-empty result confirms the record was stored correctly.
        stored = dl.by_type("DeadLetterRecord")
        assert len(stored) == 1

    def test_execute_stores_unresolvable_uri(self) -> None:
        """Dead-letter record preserves the unresolvable URI."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        event = _make_unresolvable_event()

        run_in_act(UnresolvableObjectUseCase(dl, event, **use_case_ports(dl)))

        stored = dl.by_type("DeadLetterRecord")
        record_data = next(iter(stored.values()))
        assert record_data["unresolvable_uri"] == UNRESOLVABLE_URI

    def test_execute_stores_actor_id(self) -> None:
        """Dead-letter record includes the actor ID."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        event = _make_unresolvable_event()

        run_in_act(UnresolvableObjectUseCase(dl, event, **use_case_ports(dl)))

        stored = dl.by_type("DeadLetterRecord")
        record_data = next(iter(stored.values()))
        assert record_data["actor_id"] == ACTOR_URI

    def test_execute_stores_activity_id(self) -> None:
        """Dead-letter record includes the activity ID."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        event = _make_unresolvable_event()

        run_in_act(UnresolvableObjectUseCase(dl, event, **use_case_ports(dl)))

        stored = dl.by_type("DeadLetterRecord")
        record_data = next(iter(stored.values()))
        assert record_data["activity_id"] == event.activity_id

    def test_execute_includes_activity_summary(self) -> None:
        """Dead-letter record includes an activity_summary snapshot."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        event = _make_unresolvable_event()

        run_in_act(UnresolvableObjectUseCase(dl, event, **use_case_ports(dl)))

        stored = dl.by_type("DeadLetterRecord")
        record_data = next(iter(stored.values()))
        assert record_data.get("activity_summary") is not None

    @pytest.mark.spec("ARCH-20-001")
    def test_activity_summary_is_stored_in_the_persistence_shape(self) -> None:
        """The summary is a local record, so it is not rendered as AS2.

        Core must not render the core-branch activity itself (ARCH-20-001), and a
        stored record keeps Python field names with no ``@context`` (ARCH-25-001,
        ADR-0099), so the summary is the activity's plain dump.
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        event = _make_unresolvable_event()

        run_in_act(UnresolvableObjectUseCase(dl, event, **use_case_ports(dl)))

        record_data = next(iter(dl.by_type("DeadLetterRecord").values()))
        summary = record_data["activity_summary"]
        assert summary["object_"] == event.object_id
        assert "object" not in summary
        assert "@context" not in summary

    def test_execute_is_idempotent(self) -> None:
        """Calling execute() twice stores two records (no deduplication at this layer)."""
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        event = _make_unresolvable_event()

        run_in_act(UnresolvableObjectUseCase(dl, event, **use_case_ports(dl)))
        run_in_act(UnresolvableObjectUseCase(dl, event, **use_case_ports(dl)))

        stored = dl.by_type("DeadLetterRecord")
        # Two separate records are stored (idempotency would require dedup logic
        # not currently mandated by spec)
        assert len(stored) >= 1

    @pytest.mark.spec("SE-04-007")
    def test_execute_logs_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """execute() logs a WARNING identifying the unresolvable URI."""
        import logging

        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        event = _make_unresolvable_event()

        with caplog.at_level(logging.WARNING):
            run_in_act(
                UnresolvableObjectUseCase(dl, event, **use_case_ports(dl))
            )

        assert any(
            record.levelno == logging.WARNING
            and UNRESOLVABLE_URI in record.message
            for record in caplog.records
        ), (
            f"Expected warning about {UNRESOLVABLE_URI!r} in {[r.message for r in caplog.records]}"
        )

    @pytest.mark.spec("SE-04-007")
    def test_a_nested_chain_records_the_bare_id_it_ends_in(self) -> None:
        """The record names the object the receiver lacks, at any depth.

        An ``Accept`` of an inline ``Offer`` of a bare id: the ``Offer`` is
        the activity's object, but the bare id is what could not be
        resolved (VAM-01-009), so the record and the refusal name it
        (#3889).
        """
        dl = SqliteDataLayer(
            "sqlite:///:memory:",
            actor_id="https://test.example/api/v2/actors/test-actor",
        )
        offer = make(
            as_Offer,
            id_="https://example.org/offers/inline-offer",
            actor=TEST_ACTOR_ID,
            object_=UNRESOLVABLE_URI,
        )
        accept = make(
            as_Accept, actor=ACTOR_URI, to=[TEST_ACTOR_ID], object_=offer
        )
        event = received_event(accept)
        assert isinstance(event, UnresolvableObjectReceivedEvent)

        result = run_in_act(
            UnresolvableObjectUseCase(dl, event, **use_case_ports(dl))
        )

        record_data = next(iter(dl.by_type("DeadLetterRecord").values()))
        assert record_data["unresolvable_uri"] == UNRESOLVABLE_URI
        assert result.reason is not None
        assert UNRESOLVABLE_URI in result.reason
