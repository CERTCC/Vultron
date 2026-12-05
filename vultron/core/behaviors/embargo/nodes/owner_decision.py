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

"""The case owner's decision on an embargo proposal (ADR-0122, ADR-0199).

``Update(EmbargoEvent{status: ACTIVE})`` activates a proposal and
``Update(EmbargoEvent{status: REJECTED})`` rejects it.  These are the owner's
decisions for the case and have activities of their own, so
``Accept``/``Reject(Invite(EmbargoEvent))`` is always the sender's consent and
no node branches on the sender to know what a message means.

- :class:`IsOpenEmbargoProposalNode`,
  :class:`OwnerUpdateKeepsEmbargoTermsNode`,
  :class:`OwnerMayActivateEmbargoNode` — read-only guards ahead of the
  commit: the decision names an open proposal, changes none of its terms,
  and nothing refuses its activation, neither P/X/A nor the owner's own
  decline (CLP-10-009, MSM-07-037, ADR-0199).
- :class:`RejectEmbargoProposalLifecycleNode` — the ``STRICT`` register
  write, as the CASE_MANAGER (EP-09-008).  The activation commits first and
  copies (``activation_commit.py``, ADR-0124).
- :class:`SendOwnerEmbargoDecisionNode` — the owner's replica queues its
  decision to the CASE_MANAGER (PCR-08-001).
"""

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID, EMBARGO, EMBARGO_ID
from vultron.core.behaviors.embargo.nodes.invite_answer import (
    SendEmbargoInviteAnswerNode,
)
from vultron.core.behaviors.embargo.nodes.lifecycle import (
    _EmbargoLifecycleNode,
)
from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.models.embargo_apply import RegisterStep, RegisterStepKind
from vultron.core.models.embargo_consent_move import (
    assert_owner_has_not_declined,
)
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.predicates.embargo import pxa_is_embargo_eligible
from vultron.core.services.embargo_lifecycle import (
    EmbargoLifecycle,
    EmbargoLifecycleResult,
    owner_case_file,
)
from vultron.errors import VultronRefusalError


class IsOpenEmbargoProposalNode(DataLayerConditionWithPorts):
    """Guard: the owner's decision names an open proposal of the case.

    SUCCESS when ``embargo_id`` is a ``PROPOSED`` entry of the case's embargo
    register.  Anything else — the embargo in force, a proposal already
    decided or cancelled, an embargo the case never saw — has nothing left to
    decide, so the decision is refused before the commit and no replica is
    sent an entry it cannot replay (CLP-10-009, SYNC-12-001).  Read-only.
    The case is read from ``/case_id`` and the embargo from ``/embargo_id``
    (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, EMBARGO_ID),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, EMBARGO_ID)

    def initialise(self) -> None:
        super().initialise()
        self._case_id = act_value(self, CASE_ID, str)
        self._embargo_id = act_value(self, EMBARGO_ID, str)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        case, failure = self._require_case(self._case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        if self._embargo_id in case.proposed_embargo_ids:
            return Status.SUCCESS
        self.feedback_message = (
            f"embargo '{self._embargo_id}' is not an open proposal of case"
            f" '{self._case_id}' — nothing for the owner to decide"
        )
        self.logger.warning("%s: %s", self.name, self.feedback_message)
        return Status.FAILURE


class OwnerUpdateKeepsEmbargoTermsNode(DataLayerConditionWithPorts):
    """Guard: the owner's ``Update`` of the embargo changes no term of it.

    An ``Update(EmbargoEvent)`` changes the embargo's ``status``, and its
    termination when it ends; its terms change only by a revision proposal
    (ADR-0199).  FAILURE, naming each changed field, when the embargo the
    ``Update`` carries differs from the register's copy of it in anything
    else: a start or end time, a name, a ``replaces``.  The factory's
    refusal notice carries the reason (CLP-05-001).  Read-only and ahead of
    the commit, so a refused ``Update`` commits nothing (CLP-10-009).  In
    the owner's decision trees it runs after
    :class:`IsOpenEmbargoProposalNode`, which finds the proposal on the
    register, and an embargo not on it is refused.  With *admit_unheld*,
    as the termination tree builds it, an embargo the register does not
    hold has no terms to change, so it passes: a paused replica can be
    told of a revision's end before it holds the revision (CM-31-042).

    The case is read from ``/case_id`` and the carried embargo from
    ``/embargo`` (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, EMBARGO),
    }

    def __init__(
        self, name: str | None = None, *, admit_unheld: bool = False
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._admit_unheld = admit_unheld

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, EMBARGO)

    def initialise(self) -> None:
        super().initialise()
        self.case_id: str = act_value(self, CASE_ID, str)
        self._received = act_value(self, EMBARGO, EmbargoEvent)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        embargo_id = self._received.id_
        held = case.registered_embargo(embargo_id)
        if held is None and self._admit_unheld:
            self.feedback_message = (
                f"embargo '{embargo_id}' is not on the register of case"
                f" '{self.case_id}': no term to change"
            )
            return Status.SUCCESS
        if held is None:
            self.feedback_message = (
                f"embargo '{embargo_id}' is not on the register of case"
                f" '{self.case_id}'"
            )
        else:
            changed = self._received.changed_terms(held)
            if not changed:
                return Status.SUCCESS
            self.feedback_message = (
                f"the Update of embargo '{embargo_id}' on case"
                f" '{self.case_id}' changes {', '.join(changed)}: an Update"
                " of an embargo sets only its status, and its terms change"
                " only by a revision proposal (ADR-0199)"
            )
        self.logger.debug("%s: %s", self.name, self.feedback_message)
        return Status.FAILURE


