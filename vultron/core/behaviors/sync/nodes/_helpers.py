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

"""Shared helpers for SYNC log-replication effect nodes.

Provides the ``_extract_id_from_field`` utility, the
``hold_received_announce`` step every holding node shares, and the
``_LedgerEffectNode`` base class used by all per-semantic-type effect nodes.
"""

from __future__ import annotations

import logging

from py_trees.common import Status
from py_trees.ports import NoDataAvailable, PortInformation

from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.behaviors.log_entry import require_log_entry
from vultron.core.behaviors.received_request import (
    require_received_activity_id,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.held_ledger_announces import hold_ledger_announce

logger = logging.getLogger(__name__)


def hold_received_announce(
    node_name: str,
    dl: CasePersistence,
    activity: object,
    actor_id: str | None = None,
) -> bool:
    """Hold the received ``Add`` that carried *activity*'s ledger entry.

    Holds the ``Add`` as it was received, never its entry alone
    (:func:`~vultron.core.services.held_ledger_announces.hold_ledger_announce`,
    SYNC-14-001).  Returns whether it is now held.

    Raises:
        VultronWiringError: When the event names no activity to hold.
    """
    entry = require_log_entry(activity, node_name)
    activity_id = require_received_activity_id(
        activity,
        node_name,
        f"the event carrying ledger entry '{entry.id_}'",
    )
    return hold_ledger_announce(dl, entry, activity_id, actor_id=actor_id)


class HoldReceivedAddNode(DataLayerActionWithPorts):
    """Base: hold the received ``Add`` of an entry that cannot apply yet.

    Holds the ``Add`` at ``/activity`` as it arrived
    (:func:`hold_received_announce`), so a later drain replays it.  Returns
    ``SUCCESS`` when it is held and ``FAILURE`` when the size bound dropped
    it (SYNC-14-013).  A subclass says why in :meth:`_held_reason`, the
    tail of its INFO line.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=True),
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

    def _held_reason(self, entry: CaseLedgerEntry) -> str:
        """Why *entry*'s ``Add`` is held, for the log line."""
        raise NotImplementedError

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
            "%s: holding the Add '%s' of entry '%s' (index=%d) of case '%s'"
            " for actor '%s': %s",
            self.name,
            getattr(self.activity, "activity_id", None),
            entry.id_,
            entry.log_index,
            entry.context,
            self.actor_id,
            self._held_reason(entry),
        )
        return Status.SUCCESS


def _extract_id_from_field(value: object) -> str | None:
    """Return the string ID from an AS2 object field.

    Handles None, bare string, inline dict (``{"id": ...}`` or ``{"id_": ...}``
    form), and object instances with ``id_`` or ``id`` attributes.
    """
    if value is None:
        return None
    if isinstance(value, str):
        return value or None
    if isinstance(value, dict):
        return value.get("id") or value.get("id_") or None
    return getattr(value, "id_", None) or getattr(value, "id", None) or None


class _LedgerEffectNode(DataLayerActionWithPorts, StateWriteCapable):
    """Base class for Add(CaseLedgerEntry) received-side effect nodes.

    Declares an ``activity`` input port and exposes ``_get_entry()`` to
    retrieve the log entry without repeating the import in every subclass.

    Subclasses override only ``update()`` with their specific side-effect logic.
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
        try:
            self.activity = self.get_input("activity")
        except NoDataAvailable, NotImplementedError:
            self.activity = None

    def _get_entry(self) -> CaseLedgerEntry:
        """Return the CaseLedgerEntry from the blackboard activity."""
        return require_log_entry(self.activity, self.name)

    def update(self) -> Status:  # pragma: no cover
        raise NotImplementedError
