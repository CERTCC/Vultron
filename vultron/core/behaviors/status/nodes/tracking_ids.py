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

"""The CASE_MANAGER's fill of a received status's omitted tracking IDs.

A received ``ParticipantStatus`` whose wire form has no tracking-ID key keeps
the participant's previous set: the omission means "no change" (CM-35-004).
The CASE_MANAGER records what the omission means, the one difference
RSH-09-010 allows between the status received and the status recorded, so
the ledger shows the participant the set the case holds for it.  A replica
copies the recorded set and fills nothing.

Two nodes share one decision:

- :class:`ResolveOmittedTrackingIdsNode` decides it before the commit and
  publishes a :class:`TrackingIdsFill`, which ``CommitCaseLedgerEntryNode``
  sets on the entry's ``payload_snapshot`` object.
- :class:`RecordFilledTrackingIdsNode` stores the status with the same set,
  among the CASE_MANAGER's effects, before the status is appended.

A status that carries the key, ``[]`` included, is recorded as sent
(CM-35-005).
"""

from dataclasses import dataclass

from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.case.nodes.ledger_payload import (
    LEDGER_OBJECT_FILL_KEY,
    LedgerObjectFill,
)
from vultron.core.behaviors.helpers import DataLayerActionWithPorts
from vultron.core.behaviors.node_logger import fail_with_fault
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.events.base import VultronEvent
from vultron.core.models.events.status import (
    AddParticipantStatusToParticipantReceivedEvent,
)
from vultron.core.models.participant_status import (
    ParticipantStatus,
    carried_tracking_ids,
)
from vultron.core.models.wire_keys import input_keys, wire_key


@dataclass(frozen=True)
class TrackingIdsFill(LedgerObjectFill):
    """The tracking IDs the CASE_MANAGER records for a status that omits them.

    ``object_fields`` holds the set in its wire form, for the ledger entry,
    and ``status`` is the received status holding the same set, for the
    store.
    """

    status: ParticipantStatus


def omits_tracking_ids(event: VultronEvent) -> bool:
    """Whether *event*'s received status names no tracking IDs at all.

    Read off the received body, not the parsed status, whose default empty
    list cannot tell an omitted key from a sent ``[]`` (CM-35-004,
    CM-35-005).  An ``object`` that is not inline omits nothing: there is no
    wire form of the status to read.
    """
    obj = event.received_body().get("object")
    if not isinstance(obj, dict):
        return False
    return not any(
        key in obj for key in input_keys(ParticipantStatus, "tracking_ids")
    )


class ResolveOmittedTrackingIdsNode(DataLayerActionWithPorts):
    """Decide the tracking IDs to record for a status that omits them.

    Runs at the CASE_MANAGER before the commit.  When the received status's
    wire form has no tracking-ID key, publishes a :class:`TrackingIdsFill`
    holding the previous set of the participant whose history the ``Add``
    targets (CM-35-004); otherwise publishes ``None``.  The status and the
    participant are the received event's own.  It reads only, and writes
    nothing to the DataLayer.

    Returns ``FAILURE``, as a fault, when the event is not an
    ``Add(ParticipantStatus)`` carrying its status inline, or the
    participant record is missing, which the target door refuses first
    (HP-08-014).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=True),
    }
    OUTPUT_PORTS: dict[str, PortInformation] = {
        LEDGER_OBJECT_FILL_KEY: PortInformation(
            data_type=object, required=False
        ),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.activity: object | None = None

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            "activity": "/activity",
            LEDGER_OBJECT_FILL_KEY: f"/{LEDGER_OBJECT_FILL_KEY}",
        }

    def initialise(self) -> None:
        super().initialise()
        self.activity = self._try_get_input("activity")

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        self._set_output(LEDGER_OBJECT_FILL_KEY, None)
        event = self.activity
        if not isinstance(
            event, AddParticipantStatusToParticipantReceivedEvent
        ):
            return fail_with_fault(
                self, "no received Add(ParticipantStatus) on the blackboard"
            )
        if not omits_tracking_ids(event):
            return Status.SUCCESS
        status = event.status
        if not isinstance(status, ParticipantStatus):
            return fail_with_fault(
                self,
                f"activity '{event.activity_id}' carries no inline"
                " ParticipantStatus to fill the tracking IDs of",
            )
        participant_id = event.participant_id
        participant = (
            self.datalayer.read(participant_id) if participant_id else None
        )
        if not isinstance(participant, CaseParticipant):
            return fail_with_fault(
                self, f"participant '{participant_id}' not found"
            )

        tracking_ids = carried_tracking_ids(participant.participant_status)
        filled = status.model_copy(update={"tracking_ids": tracking_ids})
        key = wire_key("tracking_ids", ParticipantStatus)
        rendered = self._require_wire_render_port().render(filled)
        self._set_output(
            LEDGER_OBJECT_FILL_KEY,
            TrackingIdsFill(
                activity_id=event.activity_id,
                object_fields={key: rendered[key]},
                status=filled,
            ),
        )
        self.logger.debug(
            "%s: status '%s' names no tracking IDs; recording participant"
            " '%s''s previous set of %d (CM-35-004)",
            self.name,
            status.id_,
            participant_id,
            len(tracking_ids),
        )
        return Status.SUCCESS


class RecordFilledTrackingIdsNode(DataLayerActionWithPorts, StateWriteCapable):
    """Store the received status with the tracking IDs the fill decided.

    Runs at the CASE_MANAGER after the commit and before the status is
    appended, so the stored status holds the set the ledger entry records
    (CM-35-004).  With no :class:`TrackingIdsFill` on the blackboard, the
    status was sent with its tracking IDs, and nothing is written.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        LEDGER_OBJECT_FILL_KEY: PortInformation(
            data_type=object, required=False
        ),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.fill: object = None

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {LEDGER_OBJECT_FILL_KEY: f"/{LEDGER_OBJECT_FILL_KEY}"}

    def initialise(self) -> None:
        super().initialise()
        self.fill = self._try_get_input(LEDGER_OBJECT_FILL_KEY)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        fill = self.fill
        if not isinstance(fill, TrackingIdsFill):
            return Status.SUCCESS
        self.datalayer.save(fill.status)
        self.logger.debug(
            "%s: stored status '%s' with its participant's previous tracking"
            " IDs (CM-35-004)",
            self.name,
            fill.status.id_,
        )
        return Status.SUCCESS
