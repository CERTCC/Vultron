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
#  Carnegie Mellon®, CERTⓇ and CERT Coordination CenterⓇ are registered in the
#  U.S. Patent and Trademark Office by Carnegie Mellon University

"""On-behalf assertion guard nodes for the add-on-behalf-status trigger.

Implements the narrow externally-evidenced on-behalf exceptions from ADR-0121:

- :class:`CheckOnBehalfAuthorizedNode` — on-behalf assertion gate:
  asserting actor MUST hold ``CVDRole.CASE_MANAGER`` or ``CVDRole.CASE_OWNER``
  (ADR-0121, PRM-06-003/004)
- :class:`CheckOnBehalfTargetIsParticipantNode` — the target actor MUST
  already be a participant holding the asserted dimension's role; an
  on-behalf assertion never creates a participant (ADR-0121, PRM-06-006)
- :func:`on_behalf_required_roles` — the roles the target must hold for the
  asserted dimensions

The trigger tree that sends an on-behalf assertion and the received tree that
admits one (RSH-08-007) compose the same guards.
"""

import logging

from py_trees.common import Status

from vultron.core.behaviors.case.nodes.vfd_role_guards import (
    ActorNotInCaseError,
    _read_indexed_participant,
    _resolve_actor_roles,
)
from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
    reject_blank_id,
    require_latched,
)
from vultron.core.states.cs import CS_d, CS_vf
from vultron.enums.roles import CVDRole

logger = logging.getLogger(__name__)


def on_behalf_required_roles(
    vf_state: CS_vf | None, d_state: CS_d | None
) -> list[CVDRole]:
    """Return the roles an on-behalf target MUST hold for the asserted dimensions.

    ``VENDOR`` for a ``vf_state`` (v→V, PRM-06-003) and ``DEPLOYER`` for a
    ``d_state`` (d→D, PRM-06-004).  The roles are derived from the dimensions,
    never passed alongside them, so the guard cannot check a role the write
    does not need.

    Raises:
        ValueError: when neither dimension is set — an assertion with no
            dimension has no role to check (ARCH-10-001).
    """
    roles: list[CVDRole] = []
    if vf_state is not None:
        roles.append(CVDRole.VENDOR)
    if d_state is not None:
        roles.append(CVDRole.DEPLOYER)
    if not roles:
        raise ValueError(
            "An on-behalf status assertion needs vf_state or d_state"
        )
    return roles


class _OnBehalfGuardNode(DataLayerConditionWithPorts):
    """Shared refusal frame for the on-behalf guards."""

    def _refuse(self, message: str) -> Status:
        """Record *message* as the failure reason, log it, return FAILURE.

        A policy refusal logs at WARNING.  A broken store is no refusal: it
        raises past the guard as an internal error (#6922).
        """
        self.feedback_message = message
        self.logger.warning("%s: %s", self.name, message)
        return Status.FAILURE


