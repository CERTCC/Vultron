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
"""Production-layer BT action nodes for the fix development workflow.

Two action nodes implement the ``DevelopFixBT`` creation sequence:

- :class:`TransitionCStoFixReady` — persist VF=VF ParticipantStatus snapshot
- :class:`EmitCFActivity` — emit CF (Fix Readiness) to Case Actor

The entry guard/condition nodes (``CheckIsVendorRoleNode``,
``CheckCSFixNotYetReady``) live in :mod:`develop_fix_conditions` and are
re-exported here for backward compatibility.

The tree's RM guard, ``CheckRMStateAccepted``, lives in ``conditions.py``
alongside the other RM-state condition nodes: three trees use it
(``DevelopFixBT``, ``DeployFixBT``, ``DeployMitigationBT``), so it is a
participant-RM condition rather than anything specific to developing a fix.

References
----------
- Issue: #1812
- Spec: ``specs/behavior-tree-integration.yaml`` BT-06-001
- ADR-0025: factory injection seam
"""

import logging

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.case.nodes.case_lookup import CaseIdInputPortMixin
from vultron.core.behaviors.case.nodes.participant.common import (
    resolve_participant_state_from_dl,
)
from vultron.core.behaviors.case.nodes.participant.status import (
    CreateParticipantStatusNode,
)
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.helpers import DataLayerConditionWithPorts
from vultron.core.behaviors.helpers.emit import _EmitSingleActivityBase
from vultron.core.behaviors.named_subtree import NamedSubtree
from vultron.core.behaviors.node_logger import fail_with_reason
from vultron.core.behaviors.report.nodes.develop_fix_conditions import (
    CheckCSFixNotYetReady,
    CheckIsVendorRoleNode,
)
from vultron.core.behaviors.state_write_capable import StateWriteCapable
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.participants.authority import resolve_case_manager_id
from vultron.core.states.cs import CS_vf
from vultron.errors import VultronOwnRecordMissingError, VultronRefusalError

logger = logging.getLogger(__name__)


class _VendorAlreadyAwareNode(
    CaseIdInputPortMixin, DataLayerConditionWithPorts
):
    """SUCCESS when the executing actor needs no ``vf → Vf`` step first.

    The guard of the ``Vf`` write in :class:`TransitionCStoFixReady`: it
    fails, so the write runs, only while the actor's VF dimension is unset
    or ``vf`` (CSB-16-001 strict adjacency).  An actor with no participant
    record in the case passes, so the ``VF`` write that follows reports the
    missing record.  The case is read from ``/case_id`` and the actor is the
    executing one (BT-25-003).

    It reports nothing of its own: with no actor, no ``/case_id`` or no case
    it passes too, and the ``VF`` write reports what is missing once
    (ADR-0087 Regime 1; :meth:`_peek_case`).
    """

    def update(self) -> Status:
        case = self._peek_case()
        if case is None or self.actor_id is None:
            return Status.SUCCESS
        assert self.datalayer is not None
        participant_id = case.actor_participant_index.get(self.actor_id)
        if participant_id is None:
            return Status.SUCCESS
        _, current_vf, _ = resolve_participant_state_from_dl(
            self.datalayer, participant_id
        )
        if current_vf in (None, CS_vf.vf):
            return fail_with_reason(
                self,
                f"actor '{self.actor_id}' is not yet vendor-aware"
                f" (vf={current_vf!r}); vf → Vf comes first",
            )
        return Status.SUCCESS


class _WrittenStepsStoredNode(DataLayerConditionWithPorts):
    """Check that the ``Vf`` statuses this run wrote are stored.

    The ``VF`` write follows them, and its lookup would read a missing one
    as the sender's refusal.  They are this run's own writes, so a missing
    one is this actor's fault: it raises, and the error leaves the tree as
    an internal one (#6922).
    """

    def __init__(self, written: list[str], name: str) -> None:
        super().__init__(name=name)
        self._written = written

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        for status_id in self._written:
            if not isinstance(
                self.datalayer.read(status_id), ParticipantStatus
            ):
                raise VultronOwnRecordMissingError(
                    "ParticipantStatus", status_id
                )
        return Status.SUCCESS


