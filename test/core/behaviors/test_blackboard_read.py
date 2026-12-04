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

"""``value_if_set`` reads only absence as ``None`` (BTND-09-004)."""

from collections.abc import Iterator

import py_trees
import pytest

from vultron.core.behaviors.blackboard_read import value_if_set

_KEY = "blackboard_read_test_key"


@pytest.fixture
def client() -> Iterator[py_trees.blackboard.Client]:
    py_trees.blackboard.Blackboard.unset(_KEY)
    reader = py_trees.blackboard.Client(name="blackboard-read-test")
    reader.register_key(_KEY, access=py_trees.common.Access.READ)
    yield reader
    reader.unregister()
    py_trees.blackboard.Blackboard.unset(_KEY)


def test_an_unset_key_reads_as_none(
    client: py_trees.blackboard.Client,
) -> None:

    assert value_if_set(client, _KEY) is None


def test_a_set_key_reads_its_value(
    client: py_trees.blackboard.Client,
) -> None:

    py_trees.blackboard.Blackboard.set(_KEY, "here")

    assert value_if_set(client, _KEY) == "here"


@pytest.mark.spec("BTND-09-004")
def test_a_key_the_client_never_registered_raises(
    client: py_trees.blackboard.Client,
) -> None:
    """Not registering a key is a wiring bug, never an absent value."""
    with pytest.raises(AttributeError):
        value_if_set(client, "a_key_never_registered")
