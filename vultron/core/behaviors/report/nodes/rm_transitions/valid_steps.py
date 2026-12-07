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

"""The steps :class:`~.valid.TransitionRMtoValid` composes (BT-25-001).

Each is a leaf of the node's one fixed subtree: the report-link check, the
sender's move check (trigger side), the already-recorded guard of the
participant write, and the link latch.  The participant write itself is
:class:`~vultron.core.behaviors.case.nodes.participant.status.CreateParticipantStatusNode`,
the sole ``ParticipantStatus`` writer (ADR-0089).

The case comes from ``/case_id`` and the report from ``/report_id``
(BT-25-003).  The sender comes from the node that composes the step, which
holds it until the sender moves to ``/sender_id`` with the rest of the
report-phase nodes (#6581).
"""

from typing import Protocol

from py_trees.common import Status

from vultron.core.behaviors.case.nodes.case_lookup import CaseIdInputPortMixin
from vultron.core.behaviors.case.nodes.participant.common import (
    resolve_participant_state_from_dl,
)
from vultron.core.behaviors.case.nodes.participant.trigger_validation import (
    check_participant_status_move,
)
from vultron.core.behaviors.helpers import (
    DataLayerActionWithPorts,
    DataLayerConditionWithPorts,
)
from vultron.core.behaviors.helpers.case_resolution import peek_case
from vultron.core.behaviors.node_logger import fail_with_reason
from vultron.core.behaviors.report.nodes.report_key import (
    ReportIdInputPortMixin,
)
from vultron.core.behaviors.report.nodes.rm_transitions.report_phase import (
    _read_report_case_link,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.states.rm import RM, is_rm_write_permitted

__all__ = [
    "LatchReportLinkValidNode",
    "ParticipantAlreadyValidNode",
    "ReportLinkMayBecomeValidNode",
    "ParticipantMayBecomeValidNode",
]


class _NamesSender(Protocol):
    """The node a step is part of, which names the sender."""

    @property
    def sender_actor_id(self) -> str | None: ...


class ReportLinkMayBecomeValidNode(
    ReportIdInputPortMixin, DataLayerConditionWithPorts
):
    """SUCCESS when the report link may move to ``RM.VALID``.

    It runs before the participant is touched, so an illegal source state
    cannot strand the participant at VALID while the link, the record
    ``CheckRMStateValid`` reads, stays behind (issue #3267).  An absent link
    is checked as a new one and passes: a store can reach the VALID
    transition with no link (issue #3283), and the latch leaves it absent.
    """

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        link = _read_report_case_link(self.datalayer, self.report_id)
        if link is None:
            self.logger.info(
                "%s: no ReportCaseLink for report '%s'; advancing the"
                " participant without latching an absent (report-scoped)"
                " link (issue #3283)",
                self.name,
                self.report_id,
            )
            link = VultronReportCaseLink(report_id=self.report_id)
        if not is_rm_write_permitted(link.rm_state, RM.VALID):
            return fail_with_reason(
                self, f"Invalid RM transition {link.rm_state!r} → {RM.VALID!r}"
            )
        return Status.SUCCESS


class _ParticipantStepBase(CaseIdInputPortMixin, DataLayerConditionWithPorts):
    """A step about the sender's participant in the case on ``/case_id``."""

    def __init__(self, owner: _NamesSender, name: str) -> None:
        super().__init__(name=name)
        self._owner = owner


class ParticipantMayBecomeValidNode(_ParticipantStepBase):
    """SUCCESS when the sender may move to ``RM.VALID``; writes nothing.

    The trigger side sends the validation and leaves the record to the
    CASE_MANAGER, so the move is checked here as the write would check it
    (RSH-08-006, RSH-08-012, BTND-10-002).
    """

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        sender_actor_id = self._owner.sender_actor_id
        if sender_actor_id is None:
            # One actor path to trace: the trigger names its sender
            # (BTND-10-005, ADR-0089); no blackboard actor fallback.  A
            # trigger that names none is a wiring defect, so ERROR.
            self.feedback_message = "no sender_actor_id to check the move for"
            self.logger.error("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE
        case_id = self._resolve_case_id()
        if case_id is None:
            return Status.FAILURE
        case, failure = self._require_case(case_id)
        if failure is not None:
            return failure
        return (
            check_participant_status_move(
                self,
                self.datalayer,
                case,
                actor_id=sender_actor_id,
                rm_state=RM.VALID,
            )
            or Status.SUCCESS
        )


class ParticipantAlreadyValidNode(_ParticipantStepBase):
    """SUCCESS when the sender's participant already records ``RM.VALID``.

    The guard of the participant write: a restated VALID is a confirmation,
    recorded once (RSH-08-002).  In a store with no link to latch, the link
    check cannot short-circuit, so without it a redelivery appends a rung.
    Without a sender, ``/case_id`` or the case, or for a participant the
    case does not hold, it fails and the write runs and reports the outcome
    once itself (ADR-0087 Regime 1; :func:`peek_case`).
    """

    def update(self) -> Status:
        case_id = self._case_id
        case = peek_case(self, case_id)
        if case is None:
            return fail_with_reason(self, "no case to read the RM state in")
        assert self.datalayer is not None
        sender_actor_id = self._owner.sender_actor_id
        participant_id = (
            None
            if sender_actor_id is None
            else case.actor_participant_index.get(sender_actor_id)
        )
        if participant_id is None:
            return fail_with_reason(
                self, "no sender participant to read the RM state of"
            )
        current_rm, _, _ = resolve_participant_state_from_dl(
            self.datalayer, participant_id
        )
        if current_rm != RM.VALID:
            return fail_with_reason(
                self, f"sender participant is at {current_rm!r}, not VALID"
            )
        self.logger.debug(
            "%s: participant already RM.VALID in case '%s'; no new"
            " ParticipantStatus (RSH-08-002)",
            self.name,
            case_id,
        )
        return Status.SUCCESS


class LatchReportLinkValidNode(
    ReportIdInputPortMixin, DataLayerActionWithPorts, StateWriteCapable
):
    """Save ``RM.VALID`` on the report link, when the store holds one.

    It runs only after the participant advanced (ID-04-005: the case-scoped
    write precedes the link latch).  An absent link stays absent: the link
    is report-scoped per store, so latching it for the first participant in
    the CaseActor's store would make ``CheckRMStateValid`` short-circuit
    every sibling's validate (issue #3283 / #3266).
    """

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        link = _read_report_case_link(self.datalayer, self.report_id)
        if link is None:
            self.logger.info(
                "RM → VALID for participant on report '%s' (report link left"
                " unlatched: it was absent — issue #3283)",
                self.report_id,
            )
            return Status.SUCCESS
        link.rm_state = RM.VALID
        self.datalayer.save(link)
        self.logger.info("RM → VALID for report '%s'", self.report_id)
        return Status.SUCCESS
