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

"""Whose terms an embargo proposal carries, published for the adjudication.

The CASE_MANAGER adjudicating a proposal records the *proposer's* consent to
its terms (ADR-0093), leaves the proposer out of the relay (EP-09-002) and
skips its own row when it is the proposer (EP-09-024).  The nodes that do
so, shared by the received and the trigger proposal trees, read the
proposer from the ``embargo_proposer_id`` port.  :class:`PublishEmbargoProposerNode`
writes it, in the tree, so no handler reads the store to find it (CM-24-002,
ADR-0195).
"""

import logging
from typing import cast

from py_trees.common import Status
from py_trees.ports import BehaviourWithPorts, PortInformation

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import (
    ATTRIBUTED_TO,
    CASE_ID,
    INVITE_ID,
    SENDER_ID,
)
from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.participants.role_predicate import has_role
from vultron.core.ports.case_persistence import CasePersistence
from vultron.enums.roles import CVDRole

logger = logging.getLogger(__name__)

#: The port the proposer is published on and read from.
EMBARGO_PROPOSER_KEY = "embargo_proposer_id"

#: The input port a node reading the proposer declares.
EMBARGO_PROPOSER_INPUT: dict[str, PortInformation] = {
    EMBARGO_PROPOSER_KEY: PortInformation(data_type=str, required=True),
}

#: The remapping a node reading or writing the proposer declares.
EMBARGO_PROPOSER_REMAPPING: dict[str, str] = {
    EMBARGO_PROPOSER_KEY: f"/{EMBARGO_PROPOSER_KEY}",
}


def read_embargo_proposer(node: BehaviourWithPorts) -> str:
    """The proposer an earlier node of the run published.

    Raises:
        NoDataAvailable: Nothing published it: the tree was composed
            without :class:`PublishEmbargoProposerNode`, a wiring fault.
    """
    return cast(str, node.get_input(EMBARGO_PROPOSER_KEY))


def attributed_proposer_id(
    datalayer: CasePersistence,
    *,
    sender_id: str,
    attributed_to: str | None,
    case_id: str,
    activity_id: str,
) -> str:
    """The actor whose terms a proposal carries.

    The proposal's ``actor`` (*sender_id*), or its ``attributedTo`` when the
    proposal was itself relayed, since a relayed Invite is sent as the
    CASE_MANAGER with the proposer attributed (CM-24-001, CM-24-002).

    Only a relay may attribute: *attributed_to* is honoured when the sender
    is the case's CASE_MANAGER, as
    :func:`~vultron.core.participants.role_predicate.has_role` answers it
    (ARCH-24-008), and ignored otherwise — including for a second
    participant the roster also records with the role — so a participant
    cannot have a third party's consent recorded, or that party left out of
    the Invites, by naming it on its own proposal (PCR-08-010).

    *activity_id* names the proposal in the warnings.
    """
    if not attributed_to:
        return sender_id
    # The one source of "is the sender the case's authority" (ARCH-24-008):
    # ``False`` when this store holds no such case, so the sender is then
    # the proposer.  The roster and the sender id are both canonical
    # (OID-01-006, OID-01-007, #5919).  The warning names both causes, since
    # the answer does not tell them apart.
    if has_role(sender_id, case_id, CVDRole.CASE_MANAGER, datalayer):
        return attributed_to
    logger.warning(
        "embargo proposal '%s' from '%s' attributes its proposal to '%s', but"
        " only the case's CASE_MANAGER relays and this store does not record"
        " the sender as the CASE_MANAGER of case '%s' (or holds no such"
        " case) — treating the sender as the proposer",
        activity_id,
        sender_id,
        attributed_to,
        case_id,
    )
    return sender_id


class PublishEmbargoProposerNode(DataLayerActionWithPorts):
    """Publish whose terms the proposal carries, for the adjudication.

    Always SUCCESS: the proposer is a fact the adjudication reads, not a
    verdict.  It reads, as per-act keys (BTND-01-008):

    - ``/case_id``: the case the proposal is for;
    - ``/sender_id``: the received proposal's ``actor``.  A trigger has no
      sender: built with *executing_actor_proposes*, the node reads no
      ``/sender_id`` and the executing actor proposes its own terms.  A
      received tree never sets it, so a missing sender there is a wiring
      fault rather than the CASE_MANAGER silently standing in as the
      proposer (CM-24-002, PCR-08-010);
    - ``/attributed_to``: the proposal's ``attributedTo``, when it names
      one.  With none, the sender is the proposer;
    - ``/invite_id``: the received proposal, which the warnings name, read
      only for a proposal that attributes its terms.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, SENDER_ID, ATTRIBUTED_TO, INVITE_ID),
    }

    OUTPUT_PORTS: dict[str, PortInformation] = {
        EMBARGO_PROPOSER_KEY: PortInformation(data_type=str, required=True),
    }

    def __init__(
        self,
        name: str | None = None,
        *,
        executing_actor_proposes: bool = False,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._executing_actor_proposes = executing_actor_proposes

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **EMBARGO_PROPOSER_REMAPPING,
            **act_key_remappings(CASE_ID, SENDER_ID, ATTRIBUTED_TO, INVITE_ID),
        }

    def initialise(self) -> None:
        super().initialise()
        self._case_id = act_value(self, CASE_ID, str)
        self._sender_id: str | None = (
            None
            if self._executing_actor_proposes
            else act_value(self, SENDER_ID, str)
        )
        self._attributed_to = optional_act_value(self, ATTRIBUTED_TO, str)
        self._invite_id = (
            act_value(self, INVITE_ID, str) if self._attributed_to else ""
        )

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        # A trigger proposes as the executing actor; a received proposal
        # names its sender on /sender_id.
        sender_id = (
            self.actor_id if self._sender_id is None else self._sender_id
        )
        proposer_id = attributed_proposer_id(
            self.datalayer,
            sender_id=sender_id,
            attributed_to=self._attributed_to,
            case_id=self._case_id,
            activity_id=self._invite_id,
        )
        self._set_output(EMBARGO_PROPOSER_KEY, proposer_id)
        self.feedback_message = f"the proposer is '{proposer_id}'"
        return Status.SUCCESS


__all__ = [
    "EMBARGO_PROPOSER_INPUT",
    "EMBARGO_PROPOSER_KEY",
    "EMBARGO_PROPOSER_REMAPPING",
    "PublishEmbargoProposerNode",
    "attributed_proposer_id",
    "read_embargo_proposer",
]
