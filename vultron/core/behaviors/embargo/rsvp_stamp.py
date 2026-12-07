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

"""The CASE_MANAGER's RSVP-deadline stamp on an embargo Invite it sends.

Every embargo Invite the CASE_MANAGER sends — each relayed revision
(EP-09-002) and the EMB-17-003 re-invite of a stale signatory — carries the
deadline its addressee must answer by, so the ask carries its own deadline
(ASK-03-004).  The manager sets it as the Invite's ``published`` plus its
configured ``default_rsvp_window``, floored at ``min_rsvp_window`` (EP-07-002)
and capped at the embargo's own end (EP-07-006): CM-28-012.  The same value
is what the manager records against the invitee at commit and what each
replica records from the committed entry (CM-28-023), so nothing downstream
re-derives it.
"""

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from pydantic import ConfigDict

from vultron.config.actor import ActorConfig
from vultron.core.models._helpers import (
    parse_published,
    timestamp_serializer,
)
from vultron.core.models.base import ValidatedAssignmentMixin
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.rsvp_deadline import resolve_rsvp_deadline
from vultron.core.models.wire_keys import wire_key
from vultron.core.ports.case_persistence import CasePersistence
from vultron.errors import VultronOwnRecordMissingError


def invite_rsvp_deadline(invite: Mapping[str, Any]) -> datetime | None:
    """The RSVP deadline (``endTime``) a relayed Invite's wire body carries.

    The relay and its ledger replay both read it from the same sealed body,
    so the invitee's record takes the same deadline in every store
    (CM-28-013, EP-09-007).
    """
    return parse_published(invite.get(wire_key("end_time")))


class InviteRsvpStamp(ValidatedAssignmentMixin):
    """The instants an outgoing embargo Invite is stamped with.

    The Invite's ``published``, which the window is measured from
    (EP-07-001, EP-07-002), is the sending act's instant the caller passes
    the factory as ``at``; the stamp does not carry it again.

    Attributes:
        rsvp_deadline: The Invite's ``endTime`` (CM-28-012).
        min_rsvp_window: The configured floor the activity factory checks
            ``rsvp_deadline`` against, so sender and receiver measure the
            same window (EP-07-002).
    """

    model_config = ConfigDict(frozen=True)

    rsvp_deadline: datetime
    _serialize_rsvp_stamp_times = timestamp_serializer("rsvp_deadline")
    min_rsvp_window: timedelta


def stamp_invite_rsvp_deadline(
    dl: CasePersistence,
    embargo_id: str,
    published: datetime,
    actor_config: ActorConfig | None = None,
) -> InviteRsvpStamp:
    """Compute the RSVP deadline for an Invite to *embargo_id*.

    Args:
        dl: The sender's store; the invited embargo is read from it.
        embargo_id: The embargo the Invite proposes.
        published: The sending act's instant (ADR-0176), which becomes the
            Invite's ``published``.
        actor_config: The sender's configuration; ``None`` applies the
            ``ActorConfig`` defaults.

    Raises:
        VultronOwnRecordMissingError: If the store holds no ``EmbargoEvent`` for
            *embargo_id* — the Invite would have nothing to stamp against.
    """
    embargo = dl.read(embargo_id)
    if not isinstance(embargo, EmbargoEvent):
        raise VultronOwnRecordMissingError("EmbargoEvent", embargo_id)
    return stamp_rsvp_deadline(embargo.end_time, published, actor_config)


def stamp_rsvp_deadline(
    embargo_end: datetime | None,
    published: datetime,
    actor_config: ActorConfig | None = None,
) -> InviteRsvpStamp:
    """Compute the RSVP deadline for an Invite sent at *published*.

    The one place the window rule lives (CM-28-012): ``published`` plus the
    configured ``default_rsvp_window``, floored at ``min_rsvp_window`` and
    capped at *embargo_end* when there is one (EP-07-002, EP-07-006).  An
    embargo Invite passes its embargo's end; a stub Invite passes the active
    embargo's end, or ``None`` when no embargo is active (CM-11-014).

    Args:
        embargo_end: The ``end_time`` of the embargo that caps the deadline,
            or ``None`` for no cap.
        published: The sending act's instant (ADR-0176), which becomes the
            Invite's ``published``; every Invite one act sends shares it,
            and so shares its deadline.
        actor_config: The sender's configuration; ``None`` applies the
            ``ActorConfig`` defaults.
    """
    config = actor_config if actor_config is not None else ActorConfig()
    deadline = resolve_rsvp_deadline(
        requested=None,
        published=published,
        embargo_end=embargo_end,
        min_window=config.min_rsvp_window,
        default_window=config.default_rsvp_window,
    )
    return InviteRsvpStamp(
        rsvp_deadline=deadline.effective,
        min_rsvp_window=config.min_rsvp_window,
    )


__all__ = [
    "InviteRsvpStamp",
    "invite_rsvp_deadline",
    "stamp_invite_rsvp_deadline",
    "stamp_rsvp_deadline",
]
