"""Received ``Announce(<an embargo Update>)`` (ADR-0203).

The CASE_MANAGER announces the act that ended the embargo in force, or that
put a shorter revision in force, inline as it was ledgered (EMB-19-003,
CM-31-009, CM-31-030).  A replica whose ledger stream is paused applies the
act from it (CM-31-010); any other replica records it and reports
``SKIPPED``, since it takes the change from the ledger (HP-01-014).
"""

import logging
from typing import TYPE_CHECKING, ClassVar

import py_trees

if TYPE_CHECKING:
    from vultron.core.ports.wire_render import WireRenderPort

from vultron.core.behaviors.case.received_run import (
    OutcomeReader,
    ReceivedOutcome,
    find_node,
    run_received_tree,
)
from vultron.core.behaviors.embargo.announce_activation_tree import (
    ANNOUNCE_EMBARGO_ACTIVATION_TREE,
    announce_embargo_activation_received_tree,
)
from vultron.core.behaviors.embargo.announce_termination_tree import (
    ANNOUNCE_EMBARGO_TERMINATION_TREE,
    announce_embargo_termination_received_tree,
)
from vultron.core.behaviors.embargo.nodes import (
    AdoptEndedEmbargoRevisionNode,
    ApplyAnnouncedEmbargoRevisionNode,
    ClearActiveEmbargoNode,
)
from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderRule,
)
from vultron.core.models.events.embargo import (
    AnnounceEmbargoActivationReceivedEvent,
    AnnounceEmbargoTerminationReceivedEvent,
)
from vultron.core.models.use_case_result import HandlerResult
from vultron.core.ports.case_persistence import CasePersistence

if TYPE_CHECKING:
    from vultron.core.ports.sync_activity import SyncActivityPort
    from vultron.core.ports.trigger_activity import TriggerActivityPort

logger = logging.getLogger(__name__)


def _skipped_unless_applied(
    activity_id: str, *applying: type[py_trees.behaviour.Behaviour]
) -> OutcomeReader:
    """``SKIPPED`` for a run that succeeded and changed nothing (HP-01-014).

    Only a replica whose ledger stream is paused applies the announced act
    (CM-31-010); any other only records it.  The run applied it when a node
    of an *applying* type reports ``applied``.
    """

    def read(outcome: ReceivedOutcome) -> HandlerResult | None:
        if not outcome.succeeded:
            return None
        for node_type in applying:
            node = find_node(outcome.tree, node_type)
            if node is not None and getattr(node, "applied", False):
                return None
        logger.info(
            "%s: embargo announcement '%s' received — no receiver-side state"
            " change required",
            outcome.label,
            activity_id,
        )
        return HandlerResult.skipped("no receiver-side state change")

    return read


class _AnnounceEmbargoUpdateReceivedUseCase:
    """The shared frame of both embargo announcements."""

    def __init__(
        self,
        dl: CasePersistence,
        request: object,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        self._dl = dl
        self._trigger_activity = trigger_activity
        self._wire_render_port = wire_render_port
        self._sync_port = sync_port


class AnnounceEmbargoTerminationReceivedUseCase(
    _AnnounceEmbargoUpdateReceivedUseCase
):
    """Apply the end of an embargo at a paused replica (CM-31-010)."""

    # Only the CASE_MANAGER announces an embargo change (ADR-0115, CM-31-032).
    sender_entitlement: ClassVar[SenderRule] = SenderRule.in_case(
        SenderEntitlementKind.CASE_MANAGER
    )

    def __init__(
        self,
        dl: CasePersistence,
        request: AnnounceEmbargoTerminationReceivedEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
        )
        self._request: AnnounceEmbargoTerminationReceivedEvent = request

    def execute(self) -> HandlerResult:
        request = self._request
        act = request.announced_act
        tree = announce_embargo_termination_received_tree(
            case_id=request.case_id,
            embargo_id=request.embargo_id,
            embargo=request.embargo,
            # Stored as a replica copying the entry stores it, so a later
            # replay of the entry changes nothing (EMB-13-016, CM-31-033).
            termination=request.stated_termination.ledgered(act.id_),
            terminated_at=request.terminated_at,
            sender_id=request.actor_id,
            sender_rule=self.sender_entitlement,
        )
        return run_received_tree(
            tree,
            dl=self._dl,
            request=request,
            label=ANNOUNCE_EMBARGO_TERMINATION_TREE,
            trigger_activity=self._trigger_activity,
            wire_render_port=self._wire_render_port,
            sync_port=self._sync_port,
            reader=_skipped_unless_applied(
                request.activity_id,
                AdoptEndedEmbargoRevisionNode,
                ClearActiveEmbargoNode,
            ),
        )


class AnnounceEmbargoActivationReceivedUseCase(
    _AnnounceEmbargoUpdateReceivedUseCase
):
    """Apply a shorter revision at a paused replica (CM-31-010)."""

    # Only the CASE_MANAGER announces an embargo change (ADR-0115, CM-31-032).
    sender_entitlement: ClassVar[SenderRule] = SenderRule.in_case(
        SenderEntitlementKind.CASE_MANAGER
    )

    def __init__(
        self,
        dl: CasePersistence,
        request: AnnounceEmbargoActivationReceivedEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
    ) -> None:
        super().__init__(
            dl, request, sync_port, wire_render_port, trigger_activity
        )
        self._request: AnnounceEmbargoActivationReceivedEvent = request

    def execute(self) -> HandlerResult:
        request = self._request
        tree = announce_embargo_activation_received_tree(
            case_id=request.case_id,
            embargo_id=request.embargo_id,
            embargo=request.embargo,
            sender_id=request.actor_id,
            sender_rule=self.sender_entitlement,
        )
        # A revision this replica cannot hold (another case's embargo, or
        # one it cannot read) is the sender's fault: refused, not raised.
        return run_received_tree(
            tree,
            dl=self._dl,
            request=request,
            label=ANNOUNCE_EMBARGO_ACTIVATION_TREE,
            trigger_activity=self._trigger_activity,
            wire_render_port=self._wire_render_port,
            sync_port=self._sync_port,
            reader=_skipped_unless_applied(
                request.activity_id, ApplyAnnouncedEmbargoRevisionNode
            ),
        )
