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

"""Initial-embargo guard, eligibility and duration nodes for case creation.

The first steps of ``InitializeDefaultEmbargoNode``: recognise a case whose
EM state has left ``NONE`` — creation-time initialization already ran — so a
repeated proposal initializes nothing twice (EP-04-012, EP-04-028), decide whether a
case may receive an embargo at all (EP-04-008), then resolve the duration it
is created with (EP-04-005 through EP-04-007, EP-04-010).  The remaining
leaf nodes live in the sibling ``embargo.py``.

Per specs/embargo-policy.yaml EP-04 and ADR-0096.
"""

from datetime import timedelta

from py_trees.common import Status

from vultron.config.actor import ActorConfig
from vultron.core.behaviors.embargo.nodes.em_state import read_case_em_state
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.models.actor import CoreActor
from vultron.core.predicates.addressing import same_actor_id
from vultron.core.services.embargo_duration import (
    InitialEmbargoDuration,
    actor_default_duration,
    resolve_initial_embargo_duration,
)
from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
from vultron.core.states.em import EM
from vultron.errors import (
    BtNodePreconditionError,
    VultronInvalidStateTransitionError,
    VultronOwnStateError,
    VultronWiringError,
)


def _refusal_arm_case_id(
    node: DataLayerConditionWithPorts, purpose: str
) -> str:
    """Return the ``case_id`` a refusal arm decides on, or raise.

    Shared by the guard arms of ``InitializeDefaultEmbargoNode``.  A missing
    store or an unusable ``case_id`` *raises* rather than returning FAILURE:
    in a Selector, FAILURE would run the creation arm, which persists an
    ``EmbargoEvent`` before anything re-checks (``notes/bt-pitfalls.md``
    § "A Refusal Arm in a Selector Fails Toward 'Admit'").
    """
    if node.datalayer is None:
        raise VultronWiringError(
            f"{node.name}: DataLayer not available; cannot {purpose}"
        )
    case_id = node._try_get_input("case_id")
    if not isinstance(case_id, str):
        raise TypeError(
            f"{node.name}: case_id {case_id!r} is not a string; cannot"
            f" {purpose}"
        )
    return case_id


