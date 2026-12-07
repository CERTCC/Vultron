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
"""The subtree that records a peer a trigger names, in the trigger's own tree.

:func:`create_peer_record_tree` is composed into the tree of every trigger
that names a peer by URI (an ownership transferee, a suggested actor, an
invitee), after the trigger's lookups and guards, so a request they refuse
records nothing.  It leaves a peer this actor's store already holds as it is
(BT-18-039); otherwise it refuses an id that is no deliverable URI, asks the
ResolveActorDetails Retriever for the peer's details, and stores the record
the source states, or the peer's URI alone (AKM-05-001, AKM-05-002).  Every
read and write is on the run's store, the acting actor's (ADR-0073).

References
----------
- Spec: ``specs/actor-knowledge-model.yaml`` AKM-05-001, AKM-05-002,
  AKM-05-016, AKM-02-006; ``specs/behavior-tree-integration.yaml``
  BT-18-039, BT-25-009; ``specs/behavior-tree-node-design.yaml`` BTND-03-021
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any, Final
from urllib.parse import urlparse

import py_trees
from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.act_inputs import declare_inputs
from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import PEER_ACTOR_ID
from vultron.core.behaviors.blackboard_read import value_if_set
from vultron.core.behaviors.call_out.capabilities.actor_resolution import (
    RESOLVED_ACTOR_KEY,
)
from vultron.core.behaviors.call_out.errors import (
    CallOutBackendError,
    CallOutBudgetExceededError,
)
from vultron.core.behaviors.call_out.protocol import CallOutBackendFactory
from vultron.core.behaviors.helpers.ports_base import (
    BehaviourWithPortHooks,
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
    _OptionalPortRead,
)
from vultron.core.behaviors.node_logger import fail_with_reason, node_logger
from vultron.core.models.actor import CoreActor
from vultron.errors import VultronValidationError

#: The node name a tree passes to the actor-resolution backend factory.
RESOLVE_ACTOR_DETAILS: Final[str] = "ResolveActorDetails"

_PEER_PORT: dict[str, PortInformation] = act_key_ports(PEER_ACTOR_ID)

_MINIMAL = "recording minimal peer (only URI known, not details)"


class PeerIsKnownNode(DataLayerConditionWithPorts):
    """SUCCESS when this actor's own store already holds the peer.

    A peer already recorded is not looked up again (BT-18-039): a second
    lookup would spend call-out budget on a peer the actor already knows,
    and its record is left as it is.  FAILURE sends the tree on to record
    it.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **_PEER_PORT,
    }

    def __init__(self) -> None:
        super().__init__(name=type(self).__name__)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(PEER_ACTOR_ID)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        if self.datalayer.read(act_value(self, PEER_ACTOR_ID, str)) is None:
            return Status.FAILURE
        return Status.SUCCESS


class RequireDeliverablePeerNode(_OptionalPortRead, BehaviourWithPortHooks):
    """Refuse a peer whose id is not a deliverable actor URI.

    A peer actor id is not an opaque name: it is the URL outbound delivery
    POSTs its inbox to.  Only an absolute ``http``/``https`` URI with a
    netloc can be that, so anything else is refused here rather than minted
    into a participant that no delivery attempt can ever reach.  The
    refusal, a ``VultronValidationError``, goes in ``result_out["error"]``
    for the trigger to raise, as a trigger lookup's does.

    Args:
        field: Name of the request field the peer came from, for the
            message.
        result_out: The trigger's output dict.
    """

    INPUT_PORTS: dict[str, PortInformation] = dict(_PEER_PORT)
    OUTPUT_PORTS: dict[str, PortInformation] = {}

    def __init__(self, field: str, result_out: dict[str, object]) -> None:
        super().__init__(name=type(self).__name__)
        self._field = field
        self._result_out = result_out

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(PEER_ACTOR_ID)

    def update(self) -> Status:
        peer = act_value(self, PEER_ACTOR_ID, str)
        parsed = urlparse(peer)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return Status.SUCCESS
        error = VultronValidationError(
            f"{self._field} '{peer}' is not a deliverable actor URI: a named"
            " peer must be an absolute http(s) URI, because that URI is"
            " where the message about it is delivered"
        )
        self._result_out["error"] = error
        return fail_with_reason(self, str(error))


