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
"""Resolve a trigger request's actor reference to the actor's id, at the edge.

A route's ``{actor_id}`` path segment names the actor by its full id or by
its short id.  The core runs a trigger's tree as that actor, under its full
id (the ``actor_id`` run key, BT-05-003), and reads no store before the run
(BT-25-009, ADR-0207), so the driving adapter turns the reference into the
full id before it hands the request on (ADR-0032: validate at the edge,
promote to the core), as it does the case reference
(:mod:`~vultron.adapters.driving.fastapi.case_reference`).
"""

from typing import Any, TypeVar, cast

from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.ports.datalayer import DataLayer
from vultron.core.use_cases.triggers import _helpers as trigger_helpers
from vultron.core.use_cases.triggers.requests import TriggerRequest

RequestT = TypeVar("RequestT", bound=TriggerRequest[Any])


def with_full_actor_id(request: RequestT, dl: DataLayer) -> RequestT:
    """*request* naming its actor by full id.

    The lookup is the triggers' own (``resolve_actor``), so the edge and the
    core cannot disagree about which actor a reference names.

    Raises:
        VultronNotFoundError: *dl* holds no actor *request* names, by full
            id or short id (HTTP 404), the error the trigger use case raised
            for it.
    """
    # The route's store is typed as the narrow ``DataLayer`` port; the actor
    # read needs ``CasePersistence``, which every concrete store satisfies.
    actor = trigger_helpers.resolve_actor(
        request.actor_id, cast(CasePersistence, dl)
    )
    if actor.id_ == request.actor_id:
        return request
    return request.model_copy(update={"actor_id": actor.id_})


__all__ = ["with_full_actor_id"]
