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

"""
Class-based use cases for report-level trigger behaviors.

Each class accepts a ``DataLayer`` and ``request`` at construction time and
exposes a single ``execute()`` method.  The Offer-answering triggers read no
store before their tree runs: the tree's lookups find the executing actor
and the report the named Offer carried (:func:`_report_lookups`, BT-25-009).

No HTTP framework imports (FastAPI, Starlette) are permitted here.
"""

import logging
from datetime import datetime
from typing import cast

import py_trees.behaviour
from pydantic import BaseModel

from vultron.core.behaviors.report.nodes.offer_lookup import (
    FindOfferedReportNode,
    RequireOfferAddressedToActorNode,
)
from vultron.core.behaviors.report.trigger_report_trees import (
    create_ack_report_trigger_tree,
    create_invalidate_report_trigger_tree,
    create_reject_report_trigger_tree,
    submit_report_trigger_bt,
)
from vultron.core.behaviors.report.validate_tree import (
    create_validate_report_tree,
)
from vultron.core.behaviors.trigger_lookups import RequireExecutingActorNode
from vultron.core.models._helpers import (
    authored_times,
    embargo_authored_times,
    require_future_aware,
)
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.models.use_case_result import OfferResult
from vultron.core.services.report_case_inputs import (
    StatedReportFields,
    case_inputs_from_claims,
)
from vultron.core.services.submitted_csaf import submitted_csaf_violations
from vultron.core.use_cases.triggers._base import (
    SvcActivityTriggerBase,
    SvcBTTriggerBase,
)
from vultron.core.use_cases.triggers.requests import (
    AckReportTriggerRequest,
    InvalidateReportTriggerRequest,
    RejectReportTriggerRequest,
    SubmitReportTriggerRequest,
    ValidateReportTriggerRequest,
)
from vultron.errors import (
    Violation,
    VultronAlreadyExistsError,
    VultronValidationError,
)

logger = logging.getLogger(__name__)


def _report_lookups(
    trigger: str, result_out: dict[str, object]
) -> list[py_trees.behaviour.Behaviour]:
    """The lookups every Offer-answering report trigger runs first.

    The executing actor, then the report the named Offer carried, which the
    tree's report nodes read from ``/report_id`` (BT-25-009), then the check
    that the Offer was sent to this actor (CM-11-020).
    """
    return [
        RequireExecutingActorNode(result_out),
        FindOfferedReportNode(result_out),
        RequireOfferAddressedToActorNode(trigger, result_out),
    ]


