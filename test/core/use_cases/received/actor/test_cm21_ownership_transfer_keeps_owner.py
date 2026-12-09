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
"""The previous Case Owner stays in the case after a transfer (CM-21-009).

The transfer runs as the CASE_MANAGER's inbox runs it: the Case Owner's
proposal, then the transferee's ``Accept`` of the Offer the CASE_MANAGER
made from it, through the harness of ``test_ownership.py``.
"""

from collections.abc import Callable
from typing import Any

import pytest

from test.core.use_cases.received.actor.test_ownership import (
    _COORDINATOR_ID,
    _VENDOR_ID,
    _accept,
    _ownership_offer_harness,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.participants.recipients import case_content_recipients
from vultron.core.states.rm import RM
from vultron.enums.roles import CVDRole

CASE_ID = "https://example.org/cases/cm21-009"


@pytest.mark.spec("CM-21-009")
@pytest.mark.spec("CM-21-003")
def test_the_previous_owner_remains_a_participant(
    make_payload: Callable[..., Any],
) -> None:
    """After the transfer the old owner keeps its record, seat and standing.

    Only ``CASE_OWNER`` moves (CM-21-003): the record is still on the
    roster, still joined and not removed or closed, so the old owner is
    still sent the case's content (CM-10-004).
    """
    dl, deliver, _ = _ownership_offer_harness(make_payload, CASE_ID)
    case = dl.read_case(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    record_id = case.actor_participant_index[_VENDOR_ID]
    disposition, offer = deliver(
        _COORDINATOR_ID, "https://example.org/activities/cm21-009-proposal"
    )
    assert disposition is HandlerDisposition.APPLIED

    result = _accept(dl, make_payload, offer)

    assert result.disposition is HandlerDisposition.APPLIED, result
    case = dl.read_case(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    assert case.attributed_to == _COORDINATOR_ID, "ownership did not move"
    assert case.actor_participant_index[_VENDOR_ID] == record_id
    assert record_id in case.case_participants
    record = dl.read(record_id)
    assert isinstance(record, CaseParticipant)
    assert CVDRole.CASE_OWNER not in record.case_roles
    assert record.joined
    assert not record.removed
    assert all(
        status.rm is None or status.rm.state is not RM.CLOSED
        for status in record.participant_statuses
    )
    assert case.is_active_participant(record)
    assert _VENDOR_ID in case_content_recipients(case, dl)
