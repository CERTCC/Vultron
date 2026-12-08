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
"""BT nodes that judge a case copy by its ledger position, hold it or ask for the rest.

The guard that decides whether a copy is current against this replica's
chain (SYNC-16-006); the condition that tells a copy at the chain's tail,
adopted now, from one ahead of it (SYNC-16-005); the node that holds a copy
ahead of the chain until the chain reaches it, and the node that asks the
CASE_MANAGER for the entries it is ahead by (SYNC-16-007, SYNC-16-027); and
the node that states the position a first copy seeded the replica at once it
is adopted (SYNC-17-008, ADR-0163).
:class:`~vultron.core.behaviors.case.nodes.announce.SeedAnnouncedCaseNode`
adopts the copy, as a seed or a replacement (ADR-0142).
"""

from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.case.nodes.announce import (
    carried_embargo_refusal,
)
from vultron.core.behaviors.helpers import (
    SYNC_PORT_INPUT,
    SYNC_PORT_REMAPPING,
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
    read_sync_port,
)
from vultron.core.behaviors.idempotency import FlaggedRepeatGuardMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.behaviors.sync.nodes.position_statement import (
    position_statement_recipient,
    stated_replica_position,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.events.actor import (
    AnnounceVulnerabilityCaseReceivedEvent,
)
from vultron.core.models.ledger_position import (
    EMPTY_LEDGER_LOG_INDEX,
    LedgerPosition,
)
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.services.case_copy import (
    CaseCopyJudgement,
    CaseCopyVerdict,
    judge_case_copy,
)
from vultron.core.services.held_case_copies import hold_case_copy
from vultron.errors import VultronOwnRecordMissingError, VultronWiringError

#: Blackboard key: whether the announced copy replaces a case this replica
#: already holds, written by :class:`CaseCopyNotStaleNode` and read by
#: :class:`RequestCaseCopyBackfillNode` and
#: :class:`StateSeededLedgerPositionNode`.
CASE_COPY_REPLACES_KEY = "case_copy_replaces"


class CaseCopyNotStaleNode(
    FlaggedRepeatGuardMixin, DataLayerConditionWithPorts
):
    """Guard: a copy is current against this replica's chain (SYNC-16-006).

    The replica compares the ledger position the copy names (SYNC-16-005)
    with its own, its chain's tail, and with any copy it already holds until
    its chain reaches it
    (:func:`~vultron.core.services.case_copy.judge_case_copy`).  A replica
    that does not hold the case yet judges it the same way: the chain it
    stores for a held copy can already be past an older one (PCR-02-003):

    - the replica is already past the position: ``FAILURE`` with ``is_stale``
      set, logged at INFO; the handler reports ``SKIPPED`` and the case is
      unchanged;
    - it holds a different entry at the position's index: ``FAILURE`` with
      ``is_conflict`` set, logged at ERROR; the handler reports ``REFUSED``
      and the case is unchanged;
    - otherwise ``SUCCESS``: the copy is adopted, or held until the chain
      reaches it (:class:`CaseCopyAtChainTailNode`).

    Every case names its position (SYNC-16-005): an ownerless one, which
    could not, is refused when it is built (ARCH-10-001).  A copy this actor
    sent itself, as the CASE_MANAGER receiving its own broadcast, is skipped
    like a stale one: its case is the copy's source (``is_stale``, INFO).

    Writes ``/case_copy_replaces`` on every ``SUCCESS``: ``True`` when the
    copy replaces a held case, ``False`` for a first seed.
    """

    _REPEAT_FLAG = "is_stale"

    OUTPUT_PORTS: dict[str, PortInformation] = {
        CASE_COPY_REPLACES_KEY: PortInformation(data_type=bool, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {CASE_COPY_REPLACES_KEY: f"/{CASE_COPY_REPLACES_KEY}"}

    def __init__(
        self,
        case_id: str,
        case_obj: VulnerabilityCase,
        request: AnnounceVulnerabilityCaseReceivedEvent,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.case_id = case_id
        self.case_obj = case_obj
        self._request = request
        #: True only after the copy was found stale (SYNC-16-020).
        self.is_stale = False
        #: True only after the copy was found to conflict with the chain.
        self.is_conflict = False

    def update(self) -> Status:
        self.is_stale = False
        self.is_conflict = False
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        replaces = self._resolve_case_replica(self.case_id) is not None
        if replaces and self._request.actor_id == self.actor_id:
            # The CASE_MANAGER receives its own broadcast as a participant.
            # Its case is the source of the copy, not a replica of it, so the
            # copy has nothing to give it (ADR-0124).
            self.is_stale = True
            self.feedback_message = (
                f"the copy of case '{self.case_id}' is this actor's own; its"
                " case is the source of the copy"
            )
            self.logger.info(
                "%s: skipping Announce '%s': %s",
                self.name,
                self._request.activity_id,
                self.feedback_message,
            )
            return Status.FAILURE

        position = self.case_obj.ledger_position
        judgement = judge_case_copy(self.case_id, position, self.datalayer)
        if judgement.verdict is CaseCopyVerdict.CONFLICT:
            self.is_conflict = True
            self.feedback_message = judgement.reason
            self.logger.error(
                "%s: case copy '%s' in Announce '%s' from '%s' conflicts with"
                " this replica's ledger; case unchanged: %s",
                self.name,
                self.case_id,
                self._request.activity_id,
                self._request.actor_id,
                judgement.reason,
            )
            return Status.FAILURE
        if judgement.verdict is CaseCopyVerdict.STALE:
            self.is_stale = True
            self.feedback_message = judgement.reason
            self.logger.info(
                "%s: skipping case copy '%s' in Announce '%s' from '%s';"
                " case unchanged: %s",
                self.name,
                self.case_id,
                self._request.activity_id,
                self._request.actor_id,
                judgement.reason,
            )
            return Status.FAILURE
        self.logger.debug("%s: %s", self.name, judgement.reason)
        # No replica yet is Regime 2 (ADR-0087): this copy is a first seed.
        self._set_output(CASE_COPY_REPLACES_KEY, replaces)
        return Status.SUCCESS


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
        refusal = carried_embargo_refusal(announced, self.datalayer)
        if refusal is not None:
            self.feedback_message = refusal
            self.logger.warning("%s: %s", self.name, refusal)
            return Status.FAILURE
        activity_id = getattr(self.activity, "activity_id", None)
        if not isinstance(activity_id, str) or not activity_id:
            raise VultronWiringError(
                f"{self.name}: the Announce of case '{announced.id_}' names"
                " no activity to hold"
            )
        hold_case_copy(
            self.datalayer, announced, activity_id, actor_id=self.actor_id
        )
        return Status.SUCCESS


class RequestCaseCopyBackfillNode(DataLayerActionWithPorts):
    """Ask for the entries a held copy is ahead of this chain by.

    Runs after :class:`HoldCaseCopyNode` has held a copy ahead of the
    replica's chain, a first seed's or a replacement's (SYNC-16-007).  The
    node sends the copy's sender ``Reject(CaseLedgerEntry)`` carrying the
    replica's own position, which the CASE_MANAGER answers by replaying from
    it (SYNC-03-002).

    The ``Reject`` names the last entry the chain stores.  A replica whose
    chain stores none, a first seed among them, has no entry to name, so it
    states its position with ``Read(<case>/ledger)`` at the empty chain's
    position, index -1 with the case's genesis hash: the CASE_MANAGER answers
    it by replaying every entry, and each entry up to the copy's position is
    stored without its effects (SYNC-16-023, SYNC-16-027, ADR-0204).

    A repeat of the same copy asks again while the chain is still short.
    Each request answers the copy, so its id is derived from what it asks
    for: the ``Reject``'s from the chain's tail, the ``Read``'s from the
    copy's position.  A repeat is the same request queued once more, which
    the receiver deduplicates (ID-04-005), never a new one.

    Both name the ``Announce(VulnerabilityCase)`` that carried the copy in
    ``inReplyTo`` (RF-08-004).  That id does not key theirs, so a stored
    body sent again for a later Announce still names the first one: a true
    cause, and the replay it asks for is the same.

    Raises:
        NoDataAvailable: The run carries no ``sync_port`` (HP-01-046).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **SYNC_PORT_INPUT,
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return dict(SYNC_PORT_REMAPPING)

    def __init__(
        self,
        case_id: str,
        case_obj: VulnerabilityCase,
        request: AnnounceVulnerabilityCaseReceivedEvent,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.case_id = case_id
        self.case_obj = case_obj
        self._request = request

    _sync_port: SyncActivityPort

    def initialise(self) -> None:
        super().initialise()
        self._sync_port = read_sync_port(self)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        position = self.case_obj.ledger_position
        judgement = judge_case_copy(self.case_id, position, self.datalayer)
        self._send_reject(judgement, position)
        return Status.SUCCESS

    def _send_reject(
        self, judgement: CaseCopyJudgement, position: LedgerPosition
    ) -> None:
        assert self.actor_id is not None
        to = [self._request.actor_id]
        chain_tail = judgement.chain_tail
        self.logger.info(
            "%s: case '%s' copy at entry %d held, ahead of this replica's"
            " chain at %d; sending %s to '%s' (SYNC-16-007)",
            self.name,
            self.case_id,
            position.log_index,
            judgement.chain_index,
            "Read(<case>/ledger)"
            if chain_tail is None
            else "Reject(CaseLedgerEntry)",
            self._request.actor_id,
        )
        if chain_tail is None:
            # No entry to name: state the empty chain's position, which asks
            # for every entry (SYNC-16-027, ADR-0204).
            self._sync_port.send_empty_chain_read(
                case_id=self.case_id,
                copy_tail_hash=position.entry_hash,
                actor_id=self.actor_id,
                to=to,
                in_reply_to=self._request.activity_id,
                at=self._require_act_instant(),
            )
            return
        self._sync_port.send_reject_log_entry(
            entry=chain_tail,
            tail_hash=chain_tail.entry_hash,
            actor_id=self.actor_id,
            to=to,
            in_reply_to=self._request.activity_id,
            at=self._require_act_instant(),
        )


class StateSeededLedgerPositionNode(DataLayerActionWithPorts):
    """State the ledger position a first case copy seeded the replica at.

    Runs after :class:`SeedAnnouncedCaseNode` has adopted the copy.  When the
    copy seeded a replica this actor did not hold (``/case_copy_replaces`` is
    ``False``, PCR-02-003), the participant queues one
    ``Read(<case>/ledger)`` to the case's CASE_MANAGER stating the stored
    case's ledger position (SYNC-17-008,
    :func:`~vultron.core.sync_helpers.stated_ledger_position`).  The copy is
    adopted only once the chain reaches its position (SYNC-16-007), so that
    position is the chain's tail as well as the case's.  If the send fails
    after the adoption, a redelivery is stale and states nothing; the
    participant's restart statement (SYNC-17-007) states the same position
    instead.  The statement tells the CASE_MANAGER the replica is ready, so
    it can resend an Invite the participant dropped before the copy was
    adopted (ADR-0163).

    It sends nothing for a copy that replaced a held case: the participant
    already held the case, and its activities state its position.  It sends
    nothing either for a case
    :func:`~vultron.core.behaviors.sync.nodes.position_statement.position_statement_recipient`
    names no CASE_MANAGER for, such as a copy of a case this actor manages.
    A copy at the empty ledger's position is stated there, at index -1
    (SYNC-16-027).

    Raises:
        NoDataAvailable: The run carries no ``sync_port`` (HP-01-046).
    """

    _sync_port: SyncActivityPort

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        CASE_COPY_REPLACES_KEY: PortInformation(data_type=bool, required=True),
        **SYNC_PORT_INPUT,
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            CASE_COPY_REPLACES_KEY: f"/{CASE_COPY_REPLACES_KEY}",
            **SYNC_PORT_REMAPPING,
        }

    def __init__(self, case_id: str, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.case_id = case_id
        self._replaces = False

    def initialise(self) -> None:
        super().initialise()
        self._sync_port = read_sync_port(self)
        self._replaces = bool(self.get_input(CASE_COPY_REPLACES_KEY))

    def update(self) -> Status:
        if self._replaces:
            return Status.SUCCESS
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        case = self._resolve_case_replica(self.case_id)
        if case is None:
            # The seed before this node stores the case (BT-HELPER-01).
            raise VultronOwnRecordMissingError(
                "VulnerabilityCase", self.case_id
            )
        manager_id = position_statement_recipient(
            case, self.datalayer, self.actor_id
        )
        if manager_id is None:
            self.logger.debug(
                "%s: case '%s' seeded; no CASE_MANAGER to state its ledger"
                " position to",
                self.name,
                self.case_id,
            )
            return Status.SUCCESS
        position = stated_replica_position(case, self.datalayer)
        self._sync_port.send_read_ledger(
            case_id=self.case_id,
            ledger_position=position,
            actor_id=self.actor_id,
            to=[manager_id],
            at=self._require_act_instant(),
        )
        self.logger.info(
            "%s: case '%s' seeded at log_index=%d; stated the position to"
            " CASE_MANAGER '%s' (SYNC-17-008)",
            self.name,
            self.case_id,
            position.log_index,
            manager_id,
        )
        return Status.SUCCESS


__all__ = [
    "CASE_COPY_REPLACES_KEY",
    "CaseCopyAtChainTailNode",
    "CaseCopyNotStaleNode",
    "HoldCaseCopyNode",
    "RequestCaseCopyBackfillNode",
    "StateSeededLedgerPositionNode",
]
