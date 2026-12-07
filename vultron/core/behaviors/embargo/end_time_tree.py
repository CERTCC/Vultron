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
"""Ending an embargo when its end time passes (ADR-0122, EMB-13).

An embargo reaches its end time through either of two requests, which share
one idempotent termination path, :func:`end_embargo_at_end_time_bt`:

- the CASE_MANAGER's **lazy check** when it next handles the case
  (:func:`end_time_clock_decision`), a clock decision composed into the one
  tree that handles the activity or trigger (CLP-10-025, ADR-0135) — no
  scheduler is needed; and
- an **outside request**, such as a Sentinel monitoring embargo timers,
  through the terminate-embargo trigger with the ``END_TIME_REACHED`` cause.

Both commit the CASE_MANAGER's termination ``Update(EmbargoEvent)`` with the
cause ``END_TIME_REACHED`` and run the full cascade of ``terminate_embargo_bt``.
Whichever arrives second finds the embargo ended, commits nothing and is
answered as already done, so it never reaches the register, which accepts
no change once an entry is ``TERMINATED``::

    EndEmbargoAtEndTimeBT (Selector)
    ├─ EmbargoAlreadyEndedNode          # EM EXITED: already done
    └─ TerminateEmbargoBT               # END_TIME_REACHED, at the act's instant

    EmbargoEndTimeDecision (Selector; a clock decision, gated by its stage)
    ├─ EndTimeNotPassed (Inverter(EmbargoEndTimePassedNode))
    └─ EndEmbargoOnAFreshLedger (Sequence)
       ├─ EndTimeLedgerFresh (CheckLedgerFreshnessNode)
       └─ EndEmbargoAtEndTimeBT

The decision commits one CASE_MANAGER entry for each AS2 activity the
termination needs: the ``Update``, whose register step also cancels every
open proposal, so no prefix of the entries shows the embargo ``TERMINATED``
beside a ``PROPOSED`` one (EP-08-004), then the ``Add(CaseStatus)`` and each
re-issued stub ``Invite`` (CLP-10-052).
"""

import py_trees
from py_trees.common import Status

from vultron.config.actor import ActorConfig
from vultron.core.behaviors.act_key_ports import (
    act_key_ports,
    act_key_remappings,
    act_value,
)
from vultron.core.behaviors.act_keys import CASE_ID
from vultron.core.behaviors.case_id_scope import with_case_id
from vultron.core.behaviors.embargo.nodes.em_state import read_case_em_state
from vultron.core.behaviors.embargo.trigger_lookups import (
    TerminationEndsAtEndTimeNode,
)
from vultron.core.behaviors.embargo.trigger_tree import terminate_embargo_bt
from vultron.core.behaviors.helpers import (
    DataLayerConditionWithPorts,
    PortInformation,
)
from vultron.core.behaviors.sync.nodes import CheckLedgerFreshnessNode
from vultron.core.models.embargo_termination import (
    EmbargoTermination,
    has_reached_end_time,
)
from vultron.core.states.em import EM
from vultron.errors import BtNodePreconditionError

#: ``result_out`` key :class:`EmbargoAlreadyEndedNode` sets when the embargo
#: had already ended, so the request is answered as already done.
EMBARGO_ALREADY_ENDED_KEY = "embargo_already_ended"

#: Name of the ledger-freshness check that leads the end-time termination
#: in :func:`end_time_clock_decision`.
END_TIME_LEDGER_FRESH_NODE_NAME = "EndTimeLedgerFresh"


