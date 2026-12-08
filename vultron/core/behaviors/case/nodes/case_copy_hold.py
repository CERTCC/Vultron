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
"""BT nodes that adopt a case copy at the chain's tail or hold one ahead of it.

The case is the projection of its ledger, so a replica adopts a copy only
with its chain at the copy's position (SYNC-16-005).
:class:`CaseCopyAtChainTailNode` tells a copy at the chain's tail, adopted now
by :class:`~vultron.core.behaviors.case.nodes.announce.SeedAnnouncedCaseNode`,
from one ahead of it, which :class:`HoldCaseCopyNode` holds until the chain
reaches it (SYNC-16-007).  Both read the copy from the received ``Announce``
at ``/activity``.
"""

from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.case.nodes.announce import (
    hold_carried_embargo,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
)
from vultron.core.behaviors.received_request import (
    require_received_activity_id,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.ledger_position import (
    EMPTY_LEDGER_LOG_INDEX,
    LedgerPosition,
)
from vultron.core.services.case_copy import (
    CaseCopyJudgement,
    judge_case_copy,
)
from vultron.core.services.held_case_copies import hold_case_copy
from vultron.errors import VultronValidationError, VultronWiringError


class _ReadsAnnouncedCopy:
    """Mixin: read the case copy from the received ``Announce`` at ``/activity``."""

    activity: object | None
    name: str

    def _announced_copy(self) -> VulnerabilityCase:
        """The case copy the received ``Announce`` carries.

        The tree is built only for an Announce whose object is a
        ``VulnerabilityCase`` with an id (``announced_case_id``), so anything
        else here is a wiring fault.

        Raises:
            VultronWiringError: ``/activity`` carries no case copy.
        """
        copy = getattr(
            getattr(self.activity, "activity", None), "object_", None
        )
        if not isinstance(copy, VulnerabilityCase):
            raise VultronWiringError(
                f"{self.name}: /activity carries no announced case copy"
            )
        return copy


#: The received ``Announce``, which carries the copy, read from ``/activity``.
_ANNOUNCE_PORT: dict[str, PortInformation] = {
    "activity": PortInformation(data_type=object, required=True),
}


def _chain_tail_position(
    judgement: CaseCopyJudgement, announced: VulnerabilityCase
) -> LedgerPosition:
    """The position of the chain's tail, the empty chain's as the copy names it."""
    tail = judgement.chain_tail
    if tail is None:
        return LedgerPosition(
            log_index=EMPTY_LEDGER_LOG_INDEX, entry_hash=announced.genesis_hash
        )
    return LedgerPosition(log_index=tail.log_index, entry_hash=tail.entry_hash)


class CaseCopyAtChainTailNode(
    _ReadsAnnouncedCopy, DataLayerConditionWithPorts
):
    """Gate: the copy is at this replica's chain tail, so it is adopted now.

    The case is the projection of its ledger, so a replica adopts a copy only
    with its chain at the copy's position, the index and hash of the last
    entry it stores, or the empty chain's position for a copy at index -1
    (SYNC-16-005).  ``SUCCESS`` then; ``FAILURE`` for a copy ahead of the
    chain, which is held until the chain reaches it (SYNC-16-007).  The guard
    before this node has judged the copy current, so it is never behind.  The
    copy is the object of the received ``Announce`` at ``/activity``.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **_ANNOUNCE_PORT,
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"activity": "/activity"}

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.activity: object | None = None

    def initialise(self) -> None:
        super().initialise()
        self.activity = self.get_input("activity")

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        announced = self._announced_copy()
        position = announced.ledger_position
        judgement = judge_case_copy(announced.id_, position, self.datalayer)
        if _chain_tail_position(judgement, announced) == position:
            return Status.SUCCESS
        return Status.FAILURE


class HoldCaseCopyNode(
    _ReadsAnnouncedCopy, DataLayerActionWithPorts, StateWriteCapable
):
    """Hold a copy ahead of the chain until the chain reaches it (SYNC-16-007).

    The case is the projection of its ledger, so a copy ahead of the chain is
    not adopted: its case would reflect entries the chain does not store
    (SYNC-16-005).  The node holds the ``Announce(VulnerabilityCase)`` that
    carried it, as it was received
    (:func:`~vultron.core.services.held_case_copies.hold_case_copy`).  The
    entries the copy reflects are stored without their effects as they
    arrive (SYNC-16-023), and once the chain reaches the copy's position that
    ``Announce`` is replayed and adopts it.  A copy already held for the case
    is dropped: the guard before this node judged this one newer.

    The ``EmbargoEvent`` the copy names is held first, as at adoption, so a
    copy naming one this store cannot read is refused when it arrives, with
    ``FAILURE`` and nothing held (EMB-18-003).  That store is a case-state
    write, so the node carries the marker.  The copy and its ``Announce`` are
    read from ``/activity``.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **_ANNOUNCE_PORT,
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"activity": "/activity"}

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.activity: object | None = None

    def initialise(self) -> None:
        super().initialise()
        self.activity = self.get_input("activity")

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        announced = self._announced_copy()
        activity_id = require_received_activity_id(
            self.activity, self.name, f"the Announce of case '{announced.id_}'"
        )
        try:
            hold_carried_embargo(announced, self.datalayer)
        except VultronValidationError as exc:
            self.feedback_message = str(exc)
            self.logger.warning("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE
        hold_case_copy(
            self.datalayer,
            announced,
            activity_id,
            actor_id=self.actor_id,
        )
        return Status.SUCCESS


__all__ = ["CaseCopyAtChainTailNode", "HoldCaseCopyNode"]