class CheckOnBehalfAuthorizedNode(_OnBehalfGuardNode):
    """Gate on-behalf assertions: asserting actor MUST hold CASE_MANAGER or CASE_OWNER.

    Used as the first guard in the on-behalf status trigger tree (ADR-0121,
    PRM-06-003/004).  Returns ``SUCCESS`` when the actor holds either
    management role; ``FAILURE`` otherwise.
    """

    def __init__(
        self,
        case_id: str,
        asserting_actor_id: str,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._case_id = case_id
        self._asserting_actor_id = asserting_actor_id

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        roles = _resolve_actor_roles(
            self.datalayer, self._case_id, self._asserting_actor_id, self.name
        )
        if roles is None:
            return self._refuse(
                f"Could not resolve roles for actor '{self._asserting_actor_id}'"
                f" in case '{self._case_id}'"
            )

        authorized = {CVDRole.CASE_MANAGER, CVDRole.CASE_OWNER}
        if not authorized.intersection(roles):
            return self._refuse(
                f"Actor '{self._asserting_actor_id}' does not hold"
                f" CASE_MANAGER or CASE_OWNER in case '{self._case_id}'"
                f" — on-behalf assertion blocked (PRM-06-003, ADR-0121)"
                f" (roles={roles!r})"
            )

        self.logger.debug(
            "%s: actor '%s' is authorized for on-behalf assertion (roles=%s)",
            self.name,
            self._asserting_actor_id,
            roles,
        )
        return Status.SUCCESS


class CheckOnBehalfTargetIsParticipantNode(_OnBehalfGuardNode):
    """Gate on-behalf assertions: the target MUST already be a participant.

    An on-behalf ``v→V`` or ``d→D`` records a status *about* an existing
    participant; it is never a way into a case (PRM-06-006, ADR-0121,
    ADR-0114).  Joining is the Invite flow.  This node is a pure read: it
    writes nothing, so it can sit ahead of every write in the on-behalf tree.

    Returns ``FAILURE`` naming the target when either:

    - the target is not in ``case.actor_participant_index`` (PRM-06-006), or
    - the target's participant does not hold every role in
      ``on_behalf_roles`` — ``VENDOR`` for ``v→V`` (PRM-06-003),
      ``DEPLOYER`` for ``d→D`` (PRM-06-004).  Every missing role is named
      (EH-07-001).

    Returns ``SUCCESS`` otherwise.  An indexed participant record that
    cannot be read raises ``ParticipantRecordUnreadableError``: this actor's
    own store is broken, which is an internal error, not a refusal (#6922).
    """

    def __init__(
        self,
        case_id: str,
        target_actor_id: str | None,
        on_behalf_roles: list[CVDRole],
        name: str | None = None,
    ) -> None:
        """Build the guard.

        Args:
            case_id: The case the target must be a participant of.
            target_actor_id: The actor the status is about.  ``None`` when
                a subclass learns it at tick time and latches it before this
                node's ``update`` runs.  Never blank.
            on_behalf_roles: The roles the target must hold; never empty.
            name: Optional node name.

        Raises:
            ValueError: *on_behalf_roles* is empty.
            VultronWiringError: *target_actor_id* is blank.
        """
        if not on_behalf_roles:
            raise ValueError(
                "CheckOnBehalfTargetIsParticipantNode needs at least one"
                " required role; an empty list would pass every target"
            )
        _name = name or self.__class__.__name__
        super().__init__(name=_name)
        self._case_id = case_id
        self._latched_target_actor_id = reject_blank_id(
            _name, target_actor_id, "target_actor_id"
        )
        self._required_roles = on_behalf_roles

    @property
    def _target_actor_id(self) -> str:
        """The actor the on-behalf status is about.

        Raises:
            VultronWiringError: Read before the node latched it.
        """
        return require_latched(
            self.name, self._latched_target_actor_id, "target_actor_id"
        )

    @_target_actor_id.setter
    def _target_actor_id(self, value: str) -> None:
        self._latched_target_actor_id = reject_blank_id(
            self.name, value, "target_actor_id"
        )

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        case, failure = self._require_case(self._case_id)
        if failure is not None:
            return failure  # Regime 1: case must exist (ADR-0087)

        try:
            participant = _read_indexed_participant(
                self.datalayer, case, self._target_actor_id
            )
        except ActorNotInCaseError:
            return self._refuse(
                f"On-behalf target '{self._target_actor_id}' is not a"
                f" participant in case '{self._case_id}' — an on-behalf"
                f" status assertion never creates a participant; invite the"
                f" actor to the case first (PRM-06-006, ADR-0121)"
            )

        missing = [
            r for r in self._required_roles if not participant.has_role(r)
        ]
        if missing:
            return self._refuse(
                f"On-behalf target '{self._target_actor_id}' in case"
                f" '{self._case_id}' does not hold"
                f" {', '.join(str(r) for r in missing)}"
                f" — on-behalf assertion blocked (PRM-06-003, PRM-06-004)"
                f" (roles={[str(r) for r in participant.roles]!r})"
            )

        self.logger.debug(
            "%s: on-behalf target '%s' is a participant in case '%s'",
            self.name,
            self._target_actor_id,
            self._case_id,
        )
        return Status.SUCCESS
