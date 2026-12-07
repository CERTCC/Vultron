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

from vultron.core.models.case import VulnerabilityCase
from vultron.core.participants.recipients import inert_participants
from vultron.core.ports.case_persistence import CasePersistence

logger = logging.getLogger(__name__)


def find_excluded_actor_ids(
    case: VulnerabilityCase, dl: CasePersistence
) -> set[str]:
    """Return the participants a case-update broadcast leaves out.

    Delegates to the shared selection (CM-10-007): the roster less the
    participants sent case content — the inert ones (CM-10-004) and those at
    RM ``CLOSED`` (CM-23-004).  Kept as its own step so the calling tree can
    report whom it withheld the broadcast from;
    :class:`~vultron.core.behaviors.case.nodes.update.BroadcastCaseUpdateNode`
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
