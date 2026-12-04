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

"""The demo ``sync-log-entry`` verb's commit (TRIG-10-004).

The entry records the CASE_MANAGER's ``Announce(VulnerabilityCase)``, built
by the factory and committed from its sealed blob like every other
CASE_MANAGER act (VM-08-003, CLP-07-013).  Its ``semantic_type`` is the
registry's label for that payload (ADR-0140); the caller names only its
``log_object_id``.
"""

from collections.abc import Callable
from typing import cast

from py_trees.ports import PortInformation

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import OBJECT_ID
from vultron.core.behaviors.case_manager_commit import (
    _CommitCaseManagerActivityBase,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.events.base import MessageSemantics
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.sync_helpers import recorded_entries_for_case

#: The registry's label for the demo verb's ``Announce(VulnerabilityCase)``.
DEMO_LOG_ENTRY_SEMANTIC_TYPE = (
    MessageSemantics.ANNOUNCE_VULNERABILITY_CASE.value
)


class CommitDemoLogEntryNode(_CommitCaseManagerActivityBase):
    """Commit the CASE_MANAGER's ``Announce(VulnerabilityCase)`` for the demo verb.

    Addressed to nobody: the commit tree's fan-out announces the entry to the
    case's participants (SYNC-02-001, SYNC-02-003).  The entry's
    ``log_object_id`` is the caller's ``/object_id``, not the activity's id.

    The case and the object are read from ``/case_id`` and ``/object_id``
    (BTND-01-008); the trigger seeds both with
    :func:`~vultron.core.behaviors.act_key_scope.with_act_keys`.

    Once its commit lands, the node reads the entry back from the store it
    committed in, the executing CASE_MANAGER's (BT-05-005), into
    :attr:`committed_entry`, so the trigger reports it with no store read of
    its own (BT-25-009).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **_CommitCaseManagerActivityBase.INPUT_PORTS,
        **act_key_ports(OBJECT_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(OBJECT_ID),
        }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(
            semantic_type=DEMO_LOG_ENTRY_SEMANTIC_TYPE,
            notify_participants=False,
            name=name,
        )
        #: The entry this node's commit recorded; ``None`` until it lands.
        self.committed_entry: CaseLedgerEntry | None = None

    def _record(
        self, activity_id: str, send_and_commit: Callable[[], None]
    ) -> None:
        send_and_commit()
        object_id = act_value(self, OBJECT_ID, str)
        self.committed_entry = next(
            (
                entry
                for entry in reversed(
                    recorded_entries_for_case(
                        case_id=self._act_case_id(),
                        dl=cast(CasePersistence, self.datalayer),
                    )
                )
                if entry.log_object_id == object_id
                and entry.semantic_type == DEMO_LOG_ENTRY_SEMANTIC_TYPE
                and entry.payload_snapshot.get("id") == activity_id
            ),
            None,
        )

    def _ledger_object_id(self, activity_id: str) -> str:
        return act_value(self, OBJECT_ID, str)

    def _build(self, to: list[str] | None) -> tuple[str, str]:
        assert self.trigger_activity_factory is not None
        return self.trigger_activity_factory.record_case_announced(
            case_id=self._act_case_id(),
            actor=cast(str, self.actor_id),
            object_id=act_value(self, OBJECT_ID, str),
            at=self._require_act_instant(),
        )


__all__ = ["CommitDemoLogEntryNode", "DEMO_LOG_ENTRY_SEMANTIC_TYPE"]
