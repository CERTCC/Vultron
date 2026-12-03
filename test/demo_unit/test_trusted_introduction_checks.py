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


"""The introduction checks: the demo's ``demo_check`` and the test assertion.

``verify_reporter_trusts_introduction`` records a failed wait and lets the demo
go on; ``expect_trusted_introductions`` turns what the demo checked into test
assertions (#4675).  Transport is stubbed: what is under test is how each one
reads a passing and a failing check.
"""

import logging
from collections.abc import Iterator
from typing import Any, Never

import pytest
from _pytest.monkeypatch import MonkeyPatch

from test.demo import _helpers
from test.demo._helpers import expect_trusted_introductions
from test.support.objects import make
from vultron.demo import utils
from vultron.demo.helpers.workflow import report as workflow_report
from vultron.demo.utils import DataLayerClient
from vultron.demo.utils.failures import _demo_failures
from vultron.wire.as2.vocab.base.objects.actors import as_Actor
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_NODE = "http://node.test/api/v2"
_REPORTER = make(as_Actor, id_=f"{_NODE}/actors/reporter", name="Reporter")
_RECEIVER = make(as_Actor, id_=f"{_NODE}/actors/vendor", name="Vendor")
_REPORT = make(
    as_VulnerabilityReport,
    id_="urn:uuid:88888888-8888-8888-8888-888888888888",
    attributed_to=_REPORTER.id_,
    name="n",
    content="c",
)
_CASE = "urn:uuid:99999999-9999-9999-9999-999999999999"


def _client() -> DataLayerClient:
    return DataLayerClient(base_url=_NODE, actor_id=_REPORTER.id_)


@pytest.fixture(autouse=True)
def _clean_failures() -> Iterator[None]:
    utils.reset_demo_failures()
    yield
    utils.reset_demo_failures()


def _check() -> str | None:
    return workflow_report.verify_reporter_trusts_introduction(
        _client(), _REPORTER, _RECEIVER, _REPORT, case_id=_CASE
    )


class TestVerifyReporterTrustsIntroduction:
    def test_returns_the_bound_case_and_passes_the_expected_one(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: dict = {}

        def _wait(
            client: DataLayerClient,
            reporter_id: str,
            receiver_id: str,
            report_id: str,
            **kwargs: Any,
        ) -> str:
            seen.update(
                reporter=reporter_id, receiver=receiver_id, report=report_id
            )
            seen.update(kwargs)
            return _CASE

        monkeypatch.setattr(
            workflow_report, "wait_for_reporter_introduction", _wait
        )

        assert _check() == _CASE
        assert seen == {
            "reporter": _REPORTER.id_,
            "receiver": _RECEIVER.id_,
            "report": _REPORT.id_,
            "case_id": _CASE,
        }
        assert _demo_failures == []

    def test_a_failed_wait_is_recorded_and_returns_none(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _wait(*args: object, **kwargs: object) -> Never:
            raise AssertionError("introduction refused (CBT-01-011)")

        monkeypatch.setattr(
            workflow_report, "wait_for_reporter_introduction", _wait
        )

        assert _check() is None
        assert len(_demo_failures) == 1
        assert "CBT-01-011" in _demo_failures[0]


class TestExpectTrustedIntroductions:
    """Each way the demo's introduction can go wrong fails the test."""

    def _stub(
        self,
        monkeypatch: MonkeyPatch,
        *,
        case_id: str,
        links: list[tuple[str, str]] | list[Any] | list[tuple[str, None]],
    ) -> None:
        def _wait(
            client: DataLayerClient,
            reporter_id: str,
            receiver_id: str,
            report_id: str,
            **kwargs: object,
        ) -> str:
            if case_id is None:
                raise AssertionError("timed out")
            return case_id

        monkeypatch.setattr(
            workflow_report, "wait_for_reporter_introduction", _wait
        )
        monkeypatch.setattr(
            _helpers, "_reporter_links", lambda *_args: list(links)
        )

    def test_a_trusted_introduction_passes(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        self._stub(monkeypatch, case_id=_CASE, links=[(_RECEIVER.id_, _CASE)])
        with (
            caplog.at_level(logging.WARNING),
            expect_trusted_introductions(caplog),
        ):
            assert _check() == _CASE

    def test_a_logged_refusal_fails(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        self._stub(monkeypatch, case_id=_CASE, links=[(_RECEIVER.id_, _CASE)])
        # PT012: the body runs in the context manager under test.
        with pytest.raises(AssertionError, match="refused"):  # noqa: PT012
            with (
                caplog.at_level(logging.WARNING),
                expect_trusted_introductions(caplog),
            ):
                _check()
                logging.getLogger("vultron.test").warning(
                    "Refusing the introduction (CBT-01-011)"
                )

    def test_no_check_fails(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        self._stub(monkeypatch, case_id=_CASE, links=[])
        with pytest.raises(AssertionError, match="never checked"):
            with (
                caplog.at_level(logging.WARNING),
                expect_trusted_introductions(caplog),
            ):
                pass

    @pytest.mark.parametrize(
        "links",
        [
            [(f"{_NODE}/actors/someone-else", _CASE)],
            [(_RECEIVER.id_, None)],
            [(_RECEIVER.id_, _CASE), (_RECEIVER.id_, _CASE)],
        ],
        ids=["other_receiver", "unbound", "two_links"],
    )
    def test_a_wrong_link_fails(
        self,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        links: list[tuple[str, None]] | list[tuple[str, str]],
    ) -> None:
        self._stub(monkeypatch, case_id=_CASE, links=links)
        with pytest.raises(AssertionError, match="should name"):
            with (
                caplog.at_level(logging.WARNING),
                expect_trusted_introductions(caplog),
            ):
                _check()

    def test_a_failed_check_fails_beside_a_passing_one(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        results = iter([_CASE, None])

        def _wait(
            client: DataLayerClient,
            reporter_id: str,
            receiver_id: str,
            report_id: str,
            **kwargs: object,
        ) -> str:
            case_id = next(results)
            if case_id is None:
                raise AssertionError("timed out")
            return case_id

        monkeypatch.setattr(
            workflow_report, "wait_for_reporter_introduction", _wait
        )
        monkeypatch.setattr(
            _helpers, "_reporter_links", lambda *_a: [(_RECEIVER.id_, _CASE)]
        )
        # PT012: the body runs in the context manager under test.
        with pytest.raises(AssertionError, match="never bound"):  # noqa: PT012
            with (
                caplog.at_level(logging.WARNING),
                expect_trusted_introductions(caplog),
            ):
                _check()
                # The demo_check records the second and goes on.
                assert _check() is None

    def test_a_level_that_hides_warnings_fails_at_once(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with pytest.raises(AssertionError, match="WARNING or lower"):
            with (
                caplog.at_level(logging.ERROR),
                expect_trusted_introductions(caplog),
            ):
                pass
