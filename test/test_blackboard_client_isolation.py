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

"""Test that the autouse fixture clears the py_trees client registry.

#6554 AC-4, also mentions #5572 (already closed).
"""

import py_trees.blackboard


def test_every_test_starts_with_empty_registry_a() -> None:
    """Each test starts with an empty client registry (test A)."""
    # The autouse clear_py_trees_blackboard fixture clears both storage
    # and the client registry before every test, so this test starts with
    # an empty registry regardless of what earlier tests did.
    assert len(py_trees.blackboard.Blackboard.clients) == 0
    assert len(py_trees.blackboard.Blackboard.storage) == 0

    # Register a client that will NOT be released, to prove the fixture
    # clears it after this test ends.
    client = py_trees.blackboard.Client(name="test-client-a")
    client.register_key(key="test_key_a", access=py_trees.common.Access.WRITE)
    client.set("test_key_a", "value_from_test_a")


def test_every_test_starts_with_empty_registry_b() -> None:
    """Each test starts with an empty client registry (test B)."""
    # This test also starts with an empty registry, proving that the
    # fixture cleared the client test A registered.
    assert len(py_trees.blackboard.Blackboard.clients) == 0
    assert len(py_trees.blackboard.Blackboard.storage) == 0

    # Register a different client
    client = py_trees.blackboard.Client(name="test-client-b")
    client.register_key(key="test_key_b", access=py_trees.common.Access.WRITE)
    client.set("test_key_b", "value_from_test_b")
