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
"""The actor the demo ``sync-log-entry`` verb commits as, found at the edge.

The verb's tree runs as the case's CASE_MANAGER: only the authority appends
to the canonical log (CLP-09), and a tree's store follows its executing
actor (BT-05-005).  The runner must know that actor before the tree runs, so
no lookup node can find it, and a trigger use case reads no store before its
tree runs (BT-25-009).  So the driving adapter resolves it here and hands it
on in the core request (ADR-0032), as it promotes the actor and case
references.
"""

from typing import cast

from vultron.adapters.driving.fastapi.case_reference import require_case_id
from vultron.core.behaviors.store_scope import hosts_actor
from vultron.core.participants.authority import case_manager_address
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.datalayer import DataLayer
from vultron.core.use_cases.triggers._helpers import resolve_actor
from vultron.errors import VultronCanonicalEntryError


def committing_actor_id(
    actor_ref: str, case_ref: str, object_id: str, dl: DataLayer
) -> str:
    """The actor the sync-log-entry commit runs as, hosted on this container.

    The case's CASE_MANAGER, by its address (``case_manager_address``); a
    case whose authority cannot be resolved is committed by the requester
    itself, which is the demo's single-actor shape.

    Args:
        actor_ref: The requesting actor, by full id or short id.
        case_ref: The case, by full id or short id.
        object_id: The entry's ``log_object_id``, for the refusal message.
        dl: The requesting actor's store.

    Raises:
        VultronNotFoundError: *dl* holds no actor *actor_ref* or no case
            *case_ref* names (HTTP 404), as the trigger runner refuses them.
        VultronCanonicalEntryError: The CASE_MANAGER is not hosted on this
            container, so this node does not hold its canonical log and no
            tree may run as it (CLP-10-035, BT-05-005, ADR-0109).
    """
    store = cast(CasePersistence, dl)
    requester_id = resolve_actor(actor_ref, store).id_
    case_id = require_case_id(case_ref, dl, requester_id)
    committer = case_manager_address(store, case_id) or requester_id
    if not hosts_actor(dl, committer):
        raise VultronCanonicalEntryError(
            "sync-log-entry: no canonical entry can be recorded for case"
            f" '{case_id}' (object_id={object_id!r}) here; its CASE_MANAGER"
            f" '{committer}' is not hosted on this container, so this store"
            " does not hold its canonical log"
        )
    return committer


__all__ = ["committing_actor_id"]
