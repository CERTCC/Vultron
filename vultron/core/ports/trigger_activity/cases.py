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


"""TriggerCasesPort: the cases part of
:class:`~vultron.core.ports.trigger_activity.TriggerActivityPort`.

VulnerabilityCase creation, engagement, closure and announcement.
"""

from datetime import datetime
from typing import Protocol

from vultron.core.models.events.base import MessageSemantics


class TriggerCasesPort(Protocol):
    """VulnerabilityCase creation, engagement, closure and announcement."""

    def create_case(
        self,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        id_: str | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist a ``Create(VulnerabilityCase)`` activity.

        ``id_`` allows callers to supply a deterministic ID for idempotency.

        Returns ``(activity_id, activity_dict)``.
        """
        ...

    def close_case(
        self,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist a ``Leave(VulnerabilityCase)`` close-case activity.

        Per ADR-0021 CLP-10-027: routes the activity to the Case Actor so the
        CaseActor can commit a canonical ledger entry.
        Returns ``(activity_id, activity_dict)``.
        """
        ...

    def engage_case(
        self,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist an ``Accept(VulnerabilityCase)`` engage activity.

        Returns ``(activity_id, activity_dict)``.
        """
        ...

    def defer_case(
        self,
        case_id: str,
        actor: str,
        to: list[str] | None = None,
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist a ``TentativeReject(VulnerabilityCase)`` activity.

        Returns ``(activity_id, activity_dict)``.
        """
        ...

    def add_object_to_case_semantics(
        self,
        object_id: str,
        case_id: str,
        *,
        at: datetime,
    ) -> MessageSemantics:
        """Return what a receiver would read ``Add(object)[target=VulnerabilityCase]`` as.

        Classifies the ``Add`` that :meth:`add_object_to_case` would build
        for the stored object against the receive-side patterns, without
        persisting it.  The add-object trigger asks this
        before its tree runs so it can refuse an object the CASE_MANAGER
        could not route, and the answer names the ledger ``semantic_type`` the
        CASE_MANAGER's commit of the ``Add`` will carry (TRIG-10-001,
        SYNC-11-002).

        Raises:
            VultronNotFoundError: when the case or the object is not stored.
            VultronActivityConstructionError: when the object has no wire
                representation or cannot be carried in an ``Add``.
            VultronValidationError: when no receive-side pattern routes the
                ``Add`` as an addition to the case, or when the object is of
                a type whose addition the protocol carries by its own flow
                (``EmbargoEvent``, ``CaseParticipant``, ``CaseStatus``).
        """
        ...

    def add_object_to_case(
        self,
        actor: str,
        object_id: str,
        case_id: str,
        to: list[str],
        *,
        at: datetime,
    ) -> tuple[str, str]:
        """Create and persist an ``Add(object)[target=VulnerabilityCase]`` activity
        addressed to *to*.

        *to* is the CASE_MANAGER alone: the ``Add`` is a participant asking
        the case to take the object (PCR-08-005).

        Returns ``(activity_id, activity_dict)``.
        """
        ...

    def announce_vulnerability_case(
        self,
        case_id: str,
        actor: str,
        context_id: str,
        to: list[str],
        *,
        in_reply_to: str | None,
        at: datetime,
        id_: str | None = None,
    ) -> str:
        """Create and persist an ``Announce(VulnerabilityCase)`` activity.

        Sent by the case owner to a newly accepted participant after their
        embargo consent is resolved (MV-10-003).  The full case object is
        sent inline so the recipient can seed their local DataLayer.
        *in_reply_to* names the received act the copy follows from, such as
        the joiner's ``Accept`` or a position statement it answers, or the
        act that started the run's thread; ``None`` only when the copy starts
        it (RF-08-005, ADR-0204).  *id_*, when given, is the activity's
        id: a sender that announces one update to several participants
        derives one for each (ADR-0232, ID-04-004).

        Returns the activity ID.
        """
        ...
