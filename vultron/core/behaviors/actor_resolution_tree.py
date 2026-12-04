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
"""The one-tick tree that asks ResolveActorDetails and keeps its record.

:func:`create_actor_resolution_tree` runs the actor-resolution call-out and,
when it answers *yes*, copies the record it wrote to the
``resolved_actor`` output port into a dict the caller holds, while the tree
still runs.  The caller reads that dict, never the blackboard, after the run
(BTBridge restores execution-scoped keys when it returns).

References
----------
- Spec: ``specs/actor-knowledge-model.yaml`` AKM-05-002;
  ``specs/behavior-tree-node-design.yaml`` BTND-03-021
"""

from __future__ import annotations

from typing import Final
from urllib.parse import urlparse

import py_trees
from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import PEER_ACTOR_ID
from vultron.core.behaviors.call_out.capabilities.actor_resolution import (
    RESOLVED_ACTOR_KEY,
)
from vultron.core.behaviors.call_out.protocol import CallOutBackendFactory
from vultron.core.behaviors.helpers.ports_base import (
    BehaviourWithPortHooks,
    DataLayerConditionWithPorts,
    _OptionalPortRead,
)
from vultron.core.models.actor import CoreActor
from vultron.errors import VultronValidationError

#: The node name a tree passes to the actor-resolution backend factory.
RESOLVE_ACTOR_DETAILS: Final[str] = "ResolveActorDetails"


class KeepResolvedActorNode(_OptionalPortRead, BehaviourWithPortHooks):
    """Copy the record on ``resolved_actor`` into the caller's dict.

    It reads no store, so it takes only the shared optional-port read, not
    a DataLayer base.  Reads the port as optional: a backend that answers
    *yes* without writing it (one that binds no declaration) leaves the dict
    empty.  A value that
    is not a :class:`~vultron.core.models.actor.CoreActor` raises
    ``TypeError`` and fails the whole run (BTND-03-021).

    Args:
        kept: The caller's dict; the record goes in under
            ``resolved_actor``.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        RESOLVED_ACTOR_KEY: PortInformation(
            data_type=CoreActor, required=False
        ),
    }
    OUTPUT_PORTS: dict[str, PortInformation] = {}

    def __init__(self, kept: dict[str, CoreActor]) -> None:
        super().__init__(name=type(self).__name__)
        self._kept = kept

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        """Wire the input port to the shared ``resolved_actor`` key."""
        return {RESOLVED_ACTOR_KEY: f"/{RESOLVED_ACTOR_KEY}"}

    def update(self) -> Status:
        record = self._try_get_input(RESOLVED_ACTOR_KEY)
        if isinstance(record, CoreActor):
            self._kept[RESOLVED_ACTOR_KEY] = record
        return Status.SUCCESS


#: The ``outcome`` key :class:`PeerIsKnownNode` sets when the peer is held.
PEER_KNOWN_KEY: Final[str] = "peer_known"
#: The ``outcome`` key :class:`RequireDeliverablePeerNode` puts its refusal in.
PEER_REFUSAL_KEY: Final[str] = "peer_refusal"

_PEER_PORT: dict[str, PortInformation] = act_key_ports(PEER_ACTOR_ID)


class PeerIsKnownNode(DataLayerConditionWithPorts):
    """SUCCESS when this actor's own store already holds the peer.

    A peer already recorded is not looked up again (BT-18-039): a second
    lookup would spend call-out budget on a peer the actor already knows.
    On SUCCESS, sets ``outcome[PEER_KNOWN_KEY]`` so the caller records
    nothing.

    Args:
        outcome: The caller's dict.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **_PEER_PORT,
    }

    def __init__(self, outcome: dict[str, object]) -> None:
        super().__init__(name=type(self).__name__)
        self._outcome = outcome

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(PEER_ACTOR_ID)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        if self.datalayer.read(act_value(self, PEER_ACTOR_ID, str)) is None:
            return Status.FAILURE
        self._outcome[PEER_KNOWN_KEY] = True
        return Status.SUCCESS


class RequireDeliverablePeerNode(_OptionalPortRead, BehaviourWithPortHooks):
    """Refuse a peer whose id is not a deliverable actor URI.

    A peer actor id is not an opaque name: it is the URL outbound delivery
    POSTs its inbox to.  Only an absolute ``http``/``https`` URI with a
    netloc can be that, so anything else is refused here rather than minted
    into a participant that no delivery attempt can ever reach.  The
    refusal, a ``VultronValidationError``, goes in
    ``outcome[PEER_REFUSAL_KEY]`` for the caller to raise.

    Args:
        field: Name of the request field the peer came from, for the
            message.
        outcome: The caller's dict.
    """

    INPUT_PORTS: dict[str, PortInformation] = dict(_PEER_PORT)
    OUTPUT_PORTS: dict[str, PortInformation] = {}

    def __init__(self, field: str, outcome: dict[str, object]) -> None:
        super().__init__(name=type(self).__name__)
        self._field = field
        self._outcome = outcome

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(PEER_ACTOR_ID)

    def update(self) -> Status:
        peer = act_value(self, PEER_ACTOR_ID, str)
        parsed = urlparse(peer)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return Status.SUCCESS
        self._outcome[PEER_REFUSAL_KEY] = VultronValidationError(
            f"{self._field} '{peer}' is not a deliverable actor URI: a named"
            " peer must be an absolute http(s) URI, because that URI is"
            " where the message about it is delivered"
        )
        return Status.FAILURE


def create_peer_record_tree(
    resolve_actor_factory: CallOutBackendFactory,
    field: str,
    kept: dict[str, CoreActor],
    outcome: dict[str, object],
) -> py_trees.behaviour.Behaviour:
    """Find what to record for a peer a trigger names, in one tree.

    A peer this actor's store already holds is left as it is
    (:class:`PeerIsKnownNode`, BT-18-039).  Otherwise its id must be a
    deliverable URI (:class:`RequireDeliverablePeerNode`), and then
    :func:`create_actor_resolution_tree` asks for its details, keeping its
    record in *kept*.  The two checks write to *outcome*.  The run reads
    the store in the tree, never before it (BT-25-009).
    """
    return py_trees.composites.Selector(
        name="KnownOrResolvedPeer",
        memory=False,
        children=[
            PeerIsKnownNode(outcome),
            py_trees.composites.Sequence(
                name="ResolveDeliverablePeer",
                memory=False,
                children=[
                    RequireDeliverablePeerNode(field, outcome),
                    create_actor_resolution_tree(resolve_actor_factory, kept),
                ],
            ),
        ],
    )


def create_actor_resolution_tree(
    resolve_actor_factory: CallOutBackendFactory,
    kept: dict[str, CoreActor],
) -> py_trees.behaviour.Behaviour:
    """Ask ResolveActorDetails, then keep its record in *kept* on *yes*.

    The run's blackboard carries the peer's URI on ``peer_actor_id`` and the
    acting actor on ``actor_id``; the caller clears ``resolved_actor`` for
    the run, so a record left by an earlier run is never kept.
    """
    return py_trees.composites.Sequence(
        name="ResolveAndKeepActorDetails",
        memory=False,
        children=[
            resolve_actor_factory(RESOLVE_ACTOR_DETAILS),
            KeepResolvedActorNode(kept),
        ],
    )


__all__ = [
    "KeepResolvedActorNode",
    "PEER_KNOWN_KEY",
    "PEER_REFUSAL_KEY",
    "PeerIsKnownNode",
    "RESOLVE_ACTOR_DETAILS",
    "RequireDeliverablePeerNode",
    "create_actor_resolution_tree",
    "create_peer_record_tree",
]
