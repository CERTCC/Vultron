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
"""BT nodes for a product status the CASE_MANAGER receives (CM-37-003).

- :class:`CheckProductStatusAdmissibleNode` — the precondition guard that
  admits the received status whole or refuses it whole, naming every
  failed check (RSH-09-001, RSH-09-002, RSH-09-011).
- :class:`AppendProductStatusNode` — the CASE_MANAGER's write once the
  ``Add`` is committed: the status joins the vendor's record, beside every
  other author's (CM-37-002).

Each reads the case from ``/case_id`` (BTND-01-008) and the status, its
target record and its sender from the received ``Add`` on ``/activity``.
"""

from typing import Any

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
)
from vultron.core.behaviors.helpers.latched_ids import LatchedId
from vultron.core.behaviors.idempotency import DeclaredRefusalMixin
from vultron.core.behaviors.node_logger import fail_with_reason
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models.product_status import ProductStatus
from vultron.core.services.case_product_statuses import (
    attach_product_status,
    holds_product_status,
    product_status_refusals,
)
from vultron.errors import VultronWiringError


class _ReceivedProductStatusMixin:
    """Read ``/case_id``, and the received ``Add``'s status, target and sender.

    Mix it in, with :class:`ReceivedRequestInputMixin`, before the node's
    ports base.  Everything is read in ``initialise()`` and kept; a run
    that carries no status, target record or sender is a wiring error: the
    use case builds the incomplete-activity tree for an ``Add`` missing
    either (BT-25-008).
    """

    # Annotation only, as in ``ReceivedRequestInputMixin``.
    INPUT_PORTS: dict[str, Any]
    name: str
    #: Latched in ``initialise()``; each raises when read before then.
    case_id: LatchedId = LatchedId()
    participant_id: LatchedId = LatchedId()
    sender_id: LatchedId = LatchedId()
    status_obj: ProductStatus | None = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        cls.INPUT_PORTS = {**cls.INPUT_PORTS, **act_key_ports(CASE_ID)}
        super().__init_subclass__(**kwargs)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        remappings = dict(super()._domain_port_remappings())  # type: ignore[misc]
        remappings.update(act_key_remappings(CASE_ID))
        return remappings

    def initialise(self) -> None:
        super().initialise()  # type: ignore[misc]
        self.case_id = act_value(self, CASE_ID, str)  # type: ignore[arg-type]
        received = self._received  # type: ignore[attr-defined]
        status = getattr(received, "status", None)
        participant_id = getattr(received, "participant_id", None)
        sender_id = self._received_sender_id()  # type: ignore[attr-defined]
        if (
            not isinstance(status, ProductStatus)
            or not isinstance(participant_id, str)
            or not participant_id
            or sender_id is None
        ):
            raise VultronWiringError(
                f"{type(self).__name__}: the run carries no product status,"
                " target participant record or sender (BT-25-008)"
            )
        self.status_obj = status
        self.participant_id = participant_id
        self.sender_id = sender_id


class CheckProductStatusAdmissibleNode(
    DeclaredRefusalMixin,
    _ReceivedProductStatusMixin,
    ReceivedRequestInputMixin,
    DataLayerConditionWithPorts,
):
    """Admit the received product status whole, or refuse it whole (CM-37-003).

    Read-only precondition guard, run before the commit (CLP-10-006).  It
    applies every check of
    :func:`~vultron.core.services.case_product_statuses.product_status_refusals`:
    the sender's standing, its authorship, the case, the target holding
    VENDOR, the product held on that record, no other status held there
    under the same id, and the vulnerability item held by the case.  None
    judges whether the status is true.

    Returns:
        SUCCESS when every check passes.

        FAILURE when any refuses it: a refusal it declares, whose reason
        names every failed check and becomes the refusal notice's reason
        (RSH-09-002, RSH-09-011, CLP-05-001), so nothing is committed or
        appended.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        assert self.status_obj is not None  # read in initialise()
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        refusals = product_status_refusals(
            self.datalayer,
            case,
            self.status_obj,
            self.participant_id,
            self.sender_id,
        )
        if not refusals:
            return Status.SUCCESS
        # A fact at DEBUG; the received runner logs the refusal (SL-03-003).
        fail_with_reason(
            self,
            f"ProductStatus '{self.status_obj.id_}' refused for participant"
            f" '{self.participant_id}': " + "; ".join(refusals),
        )
        return self._refuse(
            f"ProductStatus refused (CM-37-003): {self.feedback_message}"
        )


class AppendProductStatusNode(
    _ReceivedProductStatusMixin,
    ReceivedRequestInputMixin,
    DataLayerActionWithPorts,
    StateWriteCapable,
):
    """Append the admitted product status to the vendor's record (CM-37-002).

    Runs at the CASE_MANAGER after the received ``Add`` is committed, as the
    change that entry states (CLP-07-013).  The status is appended after
    every status the record holds, so it is its author's current one for
    its product and vulnerability item, and no other author's status
    changes.  A status the record already holds is left alone.

    Returns:
        SUCCESS when the status is on the record.

        FAILURE when the record cannot take it, which the guard before it
        rules out; the act then rolls back (CLP-07-015).
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        assert self.status_obj is not None  # read in initialise()
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        if attach_product_status(
            self.datalayer, case, self.participant_id, self.status_obj
        ):
            self.logger.info(
                "%s: appended %s's product status '%s' of product '%s' for"
                " vulnerability item '%s' to participant record '%s' of case"
                " '%s' (CM-37-002)",
                self.name,
                self.status_obj.attributed_to,
                self.status_obj.id_,
                self.status_obj.product,
                self.status_obj.vulnerability_item,
                self.participant_id,
                self.case_id,
            )
            return Status.SUCCESS
        if holds_product_status(
            self.datalayer, case, self.participant_id, self.status_obj.id_
        ):
            self.logger.debug(
                "%s: participant record '%s' already holds product status"
                " '%s' — idempotent no-op",
                self.name,
                self.participant_id,
                self.status_obj.id_,
            )
            return Status.SUCCESS
        return fail_with_reason(
            self,
            f"participant record '{self.participant_id}' of case"
            f" '{self.case_id}' cannot hold product status"
            f" '{self.status_obj.id_}' (CM-37-006)",
        )
