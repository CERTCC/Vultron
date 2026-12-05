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

"""The lookups the embargo answer, withdraw and terminate triggers run first.

Each of these triggers acts on something only the actor's store knows: the
Invite an accept or reject answers and the embargo it proposes, the embargo
in force a withdrawal leaves, or how a termination ends the embargo once its
end time may have passed.  What the store holds also decides which act the
trigger is: the case owner's accept is its activation of the proposal unless
its row declined it (MSM-07-037, ADR-0180), and its reject is its rejection
of the proposal (ADR-0122).  So the tree is one fixed shape for every act
(BT-25): a lookup at its front finds these values (BT-25-009), and a
condition inside the tree forks on them when it ticks.

A lookup records what it found as a :class:`FoundEmbargoTarget` in the
trigger's ``result_out`` under :data:`FOUND_EMBARGO_TARGET_KEY`: the act's
ledger semantic type, which the fork reads
(:class:`EmbargoTriggerAssertsNode`), and the subject a repeat of the
request would be about, which the in-tree pending-repeat check reads
(:class:`EmbargoTriggerRepeatIsPendingNode`).  It publishes the embargo the
tree's nodes act on as ``/embargo_id``, or, for a termination, the
termination as ``/termination``.  A miss refuses the request with the error
the trigger answers with (``TriggerLookupNode._refuse``).
"""

from typing import ClassVar

import py_trees
from py_trees.common import Status
from pydantic import BaseModel, ConfigDict

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
    optional_act_value,
)
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    EMBARGO_ID,
    PROPOSAL_ID,
    REQUESTED_TERMINATION,
    TERMINATION,
    ActKey,
)
from vultron.core.behaviors.condition_fork import fork_on
from vultron.core.behaviors.embargo.nodes import (
    EMBARGO_ACTIVATION_SEMANTIC_TYPE,
    EMBARGO_PROPOSAL_REJECTION_SEMANTIC_TYPE,
)
from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.pending_repeat import PendingRepeatNode
from vultron.core.behaviors.sender_entitlement import is_case_owner
from vultron.core.behaviors.trigger_lookups import TriggerLookupNode
from vultron.core.models.base import NonEmptyString
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.events.base import MessageSemantics
from vultron.core.services.embargo_answer_target import (
    require_embargo_event,
    resolve_embargo_answer_target,
    resolve_embargo_to_withdraw,
)
from vultron.core.services.embargo_lifecycle import (
    embargo_end_time_passed,
    owner_declined_embargo,
    termination_timing_violations,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronNotFoundError,
    VultronValidationError,
    VultronWiringError,
)

__all__ = [
    "FOUND_EMBARGO_TARGET_KEY",
    "ChooseTriggerTerminationNode",
    "EmbargoTriggerAssertsNode",
    "EmbargoTriggerRepeatIsPendingNode",
    "FindEmbargoAcceptTargetNode",
    "FindEmbargoRejectTargetNode",
    "FindEmbargoToWithdrawNode",
    "FoundEmbargoAnswer",
    "FoundEmbargoTarget",
    "FoundEmbargoTermination",
    "FoundEmbargoWithdrawal",
    "TerminationEndsAtEndTimeNode",
    "fork_on_embargo_act",
    "found_embargo_target",
]

#: The ``result_out`` key a lookup records its :class:`FoundEmbargoTarget`
#: under.
FOUND_EMBARGO_TARGET_KEY = "found_embargo_target"


