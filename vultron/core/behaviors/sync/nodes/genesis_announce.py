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
"""Pre-seed the case for a peer that Rejected from genesis (SYNC-15-015).

Split from ``replay`` to keep that module under the submodule line cap
(CS-18-001); the node runs ahead of the replay in ``create_reject_log_entry_tree``.
``GenesisRejectAlreadyAnsweredNode`` runs ahead of both and declines a genesis
Reject the last replay from genesis already answered (SYNC-15-024).
"""

from __future__ import annotations

import logging
from typing import cast

from py_trees.common import Status

from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.sync.nodes.embargo_pause import peer_is_withheld
from vultron.core.behaviors.sync.nodes.replay_case import replay_case_id
from vultron.core.behaviors.sync.nodes.replay_guard import (
    genesis_reject_answered,
    should_replay,
)
from vultron.core.behaviors.sync.nodes.reseed import announce_case_to_peer
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.errors import (
    INTERNAL_FAULTS,
    VultronError,
    VultronValidationError,
)

logger = logging.getLogger(__name__)


class GenesisRejectAlreadyAnsweredNode(DataLayerConditionWithPorts):
    """Succeed when the last replay from genesis already answered this Reject.

    The condition the reject tree's ``Selector`` tries ahead of the pre-seed
    and the replay: ``SUCCESS`` declines the Reject, sending neither the case
    nor any entry (SYNC-15-019); ``FAILURE`` lets the pre-seed and the replay
    run under their usual cooldown.  It answers ``FAILURE`` for a Reject from
    a later position, and :func:`genesis_reject_answered` holds the rest of
    the rule (SYNC-15-024).  Nothing is written, so a declined Reject leaves
    the replay record unchanged (SYNC-15-025).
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

        activity = self.activity
        if activity.last_accepted_hash != "":
            return Status.FAILURE
        rejected_index = activity.rejected_entry.log_index
        case_id = replay_case_id(activity, self.name)
        peer_id = activity.actor_id
        if not genesis_reject_answered(
            cast(CasePersistence, self.datalayer),
            case_id=case_id,
            peer_id=peer_id,
            rejected_index=rejected_index,
            at=self._require_act_instant(),
        ):
            return Status.FAILURE
        self.logger.info(
            "%s: peer '%s' Rejected entry %d of case '%s' from genesis, which"
            " the last replay from genesis already sent; declining it"
            " (SYNC-15-019, SYNC-15-024)",
            self.name,
            peer_id,
            rejected_index,
            case_id,
        )
        return Status.SUCCESS


class AnnounceCaseOnGenesisRejectNode(_EmitSingleActivityBase):
    """Queue Announce(VulnerabilityCase) to a peer that rejected from genesis.

    When a peer sends ``Reject(CaseLedgerEntry)`` with an empty
    ``last_accepted_hash``, it has no copy of
    VulnerabilityCase yet.  Replaying ledger entries without first seeding the
    case object causes ReconstructChainTailNode to fail again on every entry,
    producing an exponential reject-replay loop (SYNC-15-015).  This node
    fires first so the VulnerabilityCase arrives before the entry replay.

    Returns SUCCESS when it queues the announce or has nothing to seed (a
    missing trigger port is only a WARNING, so the replay still runs in
    environments without one).  It seeds nothing while the replay guard
    rate-limits the genesis replay it precedes (SYNC-15-014).  Returns FAILURE
    when the embargo gate is undecidable, which fails the tree before the
    replay (BTND-07-005).

    Authored as the executing actor; runs only inside the reject tree's
    CASE_MANAGER gate (ADR-0073, BT-17-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=True),
        "case_actor_id": PortInformation(data_type=str, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            "activity": "/activity",
            "case_actor_id": "/case_actor_id",
        }

    def initialise(self) -> None:
        super().initialise()
        self.activity = self.get_input("activity")
        self.case_actor_id_bb: str = self.get_input("case_actor_id")

    def _log_unsent_pre_seed(self, peer_id: str, exc: VultronError) -> None:
        """Log a pre-seed the factory refused to build."""
        if isinstance(exc, VultronValidationError):
            # The announce cannot be built from this actor's own records —
            # for example its case names an embargo its store cannot read
            # (EMB-18-003).  That is a broken invariant, not a transient
            # failure, so it is not logged as recoverable.
            self.logger.error(
                "%s: refusing to queue AnnounceVulnerabilityCase for peer"
                " '%s'",
                self.name,
                peer_id,
                exc_info=exc,
            )
            return
        self.logger.warning(
            "%s: could not queue AnnounceVulnerabilityCase for peer '%s': %s",
            self.name,
            peer_id,
            exc,
        )

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None

        activity = self.activity
        if activity.last_accepted_hash != "":
            return Status.SUCCESS

        factory = cast(
            TriggerActivityPort | None,
            self.trigger_activity_factory,
        )
        if factory is None:
            self.logger.warning(
                "%s: trigger_activity_factory not available;"
                " cannot pre-seed VulnerabilityCase for peer '%s' (SYNC-15-015)",
                self.name,
                activity.actor_id,
            )
            return Status.SUCCESS

        case_id = replay_case_id(activity, self.name)
        peer_id = activity.actor_id
        # CM-10-004: the case object is case content; a withheld peer's replay
        # is withheld too (SendMissingEntriesNode), so seed nothing.
        try:
            withheld = peer_is_withheld(
                cast(CasePersistence, self.datalayer),
                case_id=case_id,
                peer_id=peer_id,
            )
        except INTERNAL_FAULTS:
            raise  # our own fault, never a refusal (BTND-09-004)
        except VultronError as exc:
            self.feedback_message = str(exc)
            self.logger.exception("%s: embargo gate undecidable", self.name)
            return Status.FAILURE
        if withheld:
            self.logger.info(
                "%s: peer '%s' is not an active participant of case"
                " '%s'; not pre-seeding the case (CM-10-004)",
                self.name,
                peer_id,
                case_id,
            )
            return Status.SUCCESS
        # SYNC-15-014: the pre-seed anchors the replay that follows it, so it
        # goes out only when that replay will.  A rate-limited genesis Reject
        # finds the case already sent with the last replay, and announcing it
        # again per Reject kept the loop the guard bounds alive (#4882).
        if not should_replay(
            cast(CasePersistence, self.datalayer),
            case_id=case_id,
            peer_id=peer_id,
            from_hash="",
            at=self._require_act_instant(),
        ):
            self.logger.debug(
                "%s: genesis replay to peer '%s' is rate-limited; not"
                " re-announcing case '%s' (SYNC-15-014)",
                self.name,
                peer_id,
                case_id,
            )
            return Status.SUCCESS
        # `case_actor_id` is no longer read here: the announce is authored by the
        # executing actor (see below), not by a looked-up CaseActor. The input
        # port is left declared so the node's contract is unchanged for callers
        # that already populate it.

        try:
            activity_id = announce_case_to_peer(
                factory,
                # The executing actor, which the CASE_MANAGER gate has already
                # established holds that role — not a looked-up CaseActor id.
                actor_id=self.actor_id,
                case_id=case_id,
                peer_id=peer_id,
                # The copy answers the genesis Reject (ADR-0204, CM-24-023).
                in_reply_to=activity.activity_id,
                at=self._require_act_instant(),
            )
            # Route through the shared emit seam (OX-14-001, ASK-04-008).
            # factory.announce_vulnerability_case returns str only;
            # pass an empty blob since no captured dict is present.
            self._emit_through_seam(activity_id, "")
            self.logger.info(
                "%s: queued AnnounceVulnerabilityCase '%s' to peer '%s'"
                " before entry replay (SYNC-15-015)",
                self.name,
                activity_id,
                peer_id,
            )
        except INTERNAL_FAULTS:
            raise  # our own fault, never a refusal (BTND-09-004)
        except VultronError as exc:
            # The pre-seed is optional: the replay still runs, and the peer's
            # next genesis Reject asks again.  A store fault queuing it is not
            # caught and fails the act (BTND-09-004, ADR-0223).
            self._log_unsent_pre_seed(peer_id, exc)
        return Status.SUCCESS
