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

"""A fork inside a tree: two exclusive arms, chosen by a condition at tick time.

A tree has one shape for every act it runs for (BT-25), so a choice that
depends on a value found at run time is a node of the tree, never a choice of
which tree to build.  :func:`fork_on` builds the two arms once; the condition
picks which one runs when the tree ticks.  The trigger-side role fork
(:mod:`~vultron.core.behaviors.trigger_role_fork`) is the same shape with
the CASE_MANAGER role as its condition.
"""

from collections.abc import Callable

import py_trees

from vultron.core.behaviors.case.nodes.path_branch import wrap_children

__all__ = ["fork_on"]


def fork_on(
    name: str,
    condition: Callable[[str], py_trees.behaviour.Behaviour],
    when_true: list[py_trees.behaviour.Behaviour],
    when_false: list[py_trees.behaviour.Behaviour],
) -> py_trees.composites.Sequence:
    """Run *when_true* when *condition* holds at tick time, else *when_false*.

    *condition* builds the condition node under the name it is given; it is
    called once per arm, because a node has one parent.  It must be a pure
    condition: it writes nothing and answers the same both times.

    Structure::

        <name> (Sequence)
        ├── <name>IfTrue (Selector)
        │   ├── Inverter(<name>Holds)      # SUCCESS (skip) when it fails
        │   └── <when_true>
        └── <name>IfFalse (Selector)
            ├── <name>HoldsSoSkip          # SUCCESS (skip) when it holds
            └── <when_false>

    Exactly one arm runs.  An arm that runs and fails fails the fork with
    its own reason, so a failure is never answered by the other arm, nor
    masked as a skip (the shape of ``create_case_manager_gated_tree``).
    """
    return py_trees.composites.Sequence(
        name=name,
        memory=False,
        children=[
            py_trees.composites.Selector(
                name=f"{name}IfTrue",
                memory=False,
                children=[
                    py_trees.decorators.Inverter(
                        name=f"{name}DoesNotHold",
                        child=condition(f"{name}Holds"),
                    ),
                    wrap_children(f"{name}IfTrue", when_true),
                ],
            ),
            py_trees.composites.Selector(
                name=f"{name}IfFalse",
                memory=False,
                children=[
                    condition(f"{name}HoldsSoSkip"),
                    wrap_children(f"{name}IfFalse", when_false),
                ],
            ),
        ],
    )