class FoundEmbargoTarget(BaseModel):
    """What an embargo trigger's lookup found for the act.

    Attributes:
        asserted_type: The ledger ``semantic_type`` of the activity the act
            asserts; the key its pending assertion and the CASE_MANAGER's
            commit share (SYNC-11-003).
        subject_id: What a repeat of the request would be about: the Invite
            an answer names, or the embargo a withdrawal or termination ends.
            ``None`` when there is nothing to compare, and the tree's own
            guard then refuses the request.
        embargo_id: The embargo the act is about, when there is one.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    asserted_type: NonEmptyString
    subject_id: NonEmptyString | None
    embargo_id: NonEmptyString | None


class FoundEmbargoAnswer(FoundEmbargoTarget):
    """An accept or reject trigger's target: the Invite and its embargo.

    Attributes:
        invite_id: The ``Invite(EmbargoEvent)`` the answer names, which is
            also the answer's subject.
        embargo_id: The embargo that Invite proposes, whose consent row the
            answer moves.
    """

    invite_id: NonEmptyString
    embargo_id: NonEmptyString


class FoundEmbargoWithdrawal(FoundEmbargoTarget):
    """A withdraw trigger's target: the embargo in force it leaves.

    Attributes:
        embargo_id: The embargo in force, which is also the subject.
    """

    embargo_id: NonEmptyString


class FoundEmbargoTermination(FoundEmbargoTarget):
    """A terminate trigger's target: the embargo in force and its end.

    Attributes:
        termination: How the act ends the embargo: the requested
            termination, or ``END_TIME_REACHED`` once the end time has passed
            (EMB-13-003).
    """

    termination: EmbargoTermination


def found_embargo_target[T: FoundEmbargoTarget](
    result_out: dict[str, object], kind: type[T]
) -> T:
    """The *kind* of target a lookup recorded in *result_out*.

    Raises:
        VultronWiringError: No lookup recorded one, or it recorded another
            kind; the tree is composed wrongly.
    """
    found = result_out.get(FOUND_EMBARGO_TARGET_KEY)
    if not isinstance(found, kind):
        raise VultronWiringError(
            f"no {kind.__name__} was recorded under"
            f" '{FOUND_EMBARGO_TARGET_KEY}'; the trigger's lookup runs first"
            f" (got {type(found).__name__})"
        )
    return found


class _FindEmbargoTargetNode(TriggerLookupNode):
    """Find what an embargo trigger acts on, record it, publish its keys.

    Reads ``/case_id``, seeded for this node's tick as the case lookups'
    is, and the ``actor_id`` run key.  A subclass finds the target
    (:meth:`_find`), raising the trigger's refusal on a miss, and names the
    keys it publishes (:meth:`_published`).
    """

    READS: ClassVar[tuple[ActKey, ...]] = (CASE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        case, failure = self._found_case()
        if failure is not None:
            return failure
        try:
            found = self._find(case)
        except (
            VultronNotFoundError,
            VultronValidationError,
            VultronInvalidStateTransitionError,
        ) as exc:
            return self._refuse(exc)
        self._result_out[FOUND_EMBARGO_TARGET_KEY] = found
        for key, value in self._published(found).items():
            self._set_output(key.name, value)
        self.feedback_message = (
            f"'{self.actor_id}' asserts {found.asserted_type} about"
            f" '{found.subject_id}' on case '{case.id_}'"
        )
        self.logger.debug("%s: %s", self.name, self.feedback_message)
        return Status.SUCCESS

    def _find(self, case: VulnerabilityCase) -> FoundEmbargoTarget:
        """The target of the act on *case*.

        Raises:
            VultronNotFoundError: The request names nothing this store
                holds; the trigger's not-found result.
            VultronValidationError: What it names is not what the act needs.
            VultronInvalidStateTransitionError: The case's state refuses
                the act.
        """
        raise NotImplementedError

    def _published(self, found: FoundEmbargoTarget) -> dict[ActKey, object]:
        """The value of each key of :attr:`PUBLISHED`, from *found*."""
        return {}


class _FindEmbargoAnswerTargetNode(_FindEmbargoTargetNode):
    """Find the Invite an accept or reject answers, and publish its embargo.

    Reads the optional ``/proposal_id`` the request names, seeded with
    ``/case_id``: an open proposal, or the actor's received Invite for the
    embargo in force, loaded through the trigger port (EP-09-012).  With
    none, the earliest-expiring open proposal is answered (EP-08-002).
    Publishes ``/embargo_id`` for the answer's nodes.  Refuses with the
    trigger's not-found or validation result when no Invite can be
    answered (:func:`resolve_embargo_answer_target`) or the embargo it
    proposes is not stored.  A subclass names the semantic type the act
    asserts (:meth:`_asserted_type`).
    """

    READS = (CASE_ID, PROPOSAL_ID)
    PUBLISHED = (EMBARGO_ID,)
    READS_TRIGGER_PORT = True

    def _find(self, case: VulnerabilityCase) -> FoundEmbargoAnswer:
        assert self.datalayer is not None
        assert self.actor_id is not None
        target = resolve_embargo_answer_target(
            case,
            optional_act_value(self, PROPOSAL_ID, str),
            self.actor_id,
            self.datalayer,
            self._trigger_port(),
        )
        if self.datalayer.read(target.embargo_id) is None:
            raise VultronValidationError(
                f"Could not resolve EmbargoEvent '{target.embargo_id}'."
            )
        return FoundEmbargoAnswer(
            asserted_type=self._asserted_type(case, target.embargo_id),
            subject_id=target.invite_id,
            invite_id=target.invite_id,
            embargo_id=target.embargo_id,
        )

    def _asserted_type(self, case: VulnerabilityCase, embargo_id: str) -> str:
        """The semantic type the executing actor's answer asserts."""
        raise NotImplementedError

    def _published(self, found: FoundEmbargoTarget) -> dict[ActKey, object]:
        return {EMBARGO_ID: found.embargo_id}


