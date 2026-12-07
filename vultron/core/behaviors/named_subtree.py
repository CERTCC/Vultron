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

"""A node that is one fixed subtree under its own name (BT-25-001).

A node that used to run a writer through a nested ``BTBridge`` run composes
it as a child instead: the writer and the steps around it become one
fixed-shape subtree, and :class:`NamedSubtree` gives that subtree the node's
name and class, so a tree that builds the node, and a test that checks for
it, still finds it where it was (ADR-0207).

The subtree is the node's only child, so a walk over the tree reaches every
node in it, and an error a node in it raises leaves the tree as the act's
own, with nothing between it and ``BTBridge`` (BTND-09-004, ADR-0223).
"""

import logging

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.bridge import BTBridge
from vultron.core.behaviors.node_logger import node_logger

__all__ = ["NamedSubtree"]


class NamedSubtree(py_trees.decorators.Decorator):
    """Run *child*, a fixed subtree, and answer with its status.

    The node's status is the child's.  On a failure its
    ``feedback_message`` is the reason of the step that failed, which
    ``BTBridge.get_failure_reason`` finds below the subtree's composites, so
    a run of the node alone reports what a run of the old leaf did.

    A subclass builds its subtree in ``__init__`` and hands it to this
    constructor; it adds no branching of its own, which lives in the
    subtree's composites.

    Args:
        child: The subtree the node runs.
        name: The node's name.
    """

    # py_trees types ``Behaviour.logger`` as its own logger class; nodes
    # rebind it to a stdlib logger (``node_logger``).
    logger: logging.Logger

    def __init__(self, child: py_trees.behaviour.Behaviour, name: str) -> None:
        super().__init__(name=name, child=child)
        self.logger = node_logger(self)

    def update(self) -> Status:
        status = self.decorated.status
        self.feedback_message = (
            BTBridge.get_failure_reason(self.decorated)
            if status == Status.FAILURE
            else self.decorated.feedback_message
        )
        return status