class CaseEmbargoAlreadyInitializedNode(DataLayerConditionWithPorts):
    """SUCCESS when creation-time initialization already ran on the case.

    The idempotency arm of ``InitializeDefaultEmbargoNode`` (EP-04-012).
    Creation-time initialization runs at most once per case; a later
    ``Create(CaseProposal)`` that reuses the case (CP-05-006) must not run it
    again.  Without this arm the creation arm re-ran on the existing case: the
    default path stored a second, orphan ``EmbargoEvent``, and the contested
    path registered the losing candidate as a *second* pending revision
    (EP-04-016) — one revision per delivery of the same report (#3393).

    The evidence is the case's EM state, read through ``ReadEmStateNode``:
    any state other than ``EM.NONE`` means initialization has run, because
    the register never returns EM to ``NONE`` once it has left it and
    ``PROPOSED`` is never persisted at creation (EP-04-002).  The
    active-embargo reference is *not* the evidence: termination clears it
    while the state stays ``EXITED``, and a guard keyed on it let a
    redelivery after exit into the creation arm, which stored a fresh
    ``EmbargoEvent`` before the register refused a proposal after ``EXITED``
    (#3986).  ``EM.NONE`` is FAILURE, so the case this delivery is creating
    is initialized, and a case left at ``NONE`` by refusal (EP-04-008) falls
    through to the eligibility arm, which refuses it again.  Skipping the
    creation arm is also what keeps a reused case's embargo the case's own:
    terms carried on the redelivered proposal are never reconciled against
    it (shortest-wins and the revision registration live in that arm).

    Like every guard ahead of a write in a Selector, a missing store, case or
    readable EM state *raises*: returning FAILURE would run the creation arm
    against a case that cannot be read (``notes/bt-pitfalls.md`` § "A Refusal
    Arm in a Selector Fails Toward 'Admit'").  ``ReadEmStateNode`` itself only
    returns FAILURE, so its failure is converted into a raise here.
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        "case_id": PortInformation(data_type=str, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"case_id": "/case_id"}

    def update(self) -> Status:
        case_id = _refusal_arm_case_id(
            self, "tell whether the case's embargo was already initialized"
        )
        assert self.datalayer is not None  # _refusal_arm_case_id checked it
        try:
            em_state = read_case_em_state(self.datalayer, case_id)
        except BtNodePreconditionError as exc:
            # The case is the one this delivery creates or reuses, so it is
            # this actor's own: an unreadable one is an internal fault (#6922).
            raise VultronOwnStateError(
                f"{self.name}: cannot read the EM state of case '{case_id}'"
                f" ({exc}); the creation-time embargo cannot be initialized"
                " for a case that cannot be read"
            ) from exc
        if em_state == EM.NONE:
            return Status.FAILURE
        self.logger.info(
            "Case '%s' is at %s; creation-time embargo initialization already"
            " ran and is not repeated (EP-04-012)",
            case_id,
            em_state,
        )
        return Status.SUCCESS


class CaseNotEmbargoEligibleNode(DataLayerConditionWithPorts):
    """SUCCESS when P/X/A is set on the case, so no embargo is created.

    The refusal arm of ``InitializeDefaultEmbargoNode`` (EP-04-008).  An
    eligible case is FAILURE, which runs the creation arm.

    Any other error — the case missing or the store unreadable — is raised,
    not returned as FAILURE: in a Selector, FAILURE would run the creation
    arm, which persists an ``EmbargoEvent`` before anything re-checks P/X/A.
    ``BTBridge`` turns the escaped exception into whole-tree FAILURE, the only
    outcome that neither creates an embargo nor silently skips one
    (``notes/bt-pitfalls.md`` § "A Refusal Arm in a Selector Fails Toward
    'Admit'").
    """

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        "case_id": PortInformation(data_type=str, required=True),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {"case_id": "/case_id"}

    def update(self) -> Status:
        case_id = _refusal_arm_case_id(self, "decide embargo eligibility")
        assert self.datalayer is not None  # narrowed by the helper's raise

        lifecycle = EmbargoLifecycle(persistence=self.datalayer)
        try:
            lifecycle.assert_embargo_eligible(
                case_id=case_id, operation="initialize default embargo"
            )
        except VultronInvalidStateTransitionError as exc:
            self.logger.info(
                "No embargo created for case '%s'; case remains EM.NONE"
                " (EP-04-008): %s",
                case_id,
                exc,
            )
            return Status.SUCCESS
        return Status.FAILURE


class ResolveEmbargoDurationNode(DataLayerActionWithPorts):
    """Resolve the initial embargo duration and publish it to the blackboard.

    Publishes the actor default and the protocol default under distinct keys
    (EP-04-022), and the resolved ``InitialEmbargoDuration`` — duration plus
    source — for ``CreateEmbargoEventNode``.

    The actor default comes only from ``owner_profile``: the case owner's
    actor profile, which the proposer sent inline on ``Create(CaseProposal)``
    (CP-01-010).  The CASE_MANAGER cannot read the owner's own store
    (PCR-01-003), and an owner record or policy that happens to sit in this
    store is never read: it may be left over from another proposal, and the
    profile on *this* proposal is the only statement of the owner's terms for
    this case.  A profile with no policy means the owner has no actor default.
    A missing profile, or one naming an actor other than the case owner
    (``attributed_to``), fails the node: the use case seeds the profile the
    parse edge checked, so either is a wiring fault, not a peer's.

    ``sender_proposed_embargo_duration`` is EP-04-004's sender proposal: the
    case-proposal use case derives it from the ``EmbargoEvent`` the Reporter
    embedded on the report Offer (carried on the proposal, CP-01-008) and
    seeds it on the blackboard alongside ``sender_proposed_embargo`` (#3392).
    """

    def __init__(
        self,
        actor_config: ActorConfig | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._actor_config = actor_config or ActorConfig()

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "case_id": PortInformation(data_type=str, required=True),
        "sender_proposed_embargo_duration": PortInformation(
            data_type=object, required=False
        ),
        "owner_profile": PortInformation(data_type=object, required=True),
    }

    OUTPUT_PORTS: dict[str, PortInformation] = {
        "actor_default_embargo_duration": PortInformation(
            data_type=object, required=True
        ),
        "protocol_default_embargo_duration": PortInformation(
            data_type=timedelta, required=True
        ),
        "initial_embargo_duration": PortInformation(
            data_type=InitialEmbargoDuration, required=True
        ),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            key: f"/{key}"
            for key in (
                "case_id",
                "sender_proposed_embargo_duration",
                "owner_profile",
                "actor_default_embargo_duration",
                "protocol_default_embargo_duration",
                "initial_embargo_duration",
            )
        }

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        sender_proposal = self._try_get_input(
            "sender_proposed_embargo_duration"
        )
        if sender_proposal is not None and (
            not isinstance(sender_proposal, timedelta)
            or sender_proposal <= timedelta(0)
        ):
            self.feedback_message = (
                f"sender_proposed_embargo_duration {sender_proposal!r}"
                " is not a positive timedelta"
            )
            self.logger.error("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE

        case_id = self._try_get_input("case_id")
        case, failure = self._require_case(
            case_id if isinstance(case_id, str) else None
        )
        if failure is not None:
            return failure
        owner_id = case.attributed_to

        # The profile id is the sender's spelling; the owner is stored
        # canonical, so compare with same_actor_id (#4772).
        profile = self._try_get_input("owner_profile")
        if isinstance(profile, str):
            # The proposal named the profile by its id, and the inbox's
            # fetch of it failed (CP-01-009, AKM-05-008).
            self.feedback_message = (
                f"no actor profile for case owner {owner_id!r} to read the"
                f" actor default from: the proposal names it by reference"
                f" ({profile!r}) and it could not be fetched (CP-01-009)"
            )
            self.logger.error("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE
        if not isinstance(profile, CoreActor) or not same_actor_id(
            profile.id_, owner_id
        ):
            self.feedback_message = (
                f"no inline actor profile for case owner {owner_id!r} to read"
                f" the actor default from (got {profile!r}; CP-01-018)"
            )
            self.logger.error("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE
        actor_default = actor_default_duration(profile)
        protocol_default = self._actor_config.protocol_default_embargo_duration
        resolved = resolve_initial_embargo_duration(
            sender_proposal=sender_proposal,
            actor_default=actor_default,
            protocol_default=protocol_default,
        )
        self._set_output("actor_default_embargo_duration", actor_default)
        self._set_output("protocol_default_embargo_duration", protocol_default)
        self._set_output("initial_embargo_duration", resolved)
        self.logger.debug(
            "%s: initial embargo duration %s from %s",
            self.name,
            resolved.duration,
            resolved.source.value,
        )
        return Status.SUCCESS
