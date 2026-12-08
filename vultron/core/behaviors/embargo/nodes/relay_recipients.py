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

"""Who the CASE_MANAGER relays an embargo proposal to, and its proposer.

``CollectEmbargoInviteRecipientsNode`` is the read-only routing guard the
relay tree places before the EM write (BT-19-001); ``relay.py`` re-exports
it.  ``LatchesProposer`` holds the proposer both it and the relay node
latch when they tick.
"""

from py_trees.common import Status

from vultron.core.behaviors.embargo.nodes.proposer_port import (
    EMBARGO_PROPOSER_INPUT,
    EMBARGO_PROPOSER_REMAPPING,
    read_embargo_proposer,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
    reject_blank_id,
    require_latched,
)
from vultron.core.participants.recipients import invitation_recipients

RECIPIENTS_KEY = "embargo_invite_recipients"


class LatchesProposer:
    """The embargo proposer a relay node latches when it ticks.

    ``None`` until then, never a blank placeholder (BT-HELPER-01).
    """

    name: str
    _latched_proposer_id: str | None = None

    @property
    def _proposer_id(self) -> str:
        """The proposer whose terms the relayed Invites carry.

        Raises:
            VultronWiringError: Read before the node latched it.
        """
        return require_latched(
            self.name, self._latched_proposer_id, "the proposer"
        )

    @_proposer_id.setter
    def _proposer_id(self, value: str | None) -> None:
        self._latched_proposer_id = reject_blank_id(
            self.name, value, "the proposer"
        )


class CollectEmbargoInviteRecipientsNode(
    LatchesProposer, DataLayerActionWithPorts
):
    """Resolve who the CASE_MANAGER relays a proposal to, before anything moves.

    Every participant except the proposer (EP-09-002) and the executing actor
    itself: proposing terms is consenting to them (ADR-0093), and a container
    never addresses mail to an actor it hosts (ADR-0109).  Fails when the
    trigger-activity factory is not injected, so the EM state is not moved
    for a proposal that could not be relayed (BT-19-001, BT-19-003).  Always
    writes the recipients key, so a downstream reader never sees a stale
    value (BT-17-003).
    """

    def __init__(self, case_id: str, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._case_id = case_id
        # Read in ``update`` from the port an earlier node published.
        self._latched_proposer_id: str | None = None

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **EMBARGO_PROPOSER_INPUT,
    }
    OUTPUT_PORTS: dict[str, PortInformation] = {
        RECIPIENTS_KEY: PortInformation(data_type=list, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            RECIPIENTS_KEY: f"/{RECIPIENTS_KEY}",
            **EMBARGO_PROPOSER_REMAPPING,
        }

    def update(self) -> Status:
        self._set_output(RECIPIENTS_KEY, [])
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        # The proposer an earlier node of the run published (CM-24-002).
        self._proposer_id = read_embargo_proposer(self)
        assert self.datalayer is not None
        assert self.actor_id is not None
        if (f := self._require_factory()) is not None:
            self.logger.error("%s: %s", self.name, self.feedback_message)
            return f

        case, failure = self._require_case(self._case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)

        # An Invite asks for consent, so an inert participant — the one that
        # has not consented — is exactly who it must reach; a participant at
        # RM.CLOSED gets none (CM-10-007, EP-09-002).
        recipients = invitation_recipients(
            case,
            self.datalayer,
            excluding={self.actor_id, self._proposer_id},
        )
        self._set_output(RECIPIENTS_KEY, recipients)
        self.feedback_message = (
            f"{len(recipients)} participant(s) to invite on case"
            f" '{self._case_id}' (proposer '{self._proposer_id}' excluded)"
        )
        self.logger.debug("%s: %s", self.name, self.feedback_message)
        return Status.SUCCESS


__all__ = [
    "RECIPIENTS_KEY",
    "LatchesProposer",
    "CollectEmbargoInviteRecipientsNode",
]
