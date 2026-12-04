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

"""Effect node: store a received object the receiver's tree has admitted.

Intake records the *activity* (CLP-10-017); this node writes the core record
from the copy the event carries.  Its users are pre-case intake (the report
and the ``Offer`` of a submitted report) and the recorded ownership-transfer
``Offer``.  It is not for a case record a ``Create(X)`` introduces: a change to
the case file needs its own committed entry (CLP-07-013).

The node reports what it did through :attr:`outcome` so the handler reports
``APPLIED`` / ``SKIPPED`` (HP-01-014) without inspecting the DataLayer
(ADR-0111).  The store itself is
:func:`~vultron.core.services.idempotent_store.idempotent_store`, the one
implementation of idempotent store (CS-22-001).
"""

from py_trees.common import Status

from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.models.events.base import VultronEvent
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.use_case_result import HandlerResult
from vultron.core.services.idempotent_store import idempotent_store


class StoreReceivedObjectNode(DataLayerActionWithPorts):
    """Idempotently store a received domain object.

    ``SUCCESS`` whenever the store ran, whatever it decided: a missing or
    already-held object is a benign no-op, not a failure.  ``FAILURE`` only
    when the DataLayer is unavailable (ARCH-15-001).  An unexpected storage
    error propagates to the bridge, which classifies it as an internal error.

    The id of the activity that carried the object, which a missing object's
    warning names, is the received event's on ``/activity`` (BT-05-003).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=False),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"activity": "/activity"}

    def __init__(
        self,
        type_key: str | None,
        id_key: str | None,
        obj: PersistableModel | None,
        label: str,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.type_key = type_key
        self.id_key = id_key
        self.obj = obj
        self.label = label
        self.outcome: HandlerResult | None = None

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        event = self._try_get_input("activity")
        self.outcome = idempotent_store(
            self.datalayer,
            self.type_key,
            self.id_key,
            self.obj,
            self.label,
            event.activity_id if isinstance(event, VultronEvent) else None,
        )
        return Status.SUCCESS