class UnresolvedPeerFailsNode(py_trees.decorators.Decorator):
    """The ResolveActorDetails seam, failing where its source gave no record.

    The seam fails on a *no* and raises :class:`CallOutBackendError` on an
    *error*, a source that could not be asked (ADR-0183).  Neither may block
    the request, since the peer's URI alone addresses it (AKM-05-001), so
    both fail here, logged at WARNING (AKM-05-016), and the tree records the
    minimal peer.  Every other raise is a fault and leaves the tree as one:
    a backend that raises anything else or returns ``RUNNING``
    (``CallOutContractError``, BT-18-011), and a budget overrun
    (:class:`CallOutBudgetExceededError`, BT-18-027).

    Args:
        seam: The guarded ResolveActorDetails backend the bundle built.
        field: Name of the request field the peer came from, for the logs.
    """

    # py_trees types ``Behaviour.logger`` as its own logger class; nodes
    # rebind it to a stdlib logger (``node_logger``).
    logger: logging.Logger

    def __init__(self, seam: py_trees.behaviour.Behaviour, field: str) -> None:
        super().__init__(name=type(self).__name__, child=seam)
        self._field = field
        self.logger = node_logger(self)

    def setup(self, **kwargs: Any) -> None:
        """Register read access to ``/peer_actor_id``, which the logs name."""
        super().setup(**kwargs)
        self._blackboard = self.attach_blackboard_client(name=self.name)
        self._blackboard.register_key(
            key=PEER_ACTOR_ID.path, access=py_trees.common.Access.READ
        )

    def tick(self) -> Iterator[py_trees.behaviour.Behaviour]:
        try:
            yield from super().tick()
        except CallOutBudgetExceededError:
            raise
        except CallOutBackendError as exc:
            self._unresolved(f"{type(exc).__name__}: {exc}")
            # Close the node as ``Decorator.tick`` does after ``update()``.
            self.stop(Status.FAILURE)
            yield self

    def update(self) -> Status:
        if self.decorated.status == Status.SUCCESS:
            return Status.SUCCESS
        self._unresolved(self.decorated.feedback_message)
        return Status.FAILURE

    def _unresolved(self, detail: str) -> None:
        """Log at WARNING that the source gave no record (AKM-05-016)."""
        reason = f"FAILURE ({detail})" if detail else "FAILURE"
        self.feedback_message = reason
        blackboard = getattr(self, "_blackboard", None)
        peer = (
            value_if_set(blackboard, PEER_ACTOR_ID.path)
            if blackboard is not None
            else None
        )
        self.logger.warning(
            "actor resolution returned %s for %s '%s' — %s",
            reason,
            self._field,
            peer,
            _MINIMAL,
        )


