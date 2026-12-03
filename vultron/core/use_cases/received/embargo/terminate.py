"""Received end of an embargo: ``Update(EmbargoEvent{status: TERMINATED})``.

The embargo's end is an ``Update`` of the embargo carrying its termination
(ADR-0203), like the case owner's activation and rejection
(:mod:`.owner_decision`, ADR-0199).  At the CASE_MANAGER it is the Case
Owner's early end, which the CASE_MANAGER refuses with a refusal notice or
admits as the ledger entry, with no act of its own; at a participant it is
the CASE_MANAGER's own end, which a paused replica applies (CM-31-010).
"""

from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from vultron.core.ports.wire_render import WireRenderPort

from vultron.core.behaviors.case.received_run import run_received_tree
from vultron.core.behaviors.embargo.announce_teardown_tree import (
    terminate_embargo_on_case_tree,
)
from vultron.core.models.events.embargo import (
    TerminateEmbargoOnCaseReceivedEvent,
)
from vultron.core.models.use_case_result import HandlerResult
from vultron.core.ports.case_outbox import CaseOutboxPersistence

if TYPE_CHECKING:
    from vultron.config.actor import ActorConfig
    from vultron.core.ports.sync_activity import SyncActivityPort
    from vultron.core.ports.trigger_activity import TriggerActivityPort

from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderRule,
)


class TerminateEmbargoOnCaseReceivedUseCase:
    # The Case Owner decides its early end (EP-09-005, ADR-0199) and sends
    # it to the CASE_MANAGER; a participant takes the end from the
    # CASE_MANAGER alone (PCR-03-001).
    sender_entitlement: ClassVar[SenderRule] = SenderRule.to_case_manager(
        SenderEntitlementKind.CASE_MANAGER, SenderEntitlementKind.CASE_OWNER
    )

    def __init__(
        self,
        dl: CaseOutboxPersistence,
        request: TerminateEmbargoOnCaseReceivedEvent,
        sync_port: SyncActivityPort | None = None,
        wire_render_port: WireRenderPort | None = None,
        trigger_activity: TriggerActivityPort | None = None,
        actor_config: ActorConfig | None = None,
    ) -> None:
        self._dl = dl
        self._wire_render_port = wire_render_port
        self._request: TerminateEmbargoOnCaseReceivedEvent = request
        self._sync_port = sync_port
        # The CASE_MANAGER re-issues outstanding stub Invites when the active
        # embargo changes (CM-11-016) and sends the embargo-ending notices to
        # the bound signatories the ledger no longer reaches (CM-31-009), so
        # it must be able to emit.
        self._trigger_activity = trigger_activity
        self._actor_config = actor_config

    def execute(self) -> HandlerResult:
        request = self._request
        embargo_id = request.embargo_id
        case_id = request.case_id
        # One tree: its door guards refuse a closed case, an unaddressed
        # copy (HP-01-005, ADR-0118) and a sender without standing first.
        # The tree embeds the guarded commit as its final step (ADR-0021,
        # CLP-09-001, CLP-10-003).  The runner runs it as the receiving actor,
        # so CheckIsCaseManagerNode naturally fires only when the receiving
        # actor holds the CASE_MANAGER role — no identity comparison in Python.
        # A termination naming no causing act was caused by this Update
        # (EMB-13-010).
        termination = request.stated_termination.caused_by_default(
            request.activity_id
        )
        tree = terminate_embargo_on_case_tree(
            case_id=case_id,
            embargo_id=embargo_id,
            sender_actor_id=request.actor_id,
            termination=termination,
            terminated_at=(
                request.activity.published
                if request.activity is not None
                else None
            ),
            actor_config=self._actor_config,
            sender_rule=self.sender_entitlement,
            embargo=request.embargo,
        )
        return run_received_tree(
            tree,
            dl=self._dl,
            request=request,
            label="TerminateEmbargoOnCaseBT",
            trigger_activity=self._trigger_activity,
            wire_render_port=self._wire_render_port,
            sync_port=self._sync_port,
        )
