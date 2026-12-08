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

"""The received status's adoption: adopt it, or withhold it and keep the act."""

import py_trees


def adopt_or_withhold(
    adoption_gate: py_trees.behaviour.Behaviour,
    adoption: list[py_trees.behaviour.Behaviour],
) -> py_trees.behaviour.Behaviour:
    """Adopt the status when *adoption_gate* passes; else withhold, and succeed.

    A withheld adoption is not a failure of the act: the raw claim is on the
    participant record and its entry is committed (RSH-01-001, RSH-09-008).
    So the act keeps them, and only a failure of *adoption* itself fails the
    act and rolls it back (CLP-07-015).  The shape is the CASE_MANAGER
    gate's: the ``Inverter`` makes a withheld adoption the Selector's
    success, and a failed adoption its failure::

        AdoptOrWithhold (Selector)
        ├── AdoptionWithheld (Inverter(adoption_gate))
        └── AdoptStatus (Sequence[*adoption])
    """
    return py_trees.composites.Selector(
        name="AdoptOrWithhold",
        memory=False,
        children=[
            py_trees.decorators.Inverter(
                name="AdoptionWithheld", child=adoption_gate
            ),
            py_trees.composites.Sequence(
                name="AdoptStatus", memory=False, children=adoption
            ),
        ],
    )


__all__ = ["adopt_or_withhold"]
