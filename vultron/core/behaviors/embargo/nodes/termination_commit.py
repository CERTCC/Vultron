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

"""The CASE_MANAGER's termination: decide, commit its ``Update``, then apply.

The terminate trigger, the end-time paths and the CS ``P``/``X``/``A``
cascades all end the embargo in force through
:class:`CommitAndApplyEmbargoTerminationNode` (BT-19-001).  It follows the
copy model (ADR-0124, #4294):

1. **Decide** —
   :func:`~vultron.core.services.embargo_lifecycle.decide_termination`
   names the embargo in force and resolves the termination (a threat
   signal's signals, an end time that is due); nothing is written.
2. **Trial, commit, apply** —
   :func:`~vultron.core.behaviors.embargo.copy_commit.commit_and_apply_embargo_entries`
   trial-applies the ``TERMINATE`` step through the one apply function,
   commits the ``Update(EmbargoEvent{status: TERMINATED})`` entry that
   carries it (ADR-0203), and only then saves the result.  The termination
   it stores is the one the ``Update`` states, its ``causedBy`` naming the
   ``Update`` (or, for a threat teardown a received status update started,
   that status update, EMB-13-018) and its ``summary`` set
   (:meth:`~vultron.core.models.embargo_termination.EmbargoTermination.stated`),
   so a replica copying the entry stores the same one (EMB-13-010).

The ``Update`` entry is the whole register step, the ``CANCEL`` of every open
proposal included (EP-08-004, ADR-0122): no other entry records a cancel, and
a termination writes no consent row.  A commit that fails therefore leaves
the register, EM and the consent rows as they were, and the queued
``Update`` is rolled back with the rest of the act (OX-03-002, ADR-0146), so
a retry can still end the embargo.
"""

from collections.abc import Callable
from typing import cast

from py_trees.common import Status
from py_trees.ports import PortInformation

from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
)
from vultron.core.behaviors.act_keys import TERMINATION
from vultron.core.behaviors.case_manager_commit import (
    _CommitCaseManagerActivityBase,
)
from vultron.core.behaviors.embargo.copy_commit import (
    PlannedEmbargoEntry,
    commit_and_apply_embargo_entries,
)
from vultron.core.behaviors.embargo.nodes.chosen_cause import act_termination
from vultron.core.behaviors.embargo.nodes.em_state import read_case_em_state
from vultron.core.behaviors.embargo.nodes.manager_commit import (
    EMBARGO_TEARDOWN_SEMANTIC_TYPE,
    EmbargoActivityBuilder,
)
from vultron.core.behaviors.narrative_log import log_em_transition
from vultron.core.behaviors.node_logger import fail_with_error
from vultron.core.behaviors.received_request import ReceivedRequestInputMixin
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models.embargo_apply import EmbargoCaseFile, RegisterStep
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    TerminationRequest,
    ThreatSignalTermination,
)
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.embargo_lifecycle import (
    EmbargoLifecycleResult,
    decide_termination,
)
from vultron.errors import (
    BtNodePreconditionError,
    VultronEntryRefusedError,
    VultronError,
    VultronRefusalError,
    VultronWiringError,
)


