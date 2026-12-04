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

"""Inviting a participant proposes the case's existing embargo (VP-08-001).

The stub Invite (``Invite(VulnerabilityCase preview)[target=Actor]``) is how a
new participant is asked into a case.  On a case with an embargo in force it
must put that embargo before the invitee: the Invite carries the embargo's
terms, and the invitee's consent to them is asked for, not assumed.
"""

from datetime import datetime

import pytest

from test.core.use_cases.received.conftest import (
    seed_store_owner_as_case_manager,
)
from test.core.use_cases.triggers.conftest import ActorStore
from test.core.use_cases.triggers.test_case_joining_trigger import (
    _participant_of,
    _send_stub_invite,
)
from test.support.embargo_register import activate
from test.support.future_dates import days_from_now
from test.support.objects import make
from vultron.core.models.case import VulnerabilityCase
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.wire.as2.vocab.objects.embargo_event import as_EmbargoEvent


@pytest.mark.spec("VP-08-001")
def test_the_stub_invite_proposes_the_embargo_in_force_to_the_invitee(
    actor_store: ActorStore,
) -> None:
    """VP-08-001: the invitee is sent the existing embargo and asked to agree.

    The Invite the invitee receives (its sealed body, OX-07-001) names the
    active embargo, with its end time and ``ACTIVE`` status, in the case
    preview's embargo register; and the invitee's consent row for it reads
    ``INVITED``, a question still open, until the invitee answers.
    """
    manager, dl = actor_store("CaseManager")
    invitee, _ = actor_store("Vendor")
    dl.create(invitee)
    case = make(
        VulnerabilityCase,
        attributed_to=manager.id_,
        name="Embargoed case",
        content="Content",
        stub_summary="Embargoed case summary",
    )
    embargo = make(
        as_EmbargoEvent,
        id_=f"{case.id_}/embargo/e1",
        context=case.id_,
        end_time=days_from_now(45),
    )
    dl.create(embargo)
    activate(case, embargo)
    seed_store_owner_as_case_manager(dl, case)
    dl.create(case)

    invite = _send_stub_invite(dl, manager.id_, case.id_, invitee.id_)

    assert invite["to"] == [invitee.id_]
    register = invite["object"]["preview"]["embargoRegister"]
    proposed = {entry["id"]: entry for entry in register}
    assert embargo.id_ in proposed, "the Invite must carry the embargo"
    assert proposed[embargo.id_]["status"] == "ACTIVE"
    assert (
        datetime.fromisoformat(proposed[embargo.id_]["endTime"])
        == embargo.end_time
    )
    invitee_record = _participant_of(dl, case.id_, invitee.id_)
    assert (
        invitee_record.consent_for(embargo.id_) == EmbargoConsentState.INVITED
    )