class FindEmbargoAcceptTargetNode(_FindEmbargoAnswerTargetNode):
    """The accept trigger's lookup: the answered Invite, and which act it is.

    A participant's accept is its own consent,
    ``Accept(Invite(EmbargoEvent))``.  The case owner's accept is its
    activation of the proposal, ``Update(EmbargoEvent{status: ACTIVE})``
    (ADR-0180), unless its row for the proposal reads ``DECLINED``: the
    CASE_MANAGER refuses an activation from a decline (MSM-07-037), so its
    accept changes its answer first and a later one activates.
    """

    def _asserted_type(self, case: VulnerabilityCase, embargo_id: str) -> str:
        assert self.datalayer is not None
        assert self.actor_id is not None
        if is_case_owner(case, self.actor_id) and not owner_declined_embargo(
            self.datalayer, case, embargo_id
        ):
            return EMBARGO_ACTIVATION_SEMANTIC_TYPE
        return MessageSemantics.ACCEPT_INVITE_TO_EMBARGO_ON_CASE.value


class FindEmbargoRejectTargetNode(_FindEmbargoAnswerTargetNode):
    """The reject trigger's lookup: the answered Invite, and which act it is.

    A participant's reject is its own consent,
    ``Reject(Invite(EmbargoEvent))``; the case owner's is its rejection of
    the proposal, ``Update(EmbargoEvent{status: REJECTED})`` (ADR-0122).
    """

    def _asserted_type(self, case: VulnerabilityCase, embargo_id: str) -> str:
        assert self.actor_id is not None
        if is_case_owner(case, self.actor_id):
            return EMBARGO_PROPOSAL_REJECTION_SEMANTIC_TYPE
        return MessageSemantics.REJECT_INVITE_TO_EMBARGO_ON_CASE.value


class FindEmbargoToWithdrawNode(_FindEmbargoTargetNode):
    """The withdraw trigger's lookup: the embargo in force (EP-09-013).

    Withdrawing is not answering, so no Invite is named.  Publishes
    ``/embargo_id``.  Refuses, as the CASE_MANAGER would refuse the
    ``Leave(EmbargoEvent)`` (MSM-07-010), an actor with no participant
    record (not found), and one with no embargo in force, whose row for it
    is not ``AGREED``, or that is the case owner (an invalid transition)
    (:func:`resolve_embargo_to_withdraw`).
    """

    PUBLISHED = (EMBARGO_ID,)

    def _find(self, case: VulnerabilityCase) -> FoundEmbargoWithdrawal:
        assert self.datalayer is not None
        assert self.actor_id is not None
        embargo_id = resolve_embargo_to_withdraw(
            case, self.actor_id, self.datalayer
        )
        return FoundEmbargoWithdrawal(
            asserted_type=MessageSemantics.WITHDRAW_FROM_EMBARGO_ON_CASE.value,
            subject_id=embargo_id,
            embargo_id=embargo_id,
        )

    def _published(self, found: FoundEmbargoTarget) -> dict[ActKey, object]:
        return {EMBARGO_ID: found.embargo_id}


class ChooseTriggerTerminationNode(_FindEmbargoTargetNode):
    """The terminate trigger's lookup: how the act ends the embargo in force.

    Reads ``/requested_termination``, seeded from the request.  The
    embargo ends with it, unless the embargo in force has reached its end
    time at the act's instant: then it ends with ``END_TIME_REACHED``
    whatever was asked (EMB-13-003), so the trigger's own tree takes the
    end-time path (BT-15-003).  Publishes the chosen termination as
    ``/termination``.  Refuses an ``END_TIME_REACHED`` request before the
    end time, on every actor, so a participant never asks the CASE_MANAGER
    for one (ADR-0122), and an embargo in force that is not stored as an
    ``EmbargoEvent``.  With no embargo in force nothing is refused here: an
    end-time request is answered as already done, and an early one is
    refused by the tree's own guard.
    """

    READS = (CASE_ID, REQUESTED_TERMINATION)
    SEEDED = (REQUESTED_TERMINATION,)
    PUBLISHED = (TERMINATION,)

    def _find(self, case: VulnerabilityCase) -> FoundEmbargoTermination:
        assert self.datalayer is not None
        embargo_id = case.active_embargo_id
        if embargo_id is not None:
            require_embargo_event(self.datalayer.read(embargo_id), embargo_id)
        requested = act_value(self, REQUESTED_TERMINATION, EmbargoTermination)
        at = self._require_act_instant()
        termination = requested
        if not requested.is_end_time_reached and embargo_end_time_passed(
            case, at
        ):
            self.logger.info(
                "Actor '%s': embargo on case '%s' has reached its end time —"
                " ending it with END_TIME_REACHED, not the requested early"
                " cause %s",
                self.actor_id,
                case.id_,
                requested.cause.kind,
            )
            termination = EmbargoTermination.end_time_reached()
        if violations := termination_timing_violations(case, termination, at):
            raise VultronInvalidStateTransitionError(
                f"Case '{case.id_}': " + "; ".join(violations)
            )
        return FoundEmbargoTermination(
            asserted_type=MessageSemantics.TERMINATE_EMBARGO_ON_CASE.value,
            subject_id=embargo_id,
            embargo_id=embargo_id,
            termination=termination,
        )

    def _published(self, found: FoundEmbargoTarget) -> dict[ActKey, object]:
        assert isinstance(found, FoundEmbargoTermination)
        return {TERMINATION: found.termination}


