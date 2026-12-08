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

"""Tests for the UseCase protocol and UnknownUseCase reference implementation."""

from unittest.mock import MagicMock

import pytest

from test.support.act_runner import run_in_act
from test.support.use_case_ports import use_case_ports
from vultron.core.models.events.unknown import UnknownReceivedEvent
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.ports.use_case import UseCase
from vultron.core.use_cases.received.unknown import UnknownUseCase


@pytest.fixture
def mock_dl() -> MagicMock:
    return MagicMock()


@pytest.fixture
def unknown_event() -> UnknownReceivedEvent:

    return UnknownReceivedEvent(
        activity_id="https://example.org/activities/test-unknown",
        actor_id="https://example.org/actors/test-actor",
    )


class TestUseCaseProtocol:
    def test_protocol_is_non_generic(self) -> None:
        from typing import get_args

        # The new UseCase is non-generic: no type parameters
        assert get_args(UseCase) == ()

    def test_unknown_use_case_satisfies_protocol(
        self, mock_dl: MagicMock, unknown_event: UnknownReceivedEvent
    ) -> None:
        use_case = UnknownUseCase(
            mock_dl, unknown_event, **use_case_ports(mock_dl)
        )
        assert hasattr(use_case, "execute")
        assert callable(use_case.execute)

    def test_protocol_structural_check(
        self, mock_dl: MagicMock, unknown_event: UnknownReceivedEvent
    ) -> None:
        use_case: UseCase = UnknownUseCase(
            mock_dl, unknown_event, **use_case_ports(mock_dl)
        )
        assert use_case is not None


class TestUnknownUseCase:
    @pytest.mark.spec("SE-04-001")
    def test_execute_logs_warning(
        self,
        mock_dl: MagicMock,
        unknown_event: UnknownReceivedEvent,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        import logging

        use_case = UnknownUseCase(
            mock_dl, unknown_event, **use_case_ports(mock_dl)
        )
        with caplog.at_level(logging.WARNING):
            run_in_act(use_case)
        assert any(
            r.levelno == logging.WARNING and "unknown use case" in r.message
            for r in caplog.records
        )

    @pytest.mark.spec("HP-01-003")
    @pytest.mark.spec("SE-04-006")
    def test_execute_refuses_unrecognized_activity(
        self, mock_dl: MagicMock, unknown_event: UnknownReceivedEvent
    ) -> None:
        """An activity with no recognized semantics was not processed (#2255)."""
        use_case = UnknownUseCase(
            mock_dl, unknown_event, **use_case_ports(mock_dl)
        )
        result = run_in_act(use_case)
        assert result.disposition == HandlerDisposition.REFUSED
        assert result.reason is not None
        assert "unrecognized" in result.reason

    def test_dl_injected_via_constructor(
        self, mock_dl: MagicMock, unknown_event: UnknownReceivedEvent
    ) -> None:
        use_case = UnknownUseCase(
            mock_dl, unknown_event, **use_case_ports(mock_dl)
        )
        assert use_case._dl is mock_dl

    def test_request_injected_via_constructor(
        self, mock_dl: MagicMock, unknown_event: UnknownReceivedEvent
    ) -> None:
        use_case = UnknownUseCase(
            mock_dl, unknown_event, **use_case_ports(mock_dl)
        )
        assert use_case._request is unknown_event
