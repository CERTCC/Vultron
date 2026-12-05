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

"""
Shared helper utilities for trigger use-case functions.

These helpers are internal to the triggers package.  They raise domain
exceptions (``VultronNotFoundError``, ``VultronValidationError``) — no HTTP
framework imports allowed here.  The embargo triggers' answer targets are
found in their trees (``vultron.core.services.embargo_answer_target``,
BT-25-009).
"""

from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.protocols import PersistableModel
from vultron.core.ports.case_persistence import CasePersistence
from vultron.errors import VultronNotFoundError


def resolve_actor(actor_id: str, dl: CasePersistence) -> PersistableModel:
    """Resolve actor by full ID or short ID; raise VultronNotFoundError if absent."""
    actor = dl.read(actor_id)
    if actor is None:
        actor = dl.find_actor_by_short_id(actor_id)
    if actor is None:
        raise VultronNotFoundError("Actor", actor_id)
    return actor


def find_case(case_id: str, dl: CasePersistence) -> VulnerabilityCase | None:
    """The case *case_id* names in *dl*, by full id or short id, or ``None``.

    The full id is tried first, so a short id never shadows a stored case's
    own id.  An ambiguous short id names no case (``find_case_by_short_id``).
    """
    case = dl.read_case(case_id)
    if case is None:
        case = dl.find_case_by_short_id(case_id)
    return case


def resolve_case(case_id: str, dl: CasePersistence) -> VulnerabilityCase:
    """Resolve a VulnerabilityCase by ID; raise domain error if absent."""
    case = find_case(case_id, dl)
    if case is None:
        raise VultronNotFoundError("VulnerabilityCase", case_id)
    return case
