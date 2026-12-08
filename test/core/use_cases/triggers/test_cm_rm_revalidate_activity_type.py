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
"""Re-validating an invalidated report sends the validate activity (CM-03-007).

``INVALID → VALID`` is a reverse RM move: the actor takes back an earlier
invalidation.  The protocol sends it with the activity type a first
validation (``RECEIVED → VALID``) uses, not a new type such as an ``Undo`` of
the invalidation.  The companion engage/defer checks are in
``test/core/use_cases/triggers/case/test_cm_rm_reverse_activity_types.py``.

The fixture is :class:`_ReportTriggerBase`: a vendor holding a received
report offer, in a case with a CASE_MANAGER, at RM.RECEIVED.
"""

import pytest

from test.core.use_cases.triggers.test_report_triggers import (
    _ReportTriggerBase,
)
from test.support.act_runner import run_in_act
from test.support.objects import make
from test.support.trigger_results import activity_of
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.report import SvcValidateReportUseCase
from vultron.core.use_cases.triggers.requests import (
    ValidateReportTriggerRequest,
)


class TestRevalidationSendsTheValidateActivity(_ReportTriggerBase):
    """The vendor validates from RECEIVED, then again from INVALID."""

    def _validate_type(self) -> str:
        """Run the validate trigger and return the type of what it sent.

        Each run must queue a new activity: a run answered as a repeat of
        the first would compare the first activity with itself.
        """
        before = set(self.dl.outbox_list())
        result = run_in_act(
            SvcValidateReportUseCase(
                self.dl,
                ValidateReportTriggerRequest(
                    actor_id=self.vendor.id_, offer_id=self.offer.id_
                ),
                trigger_activity=TriggerActivityAdapter(self.dl),
                clock=SystemClock(),
                **use_case_ports(self.dl),
            )
        )
        assert result.activity is not None
        assert len(set(self.dl.outbox_list()) - before) == 1
        return str(activity_of(result).get("type"))

    def _record_invalidation(self) -> None:
        """Record the vendor at RM.INVALID, on its report link and in the case.

        This is what the vendor's store holds once the CASE_MANAGER has
        accepted its invalidation (``RECEIVED → INVALID``) and the replica
        copied it (RSH-08-003).
        """
        self.dl.save(
            VultronReportCaseLink(
                report_id=self.report.id_, rm_state=RM.INVALID
            )
        )
        participant = self.dl.read(
            self.case.actor_participant_index[self.vendor.id_]
        )
        assert isinstance(participant, CaseParticipant)
        participant.add_participant_status(
            make(
                ParticipantStatus,
                context=self.case.id_,
                cvd_role=participant.case_roles,
                rm=RmDimension(state=RM.INVALID),
            )
        )
        self.dl.save(participant)

    @pytest.mark.spec("CM-03-007")
    def test_revalidating_sends_the_same_type_as_a_first_validation(
        self,
    ) -> None:
        """``INVALID → VALID`` is sent as the ``Accept`` ``RECEIVED → VALID`` is."""
        forward = self._validate_type()
        self._record_invalidation()

        reverse = self._validate_type()

        assert forward == "Accept"
        assert reverse == forward

    @pytest.mark.spec("CM-03-007")
    def test_revalidating_is_not_sent_as_an_undo(self) -> None:
        """Taking back an invalidation does not ``Undo`` it."""
        self._record_invalidation()

        assert self._validate_type() != "Undo"
