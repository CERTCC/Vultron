#!/usr/bin/env python
#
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
"""The add-log-entry tree's nodes for a case copy held for the chain (SYNC-16-007).

A replica holds a copy ahead of its chain until the chain reaches it, so its
case never reflects an entry the chain does not store (SYNC-16-005).  While
the copy waits, the tree stores the entries it reflects without their effects
(``EntryReflectedByCaseCopyNode``, SYNC-16-023).  These nodes do the rest:

- :class:`ReplayHeldCaseCopyNode` replays the held ``Announce`` once the
  chain's tail is the copy's position, so the copy is adopted;
- :class:`EntryNotAheadOfHeldCaseCopyNode` and
  :class:`HoldEntryAheadOfHeldCaseCopyNode` hold an entry past that position
  until the adoption has run.
"""

from __future__ import annotations

from typing import cast

from py_trees.common import Status

from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.log_entry import require_log_entry
from vultron.core.behaviors.sync.nodes._helpers import hold_received_announce
from vultron.core.behaviors.sync.nodes.chain import (
    require_case_id_from_activity,
)
from vultron.core.behaviors.sync.nodes.replay_held import INBOX_REPLAY_KEY
from vultron.core.ports.inbox_replay import InboxReplayPort
from vultron.core.services.held_case_copies import (
    chain_reached_held_copy,
    entry_ahead_of_held_copy,
    held_case_copy,
)
from vultron.core.sync_helpers import reconstruct_tail_hash
from vultron.errors import VultronValidationError, VultronWiringError


class EntryNotAheadOfHeldCaseCopyNode(DataLayerConditionWithPorts):
    """Gate: this entry is not past the copy held for its case.

    ``FAILURE`` for an entry past the position of the copy this replica holds
    until its chain reaches it
    (:func:`~vultron.core.services.held_case_copies.entry_ahead_of_held_copy`):
    the chain has reached the copy, whose replay is queued but has not run,
    so the case does not yet reflect the entries before this one
    (SYNC-16-005).  ``SUCCESS`` for any other entry.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"activity": "/activity"}

    def initialise(self) -> None:
        super().initialise()
        self.activity = self.get_input("activity")

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        entry = require_log_entry(self.activity, self.name)
        if entry_ahead_of_held_copy(entry, self.datalayer):
            return Status.FAILURE
        return Status.SUCCESS


class HoldEntryAheadOfHeldCaseCopyNode(DataLayerActionWithPorts):
    """Hold the ``Add`` of an entry past the copy held for its case.

    Runs only for an entry the add-log-entry tree found past that copy's
    position (``EntryNotAheadOfHeldCaseCopyNode``): the chain has reached the
    copy, whose replay is queued and will adopt it as the case.  The entry
    extends the chain, but the case does not yet reflect the entries before
    it, so it is not applied now (SYNC-16-005).  The ``Add`` is held as it
    arrived, keyed on its entry's ``prev_log_hash``, the copy's position, so
    the adoption's drain replays it (SYNC-14-009).  No ``Reject`` is sent:
    nothing is missing.

    Returns SUCCESS when the ``Add`` is held, FAILURE when the size bound
    dropped it (SYNC-14-013).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"activity": "/activity"}

    def initialise(self) -> None:
        super().initialise()
        self.activity = self.get_input("activity")

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        entry = require_log_entry(self.activity, self.name)
        if not hold_received_announce(
            self.name, self.datalayer, self.activity, self.actor_id
        ):
            return Status.FAILURE
        self.logger.info(
            "%s: holding the Add '%s' of entry '%s' (index=%d) for actor '%s'"
            " until the case copy its chain has reached is adopted"
            " (SYNC-16-005)",
            self.name,
            getattr(self.activity, "activity_id", None),
            entry.id_,
            entry.log_index,
            self.actor_id,
        )
        return Status.SUCCESS


class ReplayHeldCaseCopyNode(DataLayerActionWithPorts):
    """Replay the held copy whose position the chain tail has reached.

    Runs after the add-log-entry tree stored an entry (or found it stored).
    A copy ahead of the chain waits, its ``Announce(VulnerabilityCase)`` held
    as it was received (SYNC-16-007).  Once the chain's tail is the copy's
    position, its index and hash, the node asks the
    :class:`~vultron.core.ports.inbox_replay.InboxReplayPort` to replay that
    ``Announce`` through this actor's inbox as a delivery of its own
    (SYNC-14-009): its tree adopts the copy, with the chain at its position,
    so the case never reflects an entry the chain does not store
    (SYNC-16-005).  The held row stays until that adoption drops it, so an
    entry past the copy that arrives before the replay runs is held too
    (``HoldEntryAheadOfHeldCaseCopyNode``).  An id already queued is not
    queued twice.

    Outcomes:

    - No copy waits for the case, or the chain is not at its position:
      ``SUCCESS``, nothing to do.
    - A copy at the chain's tail and no port: raises ``VultronWiringError``.
    - Otherwise: queues the replay, ``SUCCESS``.

    The case is the one of the ``CaseLedgerEntry`` carried by ``/activity``.

    Args:
        name: Node name.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=True),
        INBOX_REPLAY_KEY: PortInformation(data_type=object, required=False),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            "activity": "/activity",
            INBOX_REPLAY_KEY: f"/{INBOX_REPLAY_KEY}",
        }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.activity: object | None = None
        self._replay: InboxReplayPort | None = None

    def initialise(self) -> None:
        super().initialise()
        self.activity = self.get_input("activity")
        self._replay = cast(
            "InboxReplayPort | None", self._try_get_input(INBOX_REPLAY_KEY)
        )

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case_id = require_case_id_from_activity(self.activity, self.name)
        # No copy waits on most entries: one keyed read, before the chain's
        # entries are listed for its tail.
        if held_case_copy(self.datalayer, case_id) is None:
            return Status.SUCCESS
        try:
            tail_hash, tail_index = reconstruct_tail_hash(
                case_id, self.datalayer
            )
        except VultronValidationError:
            return Status.SUCCESS
        held = chain_reached_held_copy(
            self.datalayer, case_id, tail_index, tail_hash
        )
        if held is None:
            return Status.SUCCESS
        if self._replay is None:
            raise VultronWiringError(
                f"{self.name}: {INBOX_REPLAY_KEY} must be injected to replay"
                f" the held Announce '{held.activity_id}' of case"
                f" '{case_id}' (SYNC-16-007)"
            )
        self._replay.replay_held(held.activity_id)
        self.logger.info(
            "%s: the chain of case '%s' reached the held copy at"
            " log_index=%d; replaying its Announce '%s' through actor '%s'"
            " inbox (SYNC-16-007)",
            self.name,
            case_id,
            held.log_index,
            held.activity_id,
            self.actor_id,
        )
        return Status.SUCCESS


__all__ = [
    "EntryNotAheadOfHeldCaseCopyNode",
    "HoldEntryAheadOfHeldCaseCopyNode",
    "ReplayHeldCaseCopyNode",
]
