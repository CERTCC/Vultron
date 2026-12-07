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
"""The role fork a trigger tree takes: the CASE_MANAGER's act, or an ask.

A trigger runs on the actor's own initiative, so no received path chose it
and there is no path stage whose answer an arm could read (ADR-0153 governs
the received side alone).  A trigger whose act differs at the CASE_MANAGER
reads the role in its tree instead, with :func:`by_case_manager_role`, so its
tree has one fixed shape whichever actor runs it and the use case reads no
store before the run (BT-25-009).  The embargo triggers, the add-note
trigger and the direct-invite trigger share it (BT-17-001, EP-09-008,
CM-17-017).
"""

import py_trees

from vultron.core.behaviors.case.nodes.conditions import CheckIsCaseManagerNode
from vultron.core.behaviors.case.nodes.path_branch import wrap_children
from vultron.core.behaviors.case.nodes.role_gates import (
    create_case_manager_gated_tree,
)
from vultron.core.behaviors.case_id_scope import with_case_id

__all__ = ["by_case_manager_role", "skip_at_case_manager"]


def skip_at_case_manager(
    name: str,
    case_id: str | None,
    children: list[py_trees.behaviour.Behaviour],
) -> py_trees.composites.Selector:
    """Run *children* only when the executing actor is **not** the CASE_MANAGER.

    The complement of
    :func:`~vultron.core.behaviors.case.nodes.role_gates.create_case_manager_gated_tree`,
    kept on the trigger side because a received tree asks for this with
    :meth:`~vultron.core.behaviors.case.nodes.path_branch.OnPaths.off_case_manager`
    instead, and the factory builds the branch (HP-01-038).

    Structure::

        <name> (Selector)
        ├── SkipIfCaseManager (CheckIsCaseManagerNode)  # SUCCESS when it is
        └── <children>                                  # only when it is not

    No ``Inverter`` is needed and no failure is masked: the first arm is a
    pure condition, so a Selector that falls through to *children* reports
    their FAILURE as its own.
    """
    return py_trees.composites.Selector(
        name=name,
        memory=False,
        children=[
            with_case_id(
                CheckIsCaseManagerNode(name="SkipIfCaseManager"), case_id
            ),
            wrap_children(name, children),
        ],
    )


def by_case_manager_role(
    name: str,
    case_id: str | None,
    as_case_manager: list[py_trees.behaviour.Behaviour],
    otherwise: list[py_trees.behaviour.Behaviour],
    otherwise_suffix: str = "AskCaseManager",
    *,
    as_one_act: bool = True,
) -> list[py_trees.behaviour.Behaviour]:
    """The two mutually exclusive arms of a trigger tree's role fork.

    Exactly one arm runs for any actor.  With *as_one_act* (the default) the
    CASE_MANAGER arm is one act: its commit and every consequence a later
    node in the arm commits run in one ``ActTransaction``, so a failure
    anywhere in the arm keeps nothing it wrote (CLP-07-015, ADR-0146).
    *otherwise_suffix* names the non-manager arm for what it does; the
    default fits every arm that asks the CASE_MANAGER.
    """
    return [
        create_case_manager_gated_tree(
            name=f"{name}AsCaseManager",
            case_id=case_id,
            children=as_case_manager,
            as_one_act=as_one_act,
        ),
        skip_at_case_manager(
            name=f"{name}{otherwise_suffix}",
            case_id=case_id,
            children=otherwise,
        ),
    ]
