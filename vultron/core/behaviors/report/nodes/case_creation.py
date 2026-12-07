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

"""Case creation nodes for the report behavior tree."""

from py_trees.common import Status

from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models._helpers import authored_times
from vultron.core.models.case import VulnerabilityCase
from vultron.core.predicates.addressing import (
    normalise_actor_id,
)
from vultron.errors import (
    VultronAlreadyExistsError,
    VultronRefusalError,
)


class CreateCaseNode(DataLayerActionWithPorts, StateWriteCapable):
    """
    Create VulnerabilityCase from validated report.

    Creates a new VulnerabilityCase containing the validated report and persists
    it to the DataLayer. Stores the case ID in the blackboard for subsequent nodes.

    This node implements case creation from the validate_report handler.

    Note: Named CreateCaseNode (not CreateCaseActivity) to avoid conflict with
    as_CreateCase activity class.
    """

    def __init__(self, report_id: str, name: str | None = None) -> None:
        """
        Initialize CreateCaseNode.

        Args:
            report_id: ID of VulnerabilityReport to include in case
            name: Optional custom node name (defaults to class name)
        """
        super().__init__(name=name or self.__class__.__name__)
        self.report_id = report_id

    OUTPUT_PORTS: dict[str, PortInformation] = {
        "case_id": PortInformation(data_type=str, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"case_id": "/case_id"}

    def update(self) -> Status:
        """
        Create VulnerabilityCase and persist to DataLayer.

        Returns:
            SUCCESS if case created, FAILURE on a domain error (a store fault raises)
        """
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        try:
            report_obj = self.datalayer.read(
                self.report_id, raise_on_missing=True
            )
            if report_obj is None:
                self.logger.error(
                    "%s: Report %s not found", self.name, self.report_id
                )
                return Status.FAILURE

            report_id_ref = report_obj.id_
            case = VulnerabilityCase(
                name=f"Case for Report {self.report_id}",
                vulnerability_reports=[report_id_ref],
                attributed_to=normalise_actor_id(self.actor_id),
                **authored_times(self._require_act_instant()),
            )

            try:
                self.datalayer.create(case)
                self.logger.info(
                    "%s: Created VulnerabilityCase %s: %s",
                    self.name,
                    case.id_,
                    case.name,
                )
            except VultronAlreadyExistsError as e:
                self.logger.warning(
                    "%s: VulnerabilityCase %s already exists: %s",
                    self.name,
                    case.id_,
                    e,
                )

            self._set_output("case_id", case.id_)
            return Status.SUCCESS

        except VultronRefusalError as e:
            self.logger.error("%s: Error creating case: %s", self.name, e)  # noqa: TRY400  # ruff-baseline #3353
            return Status.FAILURE