class EmbargoAlreadyEndedNode(DataLayerConditionWithPorts):
    """SUCCESS when the case's embargo has already ended (EM ``EXITED``).

    The idempotency guard of :func:`end_embargo_at_end_time_bt`: a second
    end-time request finds the ``TERMINATED`` entry and commits nothing
    (ADR-0122).  Sets ``result_out[EMBARGO_ALREADY_ENDED_KEY]``.  FAILURE
    otherwise, a case that cannot be read included, so the termination
    branch runs and reports it.  The case is read from ``/case_id``
    (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID),
    }

    def __init__(
        self,
        result_out: dict[str, object],
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or self.__class__.__name__)
        self._result_out = result_out

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID)

    def initialise(self) -> None:
        super().initialise()
        self.case_id: str = act_value(self, CASE_ID, str)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None
        try:
            em_state = read_case_em_state(self.datalayer, self.case_id)
        except BtNodePreconditionError as exc:
            self.feedback_message = str(exc)
            return Status.FAILURE
        if em_state != EM.EXITED:
            return Status.FAILURE
        self._result_out[EMBARGO_ALREADY_ENDED_KEY] = True
        self.feedback_message = (
            f"Case '{self.case_id}' embargo already ended — nothing to commit"
        )
        self.logger.info("%s: %s", self.name, self.feedback_message)
        return Status.SUCCESS


class EmbargoEndTimePassedNode(DataLayerConditionWithPorts):
    """SUCCESS when the case's embargo in force has reached its end time.

    Compares the ``ACTIVE`` entry's ``end_time`` with the act's instant,
    read from the tree run when it ticks (ADR-0176); FAILURE when
    there is no embargo in force or its end time is still ahead.  The
    embargo is read inline from the register when carried there, else from
    the store; one that cannot be read is FAILURE with a WARNING, so the
    lazy check never ends an embargo whose terms it cannot see.  The case is
    read from ``/case_id`` (BTND-01-008).
    """

    INPUT_PORTS: dict[str, PortInformation] = {
        **DataLayerConditionWithPorts.INPUT_PORTS,
        **act_key_ports(CASE_ID),
    }

    def __init__(self, name: str | None = None) -> None:
        super().__init__(name=name or self.__class__.__name__)

    @classmethod
    def _domain_port_remappings(cls) -> dict[str, str]:
        return act_key_remappings(CASE_ID)

    def initialise(self) -> None:
        super().initialise()
        self.case_id: str = act_value(self, CASE_ID, str)

    def update(self) -> Status:
        if (f := self._require_datalayer()) is not None:
            return f
        case, failure = self._require_case(self.case_id)
        if failure is not None:
            return failure
        embargo = case.active_embargo
        if embargo is None:
            self.feedback_message = (
                f"No embargo in force on case '{self.case_id}'"
            )
            return Status.FAILURE
        embargo_id = embargo.id_
        if not has_reached_end_time(
            embargo.end_time, self._require_act_instant()
        ):
            self.feedback_message = (
                f"Embargo '{embargo_id}' on case '{self.case_id}' ends at"
                f" {embargo.end_time.isoformat()}"
            )
            return Status.FAILURE
        self.feedback_message = (
            f"Embargo '{embargo_id}' on case '{self.case_id}' reached its"
            f" end time {embargo.end_time.isoformat()}"
        )
        self.logger.info("%s: %s", self.name, self.feedback_message)
        return Status.SUCCESS


def _unless_already_ended(
    name: str,
    already_ended: py_trees.behaviour.Behaviour,
    tree: py_trees.behaviour.Behaviour,
) -> py_trees.composites.Selector:
    """*tree*, unless *already_ended* answers the act as already done.

    The one shape of the idempotent end-time path (ADR-0122): an embargo the
    end time already ended commits nothing; otherwise *tree* ends it.
    """
    return py_trees.composites.Selector(
        name=name, memory=False, children=[already_ended, tree]
    )


def end_embargo_at_end_time_bt(
    *,
    case_id: str | None,
    result_out: dict[str, object],
    actor_config: ActorConfig | None = None,
) -> py_trees.behaviour.Behaviour:
    """The one idempotent end-time termination path (ADR-0122).

    An embargo already ended answers as already done and commits nothing;
    otherwise ``terminate_embargo_bt`` ends it with ``END_TIME_REACHED``
    claimed at the act's instant — refused before the embargo's end time —
    and runs the full cascade.  The commit node builds the ``Update``
    itself: the lazy check has no use case to build it.  The terminate
    trigger takes the same path inside its own tree
    (:func:`unless_already_ended_at_end_time`).
    """
    return _unless_already_ended(
        "EndEmbargoAtEndTimeBT",
        with_case_id(EmbargoAlreadyEndedNode(result_out=result_out), case_id),
        terminate_embargo_bt(
            case_id=case_id,
            result_out=result_out,
            termination=EmbargoTermination.end_time_reached(),
            actor_config=actor_config,
        ),
    )


def unless_already_ended_at_end_time(
    tree: py_trees.behaviour.Behaviour, result_out: dict[str, object]
) -> py_trees.behaviour.Behaviour:
    """*tree*, unless the act ends the embargo at an end time already reached.

    The terminate trigger's one tree (BT-25): its lookup
    (``ChooseTriggerTerminationNode``) publishes on ``/termination`` the
    requested cause, or ``END_TIME_REACHED`` once the end time has passed
    (EMB-13-003).  An end-time termination of an embargo that has already
    ended is answered as already done, with nothing committed, on the same
    path :func:`end_embargo_at_end_time_bt` takes; every other request runs
    *tree*, the termination with that cause.  So the trigger's own tree
    takes the end-time path, and answers for it (BT-15-003)::

        EndEmbargoUnlessAlreadyEnded (Selector)
        ├─ AnsweredAsAlreadyEnded (Sequence)
        │  ├─ TerminationEndsAtEndTimeNode   # /termination is END_TIME_REACHED
        │  └─ EmbargoAlreadyEndedNode        # EM EXITED: already done
        └─ <tree>                            # ends it with /termination

    Both nodes read their keys from the run: ``/termination`` from the
    lookup, ``/case_id`` from the trigger's context (BTND-01-008).
    """
    return _unless_already_ended(
        "EndEmbargoUnlessAlreadyEnded",
        py_trees.composites.Sequence(
            name="AnsweredAsAlreadyEnded",
            memory=False,
            children=[
                TerminationEndsAtEndTimeNode(),
                EmbargoAlreadyEndedNode(result_out=result_out),
            ],
        ),
        tree,
    )


def end_time_clock_decision(
    *, case_id: str | None
) -> py_trees.behaviour.Behaviour:
    """The CASE_MANAGER's lazy end-time check for *case_id* (ADR-0122).

    A clock decision (CLP-10-025): runs :func:`end_embargo_at_end_time_bt`
    only when the embargo in force has reached its end time at the act's
    instant, and is
    otherwise SUCCESS with nothing done.  A gapped local ledger, the one way
    the ledger refuses a CASE_MANAGER commit, is FAILURE before anything is
    committed, so the stage logs it and the tree continues (CLP-10-059); a
    commit that then fails is an internal error and ends the tree.  It holds
    no gate of its own: every caller composes it into its one tree behind
    the CASE_MANAGER gate of the clock-decision stage, a received tree through
    :func:`~vultron.core.behaviors.case.case_clock_decisions.case_clock_decisions`
    and a case-scoped trigger through ``SvcBTTriggerBase``.  The
    termination's own output goes to a dict of its own, so it never mixes
    with the output of the tree it runs in.
    """
    result_out: dict[str, object] = {}
    return py_trees.composites.Selector(
        name="EmbargoEndTimeDecision",
        memory=False,
        children=[
            py_trees.decorators.Inverter(
                name="EndTimeNotPassed",
                child=with_case_id(EmbargoEndTimePassedNode(), case_id),
            ),
            py_trees.composites.Sequence(
                name="EndEmbargoOnAFreshLedger",
                memory=False,
                children=[
                    # The ledger's one refusal of a CASE_MANAGER commit, a
                    # gapped local prefix (SYNC-10-001), is judged before
                    # the termination commits anything: its commit nodes
                    # raise on a failed commit, which would end the tree the
                    # decision runs in as an internal error (CLP-10-060).
                    with_case_id(
                        CheckLedgerFreshnessNode(
                            name=END_TIME_LEDGER_FRESH_NODE_NAME
                        ),
                        case_id,
                    ),
                    end_embargo_at_end_time_bt(
                        case_id=case_id, result_out=result_out
                    ),
                ],
            ),
        ],
    )


__all__ = [
    "EMBARGO_ALREADY_ENDED_KEY",
    "END_TIME_LEDGER_FRESH_NODE_NAME",
    "EmbargoAlreadyEndedNode",
    "EmbargoEndTimePassedNode",
    "end_embargo_at_end_time_bt",
    "end_time_clock_decision",
    "unless_already_ended_at_end_time",
]
