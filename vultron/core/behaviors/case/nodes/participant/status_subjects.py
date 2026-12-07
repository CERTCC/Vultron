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

"""Write a participant's status as a child of the act's tree (BT-25-001).

A node that seats a participant and then records the participant's first
status used to run the status writer in a nested tree of its own.  Now the
seating node only decides: it publishes the subjects whose status is to be
written, ``[]`` when there is nothing to write, and
:func:`for_each_status_subject` ticks the writer subtree once per subject
under a :class:`~vultron.core.behaviors.work_list_loop.WorkListLoop`.  The
writers read the subject from :data:`STATUS_SUBJECT_KEY` (BT-25-003), so
they are built once, with no actor of their own, and an internal error in
one is the act's internal error rather than a nested run's ``FAILURE``.
"""

import py_trees
from py_trees.ports import PortInformation

from vultron.core.behaviors.work_list_loop import WorkListLoop

__all__ = [
    "STATUS_SUBJECTS_PORT",
    "STATUS_SUBJECT_KEY",
    "for_each_status_subject",
    "status_subjects_output",
]

#: The bare key the loop writes each subject to, read by every writer built
#: with ``subject_key=STATUS_SUBJECT_KEY``.  The loop puts it back when its
#: tick ends, so no subject outlives the step that wrote it.
STATUS_SUBJECT_KEY = "status_subject"

#: The output port a deciding node publishes its subjects through.
STATUS_SUBJECTS_PORT = "status_subjects"


def status_subjects_output() -> dict[str, PortInformation]:
    """The output-port declaration of a node that publishes subjects."""
    return {
        STATUS_SUBJECTS_PORT: PortInformation(data_type=list, required=False)
    }


def for_each_status_subject(
    decide: py_trees.behaviour.Behaviour,
    writes: py_trees.behaviour.Behaviour,
    *,
    work_list_key: str,
    name: str,
) -> py_trees.composites.Sequence:
    """*decide*, then *writes* once for each subject it published.

    Structure::

        <name> (Sequence)
        ├── <decide>              # publishes [] or the subjects on work_list_key
        └── <name>.EachSubject (WorkListLoop, item STATUS_SUBJECT_KEY)
            └── <writes>

    *decide* fails the step on a fault; it publishes ``[]`` when nothing is
    to be written, so the loop succeeds without ticking *writes*.

    Args:
        decide: The node that publishes the work list on *work_list_key*,
            through its :data:`STATUS_SUBJECTS_PORT` output.
        writes: The writer subtree; each writer reads the subject from
            :data:`STATUS_SUBJECT_KEY`.
        work_list_key: The bare key *decide* publishes to.
        name: The step's name.
    """
    return py_trees.composites.Sequence(
        name=name,
        memory=False,
        children=[
            decide,
            WorkListLoop(
                writes,
                work_list_key=work_list_key,
                item_key=STATUS_SUBJECT_KEY,
                name=f"{name}.EachSubject",
            ),
        ],
    )
