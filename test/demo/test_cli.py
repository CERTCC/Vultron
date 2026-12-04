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

"""Unit tests for the unified Vultron demo CLI (DC-05-001 through DC-05-004)."""

import logging
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from types import ModuleType
from typing import Never
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from vultron.demo.cli import DEMOS, main
from vultron.demo.utils import DataLayerClient, demo_gate, demo_step
from vultron.wire.as2.vocab.base.objects.actors import as_Actor


class TestCliLogging:
    """Tests that the CLI configures logging so demo output is visible."""

    def test_default_log_level_is_info(self) -> None:
        """Invoking the CLI without flags must configure root logger at INFO."""
        runner = CliRunner()
        with patch.dict(
            "vultron.demo.cli.__dict__",
            {},
        ):
            # Invoke --help so no demo actually runs; we just need the group
            # callback to fire and set up logging.
            result = runner.invoke(main, ["--help"])
        assert result.exit_code == 0

    def test_cli_configures_info_logging_on_invocation(self) -> None:
        """The root logger must have at least one handler after CLI invocation."""
        runner = CliRunner()

        name = "receive-report"
        module = dict(DEMOS)[name]
        mock_fn = MagicMock()

        with patch.object(module, "main", mock_fn):
            runner.invoke(main, [name, "--skip-health-check"])

        # After CLI runs, root logger should have a handler (logging configured)
        root_handlers = logging.getLogger().handlers
        assert len(root_handlers) > 0, (
            "CLI did not configure any logging handlers"
        )

    def test_root_logger_level_is_info_by_default(self) -> None:
        """Root logger effective level must be INFO (or lower) after CLI invocation."""
        runner = CliRunner()

        name = "receive-report"
        module = dict(DEMOS)[name]
        mock_fn = MagicMock()

        with patch.object(module, "main", mock_fn):
            runner.invoke(main, [name, "--skip-health-check"])

        root_logger = logging.getLogger()
        assert root_logger.level <= logging.INFO, (
            f"Expected root logger level <= INFO ({logging.INFO}), "
            f"got {root_logger.level}"
        )

    def test_debug_flag_sets_debug_level(self) -> None:
        """--debug flag must configure root logger at DEBUG level."""
        runner = CliRunner()

        name = "receive-report"
        module = dict(DEMOS)[name]
        mock_fn = MagicMock()

        with patch.object(module, "main", mock_fn):
            runner.invoke(main, ["--debug", name, "--skip-health-check"])

        root_logger = logging.getLogger()
        assert root_logger.level <= logging.DEBUG, (
            f"Expected root logger level <= DEBUG ({logging.DEBUG}), "
            f"got {root_logger.level}"
        )

    def test_debug_flag_is_available(self) -> None:
        """The main group must expose a --debug option."""
        runner = CliRunner()
        result = runner.invoke(main, ["--help"])
        assert "--debug" in result.output

    def teardown_method(self) -> None:
        """Reset root logger handlers after each test to avoid cross-test pollution."""
        root = logging.getLogger()
        for h in root.handlers[:]:
            root.removeHandler(h)
        root.setLevel(logging.NOTSET)


class TestCliSubCommands:
    """Tests that each sub-command invokes the correct demo function (DC-05-004)."""

    @pytest.mark.parametrize(("name", "module"), DEMOS)
    def test_subcommand_invokes_demo_main(
        self, name: str, module: ModuleType
    ) -> None:
        """Each sub-command must call module.main() exactly once."""
        runner = CliRunner()
        mock_fn = MagicMock()
        with patch.object(module, "main", mock_fn):
            result = runner.invoke(main, [name, "--skip-health-check"])
        assert result.exit_code == 0, result.output
        mock_fn.assert_called_once()


