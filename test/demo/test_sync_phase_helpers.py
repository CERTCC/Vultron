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

"""Helper-level tests for the shared replica sync-verification helpers.

``wait_for_replica_ledger_coverage`` and ``run_sync_verification_phase`` in
``vultron/demo/helpers/sync/`` replace the per-scenario copies of the
read-authority-tail-then-poll-each-replica loop and of the sync-verification
story fragment (DEMOMA-23-005, DEMOMA-23-007, #3846).  The eight per-scenario
"skip the coverage wait when the Reporter case never arrives" tests collapsed
into this module.

Every test runs the real ``demo_gate`` / ``demo_check`` context managers —
patching them out with ``nullcontext`` would let the assertion propagate and
prove nothing (vultron/demo/AGENTS.md § causal gating, rule 8).
"""

from collections.abc import Callable
from contextlib import ExitStack
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

import vultron.demo.helpers.sync.ledger as sync_ledger
import vultron.demo.helpers.sync.phase as sync_phase
from test.support.signatures import signature_of
from vultron.demo.helpers.polling import (
    CROSS_CONTAINER_TIMEOUT,
    LATE_JOINER_COVERAGE_TIMEOUT,
    LEDGER_COVERAGE_TIMEOUT,
    wait_for_contiguous_ledger_coverage,
)
from vultron.demo.helpers.sync import (
    run_sync_verification_phase,
    wait_for_replica_ledger_coverage,
)
from vultron.demo.utils import DataLayerClient
from vultron.demo.utils.failures import _demo_failures

#: Clear the process-global failure accumulator around every test.
pytestmark = pytest.mark.usefixtures("fresh_demo_failures")

_CASE_ID = "urn:uuid:test-case-3846-0001"
_TAIL = [{"log_index": 5, "entry_hash": "abc123def456789a"}]


def _client(name: str) -> MagicMock:
    client = MagicMock(name=name)
    client.base_url = f"http://{name}:7999/api/v2"
    client.actor_id = f"http://{name}:7999/api/v2/actors/{name}"
    return client


def _capture_coverage_timeouts() -> tuple[
    dict[int, float], Callable[[Any, Any, Any, Any], None]
]:
    """Return ``(timeouts_by_client_id, fake_wait)`` recording each call."""
    timeouts: dict[int, float] = {}

    def _fake(
        client: DataLayerClient,
        case_id: str,
        expected_tail_index: int,
        timeout_seconds: float,
    ) -> None:
        timeouts[id(client)] = timeout_seconds

    return timeouts, _fake


# ---------------------------------------------------------------------------
# wait_for_replica_ledger_coverage (DEMOMA-23-005)
# ---------------------------------------------------------------------------


