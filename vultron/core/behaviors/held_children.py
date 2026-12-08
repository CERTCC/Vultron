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

"""A node that ticks children it holds, and stops them when it is stopped.

A node whose ``tick()`` runs its own step and then ticks the children it
holds (the commit subtree, a work-list loop) is not a composite, so
py_trees does not stop those children when a parent stops the node.
:class:`HoldsChildren` does: stopping the node at ``INVALID`` stops each
held child that is not already ``INVALID``, so no child is left
``RUNNING`` or holding a stale status for the next tick.
"""

import py_trees
from py_trees.common import Status

__all__ = ["HoldsChildren"]


class HoldsChildren(py_trees.behaviour.Behaviour):
    """Stop every held child when the node is stopped at ``INVALID``."""

    def stop(self, new_status: Status) -> None:
        if new_status == Status.INVALID:
            for child in self.children:
                if child.status != Status.INVALID:
                    child.stop(Status.INVALID)
        super().stop(new_status)
