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
"""Action nodes for SYNC chain reconstruction and log entry creation."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, cast

from py_trees.common import Status
from py_trees.ports import NoDataAvailable

from vultron.config.app import get_config
from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    OBJECT_ID,
    PAYLOAD_SNAPSHOT,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.run_thread import note_committed_act
from vultron.core.behaviors.sync.nodes.canonical_entry import (
    _validate_canonical_entry,
)
from vultron.core.behaviors.sync.nodes.replay_case import (
    CaseNamedReplayNode,
)
from vultron.core.behaviors.sync.nodes.replay_guard import (
    update_replication_state,
)
from vultron.core.models._helpers import as_utc
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_ledger_entry import CaseLedgerEntry
from vultron.core.models.replication_state import VultronReplicationState
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.sync_helpers import (
    reconstruct_tail_hash,
    recorded_entries_for_case,
    store_ledger_entry,
)
from vultron.core.sync_helpers.recorded_entries import (
    _find_equivalent_recorded_entry,
    _find_prev_actor_published,
)
from vultron.errors import (
    VultronError,
    VultronNotFoundError,
    VultronValidationError,
)

logger = logging.getLogger(__name__)


def require_case_id_from_activity(activity: Any, node_name: str) -> str:
    entry = getattr(activity, "log_entry", None)
    if entry is None:
        entry = getattr(activity, "rejected_entry", None)
    if entry is None:
        entry = getattr(activity, "object_", None)
    if isinstance(entry, CaseLedgerEntry):
        return entry.context
    raise VultronError(f"{node_name}: could not resolve case_id from activity")


def _to_persistable_entry(
    chain_entry: HashChainLedgerRecord,
) -> CaseLedgerEntry:
    return chain_entry.to_ledger_entry()


class ReconstructChainTailNode(DataLayerActionWithPorts):
    """Publish the local chain tail of the case, for the entry built next.

    The case is ``/case_id`` when the run holds one (the commit tree seeds
    it), else the case of the ``CaseLedgerEntry`` the received ``/activity``
    carries.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._case_id: str | None = None

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID),
        "activity": PortInformation(data_type=object, required=False),
    }

    OUTPUT_PORTS: dict[str, PortInformation] = {
        "tail_hash": PortInformation(data_type=object, required=True),
        "tail_index": PortInformation(data_type=object, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **act_key_remappings(CASE_ID),
            "activity": "/activity",
            "tail_hash": "/tail_hash",
            "tail_index": "/tail_index",
        }

    def initialise(self) -> None:
        super().initialise()
        self._case_id = optional_act_value(self, CASE_ID, str)
        if self._case_id is None:
            try:
                self.activity = self.get_input("activity")
            except NoDataAvailable, NotImplementedError:
                # Optional port: absent (NoDataAvailable) or explicitly None
                # (NotImplementedError).  Any other error is a real port-wiring
                # fault and must surface (CS-23-001).
                self.activity = None
        else:
            self.activity = None

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        if self._case_id is not None:
            case_id = self._case_id
        else:
            case_id = require_case_id_from_activity(self.activity, self.name)

        try:
            tail_hash, tail_index = reconstruct_tail_hash(
                case_id, self.datalayer
            )
        except VultronValidationError as exc:
            # reconstruct_tail_hash raises here for exactly one condition:
            # an empty local ledger with no per-case genesis hash yet — the
            # pre-genesis bootstrap window where an Add(CaseLedgerEntry)
            # arrived before the Create(VulnerabilityCase) that seeds genesis.
            # This is an expected, self-healing situation, NOT a fault: the
            # downstream ReconstructOrRejectOnMissingCase selector holds the
            # Add and, at most once per case per interval, sends a
            # Reject(CaseLedgerEntry) carrying the empty tail_hash sentinel,
            # prompting the CaseActor to replay from genesis (SYNC-15-001,
            # SYNC-15-016, CLP-08-005).  Log at WARNING so this designed recovery does not
            # surface as spurious ERROR noise on replica containers (#2169).
            # (Genuine chain corruption — hash mismatch, index gaps — is
            # handled separately by CheckHashOrRejectOnMismatchNode and never
            # reaches this branch.)
            self.logger.warning(
                "%s: pre-genesis window for case '%s' — holding the entry"
                " pending the case seed (CLP-08-005): %s",
                self.name,
                case_id,
                exc,
            )
            # Write sentinel values so the downstream reject node can fire even
            # though the tree would normally stop at this FAILURE.  An empty
            # tail_hash signals "replay from genesis" to the CaseActor
            # (SYNC-15-001, CLP-08-005).
            self._set_output("tail_hash", "")
            self._set_output("tail_index", -1)
            return Status.FAILURE
        self._set_output("tail_hash", tail_hash)
        self._set_output("tail_index", tail_index)
        self.logger.debug(
            "%s: reconstructed case '%s' tail hash %.16s… at index %d",
            self.name,
            case_id,
            tail_hash,
            tail_index,
        )
        return Status.SUCCESS


def _acknowledged_published(
    state: VultronReplicationState,
    acknowledged: str,
    claimed: datetime | None,
) -> datetime | None:
    """The claimed time to keep for the position *acknowledged*.

    A new position takes *claimed*, the time its statement carries.  A
    restatement of the held position keeps the earliest claim, so the time
    reads as when the peer first stated it (SYNC-16-008).
    """
    held = as_utc(state.last_acknowledged_published)
    if acknowledged != state.last_acknowledged_hash or held is None:
        return claimed
    if claimed is None:
        return held
    return min(held, claimed)


class UpdateReplicationStateNode(CaseNamedReplayNode):
    """Record the sender's stated position as its acknowledged position.

    The position is the activity's ``last_accepted_hash``: the one a
    ``Reject(CaseLedgerEntry)`` reports (SYNC-04-001), a
    ``Read(<case>/ledger)`` states (SYNC-17-003), or any case activity
    stamps (SYNC-18-007).  The case is ``/case_id`` when the tree seeds it,
    else the activity's ``replay_case_id``.  The ``published`` time the
    sender claims for the statement is kept beside it, the earliest claim
    for a restated position, so a fault the sender sent before reaching the
    position can be told apart (SYNC-16-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=True),
    }

    @classmethod
    def _replay_port_remappings(cls) -> dict[str, str]:
        return {"activity": "/activity"}

    def initialise(self) -> None:
        super().initialise()
        self.activity = self.get_input("activity")

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        activity = self.activity
        case_id = self.replay_case(activity)

        peer_id = activity.actor_id
        if not peer_id:
            raise VultronError(
                f"{self.name}: replication position missing peer actor_id"
            )

        acknowledged = activity.last_accepted_hash
        claimed = (
            None
            if activity.activity is None
            else as_utc(activity.activity.published)
        )

        def _acknowledge(state: VultronReplicationState) -> None:
            state.last_acknowledged_published = _acknowledged_published(
                state, acknowledged, claimed
            )
            state.last_acknowledged_hash = acknowledged

        update_replication_state(
            cast(CasePersistence, self.datalayer),
            case_id=case_id,
            peer_id=peer_id,
            change=_acknowledge,
            at=self._require_act_instant(),
        )
        return Status.SUCCESS


class CreateLogEntryNode(DataLayerActionWithPorts):
    """Build the next ledger entry of ``/case_id`` recording ``/object_id``.

    Both are read from their keys, and the entry's payload from
    ``/payload_snapshot``, which a commit with no payload leaves unset
    (BTND-01-008); the commit tree seeds them.
    """

    def __init__(
        self,
        semantic_type: str,
        *,
        term: int | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.semantic_type = semantic_type
        self.payload_snapshot: dict[str, Any] = {}
        """The payload the last run recorded; empty when none was seeded."""
        self.term = term

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, OBJECT_ID, PAYLOAD_SNAPSHOT),
        "tail_hash": PortInformation(data_type=object, required=True),
        "tail_index": PortInformation(data_type=object, required=True),
    }

    OUTPUT_PORTS: dict[str, PortInformation] = {
        "log_entry": PortInformation(data_type=CaseLedgerEntry, required=True),
        "log_entry_preexisting": PortInformation(
            data_type=object, required=True
        ),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **act_key_remappings(CASE_ID, OBJECT_ID, PAYLOAD_SNAPSHOT),
            "tail_hash": "/tail_hash",
            "tail_index": "/tail_index",
            "log_entry": "/log_entry",
            "log_entry_preexisting": "/log_entry_preexisting",
        }

    def initialise(self) -> None:
        super().initialise()
        self.tail_hash = self.get_input("tail_hash")
        self.tail_index = self.get_input("tail_index")

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        self.case_id = act_value(self, CASE_ID, str)
        self.object_id = act_value(self, OBJECT_ID, str)
        self.payload_snapshot = dict(
            optional_act_value(self, PAYLOAD_SNAPSHOT, dict) or {}
        )

        # One scan of this case's entries, shared by the
        # claimed-timestamp guard's predecessor lookup and the idempotency
        # check below.  ``list_objects`` takes no case filter, so each scan
        # walks the whole store (CS-22-001).
        recorded = recorded_entries_for_case(
            case_id=self.case_id, dl=self.datalayer
        )

        # An entry already recorded for this act was validated when it was
        # recorded, so reuse it before the claimed-timestamp guard runs: a
        # retry that rebuilds an activity under its first id carries the
        # first attempt's ``published`` (OX-06-002, ID-04-005), which may by
        # now fall outside the staleness window (CLP-14-008).
        existing = _find_equivalent_recorded_entry(
            case_id=self.case_id,
            object_id=self.object_id,
            semantic_type=self.semantic_type,
            payload_snapshot=self.payload_snapshot,
            dl=self.datalayer,
            entries=recorded or None,
        )
        if existing is not None:
            entry = existing
            self._set_output("log_entry", entry)
            self._set_output("log_entry_preexisting", True)
            self.logger.info(
                "%s: reusing existing log entry case_id=%s semantic_type=%s "
                "log_index=%d",
                self.name,
                entry.context,
                entry.semantic_type,
                entry.log_index,
            )
            return Status.SUCCESS

        # Temporal context for the CLP-14/CLP-15 claimed-timestamp guard.
        # ``read_case`` returning ``None`` is expected, not an error: the
        # genesis ``create_case`` entry is committed alongside case creation,
        # so the case may not be readable yet.  The guard skips CLP-14-013 in
        # that case and still applies every other check.
        case = self.datalayer.read_case(self.case_id)
        case_published: datetime | None = (
            case.published if case is not None else None
        )
        prev_actor_published = _find_prev_actor_published(
            case_id=self.case_id,
            payload_snapshot=self.payload_snapshot,
            dl=self.datalayer,
            entries=recorded,
        )

        ledger_cfg = get_config().ledger
        at = self._require_act_instant()
        _validate_canonical_entry(
            case_id=self.case_id,
            payload_snapshot=self.payload_snapshot,
            semantic_type=self.semantic_type,
            case_published=case_published,
            prev_actor_published=prev_actor_published,
            future_tolerance=ledger_cfg.future_tolerance,
            staleness_window=ledger_cfg.staleness_window,
            skew_tolerance=ledger_cfg.clock_skew_tolerance,
            at=at,
        )

        tail_hash = self.tail_hash
        tail_index = self.tail_index
        chain_entry = HashChainLedgerRecord(
            case_id=self.case_id,
            log_index=tail_index + 1,
            object_id=self.object_id,
            semantic_type=self.semantic_type,
            payload_snapshot=self.payload_snapshot,
            prev_log_hash=tail_hash,
            term=self.term,
            # The committing act's instant: the commit stamp the guard above
            # judged the claimed times against (ADR-0176).
            received_at=at,
        )
        self._set_output("log_entry", _to_persistable_entry(chain_entry))
        self._set_output("log_entry_preexisting", False)
        return Status.SUCCESS


class PersistLogEntryNode(DataLayerActionWithPorts):
    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "log_entry": PortInformation(data_type=CaseLedgerEntry, required=True),
        "log_entry_preexisting": PortInformation(
            data_type=bool, required=False
        ),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            "log_entry": "/log_entry",
            "log_entry_preexisting": "/log_entry_preexisting",
        }

    def initialise(self) -> None:
        super().initialise()
        self.log_entry = self.get_input("log_entry")
        self.log_entry_preexisting: bool = self.get_input(
            "log_entry_preexisting", default=False
        )

    def _note_thread(self, entry: CaseLedgerEntry) -> None:
        """Note the committed act: a run's first starts its thread (RF-08-005)."""
        act_id = entry.payload_snapshot.get("id")
        if self.actor_id is not None and isinstance(act_id, str) and act_id:
            note_committed_act(self.actor_id, act_id)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        entry = cast(CaseLedgerEntry, self.log_entry)
        preexisting = bool(self.log_entry_preexisting)
        if preexisting:
            self._note_thread(entry)
            self.logger.info(
                "%s: log entry already exists for case_id=%s semantic_type=%s "
                "log_index=%d actor_id=%s",
                self.name,
                entry.context,
                entry.semantic_type,
                entry.log_index,
                self.actor_id,
            )
            return Status.SUCCESS

        try:
            store_ledger_entry(entry, self.datalayer)
        except VultronNotFoundError as exc:
            # An entry belongs to a stored case, whose position its commit
            # moves (SYNC-16-005); nothing was written.
            self.feedback_message = (
                f"cannot commit log entry {entry.log_index} for case"
                f" '{entry.context}': {exc}"
            )
            self.logger.exception(
                "%s: %s (actor_id=%s)",
                self.name,
                self.feedback_message,
                self.actor_id,
            )
            return Status.FAILURE
        self._note_thread(entry)
        self.logger.info(
            "%s: committed log entry case_id=%s semantic_type=%s log_index=%d actor_id=%s",
            self.name,
            entry.context,
            entry.semantic_type,
            entry.log_index,
            self.actor_id,
        )
        self.logger.debug(
            "%s: entry_hash=%.16s… payload_snapshot=%s",
            self.name,
            entry.entry_hash,
            entry.payload_snapshot,
        )
        return Status.SUCCESS