class EmbargoTriggerRepeatIsPendingNode(PendingRepeatNode):
    """SUCCESS when the same embargo ask is still pending (SYNC-11-002).

    Keyed by the semantic type and the subject the trigger's lookup
    recorded (:class:`FoundEmbargoTarget`), so the check runs in the tree,
    after the lookups and ahead of the case clock decisions.  A target with
    no subject is never a repeat.
    """

    def _repeat_of(self) -> tuple[str, str] | None:
        found = found_embargo_target(self._result_out, FoundEmbargoTarget)
        if found.subject_id is None:
            return None
        return found.asserted_type, found.subject_id


class EmbargoTriggerAssertsNode(py_trees.behaviour.Behaviour):
    """SUCCESS when the trigger's act asserts *asserted_type*, else FAILURE.

    The condition of the trigger tree's fork between the case owner's
    decision and a participant's own answer: it reads the semantic type the
    trigger's lookup recorded (:class:`FoundEmbargoTarget`), so the fork
    asks the same question the pending-repeat check and the result keyed.

    Args:
        result_out: The trigger's output dict.
        asserted_type: The act the arm it guards is.
        name: Node name; defaults to the class name.
    """

    def __init__(
        self,
        result_out: dict[str, object],
        asserted_type: str,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or type(self).__name__)
        self._result_out = result_out
        self._asserted_type = asserted_type

    def update(self) -> Status:
        found = found_embargo_target(self._result_out, FoundEmbargoTarget)
        holds = found.asserted_type == self._asserted_type
        self.feedback_message = (
            f"the act asserts {found.asserted_type}"
            f" ({'is' if holds else 'is not'} {self._asserted_type})"
        )
        return Status.SUCCESS if holds else Status.FAILURE


class TerminationEndsAtEndTimeNode(DataLayerConditionWithPorts):
    """SUCCESS when the act ends the embargo at its end time, else FAILURE.

    Reads ``/termination``, published by :class:`ChooseTriggerTerminationNode`:
    an ``END_TIME_REACHED`` termination takes the idempotent end-time path,
    which answers an embargo already ended as done (ADR-0122).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(TERMINATION),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or type(self).__name__)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(TERMINATION)

    def update(self) -> Status:
        termination = act_value(self, TERMINATION, EmbargoTermination)
        if termination.is_end_time_reached:
            return Status.SUCCESS
        return Status.FAILURE


def fork_on_embargo_act(
    name: str,
    result_out: dict[str, object],
    asserted_type: str,
    when_asserted: py_trees.behaviour.Behaviour,
    otherwise: py_trees.behaviour.Behaviour,
) -> py_trees.composites.Sequence:
    """One tree for every act: *when_asserted* or *otherwise*, at tick time.

    The accept and reject triggers' fork (BT-25): the act their lookup found
    (:class:`FoundEmbargoTarget`) is the case owner's decision for the case,
    *asserted_type* (its activation, ADR-0180, or its rejection of the
    proposal, ADR-0122), which runs *when_asserted*, or a participant's own
    answer, which runs *otherwise* (:func:`fork_on`).  Exactly one arm runs,
    and a failure in it fails the tree with its own reason.
    """
    return fork_on(
        name,
        lambda condition_name: EmbargoTriggerAssertsNode(
            result_out, asserted_type, name=condition_name
        ),
        when_true=[when_asserted],
        when_false=[otherwise],
    )
