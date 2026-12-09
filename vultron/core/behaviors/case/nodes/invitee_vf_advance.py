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

"""The deciding and publishing leaves of the invitee VF advance (CM-11-009).

:class:`~vultron.core.behaviors.case.nodes.invite_inert_participant
.AdvanceInviteeVFToVendorAwareNode` composes them around the sole status
writer (BTND-10-001, BT-25-001): :class:`_DecideInviteeVFAdvanceNode`
publishes the invitee as the writer's subject when it needs ``Vf``, and
:class:`_PublishInviteeVFStatusNode` publishes the id the writer reported.
Split from ``invite_inert_participant.py`` (BTND-07-004).
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, INVITEE_ID
from vultron.core.behaviors.case.nodes.participant.status_subjects import (
    STATUS_SUBJECTS_PORT,
    status_subjects_output,
)
from vultron.core.behaviors.case.stub_invite_lifetime import (
    invitee_record_in_case,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.node_logger import fail_with_fault
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.states.cs import CS_vf
from vultron.enums.roles import CVDRole

#: Where the VF advance's deciding node publishes its subjects.
INVITEE_VF_STATUS_SUBJECTS_KEY = "invitee_vf_status_subjects"


class _InviteeKeysReader(DataLayerActionWithPorts):
    """Reads the case and the invitee from the keys its composite seeds."""

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, INVITEE_ID),
    }
    OUTPUT_PORTS: dict[str, PortInformation] = {
        "invitee_vf_status_id": PortInformation(data_type=str, required=False),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **act_key_remappings(CASE_ID, INVITEE_ID),
            "invitee_vf_status_id": "/invitee_vf_status_id",
        }

    def initialise(self) -> None:
        super().initialise()
        self._case_id: str = act_value(self, CASE_ID, str)
        self._invitee_id: str = act_value(self, INVITEE_ID, str)

    def _invitee_record(self) -> CaseParticipant | None:
        """The invitee's record, found through the case's index (CM-19-003)."""
        assert self.datalayer is not None
        return invitee_record_in_case(
            self.datalayer, self._case_id, self._invitee_id
        )


class _DecideInviteeVFAdvanceNode(_InviteeKeysReader):
    """Publish the invitee as the VF writer's subject when it needs ``Vf``.

    Publishes ``[]`` — nothing to write — when the record is missing, the
    invitee holds no VENDOR role, or it is already vendor-aware (a repeated
    Accept): a second ``Vf`` status would be a second state change to ledger.
    """

    OUTPUT_PORTS: dict[str, PortInformation] = {
        **_InviteeKeysReader.OUTPUT_PORTS,
        **status_subjects_output(),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            STATUS_SUBJECTS_PORT: f"/{INVITEE_VF_STATUS_SUBJECTS_KEY}",
        }

    def _skip(self) -> Status:
        self._set_output(STATUS_SUBJECTS_PORT, [])
        return Status.SUCCESS

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        # Always written, so a value left by an earlier execution is not read
        # as this Accept's (the blackboard is process-global).
        self._set_output("invitee_vf_status_id", "")

        participant = self._invitee_record()
        if participant is None:
            self.logger.warning(
                "%s: invitee '%s' has no participant record in case '%s'"
                " — skipping VF advance",
                self.name,
                self._invitee_id,
                self._case_id,
            )
            return self._skip()

        if CVDRole.VENDOR not in participant.case_roles:
            self.logger.debug(
                "%s: invitee '%s' is not a VENDOR — VF advance is a no-op",
                self.name,
                self._invitee_id,
            )
            return self._skip()

        latest = (
            participant.participant_statuses[-1]
            if participant.participant_statuses
            else None
        )
        if (
            latest is not None
            and latest.vf is not None
            and latest.vf.state is not CS_vf.vf
        ):
            self.logger.debug(
                "%s: invitee '%s' is already vendor-aware — VF advance is a"
                " no-op",
                self.name,
                self._invitee_id,
            )
            return self._skip()

        self._set_output(STATUS_SUBJECTS_PORT, [self._invitee_id])
        return Status.SUCCESS


class _PublishInviteeVFStatusNode(_InviteeKeysReader):
    """Publish the id of the ``Vf`` status the writer before it wrote.

    *written* is the writer's ``written_ids`` list.  A write the node cannot
    name is a state change no ledger entry would record (CLP-07-013): it
    fails, never publishes ``""`` over a status that was written.
    """

    def __init__(self, written: list[str], name: str) -> None:
        super().__init__(name=name)
        self._written = written

    def update(self) -> Status:
        if not self._written:
            return fail_with_fault(
                self,
                f"the VF writer for invitee '{self._invitee_id}' reported no"
                " status id",
            )
        # The new status is a state change; CommitInviteeAcceptEntriesNode
        # ledgers it after the announce and the backfill (ADR-0114, #2898).
        self._set_output("invitee_vf_status_id", self._written[-1])
        self.logger.info(
            "%s: advanced VF to Vf for VENDOR invitee '%s' (CM-11-009)",
            self.name,
            self._invitee_id,
        )
        return Status.SUCCESS
