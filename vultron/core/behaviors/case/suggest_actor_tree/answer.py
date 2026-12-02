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

"""Received-side BT for the CASE_MANAGER's answer on a recommender's inbox.

The recommender's receipt of ``Accept`` or ``Reject`` of its own
``Offer(Actor)[target=VulnerabilityCase]`` (CM-16-006, CM-16-007, CM-16-009).
"""

from vultron.core.behaviors.case.case_manager_answer_tree import (
    create_case_manager_answer_received_tree,
)

#: The recommender's receipt of the CASE_MANAGER's answer is intake alone,
#: the shape every answer only the CASE_MANAGER sends takes at a participant;
#: the factory moved to
#: :mod:`~vultron.core.behaviors.case.case_manager_answer_tree` and keeps this
#: name for its callers.
create_recommendation_answer_received_tree = (
    create_case_manager_answer_received_tree
)

__all__ = ["create_recommendation_answer_received_tree"]
