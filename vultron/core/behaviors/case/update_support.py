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

"""Shared helpers for announcing a case update to the participants."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, cast

from vultron.core.models.case import VulnerabilityCase
from vultron.core.participants.recipients import (
    case_content_recipients,
    inert_participants,
)
from vultron.core.ports.case_outbox import CaseOutboxPersistence
from vultron.core.ports.case_persistence import CasePersistence

if TYPE_CHECKING:
    from vultron.core.ports.trigger_activity import TriggerActivityPort

logger = logging.getLogger(__name__)


def find_excluded_actor_ids(
    case: VulnerabilityCase, dl: CasePersistence
) -> set[str]:
    """Return the participants a case-update broadcast leaves out.

    Delegates to the shared selection (CM-10-007): the roster less the
    participants sent case content — the inert ones (CM-10-004) and those at
    RM ``CLOSED`` (CM-23-004).  Kept as its own step so the calling tree can
    report whom it withheld the broadcast from; :func:`broadcast_case_update`
    applies the active check itself whatever this returns.
    """
    excluded = inert_participants(case, dl)
    if excluded:
        # One line per broadcast, not per participant: an inert participant
        # is routine under ADR-0213, but whom an update skipped is worth
        # one operator-visible line.
        logger.info(
            "case_update_broadcast: %d participant(s) not sent content on case '%s'"
            " (not joined, not a signatory to the active embargo, or at"
            " RM.CLOSED) — case update will not be broadcast to them"
            " (CM-10-004, CM-23-004): %s",
            len(excluded),
            case.id_,
            ", ".join(sorted(excluded)),
        )
    return excluded


def broadcast_case_update(
    dl: CasePersistence,
    case_id: str,
    case: VulnerabilityCase,
    actor_id: str,
    trigger_activity: TriggerActivityPort,
    excluded_actor_ids: set[str] | None = None,
    *,
    in_reply_to: str | None,
    at: datetime,
) -> None:
    """Create and queue an ``Announce`` for a case update (CM-06-001).

    Args:
        dl: The broadcasting actor's own DataLayer.
        case_id: The case whose update is being announced.
        case: The updated case object to announce.
        actor_id: The broadcasting actor. The caller MUST already have
            established that this actor holds ``CVDRole.CASE_MANAGER`` for the
            case — see ``create_engage_case_tree``, which places the calling
            node in the factory's CASE_MANAGER-gated ``manager_effects``.
        trigger_activity: The port that builds, persists, and seals the
            ``Announce(VulnerabilityCase)``.  Core used to construct the
            activity itself; routing it through the adapter is what lets the
            outbox deliver the sealed body rather than a re-read (VM-08-003).
        excluded_actor_ids: Further participants to omit.  The active check
            (CM-10-004) is applied regardless: recipients come from the shared
            selection (CM-10-007).
        in_reply_to: The act the update follows in its thread, which the
            ``Announce`` names (RF-08-005, CM-24-023).

    This used to resolve the announcing identity itself, via a scan for a
    ``Service`` whose ``context`` matched *case_id*, and then enqueue against
    that id. Two problems: it was a second, weaker mechanism for an authority
    the ``CASE_MANAGER`` role already expresses (the role holder may be any
    Actor type, not necessarily a ``Service``), and it enqueued under an id
    that was not necessarily the store it had just written the activity to.
    A shared pool hid the mismatch; per-actor stores do not. The authority is
    now a role gate in the tree, so the executing actor *is* the announcer and
    both halves of the emit land in one store (ADR-0073, CLP-09 precedent).
    """
    participant_ids = case_content_recipients(
        case, dl, excluding=excluded_actor_ids or set()
    )
    if not participant_ids:
        logger.debug(
            "case_update_broadcast: no eligible participants in case '%s' — skipping broadcast",
            case_id,
        )
        return

    broadcast_id = trigger_activity.announce_vulnerability_case(
        case_id=case_id,
        actor=actor_id,
        context_id=case_id,
        to=participant_ids,
        in_reply_to=in_reply_to,
        at=at,
    )
    cast(CaseOutboxPersistence, dl).outbox_append(broadcast_id)
    logger.info(
        "case_update_broadcast: CaseActor '%s' broadcast Announce for case '%s' to %d participants (CM-06-001)",
        actor_id,
        case_id,
        len(participant_ids),
    )