class CommitAndApplyEmbargoTerminationNode(
    ReceivedRequestInputMixin,
    _CommitCaseManagerActivityBase,
    StateWriteCapable,
):
    """End the embargo in force as the CASE_MANAGER, committing first.

    *termination*, read from ``/termination``, is how the embargo ends
    (ADR-0122); a ``ChosenTermination`` is read when this node runs
    (EMB-14-001).
    The CASE_MANAGER's own termination is claimed at the act's instant, read
    from the tree run when the node ticks (ADR-0176), so an
    ``END_TIME_REACHED`` one is judged against it.  *builder* is the trigger
    use case's own ``Update`` builder; ``None`` (the end-time
    check and the threat cascades) builds it through the trigger-activity
    factory, carrying the termination the ``TERMINATED`` embargo records (a
    threat cascade's signals and an end time included) (EMB-13-005).  The
    ``Update`` is addressed to nobody: every replica learns of it from the
    committed entry (EP-09-007), and the ``Announce(<the Update>)`` that
    follows tells everyone the embargo may have bound (EMB-19-001,
    CM-31-009, ADR-0203).

    FAILURE, with the error in ``result_out["error"]`` and nothing committed
    or written, when the decision or the trial apply refuses the termination.
    A commit that fails raises, as every CASE_MANAGER commit does
    (BT-14-001); nothing has been written by then.  On SUCCESS
    ``result_out`` holds ``em_before``, ``em_after`` and the
    ``lifecycle_result`` the trigger use case reports.

    The case is read from ``/case_id`` and *termination* from
    ``/termination`` (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **_CommitCaseManagerActivityBase.INPUT_PORTS,
        **act_key_ports(TERMINATION),
    }

    def __init__(
        self,
        result_out: dict[str, object],
        builder: EmbargoActivityBuilder | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(
            semantic_type=EMBARGO_TEARDOWN_SEMANTIC_TYPE,
            name=name,
        )
        self._result_out = result_out
        self._builder = builder
        self._step: RegisterStep | None = None
        self._applied: EmbargoCaseFile | None = None

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return {
            **super()._domain_port_remappings(),
            **act_key_remappings(TERMINATION),
        }

    def _build(self, to: list[str] | None) -> tuple[str, str]:
        if self._builder is not None:
            return self._builder(to)
        assert self._step is not None  # decided before the commit runs
        assert self.trigger_activity_factory is not None
        recorded = cast(EmbargoTermination, self._step.termination)
        return self.trigger_activity_factory.terminate_embargo(
            embargo_id=self._step.embargo_id,
            case_id=self._act_case_id(),
            actor=cast(str, self.actor_id),
            termination=recorded,
            to=to,
            # The received act whose adoption ended the embargo, else the act
            # that started the run's thread; none when this act starts it, as
            # a clock decision's does (RF-08-005).
            in_reply_to=self._followed_act_id(),
            at=self._require_act_instant(),
        )

    def _record(
        self, activity_id: str, send_and_commit: Callable[[], None]
    ) -> None:
        """Commit the built ``Update`` *activity_id*, then apply its step.

        The step's termination is stored as the ``Update`` states it, naming
        *activity_id* as ``causedBy`` unless it already names the status
        update that started a threat teardown (EMB-13-010, EMB-13-018).
        The helper repeats the trial on a fresh read, so a case changed since
        the decision is still refused before the commit.  A commit that fails
        raises past this: it is not a refusal (BT-14-001), and nothing has
        been written by then.
        """
        assert self._step is not None  # decided before the commit runs
        recorded = cast(EmbargoTermination, self._step.termination)
        stated = RegisterStep(
            kind=self._step.kind,
            embargo=self._step.embargo,
            termination=recorded.stated(activity_id),
        )
        self._applied = commit_and_apply_embargo_entries(
            cast(CasePersistence, self.datalayer),
            self._act_case_id(),
            [PlannedEmbargoEntry(change=stated, commit=send_and_commit)],
        )

    def _commit_update(self) -> EmbargoCaseFile:
        """Build, commit and apply the ``Update``: the base frame's ``update()``.

        Raises:
            BtNodePreconditionError: the frame returned FAILURE (the case
                vanished after the decision), so the entry did not commit.
            VultronEntryRefusedError: the repeated trial refused the step.
        """
        self._applied = None
        if super().update() != Status.SUCCESS or self._applied is None:
            raise BtNodePreconditionError(
                f"{self.name}: the termination Update of case"
                f" '{self._act_case_id()}' did not commit:"
                f" {self.feedback_message}"
            )
        return self._applied

    def _status_update_cause(
        self, termination: TerminationRequest
    ) -> str | None:
        """The received status update a threat teardown names as ``causedBy``.

        A teardown that the received status update started, by the P, X or A
        the case adopted from it, names that status update (EMB-13-018).
        Every other termination names none here, and its ``Update`` names
        itself (:meth:`~vultron.core.models.embargo_termination.EmbargoTermination.stated`).

        Raises:
            VultronWiringError: the teardown says a received status update
                started it, but the run carries no received activity.
        """
        if not (
            isinstance(termination, ThreatSignalTermination)
            and termination.caused_by_received_status
        ):
            return None
        status_update_id = self._received_request_id()
        if status_update_id is None:
            raise VultronWiringError(
                f"{self.name}: a teardown started by a received status"
                " update runs with no received activity on '/activity'"
            )
        return status_update_id

    def _refuse(self, exc: VultronError) -> Status:
        self._result_out["error"] = exc
        return fail_with_error(self, exc)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        dl = cast(CasePersistence, self.datalayer)
        case_id = self._act_case_id()
        try:
            em_before = read_case_em_state(dl, case_id, self._result_out)
        except BtNodePreconditionError as exc:
            self.feedback_message = str(exc)
            return Status.FAILURE
        case, failure = self._require_case(case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)

        # Read outside the refusal handler: an unchosen cause is a wiring
        # fault, not a refusal (VultronWiringError escapes update()).
        termination = act_termination(self)
        caused_by = self._status_update_cause(termination)
        try:
            step = decide_termination(
                case,
                termination,
                self._require_act_instant(),
                caused_by=caused_by,
            )
        except VultronRefusalError as exc:
            return self._refuse(exc)
        self._step = step
        try:
            applied = self._commit_update()
        except VultronEntryRefusedError as exc:
            return self._refuse(exc)

        em_after = applied.case.em_state
        self._result_out["em_after"] = em_after
        self._result_out["lifecycle_result"] = EmbargoLifecycleResult(
            em_before=em_before,
            em_after=em_after,
            case_changed=True,
            case_embargo_changed=True,
        )
        self.feedback_message = (
            f"CASE_MANAGER terminated embargo '{step.embargo_id}' on"
            f" case '{case_id}' after committing its Update"
            f" (EM {em_before} → {em_after})"
        )
        self.logger.debug("%s: %s", self.name, self.feedback_message)
        log_em_transition(
            self.logger,
            cast(str, self.actor_id),
            case_id,
            em_before,
            em_after,
        )
        return Status.SUCCESS


__all__ = ["CommitAndApplyEmbargoTerminationNode"]
