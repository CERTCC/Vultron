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
"""Received use case for an authored product status (CM-37-003).

At the CASE_MANAGER,
:class:`AddProductStatusToParticipantReceivedUseCase`
(``Add(ProductStatus)[target=CaseParticipant]``) admits the status whole or
refuses it whole, as a participant status is (RSH-09-001, RSH-09-002).
"""

from typing import TYPE_CHECKING, ClassVar

from vultron.core.behaviors.case.add_product_status_tree import (
    create_add_product_status_received_tree,
)
from vultron.core.behaviors.case.intake_only_received_tree import (
    create_incomplete_activity_received_tree,
)
from vultron.core.behaviors.case.received_run import run_received_tree
from vultron.core.behaviors.sender_entitlement import (
    SenderEntitlementKind,
    SenderRule,
)
from vultron.core.models.events.case import (
    AddProductStatusToParticipantReceivedEvent,
)
from vultron.core.models.use_case_result import HandlerResult
from vultron.core.ports.case_persistence import CasePersistence

if TYPE_CHECKING:
    from vultron.core.ports.sync_activity import SyncActivityPort
    from vultron.core.ports.trigger_activity import TriggerActivityPort
    from vultron.core.ports.wire_render import WireRenderPort


class AddProductStatusToParticipantReceivedUseCase:
    """The CASE_MANAGER received an author's product status (CM-37-003).

    An active participant may state the status of any vendor's product; the
    CASE_MANAGER or the Case Owner may also state one for a vendor that is
    not active, which the tree's admission check decides (CM-37-003).  The
    sender rule names all three, so anyone else is refused before anything
    is written (HP-01-006); a participant of the case that has not left it
    is sent the refusal notice, anyone else nothing (CLP-05-006,
    CLP-05-010).  It is sent to the CASE_MANAGER alone: a replica takes
    product statuses from the ledger (PCR-03-001).
    """

    sender_entitlement: ClassVar[SenderRule] = SenderRule.at_case_manager_only(
        SenderEntitlementKind.ACTIVE_PARTICIPANT,
        SenderEntitlementKind.CASE_MANAGER,
        SenderEntitlementKind.CASE_OWNER,
    )

    def __init__(
        self,
        dl: CasePersistence,
        request: AddProductStatusToParticipantReceivedEvent,
        trigger_activity: TriggerActivityPort | None = None,
        *,
        sync_port: SyncActivityPort,
        wire_render_port: WireRenderPort,
    ) -> None:
        self._dl = dl
        self._request = request
        self._trigger_activity = trigger_activity
        self._sync_port = sync_port
        self._wire_render_port = wire_render_port

    def execute(self) -> HandlerResult:
        request = self._request
        case_id = request.case_id
        # An Add missing its case, its target record or its status in full
        # gets the incomplete-activity tree, whose guard refuses it
        # (CLP-10-018, CS-08-002).
        if (
            case_id is None
            or not request.participant_id
            or request.status is None
        ):
            tree = create_incomplete_activity_received_tree(
                "AddProductStatusToParticipantBT",
                "Add(ProductStatus) names no case, no participant record"
                " target or no product status in full (CM-37-003)",
            )
        else:
            tree = create_add_product_status_received_tree(
                case_id=case_id,
                sender_id=request.actor_id,
                sender_rule=self.sender_entitlement,
            )
        return run_received_tree(
            tree,
            dl=self._dl,
            request=request,
            label="AddProductStatusToParticipantBT",
            trigger_activity=self._trigger_activity,
            sync_port=self._sync_port,
            wire_render_port=self._wire_render_port,
        )


__all__ = ["AddProductStatusToParticipantReceivedUseCase"]
