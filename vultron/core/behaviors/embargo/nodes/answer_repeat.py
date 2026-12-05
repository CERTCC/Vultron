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

"""The CASE_MANAGER's repeat guard for an answer to an embargo Invite (#4597).

An answer is idempotent per participant and invitation (CM-13-005,
HP-01-014): a second ``Accept`` or ``Reject`` of the same embargo Invite by
the same actor, whatever its activity id, changes no state, adds no ledger
entry and sends no message.  The consent row is the durable evidence of the
first answer, so the guard reads it.  A *different* answer is a consent change,
not a repeat, and is admitted.

Provides:

- :class:`EmbargoAnswerNotRecordedNode` — precondition guard that fails, with
  :attr:`~EmbargoAnswerNotRecordedNode.is_repeat` set, when the sender's row
  for the embargo already holds the answer.
- :func:`case_manager_admits_embargo_answer_guard` — that guard, for a
  received answer tree's ``precondition_guards``.
"""

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import CASE_ID, EMBARGO_ID, SENDER_ID
from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.idempotency import FlaggedRepeatGuardMixin
from vultron.core.models.case import VulnerabilityCase
from vultron.core.services.embargo_lifecycle.pec import (
    find_actor_participant,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.errors import VultronWiringError

#: The row state each answer leaves behind: ``Accept`` → ``AGREED``,
#: ``Reject`` → ``DECLINED`` (CM-18-003).
ANSWER_STATES = frozenset(
    {EmbargoConsentState.AGREED, EmbargoConsentState.DECLINED}
)


class EmbargoAnswerNotRecordedNode(
    FlaggedRepeatGuardMixin, DataLayerConditionWithPorts
):
    """Guard: the sender's consent row does not already hold this answer.

    SUCCESS when the answering actor's row for the embargo is in any state
    other than *answer* — the answer is new, or it changes the consent — and
    when the actor has no participant record or no row for the embargo here:
    no earlier answer is recorded, so this is not a repeat, and the effect
    path decides what such an answer means.

    FAILURE with :attr:`is_repeat` set when the row already holds *answer*:
    the sender answered this invitation this way before, so the commit would
    add an entry that records no change and the effects would re-announce it
    (CM-13-005, HP-01-014).  The handler reports the run as ``SKIPPED``.

    Keyed on the identity of the answer being adjudicated — the sender and the
    embargo its Invite proposed, the same key the effect writes — never on the
    activity id, which a repeat sent under a new id does not share.

    Read-only, so it runs in ``precondition_guards`` ahead of the guarded
    commit (CLP-10-006, CLP-10-009).  The case is read from ``/case_id``,
    the embargo from ``/embargo_id`` and the answering actor, the answer's
    sender, from ``/sender_id`` (BTND-01-008).
    """

    _REPEAT_FLAG = "is_repeat"

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID, EMBARGO_ID, SENDER_ID),
    }

    def __init__(
        self,
        answer: EmbargoConsentState,
        name: str | None = None,
    ) -> None:
        if answer not in ANSWER_STATES:
            raise VultronWiringError(
                f"EmbargoAnswerNotRecordedNode: answer must be one of"
                f" {sorted(ANSWER_STATES)}, not '{answer}'"
            )
        super().__init__(name=name or self.__class__.__name__)
        self.answer = answer
        self.is_repeat = False
        """``True`` when the last run found this answer already recorded: a
        benign no-op, not a refusal."""

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID, EMBARGO_ID, SENDER_ID)

    def initialise(self) -> None:
        super().initialise()
        self.case_id: str = act_value(self, CASE_ID, str)
        self.embargo_id: str = act_value(self, EMBARGO_ID, str)
        self.answering_actor_id: str = act_value(self, SENDER_ID, str)

    def _recorded_state(self) -> EmbargoConsentState | None:
        """The sender's row state for the embargo, or ``None`` when it has none."""
        assert self.datalayer is not None
        # The guards ahead of this one report a missing case (ADR-0087).
        case = self.datalayer.read(self.case_id)
        if not isinstance(case, VulnerabilityCase):
            return None
        resolved = find_actor_participant(
            self.datalayer, case, self.answering_actor_id
        )
        if resolved is None or resolved[1].missing_rows([self.embargo_id]):
            return None
        return resolved[1].consent_for(self.embargo_id)

    def update(self) -> Status:
        self.is_repeat = False
        if (f := self._require_datalayer()) is not None:
            return f
        if self._recorded_state() != self.answer:
            return Status.SUCCESS
        self.is_repeat = True
        verb = (
            "accepted"
            if self.answer is EmbargoConsentState.AGREED
            else "declined"
        )
        self.feedback_message = (
            f"'{self.answering_actor_id}' already {verb} embargo"
            f" '{self.embargo_id}' on case '{self.case_id}' — repeat,"
            " nothing to apply (CM-13-005, HP-01-014)"
        )
        self.logger.info("%s: %s", self.name, self.feedback_message)
        return Status.FAILURE


def case_manager_admits_embargo_answer_guard(
    case_id: str,
    embargo_id: str,
    answering_actor_id: str,
    answer: EmbargoConsentState,
) -> py_trees.behaviour.Behaviour:
    """Precondition guard: at the CASE_MANAGER, the answer is not a repeat.

    The guard carries no role gate of its own, so the *caller* bounds it to
    the manager, and which way depends on what the caller declares
    (HP-01-038):

    - :func:`~vultron.core.behaviors.embargo.answer_trees.accept_invite_to_embargo_tree`
      declares the CASE_MANAGER path alone, so the path stage has already
      refused every other receiver and the guard is passed bare.
    - :func:`~vultron.core.behaviors.embargo.answer_trees.reject_invite_to_embargo_tree`
      also declares the participant-replica path, because the CASE_MANAGER's
      own ``Reject`` must reach the participant it refuses (EP-09-017,
      EP-09-019), so it wraps the guard in ``OnPaths.at_case_manager(...)``.

    Nothing in the factory enforces that choice: run at a replica the guard
    reads that replica's own consent rows, and would refuse a delivery
    EP-09-019 requires be admitted.  A new caller that declares any path
    besides the CASE_MANAGER's MUST wrap it.  Only the CASE_MANAGER records
    an answer (BT-17-001), and this keeps a repeat from being committed or
    announced; a replica is reported as a refusal (HP-01-005) rather than as
    a repeat.
    """
    return with_act_keys(
        EmbargoAnswerNotRecordedNode(
            name="EmbargoAnswerNotRecorded", answer=answer
        ),
        {
            CASE_ID: case_id,
            EMBARGO_ID: embargo_id,
            SENDER_ID: answering_actor_id,
        },
    )


__all__ = [
    "ANSWER_STATES",
    "EmbargoAnswerNotRecordedNode",
    "case_manager_admits_embargo_answer_guard",
]
