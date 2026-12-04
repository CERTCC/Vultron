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

"""Demo-only trigger: commit a canonical case ledger entry and fan it out.

:class:`SvcSyncLogEntryUseCase` is the use case behind
``POST /actors/{actor_id}/demo/sync-log-entry`` (TRIG-10-004, TRIG-02-006).
It runs :class:`~vultron.core.behaviors.sync.demo_log_entry.CommitDemoLogEntryNode`
through the shared
:class:`~vultron.core.use_cases.triggers._base.SvcBTTriggerBase` template so
the verb has a registry row like every other trigger (TRIG-12-004) instead of
building its own ``BTBridge`` inside the route.

The tree executes as the case's CASE_MANAGER, not as the requesting actor:
only the authority appends to the canonical log (CLP-09), and a BT's store
follows its executing actor (BT-05-005), so the entry is read back from that
actor's store.  No HTTP framework imports.
"""

import logging
from typing import cast

import py_trees.behaviour

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, OBJECT_ID
from vultron.core.behaviors.store_scope import hosts_actor
from vultron.core.behaviors.sync.demo_log_entry import (
    DEMO_LOG_ENTRY_SEMANTIC_TYPE,
    CommitDemoLogEntryNode,
)
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.use_case_result import SyncLogEntryResult
from vultron.core.use_cases._helpers import _find_case_actor_id
from vultron.core.use_cases.triggers._base import SvcBTTriggerBase
from vultron.core.use_cases.triggers.requests import (
    SyncLogEntryTriggerRequest,
)
from vultron.errors import VultronCanonicalEntryError

logger = logging.getLogger(__name__)


class SvcSyncLogEntryUseCase(SvcBTTriggerBase[SyncLogEntryResult]):
    """Mint a canonical ``CaseLedgerEntry`` for a case and fan it out.

    The payload snapshot is the case authority's factory-built
    ``Announce(VulnerabilityCase)``, committed from its sealed blob
    (VM-08-003), so the entry passes canonical validation (CLP-07).  Its
    semantic type is the registry's label for that payload (ADR-0140), and
    the caller-supplied ``object_id`` is recorded verbatim.
    The fan-out rides on the ``sync_port`` the dispatcher injects
    (SYNC-02-003).
    """

    def _prepare(self) -> None:
        request = cast(SyncLogEntryTriggerRequest, self._request)
        self._case_id: str = request.case_id
        self._object_id: str = request.object_id
        # The tree runs as the case's authority (CLP-09); a case whose
        # authority cannot be resolved is committed by the requester itself,
        # which is the demo's single-actor shape.  The driving adapter
        # promoted the requester's reference to its full id (ADR-0032).
        self._actor_id = (
            _find_case_actor_id(self._dl, self._case_id) or request.actor_id
        )
        # Only the store holding the canonical log mints in it, and a tree
        # never runs as an actor this container does not host (CLP-10-035,
        # BT-05-005, ADR-0109): refuse before any tree runs.
        if not hosts_actor(self._dl, self._actor_id):
            raise VultronCanonicalEntryError(
                "sync-log-entry: no canonical entry can be recorded for case"
                f" '{self._case_id}' (object_id={self._object_id!r}) here;"
                f" its CASE_MANAGER '{self._actor_id}' is not hosted on this"
                " container, so this store does not hold its canonical log"
            )

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        self._node = CommitDemoLogEntryNode()
        return with_act_keys(
            self._node, {CASE_ID: self._case_id, OBJECT_ID: self._object_id}
        )

    def _handle_result(self) -> None:
        # The commit node read its entry back from the store it committed
        # in, the executing actor's (BT-05-005).
        entry = self._node.committed_entry
        if entry is None:
            # The tree reported SUCCESS without the entry its commit wrote.
            # The node matches the activity it committed, so this is a node
            # fault: an unhosted CASE_MANAGER was refused in ``_prepare`` and
            # the ledger-store guard raises rather than declining (CLP-10-035).
            # Raising here means the router queues no flush, so the fan-out
            # would wait in the CASE_MANAGER's outbox for its next drain.
            raise VultronCanonicalEntryError(
                "sync-log-entry: no canonical entry was recorded for case"
                f" '{self._case_id}' (object_id={self._object_id!r});"
                f" actor '{self._actor_id}' does not hold its canonical log"
            )
        self._entry: CaseLedgerEntry = entry
        logger.info(
            "Actor '%s' committed ledger entry %d (%s) for case '%s'",
            self._actor_id,
            entry.log_index,
            DEMO_LOG_ENTRY_SEMANTIC_TYPE,
            self._case_id,
        )

    def _build_result(self) -> SyncLogEntryResult:
        return SyncLogEntryResult(
            log_entry_id=self._entry.id_,
            entry_hash=self._entry.entry_hash,
            log_index=self._entry.log_index,
            emitting_actor_id=self._actor_id,
        )
