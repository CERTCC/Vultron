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
"""Condition nodes for SYNC log-replication workflows.

Note: ``VerifySenderIsCaseActorNode`` and ``VerifySenderIsOwnIdNode`` have
both been consolidated into ``SenderIsCaseManagerNode`` in
``vultron.core.behaviors.sender_entitlement`` (ADR-0115, #4437).
"""

from __future__ import annotations

import logging

from py_trees.common import Status
from py_trees.ports import NoDataAvailable

from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.idempotency import DeclaredRefusalMixin
from vultron.core.behaviors.log_entry import require_log_entry
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.services.case_copy import (
    entry_conflicts_with_case_position,
    entry_skips_case_position,
)
from vultron.core.services.held_case_copies import (
    entry_reflected_by_held_copy,
)
from vultron.core.sync_helpers import is_ledger_fresh_for_case

logger = logging.getLogger(__name__)


class CheckLedgerEntryAlreadyStoredNode(DataLayerConditionWithPorts):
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
        if self.datalayer.read(entry.id_) is None:
            return Status.FAILURE

        self.logger.debug(
            "%s: log entry '%s' already stored", self.name, entry.id_
        )
        return Status.SUCCESS


class EntryReflectedByCaseCopyNode(DataLayerConditionWithPorts):
    """Gate: the case copy this replica holds for the chain already reflects this entry.

    ``SUCCESS`` for an entry at or before the position of the copy held until
    the chain reaches it (SYNC-16-007, SYNC-16-023,
    :func:`~vultron.core.services.held_case_copies.entry_reflected_by_held_copy`):
    its effects are in that copy, adopted once the chain reaches it, so the
    tree stores it without applying them, never refusing it.  The entry still
    extends the chain, which is checked before this runs, so the chain
    catches up to the copy's position.  ``FAILURE`` for any other entry,
    which is applied as usual.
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
        if not entry_reflected_by_held_copy(entry, self.datalayer):
            return Status.FAILURE
        self.logger.info(
            "%s: log entry '%s' (index %d) is already reflected in the case"
            " copy held for case '%s'; storing it without its effects"
            " (SYNC-16-023)",
            self.name,
            entry.id_,
            entry.log_index,
            entry.context,
        )
        return Status.SUCCESS


class CheckEntryAgreesWithCasePositionNode(
    DeclaredRefusalMixin, DataLayerConditionWithPorts
):
    """Refuse an entry at a position this replica names, with another hash.

    ``FAILURE``, logged at ERROR, for an entry at the index the case's
    stored ``ledger_position``, or the copy held for the chain, names whose
    hash differs: the chain and that position disagree, so the entry is
    neither applied nor stored (SYNC-16-025,
    :func:`~vultron.core.services.case_copy.entry_conflicts_with_case_position`).
    It refuses the same way an entry past the next one the case would apply,
    with no case copy waiting for the entries between them: applying it
    would move the position past effects that never ran (SYNC-16-005,
    :func:`~vultron.core.services.case_copy.entry_skips_case_position`).
    ``SUCCESS`` for any other entry.  The failure is a refusal it declares
    (:class:`~vultron.core.behaviors.idempotency.ReportsRefusal`).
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
        if entry_skips_case_position(entry, self.datalayer):
            return self._refuse_skip(entry)
        if not entry_conflicts_with_case_position(entry, self.datalayer):
            return Status.SUCCESS
        self.logger.error(
            "%s: refusing ledger entry '%s' (case '%s', log_index=%d) in"
            " activity '%s' from actor '%s': the case's ledger position, or"
            " the held copy's, names another entry at that index, so the"
            " chains conflict (SYNC-16-025, SYNC-16-026)",
            self.name,
            entry.id_,
            entry.context,
            entry.log_index,
            getattr(self.activity, "activity_id", None),
            getattr(self.activity, "actor_id", None),
        )
        return self._refuse(
            f"ledger entry '{entry.id_}' (log_index={entry.log_index}) is"
            f" not the entry case '{entry.context}', or the copy of it held"
            " for the chain, names at that ledger position; the chains"
            " conflict, so it is not stored (SYNC-16-025)"
        )

    def _refuse_skip(self, entry: CaseLedgerEntry) -> Status:
        """Refuse *entry*: the case lacks the entries before it (SYNC-16-005)."""
        self.logger.error(
            "%s: refusing ledger entry '%s' (case '%s', log_index=%d) in"
            " activity '%s' from actor '%s': the case has not incorporated"
            " the entries before it and no case copy waits for them, so"
            " applying it would skip their effects (SYNC-16-005)",
            self.name,
            entry.id_,
            entry.context,
            entry.log_index,
            getattr(self.activity, "activity_id", None),
            getattr(self.activity, "actor_id", None),
        )
        return self._refuse(
            f"ledger entry '{entry.id_}' (log_index={entry.log_index}) does"
            f" not follow the position case '{entry.context}' has"
            " incorporated, and no case copy waits for the entries between"
            " them, so it is not applied (SYNC-16-005)"
        )


class CheckLedgerFreshnessNode(DataLayerConditionWithPorts):
    """Gate: return SUCCESS only when the local ledger for *case_id* is fresh.

    "Fresh" means the actor's local ledger entries for the case form a
    contiguous, hash-verified sequence from ``log_index=0``
    (``prev_log_hash == <per-case genesis hash>``) through the actor's highest
    stored entry.  The actor does **not** need to be at the CaseActor's current
    tip — lagging is permitted so long as the local prefix has no gaps.

    An empty local ledger is trivially fresh (the acknowledged prefix is the
    empty prefix).

    When the gate fails (not fresh), a WARNING is emitted that includes the
    staleness reason, surfacing the explicit stale-or-catching-up condition
    required by SYNC-10-002.  This FAILURE result blocks or defers any
    protocol-significant case action that depends on ledger freshness per
    SYNC-10-001.

    The case comes only from the ``/case_id`` input port (BTND-01-006); a
    tree that names it at build time seeds the port with
    :func:`~vultron.core.behaviors.case_id_scope.with_case_id`.

    Spec: SYNC-10-001, SYNC-10-002, SYNC-10-003, SYNC-10-004, SYNC-10-005.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        "case_id": PortInformation(data_type=str, required=False),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"case_id": "/case_id"}

    def initialise(self) -> None:
        super().initialise()
        self._case_id_bb: str | None = None
        try:
            self._case_id_bb = self.get_input("case_id")
        except NoDataAvailable, NotImplementedError:
            self._case_id_bb = None

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        case_id = self._case_id_bb
        if case_id is None:
            self.logger.error(
                "%s: no case_id on the /case_id input port", self.name
            )
            return Status.FAILURE

        fresh, reason = is_ledger_fresh_for_case(case_id, self.datalayer)
        if not fresh:
            self.logger.warning(
                "%s: ledger NOT fresh for case '%s' — stale-or-catching-up: %s",
                self.name,
                case_id,
                reason,
            )
            return Status.FAILURE

        self.logger.debug("%s: ledger fresh for case '%s'", self.name, case_id)
        return Status.SUCCESS
