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
"""The lookups the suggest-actor and direct-invite triggers run first (BT-25-009).

A trigger reads no store before its tree runs, so what these triggers find in
the store is found by these nodes at the front of the tree, ahead of the
case's clock decisions:

- :class:`RefuseOwnerSuggestionNode` refuses a suggestion from the Case
  Owner, whose decision is its own Invite (CM-17-007, ADR-0199).
- :class:`RefuseCaseManagerChosenSummaryNode` refuses a stub summary named
  in the Invite request of an Owner that is the CASE_MANAGER, whose stub
  Invite shows its own case's summary (CM-17-010, CM-17-020).
- :class:`RequireAskableInviteNode` refuses an Invite the CASE_MANAGER would
  refuse: one not from the Case Owner, or naming the Owner, the
  CASE_MANAGER, or a participant that was removed, has joined or is closed
  (CM-17-007, CM-17-015, CM-31-013, CM-11-043).
- :class:`FindInviteeReportStatementsNode` publishes what the case's
  original report states about the invitee, for the Invite (ADR-0220).

Each refusal is the :class:`~vultron.errors.VultronError` the use case
raised when it read the store before the run.
"""

from typing import ClassVar

from py_trees.common import Status

from vultron.core.behaviors.act_key_ports import act_value
from vultron.core.behaviors.act_keys import (
    CASE_ID,
    CSAF_VENDOR_NAMES,
    INVITEE_ID,
    OFFERED_ROLES,
    ORIGINAL_REPORT_CLAIMS_READINGS,
    REPORT_STATEMENTS,
)
from vultron.core.behaviors.case.nodes.suggest_actor.admission import (
    not_invitable_refusal,
    removed_participant_refusal,
)
from vultron.core.behaviors.trigger_lookups import TriggerLookupNode
from vultron.core.models._helpers import reference_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.report_statements import ReportStatements
from vultron.core.participants.role_predicate import has_role
from vultron.core.ports.case_persistence import CasePersistence
from vultron.core.services.case_content import listed_item
from vultron.core.services.report_case_inputs import (
    CSAF_VULNERABILITY_REPORT,
    filling_reading,
)
from vultron.core.services.report_statements import (
    invitee_report_statements,
    original_report,
    report_sender_id,
    report_statement_refusals,
)
from vultron.enums.roles import CVDRole
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
)
from vultron.primitives import same_actor_id

__all__ = [
    "FindInviteeReportStatementsNode",
    "RefuseCaseManagerChosenSummaryNode",
    "RefuseOwnerSuggestionNode",
    "RequireAskableInviteNode",
]