class _RecordStoredStepsNode(py_trees.behaviour.Behaviour):
    """Write the ids of the steps stored this run to ``result_out``.

    The last child of :class:`TransitionCStoFixReady`'s sequence, so it runs
    only once every write has succeeded.  ``result_out["status_ids"]`` lists
    the stored steps in order, for :class:`EmitCFActivity` to send each.
    """

    def __init__(
        self,
        result_out: dict,
        written: tuple[list[str], ...],
        name: str,
    ) -> None:
        super().__init__(name=name)
        self._result_out = result_out
        self._written = written

    def update(self) -> Status:
        self._result_out["status_ids"] = [
            step for ids in self._written for step in ids
        ]
        return Status.SUCCESS


class TransitionCStoFixReady(NamedSubtree, StateWriteCapable):
    """Store the VF=VF ParticipantStatus snapshot the actor reports.

    Validates the move of the actor's VF dimension to ``CS_vf.VF`` (fix
    ready) and stores the ``ParticipantStatus`` the emitted activity carries.
    An actor not yet vendor-aware (``vf``) first gets a ``Vf`` step, and the
    ``VF`` step is validated as following it (CSB-16-001).  Neither is
    appended to the participant record: the CASE_MANAGER appends each when it
    accepts it, and the actor's replica copies them from the ledger
    (RSH-08-003, CLP-07-013, CM-23-016).  ``result_out["status_ids"]`` lists
    the stored steps in order, for :class:`EmitCFActivity` to send each.

    The node is one fixed subtree, its writers composed as children
    (BT-25-001, ADR-0089)::

        TransitionCStoFixReady
        └── [/case_id seeded]
            └── <name>Steps (Sequence)
                ├── <name>._VendorAwareFirst (Selector)
                │   ├── _VendorAlreadyAwareNode       # skip the Vf step
                │   └── <name>._VendorAware           # vf → Vf write
                ├── <name>._VendorAwareStored         # own Vf write is stored
                ├── <name>._Create                    # Vf → VF write
                └── <name>._RecordSteps               # result_out["status_ids"]

    Each writer reads the case from ``/case_id`` and the actor from the
    run's ``actor_id`` (BT-25-003).
    The constructor's *actor_id* names the same actor, the one the tree
    runs as; the node uses it only in its log line, and it goes with the
    rest of the family's per-act parameters (#6581).
    """

    def __init__(
        self,
        case_id: str,
        actor_id: str,
        result_out: dict | None = None,
        name: str | None = None,
    ) -> None:
        _name = name or self.__class__.__name__
        self._case_id = case_id
        self._actor_id = actor_id
        self._result_out = result_out if result_out is not None else {}
        self._vendor_aware_ids: list[str] = []
        self._fix_ready_ids: list[str] = []
        self._vendor_aware_node = CreateParticipantStatusNode(
            actor_id=None,
            rm_state=None,
            vf_state=CS_vf.Vf,
            d_state=None,
            pxa_state=None,
            result_out=self._result_out,
            name=f"{_name}._VendorAware",
            written_ids=self._vendor_aware_ids,
            attach=False,
        )
        self._fix_ready_node = CreateParticipantStatusNode(
            actor_id=None,
            rm_state=None,
            vf_state=CS_vf.VF,
            d_state=None,
            pxa_state=None,
            result_out=self._result_out,
            name=f"{_name}._Create",
            written_ids=self._fix_ready_ids,
            attach=False,
            follows=self._vendor_aware_ids,
        )
        steps = py_trees.composites.Sequence(
            name=f"{_name}Steps",
            memory=False,
            children=[
                py_trees.composites.Selector(
                    name=f"{_name}._VendorAwareFirst",
                    memory=False,
                    children=[
                        _VendorAlreadyAwareNode(
                            name=f"{_name}._VendorAlreadyAware"
                        ),
                        self._vendor_aware_node,
                    ],
                ),
                _WrittenStepsStoredNode(
                    self._vendor_aware_ids,
                    name=f"{_name}._VendorAwareStored",
                ),
                self._fix_ready_node,
                _RecordStoredStepsNode(
                    self._result_out,
                    (self._vendor_aware_ids, self._fix_ready_ids),
                    name=f"{_name}._RecordSteps",
                ),
            ],
        )
        super().__init__(child=with_case_id(steps, case_id), name=_name)

    def initialise(self) -> None:
        """Start each run with no ``Vf`` step stored.

        The ``Vf`` writer clears its own list only when it runs; a run that
        skips it must not hand the ``VF`` write, or ``result_out``, a step
        stored by an earlier run.
        """
        super().initialise()
        self._vendor_aware_ids.clear()

    def update(self) -> Status:
        status = super().update()
        if status == Status.SUCCESS:
            self.logger.debug(
                "%s: VF → VF for actor '%s' in case '%s'",
                self.name,
                self._actor_id,
                self._case_id,
            )
        return status


