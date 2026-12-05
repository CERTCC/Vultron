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

"""The node of the submit-report trigger's tree that stores what it authors.

A Reporter's submit-report trigger builds its report, and the embargo terms
it proposes, from the request before the tree runs, and seeds them on the
tree.  :class:`StoreSubmittedReportNode` stores them with the
``VultronReportCaseLink`` that names the recipient, after the tree's lookups,
so a request they refuse stores nothing (BT-15-001, BT-25-009).
"""

from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import (
    EMBARGO,
    REPORT_RECIPIENT_ID,
    SUBMITTED_REPORT,
)
from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_case_link import VultronReportCaseLink

_KEYS = (SUBMITTED_REPORT, REPORT_RECIPIENT_ID, EMBARGO)


class StoreSubmittedReportNode(DataLayerActionWithPorts):
    """Store the submitted report, its case link and its proposed embargo.

    Reads the report on ``/submitted_report`` and the recipient on
    ``/report_recipient_id``, and the Reporter's proposed terms on
    ``/embargo`` when the request proposes any: an ``EmbargoEvent`` whose
    ``context`` is the report, since no case exists yet (EP-04-009).  The
    three land together, inside the act's transaction.  The report's id is
    minted for the act, so a report or link already held is a fault.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(*_KEYS),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or type(self).__name__)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(*_KEYS)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        report = act_value(self, SUBMITTED_REPORT, VulnerabilityReport)
        recipient_id = act_value(self, REPORT_RECIPIENT_ID, str)
        proposal = optional_act_value(self, EMBARGO, EmbargoEvent)
        # The report's id is minted for this act, so neither it nor its link
        # can be held already: a clash is a fault, and fails the run.
        self.datalayer.create(report)
        self.datalayer.create(
            VultronReportCaseLink(
                report_id=report.id_, case_creator_id=recipient_id
            )
        )
        if proposal is not None:
            self.datalayer.create(proposal)
        # DEBUG: the act's transaction may still roll these back; the trigger
        # logs the submission once the act has committed.
        self.logger.debug(
            "wrote report '%s', its link to '%s' and proposal %s in the act's"
            " transaction",
            report.id_,
            recipient_id,
            f"'{proposal.id_}'" if proposal is not None else "none",
        )
        return Status.SUCCESS


__all__ = ["StoreSubmittedReportNode"]
