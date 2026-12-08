"""Use cases for case actor/participant invitation and suggestion activities."""

from typing import ClassVar

from vultron.core.behaviors.case.announce_case_received_tree import (
    create_announce_vulnerability_case_received_tree,
)
from vultron.core.behaviors.case.nodes.case_copy_hold import HoldCaseCopyNode
from vultron.core.behaviors.case.received_run import (
    ReceivedOutcome,
    node_succeeded,
    run_received_tree,
)
from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderRule,
)
from vultron.core.models.events.actor import (
    AnnounceVulnerabilityCaseReceivedEvent,
)
from vultron.core.models.use_case_result import HandlerResult
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.inbox_replay import InboxReplayPort
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.ports.trigger_activity import TriggerActivityPort
from vultron.core.ports.wire_render import WireRenderPort


def _held_copy_reading(outcome: ReceivedOutcome) -> HandlerResult | None:
    """A copy held until the chain reaches it is ``DEFERRED`` (SYNC-16-007)."""
    if node_succeeded(outcome.tree, HoldCaseCopyNode):
        return HandlerResult.deferred(
            "case copy is ahead of this replica's chain; its Announce is held"
            " until the chain reaches the copy's position (SYNC-16-007)"
        )
    return None


class AnnounceVulnerabilityCaseReceivedUseCase:
    """Seed, or update, the local replica from a full VulnerabilityCase copy.

    Per MV-10-003 and PCR-02-003, the invitee creates the case if it does not
    already exist.  Per PCR-02-004, a copy of a case the replica already
    holds is an authoritative update, judged by the ledger position the copy
    names (SYNC-16-005, SYNC-16-006): a copy the replica is already past is
    ``SKIPPED``; one naming a different entry at an index the replica holds
    is ``REFUSED`` and logged at ERROR; any other copy replaces the case,
    position included.  The case is unchanged in both of the first two.  A
    repeat of the same Announce is judged the same way (SYNC-16-006).  The
    case is the projection of its ledger, so a copy, a first seed's or a
    replacement's, is adopted only with the chain at its position
    (SYNC-16-005).  A copy ahead of the chain is ``DEFERRED``: the
    ``Announce`` is held as it was received, the replica asks for the entries
    it lacks and stores each one the copy reflects without its effects, and
    the entry that brings the chain to the copy's position replays the
    ``Announce``, which adopts it (SYNC-16-007, SYNC-16-023).

    Only the case's CASE_MANAGER sends it, and every receiver, a participant
    replica, takes it from the CASE_MANAGER alone (PCR-03-001): the one its
    bootstrap recorded on a completed ``ReportCaseLink`` (CBT-02-003), else
    the one its replica names, else the trust anchor its stub Invite
    recorded (PCR-03-004).  With none of them, the Announce is refused.

    Seeding the case anchors its genesis hash, so an
    ``Add(CaseLedgerEntry)`` held during the pre-genesis window
    (SYNC-15-004) may now extend the chain.  The tree replays that
    ``Announce``, as it was received, through this actor's inbox via the
    injected :class:`~vultron.core.ports.inbox_replay.InboxReplayPort`, as a
    delivery of its own (SYNC-15-005, SYNC-14-009); it never runs the entry's
    tree here.
    """

    # The first Announce reaches a participant with no replica, on the
    # no-case path, which reads the outside-case side (HP-01-041,
    # HP-01-036); the CASE_MANAGER is the sender there too (PCR-03-001).
    sender_entitlement: ClassVar[SenderRule] = SenderRule.on_every_path(
        SenderEntitlementKind.CASE_MANAGER
    )

    def __init__(
        self,
        dl: CasePersistence,
        request: AnnounceVulnerabilityCaseReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        inbox_replay: InboxReplayPort | None = None,
        *,
        sync_port: SyncActivityPort,
        wire_render_port: WireRenderPort,
    ) -> None:
        self._dl = dl
        self._inbox_replay = inbox_replay
        self._trigger_activity = trigger_activity
        self._wire_render_port = wire_render_port
        self._request = request
        self._sync_port = sync_port

    def execute(self) -> HandlerResult:
        request = self._request
        case_obj = getattr(request.activity, "object_", None)
        tree = create_announce_vulnerability_case_received_tree(
            case_obj=case_obj,
            request=request,
            sender_rule=self.sender_entitlement,
        )
        # A copy the replica is already past is a repeat its guard reports,
        # so the runner reads it SKIPPED; the guard logged it (SYNC-16-006,
        # CLP-04-008).
        return run_received_tree(
            tree,
            dl=self._dl,
            request=request,
            label="AnnounceVulnerabilityCaseReceivedBT",
            reader=_held_copy_reading,
            trigger_activity=self._trigger_activity,
            sync_port=self._sync_port,
            wire_render_port=self._wire_render_port,
            inbox_replay=self._inbox_replay,
        )
