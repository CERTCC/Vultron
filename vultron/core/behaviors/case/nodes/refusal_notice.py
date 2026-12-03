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

"""The CASE_MANAGER's refusal notice to the asserting participant (ADR-0141).

When a precondition guard at the CASE_MANAGER refuses an assertion, nothing is
committed (CLP-04-007), so the participant would never learn its assertion
had no effect.  :class:`EmitRefusalNoticeNode` tells it: one ``Refuse`` of the
refused activity, inline, threaded by ``inReplyTo``, addressed to the asserter
alone and carrying the refusing guard's reason in ``summary`` (CLP-02-005,
CLP-05-001).  :class:`ClearRefusedAssertionNode` is the participant's side:
it closes the pending assertion the notice answers (CLP-06-006), and
:class:`ResumeOutboundSequenceNode` moves its sender sequence up to the number
a notice names (SYNC-21-007).

The node is a refusal effect, and the factory adds it itself:
:func:`~vultron.core.behaviors.case.receive_activity_tree.create_receive_activity_tree`
puts :func:`refusal_notice` ahead of a tree's own ``refusal_effects`` in every
tree that commits to a case and has precondition guards, so no tree writes
its own copy (CS-22-001).  A tree goes without it only by passing a
registered :class:`RefusalNoticeExemption` that says what answers its
refusals instead: :data:`REFUSAL_NOTICE_EXEMPTIONS` is the whole list, and
``test/architecture/test_received_tree_refusal_notice.py`` pins which tree
uses each one.
The factory runs the notice when a precondition guard refuses, only at the
case's CASE_MANAGER, never for a repeat reported ``SKIPPED`` or a redelivery
(CLP-10-042, CLP-10-044).  A sender-guard refusal is answered by the
subclass in :mod:`~vultron.core.behaviors.case.nodes.standing_refusal_notice`,
to a participant only (CLP-05-010).  The close-case tree
also passes :func:`refusal_notice` as its optional ``post_close_reply``,
which the post-close stage runs ahead of intake (CM-23-057); the notice then
embeds the received event's own body.  It writes no state: the notice's
id is derived from the CASE_MANAGER and the refused activity, so a retry
queues it once (ID-04-004, OX-06-002).

Blackboard contract (BTND-03-003):

- ``activity`` (READ, ``/activity``): the received
  :class:`~vultron.core.models.events.base.VultronEvent`.  The refused
  activity is the body this receiver holds for it, embedded verbatim
  (CLP-10-017, ADR-0149); the event's sender is the asserter.
"""

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any, Final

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
    EXPECTED_SENDER_SEQUENCE,
    REFUSAL_REASON,
    REFUSED_ACTIVITY_ID,
    SENDER_ID,
)
from vultron.core.behaviors.case.nodes.case_lookup import (
    CaseIdInputPortMixin,
)
from vultron.core.behaviors.case.nodes.diversion_stage import Diversion
from vultron.core.behaviors.case.nodes.path_branch import OnPaths
from vultron.core.behaviors.case.nodes.refusal_stage import (
    enclosing_refusal_reason,
    enclosing_refusal_stage,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.exemption_registry import require_registered
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.models.events.base import VultronEvent
from vultron.core.models.pending_assertion import (
    PendingAssertion,
    get_pending_assertion_store,
)
from vultron.core.models.refusal_wording import without_refusal_group
from vultron.core.services.received_activity import held_received_body
from vultron.core.sync_helpers import resume_sender_sequence_at
from vultron.errors import VultronActivityConstructionError, VultronWiringError
from vultron.primitives import NonEmptyString

__all__ = [
    "ClearRefusedAssertionNode",
    "EmitRefusalNoticeNode",
    "REFUSAL_NOTICE_EXEMPTIONS",
    "RefusalNoticeExemption",
    "ResumeOutboundSequenceNode",
    "refusal_effects_with_notice",
    "refusal_notice",
]


class RefusalNoticeExemption(BaseModel):
    """One recorded decision that a received tree sends no refusal notice.

    Attributes:
        name: Short stable name of the decision.
        reason: Why the tree is correct without the notice, and what
            answers its refusals instead.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: NonEmptyString
    reason: NonEmptyString


#: Every registered exemption, by name.  The factory refuses any other.
#: Empty: every received tree that commits to a case and has precondition
#: guards answers their refusal with the notice.  The close-case tree's
#: CM-23-011 refusal is answered by the notice too (ADR-0196), so it needs
#: no exemption.  Registering one is a decision, pinned in
#: ``test/architecture/test_received_tree_refusal_notice.py``.
REFUSAL_NOTICE_EXEMPTIONS: Final[Mapping[str, RefusalNoticeExemption]] = (
    MappingProxyType({})
)


def refusal_effects_with_notice(
    name: str,
    case_id: str | None,
    guards: Sequence[py_trees.behaviour.Behaviour | Diversion | OnPaths],
    refusal_effects: list[py_trees.behaviour.Behaviour],
    exemption: RefusalNoticeExemption | None,
    *,
    run_time_case: bool = False,
) -> list[py_trees.behaviour.Behaviour]:
    """A received tree's refusal effects, the refusal notice first (CLP-02-005).

    A tree that commits to *case_id* and has precondition *guards* answers
    their refusal with the refusal notice to the asserter (CLP-05-001), ahead
    of the tree's own *refusal_effects*.  An exempt tree keeps only its own;
    so does a tree with no guards or no case, which refuses no assertion at
    the CASE_MANAGER before a commit.  A tree with a :class:`Diversion`
    takes the notice too: a diverted delivery has already been answered, so
    the refusal stage runs no refusal effect for it, and the notice answers
    only the refusals the guards make (CLP-10-026).
    :func:`~vultron.core.behaviors.case.receive_activity_tree.create_receive_activity_tree`
    calls it with the tree's *name*.

    Raises:
        VultronWiringError: *exemption* is not registered in
            :data:`REFUSAL_NOTICE_EXEMPTIONS`, or the tree would send no
            notice without it (no case or no guards), so it exempts nothing.
    """
    where = f"create_receive_activity_tree({name})"
    guarded = bool(guards)
    # A case the tree's lookup publishes is the tree's case too; the notice
    # then reads it from ``/case_id`` (BT-25-009).
    commits = case_id is not None or run_time_case
    if exemption is None:
        if not commits or not guarded:
            return refusal_effects
        return [refusal_notice(case_id), *refusal_effects]
    require_registered(
        exemption,
        REFUSAL_NOTICE_EXEMPTIONS,
        where=where,
        kind="refusal-notice",
        registry_name="REFUSAL_NOTICE_EXEMPTIONS",
        spec_id="CLP-02-005",
    )
    if not commits or not guarded:
        raise VultronWiringError(
            f"{where}: refusal-notice exemption {exemption.name!r} exempts"
            " nothing — the tree has no precondition guards or no case to"
            " commit to (CLP-02-005)"
        )
    return refusal_effects


class EmitRefusalNoticeNode(CaseIdInputPortMixin, _EmitSingleActivityBase):
    """Queue the refusal notice for the received activity a guard refused.

    Reads the received event from ``/activity`` and the refusing guard's
    reason from the enclosing
    :class:`~vultron.core.behaviors.case.nodes.refusal_stage.PreconditionGuardStage`.
    Returns ``FAILURE`` when either is missing or the notice cannot be built;
    the refusal stage logs that at WARNING and the delivery is still refused
    for the guard's reason.

    A diversion that refuses the delivery as part of its own answer, beside
    an act of the CASE_MANAGER's that a refusal effect may not make
    (CLP-10-048), passes *reason_from*: the diversion's condition, whose
    ``feedback_message`` is then the reason (CLP-10-026; the re-invite of
    EMB-17-003 beside MSM-07-012's refusal).

    Subclasses :class:`_EmitSingleActivityBase`; only ``_call_factory`` and
    ``_on_success`` are overridden (BTND-07-005, BTND-07-009).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        "activity": PortInformation(data_type=object, required=True),
    }

    #: The refused body is the sender's, and one the refusal turned away may
    #: not rebuild as the notice's inline activity: the notice then fails,
    #: and the delivery is still refused for the guard's reason (CLP-10-022).
    _EXPECTED_BUILD_ERRORS = (VultronActivityConstructionError,)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {**super()._domain_port_remappings(), "activity": "/activity"}

    def __init__(
        self,
        name: str | None = None,
        *,
        reason_from: py_trees.behaviour.Behaviour | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._case_id: str | None = None
        self._reason_from = reason_from
        self._event: object | None = None
        self._asserter: str | None = None
        self._refused_id: str | None = None
        self._reason: str | None = None

    def initialise(self) -> None:
        super().initialise()
        self._event = self._try_get_input("activity")

    def update(self) -> Status:
        """Queue the notice, unless the asserter is this CASE_MANAGER itself.

        A CASE_MANAGER that refuses its own activity (a Leave it may not
        send, CM-23-010) already knows the reason: a notice to itself would
        only be refused on arrival, so none is sent.
        """
        event = self._event
        if isinstance(event, VultronEvent) and event.actor_id == self.actor_id:
            self.logger.debug(
                "CASE_MANAGER '%s' refused its own activity '%s'; no refusal"
                " notice to itself (CLP-05-001)",
                self.actor_id,
                event.activity_id,
            )
            return Status.SUCCESS
        return super().update()

    def _call_factory(self) -> tuple[str, str]:
        event = self._event
        if not isinstance(event, VultronEvent):
            raise VultronWiringError(
                f"{self.name}: no received activity on the blackboard to"
                " refuse (ARCH-15-001)"
            )
        reason = self._refusal_reason()
        assert self.trigger_activity_factory is not None
        assert self.actor_id is not None
        assert self.datalayer is not None
        self._asserter = event.actor_id
        self._refused_id = event.activity_id
        self._reason = reason
        return self.trigger_activity_factory.refusal_notice(
            case_id=self._case_id,
            actor=self.actor_id,
            refused_activity=self._refused_body(event),
            asserter=event.actor_id,
            reason=reason,
            at=self._require_act_instant(),
        )

    def _refused_body(self, event: VultronEvent) -> dict[str, Any]:
        """The refused activity's body, embedded as the asserter sent it.

        After intake, the body this receiver holds (CLP-05-001, DL-06-004,
        ADR-0149): the notice runs inside the run, before the outcome stage
        gives that body up for a receipt stub, so there is still a body to
        embed (CLP-10-018).  A refusal stage ahead of intake (the post-close
        stage, ADR-0154) runs before the receiver holds any record, so the
        notice embeds the received event's own body, the one intake would
        have recorded (CM-23-057).

        Raises:
            VultronWiringError: There is no body to embed.
        """
        assert self.datalayer is not None
        stage = enclosing_refusal_stage(self)
        if stage is not None and not stage.intake_ran:
            return event.received_body()
        return held_received_body(self.datalayer, event.activity_id)

    def _refusal_reason(self) -> str:
        """The reason the notice carries in ``summary`` (CLP-05-001).

        Raises:
            VultronWiringError: There is no reason to send: the node is not
                a refusal effect of a precondition-guard stage and names no
                *reason_from*, or that node has no ``feedback_message``.
        """
        if self._reason_from is None:
            reason = enclosing_refusal_reason(self)
            if reason is None:
                raise VultronWiringError(
                    f"{self.name}: not a refusal effect of a precondition-guard"
                    " stage, so there is no refusal reason to send (CLP-10-022)"
                )
            return reason
        if not self._reason_from.feedback_message:
            raise VultronWiringError(
                f"{self.name}: '{self._reason_from.name}' gave no reason for"
                " the refusal notice to send (CLP-05-001)"
            )
        return self._reason_from.feedback_message

    def _on_success(self, activity_id: str, activity_blob: str) -> None:
        self.logger.info(
            "CASE_MANAGER '%s' sent refusal notice '%s' to '%s' for activity"
            " '%s' on case '%s': %s (CLP-05-001)",
            self.actor_id,
            activity_id,
            self._asserter,
            self._refused_id,
            self._case_id,
            # The receiver's runner logged the refusal; this line is the
            # notice going out, so it keeps the facts without the group.
            self._reason and without_refusal_group(self._reason),
        )


def refusal_notice(case_id: str | None) -> py_trees.behaviour.Behaviour:
    """The refusal notice, for a received tree's ``refusal_effects``.

    Args:
        case_id: The case the refused activity concerns; the notice's
            ``context``.
    """
    # The node reads its case from ``/case_id``, seeded here (BTND-01-006).
    return with_case_id(
        EmitRefusalNoticeNode(name="EmitRefusalNotice"), case_id
    )


class ClearRefusedAssertionNode(DataLayerActionWithPorts):
    """Close the pending assertion a refusal notice answers (CLP-06-006).

    Runs at the participant that sent the refused activity, after the sender
    guard established that the notice came from the case's CASE_MANAGER
    (HP-01-006).  The assertion had no effect, so the participant marks its
    pending entry cleared and logs the refusal at WARNING with the refused
    activity, this actor and the reason.  It writes no case state and sends
    nothing: what to do next is for later behavior to decide (CLP-05-008,
    CLP-06-005).  A notice for an activity this actor holds no pending entry
    for clears nothing and still succeeds.

    Pending-assertion state is this actor's own in-memory record, not case
    state (CLP-06-002), so the node is not a state writer.

    The case, the refused activity and the notice's sender are read from
    ``/case_id``, ``/refused_activity_id`` and ``/sender_id``, and the
    notice's reason from ``/refusal_reason``, which a notice that gives none
    leaves unset (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(
            CASE_ID, REFUSED_ACTIVITY_ID, SENDER_ID, REFUSAL_REASON
        ),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(
            CASE_ID, REFUSED_ACTIVITY_ID, SENDER_ID, REFUSAL_REASON
        )

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.reason: str | None = None
        self.cleared: list[PendingAssertion] = []
        """The pending entries the last run cleared."""

    def initialise(self) -> None:
        super().initialise()
        self.case_id: str = act_value(self, CASE_ID, str)
        self.refused_activity_id: str = act_value(
            self, REFUSED_ACTIVITY_ID, str
        )
        self.sender_id: str = act_value(self, SENDER_ID, str)
        self.reason = optional_act_value(self, REFUSAL_REASON, str)

    def update(self) -> Status:
        self.cleared = []
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.actor_id is not None
        # The store's lookups read no clock (#5591); the clear is stamped
        # with the act's instant (ADR-0176).
        self.cleared = get_pending_assertion_store(
            self.actor_id
        ).clear_activity(
            self.case_id,
            self.refused_activity_id,
            at=self._require_act_instant(),
        )
        self.logger.warning(
            "CASE_MANAGER '%s' refused activity '%s' from actor '%s' on case"
            " '%s': %s; %d pending assertion(s) cleared, nothing re-sent"
            " (CLP-05-001, CLP-06-006)",
            self.sender_id,
            self.refused_activity_id,
            self.actor_id,
            self.case_id,
            # The refusal is the CASE_MANAGER's, logged by its runner; here
            # it is a fact the notice carried (SL-03-004).
            without_refusal_group(self.reason or "no reason given"),
            len(self.cleared),
        )
        return Status.SUCCESS


class ResumeOutboundSequenceNode(DataLayerActionWithPorts):
    """Resume the sender sequence at the number a refusal notice names.

    A CASE_MANAGER that refuses an activity for its ``senderSequence`` names
    the number it expects next as ``expectedSenderSequence`` (SYNC-21-015).
    Runs at the participant, after the sender guard established that the
    notice came from the case's CASE_MANAGER (HP-01-006), and moves this
    actor's counter for the case so its next activity is numbered no lower
    (SYNC-21-007).  It never moves the counter down, re-sends nothing and
    writes no case state (CLP-05-008): asserting the refused content again
    is the participant's own later act (SYNC-21-019).

    The counter is this actor's own bookkeeping (SYNC-21-020), not case
    state, so the node is not a state writer.

    The case, the notice's sender and the number it names are read from
    ``/case_id``, ``/sender_id`` and ``/expected_sender_sequence``
    (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerActionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, SENDER_ID, EXPECTED_SENDER_SEQUENCE),
    }

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, SENDER_ID, EXPECTED_SENDER_SEQUENCE)

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.moved = False
        """Whether the last run moved the counter."""

    def initialise(self) -> None:
        super().initialise()
        self.case_id: str = act_value(self, CASE_ID, str)
        self.sender_id: str = act_value(self, SENDER_ID, str)
        self.expected: int = act_value(self, EXPECTED_SENDER_SEQUENCE, int)

    def update(self) -> Status:
        self.moved = False
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.actor_id is not None
        assert self.datalayer is not None
        self.moved = resume_sender_sequence_at(
            self.datalayer, self.case_id, self.actor_id, self.expected
        )
        if self.moved:
            self.logger.info(
                "Actor '%s' resumes its sender sequence for case '%s' at %d,"
                " as CASE_MANAGER '%s' expects (SYNC-21-007)",
                self.actor_id,
                self.case_id,
                self.expected,
                self.sender_id,
            )
        else:
            self.logger.debug(
                "Actor '%s' is already at or past sender sequence %d for"
                " case '%s' (SYNC-21-007)",
                self.actor_id,
                self.expected,
                self.case_id,
            )
        return Status.SUCCESS
