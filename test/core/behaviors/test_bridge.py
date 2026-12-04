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

"""Unit tests for BT bridge layer."""

import logging
from collections.abc import Callable
from logging import LogRecord
from typing import Any, Never, cast

import py_trees
import pytest
from py_trees.common import Status

from test.core.behaviors.bt_harness import BlackboardKeyProbe
from test.support.blackboard_registry import registry_snapshot
from test.support.objects import make
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.bridge.tree_execution import _BridgeExecution
from vultron.core.behaviors.bridge.tree_setup import _BridgeSetup
from vultron.core.behaviors.helpers import (
    DataLayerAction,
    DataLayerActionWithPorts,
    DataLayerCondition,
)
from vultron.core.behaviors.node_logger import PORT_WIRING_LOGGER_NAME
from vultron.core.behaviors.store_scope import same_authority
from vultron.core.ports.case_persistence import CasePersistence
from vultron.errors import (
    VultronBTInternalError,
    VultronRefusalError,
    VultronUnhostedActorError,
)
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

# A plain py_trees node's ``self.logger`` is py_trees' own logger, whose
# ``debug()`` takes a single message and no lazy args; use a stdlib logger.
logger = logging.getLogger(__name__)


@pytest.fixture(autouse=True)
def enable_blackboard_activity_stream() -> None:
    """Enable the blackboard activity stream before every test.

    setup_tree() writes /is_leader (and other keys) to Blackboard.storage.
    Tests that call setup_tree() directly bypass execute_with_setup()'s
    managed_keys cleanup; the root ``clear_py_trees_blackboard`` fixture
    clears that storage around every test (TB-06-005).
    """
    py_trees.blackboard.Blackboard.enable_activity_stream()


def test_btbridge_composes_setup_and_execution_mixins() -> None:
    """``BTBridge`` is ``_BridgeSetup`` then ``_BridgeExecution`` (CS-18-002).

    The bridge's setup and tick loop live in two mixin modules.  Importing them
    here also makes this file a direct importer of both, so ``targeted-tests``
    selects it when either module changes (PAD-18-002).
    """
    assert BTBridge.__mro__[1:3] == (_BridgeSetup, _BridgeExecution)
    assert BTBridge.setup_tree is _BridgeSetup.setup_tree
    assert BTBridge.execute_tree is _BridgeExecution.execute_tree


# Test behavior nodes for verifying bridge functionality


class AlwaysSucceed(py_trees.behaviour.Behaviour):
    """Test node that always succeeds immediately."""

    def __init__(self, name: str = "AlwaysSucceed") -> None:
        super().__init__(name=name)

    def update(self) -> Status:
        self.logger.debug("AlwaysSucceed: returning SUCCESS")
        self.feedback_message = "Success"
        return Status.SUCCESS


class AlwaysFail(py_trees.behaviour.Behaviour):
    """Test node that always fails immediately."""

    def __init__(self, name: str = "AlwaysFail") -> None:
        super().__init__(name=name)

    def update(self) -> Status:
        self.logger.debug("AlwaysFail: returning FAILURE")
        self.feedback_message = "Failure"
        return Status.FAILURE


class RunNTimes(py_trees.behaviour.Behaviour):
    """Test node that runs N times before succeeding."""

    def __init__(self, n: int, name: str = "RunNTimes") -> None:
        super().__init__(name=name)
        self.target_ticks = n
        self.tick_count = 0

    def initialise(self) -> None:
        self.tick_count = 0

    def update(self) -> Status:
        self.tick_count += 1
        logger.debug(
            "RunNTimes: tick %s/%s", self.tick_count, self.target_ticks
        )

        if self.tick_count < self.target_ticks:
            self.feedback_message = (
                f"Running: {self.tick_count}/{self.target_ticks}"
            )
            return Status.RUNNING

        self.feedback_message = f"Completed after {self.tick_count} ticks"
        return Status.SUCCESS


class CheckBlackboard(py_trees.behaviour.Behaviour):
    """Test node that verifies blackboard data is accessible."""

    def __init__(self, name: str = "CheckBlackboard") -> None:
        super().__init__(name=name)

    def setup(self, **kwargs: object) -> None:
        self.blackboard = self.attach_blackboard_client(name=self.name)
        self.blackboard.register_key(
            key="datalayer", access=py_trees.common.Access.READ
        )
        self.blackboard.register_key(
            key="actor_id", access=py_trees.common.Access.READ
        )

    def update(self) -> Status:
        try:
            # Verify required keys exist
            datalayer = self.blackboard.datalayer
            actor_id = self.blackboard.actor_id

            if datalayer is None or actor_id is None:
                self.feedback_message = "Missing required blackboard data"
                return Status.FAILURE

            self.feedback_message = f"Blackboard verified for actor {actor_id}"
            return Status.SUCCESS

        except KeyError as e:
            self.feedback_message = f"Missing blackboard key: {e}"
            return Status.FAILURE


class ExceptionNode(py_trees.behaviour.Behaviour):
    """Test node that raises an exception during execution."""

    def __init__(self, name: str = "ExceptionNode") -> None:
        super().__init__(name=name)

    def update(self) -> Status:
        self.logger.debug("ExceptionNode: raising exception")
        raise RuntimeError("Intentional test exception")


class StageRMAnomalyThenFail(py_trees.behaviour.Behaviour):
    """Stage an RM anomaly on the blackboard, then FAILURE (#3101).

    Reproduces the short-circuit shape of a received tree: a guard writes
    ``rm_transition_anomaly`` to the process-global blackboard and the same
    ``memory=False`` Sequence FAILUREs before ``EmitRMGapNoteNode`` — the
    key's reader — consumes it.  Writes the ``/``-prefixed alias the port
    machinery uses.
    """

    def __init__(self, name: str = "StageRMAnomalyThenFail") -> None:
        super().__init__(name=name)

    def update(self) -> Status:
        py_trees.blackboard.Blackboard.storage["/rm_transition_anomaly"] = {
            "anomaly_type": "regression",
            "stale": True,
        }
        self.feedback_message = "staged anomaly then aborting"
        return Status.FAILURE


class PublishOutputPort(py_trees.behaviour.Behaviour):
    """Publish ``/<key>`` the way an output port does, then SUCCEED.

    A node's output port writes its key outside the ``context_data`` the
    caller passes, which is the shape whose value used to outlive its
    execution.  This stands in for the nodes that publish *key*.
    """

    def __init__(
        self, key: str, value: str, name: str = "PublishOutputPort"
    ) -> None:
        super().__init__(name=name)
        self._key = key
        self._value = value

    def update(self) -> Status:
        py_trees.blackboard.Blackboard.storage[f"/{self._key}"] = self._value
        return Status.SUCCESS


class WriteRMAnomaly(py_trees.behaviour.Behaviour):
    """Write ``rm_transition_anomaly`` and SUCCEED.

    ``StageRMAnomalyThenFail`` short-circuits its Sequence, which is the
    right shape for the #3101 regression tests but stops any probe downstream of
    it from ever ticking.  This variant exists so a probe can observe the key
    *while* the tree is still running.
    """

    def __init__(self, name: str = "WriteRMAnomaly") -> None:
        super().__init__(name=name)

    def update(self) -> Status:
        py_trees.blackboard.Blackboard.storage["/rm_transition_anomaly"] = {
            "anomaly_type": "gap",
            "written": "during-execution",
        }
        return Status.SUCCESS


class WriteGenesisCreateId(py_trees.behaviour.Behaviour):
    """Write ``create_case_activity_id`` and SUCCEED.

    Stands in for the node that builds a case's ``Create(VulnerabilityCase)``
    and publishes its id for the genesis commit (CLP-07-011).
    """

    def __init__(self, name: str = "WriteGenesisCreateId") -> None:
        super().__init__(name=name)

    def update(self) -> Status:
        py_trees.blackboard.Blackboard.storage["/create_case_activity_id"] = (
            "https://example.org/activities/create-case-written-this-run"
        )
        return Status.SUCCESS


class RecordManagedKeyDuringTick(py_trees.behaviour.Behaviour):
    """Record what ``/<key>`` holds while the tree is still ticking.

    Module-level per CONCERN-2321 (`notes/testing-pitfalls.md`): py_trees keys
    its class registry by class name, so the recording dict is injected rather
    than closed over.

    Reads ``Blackboard.storage`` directly rather than through a ``Client``
    because the point is to observe whatever is under the raw key, including a
    non-port sentinel that no port machinery would hand back.
    """

    def __init__(self, key: str, observed: dict[str, Any]) -> None:
        super().__init__(name=f"RecordDuringTick-{key}")
        self._key = key
        self._observed = observed

    def update(self) -> Status:
        self._observed["during"] = py_trees.blackboard.Blackboard.storage.get(
            f"/{self._key}"
        )
        return Status.SUCCESS


# Fixtures


@pytest.fixture
def datalayer() -> SqliteDataLayer:
    """Provide in-memory TinyDB data layer."""
    return SqliteDataLayer(
        "sqlite:///:memory:",
        actor_id="https://test.example/api/v2/actors/test-actor",
    )


@pytest.fixture
def bridge(datalayer: SqliteDataLayer) -> BTBridge:
    """Provide BTBridge instance with data layer."""
    return BTBridge(datalayer=datalayer)


@pytest.fixture
def test_actor_id() -> str:
    """Provide test actor ID."""
    return "https://test.example/actors/test-actor"


# Tests for setup_tree


def test_setup_tree_basic(bridge: BTBridge, test_actor_id: str) -> None:
    """Test basic tree setup with actor ID."""
    tree = AlwaysSucceed()
    bt = bridge.setup_tree(tree=tree, actor_id=test_actor_id)

    assert isinstance(bt, py_trees.trees.BehaviourTree)
    assert bt.root == tree


def _read_blackboard() -> py_trees.blackboard.Client:
    """Return a client that can read the blackboard's datalayer and actor_id."""
    blackboard = py_trees.blackboard.Client(name="test")
    blackboard.register_key(
        key="datalayer", access=py_trees.common.Access.READ
    )
    blackboard.register_key(key="actor_id", access=py_trees.common.Access.READ)
    return blackboard


