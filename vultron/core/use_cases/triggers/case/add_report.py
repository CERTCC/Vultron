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

from typing import cast

import py_trees.behaviour

from vultron.core.behaviors.trigger_lookups import RequireStoredReportNode
from vultron.core.use_cases.triggers.case.add_object import (
    SvcAddObjectToCaseUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AddReportToCaseTriggerRequest,
)


class SvcAddReportToCaseUseCase(SvcAddObjectToCaseUseCase):
    """Link a VulnerabilityReport to an existing case.

    Its tree checks that the referenced object is a stored
    ``VulnerabilityReport`` (``RequireStoredReportNode``), then runs the
    :class:`SvcAddObjectToCaseUseCase` tree (TRIG-10-002), which sends
    ``Add(VulnerabilityReport)[target=VulnerabilityCase]`` to the
    CASE_MANAGER alone (PCR-08-005) and records the pending assertion.
    """

    def _prepare(self) -> None:
        request = cast(AddReportToCaseTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._case_id = request.case_id
        self._object_id = request.report_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [
            *self._case_trigger_lookups(),
            RequireStoredReportNode(self._result_out),
        ]
