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

"""The base of the nodes that read an invitee's record in a case.

The stub Invite's Reject and Accept steps read the case and the invitee from
their act keys and find the invitee's record through the case's
``actor_participant_index`` (CM-19-003).  The record's id is opaque
(MV-05-002), so no node builds it from the invitee's id.
"""

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, INVITEE_ID
from vultron.core.behaviors.case.stub_invite_lifetime import invitee_record
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.models.case_participant import CaseParticipant


class InviteeRecordReader(DataLayerActionWithPorts):
    """Reads the case and the invitee from their keys, and the invitee's record."""

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, INVITEE_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, INVITEE_ID)

    def initialise(self) -> None:
        super().initialise()
        self._case_id: str = act_value(self, CASE_ID, str)
        self._invitee_id: str = act_value(self, INVITEE_ID, str)

    def _invitee_record(self) -> CaseParticipant | None:
        """The invitee's record in the case, or ``None``.

        Found through the case's index (CM-19-003).  ``None`` too when the
        store holds no such case, which the CASE_MANAGER coordinating the case
        reports as an anomaly (``require_case``, ADR-0087).
        """
        case, failure = self._require_case(self._case_id)
        if failure is not None:
            return None
        assert self.datalayer is not None
        return invitee_record(self.datalayer, case, self._invitee_id)


__all__ = ["InviteeRecordReader"]
