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

"""Threat-termination BT node for add_participant_status_tree.

Provides :class:`ThreatTerminationBranchNode` which fires embargo teardown
when a CaseStatus signals a threat (CS.P, CS.X, or CS.A set): an active
embargo is terminated, and while EM is ``PROPOSED`` every open proposal is
abandoned instead (EMB-16-001, #4145).  It runs only at the CASE_MANAGER,
after an adopted report (RSH-01-004), in the same act: the adoption also
authorizes the teardown (ADR-0166).  A replica learns the teardown from the
committed entries alone and asks nothing (RSH-03-004).

Per RSH-03-001 to RSH-03-004, RSH-03-007, ADR-0046, ADR-0166.
"""

import logging
from typing import cast

import py_trees
from py_trees.common import Status

from vultron.core.behaviors.embargo.trigger_tree import (
    reject_proposed_embargo_bt,
    terminate_embargo_bt,
)
from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
)
from vultron.core.models._helpers import _as_id
from vultron.core.models.case_status import CaseStatus
from vultron.core.models.dimensions import dimension_state
from vultron.core.models.embargo_termination import (
    ThreatSignal,
    ThreatSignalTermination,
    threat_signals_of,
)
from vultron.core.states.cs import CS_pxa

logger = logging.getLogger(__name__)


def read_pxa_state(case_status: object) -> object | None:
    """Return the raw PXA state carried by *case_status*, or None.

    Reads ``case_status.pxa.state``; an object with no ``pxa`` attribute,
    or a ``None`` ``pxa``, yields None.
    """
    return dimension_state(case_status, "pxa")


def resolve_pxa_threat_state(case_status: object) -> CS_pxa | None:
    """Return the PXA state if a threat is present; return None otherwise.

    A threat is any ``CS_pxa`` state other than ``pxa`` (all-lowercase —
    no P, X, or A set).  *case_status* is a case's ``CaseStatus``, never a
    participant's ``ParticipantStatus`` (SM-09-003, #6080).

    Returns ``None`` when:
    - ``case_status`` is None
    - ``case_status`` has no PXA attribute
    - The resolved state is ``CS_pxa.pxa``
    """
    pxa_state = read_pxa_state(case_status)
    if pxa_state is None:
        return None
    if pxa_state == CS_pxa.pxa:
        return None
    return cast(CS_pxa, pxa_state)


def pxa_embargo_teardown_bt(
    *,
    case_id: str,
    result_out: dict[str, object],
    signals: list[ThreatSignal] | None = None,
    caused_by_received_status: bool = False,
) -> py_trees.behaviour.Behaviour:
    """The embargo teardown a P/X/A signal calls for, by EM state.

    A ``Selector`` that terminates an active embargo (ACTIVE/REVISE,
    EMB-07-001/002) and otherwise abandons every open proposal (PROPOSED,
    EMB-16-001).  Each subtree checks its own EM precondition first, so at
    most one of them writes, and only as the CASE_MANAGER (EP-09-008).
    The termination is early, with a ``THREAT_SIGNAL`` cause naming
    *signals*, or, when they are not known yet, the signals the case carries
    at the write (ADR-0122).  With *caused_by_received_status* the
    termination names the received status update that started the teardown
    as its ``causedBy`` (EMB-13-018).
    """
    return py_trees.composites.Selector(
        name="TeardownSelector",
        memory=False,
        children=[
            terminate_embargo_bt(
                case_id=case_id,
                result_out=result_out,
                termination=ThreatSignalTermination(
                    signals=signals,
                    caused_by_received_status=caused_by_received_status,
                ),
            ),
            reject_proposed_embargo_bt(case_id=case_id, result_out=result_out),
        ],
    )


