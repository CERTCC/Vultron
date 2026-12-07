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
"""Trigger use case for an author's product status (CM-37-007).

``add-product-status`` (:class:`SvcAddProductStatusUseCase`) states this
actor's status of a vendor's product for one of the case's vulnerability
items, and sends it to the case's CASE_MANAGER alone, which admits it whole
or refuses it whole.  A status the CASE_MANAGER would refuse is refused by a
lookup at the front of the trigger's tree, before anything is sent, on the
same checks (RSH-09, BT-25-009).

No HTTP framework imports permitted here.
"""

import json
import logging
from typing import cast

import py_trees.behaviour

from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import STATED_PRODUCT_STATUS
from vultron.core.behaviors.case.nodes.product_status_lookup import (
    RequireAdmissibleProductStatusNode,
)
from vultron.core.behaviors.sender.send_tree import sender_side_bt
from vultron.core.models.product_status import ProductStatus
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase
from vultron.core.use_cases.triggers.requests import (
    AddProductStatusTriggerRequest,
)
from vultron.errors import VultronValidationError

logger = logging.getLogger(__name__)


class SvcAddProductStatusUseCase(SvcActivityTriggerBase):
    """State a product status and send it to the CASE_MANAGER (CM-37-007).

    Sends ``Add(ProductStatus)[target=CaseParticipant]``, the status in
    full, authored by this actor, with the vendor's participant record as
    its target and the case as its ``context``, to the case's CASE_MANAGER
    only (PCR-08-001).  The sender changes nothing on its own replica: an
    admitted status reaches it from the ledger (CM-23-016).  A status that
    breaks a rule of its CSAF format (CM-37-004, CM-37-005) is refused before
    the tree runs, from the request alone; one the CASE_MANAGER would refuse
    is refused by :class:`RequireAdmissibleProductStatusNode`, after the
    actor and case lookups, before anything is sent.
    """

    def _prepare(self) -> None:
        request = cast(AddProductStatusTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._case_id = request.case_id
        self._participant_id = request.participant_id
        try:
            status = ProductStatus(
                attributed_to=self._actor_id,
                context=self._case_id,
                product=request.product_id,
                vulnerability_item=request.vulnerability_item_id,
                product_status=list(request.product_status),
                remediations=list(request.remediations),
                flags=list(request.flags),
                published=self._at,
                updated=self._at,
            )
        except ValueError as exc:
            raise VultronValidationError(
                f"the product status is not a valid CSAF statement: {exc}"
            ) from exc
        self._status = status

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [
            *self._case_trigger_lookups(),
            with_act_keys(
                self._seeded_with_case(
                    RequireAdmissibleProductStatusNode(self._result_out)
                ),
                {STATED_PRODUCT_STATUS: self._status},
            ),
        ]

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        def _build_activities(case_manager_id: str) -> list[str]:
            activity_id, activity_blob = (
                self._factory.add_product_status_to_participant(
                    self._status,
                    self._participant_id,
                    self._case_id,
                    self._actor_id,
                    [case_manager_id],
                    at=self._at,
                )
            )
            self._captured["activity"] = json.loads(activity_blob)
            return [activity_id]

        # The Add goes to the CASE_MANAGER or nowhere (PCR-08-011): the tree
        # fails before anything is built when the case names none.
        return sender_side_bt(
            case_id=self._case_id, activity_builder=_build_activities
        )

    def _handle_result(self) -> None:
        logger.info(
            "Actor '%s' stated product status '%s' of product '%s' for"
            " vulnerability item '%s' on participant record '%s' of case"
            " '%s' (CM-37-007)",
            self._actor_id,
            self._status.id_,
            self._status.product,
            self._status.vulnerability_item,
            self._participant_id,
            self._case_id,
        )


__all__ = ["SvcAddProductStatusUseCase"]
