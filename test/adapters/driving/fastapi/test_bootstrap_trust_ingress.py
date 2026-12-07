#!/usr/bin/env python
"""End-to-end: only the bootstrap handoff makes a CASE_MANAGER trusted (CBT).

A receiver learns which actor is a case's CASE_MANAGER from a trust anchor it
wrote itself, from a relationship it had before the case arrived: the report
it submitted (CBT-01-005) or the stub Invite it received (PCR-03-004).  These
tests drive the real inbox: the proof verification stage the route runs
(SIG-03), ``run_inbox_pipeline``, the FastAPI adapters and the production
dispatcher, with bodies signed by their senders' seeded keys.
"""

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

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import AsyncMock

import pytest

from test.support.act_clock import ACT_AT
from test.support.objects import authored_at, make
from test.support.received import delivered_body
from test.support.signing import PublishedProfileFetcher, signed_body
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import (
    ledger_entry_to_wire,
)
from vultron.adapters.driving.fastapi.inbox_handler import make_dispatcher
from vultron.adapters.driving.fastapi.inbox_orchestration import (
    pipeline,
    run_inbox_pipeline,
)
from vultron.adapters.driving.fastapi.inbox_verification import (
    ProfileKeyProofVerifier,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.pending_case_inbox import VultronPendingCaseInbox
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.models.verified_proof import VerifiedProof
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    add_log_entry_activity,
    announce_vulnerability_case_activity,
    create_case_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.base import as_Activity

_RECEIVER = "https://example.org/users/receiver-cbt"
_CASE_MANAGER = "https://example.org/actors/case-manager-cbt"
_REPORT_RECEIVER = "https://example.org/users/report-receiver-cbt"
_STRANGER = "https://example.org/actors/stranger-cbt"
_CASE_ID = "https://example.org/cases/case-cbt"
_REPORT_ID = "https://example.org/reports/report-cbt"


@pytest.fixture(autouse=True)
def clear_actor_locks() -> Iterator[None]:
    pipeline._actor_inbox_locks.clear()
    yield
    pipeline._actor_inbox_locks.clear()


@pytest.fixture
def dl() -> Iterator[SqliteDataLayer]:
    """The receiver's own store (ADR-0073), holding no case yet."""
    db = SqliteDataLayer("sqlite:///:memory:", actor_id=_RECEIVER)
    yield db
    db.close()


def _case(manager: str) -> VulnerabilityCase:
    """The case as *manager* sends it: its roster inline, naming *manager*
    CASE_MANAGER and the receiver a reporter of the case's report."""
    manager_record = make(
        CaseParticipant,
        attributed_to=manager,
        context=_CASE_ID,
        case_roles=[CVDRole.CASE_MANAGER],
    )
    owner = make(
        CaseParticipant,
        attributed_to=_REPORT_RECEIVER,
        context=_CASE_ID,
        case_roles=[CVDRole.CASE_OWNER],
    )
    reporter = make(
        CaseParticipant,
        attributed_to=_RECEIVER,
        context=_CASE_ID,
        case_roles=[CVDRole.REPORTER],
    )
    return make(
        VulnerabilityCase,
        id_=_CASE_ID,
        attributed_to=_REPORT_RECEIVER,
        case_participants=[manager_record, owner, reporter],
        actor_participant_index={
            manager: manager_record.id_,
            _REPORT_RECEIVER: owner.id_,
            _RECEIVER: reporter.id_,
        },
        vulnerability_reports=[_REPORT_ID],
    )


def _body(activity: as_Activity) -> dict[str, Any]:
    """The body its sender delivers: stamped and signed by its actor."""
    return delivered_body(activity)


def _authenticated(body: dict[str, Any]) -> tuple[VerifiedProof, ...]:
    """The proofs the inbox's verification stage verifies on *body*.

    Raises if the body is not authenticated as its actor's: every body these
    tests deliver is.
    """
    proofs = asyncio.run(
        ProfileKeyProofVerifier(PublishedProfileFetcher(), _RECEIVER).verify(
            body
        )
    )
    assert proofs, "the body carries no verified proof"
    return proofs


def _deliver(dl: SqliteDataLayer, body: dict[str, Any]) -> None:
    """One authenticated inbound POST's background task, run to completion."""
    asyncio.run(
        run_inbox_pipeline(
            body,
            dl,
            _RECEIVER,
            make_dispatcher(),
            AsyncMock(),
            arrived_at=ACT_AT,
            verified_proofs=_authenticated(body),
        )
    )


def _case_state(dl: SqliteDataLayer) -> dict[str, int]:
    """How many case-state records *dl* holds, by type."""
    counts = dl.count_all()
    return {
        type_: counts.get(type_, 0)
        for type_ in (
            "VulnerabilityCase",
            "CaseParticipant",
            "CaseLedgerEntry",
            "CaseStatus",
            "ParticipantStatus",
        )
    }


_NO_CASE_STATE = {
    "VulnerabilityCase": 0,
    "CaseParticipant": 0,
    "CaseLedgerEntry": 0,
    "CaseStatus": 0,
    "ParticipantStatus": 0,
}


def _trusted_manager(dl: SqliteDataLayer) -> str | None:
    """The CASE_MANAGER a trust anchor *dl* wrote names for the case."""
    pending = dl.read(VultronPendingCaseInbox.build_id(_CASE_ID))
    if isinstance(pending, VultronPendingCaseInbox) and (
        pending.invite_anchored
    ):
        return pending.case_actor_id
    for link in dl.list_objects("ReportCaseLink"):
        if isinstance(link, VultronReportCaseLink) and (
            link.case_id == _CASE_ID
        ):
            return link.case_manager_id
    return None


@pytest.mark.spec("CBT-02-002")
@pytest.mark.parametrize(
    "case_message",
    [
        pytest.param(
            lambda case: announce_vulnerability_case_activity(
                case,
                actor=_STRANGER,
                to=[_RECEIVER],
                context=_CASE_ID,
                at=authored_at(),
            ),
            id="announce",
        ),
        pytest.param(
            lambda case: create_case_activity(
                case, actor=_STRANGER, to=[_RECEIVER], at=authored_at()
            ),
            id="create",
        ),
    ],
)
def test_an_authenticated_stranger_is_not_trusted_as_case_manager(
    dl: SqliteDataLayer,
    case_message: Callable[[VulnerabilityCase], as_Activity],
) -> None:
    """A case message whose proof verifies as its sender's, from an actor no
    trust anchor names, makes the sender no CASE_MANAGER and stores no case,
    though the case it carries names the sender CASE_MANAGER."""
    body = _body(case_message(_case(_STRANGER)))

    _deliver(dl, body)

    assert dl.read(_CASE_ID) is None
    assert _case_state(dl) == _NO_CASE_STATE
    assert _trusted_manager(dl) is None


@pytest.mark.spec("CBT-02-002")
def test_the_same_authenticated_case_message_is_trusted_after_the_handoff(
    dl: SqliteDataLayer,
) -> None:
    """The explicit handoff is what admits the CASE_MANAGER: with the trust
    anchor its stub Invite leaves (PCR-03-004), the same kind of signed
    ``Announce`` seeds the case."""
    dl.save(
        VultronPendingCaseInbox(
            case_id=_CASE_ID,
            case_actor_id=_CASE_MANAGER,
            invite_anchored=True,
            queued_at=ACT_AT,
        )
    )

    _deliver(
        dl,
        _body(
            announce_vulnerability_case_activity(
                _case(_CASE_MANAGER),
                actor=_CASE_MANAGER,
                to=[_RECEIVER],
                context=_CASE_ID,
                at=authored_at(),
            )
        ),
    )

    assert isinstance(dl.read(_CASE_ID), VulnerabilityCase)


def _expect_introduction(dl: SqliteDataLayer) -> None:
    """The receiver submitted the report to the report receiver, so it
    expects the case to be introduced by that actor (CBT-01-005)."""
    dl.save(
        VultronReportCaseLink(
            report_id=_REPORT_ID,
            case_id=None,
            case_creator_id=_REPORT_RECEIVER,
        )
    )


def _ledger_add(case: VulnerabilityCase) -> dict[str, Any]:
    """The CASE_MANAGER's fan-out of the case's genesis-anchored entry."""
    entry = _to_persistable_entry(
        HashChainLedgerRecord(
            case_id=_CASE_ID,
            log_index=0,
            object_id="https://example.org/activities/cbt-0",
            semantic_type="add_note_to_case",
            # The snapshot is the CASE_MANAGER's own act, signed by it
            # (SIG-04-002).
            payload_snapshot=signed_body(
                {
                    "id": "https://example.org/activities/cbt-0",
                    "type": "Add",
                    "actor": _CASE_MANAGER,
                    "object": {
                        "id": "https://example.org/notes/cbt-0",
                        "type": "Note",
                        "content": "before the introduction",
                        "published": "2026-01-01T00:00:00+00:00",
                        "context": _CASE_ID,
                    },
                    "target": _CASE_ID,
                }
            ),
            prev_log_hash=case.genesis_hash,
            received_at=ACT_AT,
        )
    )
    return _body(
        add_log_entry_activity(
            ledger_entry_to_wire(entry),
            actor=_CASE_MANAGER,
            to=[_RECEIVER],
            at=authored_at(),
        )
    )


@pytest.mark.spec("CBT-03-002")
def test_case_manager_messages_before_the_introduction_change_no_case_state(
    dl: SqliteDataLayer,
) -> None:
    """The CASE_MANAGER's ``Announce`` and ledger ``Add`` reach the reporter
    before the report receiver's introduction (CBT-01-010).  Neither writes
    any case state until that bootstrap is validated; then the case is
    seeded and the held entry applies."""
    _expect_introduction(dl)
    case = _case(_CASE_MANAGER)

    _deliver(
        dl,
        _body(
            announce_vulnerability_case_activity(
                case,
                actor=_CASE_MANAGER,
                to=[_RECEIVER],
                context=_CASE_ID,
                at=authored_at(),
            )
        ),
    )
    _deliver(dl, _ledger_add(case))

    assert _case_state(dl) == _NO_CASE_STATE
    assert dl.read("https://example.org/notes/cbt-0") is None
    assert _trusted_manager(dl) is None

    _deliver(
        dl,
        _body(
            create_case_activity(
                case, actor=_REPORT_RECEIVER, to=[_RECEIVER], at=authored_at()
            )
        ),
    )

    assert isinstance(dl.read(_CASE_ID), VulnerabilityCase)
    assert _trusted_manager(dl) == _CASE_MANAGER
    assert _case_state(dl)["CaseLedgerEntry"] == 1
