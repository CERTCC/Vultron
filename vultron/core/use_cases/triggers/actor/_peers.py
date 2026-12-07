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


"""The base of the triggers that name a peer by URI and record it.

Shared by the recommendation and ownership-transfer triggers.
No HTTP framework imports permitted here.
"""

from typing import Any, ClassVar

import py_trees

from vultron.core.behaviors.actor_resolution_tree import (
    create_peer_record_tree,
)
from vultron.core.behaviors.call_out.bundles.actor_resolution import (
    ACTOR_RESOLUTION_DETERMINISTIC,
    ActorResolutionCallOutBundle,
)
from vultron.core.behaviors.call_out.capabilities.actor_resolution import (
    RESOLVED_ACTOR_KEY,
)
from vultron.core.ports.clock import ClockPort
from vultron.core.ports.sync_activity import SyncActivityPort
from vultron.core.ports.wire_render import WireRenderPort
from vultron.core.use_cases.triggers._base import SvcActivityTriggerBase


class SvcNamedPeerTriggerBase(SvcActivityTriggerBase):
    """A trigger that records the peer its request names, in its tree.

    Being named by URI is enough: a peer's record lives in the store of
    whichever actor knows it (ADR-0073#peer-records-in-knowers-store), and
    in a real deployment the peer is on another node whose record will never
    be here.  Refusing with "Actor '…' not found" therefore refused every
    cross-node peer — which is what made ``suggest-actor-to-case`` answer 404
    for a vendor that existed and was reachable, just not locally recorded
    (#2548).  Recording it is the honest Actor Knowledge Model move: this
    actor has now been told about that peer, so it legitimately knows it.
    What it may lack is the peer's details, which the ResolveActorDetails
    Retriever in *call_out* supplies when a source is wired (AKM-05-002,
    ADR-0024, ADR-0025).

    The record is written by the peer-record subtree
    (:func:`~vultron.core.behaviors.actor_resolution_tree.create_peer_record_tree`),
    which runs after every lookup and guard of the trigger's tree
    (:meth:`_after_lookups`), on the run's store, the acting actor's own
    (ADR-0073): a request they refuse records nothing, and the rest of the
    tree finds the record.  The runner seeds ``/peer_actor_id`` from the
    request field :attr:`_peer_field` names (``declare_seeds`` on the
    request type, BT-25-007).

    Args:
        call_out: Actor-resolution call-out bundle; defaults to
            :data:`ACTOR_RESOLUTION_DETERMINISTIC`.  Build one over an
            :class:`~vultron.core.ports.actor_resolution.ActorResolutionPort`
            with
            :func:`~vultron.core.behaviors.call_out.bundles.actor_resolution.actor_resolution_bundle`
            to resolve actor details.
    """

    #: The request field the peer is named in, for the refusal and the logs.
    _peer_field: ClassVar[str]

    def __init__(
        self,
        dl: object,
        request: object,
        trigger_activity: object = None,
        call_out: ActorResolutionCallOutBundle = ACTOR_RESOLUTION_DETERMINISTIC,
        wire_render_port: WireRenderPort | None = None,
        sync_port: SyncActivityPort | None = None,
        *,
        clock: ClockPort,
    ) -> None:
        super().__init__(
            dl=dl,  # type: ignore[arg-type]
            request=request,
            trigger_activity=trigger_activity,  # type: ignore[arg-type]
            wire_render_port=wire_render_port,
            sync_port=sync_port,
            clock=clock,
        )
        self._actor_resolution_call_out = call_out

    def _after_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        """Record the named peer once every lookup and guard has passed."""
        return [
            *super()._after_lookups(),
            create_peer_record_tree(
                self._actor_resolution_call_out.resolve_actor_factory,
                self._peer_field,
                self._result_out,
            ),
        ]

    def _extra_execute_kwargs(self) -> dict[str, Any]:
        """Clear ``resolved_actor`` for the run, so a record an earlier
        writer left there is never stored (BTND-03-021)."""
        return {**super()._extra_execute_kwargs(), RESOLVED_ACTOR_KEY: None}