class RefuseOwnerSuggestionNode(TriggerLookupNode):
    """Refuse a suggestion from the case's Case Owner.

    The Case Owner decides; it does not suggest.  The CASE_MANAGER refuses
    its ``Offer(Actor)``, so it is not sent: the Owner invites an actor with
    its own Invite (CM-17-007, ADR-0199).  Reads ``/case_id``, seeded as
    :class:`~vultron.core.behaviors.trigger_lookups.RequireTriggerCaseNode`'s
    is, and refuses with ``VultronValidationError`` (HTTP 422).
    """

    READS = (CASE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        case_id = act_value(self, CASE_ID, str)
        if not has_role(
            self.actor_id, case_id, CVDRole.CASE_OWNER, self.datalayer
        ):
            return Status.SUCCESS
        return self._refuse(
            VultronValidationError(
                f"'{self.actor_id}' is the Case Owner of case '{case_id}': it"
                " invites an actor with invite-actor-to-case, its own Invite,"
                " not a suggestion (CM-17-007, ADR-0199)"
            )
        )


class RefuseCaseManagerChosenSummaryNode(TriggerLookupNode):
    """Refuse a stub summary named in the Invite request of the CASE_MANAGER.

    Only a Case Owner that is not the CASE_MANAGER names its Invite's
    summary in the request: it does not write its copy of the case
    (PCR-03-002, CM-17-020).  The CASE_MANAGER sends the stub Invite from
    its own case, whose ``stub_summary`` it sets with set-stub-summary
    (CM-17-010), so a summary in its request would go unused.  The direct-
    invite trigger runs this node only when the request names a summary.
    Reads ``/case_id``, seeded as
    :class:`~vultron.core.behaviors.trigger_lookups.RequireTriggerCaseNode`'s
    is, and refuses with ``VultronValidationError`` (HTTP 422).
    """

    READS = (CASE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        case_id = act_value(self, CASE_ID, str)
        if not has_role(
            self.actor_id, case_id, CVDRole.CASE_MANAGER, self.datalayer
        ):
            return Status.SUCCESS
        return self._refuse(
            VultronValidationError(
                f"'{self.actor_id}' is the CASE_MANAGER of case '{case_id}':"
                " its stub Invite shows the case's own summary, which it sets"
                " with set-stub-summary, not in the Invite request"
                " (CM-17-010, CM-17-020)"
            )
        )


class RequireAskableInviteNode(TriggerLookupNode):
    """Refuse an Invite the CASE_MANAGER would refuse, before it is sent.

    Reads ``/case_id``, seeded as
    :class:`~vultron.core.behaviors.trigger_lookups.RequireTriggerCaseNode`'s
    is, and ``/invitee_id``.  Refuses, in order (TRIG-03, RSH-09):

    - with ``VultronValidationError`` (HTTP 422) an Invite from an actor
      that does not hold ``CASE_OWNER``, since only the Case Owner invites
      (CM-17-007, CM-16-001), and one whose invitee is the Owner or the
      case's CASE_MANAGER, which is sent no stub Invite (CM-17-015);
    - with ``VultronInvalidStateTransitionError`` (HTTP 409) an invitee
      that was removed (CM-31-013), has joined, or is at ``RM.CLOSED``,
      which has no rejoin (CM-11-043, ADR-0085).

    The CASE_MANAGER refuses the same Invite for the same reasons, for an
    Invite that arrives from elsewhere.
    """

    READS = (CASE_ID, INVITEE_ID)
    SEEDED = (INVITEE_ID,)

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        assert self.actor_id is not None
        case_id = act_value(self, CASE_ID, str)
        invitee_id = act_value(self, INVITEE_ID, str)
        # The case lookup ahead of this node found the case; one gone since
        # is a Regime 1 anomaly (ADR-0087), not the trigger's refusal.
        case, failure = self._require_case(case_id)
        if failure is not None:
            return failure
        dl = self.datalayer
        if not has_role(self.actor_id, case_id, CVDRole.CASE_OWNER, dl):
            return self._refuse(
                VultronValidationError(
                    f"'{self.actor_id}' does not hold CASE_OWNER in case"
                    f" '{case_id}': only the Case Owner invites; a"
                    " participant suggests an actor with"
                    " suggest-actor-to-case (CM-17-007, CM-16-001)"
                )
            )
        if same_actor_id(invitee_id, self.actor_id) or has_role(
            invitee_id, case_id, CVDRole.CASE_MANAGER, dl
        ):
            return self._refuse(
                VultronValidationError(
                    f"'{invitee_id}' is the Case Owner or the CASE_MANAGER of"
                    f" case '{case_id}' and is sent no stub Invite"
                    " (CM-17-015)"
                )
            )
        refusal = removed_participant_refusal(
            dl, case, invitee_id, case_id
        ) or not_invitable_refusal(dl, case, invitee_id)
        if refusal is not None:
            return self._refuse(VultronInvalidStateTransitionError(refusal))
        return Status.SUCCESS


class FindInviteeReportStatementsNode(TriggerLookupNode):
    """Publish what the original report states about the invitee (ADR-0220).

    The products the case's original report's CSAF document names under the
    vendor names the operator says the invitee is (``/csaf_vendor_names``),
    and the reporter's statuses of them for the case's items, read from the
    edge's readings of that report (``/original_report_claims_readings``,
    CSAF-02-008).  The Owner reads the report again; the CASE_MANAGER reads
    none.  Publishes them on ``/report_statements`` for the CASE_MANAGER's
    own stub Invite, and records them in ``result_out`` under
    :attr:`RESULT_KEY` for the Owner's Invite the use case builds.  Publishes
    nothing when no vendor name is given.

    Refuses with ``VultronValidationError`` (HTTP 422) when a name is given
    but the original report names no sender, carries no CSAF Vulnerability
    Report, or names no product under those names, or when the statements
    fail a check the CASE_MANAGER would refuse them for, each named, with
    the roles the Invite offers (``/offered_roles``, RSH-09-001,
    EH-07-001).  Reads ``/case_id``, seeded as
    :class:`~vultron.core.behaviors.trigger_lookups.RequireTriggerCaseNode`'s
    is, and ``/invitee_id`` for its log line.
    """

    READS = (
        CASE_ID,
        INVITEE_ID,
        CSAF_VENDOR_NAMES,
        ORIGINAL_REPORT_CLAIMS_READINGS,
        OFFERED_ROLES,
    )
    SEEDED = (
        INVITEE_ID,
        CSAF_VENDOR_NAMES,
        ORIGINAL_REPORT_CLAIMS_READINGS,
        OFFERED_ROLES,
    )
    PUBLISHED = (REPORT_STATEMENTS,)

    #: The ``result_out`` key the statements are recorded under.
    RESULT_KEY: ClassVar[str] = REPORT_STATEMENTS.name

    def update(self) -> Status:
        if (f := self._require_datalayer_and_actor()) is not None:
            return f
        assert self.datalayer is not None
        names = act_value(self, CSAF_VENDOR_NAMES, list)
        if not names:
            return Status.SUCCESS
        case, failure = self._require_case(act_value(self, CASE_ID, str))
        if failure is not None:
            return failure
        try:
            statements = self._statements(self.datalayer, case, names)
        except VultronValidationError as exc:
            return self._refuse(exc)
        self._set_output(REPORT_STATEMENTS.name, statements)
        self._result_out[self.RESULT_KEY] = statements
        return Status.SUCCESS

    def _statements(
        self,
        dl: CasePersistence,
        case: VulnerabilityCase,
        names: list[str],
    ) -> ReportStatements:
        """The statements for *names*, checked as the CASE_MANAGER checks them.

        Raises:
            VultronValidationError: See the class docstring.
        """
        report = original_report(dl, case)
        reporter_id = None if report is None else report_sender_id(report)
        reading = filling_reading(
            act_value(self, ORIGINAL_REPORT_CLAIMS_READINGS, list)
        )
        if report is not None and reporter_id is None:
            raise VultronValidationError(
                f"the original report of case '{case.id_}' names no sender,"
                " whose statements its CSAF document would carry"
                " (CP-01-004, ADR-0220)"
            )
        if report is None or reporter_id is None or reading is None:
            raise VultronValidationError(
                f"csaf_vendor_names {names} name vendors in the original"
                f" report of case '{case.id_}', but it carries no CSAF"
                f" document of category {CSAF_VULNERABILITY_REPORT}"
                " (CSAF-02-001, CSAF-02-008)"
            )
        items = [
            item
            for ref in case.vulnerability_items
            if (item := listed_item(dl, case, reference_id(ref))) is not None
        ]
        statements = invitee_report_statements(
            reading.claims,
            names,
            items=items,
            reporter_id=reporter_id,
            case_id=case.id_,
            at=self._require_act_instant(),
        )
        if statements is None:
            raise VultronValidationError(
                f"the original report of case '{case.id_}' names no product"
                f" under the vendor name(s) {names} (ADR-0220)"
            )
        refusals = report_statement_refusals(
            dl,
            case,
            statements,
            invitee_roles=act_value(self, OFFERED_ROLES, list),
        )
        if refusals:
            raise VultronValidationError("; ".join(refusals))
        self.logger.info(
            "Actor '%s' carries %d product(s) and %d reporter status(es) from"
            " report '%s' on its Invite of actor '%s' to case '%s'"
            " (ADR-0220)",
            self.actor_id,
            len(statements.invitee_products),
            len(statements.reporter_statuses),
            report.id_,
            act_value(self, INVITEE_ID, str),
            case.id_,
        )
        return statements
