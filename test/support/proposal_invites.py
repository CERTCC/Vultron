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
"""Index a held Invite for each open embargo proposal (MSM-02-006).

A test that seeds proposals straight onto a case's register skips the
Invite that proposes each one.  The CASE_MANAGER's abandonment of an open
proposal withdraws its Invite, so it refuses a proposal that names none.
"""

from test.support.objects import authored_at
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.case import VulnerabilityCase


def index_open_proposal_invites(
    dl: SqliteDataLayer, case_id: str, case_manager_id: str
) -> None:
    """Hold the CASE_MANAGER's own Invite for each open proposal on
    *case_id* in *dl*, and index it, so the abandonment can withdraw it.

    The CASE_MANAGER sent the Invite: an Invite from another participant
    would take that sender's next sender sequence number, and the
    CASE_MANAGER would then hold that sender's next report until that
    number arrived (SYNC-21-010).
    """
    case = dl.read(case_id)
    assert isinstance(case, VulnerabilityCase)
    for embargo_id in case.proposed_embargo_ids:
        invite_id, _blob = TriggerActivityAdapter(dl).propose_embargo(
            embargo_id=embargo_id,
            case_id=case_id,
            actor=case_manager_id,
            at=authored_at(),
            # Ledgered, not sent, so it names the CASE_MANAGER (ADR-0205).
            invitee=case_manager_id,
        )
        case.pending_embargo_proposal_index[embargo_id] = invite_id
    dl.save(case)