class SvcAckReportUseCase(SvcActivityTriggerBase):
    """Acknowledge a report Offer by emitting RK to the reporter.

    RK goes from an actor the ``Offer(VulnerabilityReport)`` was addressed to,
    to the reporter, at any time after the report arrived, whether or not a
    case exists: it answers the reporter's Offer outside the case, so it is
    the stated exception to PCR-08-001.  Nobody sends it to the CASE_MANAGER
    (RMB-08-005).  An actor the Offer was not sent to is refused before
    anything is emitted.
    """

    def _prepare(self) -> None:
        request = cast(AckReportTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._offer_id = request.offer_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return _report_lookups("ack-report", self._result_out)

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        request = cast(AckReportTriggerRequest, self._request)
        return create_ack_report_trigger_tree(
            offer_id=self._offer_id,
            note=request.note,
            captured=self._captured,
        )

    def _handle_result(self) -> None:
        request = cast(AckReportTriggerRequest, self._request)
        logger.info(
            "Actor '%s' acknowledged offer '%s'; note: %s",
            self._actor_id,
            self._offer_id,
            request.note,
        )


class SvcValidateReportUseCase(SvcActivityTriggerBase):
    """Validate a report offer using the ValidateReportBT behavior tree.

    Per ADR-0021 CLP-10-027: the validate trigger tree now emits an
    RmValidateReportActivity addressed to the Case Actor. This requires
    a TriggerActivityPort to construct the outbound activity.

    Per issue #1029 AC-1: no longer has ``_requires_trigger_activity = False``;
    the trigger_activity port is required.
    """

    def _prepare(self) -> None:
        request = cast(ValidateReportTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._offer_id = request.offer_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return _report_lookups("validate-report", self._result_out)

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return create_validate_report_tree(
            offer_id=self._offer_id,
            captured=self._captured,
            sender_actor_id=self._actor_id,
        )

    def _handle_result(self) -> None:
        pass


class SvcInvalidateReportUseCase(SvcActivityTriggerBase):
    """Emit RmInvalidateReportActivity (TentativeReject) for the given offer."""

    def _prepare(self) -> None:
        request = cast(InvalidateReportTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._offer_id = request.offer_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return _report_lookups("invalidate-report", self._result_out)

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return create_invalidate_report_trigger_tree(
            offer_id=self._offer_id,
            captured=self._captured,
            sender_actor_id=self._actor_id,
        )

    def _handle_result(self) -> None:
        logger.info(
            "Actor '%s' invalidated offer '%s'",
            self._actor_id,
            self._offer_id,
        )


class SvcRejectReportUseCase(SvcActivityTriggerBase):
    """Hard-close a report offer by emitting RmCloseReportActivity (Reject)."""

    def _prepare(self) -> None:
        request = cast(RejectReportTriggerRequest, self._request)
        self._actor_id = request.actor_id
        self._offer_id = request.offer_id

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return _report_lookups("reject-report", self._result_out)

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return create_reject_report_trigger_tree(
            offer_id=self._offer_id,
            captured=self._captured,
            sender_actor_id=self._actor_id,
            result_out=self._result_out,
        )

    def _handle_result(self) -> None:
        request = cast(RejectReportTriggerRequest, self._request)
        logger.info(
            "Actor '%s' hard-closed offer '%s'; note: %s",
            self._actor_id,
            self._offer_id,
            request.note,
        )


class SvcSubmitReportUseCase(SvcBTTriggerBase[OfferResult]):
    """Create a VulnerabilityReport and offer it to a recipient.

    Stores the report and a VultronReportCaseLink in the actor's DataLayer
    during ``_prepare()``, then runs ``SubmitReportTriggerBT`` to build
    and queue the Offer activity.  Returns ``{"offer": <offer_dict>}``
    rather than the base-class ``{"activity": ...}`` shape to preserve
    the existing API contract.

    When the request states ``proposed_embargo_end_time``, ``_prepare()``
    also stores the Reporter's proposed ``EmbargoEvent`` — about the report,
    since no case exists yet (EP-04-009) — and the tree carries it on the
    Offer as ``proposedEmbargo`` (EP-04-004).  The Reporter keeps the event
    under the id the Offer names: the CASE_MANAGER keeps that identity when
    the terms win, so the Reporter can recognise its own terms on the case.

    When the request carries a CSAF document, ``_prepare()`` refuses it,
    before anything is stored or sent, when it fails the CSAF 2.1 schema or
    is not a ``csaf_vulnerability_report`` (CSAF-04-009, CSAF-02-007).  A
    document it takes is attached to the report as a ``Document``
    (CSAF-01-001, CSAF-01-002) and fills the report name, summary and
    proposed embargo end the request leaves out, by the CSAF-03 mapping
    measured against this act's instant (CSAF-04-010, CSAF-02-004).
    """

    def _prepare(self) -> None:
        request = cast(SubmitReportTriggerRequest, self._request)
        self._actor_id = request.actor_id

        fields = self._report_fields(request)
        report = VulnerabilityReport(
            name=fields.name,
            summary=fields.summary,
            content=request.report_content,
            attributed_to=self._actor_id,
            attachment=(
                # Authored with the report, at this act's instant (ADR-0176).
                [_authored(request.csaf_document.attachment, self._at)]
                if request.csaf_document is not None
                else None
            ),
            **authored_times(self._at),
        )
        try:
            self._dl.create(report)
        except VultronAlreadyExistsError:
            logger.warning(
                "VulnerabilityReport '%s' already exists", report.id_
            )

        logger.info(
            "Created VulnerabilityReport '%s' (id: '%s')",
            report.name,
            report.id_,
        )

        try:
            self._dl.create(
                VultronReportCaseLink(
                    report_id=report.id_,
                    case_creator_id=request.recipient_id,
                )
            )
        except VultronAlreadyExistsError:
            logger.debug(
                "SvcSubmitReportUseCase: ReportCaseLink for '%s' already "
                "exists — preserving existing link (idempotent)",
                report.id_,
            )

        self._report_id = report.id_
        self._recipient_id = request.recipient_id
        self._proposed_embargo_id = self._store_proposed_embargo(
            report, fields.proposed_embargo_end
        )

    def _input_lookups(self) -> list[py_trees.behaviour.Behaviour]:
        return [RequireExecutingActorNode(self._result_out)]

    def _report_fields(
        self, request: SubmitReportTriggerRequest
    ) -> StatedReportFields:
        """The report's name, summary and proposed embargo end.

        Each one the request states; one it leaves out, from the attached
        CSAF document by the CSAF-03 mapping, measured against this act's
        instant (CSAF-04-010).  A stated embargo end is kept even when the
        document sets P, X or A, for which the mapping proposes none: the
        Reporter's terms are its to state, and the receiver decides
        (EP-04-020).

        Raises:
            VultronValidationError: a stated embargo end is not after this
                act's instant, the CSAF document has a fault that keeps
                it off the report (CSAF-04-009), each one named, or the report
                would have no name (CSAF-04-010).
        """
        stated = StatedReportFields(
            name=request.report_name,
            summary=request.report_summary,
            # A stated end is in the future at this act's instant, judged
            # before anything is stored (ADR-0176).
            proposed_embargo_end=require_future_aware(
                request.proposed_embargo_end_time,
                "proposed_embargo_end_time",
                at=self._at,
            ),
        )
        submission = request.csaf_document
        if submission is None:
            return stated
        violations = submitted_csaf_violations(submission)
        if violations:
            raise VultronValidationError(
                f"submit-report refuses the CSAF document of actor"
                f" '{self._actor_id}': it has {len(violations)} fault(s)"
                " (CSAF-04-009)",
                violations=violations,
            )
        filled = case_inputs_from_claims(
            submission.reading.claims, reference_time=self._at, stated=stated
        )
        fields = StatedReportFields(
            name=filled.name,
            summary=filled.summary,
            proposed_embargo_end=stated.proposed_embargo_end
            or filled.proposed_embargo_end,
        )
        if fields.name is None:
            # A title of only whitespace passes the schema but reads as no
            # title, so the document named nothing and neither did the
            # request.
            raise VultronValidationError(
                f"submit-report refuses a nameless report from actor"
                f" '{self._actor_id}': the request gives no report_name and"
                " the CSAF document no readable document.title"
                " (CSAF-04-010)",
                violations=[
                    Violation(
                        "report_name is required: the CSAF document's"
                        " document.title reads as no name (CSAF-04-010)",
                        dimensions=("report_name",),
                    )
                ],
            )
        filled_names = [
            name
            for name in ("name", "summary", "proposed_embargo_end")
            if getattr(stated, name) is None
            and getattr(fields, name) is not None
        ]
        if filled_names:
            logger.info(
                "Actor '%s' fills report %s from CSAF document '%s'"
                " (CSAF-04-010)",
                self._actor_id,
                ", ".join(filled_names),
                submission.attachment.id_,
            )
        return fields

    def _store_proposed_embargo(
        self,
        report: VulnerabilityReport,
        end_time: datetime | None,
    ) -> str | None:
        """Persist the Reporter's proposed terms for *report*, if any stated.

        Returns the stored ``EmbargoEvent`` id, or ``None`` when the request
        proposes nothing.  The event names the report as its ``context``
        (EP-04-009); the case does not exist yet.
        """
        if end_time is None:
            return None
        proposal = EmbargoEvent(
            context=report.id_,
            end_time=end_time,
            **embargo_authored_times(self._at),
        )
        self._dl.create(proposal)
        logger.info(
            "Reporter '%s' proposes embargo '%s' ending %s for report '%s'"
            " (EP-04-004)",
            self._actor_id,
            proposal.id_,
            proposal.end_time.isoformat(),
            report.id_,
        )
        return proposal.id_

    def _build_tree(self) -> py_trees.behaviour.Behaviour:
        return submit_report_trigger_bt(
            report_id=self._report_id,
            recipient_id=self._recipient_id,
            captured=self._captured,
            proposed_embargo_id=self._proposed_embargo_id,
        )

    def _handle_result(self) -> None:
        logger.info(
            "Offering report '%s' to '%s'",
            self._report_id,
            self._recipient_id,
        )

    def _build_result(self) -> OfferResult:
        """The body is the captured ``Offer(VulnerabilityReport)`` alone."""
        return OfferResult(offer=self._captured.get("offer"))


def _authored[M: BaseModel](obj: M, at: datetime) -> M:
    """*obj* re-validated with the author times of an object made at *at*.

    For an object read before the act opened, which states no time until the
    act authors it (ADR-0176).  Re-validated, not ``model_copy``-updated, so
    the times pass the field checks.
    """
    return type(obj).model_validate({**obj.model_dump(), **authored_times(at)})
