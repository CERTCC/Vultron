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
"""Finding an invitee's record by actor id, through the case's index.

A record's id is opaque (MV-05-002), so :class:`InviteeRecordReader` reads
``actor_participant_index`` (CM-19-003) and never builds an id from the
invitee's.  ``InviteeIsVendorNode`` is the reader under test: it succeeds
only when it finds the record and the record holds the VENDOR role.
"""

import pytest

from test.core.behaviors.bt_harness import BTTestScenario
from test.support.objects import make
from vultron.core.behaviors.act_key_scope import with_act_keys
from vultron.core.behaviors.act_keys import (
    CASE_ID as CASE_ID_KEY,
    INVITEE_ID as INVITEE_ID_KEY,
)
from vultron.core.behaviors.bridge import BTExecutionResult
from vultron.core.behaviors.case.nodes.invite_reject_participant import (
    InviteeIsVendorNode,
)
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.enums.roles import CVDRole

MANAGER_ID = "https://example.org/actors/manager"
INVITEE_ID = "https://a.example/actors/vendor"
CASE_ID = "https://example.org/cases/case-1"
#: An id that shares nothing with the invitee's.
RECORD_ID = "urn:uuid:7b0c1d2e-0000-4000-8000-000000000001"


@pytest.fixture
def scenario() -> BTTestScenario:
    s = BTTestScenario(actor_id=MANAGER_ID)
    case = make(VulnerabilityCase, id_=CASE_ID, attributed_to=MANAGER_ID)
    record = make(
        CaseParticipant,
        id_=RECORD_ID,
        attributed_to=INVITEE_ID,
        context=CASE_ID,
        case_roles=[CVDRole.VENDOR],
    )
    case.add_participant(record)
    s.seed(record, case)
    return s


def _is_vendor(
    scenario: BTTestScenario, case_id: str, invitee_id: str
) -> BTExecutionResult:
    return scenario.run(
        with_act_keys(
            InviteeIsVendorNode(name="IsVendor"),
            {CASE_ID_KEY: case_id, INVITEE_ID_KEY: invitee_id},
        ),
        activity=object(),
    )


@pytest.mark.spec("CM-19-003")
@pytest.mark.spec("MV-05-002")
def test_the_record_is_found_through_the_index(
    scenario: BTTestScenario,
) -> None:
    scenario.assert_success(_is_vendor(scenario, CASE_ID, INVITEE_ID))


@pytest.mark.spec("MV-05-002")
def test_an_actor_the_index_does_not_name_has_no_record(
    scenario: BTTestScenario,
) -> None:
    """Another host's actor whose id ends the same way is someone else."""
    other = "https://b.example/actors/vendor"

    scenario.assert_failure(_is_vendor(scenario, CASE_ID, other))


def test_a_case_the_store_does_not_hold_has_no_record(
    scenario: BTTestScenario,
) -> None:
    missing = "https://example.org/cases/missing"

    scenario.assert_failure(_is_vendor(scenario, missing, INVITEE_ID))