def test_setup_tree_blackboard_datalayer_is_the_executing_actors_store(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """BT-05-005: the blackboard datalayer is the store of the blackboard actor_id.

    This used to assert ``blackboard.datalayer == datalayer`` — that the store
    put on the blackboard is exactly the one handed to the bridge.  Under
    ADR-0073 that is the wrong invariant, and asserting it would forbid the fix:
    ``datalayer`` and ``actor_id`` were two independent facts that could
    disagree, which is how a delegated emit created an activity in the
    requester's store and queued it in the CaseActor's outbox.  The store now
    follows the executing actor, so what must hold is that the two agree.

    The executing actor is a *sibling on the same authority* here.  Re-scoping
    is only meaningful within an authority: a node hosts the actors under its
    own authority and can open a store for any of them, which is what makes
    following the executing actor the right move.  Across authorities the
    bridge raises — see :func:`test_setup_tree_raises_for_a_foreign_authority`.
    """
    sibling_actor_id = "https://test.example/api/v2/actors/other-actor"
    assert same_authority(datalayer.actor_id, sibling_actor_id)

    bt = bridge.setup_tree(tree=CheckBlackboard(), actor_id=sibling_actor_id)
    bt.setup()

    blackboard = _read_blackboard()
    assert blackboard.actor_id == sibling_actor_id
    assert blackboard.datalayer.actor_id == sibling_actor_id
    # The injected store belonged to a different actor, so it was re-scoped.
    assert datalayer.actor_id != sibling_actor_id
    assert blackboard.datalayer is not datalayer


@pytest.mark.spec("BT-05-005")
def test_setup_tree_raises_for_a_foreign_authority(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """A tree never runs as an actor this node does not host (ADR-0109).

    ``_find_case_actor_id`` resolves a case's authority from the participant
    roster, which names remote actors just as readily as local ones.  A tree
    executing as such an actor used to keep the injected store, so the
    requester's container emitted in the remote actor's name and the remote
    actor learned of it from a ``cc:`` copy (#2484, #2996).  There is no such
    exception any more: re-scoping would mint an empty local store under a
    foreign name, and keeping the injected store would run one actor's tree
    against another's data, so the bridge raises and neither happens.
    """
    foreign_actor_id = "https://example.org/actors/test-actor"
    assert not same_authority(datalayer.actor_id, foreign_actor_id)

    with pytest.raises(VultronUnhostedActorError):
        bridge._store_for_actor(foreign_actor_id)
    with pytest.raises(VultronUnhostedActorError):
        bridge.setup_tree(tree=CheckBlackboard(), actor_id=foreign_actor_id)


@pytest.mark.spec("BT-05-005")
def test_execute_with_setup_reports_a_foreign_authority_as_internal(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """The raise is classified as an internal error and nothing ticks."""
    foreign_actor_id = "https://example.org/actors/test-actor"
    ticked: list[str] = []

    class _Record(py_trees.behaviour.Behaviour):
        def update(self) -> Status:
            ticked.append(self.name)
            return Status.SUCCESS

    result = bridge.execute_with_setup(
        tree=_Record(name="Record"), actor_id=foreign_actor_id
    )

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "VultronUnhostedActorError" in (result.feedback_message or "")
    assert ticked == []


@pytest.mark.spec("BT-05-005")
def test_setup_tree_passes_an_unscoped_store_through(
    test_actor_id: str,
) -> None:
    """A store that names no actor has nothing to reconcile (the exception)."""

    class _Unscoped:
        pass

    store = _Unscoped()
    bridge = BTBridge(datalayer=store)  # type: ignore[arg-type]

    assert bridge._store_for_actor(test_actor_id) is store


def test_setup_tree_keeps_the_injected_store_when_it_already_matches(
    datalayer: SqliteDataLayer,
) -> None:
    """No needless cloning: an already-correct store is passed through as-is.

    The complement of the test above.  Without it, ``_store_for_actor`` could
    satisfy BT-05-005 by cloning unconditionally, which would discard any
    caller-configured state on the injected instance.
    """
    bridge = BTBridge(datalayer=datalayer)
    bt = bridge.setup_tree(tree=CheckBlackboard(), actor_id=datalayer.actor_id)
    bt.setup()

    blackboard = _read_blackboard()
    assert blackboard.actor_id == datalayer.actor_id
    assert blackboard.datalayer is datalayer


def test_setup_tree_with_activity(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test blackboard populated with activity."""
    tree = AlwaysSucceed()
    test_activity = {"type": "Create", "object": {"type": "Note"}}

    bt = bridge.setup_tree(
        tree=tree, actor_id=test_actor_id, activity=test_activity
    )
    bt.setup()

    blackboard = py_trees.blackboard.Client(name="test")
    blackboard.register_key(key="activity", access=py_trees.common.Access.READ)

    assert blackboard.activity == test_activity


def test_setup_tree_with_context_data(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test blackboard populated with additional context data."""
    tree = AlwaysSucceed()
    context = {"report_id": "report-123", "case_id": "case-456"}

    bt = bridge.setup_tree(tree=tree, actor_id=test_actor_id, **context)
    bt.setup()

    blackboard = py_trees.blackboard.Client(name="test")
    blackboard.register_key(
        key="report_id", access=py_trees.common.Access.READ
    )
    blackboard.register_key(key="case_id", access=py_trees.common.Access.READ)

    assert blackboard.report_id == "report-123"
    assert blackboard.case_id == "case-456"


# Tests for execute_tree


def test_execute_tree_success(bridge: BTBridge, test_actor_id: str) -> None:
    """Test successful tree execution returns SUCCESS."""
    tree = AlwaysSucceed()
    bt = bridge.setup_tree(tree=tree, actor_id=test_actor_id)

    result = bridge.execute_tree(bt)

    assert isinstance(result, BTExecutionResult)
    assert result.status == Status.SUCCESS
    assert result.feedback_message == "Success"
    assert result.errors is None


def test_execute_tree_failure(bridge: BTBridge, test_actor_id: str) -> None:
    """Test failed tree execution returns FAILURE."""
    tree = AlwaysFail()
    bt = bridge.setup_tree(tree=tree, actor_id=test_actor_id)

    result = bridge.execute_tree(bt)

    assert result.status == Status.FAILURE
    assert result.feedback_message == "Failure"
    assert result.errors is None


def test_execute_tree_running_then_success(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test tree that runs multiple ticks before succeeding."""
    tree = RunNTimes(n=5)
    bt = bridge.setup_tree(tree=tree, actor_id=test_actor_id)

    result = bridge.execute_tree(bt)

    assert result.status == Status.SUCCESS
    assert "5 ticks" in result.feedback_message
    assert result.errors is None


def test_execute_tree_max_iterations(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test tree execution stops at max iterations."""
    tree = RunNTimes(n=200)  # Will never complete within default limit
    bt = bridge.setup_tree(tree=tree, actor_id=test_actor_id)

    result = bridge.execute_tree(bt, max_iterations=10)

    assert result.status == Status.FAILURE
    assert "exceeded max iterations" in result.feedback_message
    assert result.errors is not None
    assert len(result.errors) == 1


def test_execute_tree_with_exception(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test tree execution handles exceptions gracefully."""
    tree = ExceptionNode()
    bt = bridge.setup_tree(tree=tree, actor_id=test_actor_id)

    result = bridge.execute_tree(bt)

    assert result.status == Status.FAILURE
    # Assert the classification, not a substring: the old check looked for
    # "exception" in the message, which only matched because the raised
    # RuntimeError's own text happened to contain the word.
    assert result.internal_error is True
    assert "RuntimeError" in result.feedback_message
    assert result.errors is not None
    assert len(result.errors) == 1


def test_execute_tree_verifies_blackboard_access(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test tree can access blackboard data during execution."""
    tree = CheckBlackboard()
    bt = bridge.setup_tree(tree=tree, actor_id=test_actor_id)

    result = bridge.execute_tree(bt)

    assert result.status == Status.SUCCESS
    assert test_actor_id in result.feedback_message


# Tests for execute_with_setup (convenience method)


def test_execute_with_setup_success(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test convenience method for setup + execution."""
    tree = AlwaysSucceed()

    result = bridge.execute_with_setup(tree=tree, actor_id=test_actor_id)

    assert result.status == Status.SUCCESS
    assert result.errors is None


def test_execute_with_setup_with_activity(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test convenience method with activity parameter."""
    tree = AlwaysSucceed()
    test_activity = {"type": "Accept"}

    result = bridge.execute_with_setup(
        tree=tree, actor_id=test_actor_id, activity=test_activity
    )

    assert result.status == Status.SUCCESS


def test_execute_with_setup_with_context(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test convenience method with additional context."""
    tree = CheckBlackboard()

    result = bridge.execute_with_setup(
        tree=tree, actor_id=test_actor_id, report_id="test-report"
    )

    assert result.status == Status.SUCCESS


def test_execute_with_setup_custom_max_iterations(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test convenience method respects max_iterations parameter."""
    tree = RunNTimes(n=50)

    result = bridge.execute_with_setup(
        tree=tree, actor_id=test_actor_id, max_iterations=10
    )

    assert result.status == Status.FAILURE
    assert "exceeded max iterations" in result.feedback_message


def test_execute_with_setup_releases_bridge_context_keys(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Bridge releases the datalayer key after execution."""
    tree = AlwaysSucceed()

    result = bridge.execute_with_setup(
        tree=tree, actor_id=test_actor_id, report_id="report-123"
    )

    assert result.status == Status.SUCCESS
    assert "/datalayer" not in py_trees.blackboard.Blackboard.storage


def test_execute_with_setup_restores_preexisting_context(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Pre-existing blackboard values survive bridge execution."""
    storage = py_trees.blackboard.Blackboard.storage
    sentinel_dl = object()
    storage["/datalayer"] = sentinel_dl

    result = bridge.execute_with_setup(
        tree=AlwaysSucceed(), actor_id=test_actor_id
    )

    assert result.status == Status.SUCCESS
    assert storage["/datalayer"] is sentinel_dl


def test_execute_with_setup_clears_a_stale_rm_anomaly(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """A FAILURE short-circuit leaves no stale RM anomaly (#3101).

    ``rm_transition_anomaly`` is a within-execution hand-off written by the RM
    guards and read by ``EmitRMGapNoteNode``.  If the Sequence FAILUREs before
    the reader ticks, the value would strand on the process-global blackboard
    and the *next* execution could note it again.  The bridge resets the key at
    the execution boundary regardless of outcome, so it must be absent after a
    short-circuiting run and the following run must start clean.
    """
    storage = py_trees.blackboard.Blackboard.storage

    result = bridge.execute_with_setup(
        tree=StageRMAnomalyThenFail(), actor_id=test_actor_id
    )

    assert result.status == Status.FAILURE
    assert "rm_transition_anomaly" not in storage
    assert "/rm_transition_anomaly" not in storage

    # A subsequent execution must not see the stale anomaly.
    captured: dict[str, Any] = {}

    class _CaptureAnomaly(py_trees.behaviour.Behaviour):
        def update(self) -> Status:
            captured["present"] = (
                "/rm_transition_anomaly" in storage
                or "rm_transition_anomaly" in storage
            )
            return Status.SUCCESS

    second = bridge.execute_with_setup(
        tree=_CaptureAnomaly(name="CaptureAnomaly"), actor_id=test_actor_id
    )
    assert second.status == Status.SUCCESS
    assert captured["present"] is False


#: Output-port keys the bridge scopes to their execution, each with the
#: nodes that publish it and what a value left by an earlier execution would
#: do (BTND-03-009, BT-09).
_SCOPED_OUTPUT_PORT_KEYS = [
    # CaseLookupNode, LoadExistingCaseNode, the replay and case-creation
    # nodes publish it; ReceivedPathNode and CheckIsCaseManagerNode fall back
    # to it, so a stale case refused a Read(Offer(VulnerabilityReport)) as a
    # replica of a case the acknowledgement never named (HP-01-040,
    # RMB-08-003).
    pytest.param("case_id", id="case_id"),
    # FindCaseActorNode, ReceivedPathNode, CheckIsCaseManagerNode and
    # ResolveCaseManagerNode publish it; a stale one would address a genesis
    # Announce, a replay or a trigger's activities to another case's
    # CASE_MANAGER (#5803).
    pytest.param("case_actor_id", id="case_actor_id"),
    # PublishEmbargoProposerNode publishes it; a stale one would let a run
    # that published no proposer record another proposal's proposer's
    # consent instead of failing as a wiring fault (CM-24-002).
    pytest.param("embargo_proposer_id", id="embargo_proposer_id"),
]


@pytest.mark.parametrize("key", _SCOPED_OUTPUT_PORT_KEYS)
def test_execute_with_setup_does_not_leak_a_published_output_port_key(
    bridge: BTBridge, test_actor_id: str, key: str
) -> None:
    """A key an output port published dies with its execution.

    A use case's ``context_data`` is scoped already; an output port is not
    ``context_data``, so without its fixed ``managed_keys`` entry the value
    strands on the process-global blackboard, and the next execution, even
    another actor's, reads it as its own.
    """
    storage = py_trees.blackboard.Blackboard.storage

    first = bridge.execute_with_setup(
        tree=PublishOutputPort(key, f"https://example.org/leaked/{key}"),
        actor_id=test_actor_id,
    )

    assert first.status == Status.SUCCESS
    assert f"/{key}" not in storage
    assert key not in storage

    # The next execution must find no value of its own accord.
    probe = BlackboardKeyProbe(key)
    second = bridge.execute_with_setup(tree=probe, actor_id=test_actor_id)
    assert second.status == Status.SUCCESS
    assert probe.ran
    assert probe.value is None


@pytest.mark.parametrize("key", _SCOPED_OUTPUT_PORT_KEYS)
def test_execute_with_setup_restores_a_preexisting_output_port_key(
    bridge: BTBridge, test_actor_id: str, key: str
) -> None:
    """A caller-set key survives an execution that republishes it.

    The bridge restores the key to its pre-execution state, so scoping it
    cannot break a nested call that legitimately handed one in (#3161).
    """
    storage = py_trees.blackboard.Blackboard.storage
    outer = f"https://example.org/outer/{key}"
    storage[f"/{key}"] = outer

    try:
        result = bridge.execute_with_setup(
            tree=PublishOutputPort(key, f"https://example.org/inner/{key}"),
            actor_id=test_actor_id,
        )
        assert result.status == Status.SUCCESS
        assert storage[f"/{key}"] == outer
    finally:
        storage.pop(f"/{key}", None)


def test_execute_with_setup_restores_a_preexisting_rm_anomaly(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """A caller-set RM anomaly is restored, not unconditionally deleted.

    The bridge resets the key to its *pre-execution* state (ADR-0087), so a
    value present before the run survives it — the cleanup targets only what the
    execution itself left behind.
    """
    storage = py_trees.blackboard.Blackboard.storage
    sentinel = {"anomaly_type": "caller-provided"}
    storage["/rm_transition_anomaly"] = sentinel

    try:
        result = bridge.execute_with_setup(
            tree=StageRMAnomalyThenFail(), actor_id=test_actor_id
        )
        assert result.status == Status.FAILURE
        assert storage["/rm_transition_anomaly"] is sentinel
    finally:
        storage.pop("/rm_transition_anomaly", None)


# Integration tests


def test_bridge_isolates_actor_executions(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """Test multiple actors have isolated BT executions."""
    actor1 = "https://test.example/actor1"
    actor2 = "https://test.example/actor2"

    result1 = bridge.execute_with_setup(
        tree=CheckBlackboard(), actor_id=actor1, custom_data="actor1-data"
    )

    result2 = bridge.execute_with_setup(
        tree=CheckBlackboard(), actor_id=actor2, custom_data="actor2-data"
    )

    # Both should succeed independently
    assert result1.status == Status.SUCCESS
    assert actor1 in result1.feedback_message

    assert result2.status == Status.SUCCESS
    assert actor2 in result2.feedback_message


def test_bridge_sequential_executions(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Test multiple sequential BT executions work correctly."""
    results = []

    for i in range(3):
        tree = AlwaysSucceed(name=f"Test-{i}")
        result = bridge.execute_with_setup(tree=tree, actor_id=test_actor_id)
        results.append(result)

    # All should succeed
    assert all(r.status == Status.SUCCESS for r in results)
    assert len(results) == 3


# get_failure_reason tests


def test_get_failure_reason_returns_empty_for_success() -> None:
    """get_failure_reason returns '' when tree succeeds."""
    tree = AlwaysSucceed()
    tree.setup()
    tree.tick_once()
    assert BTBridge.get_failure_reason(tree) == ""


def test_get_failure_reason_returns_message_for_leaf_failure() -> None:
    """get_failure_reason returns feedback_message from failing leaf."""
    tree = AlwaysFail()
    tree.setup()
    tree.tick_once()
    assert BTBridge.get_failure_reason(tree) == "Failure"


def test_get_failure_reason_returns_class_name_when_no_message() -> None:
    """get_failure_reason returns class name when feedback_message is empty."""

    class SilentFail(py_trees.behaviour.Behaviour):
        def update(self) -> Status:
            return Status.FAILURE

    node = SilentFail(name="SilentFail")
    node.setup()
    node.tick_once()
    result = BTBridge.get_failure_reason(node)
    assert result == "SilentFail"


def test_get_failure_reason_finds_first_failing_child() -> None:
    """get_failure_reason depth-first finds the first failing child."""
    root = py_trees.composites.Sequence(name="Root", memory=False)
    root.add_children([AlwaysFail(name="FailA"), AlwaysSucceed(name="OkB")])
    root.setup_with_descendants()
    root.tick_once()
    result = BTBridge.get_failure_reason(root)
    assert result == "Failure"


class _FailWith(py_trees.behaviour.Behaviour):
    def __init__(self, name: str, message: str) -> None:
        super().__init__(name=name)
        self._message = message

    def update(self) -> Status:
        self.feedback_message = self._message
        return Status.FAILURE


def test_get_failure_reason_names_last_selector_attempt() -> None:
    """A failed Selector reports its final attempt, not its first guard.

    Receive trees put a cheap "already done?" check first and the real work
    last. The first child failing is what sent the Selector on to the next
    one, so reporting it names the harmless check instead of the cause.
    """
    root = py_trees.composites.Selector(name="Root", memory=False)
    root.add_children(
        [
            _FailWith("AlreadyDone", "not yet done"),
            _FailWith("DoIt", "invalid RM transition"),
        ]
    )
    root.setup_with_descendants()
    root.tick_once()
    assert BTBridge.get_failure_reason(root) == "invalid RM transition"


def test_get_failure_reason_skips_selector_that_succeeded() -> None:
    """A Selector that recovered is not where a failed Sequence failed."""
    fallback = py_trees.composites.Selector(name="Fallback", memory=False)
    fallback.add_children(
        [_FailWith("Guard", "benign"), AlwaysSucceed(name="Ok")]
    )
    root = py_trees.composites.Sequence(name="Root", memory=False)
    root.add_children([fallback, _FailWith("Commit", "commit failed")])
    root.setup_with_descendants()
    root.tick_once()
    assert BTBridge.get_failure_reason(root) == "commit failed"


def test_leader_skip_is_flagged_on_result(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """A leadership skip is a typed fact, not a message to pattern-match."""
    bridge.is_leader = lambda: False
    result = bridge.execute_with_setup(
        tree=AlwaysSucceed(), actor_id=test_actor_id
    )
    assert result.status == Status.FAILURE
    assert result.leader_skipped is True


def test_ordinary_failure_is_not_flagged_leader_skipped(
    bridge: BTBridge, test_actor_id: str
) -> None:
    result = bridge.execute_with_setup(
        tree=AlwaysFail(), actor_id=test_actor_id
    )
    assert result.status == Status.FAILURE
    assert result.leader_skipped is False


# Log-level tests


@pytest.mark.parametrize("tree_factory", [AlwaysSucceed, AlwaysFail])
def test_final_bt_state_logged_at_debug(
    bridge: BTBridge,
    test_actor_id: str,
    caplog: pytest.LogCaptureFixture,
    tree_factory: type[AlwaysFail | AlwaysSucceed],
) -> None:
    """Final BT state tree dump is DEBUG-only scaffolding (SL-04-007)."""
    import logging

    tree = tree_factory()
    bt = bridge.setup_tree(tree=tree, actor_id=test_actor_id)

    with caplog.at_level(logging.DEBUG):
        bridge.execute_tree(bt)

    final_state_records = [
        r for r in caplog.records if "Final BT state" in r.message
    ]
    assert final_state_records, "Expected 'Final BT state' log entry"
    assert all(r.levelno == logging.DEBUG for r in final_state_records), (
        f"Expected DEBUG but got {final_state_records[0].levelname}"
    )


def test_no_tree_dump_before_ticking(
    bridge: BTBridge, test_actor_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Setup writes no tree dump, even at DEBUG (#4600).

    Before the first tick every node is unrun, so the dump restated the tree's
    shape — code, not run-time state — and the ``Final BT state`` dump that
    follows execution carries the same shape with each node's result.  In CI
    it was about a tenth of every container's DEBUG output.
    """
    import logging

    with caplog.at_level(logging.DEBUG):
        bridge.setup_tree(tree=AlwaysSucceed(), actor_id=test_actor_id)

    assert not [r for r in caplog.records if "BT structure" in r.message]


def _completion_records(caplog: pytest.LogCaptureFixture) -> list[LogRecord]:
    import logging

    return [
        r
        for r in caplog.records
        if "BT execution completed" in r.getMessage()
        and r.levelno == logging.INFO
    ]


def test_failure_reason_folded_into_completion_line(
    bridge: BTBridge, test_actor_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    """AC-18: the FAILURE completion line carries a reason, not a bare status.

    ``AlwaysFail`` sets ``feedback_message``, so that is the reason reported.
    """
    import logging

    with caplog.at_level(logging.INFO):
        result = bridge.execute_with_setup(
            tree=AlwaysFail(), actor_id=test_actor_id
        )

    assert result.status == Status.FAILURE
    records = _completion_records(caplog)
    assert records, "Expected a BT completion line at INFO"
    assert "Failure" in records[0].getMessage()


def test_failure_reason_recovered_when_root_has_no_feedback(
    bridge: BTBridge, test_actor_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    """A silent root reports the failing leaf's identity, not an empty tail.

    Without the ``get_failure_reason()`` fallback this line read
    ``... Status.FAILURE after 1 ticks - `` with nothing after the dash — the
    exact symptom CONCERN-1968 flagged.
    """
    import logging

    root = py_trees.composites.Sequence(name="SilentRoot", memory=False)
    root.add_child(AlwaysFail(name="InnerFail"))

    with caplog.at_level(logging.INFO):
        bridge.execute_with_setup(tree=root, actor_id=test_actor_id)

    records = _completion_records(caplog)
    assert records, "Expected a BT completion line at INFO"
    message = records[0].getMessage()
    assert not message.rstrip().endswith("-"), (
        "FAILURE completion line must not end with a bare dash;"
        f" got {message!r}"
    )
    assert "Failure" in message


def test_only_one_completion_record_per_failure(
    bridge: BTBridge, test_actor_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    """The reason is folded in, not added as a second INFO record.

    Many callers treat FAILURE as an expected idempotent skip and log their
    own explanation at DEBUG; a second INFO line would triple-log a benign
    no-op.
    """
    import logging

    with caplog.at_level(logging.INFO):
        bridge.execute_with_setup(tree=AlwaysFail(), actor_id=test_actor_id)

    assert len(_completion_records(caplog)) == 1


# ---------------------------------------------------------------------------
# wire_render_port injection tests (AC-4)
# ---------------------------------------------------------------------------


class _StubWireRenderPort:
    """Minimal stub that satisfies the WireRenderPort Protocol."""

    def render(self, obj: object) -> dict[str, str]:
        return {"type": "stub"}


class CheckWireRenderPort(py_trees.behaviour.Behaviour):
    """BT node that verifies wire_render_port is on the blackboard."""

    def setup(self, **kwargs: object) -> None:
        self.blackboard = self.attach_blackboard_client(name=self.name)
        self.blackboard.register_key(
            key="wire_render_port", access=py_trees.common.Access.READ
        )

    def update(self) -> Status:
        try:
            port = self.blackboard.wire_render_port
            if port is None:
                self.feedback_message = "wire_render_port is None"
                return Status.FAILURE
            self.feedback_message = "wire_render_port present"
            return Status.SUCCESS
        except KeyError as e:
            self.feedback_message = f"Missing key: {e}"
            return Status.FAILURE


def test_bridge_wire_render_port_published_to_blackboard(
    datalayer: SqliteDataLayer, test_actor_id: str
) -> None:
    """AC-4: wire_render_port is placed on the blackboard when provided."""
    stub = _StubWireRenderPort()
    bridge = BTBridge(datalayer=datalayer, wire_render_port=stub)

    tree = CheckWireRenderPort(name="CheckWireRenderPort")
    result = bridge.execute_with_setup(tree=tree, actor_id=test_actor_id)

    assert result.status == Status.SUCCESS, result.feedback_message


def test_bridge_wire_render_port_not_on_blackboard_when_absent(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """AC-4: wire_render_port key is absent from the blackboard when not provided."""
    storage = py_trees.blackboard.Blackboard.storage
    # Run without wire_render_port
    bridge.execute_with_setup(tree=AlwaysSucceed(), actor_id=test_actor_id)
    assert "/wire_render_port" not in storage


def test_bridge_wire_render_port_is_correct_object(
    datalayer: SqliteDataLayer, test_actor_id: str
) -> None:
    """The blackboard receives the exact port object passed to BTBridge."""
    stub = _StubWireRenderPort()
    bridge = BTBridge(datalayer=datalayer, wire_render_port=stub)

    bt = bridge.setup_tree(tree=AlwaysSucceed(), actor_id=test_actor_id)
    bt.setup()

    blackboard = py_trees.blackboard.Client(name="test-wire-render")
    blackboard.register_key(
        key="wire_render_port", access=py_trees.common.Access.READ
    )
    assert blackboard.wire_render_port is stub


# ---------------------------------------------------------------------------
# case_projection_port injection (ADR-0219)
# ---------------------------------------------------------------------------


def test_bridge_places_the_case_projection_port_for_the_run_only(
    datalayer: SqliteDataLayer, test_actor_id: str
) -> None:
    """The port is on the blackboard while the tree runs, and the run's end
    restores the key, so it does not reach the next run."""
    stub = object()
    seen: list[object] = []

    class _Read(py_trees.behaviour.Behaviour):
        def update(self) -> Status:
            storage = py_trees.blackboard.Blackboard.storage
            seen.append(storage.get("/case_projection_port"))
            return Status.SUCCESS

    py_trees.blackboard.Blackboard.storage.pop("/case_projection_port", None)
    bridge = BTBridge(datalayer=datalayer, case_projection_port=stub)  # type: ignore[arg-type]

    result = bridge.execute_with_setup(
        tree=_Read(name="Read"), actor_id=test_actor_id
    )

    assert result.status == Status.SUCCESS
    assert seen == [stub]
    assert (
        py_trees.blackboard.Blackboard.storage.get("/case_projection_port")
        is None
    )


# ---------------------------------------------------------------------------
# Delegated emit: the ports follow the executing actor too (DL-07-009, #2548)
# ---------------------------------------------------------------------------


class _StoreHoldingPort:
    """A driven-adapter double shaped like the real ones.

    ``TriggerActivityAdapter`` and ``SyncActivityAdapter`` are each constructed
    once per request against the *addressed* actor's store and keep that
    reference in ``self._dl``; ``for_store`` is how they opt into being rebound.
    """

    def __init__(self, dl: CasePersistence) -> None:
        self._dl = dl

    def for_store(self, dl: CasePersistence) -> _StoreHoldingPort:
        if dl is self._dl:
            return self
        return type(self)(dl)


class _StatelessPort:
    """A port with no store of its own, so nothing to reconcile."""


class EmitThroughPort(py_trees.behaviour.Behaviour):
    """Reproduces the two-halved write of a delegated emit.

    Creates the activity through the port (as
    ``TriggerActivityAdapter.invite_actor_to_case`` does) and queues its id
    through the blackboard store (as a stub Invite emit node does).
    Fails when the store that holds the outbox entry cannot read the activity —
    exactly the state the outbox handler reports as "not found in DataLayer for
    actor ...; skipping delivery".
    """

    def setup(self, **kwargs: object) -> None:
        self.blackboard = self.attach_blackboard_client(name=self.name)
        for key in ("datalayer", "trigger_activity_factory"):
            self.blackboard.register_key(
                key=key, access=py_trees.common.Access.READ
            )

    def update(self) -> Status:
        port = self.blackboard.trigger_activity_factory
        store = self.blackboard.datalayer
        note = make(as_Note, content="delegated emit")
        port._dl.create(note)
        store.outbox_append(note.id_)
        if store.read(note.id_) is None:
            self.feedback_message = (
                f"activity {note.id_} queued in {store.actor_id}'s outbox is"
                " absent from that actor's own store"
            )
            return Status.FAILURE
        self.feedback_message = "activity and outbox entry share one store"
        return Status.SUCCESS


#: A co-located ``case-actor`` on the same node as the ``datalayer`` fixture's
#: actor.  It must be a *distinct slug*: stores are keyed on the slug, so reusing
#: ``test-actor`` (as the module's ``test_actor_id`` fixture does) would put both
#: actors on one store and every split-store assertion below would pass
#: vacuously.
_CO_HOSTED_CASE_ACTOR = "https://test.example/api/v2/actors/case-actor-abc"


def _ports_blackboard() -> py_trees.blackboard.Client:
    """Return a client that can read the three driven ports."""
    blackboard = py_trees.blackboard.Client(name="test-ports")
    for key in ("trigger_activity_factory", "sync_port", "wire_render_port"):
        blackboard.register_key(key=key, access=py_trees.common.Access.READ)
    return blackboard


@pytest.mark.spec("DL-07-009")
def test_a_delegated_emit_writes_activity_and_outbox_to_one_store(
    datalayer: SqliteDataLayer,
) -> None:
    """ISSUE-2548: the emit must not split across two actors' stores.

    A case owner's ``invite-actor-to-case`` trigger emits from the CaseActor's
    identity (PCR-08-007), so the BT executes as an actor other than the one the
    ports were built for.  Reconciling only ``blackboard.datalayer`` left the
    port creating the ``Invite`` in the requesting actor's store while the node
    appended its id to the executing actor's outbox.  Nothing raised: delivery
    found the queue entry, could not read the activity, warned, and skipped — so
    the invitee was never told it had been invited.
    """
    port: Any = _StoreHoldingPort(datalayer)
    bridge = BTBridge(datalayer=datalayer, trigger_activity=port)

    result = bridge.execute_with_setup(
        tree=EmitThroughPort(name="EmitThroughPort"),
        actor_id=_CO_HOSTED_CASE_ACTOR,
    )

    assert result.status == Status.SUCCESS, result.feedback_message


@pytest.mark.spec("DL-07-009")
def test_ports_are_rebound_to_the_executing_actors_store(
    datalayer: SqliteDataLayer,
) -> None:
    """DL-07-009: every store-holding port follows the executing actor."""
    trigger: Any = _StoreHoldingPort(datalayer)
    sync: Any = _StoreHoldingPort(datalayer)
    bridge = BTBridge(
        datalayer=datalayer, trigger_activity=trigger, sync_port=sync
    )

    bt = bridge.setup_tree(
        tree=AlwaysSucceed(), actor_id=_CO_HOSTED_CASE_ACTOR
    )
    bt.setup()

    blackboard = _ports_blackboard()
    for published, original in (
        (blackboard.trigger_activity_factory, trigger),
        (blackboard.sync_port, sync),
    ):
        assert published is not original
        assert published._dl.actor_id == _CO_HOSTED_CASE_ACTOR


@pytest.mark.spec("DL-07-009")
def test_ports_are_left_alone_when_the_store_already_matches(
    datalayer: SqliteDataLayer,
) -> None:
    """The non-delegated path — every other trigger — must allocate nothing."""
    trigger: Any = _StoreHoldingPort(datalayer)
    sync: Any = _StoreHoldingPort(datalayer)
    bridge = BTBridge(
        datalayer=datalayer, trigger_activity=trigger, sync_port=sync
    )

    bt = bridge.setup_tree(tree=AlwaysSucceed(), actor_id=datalayer.actor_id)
    bt.setup()

    blackboard = _ports_blackboard()
    assert blackboard.trigger_activity_factory is trigger
    assert blackboard.sync_port is sync


@pytest.mark.spec("DL-07-009")
def test_a_port_without_a_store_is_published_unchanged(
    datalayer: SqliteDataLayer, test_actor_id: str
) -> None:
    """A stateless port has nothing to reconcile and must not be swapped out.

    ``wire_render_port`` is one: it renders objects handed to it and never reads
    or writes a store.
    """
    stateless: Any = _StatelessPort()
    bridge = BTBridge(datalayer=datalayer, wire_render_port=stateless)

    bt = bridge.setup_tree(tree=AlwaysSucceed(), actor_id=test_actor_id)
    bt.setup()

    blackboard = _ports_blackboard()
    assert blackboard.wire_render_port is stateless


# ---------------------------------------------------------------------------
# Failure classification: protocol outcome vs. programming error (CONCERN-3019)
# ---------------------------------------------------------------------------


class _DomainErrorNode(py_trees.behaviour.Behaviour):
    """Node that raises a domain error the way ~28 production nodes do."""

    def update(self) -> Status:
        raise VultronRefusalError("canonical entry rejected")


class _InvalidStatusNode(py_trees.behaviour.Behaviour):
    """Node that reports INVALID mid-execution."""

    def update(self) -> Status:
        return Status.INVALID


class _BrokenNode(py_trees.behaviour.Behaviour):
    """Node that dies of a wrong-typed value, the way #2907 did."""

    def update(self) -> Status:
        raise TypeError("value is not of type VulnerabilityCase")


class _SilentBugNode(py_trees.behaviour.Behaviour):
    """Node whose exception carries no message — an empty ``str(e)``."""

    def update(self) -> Status:
        raise AttributeError()


class _BadSetupNode(py_trees.behaviour.Behaviour):
    """Node that crashes in ``setup()``, before any tick."""

    def setup(self, **kwargs: Any) -> None:
        raise TypeError("setup wired wrong")

    def update(self) -> Status:  # pragma: no cover - never reached
        return Status.SUCCESS


class _BadShutdownNode(py_trees.behaviour.Behaviour):
    """Node that crashes in both ``update()`` and ``shutdown()``."""

    def update(self) -> Status:
        raise TypeError("the failure that actually matters")

    def shutdown(self) -> None:
        raise RuntimeError("shutdown also broken")


class TestFailureClassification:
    """A bare FAILURE conflated a protocol outcome with a crash.

    ``BTBridge.execute_tree`` catches both, so callers that decide whether to
    retry, re-buffer, or log loudly could not tell them apart. The operative
    question for the flag is "would retrying converge?" — for a deliberate
    domain raise yes, for a code bug never.
    """

    def test_domain_raise_is_not_an_internal_error(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A deliberate ``VultronRefusalError`` stays a protocol outcome."""
        bt = bridge.setup_tree(
            tree=_DomainErrorNode(name="DomainError"), actor_id=test_actor_id
        )
        result = bridge.execute_tree(bt)

        assert result.status == Status.FAILURE
        assert result.internal_error is False
        assert "canonical entry rejected" in result.feedback_message

    def test_programming_error_is_flagged(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A ``TypeError`` is caught but marked as not-a-protocol-outcome."""
        bt = bridge.setup_tree(
            tree=_BrokenNode(name="Broken"), actor_id=test_actor_id
        )
        result = bridge.execute_tree(bt)

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "TypeError" in result.feedback_message

    def test_exception_type_is_named_in_the_message(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """The type name is in the message; an empty ``str(e)`` is common."""
        bt = bridge.setup_tree(
            tree=_SilentBugNode(name="SilentBug"), actor_id=test_actor_id
        )
        result = bridge.execute_tree(bt)

        assert result.internal_error is True
        assert "AttributeError" in result.feedback_message

    def test_max_iterations_is_an_internal_error(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A tree that will not settle will not settle on a retry either."""
        bt = bridge.setup_tree(tree=RunNTimes(n=200), actor_id=test_actor_id)
        result = bridge.execute_tree(bt, max_iterations=5)

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        # Pin the branch: without this, the assertions are byte-identical to
        # test_invalid_status_is_an_internal_error and either test would pass
        # on the other's path (CONCERN-3019).
        assert "exceeded max iterations (5)" in result.feedback_message

    def test_invalid_status_is_an_internal_error(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A root in INVALID mid-execution is malformed, not a protocol no."""
        bt = bridge.setup_tree(
            tree=_InvalidStatusNode(name="InvalidStatus"),
            actor_id=test_actor_id,
        )
        result = bridge.execute_tree(bt)

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        # Pin the branch — see test_max_iterations_is_an_internal_error.
        assert "entered INVALID state" in result.feedback_message

    def test_ordinary_failure_is_not_an_internal_error(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A node returning FAILURE is the ordinary protocol path."""
        bt = bridge.setup_tree(tree=AlwaysFail(), actor_id=test_actor_id)
        result = bridge.execute_tree(bt)

        assert result.status == Status.FAILURE
        assert result.internal_error is False

    def test_success_is_not_an_internal_error(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        bt = bridge.setup_tree(tree=AlwaysSucceed(), actor_id=test_actor_id)
        result = bridge.execute_tree(bt)

        assert result.status == Status.SUCCESS
        assert result.internal_error is False

    def test_default_is_not_an_internal_error(self) -> None:
        """Callers constructing a result directly get the safe default."""
        assert BTExecutionResult(status=Status.FAILURE).internal_error is False


class TestClassificationRobustness:
    """The classification must survive the tree lifecycle around the ticks."""

    def test_setup_time_crash_is_caught_and_flagged(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A crash in ``setup()`` used to escape ``execute_tree`` entirely."""
        bt = bridge.setup_tree(
            tree=_BadSetupNode(name="BadSetup"), actor_id=test_actor_id
        )
        result = bridge.execute_tree(bt)

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "TypeError" in result.feedback_message

    def test_shutdown_crash_does_not_mask_the_result(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A raise in the ``finally`` block must not replace the return value."""
        bt = bridge.setup_tree(
            tree=_BadShutdownNode(name="BadShutdown"), actor_id=test_actor_id
        )
        result = bridge.execute_tree(bt)

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "the failure that actually matters" in result.feedback_message

    def test_domain_error_message_names_its_type(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """Both branches name the type, so triage does not need the traceback."""
        bt = bridge.setup_tree(
            tree=_DomainErrorNode(name="DomainError"), actor_id=test_actor_id
        )
        result = bridge.execute_tree(bt)

        assert result.internal_error is False
        assert "VultronRefusalError" in result.feedback_message

    def test_setup_tree_crash_is_classified_not_raised(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """``setup_tree`` was the one fallible call outside the net.

        ``execute_with_setup`` used to call it before entering any ``try``, so a
        wiring bug escaped ``BTBridge`` entirely and reached the caller — a
        FastAPI background task — as a bare exception with no
        ``BTExecutionResult`` at all (CONCERN-3019).
        """

        def _explode(*args: object, **kwargs: object) -> Never:
            raise TypeError("store wired wrong")

        bridge.setup_tree = _explode
        result = bridge.execute_with_setup(
            tree=AlwaysSucceed(), actor_id=test_actor_id
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "TypeError" in result.feedback_message
        assert "store wired wrong" in result.feedback_message

    def test_setup_tree_domain_error_is_not_an_internal_error(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A ``VultronError`` from setup keeps the protocol classification."""

        def _reject(*args: object, **kwargs: object) -> Never:
            raise VultronRefusalError("actor store is not readable")

        bridge.setup_tree = _reject
        result = bridge.execute_with_setup(
            tree=AlwaysSucceed(), actor_id=test_actor_id
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is False
        assert "VultronRefusalError" in result.feedback_message


# ---------------------------------------------------------------------------
# Phase labelling: setup errors and execution errors are distinguishable
# (#3085)
# ---------------------------------------------------------------------------


class TestPhaseLabelling:
    """``execute_with_setup`` must name the phase that actually failed.

    Both calls used to share one ``try``, so anything escaping ``execute_tree``
    was reported as ``"BT setup failed"`` — sending a reader to the wiring when
    the bug was in a node (#3085).  ``execute_tree``'s own catch-all means only
    a patched ``execute_tree`` can reach the execution handlers, which is
    exactly what the split exists to keep true if that catch-all is narrowed.
    """

    def test_a_setup_crash_is_labelled_setup(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        def _explode(*args: object, **kwargs: object) -> Never:
            raise TypeError("store wired wrong")

        bridge.setup_tree = _explode
        result = bridge.execute_with_setup(
            tree=AlwaysSucceed(), actor_id=test_actor_id
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "BT setup failed" in result.feedback_message
        assert "BT execution failed" not in result.feedback_message

    def test_an_execution_crash_is_not_labelled_setup(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """The mislabelling #3085 names, reproduced at its own boundary."""

        def _explode(*args: object, **kwargs: object) -> Never:
            raise TypeError("tick machinery wired wrong")

        bridge.execute_tree = _explode
        result = bridge.execute_with_setup(
            tree=AlwaysSucceed(), actor_id=test_actor_id
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is True
        assert "BT execution failed" in result.feedback_message
        assert "BT setup failed" not in result.feedback_message
        assert "tick machinery wired wrong" in result.feedback_message

    def test_an_execution_domain_error_keeps_its_classification(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A ``VultronRefusalError`` escaping the ticks is still a protocol
        outcome."""

        def _reject(*args: object, **kwargs: object) -> Never:
            raise VultronRefusalError("peer message rejected")

        bridge.execute_tree = _reject
        result = bridge.execute_with_setup(
            tree=AlwaysSucceed(), actor_id=test_actor_id
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is False
        assert (
            "BT execution failed: VultronRefusalError"
            in result.feedback_message
        )

    def test_the_teardown_still_runs_when_execution_raises(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """Splitting the ``try`` must not move either phase out of ``finally``."""
        storage = py_trees.blackboard.Blackboard.storage
        sentinel = object()
        storage["/datalayer"] = sentinel

        def _explode(*args: object, **kwargs: object) -> Never:
            raise TypeError("tick machinery wired wrong")

        bridge.execute_tree = _explode
        result = bridge.execute_with_setup(
            tree=AlwaysSucceed(), actor_id=test_actor_id
        )

        assert result.status == Status.FAILURE
        assert storage["/datalayer"] is sentinel


class TestExceptionResultConsistency:
    """One helper builds every classifying handler's result (#3084).

    The handlers were near-identical copies, and a log-level divergence between
    two of them was #3080.  ``_exception_result`` derives the message, the log
    level, and the ``internal_error`` flag from one input, so they cannot drift
    apart again (CS-22-001).
    """

    def test_a_protocol_outcome_logs_at_warning_without_a_traceback(
        self,
        bridge: BTBridge,
        test_actor_id: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        def _reject(*args: object, **kwargs: object) -> Never:
            raise VultronRefusalError("actor store is not readable")

        bridge.setup_tree = _reject
        with caplog.at_level(logging.DEBUG):
            bridge.execute_with_setup(
                tree=AlwaysSucceed(), actor_id=test_actor_id
            )

        records = [
            r for r in caplog.records if "BT setup failed" in r.getMessage()
        ]
        assert [r.levelno for r in records] == [logging.WARNING]
        assert records[0].exc_info is None

    def test_an_internal_error_logs_at_error_with_a_traceback(
        self,
        bridge: BTBridge,
        test_actor_id: str,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        def _explode(*args: object, **kwargs: object) -> Never:
            raise TypeError("store wired wrong")

        bridge.setup_tree = _explode
        with caplog.at_level(logging.DEBUG):
            bridge.execute_with_setup(
                tree=AlwaysSucceed(), actor_id=test_actor_id
            )

        records = [
            r for r in caplog.records if "BT setup failed" in r.getMessage()
        ]
        assert [r.levelno for r in records] == [logging.ERROR]
        assert records[0].exc_info is not None

    @pytest.mark.parametrize(
        ("patched", "raised", "expected_prefix", "expected_flag"),
        [
            (
                "setup_tree",
                VultronRefusalError("boom"),
                "BT setup failed",
                False,
            ),
            ("setup_tree", TypeError("boom"), "BT setup failed", True),
            (
                "execute_tree",
                VultronRefusalError("boom"),
                "BT execution failed",
                False,
            ),
            ("execute_tree", TypeError("boom"), "BT execution failed", True),
        ],
    )
    def test_every_handler_reports_one_consistent_message(
        self,
        bridge: BTBridge,
        test_actor_id: str,
        patched: str,
        raised: Exception,
        expected_prefix: str,
        expected_flag: bool,
    ) -> None:
        """All four boundaries agree across phase, flag, and both channels."""

        def _raise(*args: object, **kwargs: object) -> Never:
            raise raised

        local_bridge = BTBridge(datalayer=bridge.datalayer)
        setattr(local_bridge, patched, _raise)
        result = local_bridge.execute_with_setup(
            tree=AlwaysSucceed(), actor_id=test_actor_id
        )

        assert result.status == Status.FAILURE
        assert result.internal_error is expected_flag
        assert result.feedback_message.startswith(expected_prefix)
        # feedback_message and the sole errors entry are the same string, and
        # the exception type is named in it because str(e) is empty for several
        # common cases (a bare AttributeError, for one).
        assert result.errors == [result.feedback_message]
        assert type(raised).__name__ in result.feedback_message
        assert "boom" in result.feedback_message

    @pytest.mark.parametrize(
        ("node", "expected_flag"),
        [
            (_DomainErrorNode(name="DomainErrorInTick"), False),
            (_BrokenNode(name="BrokenInTick"), True),
        ],
    )
    def test_the_tick_handlers_report_the_message_in_both_channels(
        self,
        bridge: BTBridge,
        test_actor_id: str,
        node: _BrokenNode | _DomainErrorNode,
        expected_flag: bool,
    ) -> None:
        """The two handlers a real node reaches, exercised through a real tick.

        Patching ``setup_tree``/``execute_tree`` cannot reach ``execute_tree``'s
        own pair — and those are the two where the substitution changed code:
        ``errors.append(msg); errors=errors`` became the helper's
        ``errors=[msg]``.  That is only equivalent because ``errors`` is empty
        on both paths, which this asserts rather than assumes.
        """
        result = bridge.execute_with_setup(tree=node, actor_id=test_actor_id)

        assert result.status == Status.FAILURE
        assert result.internal_error is expected_flag
        assert result.feedback_message.startswith("BT execution failed")
        assert result.errors == [result.feedback_message]


# ---------------------------------------------------------------------------
# Nested executions: /activity and context_data keys are execution-scoped
# (#3161)
# ---------------------------------------------------------------------------


class _NestedExecution(py_trees.behaviour.Behaviour):
    """Run a second ``execute_with_setup`` from inside a tick.

    Many production nodes do exactly this — ``case/nodes/lifecycle.py`` and
    ``case_status_snapshot.py`` among them.  The node records what the
    process-global blackboard held immediately before and after the inner call,
    which is the window the outer tree's remaining ticks read from.
    """

    def __init__(
        self,
        bridge: BTBridge,
        actor_id: str,
        inner_kwargs: dict[str, Any],
        observed: dict[str, Any],
        inner_tree: py_trees.behaviour.Behaviour | None = None,
        name: str = "NestedExecution",
    ) -> None:
        super().__init__(name=name)
        self._bridge = bridge
        self._actor_id = actor_id
        self._inner_kwargs = inner_kwargs
        self._observed = observed
        self._inner_tree = inner_tree or AlwaysSucceed(name="InnerTree")

    def update(self) -> Status:
        storage = py_trees.blackboard.Blackboard.storage
        self._observed["before"] = dict(storage)
        inner = self._bridge.execute_with_setup(
            tree=self._inner_tree,
            actor_id=self._actor_id,
            **self._inner_kwargs,
        )
        self._observed["inner_status"] = inner.status
        self._observed["after"] = dict(storage)
        return Status.SUCCESS


class _RecordResolvedActor(DataLayerAction):
    """Record the actor id this node's own base class resolves for it.

    Module-level per CONCERN-2321 (`notes/testing-pitfalls.md`): py_trees keys
    its class registry by class name, so a BT subclass defined inside a test
    function can be clobbered by a same-named local class in another test.  The
    recording list is injected rather than closed over, which is what makes the
    module-level definition possible.
    """

    def __init__(self, seen: list[str | None], name: str) -> None:
        super().__init__(name=name)
        self._seen = seen

    def update(self) -> Status:
        self._seen.append(self.actor_id)
        return Status.SUCCESS


class TestNestedExecutionKeyIsolation:
    """An inner execution must hand the outer execution's keys back.

    ``setup_tree`` writes ``/activity`` and one key per ``context_data`` entry.
    Before #3510 those were outside ``managed_keys``, so a nested call
    overwrote them and never restored them — the outer tree finished its ticks
    reading the inner call's activity (#3161).
    """

    def test_an_inner_activity_does_not_clobber_the_outer_one(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        observed: dict[str, Any] = {}
        outer_activity = {"type": "Create", "id": "outer"}
        inner_activity = {"type": "Accept", "id": "inner"}

        result = bridge.execute_with_setup(
            tree=_NestedExecution(
                bridge,
                test_actor_id,
                {"activity": inner_activity},
                observed,
            ),
            actor_id=test_actor_id,
            activity=outer_activity,
        )

        assert result.status == Status.SUCCESS
        assert observed["inner_status"] == Status.SUCCESS
        # Prove the harness really seeded the outer key, so the assertion
        # below is about the restore and not about an absent key.
        assert observed["before"]["/activity"] is outer_activity
        assert observed["after"]["/activity"] is outer_activity

    def test_an_inner_context_key_does_not_clobber_the_outer_one(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        observed: dict[str, Any] = {}

        result = bridge.execute_with_setup(
            tree=_NestedExecution(
                bridge, test_actor_id, {"case_id": "inner-case"}, observed
            ),
            actor_id=test_actor_id,
            case_id="outer-case",
        )

        assert result.status == Status.SUCCESS
        assert observed["before"]["/case_id"] == "outer-case"
        assert observed["after"]["/case_id"] == "outer-case"

    def test_a_key_the_outer_execution_never_set_is_removed_again(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """Absence is a state to restore, not a reason to skip the restore."""
        observed: dict[str, Any] = {}

        result = bridge.execute_with_setup(
            tree=_NestedExecution(
                bridge,
                test_actor_id,
                {"activity": {"type": "Accept"}, "case_id": "inner-case"},
                observed,
            ),
            actor_id=test_actor_id,
        )

        assert result.status == Status.SUCCESS
        assert "/activity" not in observed["before"]
        assert "/activity" not in observed["after"]
        assert "/case_id" not in observed["after"]

    @pytest.mark.parametrize(
        "key",
        [
            "datalayer",
            "trigger_activity_factory",
            "sync_port",
            "is_leader",
            "wire_render_port",
            "rm_transition_anomaly",
            "create_case_activity_id",
            "actor_id",
        ],
    )
    def test_every_fixed_managed_key_is_restored(
        self, datalayer: SqliteDataLayer, test_actor_id: str, key: str
    ) -> None:
        """BT-17-007 says "every managed key", so cover the whole fixed list.

        Each parametrization has to be *load-bearing*: unless the sentinel is
        displaced while the tree ticks, the post-run assertion passes whether or
        not the key is in ``managed_keys`` at all.  Under a bare
        ``BTBridge(datalayer=...)`` running ``AlwaysSucceed``, six of these
        eight are inert, each for its own reason:

        - ``is_leader`` — ``setup_tree`` writes it only when the caller passed an
          explicit guard (``_is_leader_explicit``), so a default bridge never
          touches the key.
        - the three ports — ``_ports_for_store`` falls back to
          ``_inherited_port(...)``, which reads the sentinel straight back off
          the process-global blackboard, and ``port_for_store`` returns an
          object that does not opt in unchanged.  ``setup_tree`` then writes
          *the sentinel itself* back, so pre-value == post-value.
        - ``rm_transition_anomaly`` and ``create_case_activity_id`` — no node
          in ``AlwaysSucceed`` writes them.

        So this builds a bridge with distinct injected ports and an explicit
        leadership guard, and asserts on the mid-tick value first.  That
        ``during`` assertion is the guard against silent re-vacuuming: if a
        future change makes a parametrization inert again, it fails here rather
        than passing for the wrong reason.

        The dynamic half (``activity`` and the ``context_data`` keys) is covered
        by the nested-call tests above.
        """
        storage = py_trees.blackboard.Blackboard.storage
        sentinel = object()
        storage[f"/{key}"] = sentinel

        # Distinct objects, so "setup_tree wrote its own value" stays
        # distinguishable from "setup_tree wrote the sentinel back".  These
        # stand in for ports only as blackboard payloads — nothing in the tree
        # below calls them — so a bare object() is sufficient.
        bridge = BTBridge(
            datalayer=datalayer,
            is_leader=lambda: True,
            trigger_activity=cast(Any, object()),
            sync_port=cast(Any, object()),
            wire_render_port=cast(Any, object()),
        )

        observed: dict[str, Any] = {}
        children: list[py_trees.behaviour.Behaviour] = []
        if key == "rm_transition_anomaly":
            # The only key here that no bridge-injected value covers: a node
            # has to write it, the way the received RM guards do (#3101).
            children.append(WriteRMAnomaly())
        elif key == "create_case_activity_id":
            # Node-written too: only the node that builds the case's Create
            # publishes it (CLP-07-011).
            children.append(WriteGenesisCreateId())
        children.append(RecordManagedKeyDuringTick(key, observed))
        tree = py_trees.composites.Sequence(
            name="ObserveManagedKey", memory=False, children=children
        )

        result = bridge.execute_with_setup(tree=tree, actor_id=test_actor_id)

        assert result.status == Status.SUCCESS
        # Harness validity: the execution really did displace the sentinel, so
        # the restore assertion below is about managed_keys rather than about a
        # key nothing ever changed.
        assert observed["during"] is not sentinel
        assert storage[f"/{key}"] is sentinel

    def test_the_outer_execution_leaves_no_context_key_behind(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """The same rule at the outermost boundary: nothing leaks to the next run."""
        storage = py_trees.blackboard.Blackboard.storage

        result = bridge.execute_with_setup(
            tree=AlwaysSucceed(),
            actor_id=test_actor_id,
            activity={"type": "Create"},
            case_id="outer-case",
        )

        assert result.status == Status.SUCCESS
        assert "/activity" not in storage
        assert "/case_id" not in storage

    def test_an_inner_actor_id_does_not_clobber_the_outer_one(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """A nested execution's actor must not outlive it on the blackboard.

        A nested call can legitimately run as a different, co-hosted actor, whose
        store the bridge re-scopes to.  Without the restore that inner actor
        stays on the blackboard for the rest of the outer tree's ticks.
        """
        observed: dict[str, Any] = {}
        inner_seen: list[str | None] = []
        inner_actor = "https://test.example/actors/case-actor"

        result = bridge.execute_with_setup(
            tree=_NestedExecution(
                bridge,
                inner_actor,
                {},
                observed,
                inner_tree=_RecordResolvedActor(
                    seen=inner_seen, name="RecordInnerActor"
                ),
            ),
            actor_id=test_actor_id,
        )

        assert result.status == Status.SUCCESS
        # Harness validity: the inner execution ran, and it ran as a *different*
        # actor.  Without these two the assertion below passes trivially if the
        # inner call is leadership-skipped or if setup_tree stops writing the
        # key at all.
        assert observed["inner_status"] == Status.SUCCESS
        assert inner_seen == [inner_actor]

        assert observed["before"]["/actor_id"] == test_actor_id
        assert observed["after"]["/actor_id"] == test_actor_id

    def test_a_later_sibling_reads_its_own_trees_actor(
        self, bridge: BTBridge, test_actor_id: str
    ) -> None:
        """The reachable consequence, at the layer that actually suffered it.

        Node bases re-read ``/actor_id`` in ``initialise()`` — not ``setup()`` —
        and py_trees calls ``initialise()`` on every tick in which the node was
        not RUNNING.  So asserting on the raw blackboard is not enough: this
        asserts what a *sibling node* resolves, which is what
        ``OwnerLeaveSeq``'s ledger-committing node does downstream of a nested
        call (``case/receive_close_case_tree/closure_effects.py``).
        """
        inner_actor = "https://test.example/actors/case-actor"
        outer_seen: list[str | None] = []
        inner_seen: list[str | None] = []
        observed: dict[str, Any] = {}

        sequence = py_trees.composites.Sequence(
            name="NestedThenSibling",
            memory=False,
            children=[
                _NestedExecution(
                    bridge,
                    inner_actor,
                    {},
                    observed,
                    inner_tree=_RecordResolvedActor(
                        seen=inner_seen, name="RecordInnerActor"
                    ),
                ),
                _RecordResolvedActor(seen=outer_seen, name="RecordOuterActor"),
            ],
        )

        result = bridge.execute_with_setup(
            tree=sequence, actor_id=test_actor_id
        )

        assert result.status == Status.SUCCESS
        assert observed["inner_status"] == Status.SUCCESS
        # Harness validity: the inner tree really did run as a *different*
        # actor, so the assertion below is about the restore rather than about
        # a key nothing ever changed.
        assert inner_seen == [inner_actor]
        assert outer_seen == [test_actor_id]

    # BT-17-007 says the restore happens "on every outcome".  The tests above
    # all run an inner tree that SUCCEEDs, which only exercises the ``finally``
    # via the normal return.  The three below cover the other ways out: a
    # FAILURE status, an exception escaping the ticks, and a setup-phase raise —
    # the last being a code path this PR introduced, whose early ``return`` from
    # the setup handler leaves the shared ``finally`` as the only thing that
    # restores anything.

    @pytest.mark.parametrize(
        ("inner_tree_factory", "expected_inner_status"),
        [
            (AlwaysFail, Status.FAILURE),
            (ExceptionNode, Status.FAILURE),
        ],
        ids=["inner-returns-failure", "inner-raises"],
    )
    def test_the_dynamic_keys_are_restored_on_a_failing_inner_tree(
        self,
        bridge: BTBridge,
        test_actor_id: str,
        inner_tree_factory: type[AlwaysFail | ExceptionNode],
        expected_inner_status: Status,
    ) -> None:
        """A nested call that fails still hands the outer values back."""
        observed: dict[str, Any] = {}
        inner_actor = "https://test.example/actors/case-actor"

        result = bridge.execute_with_setup(
            tree=_NestedExecution(
                bridge,
                inner_actor,
                {
                    "activity": {"type": "Update", "id": "inner-activity"},
                    "case_id": "inner-case",
                },
                observed,
                inner_tree=inner_tree_factory(),
            ),
            actor_id=test_actor_id,
            activity={"type": "Create", "id": "outer-activity"},
            case_id="outer-case",
        )

        assert result.status == Status.SUCCESS
        # Harness validity: the inner call really did take the failing path, so
        # this is not silently re-testing the SUCCESS route.
        assert observed["inner_status"] == expected_inner_status

        after = observed["after"]
        assert after["/activity"] == {"type": "Create", "id": "outer-activity"}
        assert after["/case_id"] == "outer-case"
        assert after["/actor_id"] == test_actor_id

    def test_the_dynamic_keys_are_restored_when_setup_raises(
        self,
        bridge: BTBridge,
        test_actor_id: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The setup-phase early return must still pass through the teardown.

        ``execute_with_setup`` returns from inside its setup ``except`` blocks,
        so nothing on that path restores a key except the shared ``finally``.
        The inner call here is given keys the outer execution also holds, and
        ``setup_tree`` is made to raise *after* it would have written them —
        which is what makes this a restore test rather than a "setup never got
        that far" test.
        """
        real_setup_tree = BTBridge.setup_tree
        during: dict[str, Any] = {}

        def _setup_then_explode(
            self: BTBridge,
            tree: py_trees.behaviour.Behaviour,
            actor_id: str,
            activity: object = None,
            **kw: Any,
        ) -> Never:
            # Called for its blackboard writes; the tree it returns is
            # deliberately discarded, since this setup never completes.
            real_setup_tree(self, tree, actor_id, activity, **kw)
            storage = py_trees.blackboard.Blackboard.storage
            during["activity"] = storage.get("/activity")
            during["case_id"] = storage.get("/case_id")
            during["actor_id"] = storage.get("/actor_id")
            raise RuntimeError("setup exploded after writing its keys")

        observed: dict[str, Any] = {}
        inner_actor = "https://test.example/actors/case-actor"

        class _NestedWithBrokenSetup(_NestedExecution):
            def update(self) -> Status:
                monkeypatch.setattr(
                    BTBridge, "setup_tree", _setup_then_explode
                )
                try:
                    return super().update()
                finally:
                    monkeypatch.setattr(
                        BTBridge, "setup_tree", real_setup_tree
                    )

        result = bridge.execute_with_setup(
            tree=_NestedWithBrokenSetup(
                bridge,
                inner_actor,
                {
                    "activity": {"type": "Update", "id": "inner-activity"},
                    "case_id": "inner-case",
                },
                observed,
            ),
            actor_id=test_actor_id,
            activity={"type": "Create", "id": "outer-activity"},
            case_id="outer-case",
        )

        assert result.status == Status.SUCCESS
        # The inner setup failed, and was classified as a setup-phase internal
        # error rather than an execution one.
        assert observed["inner_status"] == Status.FAILURE
        # Harness validity: setup really did overwrite the outer values before
        # raising, so the restore below has something to undo.
        assert during["activity"] == {"type": "Update", "id": "inner-activity"}
        assert during["case_id"] == "inner-case"
        assert during["actor_id"] == inner_actor

        after = observed["after"]
        assert after["/activity"] == {"type": "Create", "id": "outer-activity"}
        assert after["/case_id"] == "outer-case"
        assert after["/actor_id"] == test_actor_id


class _RaiseWiring(py_trees.behaviour.Behaviour):
    def update(self) -> Status:
        from vultron.errors import VultronWiringError

        raise VultronWiringError("sync_port must be injected")


def test_wiring_error_is_flagged_internal() -> None:
    """A missing port is our fault, not the peer's (#2255)."""
    bridge = BTBridge(
        datalayer=SqliteDataLayer("sqlite:///:memory:", actor_id="a")
    )
    result = bridge.execute_with_setup(_RaiseWiring(name="W"), actor_id="a")
    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "VultronWiringError: sync_port must be injected" in (
        result.feedback_message
    )


class _PortedNode(DataLayerActionWithPorts):
    def update(self) -> Status:
        return Status.SUCCESS


def test_port_wiring_is_logged_on_the_port_wiring_logger(
    bridge: BTBridge, test_actor_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    """py_trees' per-port registration lines leave the node's own logger.

    They restate a node class's declared ports on every tree build — over half
    of every container's DEBUG output in CI (#4600) — so they get a logger of
    their own that the entry points keep at INFO (``vultron.logging_setup``).
    """
    bt = bridge.setup_tree(tree=_PortedNode("ported"), actor_id=test_actor_id)

    with caplog.at_level(logging.DEBUG):
        bridge.execute_tree(bt)

    wiring = [
        r for r in caplog.records if "Registered blackboard key" in r.message
    ]
    assert wiring, "expected py_trees to log the port registrations"
    assert {r.name for r in wiring} == {PORT_WIRING_LOGGER_NAME}


# A run releases every blackboard client it registered (#6727)


class _ReadsTheStore(DataLayerCondition):
    """Registers its client in ``setup()``, as the project's nodes do."""

    def update(self) -> Status:
        return Status.SUCCESS


class _RegistersAtBuild(py_trees.behaviour.Behaviour):
    """Registers its client when the tree is built, as a call-out seam does."""

    def __init__(self, name: str = "RegistersAtBuild") -> None:
        super().__init__(name=name)
        self.bb = self.attach_blackboard_client(name=name)
        self.bb.register_key(
            key="actor_id", access=py_trees.common.Access.READ
        )

    def update(self) -> Status:
        return Status.SUCCESS


def _tree_registering_clients() -> py_trees.behaviour.Behaviour:
    return py_trees.composites.Sequence(
        name="Root",
        memory=False,
        children=[
            _ReadsTheStore("ReadsTheStore"),
            _PortedNode("Ported"),
            _RegistersAtBuild(),
        ],
    )


@pytest.mark.parametrize(
    "outcome_tree",
    [_tree_registering_clients, AlwaysFail],
    ids=["success", "failure"],
)
@pytest.mark.spec("BT-25-004")
def test_execute_with_setup_leaves_no_blackboard_client_registered(
    bridge: BTBridge,
    test_actor_id: str,
    outcome_tree: Callable[..., Any] | type[AlwaysFail],
) -> None:
    """The registry holds nothing of the run's once it returns (#6727).

    py_trees keeps every ``Client`` in process-global maps until something
    unregisters it, and collecting the ``Client`` does not.  Left there, each
    run grew the registry by one entry per node, about 5,000 entries per demo
    test, for the life of the process.
    """
    before = registry_snapshot()

    bridge.execute_with_setup(tree=outcome_tree(), actor_id=test_actor_id)

    gained = registry_snapshot().gained_since(before)
    assert not gained, gained.describe()


@pytest.mark.spec("BT-25-004")
def test_a_failed_setup_leaves_no_blackboard_client_registered(
    bridge: BTBridge, datalayer: SqliteDataLayer
) -> None:
    """The bridge's own client is released when the store lookup refuses."""
    foreign_actor_id = "https://example.org/actors/test-actor"
    before = registry_snapshot()

    result = bridge.execute_with_setup(
        tree=_tree_registering_clients(), actor_id=foreign_actor_id
    )

    assert result.internal_error is True
    gained = registry_snapshot().gained_since(before)
    assert not gained, gained.describe()


@pytest.mark.spec("BT-25-004")
def test_releasing_the_run_keeps_the_storage_it_does_not_manage(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Release unregisters clients only; storage is BT-17-007's to restore."""
    storage = py_trees.blackboard.Blackboard.storage
    storage["/actor_id"] = "an outer run's actor"

    bridge.execute_with_setup(
        tree=_tree_registering_clients(), actor_id=test_actor_id
    )

    assert storage["/actor_id"] == "an outer run's actor"


@pytest.mark.spec("BT-25-004")
def test_a_nested_run_leaves_the_outer_runs_clients_registered(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """An inner run releases only its own tree's clients."""
    outer_node = _RegistersAtBuild("Outer")
    seen: list[bool] = []

    class _RunsAnInnerTree(py_trees.behaviour.Behaviour):
        def update(self) -> Status:
            bridge.execute_with_setup(
                tree=_tree_registering_clients(), actor_id=test_actor_id
            )
            seen.append(
                outer_node.bb.id() in py_trees.blackboard.Blackboard.clients
            )
            return Status.SUCCESS

    before = registry_snapshot()
    bridge.execute_with_setup(
        tree=py_trees.composites.Sequence(
            name="Outer",
            memory=False,
            children=[outer_node, _RunsAnInnerTree(name="Inner")],
        ),
        actor_id=test_actor_id,
    )

    assert seen == [True]
    gained = registry_snapshot().gained_since(before)
    assert not gained, gained.describe()


@pytest.mark.spec("BT-25-004")
def test_a_leader_skip_releases_the_clients_the_tree_registered_at_build(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """Nothing ticks, but a client registered at build ends with the tree."""
    bridge.is_leader = lambda: False
    tree = _tree_registering_clients()
    before = registry_snapshot()

    result = bridge.execute_with_setup(tree=tree, actor_id=test_actor_id)

    assert result.leader_skipped is True
    assert before.clients - registry_snapshot().clients
    assert not registry_snapshot().gained_since(before)


@pytest.mark.spec("BT-25-004")
def test_a_tree_run_again_by_its_owner_registers_its_clients_afresh(
    bridge: BTBridge, test_actor_id: str
) -> None:
    """A held writer re-run through the bridge still reads its keys.

    Some nodes still hold a writer subtree and run it more than once
    (``rm_closure``'s one writer per rung).  Its nodes attach their clients in
    ``setup()``, so the second run's setup attaches fresh ones in place of the
    released ones.
    """
    writer = py_trees.composites.Sequence(
        name="Writer",
        memory=False,
        children=[_ReadsTheStore("ReadsTheStore"), _PortedNode("Ported")],
    )
    before = registry_snapshot()

    first = bridge.execute_with_setup(tree=writer, actor_id=test_actor_id)
    second = bridge.execute_with_setup(tree=writer, actor_id=test_actor_id)

    assert (first.status, second.status) == (Status.SUCCESS, Status.SUCCESS)
    assert second.internal_error is False
    gained = registry_snapshot().gained_since(before)
    assert not gained, gained.describe()


@pytest.mark.spec("BTND-09-004")
def test_raise_if_internal_raises_for_an_internal_error() -> None:
    """A nested result's internal error is raised, naming the nested run."""
    result = BTExecutionResult(
        status=Status.FAILURE,
        feedback_message="BT execution failed with internal error: boom",
        internal_error=True,
    )
    with pytest.raises(
        VultronBTInternalError,
        match="nested write failed: BT execution failed with internal error",
    ):
        result.raise_if_internal("nested write")


@pytest.mark.parametrize(
    "status", [Status.SUCCESS, Status.FAILURE], ids=["success", "failure"]
)
def test_raise_if_internal_passes_a_result_with_no_internal_error(
    status: Status,
) -> None:
    """A success, or a failure the tree reported, is returned to the caller."""
    BTExecutionResult(status=status).raise_if_internal("nested write")