class _ThreatTerminationSkipConditionNode(DataLayerConditionWithPorts):
    """Inner guard for :class:`ThreatTerminationBranchNode`.

    Returns SUCCESS (skip teardown) when:
    - The resolved CaseStatus has no pxa state, OR
    - The pxa state is ``pxa`` (all-lowercase — no P, X, or A set), OR
    - DataLayer or case_id is unavailable, OR
    - The case has neither an active embargo nor an open proposal (nothing
      to terminate or abandon).

    Returns FAILURE (proceed to teardown) when the pxa state indicates at
    least one of P=True, X=True, or A=True AND an active embargo or an open
    proposal exists (EMB-16-001).

    Per RSH-03-001 to RSH-03-003, RSH-03-007.
    """

    def __init__(
        self,
        status_obj: CaseStatus | None,
        case_id: str | None,
        name: str | None = None,
        use_datalayer_fallback: bool = False,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self.status_obj = status_obj
        self.case_id = case_id
        self.use_datalayer_fallback = use_datalayer_fallback

    def _case_status_from_datalayer(self) -> object:
        """Read case.current_status from the DataLayer; returns None on any miss."""
        if self.datalayer is None or not self.case_id:
            return None
        # Lenient best-effort read (ADR-0087): a post-mutation state fallback;
        # an unresolvable case simply yields no status (None), which the caller
        # treats as "no threat info" (conformance allowlist).
        case_obj = self.datalayer.read_case(self.case_id)
        if case_obj is None:
            return None
        return case_obj.current_status_or_none

    def _threat_present(self) -> bool:
        """Return True if pxa state has at least one of P, X, or A set."""
        case_status: object = self.status_obj

        # When no status is given AND the caller has explicitly opted in to
        # the DataLayer fallback (set only by callers that know
        # EmitCaseStatusUpdateNode has already written the post-mutation
        # state), read case.current_status from the DataLayer.
        if self.use_datalayer_fallback and case_status is None:
            case_status = self._case_status_from_datalayer()

        return resolve_pxa_threat_state(case_status) is not None

    def update(self) -> Status:
        if not self._threat_present():
            return Status.SUCCESS

        if self.datalayer is None or not self.case_id:
            return Status.SUCCESS

        # Lenient guard (ADR-0087): returns FAILURE only to *signal* that an
        # active embargo must be terminated, or the open proposals abandoned,
        # on threat; every other path is SUCCESS ("nothing to tear down"). An
        # unresolvable case holds neither, so SUCCESS is correct (allowlist).
        case = self.datalayer.read_case(self.case_id)
        if case is None:
            return Status.SUCCESS

        if (
            _as_id(case.active_embargo) is None
            and not case.proposed_embargo_ids
        ):
            return Status.SUCCESS

        return Status.FAILURE


class ThreatTerminationBranchNode(py_trees.composites.Selector):
    """Trigger embargo teardown when CaseStatus signals a threat.

    Fires when the CaseStatus has at least one of P=True, X=True, or A=True
    (any ``CS_pxa`` state other than ``pxa``) AND the case has an active
    embargo or an open proposal.

    *status_obj* is a ``CaseStatus``, never a ``ParticipantStatus``: the
    teardown and its cause are the CASE_MANAGER's conclusion, so they never
    read a sender's claim (SM-09-003, #6080).  The received status tree
    passes ``None`` with ``use_datalayer_fallback=True``, so the branch reads
    the case's current status, which the adoption wrote in the forced form.
    It also passes ``caused_by_received_status=True``: the received status
    update started the teardown, so the termination names it as
    ``causedBy`` (EMB-13-018).

    Does NOT gate on sender role (RSH-03-002) — authorization was
    already verified at StatusAdoptionGate before this node is reached, and
    that adoption also authorizes this teardown (ADR-0166).

    Delegates to :func:`pxa_embargo_teardown_bt`: ``terminate_embargo_bt``
    for an active embargo (BT-19-002), ``reject_proposed_embargo_bt`` while
    EM is ``PROPOSED`` (EMB-16-001).  Skips silently (returns SUCCESS) when
    teardown conditions are not met.

    Implemented as a ``py_trees.composites.Selector`` (memory=False):

    - Child 1 ``_ThreatTerminationSkipConditionNode``: SUCCESS → skip.
    - Child 2 ``TeardownSelector``: SUCCESS on teardown; FAILURE on routing
      prerequisites absent or dispatch failure (BT-14-001).

    Per RSH-03-001 to RSH-03-004, RSH-03-007, ADR-0046, ADR-0166.
    """

    def __init__(
        self,
        status_obj: CaseStatus | None,
        case_id: str | None,
        name: str | None = None,
        use_datalayer_fallback: bool = False,
        caused_by_received_status: bool = False,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__, memory=False)
        result_out: dict[str, object] = {}
        # The signals of the triggering status when it names them; else the
        # case's PXA at the write (the DataLayer-fallback callers).
        threat = resolve_pxa_threat_state(status_obj)
        signals = (
            threat_signals_of(threat) or None
            if isinstance(threat, CS_pxa)
            else None
        )
        terminate_subtree = (
            pxa_embargo_teardown_bt(
                case_id=case_id,
                result_out=result_out,
                signals=signals,
                caused_by_received_status=caused_by_received_status,
            )
            if case_id is not None
            else py_trees.behaviours.Success(name="TerminateEmbargoSkipped")
        )
        self.add_children(
            [
                _ThreatTerminationSkipConditionNode(
                    status_obj=status_obj,
                    case_id=case_id,
                    name="SkipCondition",
                    use_datalayer_fallback=use_datalayer_fallback,
                ),
                terminate_subtree,
            ]
        )


__all__ = [
    "pxa_embargo_teardown_bt",
    "resolve_pxa_threat_state",
    "_ThreatTerminationSkipConditionNode",
    "ThreatTerminationBranchNode",
]
