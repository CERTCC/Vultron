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

"""Payload-snapshot extraction for :class:`CommitCaseLedgerEntryNode`.

A received entry records the received JSON verbatim: the evidence the parser
sealed (VM-08-002), carried onto the dispatched event at the parse edge
(CLP-07-011, ADR-0107).  Nothing here drops, re-dumps, inlines, patches or
merges a field, so a replica holds what the sender sent, byte for byte, and
an object it was sent by id alone is dereferenced, not filled in from this
receiver's store (CLP-07-006).

The one exception is a :class:`LedgerObjectFill`: a field the received
object leaves out, whose omission the protocol gives a meaning the
CASE_MANAGER records.  The only such field is a participant status's tracking
IDs, whose omission means "no change", so the CASE_MANAGER records the
participant's previous set (CM-35-004, RSH-09-010).  A fill sets only keys
the object lacks, so nothing the sender sent is changed.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from vultron.core.models.events.base import VultronEvent
from vultron.errors import VultronWiringError

#: The blackboard key a :class:`LedgerObjectFill` is published under.
LEDGER_OBJECT_FILL_KEY = "ledger_object_fill"


@dataclass(frozen=True)
class LedgerObjectFill:
    """Fields the CASE_MANAGER records for a received object that omits them.

    Published under :data:`LEDGER_OBJECT_FILL_KEY` by a node that decides
    what an omission means, and applied by ``CommitCaseLedgerEntryNode`` to
    the entry of :attr:`activity_id` alone.  :attr:`object_fields` maps each
    AS2 key to its value in the wire form, rendered through
    ``WireRenderPort`` (ARCH-20-001).
    """

    activity_id: str
    object_fields: Mapping[str, Any]

    def filled(
        self, snapshot: dict[str, Any], activity_id: str
    ) -> dict[str, Any]:
        """*snapshot*, of *activity_id*, with the fields set where absent.

        A snapshot of another activity, or whose ``object`` is not inline,
        is returned as it is.  A key the object already holds is never
        replaced, so only an omission is filled (RSH-09-010).
        """
        if activity_id != self.activity_id:
            return snapshot
        obj = snapshot.get("object")
        if not isinstance(obj, dict):
            return snapshot
        missing = {k: v for k, v in self.object_fields.items() if k not in obj}
        if not missing:
            return snapshot
        return {**snapshot, "object": {**obj, **missing}}


def _extract_payload_snapshot(activity: Any) -> dict[str, Any]:
    """The received body *activity* was extracted from, unchanged.

    Args:
        activity: The received event on the blackboard.

    Raises:
        VultronWiringError: When *activity* is not a received event, or carries
            no received evidence.  Either is a composition fault, not the
            sender's: a received tree runs on the event its delivery produced
            (ARCH-15-001, ADR-0095).
    """
    if not isinstance(activity, VultronEvent):
        raise VultronWiringError(
            f"{type(activity).__name__} is not a received event, so there is"
            " no received body to record as the ledger payload snapshot"
            " (ARCH-15-001)"
        )
    return activity.received_body()


def carries_no_received_body(activity: Any) -> bool:
    """True for a received event routed without received evidence.

    A resend of the held body of an activity still deferred is routed so
    (VM-08-010, IE-10-001): the copy routed is the held one, not this
    delivery, so there is nothing new to record.  The archived copy routed
    for a resend of an archived activity carries the archived body and is
    not one.
    """
    return isinstance(activity, VultronEvent) and (
        activity.received_evidence is None
    )


def unrecordable_resend_reason(activity_id: str, case_id: str) -> str:
    """Why a resend with no received body is refused, not recorded.

    Its first delivery was archived but never recorded (a guard refused it),
    and the resend carries no body to record in its place (VM-08-010).
    """
    return (
        f"activity '{activity_id}' is a resend of an activity this receiver"
        f" archived but never recorded for case '{case_id}', and it carries"
        " no received body to record (VM-08-002, IE-10-001)"
    )
