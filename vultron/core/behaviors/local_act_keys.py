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

"""A subtree whose per-act key writes end with its tick.

Some subtrees are an act of their own inside a larger tree: a clock
decision the CASE_MANAGER takes before it judges the activity
(``ClockDecision``, CLP-10-025), or the termination that follows the case
owner's rejection of a revision once disclosure has happened (EMB-04-002).
Such a subtree finds its own values, the embargo it ends among them, and
publishes them for its own nodes.  Left on the blackboard, they would
replace the value the enclosing tree's lookup published for the same key,
and a later node of that tree would act on the wrong embargo.

:func:`published_keys_restored` puts every per-act key the subtree publishes
back as it was once the subtree's tick ends, on every outcome;
:class:`LocalActKeys` is the decorator that does it.  A node that restores
its subtree's keys this way is a
:class:`~vultron.core.behaviors.act_inputs.RestoresActKeys`, so the
one-source check counts nothing below it as a source of the enclosing
tree's keys (BT-25-011).
"""

from collections.abc import Iterator
from contextlib import contextmanager

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.act_inputs import subtree_published_act_keys
from vultron.core.behaviors.act_keys import ActKey
from vultron.core.behaviors.blackboard_scope import (
    restore_keys,
    snapshot_keys,
)

__all__ = ["LocalActKeys", "published_keys_restored", "with_local_act_keys"]


@contextmanager
def published_keys_restored(
    subtree: py_trees.behaviour.Behaviour,
) -> Iterator[frozenset[ActKey]]:
    """Restore, on exit, every per-act key *subtree* publishes.

    Yields the keys it restores.  Each key gets back what it held before,
    absent included (``blackboard_scope``).
    """
    keys = subtree_published_act_keys(subtree)
    storage = py_trees.blackboard.Blackboard.storage
    saved = snapshot_keys(storage, [key.name for key in keys])
    try:
        yield keys
    finally:
        restore_keys(storage, saved)


class LocalActKeys(py_trees.decorators.Decorator):
    """Decorator: *child*'s per-act key writes end with its tick.

    Passes the child's status and reason through unchanged.

    Args:
        child: The subtree that is an act of its own.
        name: Node name; defaults to the child's.
    """

    def __init__(
        self, child: py_trees.behaviour.Behaviour, name: str | None = None
    ) -> None:
        super().__init__(name=name or child.name, child=child)

    def restored_act_keys(self) -> frozenset[ActKey]:
        """Every per-act key the child's subtree publishes."""
        return subtree_published_act_keys(self.decorated)

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        with published_keys_restored(self.decorated):
            yield from super().tick()

    def update(self) -> Status:
        self.feedback_message = self.decorated.feedback_message
        return self.decorated.status


def with_local_act_keys(
    node: py_trees.behaviour.Behaviour,
) -> LocalActKeys:
    """*node*, its per-act key writes ending with its tick (:class:`LocalActKeys`)."""
    return LocalActKeys(node)
