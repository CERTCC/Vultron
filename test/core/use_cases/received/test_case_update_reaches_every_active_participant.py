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
"""A canonical case update reaches every active participant, and only them.

CM-06-001: when the CASE_MANAGER updates canonical case state it notifies
every active participant (CM-10-004).  Each test delivers one received
activity that changes the case to the CASE_MANAGER of a
:class:`LedgerNetwork` whose roster holds three active participants (the
Case Owner, the proposer and a bystander, each a signatory to the embargo in
force) beside three that are not active: a signatory whose closure is
recorded (CM-23-004), a joined participant that has not agreed to the
embargo, and an invitee that never joined (CM-11-006).  Nothing is stubbed:
the received tree, its ledger commit, its recipient selection and the real
factories build what the outbox holds.

Every ledger entry the update commits is sent, as ``Add(CaseLedgerEntry)``,
to each active participant and to none of the others.  An engagement that
moves the sender's RM state is also announced, as
``Announce(VulnerabilityCase)``, to each active participant and to none of
the others (CM-06-001 rationale, ADR-0213).
"""

import json
from collections import defaultdict
from collections.abc import Callable
from typing import Any, cast

import pytest

from test.support.addressing import addressees
from test.support.objects import authored_at, make
from vultron.adapters.outbox_sealed_body import dump_outbound_body
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.core.states.rm import RM
from vultron.wire.as2.factories import (
    add_note_to_case_activity,
    rm_engage_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity
from vultron.wire.as2.vocab.base.objects.object_types import as_Note

from ._ledger_network import (
    BYSTANDER,
    MANAGER,
    OWNER,
    PROPOSER,
    LedgerNetwork,
)
from ._owner_triggers import new_bodies
from .conftest import seed_inert_invitee

#: A signatory whose closure the case records.
CLOSED = "https://example.org/users/closed-vendor"
#: A joined participant whose row for the embargo in force is ``INVITED``.
NON_SIGNATORY = "https://example.org/users/non-signatory"
#: An invitee whose stub Invite is unanswered (``joined`` false).
UNJOINED = "https://example.org/users/unjoined-invitee"

ACTIVE = {OWNER, PROPOSER, BYSTANDER}
INACTIVE = {CLOSED, NON_SIGNATORY, UNJOINED}


def _seat(
    net: LedgerNetwork,
    actor_id: str,
    consent: EmbargoConsentState,
    rm: RM | None = None,
) -> None:
    dl = net.stores[MANAGER]
    case = cast(VulnerabilityCase, dl.read(net.case_id))
    record = make(
        CaseParticipant,
        attributed_to=actor_id,
        context=net.case_id,
        embargo_consents=[
            EmbargoConsent(embargo_id=net.initial_embargo_id, state=consent)
        ],
    )
    if rm is not None:
        record.add_participant_status(
            make(
                ParticipantStatus,
                context=net.case_id,
                attributed_to=actor_id,
                rm=RmDimension(state=rm),
            )
        )
    case.add_participant(record)
    dl.save(record)
    dl.save(case)


def _roster(case_id: str) -> LedgerNetwork:
    """The network's three active participants and three inactive ones.

    The inactive ones are seated before the first ledger entry, so the
    rebuild check starts from a case that holds them.
    """
    net = LedgerNetwork(case_id)
    _seat(net, CLOSED, EmbargoConsentState.AGREED, rm=RM.CLOSED)
    _seat(net, NON_SIGNATORY, EmbargoConsentState.INVITED)
    dl = net.stores[MANAGER]
    case = cast(VulnerabilityCase, dl.read(case_id))
    invitee = seed_inert_invitee(dl, case, UNJOINED)
    invitee.embargo_consents = [
        EmbargoConsent(
            embargo_id=net.initial_embargo_id,
            state=EmbargoConsentState.INVITED,
        )
    ]
    dl.save(invitee)
    dl.save(case)
    net.set_rm(PROPOSER, RM.RECEIVED)
    net.set_rm(PROPOSER, RM.VALID)
    return net


def _note(net: LedgerNetwork) -> as_Activity:
    note = make(
        as_Note,
        content="Is a workaround available?",
        context=net.case_id,
        attributed_to=PROPOSER,
    )
    return add_note_to_case_activity(
        note,
        net.case_id,
        context=net.case_id,
        actor=PROPOSER,
        to=[MANAGER],
        at=authored_at(),
    )


def _engage(net: LedgerNetwork) -> as_Activity:
    return rm_engage_case_activity(
        net.case_id,
        context=net.case_id,
        actor=PROPOSER,
        to=[MANAGER],
        at=authored_at(),
    )


def _recipients(
    bodies: list[dict[str, Any]], activity_type: str, object_type: str
) -> dict[str, set[str]]:
    """The recipients of each *activity_type* body, by its object's id."""
    sent: dict[str, set[str]] = defaultdict(set)
    for body in bodies:
        carried = body.get("object") or {}
        if (
            body["type"] == activity_type
            and carried.get("type") == object_type
        ):
            sent[carried["id"]].update(addressees(body))
    return dict(sent)


@pytest.mark.spec("CM-06-001")
@pytest.mark.parametrize(
    ("update", "announces"),
    [
        pytest.param(_note, False, id="add-note"),
        pytest.param(_engage, True, id="engage-case"),
    ],
)
def test_a_case_update_reaches_every_active_participant_and_no_other(
    update: Callable[[LedgerNetwork], as_Activity], announces: bool
) -> None:
    net = _roster(f"https://example.org/cases/cm-06-001/{update.__name__}")
    manager_dl = net.stores[MANAGER]
    before = set(manager_dl.outbox_list())

    verdict = net.receive(MANAGER, json.loads(dump_outbound_body(update(net))))

    assert verdict.disposition is HandlerDisposition.APPLIED, verdict.reason
    sent = new_bodies(manager_dl, before)
    entries = _recipients(sent, "Add", "CaseLedgerEntry")
    assert entries, "the update committed no ledger entry to fan out"
    for entry_id, recipients in entries.items():
        assert recipients >= ACTIVE, (entry_id, ACTIVE - recipients)
        assert recipients.isdisjoint(INACTIVE), (entry_id, recipients)
    announced = _recipients(sent, "Announce", "VulnerabilityCase").get(
        net.case_id, set()
    )
    if announces:
        assert announced >= ACTIVE, ACTIVE - announced
    assert announced.isdisjoint(INACTIVE), announced