class TestWaitForReplicaLedgerCoverage:
    def test_skips_every_replica_wait_when_authority_tail_is_empty(
        self,
    ) -> None:
        """No authority entries → nothing to cover → no per-replica poll.

        The one failure recorded names the *authority*: the writer is at
        fault, not the fan-out, so no replica-side check may be left to blame
        "replication did not complete" (EDF-06-005).
        """
        coverage = MagicMock()
        auth = _client("auth")
        with (
            patch.object(
                sync_ledger, "_get_log_entries_for_case", return_value=[]
            ),
            patch.object(
                sync_ledger, "wait_for_contiguous_ledger_coverage", coverage
            ),
        ):
            wait_for_replica_ledger_coverage(
                auth_client=auth,
                replicas=[(_client("r1"), "R1"), (_client("r2"), "R2")],
                case_id=_CASE_ID,
            )
        coverage.assert_not_called()
        (failure,) = _demo_failures
        assert failure.startswith("GATE FAILED")
        assert auth.base_url in failure
        assert "holds no CaseLedgerEntry" in failure
        assert "R1" not in failure
        assert "R2" not in failure

    def test_polls_every_replica_in_order_against_the_authority_tail(
        self,
    ) -> None:
        replicas = [(_client(f"r{i}"), f"R{i}") for i in range(3)]
        calls: list[tuple[int, int]] = []

        def _fake(
            client: DataLayerClient,
            case_id: str,
            expected_tail_index: int,
            timeout_seconds: float,
        ) -> None:
            assert case_id == _CASE_ID
            calls.append((id(client), expected_tail_index))

        with (
            patch.object(
                sync_ledger, "_get_log_entries_for_case", return_value=_TAIL
            ),
            patch.object(
                sync_ledger, "wait_for_contiguous_ledger_coverage", _fake
            ),
        ):
            wait_for_replica_ledger_coverage(
                auth_client=_client("auth"),
                replicas=replicas,
                case_id=_CASE_ID,
            )
        assert calls == [(id(c), 5) for c, _ in replicas]

    def test_budgets_never_fall_below_what_any_scenario_carried_before(
        self,
    ) -> None:
        """The shared defaults are the widest budgets the copies used (#1911, #2337).

        Before extraction the early-replica budget was the primitive's 30 s
        default in three scenarios (15 s fired under CI load, #1911) and every
        late joiner had 45 s; sharing the loop must not tighten either.
        """
        primitive_default = (
            signature_of(wait_for_contiguous_ledger_coverage)
            .parameters["timeout_seconds"]
            .default
        )
        assert LEDGER_COVERAGE_TIMEOUT == primitive_default >= 30.0
        assert LATE_JOINER_COVERAGE_TIMEOUT >= 45.0
        assert LATE_JOINER_COVERAGE_TIMEOUT > LEDGER_COVERAGE_TIMEOUT

    def test_late_joiner_gets_late_joiner_budget_and_others_the_default(
        self,
    ) -> None:
        """Late joiners catch up from genesis and get the extended budget."""
        early, late = _client("early"), _client("late")
        timeouts, fake = _capture_coverage_timeouts()
        with (
            patch.object(
                sync_ledger, "_get_log_entries_for_case", return_value=_TAIL
            ),
            patch.object(
                sync_ledger, "wait_for_contiguous_ledger_coverage", fake
            ),
        ):
            wait_for_replica_ledger_coverage(
                auth_client=_client("auth"),
                replicas=[(early, "Early"), (late, "Late")],
                case_id=_CASE_ID,
                late_joiners=(late,),
            )
        assert timeouts[id(late)] == LATE_JOINER_COVERAGE_TIMEOUT
        assert timeouts[id(early)] == LEDGER_COVERAGE_TIMEOUT

    def test_default_timeout_parameter_is_honoured_for_early_replicas(
        self,
    ) -> None:
        """A scenario may pass another named constant; late joiners keep theirs."""
        early, late = _client("early"), _client("late")
        timeouts, fake = _capture_coverage_timeouts()
        with (
            patch.object(
                sync_ledger, "_get_log_entries_for_case", return_value=_TAIL
            ),
            patch.object(
                sync_ledger, "wait_for_contiguous_ledger_coverage", fake
            ),
        ):
            wait_for_replica_ledger_coverage(
                auth_client=_client("auth"),
                replicas=[(early, "Early"), (late, "Late")],
                case_id=_CASE_ID,
                late_joiners=(late,),
                default_timeout=CROSS_CONTAINER_TIMEOUT,
            )
        assert timeouts[id(early)] == CROSS_CONTAINER_TIMEOUT
        assert timeouts[id(late)] == LATE_JOINER_COVERAGE_TIMEOUT

    def test_replica_timeout_is_accumulated_and_the_loop_continues(
        self,
    ) -> None:
        """A raising per-replica wait is recorded, not propagated (DEMOCI-01-014)."""
        first, second = _client("first"), _client("second")
        polled: list[int] = []

        def _fake(
            client: DataLayerClient,
            case_id: str,
            expected_tail_index: int,
            timeout_seconds: float,
        ) -> None:
            polled.append(id(client))
            if client is first:
                raise AssertionError("Timed out waiting for coverage")

        with (
            patch.object(
                sync_ledger, "_get_log_entries_for_case", return_value=_TAIL
            ),
            patch.object(
                sync_ledger, "wait_for_contiguous_ledger_coverage", _fake
            ),
        ):
            wait_for_replica_ledger_coverage(
                auth_client=_client("auth"),
                replicas=[(first, "First"), (second, "Second")],
                case_id=_CASE_ID,
            )
        assert polled == [id(first), id(second)]
        failures = _demo_failures
        assert len(failures) == 1
        assert "First ledger coverage" in failures[0]

    def test_returns_only_the_replicas_whose_wait_passed(self) -> None:
        """The covered list lets a caller gate dependent steps (EDF-06-005)."""
        first, second = _client("first"), _client("second")

        def _fake(
            client: DataLayerClient,
            case_id: str,
            expected_tail_index: int,
            timeout_seconds: float,
        ) -> None:
            if client is first:
                raise AssertionError("Timed out waiting for coverage")

        with (
            patch.object(
                sync_ledger, "_get_log_entries_for_case", return_value=_TAIL
            ),
            patch.object(
                sync_ledger, "wait_for_contiguous_ledger_coverage", _fake
            ),
        ):
            covered = wait_for_replica_ledger_coverage(
                auth_client=_client("auth"),
                replicas=[(first, "First"), (second, "Second")],
                case_id=_CASE_ID,
            )
        assert covered == [second]

    def test_empty_authority_tail_covers_no_replica(self) -> None:
        """Nothing to cover → nothing covered → dependent checks are skipped."""
        replicas = [(_client("r1"), "R1"), (_client("r2"), "R2")]
        with patch.object(
            sync_ledger, "_get_log_entries_for_case", return_value=[]
        ):
            covered = wait_for_replica_ledger_coverage(
                auth_client=_client("auth"),
                replicas=replicas,
                case_id=_CASE_ID,
            )
        assert covered == []

    def test_causal_wait_records_gate_failure(self) -> None:
        """Pre-notes use: a coverage timeout is a GATE FAILED (EDF-06-005)."""
        with (
            patch.object(
                sync_ledger, "_get_log_entries_for_case", return_value=_TAIL
            ),
            patch.object(
                sync_ledger,
                "wait_for_contiguous_ledger_coverage",
                side_effect=AssertionError("timed out"),
            ),
        ):
            wait_for_replica_ledger_coverage(
                auth_client=_client("auth"),
                replicas=[(_client("r"), "Reporter")],
                case_id=_CASE_ID,
            )
        (failure,) = _demo_failures
        assert failure.startswith("GATE FAILED")
        assert "Reporter ledger coverage (sync-verification phase)" in failure


