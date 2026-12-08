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
2. **Trial, commit, apply** — the node trial-applies the ``TERMINATE`` step
   through the one apply function, its child (the work-list loop over the
   commit subtree, BT-25-002) commits the
   ``Update(EmbargoEvent{status: TERMINATED})`` entry that carries it
   (ADR-0203), and only then is the result saved
   (:class:`~vultron.core.behaviors.embargo_entry_commits.ComposesEmbargoEntryCommits`).  The termination
   it stores is the one the ``Update`` states, its ``summary`` set
   (:meth:`~vultron.core.models.embargo_termination.EmbargoTermination.stated`),
   so a replica copying the entry stores the same one (EMB-13-010).

The ``Update`` entry is the whole register step, the ``CANCEL`` of every open
proposal included (EP-08-004, ADR-0122): no other entry records a cancel, and
a termination writes no consent row.  A commit that fails therefore leaves
the register, EM and the consent rows as they were, and the queued
``Update`` is rolled back with the rest of the act (OX-03-002, ADR-0146), so
a retry can still end the embargo.
"""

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
from vultron.core.behaviors.embargo.copy_commit import PlannedEmbargoEntry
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
from vultron.core.behaviors.sync.commit_work_list import PlannedLedgerEntry
from vultron.core.models.embargo_apply import EmbargoCaseFile, RegisterStep
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.embargo_lifecycle import (
    EmbargoLifecycleResult,
    decide_termination,
)
from vultron.core.states.em import EM
from vultron.errors import (
    BtNodePreconditionError,
    VultronEntryRefusedError,
    VultronError,
    VultronOwnStateError,
    VultronRefusalError,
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
    (BT-14-001), and nothing the act wrote is kept.  On SUCCESS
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
        self._em_before: EM | None = None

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
        self, activity_id: str, act_entry: PlannedLedgerEntry
    ) -> Status:
        """Plan the built ``Update`` *activity_id*'s entry and its step.

        The step's termination is stored as the ``Update`` states it
        (EMB-13-010).  The trial runs on a fresh read, so a case changed
        since the decision is still refused before the commit.

        Raises:
            VultronEntryRefusedError: the trial refused the step.
        """
        assert self._step is not None  # decided before the commit runs
        recorded = cast(EmbargoTermination, self._step.termination)
        stated = RegisterStep(
            kind=self._step.kind,
            embargo=self._step.embargo,
            termination=recorded.stated(),
        )
        self._applied = self._plan_embargo_entries(
            self._act_case_id(),
            [PlannedEmbargoEntry(change=stated, commit=act_entry)],
        )
        return Status.SUCCESS

    def _refuse(self, exc: VultronError) -> Status:
        self._result_out["error"] = exc
        return fail_with_error(self, exc)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        dl = cast(CasePersistence, self.datalayer)
        case_id = self._act_case_id()
        try:
            self._em_before = read_case_em_state(dl, case_id, self._result_out)
        except BtNodePreconditionError as exc:
            self.feedback_message = str(exc)
            return Status.FAILURE
        case, failure = self._require_case(case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)

        # Read outside the refusal handler: an unchosen cause is a wiring
        # fault, not a refusal (VultronWiringError escapes update()).
        termination = act_termination(self)
        try:
            self._step = decide_termination(
                case, termination, self._require_act_instant()
            )
        except VultronRefusalError as exc:
            return self._refuse(exc)
        self._applied = None
        try:
            # The base frame: build the Update, then plan it (_record).
            status = super().update()
        except VultronEntryRefusedError as exc:
            # The build is rolled back with the act (_KEEPS_FAILED_STEP_WRITES).
            return self._refuse(exc)
        if status != Status.SUCCESS or self._applied is None:
            raise VultronOwnStateError(
                f"{self.name}: the termination Update of case"
                f" '{case_id}' did not commit: {self.feedback_message}"
            )
        return Status.SUCCESS

    def _after_embargo_entries(self) -> Status:
        status = super()._after_embargo_entries()
        applied, em_before = self._applied, self._em_before
        # All three were set by update() before it planned the entries.
        assert applied is not None
        assert em_before is not None
        assert self._step is not None
        case_id = self._act_case_id()
        em_after = applied.case.em_state
        self._result_out["em_after"] = em_after
        self._result_out["lifecycle_result"] = EmbargoLifecycleResult(
            em_before=em_before,
            em_after=em_after,
            case_changed=True,
            case_embargo_changed=True,
        )
        self.feedback_message = (
            f"CASE_MANAGER terminated embargo '{self._step.embargo_id}' on"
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
        return status


__all__ = ["CommitAndApplyEmbargoTerminationNode"]