class _EmitParticipantStatusActivityBase(_EmitSingleActivityBase):
    """Shared guard+factory-dispatch+outbox-write skeleton for
    ``Add(ParticipantStatus)`` trigger activities (BTND-07-005).

    Calls ``trigger_activity_factory.add_participant_status_to_participant``
    for each status the preceding ``TransitionCStoFix*`` node stored
    (``result_out["status_ids"]``, in order, or its one ``status_id``) and
    queues each resulting activity ID via ``outbox_append``.

    Subclasses provide only a constructor docstring; all protocol logic
    lives here.  The ``result_out`` dict must be populated by the preceding
    ``TransitionCStoFix*`` node (keys: ``status_id``, ``participant_id``).

    Per ADR-0021 CLP-10-027: trigger trees MUST address fix-readiness
    activities to the Case Actor (CASE_MANAGER) so the CaseActor can
    commit a canonical ledger entry.

    Per AC-7 (issue #1812).
    """

    def __init__(
        self,
        case_id: str,
        actor_id: str,
        result_out: dict,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._case_id = case_id
        self._actor_id = actor_id
        self._result_out = result_out

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        if (f := self._require_factory()) is not None:
            self.logger.warning(
                "%s: no TriggerActivityPort — cannot emit participant-status activity",
                self.name,
            )
            return f

        assert self.datalayer is not None
        assert self.trigger_activity_factory is not None

        status_id = self._result_out.get("status_id")
        participant_id = self._result_out.get("participant_id")
        if not status_id or not participant_id:
            self.feedback_message = (
                "status_id or participant_id missing from result_out"
                f" — a TransitionCS node must precede {self.__class__.__name__}"
            )
            self.logger.error("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE

        case, failure = self._require_case(self._case_id)
        if failure is not None:
            return failure  # Regime 1 (ADR-0087)

        case_manager_id = resolve_case_manager_id(case, self.datalayer)
        if not case_manager_id:
            self.feedback_message = (
                f"No CASE_MANAGER found for case '{self._case_id}'"
            )
            self.logger.warning("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE

        # Addressed to the CASE_MANAGER even when that is this actor: the
        # status is appended only when the CASE_MANAGER accepts it and
        # commits its entry, so a self-addressed copy is delivered too
        # (RSH-08-003, CLP-07-013).
        status_ids: list[str] = self._result_out.get("status_ids") or [
            status_id
        ]
        try:
            for step_id in status_ids:
                activity_id = self.trigger_activity_factory.add_participant_status_to_participant(
                    status_id=step_id,
                    participant_id=participant_id,
                    actor=self._actor_id,
                    to=[case_manager_id],
                    at=self._require_act_instant(),
                )
                # Route through the shared emit seam (OX-14-001, ASK-04-008).
                # factory.add_participant_status_to_participant returns str
                # only; pass an empty blob since no captured dict is present.
                self._emit_through_seam(activity_id, "")
            self.logger.info(
                "Actor '%s' emitted %s for case '%s'",
                self._actor_id,
                self.__class__.__name__,
                self._case_id,
            )
            return Status.SUCCESS
        except VultronRefusalError as e:
            self.logger.error(  # noqa: TRY400  # ruff-baseline #3353
                "%s: Error emitting participant-status activity: %s",
                self.name,
                e,
            )
            return Status.FAILURE


class EmitCFActivity(_EmitParticipantStatusActivityBase):
    """Emit a CF (Fix Readiness) ``Add(ParticipantStatus)`` to the Case Actor.

    Calls ``trigger_activity_factory.add_participant_status_to_participant``
    with the status and participant IDs written to *result_out* by
    :class:`TransitionCStoFixReady` and queues the resulting activity ID
    via ``record_outbox_item``.

    Per ADR-0021 CLP-10-027: trigger trees MUST address fix-readiness
    activities to the Case Actor (CASE_MANAGER) so the CaseActor can
    commit a canonical ledger entry.

    Per AC-7 (issue #1812).
    """


__all__ = [
    "_EmitParticipantStatusActivityBase",
    "CheckIsVendorRoleNode",
    "CheckCSFixNotYetReady",
    "TransitionCStoFixReady",
    "EmitCFActivity",
]