class StoreResolvedPeerNode(DataLayerActionWithPorts):
    """Store the record the source stated for the peer, when it is the peer's.

    Reads ``resolved_actor`` as optional (BTND-03-021): a *yes* that wrote
    no record, and a record of another actor, such as the DETERMINISTIC
    default's placeholder, fail so the tree records the minimal peer
    instead (AKM-02-006, ADR-0159).  A value that is not a
    :class:`~vultron.core.models.actor.CoreActor` raises ``TypeError`` and
    fails the whole run.

    Args:
        field: Name of the request field the peer came from, for the logs.
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **_PEER_PORT,
        RESOLVED_ACTOR_KEY: PortInformation(
            data_type=CoreActor, required=False
        ),
    }

    def __init__(self, field: str) -> None:
        super().__init__(name=type(self).__name__)
        self._field = field

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **act_key_remappings(PEER_ACTOR_ID),
            RESOLVED_ACTOR_KEY: f"/{RESOLVED_ACTOR_KEY}",
        }

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        peer = act_value(self, PEER_ACTOR_ID, str)
        record = self._try_get_input(RESOLVED_ACTOR_KEY)
        if not isinstance(record, CoreActor) or record.id_ != peer:
            # INFO, not WARNING: the DETERMINISTIC default answers so on
            # every unknown peer, as does any backend with nothing to add.
            self.logger.info(
                "actor resolution answered no record of %s '%s' (%s) — %s",
                self._field,
                peer,
                "none given"
                if record is None
                else f"record of '{getattr(record, 'id_', record)}'",
                _MINIMAL,
            )
            return Status.FAILURE
        self.datalayer.create(record)
        self.logger.debug(
            "actor resolution resolved %s '%s' — recorded its record",
            self._field,
            peer,
        )
        return Status.SUCCESS


class StoreMinimalPeerNode(DataLayerActionWithPorts):
    """Store the peer as its URI alone.

    No clock time and no endpoint derived from the id, since the peer stated
    neither (AKM-02-006, ADR-0159): the URI is enough to address it
    (AKM-05-001).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **_PEER_PORT,
    }

    def __init__(self) -> None:
        super().__init__(name=type(self).__name__)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(PEER_ACTOR_ID)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        peer = act_value(self, PEER_ACTOR_ID, str)
        self.datalayer.create(
            CoreActor(id_=peer, published=None, updated=None)
        )
        return Status.SUCCESS


def create_peer_record_tree(
    resolve_actor_factory: CallOutBackendFactory,
    field: str,
    result_out: dict[str, object],
) -> py_trees.behaviour.Behaviour:
    """Record the peer on ``/peer_actor_id``, unless this actor already holds it.

    Structure::

        KnownOrRecordedPeer (Selector)
        ├─ PeerIsKnownNode                     # held: nothing to record
        └─ RecordDeliverablePeer (Sequence)
           ├─ RequireDeliverablePeerNode       # refuses a non-http(s) id
           └─ ResolvedOrMinimalPeer (Selector)
              ├─ StoreResolvedPeer (Sequence)
              │  ├─ UnresolvedPeerFailsNode(ResolveActorDetails)
              │  └─ StoreResolvedPeerNode      # the source's record of it
              └─ StoreMinimalPeerNode          # its URI alone

    The runner seeds ``/peer_actor_id`` from the trigger request
    (BT-25-007); the backend also reads ``/actor_id``, the acting actor.
    The trigger clears ``resolved_actor`` for the run, so a record an
    earlier writer left there is never stored (BTND-03-021).

    Args:
        resolve_actor_factory: The bundle's ResolveActorDetails factory.
        field: Name of the request field the peer came from, for the
            refusal and the logs.
        result_out: The trigger's output dict; a refusal sets its
            ``"error"``.
    """
    tree = py_trees.composites.Selector(
        name="KnownOrRecordedPeer",
        memory=False,
        children=[
            PeerIsKnownNode(),
            py_trees.composites.Sequence(
                name="RecordDeliverablePeer",
                memory=False,
                children=[
                    RequireDeliverablePeerNode(field, result_out),
                    py_trees.composites.Selector(
                        name="ResolvedOrMinimalPeer",
                        memory=False,
                        children=[
                            py_trees.composites.Sequence(
                                name="StoreResolvedPeer",
                                memory=False,
                                children=[
                                    UnresolvedPeerFailsNode(
                                        resolve_actor_factory(
                                            RESOLVE_ACTOR_DETAILS
                                        ),
                                        field,
                                    ),
                                    StoreResolvedPeerNode(field),
                                ],
                            ),
                            StoreMinimalPeerNode(),
                        ],
                    ),
                ],
            ),
        ],
    )
    return declare_inputs(tree, seeded=[PEER_ACTOR_ID])


__all__ = [
    "PeerIsKnownNode",
    "RESOLVE_ACTOR_DETAILS",
    "RequireDeliverablePeerNode",
    "StoreMinimalPeerNode",
    "StoreResolvedPeerNode",
    "UnresolvedPeerFailsNode",
    "create_peer_record_tree",
]
