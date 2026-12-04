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

"""A participant delivers nothing straight to another participant (VP-18-002).

The outbox delivers an activity to the actors its ``to`` names, and only to
them (OX-08-001, ADR-0109).  So a participant that sends a case-scoped
message delivers it to another participant's inbox exactly when that
participant's id is among the addresses.  These tests run a participant's
case-scoped triggers on a case whose roster also holds a reporter and a
second vendor, and check every activity each one queues: it is addressed to
the CASE_MANAGER and to no other participant, in any addressing field.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest

from test.support.act_runner import run_in_act
from test.support.objects import make
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.core.models.dimensions import RmDimension
from vultron.core.states.rm import RM
from vultron.core.use_cases.triggers.case import SvcAddParticipantStatusUseCase
from vultron.core.use_cases.triggers.note import SvcAddNoteToCaseUseCase
from vultron.core.use_cases.triggers.requests import (
    AddNoteToCaseTriggerRequest,
    AddParticipantStatusTriggerRequest,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.case_participant import (
    ReporterParticipant,
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.case_status import as_ParticipantStatus
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_ADDRESS_FIELDS = ("to", "cc", "bto", "bcc")


@dataclass
class _Roster:
    """A vendor's store holding a case with three other participants."""

    dl: SqliteDataLayer
    vendor_id: str
    case_id: str
    case_manager_id: str
    peer_ids: tuple[str, ...]


def _participant(
    case_id: str, actor_id: str, roles: list[CVDRole]
) -> as_CaseParticipant:
    return make(
        as_CaseParticipant,
        attributed_to=actor_id,
        context=case_id,
        case_roles=roles,
    )


@pytest.fixture
def roster() -> Iterator[_Roster]:
    """The vendor at RM VALID, beside a reporter, a peer vendor and the manager."""
    vendor = make(as_Service, name="Vendor")
    reset_datalayer(vendor.id_)
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=vendor.id_)
    dl.clear_all()
    dl.create(vendor)
    finder_id = make(as_Service, name="Finder").id_
    peer_vendor_id = make(as_Service, name="Peer Vendor").id_
    case_manager_id = make(as_Service, name="Case Manager").id_

    case = make(
        as_VulnerabilityCase, name="Roster Case", attributed_to=case_manager_id
    )
    own = _participant(case.id_, vendor.id_, [CVDRole.VENDOR])
    for rm_state in (RM.RECEIVED, RM.VALID):
        own.participant_statuses.append(
            make(
                as_ParticipantStatus,
                context=case.id_,
                rm=RmDimension(state=rm_state),
            )
        )
    others = [
        make(ReporterParticipant, attributed_to=finder_id, context=case.id_),
        _participant(case.id_, peer_vendor_id, [CVDRole.VENDOR]),
        _participant(case.id_, case_manager_id, [CVDRole.CASE_MANAGER]),
    ]
    for participant in [own, *others]:
        assert isinstance(participant.attributed_to, str)
        case.actor_participant_index[participant.attributed_to] = (
            participant.id_
        )
        case.case_participants.append(participant.id_)
        dl.create(participant)
    dl.create(case)
    yield _Roster(
        dl=dl,
        vendor_id=vendor.id_,
        case_id=case.id_,
        case_manager_id=case_manager_id,
        peer_ids=(finder_id, peer_vendor_id),
    )
    dl.close()
    reset_datalayer(vendor.id_)


def _add_note(roster: _Roster) -> None:
    run_in_act(
        SvcAddNoteToCaseUseCase(
            roster.dl,
            AddNoteToCaseTriggerRequest(
                actor_id=roster.vendor_id,
                case_id=roster.case_id,
                note_name="Question",
                note_content="Is a workaround available?",
            ),
            trigger_activity=TriggerActivityAdapter(roster.dl),
            clock=SystemClock(),
        )
    )


def _add_status(roster: _Roster) -> None:
    run_in_act(
        SvcAddParticipantStatusUseCase(
            roster.dl,
            AddParticipantStatusTriggerRequest(
                actor_id=roster.vendor_id,
                case_id=roster.case_id,
                rm_state=RM.ACCEPTED,
            ),
            trigger_activity=TriggerActivityAdapter(roster.dl),
            clock=SystemClock(),
        )
    )


def _addresses(value: object) -> list[str]:
    """The actor ids one addressing field names."""
    items = value if isinstance(value, list) else [value]
    return [
        item if isinstance(item, str) else str(getattr(item, "id_", item))
        for item in items
        if item is not None
    ]


@pytest.mark.spec("VP-18-002")
@pytest.mark.parametrize(
    "send",
    [
        pytest.param(_add_note, id="note"),
        pytest.param(_add_status, id="participant-status"),
    ],
)
def test_a_participants_case_message_reaches_no_other_participant(
    roster: _Roster, send: Callable[[_Roster], None]
) -> None:
    """Every queued activity names the CASE_MANAGER alone, and no peer.

    The outbox delivers to ``to`` only (OX-08-001), so ``to`` being the
    CASE_MANAGER alone means no other participant's inbox receives it; no
    peer appears in ``cc``, ``bto`` or ``bcc`` either.
    """
    before = set(roster.dl.outbox_list())

    send(roster)

    queued = [
        roster.dl.read(activity_id)
        for activity_id in set(roster.dl.outbox_list()) - before
    ]
    assert queued, "the trigger queued nothing to check"
    for activity in queued:
        assert _addresses(getattr(activity, "to", None)) == [
            roster.case_manager_id
        ]
        named = {
            address
            for field in _ADDRESS_FIELDS
            for address in _addresses(getattr(activity, field, None))
        }
        assert named.isdisjoint(roster.peer_ids), named
