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
"""A participant that joined through an Invite sends RV and RI as its Invite reply.

VAM-02-004 and VAM-02-005: the direct report recipient's RV and RI are
``Accept`` and ``TentativeReject`` of the ``Offer(VulnerabilityReport)``; a
participant that joined through an Invite sends them as the full-case
Invite reply of VAM-04-012 and VAM-04-013.  The participant here holds the
report, the finder's Offer (addressed to the vendor alone) and the
full-case Invite.  Its report judgement trigger is refused with nothing
queued, and its full-case Invite reply trigger emits an ``Accept`` or
``TentativeReject`` of the Invite that its receiver reads as the full-case
RV or RI, never as ``VALIDATE_REPORT`` or ``INVALIDATE_REPORT``.
"""

import json
from collections.abc import Iterator

import pytest

from test.core.use_cases.triggers.test_full_case_invite_triggers import (
    _MANAGER,
    _hold_invite,
    _run,
)
from test.core.use_cases.triggers.test_report_triggers import (
    _make_actor_dl,
    _make_offer,
)
from test.support.act_runner import run_in_act
from test.support.objects import make
from test.support.trigger_results import activity_of
from test.support.use_case_ports import use_case_ports
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    reset_datalayer,
)
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.outbox_sealed_body import read_sealed_body
from vultron.core.models.events import MessageSemantics
from vultron.core.models.ledger_position import LedgerPosition
from vultron.core.use_cases.triggers.full_case_invite import (
    SvcAcceptFullCaseInviteUseCase,
    SvcTentativeRejectFullCaseInviteUseCase,
)
from vultron.core.use_cases.triggers.report import (
    SvcInvalidateReportUseCase,
    SvcValidateReportUseCase,
)
from vultron.core.use_cases.triggers.requests import (
    AcceptFullCaseInviteTriggerRequest,
    InvalidateReportTriggerRequest,
    TentativeRejectFullCaseInviteTriggerRequest,
    ValidateReportTriggerRequest,
)
from vultron.errors import VultronValidationError
from vultron.semantic_registry import find_matching_semantics
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

_FINDER = "https://example.org/actors/finder-invite-joined"
_VENDOR = "https://example.org/actors/vendor-invite-joined"
_CASE = "https://example.org/cases/invite-joined-judgement"

_JUDGEMENTS = [
    pytest.param(
        SvcValidateReportUseCase,
        ValidateReportTriggerRequest,
        SvcAcceptFullCaseInviteUseCase,
        AcceptFullCaseInviteTriggerRequest,
        "Accept",
        MessageSemantics.ACCEPT_INVITE_ACTOR_TO_FULL_CASE,
        id="RV",
        marks=pytest.mark.spec("VAM-02-004"),
    ),
    pytest.param(
        SvcInvalidateReportUseCase,
        InvalidateReportTriggerRequest,
        SvcTentativeRejectFullCaseInviteUseCase,
        TentativeRejectFullCaseInviteTriggerRequest,
        "TentativeReject",
        MessageSemantics.TENTATIVE_REJECT_INVITE_ACTOR_TO_FULL_CASE,
        id="RI",
        marks=pytest.mark.spec("VAM-02-005"),
    ),
]


class _Joiner:
    """A participant's store after it joined through the full-case Invite."""

    def __init__(self) -> None:
        self.actor, self.dl = _make_actor_dl("Invite-joined Co")
        report = make(as_VulnerabilityReport, name="CVE-2026-7097")
        self.dl.create(report)
        case = make(
            as_VulnerabilityCase,
            id_=_CASE,
            name="INVITE-JOINED",
            attributed_to=_MANAGER,
            vulnerability_reports=[report.id_],
        )
        self.dl.create(case)
        # The finder's Offer reached this store, but was sent to the vendor:
        # the joiner never received it (CM-11-020).
        self.offer_id = _make_offer(
            self.dl, report, _VENDOR, actor_id=_FINDER
        ).id_
        self.invite_id = _hold_invite(
            self.dl,
            self.actor,
            case.id_,
            LedgerPosition(log_index=-1, entry_hash=case.genesis_hash),
        )

    def close(self) -> None:
        self.dl.clear_all()
        self.dl.close()
        reset_datalayer(self.actor.id_)


@pytest.fixture
def joiner() -> Iterator[_Joiner]:
    joiner = _Joiner()
    yield joiner
    joiner.close()


@pytest.mark.parametrize(
    (
        "report_use_case",
        "report_request",
        "invite_use_case",
        "invite_request",
        "verb",
        "invite_semantics",
    ),
    _JUDGEMENTS,
)
def test_the_invite_joined_participant_judges_by_its_invite_reply(
    joiner: _Joiner,
    report_use_case: type[
        SvcValidateReportUseCase | SvcInvalidateReportUseCase
    ],
    report_request: type[
        ValidateReportTriggerRequest | InvalidateReportTriggerRequest
    ],
    invite_use_case: type[
        SvcAcceptFullCaseInviteUseCase
        | SvcTentativeRejectFullCaseInviteUseCase
    ],
    invite_request: type[
        AcceptFullCaseInviteTriggerRequest
        | TentativeRejectFullCaseInviteTriggerRequest
    ],
    verb: str,
    invite_semantics: MessageSemantics,
) -> None:
    actor: as_Service = joiner.actor
    dl: SqliteDataLayer = joiner.dl
    before = set(dl.outbox_list())

    # No Accept/TentativeReject(Offer(VulnerabilityReport)) from a joiner.
    with pytest.raises(VultronValidationError, match="full-case Invite"):
        run_in_act(
            report_use_case(
                dl,
                report_request(actor_id=actor.id_, offer_id=joiner.offer_id),
                trigger_activity=TriggerActivityAdapter(dl),
                clock=SystemClock(),
                **use_case_ports(dl),
            )
        )
    assert set(dl.outbox_list()) == before

    # Its judgement is the full-case Invite reply.
    activity = activity_of(
        _run(
            invite_use_case,
            invite_request(actor_id=actor.id_, invite_id=joiner.invite_id),
            dl,
        )
    )
    sealed = read_sealed_body(dl, activity["id"])
    assert sealed is not None
    body = json.loads(sealed.body)
    assert body["type"] == verb
    assert body["to"] == [_MANAGER]
    assert body["object"]["id"] == joiner.invite_id
    assert body["object"]["type"] == "Invite"
    assert body["object"]["object"]["type"] == "VulnerabilityCase"

    # The receiver reads the full-case RV/RI, not VALIDATE/INVALIDATE_REPORT.
    assert find_matching_semantics(parse_activity(body)) is invite_semantics
