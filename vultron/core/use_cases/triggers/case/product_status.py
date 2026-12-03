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
or refuses it whole.  A status the CASE_MANAGER would refuse is refused
here, before anything is built, on the same checks (RSH-09).

No HTTP framework imports permitted here.
"""

import json
import logging
from typing import cast

import py_trees.behaviour

from vultron.core.behaviors.sender.send_tree import sender_side_bt
from vultron.core.models.product_status import ProductStatus
from vultron.core.services.case_product_statuses import (
    product_status_refusals,
)
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase
from vultron.core.use_cases.triggers._helpers import (
    resolve_actor,
    resolve_case,
)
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
    breaks a rule of its CSAF format (CM-37-004, CM-37-005), or that the
    CASE_MANAGER would refuse, is refused before anything is built.
    """

    def _prepare(self) -> None:
        request = cast(AddProductStatusTriggerRequest, self._request)
        self._actor_id = resolve_actor(request.actor_id, self._dl).id_
        case = resolve_case(request.case_id, self._dl)
        self._case_id = case.id_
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
        refusals = product_status_refusals(
            self._dl, case, status, self._participant_id, self._actor_id
        )
        if refusals:
            raise VultronValidationError(
                f"the CASE_MANAGER of case '{self._case_id}' would refuse"
                f" product status '{status.id_}': " + "; ".join(refusals)
            )
        self._status = status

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