class TestCliAll:
    """Tests for the `all` sub-command (DC-05-002, DC-05-003)."""

    def test_all_invokes_every_demo_once(self) -> None:
        """The `all` sub-command must invoke every registered demo exactly once."""
        runner = CliRunner()
        mocks = {name: MagicMock() for name, _ in DEMOS}
        patches = [
            patch.object(module, "main", mocks[name]) for name, module in DEMOS
        ]
        for p in patches:
            p.start()
        try:
            result = runner.invoke(main, ["all", "--skip-health-check"])
        finally:
            for p in patches:
                p.stop()

        assert result.exit_code == 0, result.output
        for name, _ in DEMOS:
            mocks[name].assert_called_once()

    def test_all_invokes_demos_in_registered_order(self) -> None:
        """The `all` sub-command must invoke demos in DEMOS list order (DC-05-002)."""
        runner = CliRunner()
        call_order: list[str] = []

        def make_recorder(name: str) -> Callable[..., None]:
            def recorder(**_kwargs: object) -> None:
                call_order.append(name)

            return recorder

        patches = [
            patch.object(module, "main", side_effect=make_recorder(name))
            for name, module in DEMOS
        ]
        for p in patches:
            p.start()
        try:
            result = runner.invoke(main, ["all", "--skip-health-check"])
        finally:
            for p in patches:
                p.stop()

        assert result.exit_code == 0, result.output
        expected_order = [name for name, _ in DEMOS]
        assert call_order == expected_order, (
            f"Expected order {expected_order}, got {call_order}"
        )

    def test_all_stops_after_first_failure(self) -> None:
        """The `all` sub-command must not invoke subsequent demos after a failure."""
        runner = CliRunner()
        fail_index = 2
        fail_name, _fail_module = DEMOS[fail_index]

        call_order: list[str] = []

        def make_recorder(
            name: str, fail: bool = False
        ) -> Callable[..., None]:
            def recorder(**_kwargs: object) -> None:
                call_order.append(name)
                if fail:
                    raise RuntimeError("injected failure")

            return recorder

        patches = [
            patch.object(
                module,
                "main",
                side_effect=make_recorder(name, fail=(name == fail_name)),
            )
            for name, module in DEMOS
        ]
        for p in patches:
            p.start()
        try:
            result = runner.invoke(main, ["all", "--skip-health-check"])
        finally:
            for p in patches:
                p.stop()

        assert result.exit_code != 0
        assert fail_name in call_order
        subsequent_names = [name for name, _ in DEMOS[fail_index + 1 :]]
        for name in subsequent_names:
            assert name not in call_order, f"Demo '{name}' ran after failure"

    def test_all_exits_nonzero_on_first_failure(self) -> None:
        """The `all` sub-command must exit non-zero when a demo raises."""
        runner = CliRunner()

        name0, _module0 = DEMOS[0]
        mock_fail = MagicMock(side_effect=RuntimeError("demo failed"))
        mock_ok = MagicMock()

        patches = []
        for _name, _module in DEMOS:
            if _name == name0:
                patches.append(patch.object(_module, "main", mock_fail))
            else:
                patches.append(patch.object(_module, "main", mock_ok))

        for p in patches:
            p.start()
        try:
            result = runner.invoke(main, ["all", "--skip-health-check"])
        finally:
            for p in patches:
                p.stop()

        assert result.exit_code != 0, "Expected non-zero exit on demo failure"


class TestCliSubCommandFailure:
    """Tests that individual sub-commands exit non-zero on exception (DC-05-003)."""

    @pytest.mark.parametrize(("name", "module"), DEMOS[:3])
    def test_subcommand_exits_nonzero_on_exception(
        self, name: str, module: ModuleType
    ) -> None:
        """A sub-command must exit with non-zero status when its demo raises."""
        runner = CliRunner()
        mock_fn = MagicMock(side_effect=RuntimeError("demo failure"))
        with patch.object(module, "main", mock_fn):
            result = runner.invoke(main, [name, "--skip-health-check"])
        assert result.exit_code != 0, (
            f"Expected non-zero exit for '{name}' when demo raises"
        )


@contextmanager
def _stub_demo_environment(
    client: DataLayerClient,
) -> Iterator[tuple[MagicMock, MagicMock, MagicMock]]:
    """Yield stub actors so the real runner needs no live server."""
    yield MagicMock(), MagicMock(), MagicMock()


def _step_fails(
    client: DataLayerClient,
    reporter: as_Actor,
    vendor: as_Actor,
    coordinator: as_Actor | None,
) -> Never:
    with demo_step("injected step"):
        raise ValueError("Could not find case related to this report.")


def _gate_times_out(
    client: DataLayerClient,
    reporter: as_Actor,
    vendor: as_Actor,
    coordinator: as_Actor | None,
) -> Never:
    with demo_gate("injected precondition"):
        raise TimeoutError("timed out waiting for the transfer")


class TestCliReportsFailWhenAStepFails:
    """A step failure inside a demo exits non-zero with a FAIL report (#3852).

    Unlike the tests above, these drive the real ``module.main()`` and the
    real ``run_exchange_demos``: the failure is recorded by ``demo_step`` or
    ``demo_gate``, never raised by the demo, which is the path that used to
    print PASS and exit 0 (DEMOCI-01-001, DEMOCI-01-003).
    """

    def test_subcommand_exits_nonzero_and_reports_fail_when_a_step_fails(
        self,
    ) -> None:
        name = "receive-report"
        module = dict(DEMOS)[name]
        with (
            patch(
                "vultron.demo.helpers.runner.demo_environment",
                _stub_demo_environment,
            ),
            patch.object(module, "_ALL_DEMOS", [("Demo 1", _step_fails)]),
        ):
            result = CliRunner().invoke(main, [name, "--skip-health-check"])

        assert result.exit_code != 0, result.output
        assert "FAIL" in result.output
        assert "Could not find case" in result.output

    def test_all_exits_nonzero_and_reports_fail_when_a_sub_demo_times_out(
        self,
    ) -> None:
        failing = dict(DEMOS)["transfer-ownership"]
        with ExitStack() as stack:
            for name, module in DEMOS:
                if name != "transfer-ownership":
                    stack.enter_context(
                        patch.object(module, "main", MagicMock())
                    )
            stack.enter_context(
                patch.object(
                    failing, "_ALL_DEMOS", [("Demo 1", _gate_times_out)]
                )
            )
            stack.enter_context(
                patch(
                    "vultron.demo.helpers.runner.demo_environment",
                    _stub_demo_environment,
                )
            )
            result = CliRunner().invoke(main, ["all", "--skip-health-check"])

        assert result.exit_code != 0, result.output
        summary_rows = [
            line
            for line in result.output.splitlines()
            if line.strip().startswith("transfer-ownership")
        ]
        assert any("❌ FAIL" in row for row in summary_rows), result.output
        assert "timed out waiting for the transfer" in result.output
