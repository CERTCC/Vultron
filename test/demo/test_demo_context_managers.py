#  Copyright (c) 2025-2026 Carnegie Mellon University and Contributors.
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

"""Tests for demo_step, demo_check, reset_demo_failures, and assert_demo_success.

The context managers accumulate errors rather than re-raising them.
assert_demo_success() raises DemoFailureError when failures have been recorded.
See specs/demo-ci.yaml DEMOCI-01-003, DEMOCI-01-004, DEMOCI-01-005.
"""

import logging
from typing import Never

import pytest

from vultron.demo.exchange.initialize_case_demo import demo_check, demo_step
from vultron.demo.utils import (
    assert_demo_success,
    demo_gate,
    reset_demo_failures,
)
from vultron.demo.utils.failures import _demo_failures
from vultron.errors import DemoFailureError

#: Clear the process-global failure accumulator around every test.
pytestmark = pytest.mark.usefixtures("fresh_demo_failures")


class TestDemoStep:
    def test_step_logs_start_with_traffic_light(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_step("Step description"):
                pass
        assert any(
            "🚥" in r.message and "Step description" in r.message
            for r in caplog.records
        )

    def test_step_logs_success_on_clean_exit(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_step("Step description"):
                pass
        assert any(
            "🟢" in r.message and "Step description" in r.message
            for r in caplog.records
        )

    def test_step_logs_failure_on_exception(
        self, caplog: pytest.LogCaptureFixture
    ) -> Never:
        with caplog.at_level(logging.ERROR):
            with demo_step("Failing step"):
                raise ValueError("boom")
        assert any(
            "🔴" in r.message and "Failing step" in r.message
            for r in caplog.records
        )

    def test_step_does_not_reraise_exception(self) -> Never:
        """demo_step accumulates the failure and does not re-raise (DEMOCI-01-003)."""
        with demo_step("Step that fails"):
            raise RuntimeError("expected")
        # execution reaches here — no re-raise

    def test_step_failure_added_to_accumulator(self) -> Never:
        with demo_step("Failing step"):
            raise ValueError("oops")
        assert len(_demo_failures) == 1
        assert "STEP FAILED" in _demo_failures[0]
        assert "Failing step" in _demo_failures[0]

    def test_step_start_is_info_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_step("Info step"):
                pass
        start_records = [r for r in caplog.records if "🚥" in r.message]
        assert start_records
        assert all(r.levelno == logging.INFO for r in start_records)

    def test_step_success_is_info_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_step("Info step"):
                pass
        success_records = [r for r in caplog.records if "🟢" in r.message]
        assert success_records
        assert all(r.levelno == logging.INFO for r in success_records)

    def test_step_failure_is_error_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> Never:
        with caplog.at_level(logging.ERROR):
            with demo_step("Error step"):
                raise ValueError()
        failure_records = [r for r in caplog.records if "🔴" in r.message]
        assert failure_records
        assert all(r.levelno == logging.ERROR for r in failure_records)

    def test_no_failure_log_on_success(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG):
            with demo_step("Clean step"):
                pass
        assert not any("🔴" in r.message for r in caplog.records)

    def test_no_success_log_on_failure(
        self, caplog: pytest.LogCaptureFixture
    ) -> Never:
        with caplog.at_level(logging.DEBUG):
            with demo_step("Bad step"):
                raise ValueError()
        assert not any("🟢" in r.message for r in caplog.records)

    def test_no_failure_added_on_success(self) -> None:
        with demo_step("Clean step"):
            pass
        assert _demo_failures == []


class TestDemoCheck:
    def test_check_logs_start_with_clipboard(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_check("Check description"):
                pass
        assert any(
            "📋" in r.message and "Check description" in r.message
            for r in caplog.records
        )

    def test_check_logs_success_with_checkmark(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_check("Check description"):
                pass
        assert any(
            "✅" in r.message and "Check description" in r.message
            for r in caplog.records
        )

    def test_check_logs_failure_with_x(
        self, caplog: pytest.LogCaptureFixture
    ) -> Never:
        with caplog.at_level(logging.ERROR):
            with demo_check("Failing check"):
                raise AssertionError("not found")
        assert any(
            "❌" in r.message and "Failing check" in r.message
            for r in caplog.records
        )

    def test_check_does_not_reraise_exception(self) -> Never:
        """demo_check accumulates the failure and does not re-raise (DEMOCI-01-003)."""
        with demo_check("Check that fails"):
            raise AssertionError("missing")
        # execution reaches here — no re-raise

    def test_check_failure_added_to_accumulator(self) -> Never:
        with demo_check("Failing check"):
            raise AssertionError("bad state")
        assert len(_demo_failures) == 1
        assert "CHECK FAILED" in _demo_failures[0]
        assert "Failing check" in _demo_failures[0]

    def test_check_start_is_info_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_check("Info check"):
                pass
        start_records = [r for r in caplog.records if "📋" in r.message]
        assert start_records
        assert all(r.levelno == logging.INFO for r in start_records)

    def test_check_success_is_info_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_check("Info check"):
                pass
        success_records = [r for r in caplog.records if "✅" in r.message]
        assert success_records
        assert all(r.levelno == logging.INFO for r in success_records)

    def test_check_failure_is_error_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> Never:
        with caplog.at_level(logging.ERROR):
            with demo_check("Error check"):
                raise AssertionError()
        failure_records = [r for r in caplog.records if "❌" in r.message]
        assert failure_records
        assert all(r.levelno == logging.ERROR for r in failure_records)

    def test_no_failure_log_on_success(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG):
            with demo_check("Clean check"):
                pass
        assert not any("❌" in r.message for r in caplog.records)

    def test_no_success_log_on_failure(
        self, caplog: pytest.LogCaptureFixture
    ) -> Never:
        with caplog.at_level(logging.DEBUG):
            with demo_check("Bad check"):
                raise AssertionError()
        assert not any("✅" in r.message for r in caplog.records)

    def test_no_failure_added_on_success(self) -> None:
        with demo_check("Clean check"):
            pass
        assert _demo_failures == []


class TestDemoAccumulator:
    def test_reset_clears_failures(self) -> None:
        _demo_failures.append("prior failure")
        reset_demo_failures()
        assert _demo_failures == []

    def test_assert_success_raises_when_failures_present(self) -> None:
        _demo_failures.append("STEP FAILED: foo — ValueError()")
        with pytest.raises(DemoFailureError):
            assert_demo_success()

    def test_assert_success_does_not_raise_when_no_failures(self) -> None:
        assert _demo_failures == []
        assert_demo_success()  # should not raise

    def test_demo_failure_error_carries_failures_list(self) -> None:
        msg = "STEP FAILED: bar — RuntimeError(boom)"
        _demo_failures.append(msg)
        with pytest.raises(DemoFailureError) as exc_info:
            assert_demo_success()
        assert msg in exc_info.value.failures

    def test_multiple_failures_accumulated(self) -> Never:
        with demo_step("Step 1"):
            raise ValueError("v1")
        with demo_check("Check 1"):
            raise AssertionError("a1")
        with demo_step("Step 2"):
            raise RuntimeError("r1")
        assert len(_demo_failures) == 3

    def test_assert_success_message_includes_count(self) -> None:
        _demo_failures.extend(["f1", "f2"])
        with pytest.raises(DemoFailureError, match="2 demo failure"):
            assert_demo_success()

    def test_is_subclass_of_vultron_error(self) -> None:
        from vultron.errors import VultronError

        assert issubclass(DemoFailureError, VultronError)

    def test_demo_failure_error_str_includes_each_failure(self) -> None:
        """str(DemoFailureError) must list every recorded failure (not just count)."""
        failures = [
            "STEP FAILED: step-a — ValueError(x)",
            "CHECK FAILED: check-b — AssertionError(y)",
        ]
        err = DemoFailureError("2 demo failure(s)", failures=failures)
        s = str(err)
        assert "STEP FAILED: step-a — ValueError(x)" in s
        assert "CHECK FAILED: check-b — AssertionError(y)" in s

    def test_demo_failure_error_str_count_matches_listed_items(self) -> None:
        """str(DemoFailureError) count prefix must equal number of listed items."""
        failures = ["STEP FAILED: a — E()", "CHECK FAILED: b — E()"]
        err = DemoFailureError("2 demo failure(s)", failures=failures)
        s = str(err)
        assert s.startswith("2 demo failure")


class TestDemoGate:
    """Tests for demo_gate — DEMOCI-01-007, EDF-06-005.

    Every test exercises the real context manager; nullcontext is never used
    here.  That is the explicit requirement: a test that patches demo_gate out
    with nullcontext does not validate gating behaviour and would repeat the
    oversight that let the advisory RM.VALID gate go unnoticed.
    """

    @pytest.mark.spec("DEMOCI-01-007")
    @pytest.mark.spec("EDF-06-005")
    def test_gate_passes_dependent_step_runs(self) -> None:
        """When the gate check succeeds the full body executes (AC-4)."""
        ran = []
        with demo_gate("precondition"):
            ran.append("check passed")
            ran.append("dependent step ran")
        assert ran == ["check passed", "dependent step ran"]

    @pytest.mark.spec("DEMOCI-01-007")
    @pytest.mark.spec("EDF-06-005")
    def test_gate_fails_dependent_step_does_not_run(self) -> Never:
        """When the gate check fails, code after the failure inside the body is skipped (AC-4).

        The failing assertion exits the ``with`` block immediately.  The
        dependent step marker is placed *after* the failing assertion inside
        the same block; it is never reached.
        """
        ran = []
        with demo_gate("precondition"):
            # A demo precondition fails as an AssertionError; pytest.fail()
            # raises a BaseException the gate does not catch.
            raise AssertionError("gate fails here")
            ran.append("dependent step ran")  # unreachable
        assert ran == [], "dependent step must not have run when gate failed"

    @pytest.mark.spec("DEMOCI-01-007")
    def test_gate_failure_recorded_in_accumulator(self) -> Never:
        """A failed gate records 'GATE FAILED' in the accumulator (AC-4)."""
        with demo_gate("failing gate"):
            raise ValueError("precondition not met")
        assert len(_demo_failures) == 1
        assert "GATE FAILED" in _demo_failures[0]
        assert "failing gate" in _demo_failures[0]

    @pytest.mark.spec("DEMOCI-01-007")
    def test_assert_demo_success_raises_for_gate_only_failure(self) -> Never:
        """assert_demo_success() raises DemoFailureError when only a gate failed (AC-4)."""
        with demo_gate("the only failure"):
            raise AssertionError("state not ready")
        with pytest.raises(DemoFailureError):
            assert_demo_success()

    def test_gate_does_not_reraise_to_outer_scope(self) -> Never:
        """The gate suppresses its exception — outer code always continues (DEMOCI-01-003)."""
        outer_ran = []
        with demo_gate("gate"):
            raise RuntimeError("gate failure")
        outer_ran.append("outer code ran")
        assert outer_ran == ["outer code ran"]

    def test_gate_logs_start_with_roadworks_on_entry(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_gate("check description"):
                pass
        assert any(
            "🚧" in r.message and "check description" in r.message
            for r in caplog.records
        )

    def test_gate_logs_open_on_pass(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_gate("check description"):
                pass
        assert any(
            "🔓" in r.message and "check description" in r.message
            for r in caplog.records
        )

    def test_gate_logs_locked_on_failure(
        self, caplog: pytest.LogCaptureFixture
    ) -> Never:
        with caplog.at_level(logging.ERROR):
            with demo_gate("failing gate"):
                raise ValueError("nope")
        assert any(
            "🔒" in r.message and "failing gate" in r.message
            for r in caplog.records
        )

    def test_gate_entry_log_is_info_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_gate("level check"):
                pass
        entry_records = [r for r in caplog.records if "🚧" in r.message]
        assert entry_records
        assert all(r.levelno == logging.INFO for r in entry_records)

    def test_gate_pass_log_is_info_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO):
            with demo_gate("level check"):
                pass
        pass_records = [r for r in caplog.records if "🔓" in r.message]
        assert pass_records
        assert all(r.levelno == logging.INFO for r in pass_records)

    def test_gate_failure_log_is_error_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> Never:
        with caplog.at_level(logging.ERROR):
            with demo_gate("level check"):
                raise ValueError()
        fail_records = [r for r in caplog.records if "🔒" in r.message]
        assert fail_records
        assert all(r.levelno == logging.ERROR for r in fail_records)

    def test_no_failure_added_on_success(self) -> None:
        with demo_gate("clean gate"):
            pass
        assert _demo_failures == []

    def test_no_open_log_on_failure(
        self, caplog: pytest.LogCaptureFixture
    ) -> Never:
        with caplog.at_level(logging.DEBUG):
            with demo_gate("failing gate"):
                raise ValueError()
        assert not any("🔓" in r.message for r in caplog.records)

    def test_no_locked_log_on_success(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG):
            with demo_gate("passing gate"):
                pass
        assert not any("🔒" in r.message for r in caplog.records)


class TestUnboundLocalErrorRegression:
    """Regression for issue #2191.

    Variables assigned only inside a failing demo_step block were unbound
    after the block, causing UnboundLocalError when referenced outside it.
    Fix: initialize the variable to None before entering the with block so
    that callers receive None (rather than an unbound-variable crash) when
    the step fails.
    """

    def test_receiver_validates_report_returns_none_on_trigger_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """receiver_validates_report must return None (not raise UnboundLocalError)
        when post_to_trigger raises inside the demo_step block."""
        from unittest.mock import MagicMock

        import vultron.demo.helpers.workflow.report as workflow_mod

        monkeypatch.setattr(
            "vultron.demo.actor_session.binding.post_to_trigger",
            MagicMock(side_effect=RuntimeError("trigger failed")),
        )
        # The case copy is present, so the answer's gate opens and the
        # failing trigger is what this test exercises (#5464).
        monkeypatch.setattr(
            workflow_mod, "wait_for_case_for_offer", MagicMock()
        )

        receiver = MagicMock()
        receiver.id_ = "http://example.com/api/v2/actors/vendor-1"

        result = workflow_mod.receiver_validates_report(
            receiver_client=MagicMock(),
            receiver=receiver,
            offer_id="offer-abc",
        )
        assert result == {}
        assert len(_demo_failures) == 1
        assert _demo_failures[0].startswith("STEP FAILED")

    def test_receiver_engages_case_returns_none_on_trigger_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """receiver_engages_case must return None (not raise UnboundLocalError)
        when post_to_trigger raises inside the demo_step block."""
        from unittest.mock import MagicMock

        import vultron.demo.helpers.workflow as workflow_mod

        monkeypatch.setattr(
            "vultron.demo.actor_session.binding.post_to_trigger",
            MagicMock(side_effect=RuntimeError("trigger failed")),
        )

        receiver = MagicMock()
        receiver.id_ = "http://example.com/api/v2/actors/vendor-1"

        result = workflow_mod.receiver_engages_case(
            receiver_client=MagicMock(),
            receiver=receiver,
            case_id="case-abc",
        )
        assert result == {}

    def test_reporter_submits_report_no_unbound_error_on_trigger_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """reporter_submits_report must not raise UnboundLocalError when
        post_to_trigger raises inside the demo_step block (regression for #2191).

        `result` is initialized to None before the block; the guard
        `if result is not None else {}` must be reached, not an unbound
        variable access.  A downstream error (e.g. VultronActivityConstructionError
        from parse_submit_report_offer receiving an empty dict) is expected and
        acceptable — it is not the regression being guarded against.
        """
        from unittest.mock import MagicMock

        import vultron.demo.helpers.workflow as workflow_mod

        monkeypatch.setattr(
            "vultron.demo.actor_session.binding.post_to_trigger",
            MagicMock(side_effect=RuntimeError("trigger failed")),
        )

        reporter = MagicMock()
        reporter.id_ = "http://example.com/api/v2/actors/reporter-1"
        receiver = MagicMock()
        receiver.id_ = "http://example.com/api/v2/actors/vendor-1"

        try:
            workflow_mod.reporter_submits_report(
                receiver_client=MagicMock(),
                reporter=reporter,
                receiver=receiver,
                reporter_client=MagicMock(),
            )
        except UnboundLocalError as exc:
            pytest.fail(
                f"reporter_submits_report raised UnboundLocalError: {exc!r}"
            )
        except Exception:  # noqa: BLE001, S110  # ruff-baseline #3989
            pass  # downstream errors (e.g. VultronActivityConstructionError) are expected
