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

"""
BTTestScenario — deep-module test harness for Behavior Tree tests.

Encapsulates the correct BTBridge path for all BT tests (leaf nodes and
composite trees alike), so no test builds blackboard state by hand outside
the proper BT lifecycle.

Per specs/testability.yaml TB-12-001.

Usage
-----
.. code-block:: python

    def test_example(bt_scenario, report, offer):
        result = bt_scenario.run(
            TransitionRMtoValid(offer_id=offer.id_), report_id=report.id_
        )
        bt_scenario.assert_success(result)
        bt_scenario.assert_rm_state(report.id_, RM.VALID, actor_id=actor.id_)
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any, cast

import py_trees
import pytest

from test.support.act_runner import run_tree
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.states.rm import RM


class BlackboardKeyProbe(py_trees.behaviour.Behaviour):
    """Record blackboard *key* as the running tree sees it, then SUCCEED.

    The bridge restores every managed key once an execution returns, so a
    node's output is read by this probe, placed after the node in the same
    execution.  Both spellings are read, ``/key`` first.  ``value`` stays
    ``None`` when the key is absent or the probe never ticks; ``ran`` tells
    the two apart.
    """

    def __init__(self, key: str, name: str = "Probe") -> None:
        super().__init__(name=name)
        bare = key.lstrip("/")
        self._keys = (f"/{bare}", bare)
        self.ran = False
        self.value: Any = None

    def update(self) -> py_trees.common.Status:
        storage = py_trees.blackboard.Blackboard.storage
        self.ran = True
        self.value = storage.get(self._keys[0], storage.get(self._keys[1]))
        return py_trees.common.Status.SUCCESS

    @classmethod
    def after(
        cls, tree: py_trees.behaviour.Behaviour, key: str
    ) -> tuple[py_trees.composites.Sequence, BlackboardKeyProbe]:
        """Return ``Sequence[tree, probe]`` and the probe that reads *key*."""
        probe = cls(key)
        probed = py_trees.composites.Sequence(
            name=f"{tree.name}ThenProbe",
            memory=False,
            children=[tree, probe],
        )
        return probed, probe


class BlackboardKeyWatch(py_trees.decorators.Decorator):
    """Record blackboard *key* as *child*'s tick leaves it, on every outcome.

    :class:`BlackboardKeyProbe` reads a key after its sibling succeeds; this
    reads it when the child's tick ends, even when the child fails or
    raises, so a test can see the sentinel a node writes before it fails
    (BT-17-003).  The bridge restores the key once the run returns
    (BT-17-020), so it cannot be read afterwards.  ``value`` is ``None``
    when the key is absent; ``ran`` tells whether the child ticked.
    """

    def __init__(self, child: py_trees.behaviour.Behaviour, key: str) -> None:
        super().__init__(name=f"{child.name}Watch", child=child)
        bare = key.lstrip("/")
        self._keys = (f"/{bare}", bare)
        self.ran = False
        self.value: Any = None

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        try:
            yield from super().tick()
        finally:
            storage = py_trees.blackboard.Blackboard.storage
            self.ran = True
            self.value = storage.get(self._keys[0], storage.get(self._keys[1]))

    def update(self) -> py_trees.common.Status:
        self.feedback_message = self.decorated.feedback_message
        return self.decorated.status


class BTTestScenario:
    """Deep-module harness for BT test scenarios.

    Provides the single correct execution path for all BT tests: leaf nodes
    and composite trees alike. Eliminates duplicated blackboard-setup
    boilerplate and ensures every test exercises the real BTBridge lifecycle
    (setup → initialise → update → shutdown).

    Attributes:
        actor_id: Default actor ID used when none is supplied to ``run()``.
        dl: In-memory SQLite DataLayer shared across all seed/run/assert calls.
        bridge: ``BTBridge`` wired to ``dl``.
    """

    def __init__(
        self,
        actor_id: str = "https://example.org/actors/vendor",
        *,
        dl: SqliteDataLayer | None = None,
        is_leader: bool = True,
    ) -> None:
        self.actor_id = actor_id
        # The scenario's store is the acting actor's own (ADR-0073).  A BT's
        # store follows its executing actor, so seeding into some other actor's
        # store would leave `run()` reading an empty one — and, worse, a
        # multi-actor scenario sharing one store is what hides missing-write
        # defects, because the reader finds the writer's row.
        self.dl = dl or SqliteDataLayer(
            "sqlite:///:memory:", actor_id=actor_id
        )
        self.bridge = BTBridge(
            datalayer=self.dl,
            is_leader=lambda: is_leader,
            trigger_activity=TriggerActivityAdapter(self.dl),
            wire_render_port=As2WireRenderAdapter(),
            # Every committed entry is fanned out, so a scenario that reaches
            # a commit needs the port (SYNC-02-003, #4113).
            sync_port=SyncActivityAdapter(self.dl),
        )

    # ------------------------------------------------------------------
    # Precondition setup
    # ------------------------------------------------------------------

    def seed(self, *objects: Any) -> BTTestScenario:
        """Persist domain objects as preconditions; returns self for chaining.

        Args:
            *objects: Persistable domain objects to create in the DataLayer.

        Returns:
            self, enabling method chaining.
        """
        for obj in objects:
            self.dl.create(obj)
        return self

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def run(
        self,
        tree: py_trees.behaviour.Behaviour,
        actor_id: str | None = None,
        activity: object = None,
        **context_data: Any,
    ) -> BTExecutionResult:
        """Execute a node or tree through BTBridge; clears blackboard first.

        Args:
            tree: Root behavior node or composite tree to execute.
            actor_id: Actor ID to bind on the blackboard; defaults to
                ``self.actor_id``.
            activity: Optional ActivityStreams activity being processed.
            **context_data: Additional key/value pairs to populate on the
                blackboard (e.g., ``case_id="https://..."``).

        Returns:
            BTExecutionResult with status, feedback, and any errors.
        """
        py_trees.blackboard.Blackboard.storage.clear()
        return run_tree(
            self.bridge,
            tree=tree,
            actor_id=actor_id if actor_id is not None else self.actor_id,
            activity=activity,
            **context_data,
        )

    def run_capturing(
        self,
        tree: py_trees.behaviour.Behaviour,
        key: str,
        actor_id: str | None = None,
        **context_data: Any,
    ) -> tuple[BTExecutionResult, Any]:
        """Run *tree*, then read blackboard *key* as the run left it.

        The bridge clears the blackboard once it returns, so a node's output
        is read by a probe that runs after *tree* in the same execution.
        The value is ``None`` when *tree* fails before the probe runs.
        """
        probed, probe = BlackboardKeyProbe.after(tree, key)
        result = self.run(probed, actor_id=actor_id, **context_data)
        return result, probe.value

    # ------------------------------------------------------------------
    # Status assertions
    # ------------------------------------------------------------------

    def assert_success(self, result: BTExecutionResult) -> None:
        """Assert that the execution result is SUCCESS.

        Args:
            result: BTExecutionResult to check.
        """
        assert result.status == py_trees.common.Status.SUCCESS, (
            f"Expected SUCCESS but got {result.status}: {result.feedback_message}"
        )

    def assert_failure(
        self,
        result: BTExecutionResult,
        *,
        reason: str | None = None,
        allow_internal: bool = False,
    ) -> None:
        """Assert that the execution result is a *protocol* FAILURE.

        A bare ``status == FAILURE`` check cannot tell a protocol outcome from a
        crash, because ``BTBridge.execute_tree`` reports both as FAILURE. That
        makes a test asserting FAILURE pass just as happily when the tree died
        of a `TypeError` — the assertion stops meaning what it says. So an
        internal error fails this assertion by default (CONCERN-3019).

        The guard is not exhaustive, and knowing where it is blind matters more
        than the coverage it does give: a crash swallowed by a node's own
        ``except Exception``, or one inside a subtree run through a nested
        ``BTBridge`` (whose flag the calling node discards), still reaches here
        as an ordinary ``FAILURE``. Both gaps are tracked in CONCERN-3019.

        Because ``allow_internal=True`` switches the classification guard off,
        it is only accepted together with ``reason``: a test that opts out of
        the automatic check MUST name the failure it expects instead, or it is
        back to asserting nothing more than "the tick did not hang".

        Args:
            result: BTExecutionResult to check.
            reason: Substring required in ``result.feedback_message``. Supply it
                whenever the node has more than one FAILURE path, so the test
                pins the path it is named for rather than any failure at all.
            allow_internal: Set only when the test's *subject* is the internal
                error path itself. Never set it to quiet an unexplained
                failure — that is the bug this guard exists to surface.
                Requires ``reason``.
        """
        assert result.status == py_trees.common.Status.FAILURE, (
            f"Expected FAILURE but got {result.status}: {result.feedback_message}"
        )
        if allow_internal:
            assert reason is not None, (
                "allow_internal=True disables the crash guard, so it requires "
                "reason='<substring>' naming the failure the test expects."
            )
            assert result.internal_error is True, (
                "allow_internal=True is for crash-path tests only. "
                "The tree returned a plain protocol FAILURE (internal_error=False). "
                "Remove allow_internal=True, or fix the node so it raises rather "
                "than returning FAILURE for this condition."
            )
        else:
            assert not result.internal_error, (
                "Expected a protocol FAILURE but the tree raised: "
                f"{result.feedback_message}\n"
                "If this is genuinely the behavior under test, pass "
                "allow_internal=True; otherwise fix the underlying error."
            )
        if reason is not None:
            assert reason in result.feedback_message, (
                f"Expected {reason!r} in the failure message, got "
                f"{result.feedback_message!r}"
            )

    def assert_failure_reason(
        self,
        tree: py_trees.behaviour.Behaviour,
        expected_substr: str,
    ) -> None:
        """Assert that the first FAILURE node's message contains expected_substr.

        Inspects the *tree*, so it reports the failing leaf's own
        ``feedback_message`` rather than the bridge's summary line. Use it when
        the leaf reason does not survive into ``BTExecutionResult`` — otherwise
        prefer ``assert_failure(result, reason=...)``, which checks status and
        the crash classification in the same call. This helper cannot see
        either, so it MUST NOT be the only assertion after a run.

        Args:
            tree: Root behavior node to inspect (after a failed run).
            expected_substr: Substring expected in the failure reason.
        """
        reason = BTBridge.get_failure_reason(tree)
        assert expected_substr in reason, (
            f"Expected {expected_substr!r} in failure reason, got {reason!r}"
        )

    # ------------------------------------------------------------------
    # DataLayer assertions
    # ------------------------------------------------------------------

    def assert_object_in_dl(
        self, obj_id: str, type_key: str | None = None
    ) -> PersistableModel:
        """Assert object exists in the DataLayer; return it.

        Args:
            obj_id: ID of the object to look up.
            type_key: Optional type key for additional membership check.

        Returns:
            The stored object.
        """
        obj = self.dl.read(obj_id)
        assert obj is not None, f"Expected object {obj_id!r} in DataLayer"
        if type_key is not None:
            records = self.dl.by_type(type_key)
            assert obj_id in records, (
                f"Expected object {obj_id!r} of type {type_key!r} in DataLayer"
            )
        return obj

    def assert_object_absent(self, obj_id: str) -> None:
        """Assert that an object does NOT exist in the DataLayer.

        Args:
            obj_id: ID of the object that must be absent.
        """
        obj = self.dl.read(obj_id)
        assert obj is None, (
            f"Expected object {obj_id!r} to be absent from DataLayer"
        )

    def assert_type_count(self, type_key: str, expected: int) -> None:
        """Assert the DataLayer contains exactly ``expected`` objects of type.

        Args:
            type_key: Type discriminator string (e.g., ``"VulnerabilityCase"``).
            expected: Expected number of matching records.
        """
        actual = len(self.dl.by_type(type_key))
        assert actual == expected, (
            f"Expected {expected} object(s) of type {type_key!r}, got {actual}"
        )

    # ------------------------------------------------------------------
    # Domain assertions
    # ------------------------------------------------------------------

    def assert_rm_state(
        self,
        report_id: str,
        expected_rm: RM,
        actor_id: str | None = None,
    ) -> None:
        """Assert that VultronReportCaseLink.rm_state matches expected_rm.

        Args:
            report_id: Report ID.
            expected_rm: Expected RM enum value (e.g., ``RM.VALID``).
            actor_id: Unused; kept for backward-compatible call sites.
        """
        link_id = VultronReportCaseLink.build_id(report_id)
        link = self.dl.read(link_id)
        assert isinstance(link, VultronReportCaseLink), (
            f"Expected VultronReportCaseLink for report {report_id!r}"
            f" not found in DataLayer (id={link_id!r})"
        )
        assert link.rm_state == expected_rm, (
            f"Expected rm_state={expected_rm!r} for report {report_id!r},"
            f" got {link.rm_state!r}"
        )

    def assert_case_count(self, expected: int) -> None:
        """Assert exactly ``expected`` VulnerabilityCase objects in DataLayer.

        Args:
            expected: Expected case count.
        """
        self.assert_type_count("VulnerabilityCase", expected)

    def assert_case_exists(self) -> VulnerabilityCase:
        """Assert exactly one VulnerabilityCase in DataLayer and return it.

        Returns:
            The single VulnerabilityCase object.

        Raises:
            AssertionError: If there is not exactly one VulnerabilityCase.
        """
        cases = self.dl.by_type("VulnerabilityCase")
        assert len(cases) == 1, (
            f"Expected exactly 1 VulnerabilityCase in DataLayer, found {len(cases)}"
        )
        case_id = next(iter(cases))
        case = self.dl.read(case_id)
        assert case is not None, (
            "Expected VulnerabilityCase id "
            f"{case_id!r} from DataLayer.by_type('VulnerabilityCase') "
            "to be readable, but DataLayer.read() returned None"
        )
        assert isinstance(case, VulnerabilityCase)
        return case

    def assert_note_attached_to_case(self, note_id: str, case_id: str) -> None:
        """Assert that ``note_id`` appears in the case's notes list.

        Args:
            note_id: ID of the note to look for.
            case_id: ID of the VulnerabilityCase to inspect.
        """
        case = cast(Any, self.dl.read(case_id))
        assert case is not None, f"Case {case_id!r} not found in DataLayer"
        assert note_id in case.notes, (
            f"Note {note_id!r} not attached to case {case_id!r}"
        )

    def assert_participant_in_case(self, actor_id: str, case_id: str) -> None:
        """Assert that ``actor_id`` appears in the case's participant index.

        Args:
            actor_id: Actor ID expected as a case participant.
            case_id: ID of the VulnerabilityCase to inspect.
        """
        case = cast(Any, self.dl.read(case_id))
        assert case is not None, f"Case {case_id!r} not found in DataLayer"
        assert actor_id in case.actor_participant_index, (
            f"Actor {actor_id!r} is not a participant in case {case_id!r}"
        )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def bt_scenario(request: pytest.FixtureRequest) -> BTTestScenario:
    """Return a BTTestScenario whose store belongs to the acting actor.

    A test that runs its tree as somebody other than the default declares it with
    ``@pytest.mark.executes_as(ACTOR)``. The scenario then opens *that* actor's
    store, because a BT's store follows its executing actor (ADR-0073) — seeding
    one actor's store and executing as another leaves the tree reading an empty
    one, and in a multi-actor scenario it is what hides missing-write defects.

    Declaring it on the test rather than threading a parameter through every
    fixture keeps the whole chain consistent and puts the declaration where a
    reader looks for it.
    """
    marker = request.node.get_closest_marker("executes_as")
    if marker and marker.args:
        return BTTestScenario(marker.args[0])
    return BTTestScenario()


@pytest.fixture
def bt_scenario_factory() -> Callable[..., BTTestScenario]:
    """Return a factory for BTTestScenario instances.

    The factory signature is:
    ``factory(actor_id=..., *, dl=None, is_leader=True) -> BTTestScenario``

    This is useful when a test needs multiple scenario instances (e.g.,
    leadership-guard rejection tests or multi-actor scenarios with a shared
    DataLayer).
    """

    def _factory(
        actor_id: str = "https://example.org/actors/vendor",
        *,
        dl: SqliteDataLayer | None = None,
        is_leader: bool = True,
    ) -> BTTestScenario:
        return BTTestScenario(actor_id=actor_id, dl=dl, is_leader=is_leader)

    return _factory


@pytest.fixture
def shared_dl_actors() -> tuple[BTTestScenario, BTTestScenario]:
    """Return two BTTestScenario instances (vendor + reporter) sharing one DL.

    Both actor objects are persisted in the shared DataLayer
    so BT nodes that look up actor records can find them.
    """
    from vultron.core.models.actor import VultronService

    dl = SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://test.example/api/v2/actors/test-actor",
    )
    vendor_id = "https://example.org/actors/vendor"
    reporter_id = "https://example.org/actors/reporter"

    vendor_actor = make(VultronService, id_=vendor_id, name="Vendor Co")
    reporter_actor = make(VultronService, id_=reporter_id, name="Reporter Co")
    dl.create(vendor_actor)
    dl.create(reporter_actor)

    vendor = BTTestScenario(actor_id=vendor_id, dl=dl)
    reporter = BTTestScenario(actor_id=reporter_id, dl=dl)
    return vendor, reporter