# ---------------------------------------------------------------------------
# run_sync_verification_phase (DEMOMA-23-007)
# ---------------------------------------------------------------------------


#: The ``sync`` submodule each phase-helper collaborator is looked up in.
_COLLABORATOR_MODULES = {
    "wait_for_case_on_container": sync_phase,
    "_get_log_entries_for_case": sync_ledger,
    "wait_for_contiguous_ledger_coverage": sync_ledger,
    "wait_for_participants_on_replicas": sync_phase,
    "verify_replica_state": sync_phase,
}


def _phase_patches(**overrides: Any) -> dict[str, MagicMock]:
    """Patch every collaborator of the phase helper where it is looked up."""
    defaults = {
        "wait_for_case_on_container": MagicMock(),
        "_get_log_entries_for_case": MagicMock(return_value=_TAIL),
        "wait_for_contiguous_ledger_coverage": MagicMock(),
        "wait_for_participants_on_replicas": MagicMock(),
        "verify_replica_state": MagicMock(),
    }
    defaults.update(overrides)
    return defaults


def _run_phase(mocks: dict[str, MagicMock], **kwargs: Any) -> None:
    """Run the phase helper with every collaborator in *mocks* patched."""
    with ExitStack() as stack:
        for name, replacement in mocks.items():
            stack.enter_context(
                patch.object(_COLLABORATOR_MODULES[name], name, replacement)
            )
        run_sync_verification_phase(**kwargs)


