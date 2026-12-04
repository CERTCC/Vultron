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

"""Report-closure guard nodes for the report behavior tree.

Split from ``conditions`` to keep that leaf under the BTND-07-004 line cap.
"""

from py_trees.common import Status

from vultron.core.behaviors.helpers import DataLayerConditionWithPorts
from vultron.core.behaviors.report.nodes.report_key import (
    ReportIdInputPortMixin,
)
from vultron.core.behaviors.report.nodes.rm_transitions.report_phase import (
    _read_report_case_link,
)
from vultron.core.states.rm import RM, is_rm_write_permitted
from vultron.errors import VultronInvalidStateTransitionError


class CheckReportClosable(ReportIdInputPortMixin, DataLayerConditionWithPorts):
    """Check that the report's RM state may move to ``RM.CLOSED``.

    Returns SUCCESS when the report's ``ReportCaseLink`` is at ``RM.CLOSED``
    already (a repeat close is a status confirmation) or at a state the RM
    transition function closes from (*Received*, *Invalid*, *Accepted*,
    *Deferred* — RMB-14-004).  Returns FAILURE when the link is missing or the
    report is at a state with no close edge, which is *Valid* (VP-02-004).

    Runs ahead of the close emit, so a closure the RM table refuses is refused
    before any ``Reject`` is sent: a ``Reject`` sent from RM *Received* **is**
    the ``R → C`` transition (RMB-14-004), and none may be sent for a
    transition that is not recorded.  The write node keeps its own check
    (``TransitionRMtoClosed``, through the same link read and the same
    :func:`~vultron.core.states.rm.is_rm_write_permitted` predicate); this
    guard only orders the refusal first.
    """

    def __init__(
        self,
        result_out: dict | None = None,
        name: str | None = None,
    ) -> None:
        """Initialize CheckReportClosable.

        The report is read from ``/report_id`` (BTND-01-008).

        Args:
            result_out: Optional mutable dict.  When the RM table has no close
                edge from the report's state, a
                ``VultronInvalidStateTransitionError`` is written to
                ``result_out["error"]`` so the calling use case re-raises it
                (HTTP 409).
            name: Optional custom node name.
        """
        super().__init__(name=name or self.__class__.__name__)
        self._result_out = result_out

    def update(self) -> Status:
        """Succeed when ``RM.CLOSED`` is reachable from the report's RM state.

        Returns:
            SUCCESS when the report is closed or closable; FAILURE when the
            DataLayer is unavailable, the link is missing, or the RM table has
            no close edge from the report's state (+ ``result_out["error"]``).
        """
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        link = _read_report_case_link(self.datalayer, self.report_id)
        if link is None:
            self.feedback_message = (
                f"ReportCaseLink not found for report '{self.report_id}'"
            )
            self.logger.warning("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE

        current_rm = link.rm_state
        if not is_rm_write_permitted(current_rm, RM.CLOSED):
            error = VultronInvalidStateTransitionError(
                f"Report '{self.report_id}' cannot close from RM"
                f" {current_rm.name}: the RM transition function has no"
                f" {current_rm.name} -> CLOSED edge (RMB-14-004, VP-02-004)"
            )
            if self._result_out is not None:
                self._result_out["error"] = error
            self.feedback_message = str(error)
            self.logger.info("%s: %s", self.name, self.feedback_message)
            return Status.FAILURE

        self.logger.debug(
            "%s: report '%s' may close from RM %s",
            self.name,
            self.report_id,
            current_rm.name,
        )
        return Status.SUCCESS


class CheckReportHasNoCase(
    ReportIdInputPortMixin, DataLayerConditionWithPorts
):
    """Check that no case in this store holds the report (CM-23-019).

    Once a report belongs to a case, only the case's Case Owner holds it, and
    the Case Owner closes the case by ``Leave(VulnerabilityCase)``; no actor
    sends a ``Reject(Offer(VulnerabilityReport))`` for it, and the CASE_MANAGER
    would refuse one.  So a trigger that would emit
    ``Reject(Offer(VulnerabilityReport))`` fails closed here, before any RM
    write or emit, when this actor's store holds a case for the
    report.  A report that belongs to no case passes: closing it is the
    pre-case path, unchanged.

    Returns SUCCESS when the store holds no case for the report; FAILURE
    otherwise, writing a :class:`~vultron.errors.VultronInvalidStateTransitionError`
    to ``result_out["error"]`` so the calling use case re-raises it (HTTP 409),
    as ``CheckReportClosable`` does.
    """

    def __init__(
        self,
        result_out: dict | None = None,
        name: str | None = None,
    ) -> None:
        """Initialize CheckReportHasNoCase.

        The report is read from ``/report_id`` (BTND-01-008).

        Args:
            result_out: Optional mutable dict that receives the domain error
                on FAILURE.
            name: Optional custom node name.
        """
        super().__init__(name=name or self.__class__.__name__)
        self._result_out = result_out

    def update(self) -> Status:
        """Succeed when no case in this store holds the report.

        Returns:
            SUCCESS when the report belongs to no case here; FAILURE when the
            DataLayer is unavailable or a case holds the report
            (+ ``result_out["error"]``).
        """
        if (f := self._require_datalayer()) is not None:
            return f
        assert self.datalayer is not None

        case = self.datalayer.find_case_by_report_id(self.report_id)
        if case is None:
            return Status.SUCCESS

        error = VultronInvalidStateTransitionError(
            f"Report '{self.report_id}' belongs to case '{case.id_}': an"
            " actor closes its part in the case by Leave(VulnerabilityCase)"
            " (leave-case), and no actor sends"
            " Reject(Offer(VulnerabilityReport)) for it"
            " (CM-23-019)"
        )
        if self._result_out is not None:
            self._result_out["error"] = error
        self.feedback_message = str(error)
        self.logger.info("%s: %s", self.name, self.feedback_message)
        return Status.FAILURE