class OwnerMayActivateEmbargoNode(DataLayerConditionWithPorts):
    """Guard: nothing refuses the owner's activation of this proposal.

    FAILURE when CS is public, exploited or attacked (EMB-02-002: no embargo
    is activated then), or when the case owner's row for the proposal reads
    ``DECLINED`` (MSM-07-037): the owner accepts the invitation first, so
    one activity never both decides the case and changes the owner's own
    answer (ADR-0180).  The reason it reports tells the owner so, and the
    factory's refusal notice carries it (CLP-05-001).  An owner whose row
    reads ``UNINVITED``, ``INVITED`` or ``TIMED_OUT`` is admitted, and the
    activation agrees for it (MSM-07-028).  Read-only and ahead of the
    commit, so a refused activation is never ledgered: a replica copies
    the entry's step and does not re-check either condition (CLP-10-009,
    SYNC-12-001, CM-23-016).  The case is read from ``/case_id`` and the
    embargo from ``/embargo_id`` (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, EMBARGO_ID),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, EMBARGO_ID)

    def initialise(self) -> None:
        super().initialise()
        self._case_id = act_value(self, CASE_ID, str)
        self._embargo_id = act_value(self, EMBARGO_ID, str)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        case, failure = self._require_case(self._case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)
        if not pxa_is_embargo_eligible(case.current_status.pxa.state):
            self.feedback_message = (
                f"case '{self._case_id}' is public, exploited or attacked:"
                f" embargo '{self._embargo_id}' is not activated (EMB-02-002)"
            )
        else:
            try:
                assert_owner_has_not_declined(
                    owner_case_file(self.datalayer, case), self._embargo_id
                )
            except VultronRefusalError as exc:
                # The decline, or a missing owner row (ADR-0122), refuses
                # the activation as ActivationAppliesNode does.
                self.feedback_message = str(exc)
            else:
                return Status.SUCCESS
        self.logger.warning("%s: %s", self.name, self.feedback_message)
        return Status.FAILURE


class RejectEmbargoProposalLifecycleNode(_EmbargoLifecycleNode):
    """Apply the owner's ``STRICT`` rejection of a proposal (ADR-0122).

    ``EmbargoLifecycle.reject_embargo_proposal``: ``REJECT`` the proposal's
    register entry and write no consent.  With P/X/A set, a rejection of the
    last revision is followed in the same act by the CASE_MANAGER's
    termination (``end_embargo_outliving_disclosure_bt``, EMB-04-002).  The
    case is read from ``/case_id`` and the embargo from ``/embargo_id``
    (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **_EmbargoLifecycleNode.INPUT_PORTS,
        **act_key_ports(CASE_ID, EMBARGO_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(CASE_ID, EMBARGO_ID),
        }

    def __init__(
        self,
        result_out: dict[str, object],
        name: str | None = None,
    ) -> None:
        super().__init__(result_out=result_out, name=name)

    def initialise(self) -> None:
        super().initialise()
        self._case_id_value = act_value(self, CASE_ID, str)
        self._embargo_id = act_value(self, EMBARGO_ID, str)

    def _case_id(self) -> str:
        return self._case_id_value

    def _transition(
        self,
        lifecycle: EmbargoLifecycle,
        actor_id: str,
    ) -> EmbargoLifecycleResult:
        return lifecycle.reject_embargo_proposal(
            case_id=self._case_id_value,
            embargo_id=self._embargo_id,
            actor_id=actor_id,
        )

    def _register_step(self) -> RegisterStep:
        """``REJECT`` of the proposal."""
        return RegisterStep(
            kind=RegisterStepKind.REJECT, embargo=self._embargo_id
        )


class SendOwnerEmbargoDecisionNode(SendEmbargoInviteAnswerNode):
    """Queue the case owner's decision on a proposal to the CASE_MANAGER.

    The owner's answer to an embargo Invite is its decision for the case, so
    it is sent as an ``Update`` of the ``EmbargoEvent`` setting its status
    to ``ACTIVE`` or ``REJECTED`` (ADR-0199), never as an answer to the
    Invite.  Both name, in ``inReplyTo``, the proposer's own Invite behind
    the received one, on ``/invite_id`` (RF-08-001, #6626).  Addressing and
    the raise-on-failure contract are :class:`SendEmbargoInviteAnswerNode`'s:
    the node is an arm's action in the EMB-15 response Selector, so a
    FAILURE must never fall through to the opposite answer.  The embargo is
    read from ``/embargo_id`` (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **SendEmbargoInviteAnswerNode.INPUT_PORTS,
        **act_key_ports(EMBARGO_ID),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(EMBARGO_ID),
        }

    def __init__(self, *, accept: bool, name: str | None = None) -> None:
        super().__init__(accept=accept, name=name)

    def initialise(self) -> None:
        super().initialise()
        self._embargo_id = act_value(self, EMBARGO_ID, str)

    @property
    def _verb(self) -> str:
        return "Activate" if self._accept else "RejectProposal"

    def _call_factory(
        self, actor_id: str, invite_id: str, case_manager_id: str
    ) -> tuple[str, object]:
        assert self.trigger_activity_factory is not None
        build = (
            self.trigger_activity_factory.activate_embargo
            if self._accept
            else self.trigger_activity_factory.reject_embargo_proposal
        )
        return build(
            embargo_id=self._embargo_id,
            proposal_id=invite_id,
            case_id=self._case_id,
            actor=actor_id,
            to=[case_manager_id],
            at=self._require_act_instant(),
        )


__all__ = [
    "IsOpenEmbargoProposalNode",
    "OwnerMayActivateEmbargoNode",
    "OwnerUpdateKeepsEmbargoTermsNode",
    "RejectEmbargoProposalLifecycleNode",
    "SendOwnerEmbargoDecisionNode",
]
