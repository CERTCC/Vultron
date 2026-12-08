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

"""Process-global state is reset between tests by the root conftest (TB-06-003).

Each class is an **ordered pair**: the first test leaves process-global state
behind exactly as production code would, and the second asserts it starts
without it. They live at the test root, outside every directory that used to
carry its own clearing fixture, so they exercise the root ``test/conftest.py``
fixtures and nothing else.

The pair only means something when both tests run, in order, in one process.
The first sets a module flag; the second fails loudly when the flag is unset
rather than passing on an empty precondition (a vacuous assertion).  Under
``-n`` the module-wide ``xdist_group`` mark keeps every pair on one worker;
the ``--dist loadgroup`` in ``addopts`` is what makes xdist honor it.

The client registry needs no pair: its test drives the root fixture's own
generator (``inspect.unwrap``), so it reads the registry on both sides of a
test boundary inside one test, whatever ran before it and wherever xdist
puts it.

Regression for #3996: a node that wrote ``/participant`` only when it found a
participant left the previous test's participant on the process-global
``py_trees`` blackboard, and a later use-case test outside
``test/core/behaviors/`` (which had no clearing fixture) transitioned it.
"""

from __future__ import annotations

import inspect
import logging

import py_trees
import pytest
from py_trees.common import Status

from test.conftest import TEST_ACTOR_ID, clear_py_trees_blackboard
from test.support.act_runner import run_tree
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge
from vultron.logging_setup import (
    restore_third_party_log_levels,
    suppress_third_party_info_noise,
)

pytestmark = pytest.mark.xdist_group("process_global_isolation")

#: A node-written key that is *not* on ``BTBridge``'s ``managed_keys`` list, so
#: the bridge does not restore it when the execution ends.
_LEAKED_KEY = "participant"

#: Set by the first test of each pair; read by the second.
_RAN: dict[str, bool] = {
    "blackboard": False,
    "log_levels": False,
}


class _WriteParticipantNode(py_trees.behaviour.Behaviour):
    """Writes an output key straight to storage, as a port-based node does."""

    def update(self) -> Status:
        py_trees.blackboard.Blackboard.storage[f"/{_LEAKED_KEY}"] = (
            "stale-participant-from-a-previous-test"
        )
        return Status.SUCCESS


def _require_writer(name: str) -> None:
    assert _RAN[name], (
        f"the {name!r} writer test did not run before this one in this "
        "process, so this assertion would pass on nothing — run the whole "
        "module, in order, without xdist splitting it"
    )


class TestBlackboardIsClearedBetweenTests:
    def test_1_bt_execution_leaves_an_unmanaged_key_behind(self) -> None:
        bridge = BTBridge(
            datalayer=SqliteDataLayer(
                "sqlite:///:memory:", actor_id=TEST_ACTOR_ID
            )
        )

        result = run_tree(
            bridge,
            _WriteParticipantNode(name="WriteParticipant"),
            actor_id=TEST_ACTOR_ID,
        )

        assert result.status == Status.SUCCESS
        # The precondition of the next test: the bridge does not clean this up.
        storage = py_trees.blackboard.Blackboard.storage
        assert f"/{_LEAKED_KEY}" in storage
        _RAN["blackboard"] = True

    def test_2_next_test_starts_without_the_stale_key(self) -> None:
        _require_writer("blackboard")
        assert f"/{_LEAKED_KEY}" not in py_trees.blackboard.Blackboard.storage


class TestThirdPartyLogSuppressionIsUndoneBetweenTests:
    def test_1_entry_point_suppresses_without_restoring(self) -> None:
        logging.getLogger("transitions").setLevel(logging.NOTSET)

        # As the demo CLI does: suppress, and never restore.
        suppress_third_party_info_noise(logging.INFO)

        assert logging.getLogger("transitions").level == logging.WARNING
        _RAN["log_levels"] = True

    def test_2_next_tests_restore_keeps_the_level_it_set(self) -> None:
        _require_writer("log_levels")
        transitions_logger = logging.getLogger("transitions")
        transitions_logger.setLevel(logging.ERROR)

        # A stale saved-levels map would reset this to the previous test's
        # NOTSET.
        restore_third_party_log_levels()

        assert transitions_logger.level == logging.ERROR


def _registry() -> tuple[int, int, int]:
    """(clients, key registrations, stored values) on the blackboard now."""
    board = py_trees.blackboard.Blackboard
    return len(board.clients), len(board.metadata), len(board.storage)


def _leave_a_client(name: str) -> py_trees.blackboard.Client:
    """Register a client and a key, and never release them (as a leak does)."""
    client = py_trees.blackboard.Client(name=name)
    client.register_key(key=name, access=py_trees.common.Access.WRITE)
    client.set(name, "left behind")
    return client


def test_the_root_fixture_empties_the_client_registry_on_both_sides() -> None:
    """A test starts and ends with no client an earlier one left (TB-06-005).

    The registry is ``clients`` and each key's reader and writer sets in
    ``metadata``; a test that ticks nodes outside a tree runner, or builds a
    client of its own, leaves both behind (#6554 AC-4).  Driving the fixture
    here stands in for the boundary between two tests.
    """
    _leave_a_client("left_by_an_earlier_test")
    assert _registry() == (1, 1, 1)

    boundary = inspect.unwrap(clear_py_trees_blackboard)()
    next(boundary)  # the next test's setup
    assert _registry() == (0, 0, 0)

    _leave_a_client("left_by_this_test")
    assert _registry() == (1, 1, 1)
    with pytest.raises(StopIteration):
        next(boundary)  # its teardown
    assert _registry() == (0, 0, 0)