class TestRunSyncVerificationPhase:
    def _kwargs(
        self,
        reporter: MagicMock,
        auth: MagicMock,
        replicas: list[tuple[MagicMock, str]],
        **extra: Any,
    ) -> dict[str, Any]:
        base = dict(
            auth_client=auth,
            auth_label="Authority",
            auth_actor_id="urn:test:authority",
            reporter_client=reporter,
            reporter_actor_id="urn:test:reporter",
            replicas=replicas,
            case_id=_CASE_ID,
        )
        base.update(extra)
        return base

    def test_skips_coverage_wait_when_reporter_case_not_seeded(self) -> None:
        """The SYNC-15 gate skips the coverage waits when the Reporter lacks the case.

        Collapses the eight identical per-scenario tests (AC-5, #3846).
        """
        reporter, auth, other = (
            _client("reporter"),
            _client("auth"),
            _client("o"),
        )
        mocks = _phase_patches(
            wait_for_case_on_container=MagicMock(
                side_effect=AssertionError("timed out waiting for case")
            )
        )
        _run_phase(
            mocks,
            **self._kwargs(
                reporter, auth, [(reporter, "Reporter"), (other, "Other")]
            ),
        )
        mocks["wait_for_contiguous_ledger_coverage"].assert_not_called()
        (failure,) = _demo_failures
        assert failure.startswith("GATE FAILED")
        assert "SYNC-15" in failure

    def test_composes_gate_coverage_participants_and_state_checks_in_order(
        self,
    ) -> None:
        reporter, auth, late = (
            _client("reporter"),
            _client("auth"),
            _client("l"),
        )
        order: list[str] = []
        mocks = _phase_patches(
            wait_for_case_on_container=MagicMock(
                side_effect=lambda **kw: order.append("reporter-case")
            ),
            wait_for_contiguous_ledger_coverage=MagicMock(
                side_effect=lambda **kw: order.append("coverage")
            ),
            wait_for_participants_on_replicas=MagicMock(
                side_effect=lambda **kw: order.append("participants")
            ),
            verify_replica_state=MagicMock(
                side_effect=lambda **kw: order.append("state")
            ),
        )
        _run_phase(
            mocks,
            **self._kwargs(
                reporter,
                auth,
                [(reporter, "Reporter"), (late, "Late")],
                expected_participant_ids={"a", "b"},
                late_joiners=(late,),
                state_checks=[(reporter, "Reporter"), (late, "Late")],
            ),
        )
        assert order == [
            "reporter-case",
            "coverage",
            "coverage",
            "participants",
            "state",
            "state",
        ]
        mocks["wait_for_case_on_container"].assert_called_once_with(
            client=reporter, case_id=_CASE_ID
        )
        mocks["wait_for_participants_on_replicas"].assert_called_once_with(
            replica_clients=[reporter, late],
            case_id=_CASE_ID,
            expected_actor_ids={"a", "b"},
            late_joiners=(late,),
        )
        state_calls = mocks["verify_replica_state"].call_args_list
        assert [c.kwargs["replica_client"] for c in state_calls] == [
            reporter,
            late,
        ]
        assert all(c.kwargs["auth_client"] is auth for c in state_calls)
        assert all(
            c.kwargs["vendor_actor_id"] == "urn:test:authority"
            and c.kwargs["reporter_actor_id"] == "urn:test:reporter"
            for c in state_calls
        )
        assert _demo_failures == []

    def test_declares_no_participant_wait_when_no_participants_expected(
        self,
    ) -> None:
        """rcv-reject declares no participant set: no participant poll runs."""
        reporter, auth = _client("reporter"), _client("auth")
        mocks = _phase_patches()
        _run_phase(
            mocks, **self._kwargs(reporter, auth, [(reporter, "Reporter")])
        )
        mocks["wait_for_participants_on_replicas"].assert_not_called()
        mocks["verify_replica_state"].assert_not_called()
        mocks["wait_for_contiguous_ledger_coverage"].assert_called_once()

    def test_late_joiners_and_coverage_budgets_reach_the_coverage_loop(
        self,
    ) -> None:
        reporter, auth, late = (
            _client("reporter"),
            _client("auth"),
            _client("l"),
        )
        timeouts, fake = _capture_coverage_timeouts()
        mocks = _phase_patches(wait_for_contiguous_ledger_coverage=fake)
        _run_phase(
            mocks,
            **self._kwargs(
                reporter,
                auth,
                [(reporter, "Reporter"), (late, "Late")],
                late_joiners=(late,),
            ),
        )
        assert timeouts[id(reporter)] == LEDGER_COVERAGE_TIMEOUT
        assert timeouts[id(late)] == LATE_JOINER_COVERAGE_TIMEOUT

    def test_state_check_is_skipped_for_a_replica_whose_coverage_gate_failed(
        self,
    ) -> None:
        """One causal event → one recorded failure, not a cascade (#1911, #2361).

        Successor to rv's ``test_sync_verification_skips_replica_check_when_
        ledger_coverage_times_out``: the state comparison depends on coverage,
        so an unmet coverage gate must prevent it (EDF-06-005) — for the failed
        replica only; a replica that covered is still compared.
        """
        reporter, auth, other = (
            _client("reporter"),
            _client("auth"),
            _client("o"),
        )

        def _coverage(
            client: DataLayerClient,
            case_id: str,
            expected_tail_index: int,
            timeout_seconds: float,
        ) -> None:
            if client is reporter:
                raise AssertionError("Timed out waiting for coverage")

        mocks = _phase_patches(wait_for_contiguous_ledger_coverage=_coverage)
        _run_phase(
            mocks,
            **self._kwargs(
                reporter,
                auth,
                [(reporter, "Reporter"), (other, "Other")],
                state_checks=[(reporter, "Reporter"), (other, "Other")],
            ),
        )
        compared = [
            c.kwargs["replica_client"]
            for c in mocks["verify_replica_state"].call_args_list
        ]
        assert compared == [other]
        (failure,) = _demo_failures
        assert failure.startswith("GATE FAILED")
        assert "Reporter ledger coverage" in failure

    def test_state_checks_are_skipped_when_the_reporter_gate_fails(
        self,
    ) -> None:
        reporter, auth = _client("reporter"), _client("auth")
        mocks = _phase_patches(
            wait_for_case_on_container=MagicMock(
                side_effect=AssertionError("timed out waiting for case")
            )
        )
        _run_phase(
            mocks,
            **self._kwargs(
                reporter,
                auth,
                [(reporter, "Reporter")],
                state_checks=[(reporter, "Reporter")],
            ),
        )
        mocks["verify_replica_state"].assert_not_called()
        assert len(_demo_failures) == 1

    def test_state_checks_are_skipped_when_the_authority_tail_is_empty(
        self,
    ) -> None:
        """An empty authority ledger is one GATE FAILED naming the authority.

        The replica-state comparison is not run: it could only add a second,
        misattributed failure ("Replica has no CaseLedgerEntry") for a fault
        that sits with the writer (EDF-06-005).
        """
        reporter, auth = _client("reporter"), _client("auth")
        mocks = _phase_patches(
            _get_log_entries_for_case=MagicMock(return_value=[]),
        )
        _run_phase(
            mocks,
            **self._kwargs(
                reporter,
                auth,
                [(reporter, "Reporter")],
                state_checks=[(reporter, "Reporter")],
            ),
        )
        mocks["wait_for_contiguous_ledger_coverage"].assert_not_called()
        mocks["verify_replica_state"].assert_not_called()
        (failure,) = _demo_failures
        assert failure.startswith("GATE FAILED")
        assert auth.base_url in failure

    def test_state_check_failure_is_accumulated_with_authority_label(
        self,
    ) -> None:
        reporter, auth = _client("reporter"), _client("auth")
        mocks = _phase_patches(
            verify_replica_state=MagicMock(
                side_effect=AssertionError("hash mismatch")
            )
        )
        _run_phase(
            mocks,
            **self._kwargs(
                reporter,
                auth,
                [(reporter, "Reporter")],
                auth_label="Vendor1",
                state_checks=[(reporter, "Reporter")],
            ),
        )
        (failure,) = _demo_failures
        assert failure.startswith("CHECK FAILED")
        assert (
            "Reporter replica matches authoritative Vendor1 state" in failure
        )
