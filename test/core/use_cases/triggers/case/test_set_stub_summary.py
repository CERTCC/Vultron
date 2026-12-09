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

"""Tests for SvcSetStubSummaryUseCase (demo-only trigger).

Covers:
- Happy path: stub_summary is persisted to the CASE_MANAGER's case copy.
- An actor that is not the CASE_MANAGER is refused and writes nothing
  (PCR-03-002).
- Blank summary is refused at request-model construction (NonEmptyString).
- Missing actor raises VultronNotFoundError.
- Missing case raises VultronNotFoundError.
- No outbox activity is queued (_requires_trigger_activity = False).
"""

from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from test.support.act_runner import run_in_act
from test.support.case_manager import make_case_with_case_manager
from test.support.objects import make
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.core.use_cases.triggers.case import (
    SetStubSummaryTriggerRequest,
    SvcSetStubSummaryUseCase,
)
from vultron.errors import VultronNotFoundError, VultronValidationError
from vultron.wire.as2.vocab.base.objects.actors import as_Service


def _make_actor(name: str) -> as_Service:
    return make(
        as_Service,
        name=name,
        url=f"https://example.org/{name.lower().replace(' ', '-')}",
    )


def _make_actor_dl(name: str) -> tuple[as_Service, SqliteDataLayer]:
    actor = _make_actor(name)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=actor.id_)
    dl.clear_all()
    dl.create(actor)
    return actor, dl


class TestSetStubSummaryRequest:
    """Request-model validation tests (Pydantic layer, no use-case needed)."""

    def test_valid_request_accepted(self) -> None:
        req = SetStubSummaryTriggerRequest(
            actor_id="urn:test:actor",
            case_id="urn:test:case",
            stub_summary="A meaningful description",
        )
        assert req.stub_summary == "A meaningful description"

    def test_blank_summary_refused(self) -> None:
        """Empty string violates NonEmptyString — refused at construction."""
        with pytest.raises(ValidationError):
            SetStubSummaryTriggerRequest(
                actor_id="urn:test:actor",
                case_id="urn:test:case",
                stub_summary="",
            )

    def test_whitespace_only_summary_refused(self) -> None:
        """Whitespace-only string violates NonEmptyString — refused at construction."""
        with pytest.raises(ValidationError):
            SetStubSummaryTriggerRequest(
                actor_id="urn:test:actor",
                case_id="urn:test:case",
                stub_summary="   ",
            )


class TestSvcSetStubSummaryUseCase:
    """Use-case execution tests (DataLayer + BT path)."""

    @pytest.fixture(autouse=True)
    def setup(self) -> Iterator[None]:
        self.actor, self.dl = _make_actor_dl("Case Manager")
        self.case = make_case_with_case_manager(
            self.dl, case_manager_id=self.actor.id_
        )
        yield
        self.dl.clear_all()
        reset_datalayer(self.actor.id_)

    def test_execute_persists_stub_summary_to_datalayer(self) -> None:
        """execute() writes stub_summary to the CASE_MANAGER's case copy."""
        request = SetStubSummaryTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            stub_summary="This is the summary",
        )
        run_in_act(
            SvcSetStubSummaryUseCase(
                self.dl,
                request,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        updated = self.dl.read_case(self.case.id_)
        assert updated is not None
        assert updated.stub_summary == "This is the summary"

    def test_execute_queues_no_outbox_activity(self) -> None:
        """No protocol activity is emitted (_requires_trigger_activity=False)."""
        before = set(self.dl.outbox_list())
        request = SetStubSummaryTriggerRequest(
            actor_id=self.actor.id_,
            case_id=self.case.id_,
            stub_summary="Some summary",
        )
        run_in_act(
            SvcSetStubSummaryUseCase(
                self.dl,
                request,
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )

        after = set(self.dl.outbox_list())
        assert after == before, (
            "set-stub-summary must not queue any outbox activity"
        )

    @pytest.mark.spec("PCR-03-002")
    def test_an_actor_that_is_not_the_case_manager_is_refused(self) -> None:
        """A participant's copy is a replica it does not write: the trigger
        refuses it, and its case and outbox are unchanged."""
        participant, dl = _make_actor_dl("Case Owner")
        case = make_case_with_case_manager(dl, case_manager_id=self.actor.id_)
        before = dl.read_case(case.id_)
        queued_before = set(dl.outbox_list())
        request = SetStubSummaryTriggerRequest(
            actor_id=participant.id_,
            case_id=case.id_,
            stub_summary="A flaw in a widget",
        )

        try:
            with pytest.raises(VultronValidationError, match="CASE_MANAGER"):
                run_in_act(
                    SvcSetStubSummaryUseCase(
                        dl,
                        request,
                        clock=SystemClock(),
                        **use_case_ports(dl),
                    )
                )

            assert dl.read_case(case.id_) == before
            assert set(dl.outbox_list()) == queued_before
        finally:
            dl.clear_all()
            reset_datalayer(participant.id_)

    def test_unknown_actor_raises_not_found(self) -> None:
        """VultronNotFoundError when the actor is absent from the DataLayer."""
        request = SetStubSummaryTriggerRequest(
            actor_id="urn:uuid:no-such-actor",
            case_id=self.case.id_,
            stub_summary="Some summary",
        )
        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcSetStubSummaryUseCase(
                    self.dl,
                    request,
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

    def test_unknown_case_raises_not_found(self) -> None:
        """VultronNotFoundError when the case is absent from the DataLayer."""
        request = SetStubSummaryTriggerRequest(
            actor_id=self.actor.id_,
            case_id="urn:uuid:no-such-case",
            stub_summary="Some summary",
        )
        with pytest.raises(VultronNotFoundError):
            run_in_act(
                SvcSetStubSummaryUseCase(
                    self.dl,
                    request,
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

    def test_execute_overwrites_existing_stub_summary(self) -> None:
        """A second call overwrites the previous stub_summary value."""
        for summary in ("first summary", "second summary"):
            request = SetStubSummaryTriggerRequest(
                actor_id=self.actor.id_,
                case_id=self.case.id_,
                stub_summary=summary,
            )
            run_in_act(
                SvcSetStubSummaryUseCase(
                    self.dl,
                    request,
                    clock=SystemClock(),
                    **use_case_ports(self.dl),
                )
            )

        updated = self.dl.read_case(self.case.id_)
        assert updated is not None
        assert updated.stub_summary == "second summary"
