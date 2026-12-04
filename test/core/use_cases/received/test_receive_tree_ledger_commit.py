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

"""Canonical-signature receive trees commit exactly when they should (CLP-10-013).

``Reject(Offer)`` and ``TentativeReject(Offer)`` are canonical payload
signatures, so the CASE_MANAGER ledgers each one it accepts and every other
receiver skips the commit.  A receiver that refuses the activity commits
nothing (CLP-10-009).  ``Announce(VulnerabilityCase)`` and the bootstrap
``Create(VulnerabilityCase)`` are the documented exemptions: their trees have
no commit stage.
"""

from collections.abc import Callable
from typing import Any, cast

import py_trees
import pytest

from test.support.act_runner import run_in_act
from test.support.case_owner import CASE_OWNER_ID
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.case.announce_case_received_tree import (
    create_announce_vulnerability_case_received_tree,
)
from vultron.core.behaviors.case.case_participant_received_tree import (
    create_add_case_participant_received_tree,
)
from vultron.core.behaviors.case.create_case_received_tree import (
    create_create_case_received_tree,
)
from vultron.core.behaviors.case.nodes.lifecycle import (
    CommitCaseLedgerEntryNode,
)
from vultron.core.models.actor import VultronService
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.dimensions import RmDimension
from vultron.core.models.events import MessageSemantics
from vultron.core.models.events.actor import (
    AnnounceVulnerabilityCaseReceivedEvent,
)
from vultron.core.models.events.report import (
    CloseReportReceivedEvent,
    InvalidateReportReceivedEvent,
)
from vultron.core.models.participant_status import ParticipantStatus
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.actor.announce import (
    AnnounceVulnerabilityCaseReceivedUseCase,
)
from vultron.core.use_cases.received.case.create import (
    CreateCaseReceivedUseCase,
)
from vultron.core.use_cases.received.case_participant import (
    ReinstateParticipantInCaseReceivedUseCase,
)
from vultron.core.use_cases.received.report import (
    CloseReportReceivedUseCase,
    InvalidateReportReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import (
    announce_vulnerability_case_activity,
    rm_close_report_activity,
    rm_invalidate_report_activity,
    rm_submit_report_activity,
)
from vultron.wire.as2.vocab.base.objects.activities.transitive import as_Offer
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)
from vultron.wire.as2.vocab.objects.vulnerability_report import (
    as_VulnerabilityReport,
)

MANAGER_ID = "https://example.org/actors/manager-4304"
VENDOR_ID = "https://example.org/actors/vendor-4304"
FINDER_ID = "https://example.org/actors/finder-4304"
CASE_ID = "https://example.org/cases/c-4304"
REPORT_ID = "https://example.org/reports/r-4304"
NEWCOMER_ID = "https://example.org/actors/newcomer-4304"


def _participant(
    actor_id: str, rm: RM, *roles: CVDRole, tag: str
) -> CaseParticipant:
    return make(
        CaseParticipant,
        id_=f"{CASE_ID}/participants/{tag}",
        attributed_to=actor_id,
        context=CASE_ID,
        case_roles=list(roles),
        participant_statuses=[
            make(
                ParticipantStatus,
                rm=RmDimension(state=rm),
                context=CASE_ID,
                attributed_to=actor_id,
            )
        ],
    )


def _store(
    owner_id: str, rm: RM = RM.RECEIVED, finder_known: bool = True
) -> SqliteDataLayer:
    """*owner_id*'s replica: MANAGER_ID holds CASE_MANAGER, VENDOR_ID is a peer.

    Every owner gets the same case, so a role gate always has a roster to
    resolve the CASE_MANAGER from; only who executes differs.  FINDER_ID, the
    sender of the report verdicts, is a participant at RM *rm* unless
    *finder_known* is false.
    """
    dl = SqliteDataLayer("sqlite:///:memory:", actor_id=owner_id)
    dl.save(make(as_VulnerabilityReport, id_=REPORT_ID, name="r"))
    dl.save(make(VultronService, id_=MANAGER_ID, context=CASE_ID))
    case = make(
        as_VulnerabilityCase,
        id_=CASE_ID,
        name="4304",
        attributed_to=MANAGER_ID,
    )
    case.vulnerability_reports.append(REPORT_ID)
    roster = [
        (MANAGER_ID, (CVDRole.CASE_MANAGER,), "manager"),
        (VENDOR_ID, (), "vendor"),
    ]
    if finder_known:
        roster.append((FINDER_ID, (), "finder"))
    for actor_id, roles, tag in roster:
        participant = _participant(actor_id, rm, *roles, tag=tag)
        dl.save(participant)
        case.case_participants.append(participant.id_)
        case.actor_participant_index[actor_id] = participant.id_
    dl.save(case)
    return dl


def _committed(dl: SqliteDataLayer) -> list[str]:
    return [
        getattr(e, "semantic_type", "")
        for e in dl.list_objects("CaseLedgerEntry")
    ]


def _ports(dl: SqliteDataLayer) -> dict:
    return {
        "sync_port": SyncActivityAdapter(dl),
        "trigger_activity": TriggerActivityAdapter(dl),
        "wire_render_port": As2WireRenderAdapter(),
    }


def _offer() -> as_Offer:
    return rm_submit_report_activity(
        make(as_VulnerabilityReport, id_=REPORT_ID, name="r"),
        to=VENDOR_ID,
        actor=FINDER_ID,
        at=authored_at(),
    )


@pytest.mark.spec("CLP-10-013")
class TestCloseAndInvalidateReportCommit:
    @pytest.mark.spec("HP-01-005")
    @pytest.mark.parametrize(
        ("receiver", "commits"),
        [(MANAGER_ID, True), (VENDOR_ID, False)],
        ids=["case_manager", "other_receiver"],
    )
    def test_invalidate_commits_for_case_manager_only(
        self, receiver: str, commits: bool
    ) -> None:
        """Only the CASE_MANAGER commits; any other receiver refuses the copy
        it was not the CASE_MANAGER for (HP-01-005)."""
        dl = _store(receiver)
        event = cast(
            InvalidateReportReceivedEvent,
            received_event(
                rm_invalidate_report_activity(
                    _offer(), actor=FINDER_ID, to=[receiver], at=authored_at()
                ),
                at=dl,
            ).model_copy(update={"receiving_actor_id": receiver}),
        )

        result = run_in_act(
            InvalidateReportReceivedUseCase(dl, event, **_ports(dl))
        )

        assert result.disposition is (
            HandlerDisposition.APPLIED
            if commits
            else HandlerDisposition.REFUSED
        )
        assert _committed(dl).count(
            MessageSemantics.INVALIDATE_REPORT.value
        ) == (1 if commits else 0)

    @pytest.mark.parametrize(
        "receiver", [MANAGER_ID, VENDOR_ID], ids=["case_manager", "other"]
    )
    @pytest.mark.spec("CM-23-051")
    def test_close_on_a_case_commits_nothing_anywhere(
        self, receiver: str
    ) -> None:
        """A report closure for a report a case holds is refused (CM-23-019).

        The closure is a ``Reject(Offer(VulnerabilityReport))``.
        """
        dl = _store(receiver)
        event = cast(
            CloseReportReceivedEvent,
            received_event(
                rm_close_report_activity(
                    _offer(), actor=FINDER_ID, to=[receiver], at=authored_at()
                ),
                at=dl,
            ).model_copy(update={"receiving_actor_id": receiver}),
        )

        result = run_in_act(
            CloseReportReceivedUseCase(dl, event, **_ports(dl))
        )

        assert result.disposition is HandlerDisposition.REFUSED
        assert _committed(dl) == []
        assert dl.outbox_list() == []

    @pytest.mark.parametrize(
        ("use_case", "build", "semantic"),
        [
            (
                CloseReportReceivedUseCase,
                rm_close_report_activity,
                MessageSemantics.CLOSE_REPORT,
            ),
            (
                InvalidateReportReceivedUseCase,
                rm_invalidate_report_activity,
                MessageSemantics.INVALIDATE_REPORT,
            ),
        ],
        ids=["close", "invalidate"],
    )
    def test_no_case_for_the_report_commits_nothing(
        self,
        # Called with the event received_event builds, whose type follows
        # *build*; the parametrized class is the one that takes it.
        use_case: Callable[..., CloseReportReceivedUseCase]
        | Callable[..., InvalidateReportReceivedUseCase],
        build: Callable[..., Any],
        semantic: MessageSemantics,
    ) -> None:
        """A refused activity leaves no canonical entry (CLP-10-009)."""
        dl = SqliteDataLayer("sqlite:///:memory:", actor_id=MANAGER_ID)
        event = received_event(
            build(
                _offer(), actor=FINDER_ID, to=[MANAGER_ID], at=authored_at()
            ),
            at=dl,
        )
        event = event.model_copy(update={"receiving_actor_id": MANAGER_ID})

        result = run_in_act(use_case(dl, event, **_ports(dl)))

        assert result.disposition is HandlerDisposition.REFUSED
        assert _committed(dl) == []

    @pytest.mark.parametrize(
        ("use_case", "build", "finder_known", "sender_rm", "expected"),
        [
            (
                CloseReportReceivedUseCase,
                rm_close_report_activity,
                False,
                RM.RECEIVED,
                [],
            ),
            (
                InvalidateReportReceivedUseCase,
                rm_invalidate_report_activity,
                False,
                RM.RECEIVED,
                [],
            ),
            # Declaring INVALID after ACCEPTED is backward: the declaration
            # is refused, and only the CASE_MANAGER's RSH-06-004 note is
            # committed (CLP-10-022, #4829).
            (
                InvalidateReportReceivedUseCase,
                rm_invalidate_report_activity,
                True,
                RM.ACCEPTED,
                ["add_note_to_case"],
            ),
            # A sender at RM CLOSED has left and may not act (CM-23-018).
            (
                InvalidateReportReceivedUseCase,
                rm_invalidate_report_activity,
                True,
                RM.CLOSED,
                [],
            ),
        ],
        ids=[
            "close-sender_not_a_participant",
            "invalidate-sender_not_a_participant",
            "invalidate-backward_declaration",
            "invalidate-sender_already_closed",
        ],
    )
    def test_refused_declaration_commits_nothing(
        self,
        # Called with the event received_event builds, whose type follows
        # *build*; the parametrized class is the one that takes it.
        use_case: Callable[..., CloseReportReceivedUseCase]
        | Callable[..., InvalidateReportReceivedUseCase],
        build: Callable[..., Any],
        finder_known: bool,
        sender_rm: RM,
        expected: list[str],
    ) -> None:
        """The case manager refuses ahead of the commit (CLP-10-009).

        Neither an unknown sender nor a backward RM move leaves an entry of
        the declaration behind; a backward move's only entry is the
        CASE_MANAGER's clarification note (CLP-10-022).
        """
        dl = _store(MANAGER_ID, sender_rm, finder_known=finder_known)
        event = received_event(
            build(
                _offer(), actor=FINDER_ID, to=[MANAGER_ID], at=authored_at()
            ),
            at=dl,
        )
        event = event.model_copy(update={"receiving_actor_id": MANAGER_ID})

        result = run_in_act(use_case(dl, event, **_ports(dl)))

        assert result.disposition is HandlerDisposition.REFUSED
        assert _committed(dl) == expected

    def test_redelivered_activity_commits_once(self) -> None:
        """A repeat of the same activity is skipped and adds no entry.

        Invalidate, not Close: no ``Reject(Offer(VulnerabilityReport))`` on a
        case is applied at all (CM-23-019).
        """
        dl = _store(MANAGER_ID)
        event = cast(
            InvalidateReportReceivedEvent,
            received_event(
                rm_invalidate_report_activity(
                    _offer(),
                    actor=FINDER_ID,
                    to=[MANAGER_ID],
                    at=authored_at(),
                ),
                at=dl,
            ).model_copy(update={"receiving_actor_id": MANAGER_ID}),
        )

        first = run_in_act(
            InvalidateReportReceivedUseCase(dl, event, **_ports(dl))
        )
        second = run_in_act(
            InvalidateReportReceivedUseCase(dl, event, **_ports(dl))
        )

        assert first.disposition is HandlerDisposition.APPLIED
        assert second.disposition is HandlerDisposition.SKIPPED
        assert _committed(dl).count("invalidate_report") == 1


@pytest.mark.spec("CLP-10-013")
@pytest.mark.spec("CM-31-011")
def test_add_case_participant_tree_commits() -> None:
    """The Case Owner's reinstatement, ``Add(<Actor>)``, commits.

    Its entry has a replica apply node since #4081
    (``ApplyReinstateCaseParticipantFromLedgerNode``, RSH-08-004), so the tree
    passes ``case_id`` and carries the commit stage.  The CASE_MANAGER's
    commit, refusal and replica behaviour are tested in
    ``test_participant_reinstatement.py``.
    """
    tree = create_add_case_participant_received_tree(
        sender_rule=ReinstateParticipantInCaseReceivedUseCase.sender_entitlement,
        case_id=CASE_ID,
        sender_id=VENDOR_ID,
    )

    assert "GuardedCommitCaseLedgerEntryBT" in [
        node.name for node in tree.iterate()
    ]


def _assert_no_commit_stage(tree: py_trees.behaviour.Behaviour) -> None:
    """Neither the guarded commit subtree nor a bare commit node is present."""
    nodes = list(tree.iterate())
    assert "GuardedCommitCaseLedgerEntryBT" not in [n.name for n in nodes]
    assert not any(isinstance(n, CommitCaseLedgerEntryNode) for n in nodes)


@pytest.mark.spec("CLP-10-013")
@pytest.mark.spec("CLP-10-034")
def test_announce_case_tree_has_no_commit_stage() -> None:
    """``Announce(VulnerabilityCase)`` is the documented exemption.

    Only the CASE_MANAGER sends it and only a participant replica receives it,
    so the tree carries no commit stage.
    """
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="4304",
    )
    event = cast(
        AnnounceVulnerabilityCaseReceivedEvent,
        received_event(
            announce_vulnerability_case_activity(
                case, actor=MANAGER_ID, at=authored_at()
            )
        ),
    )

    tree = create_announce_vulnerability_case_received_tree(
        case_obj=case,
        request=event,
        sender_rule=AnnounceVulnerabilityCaseReceivedUseCase.sender_entitlement,
    )

    _assert_no_commit_stage(tree)


@pytest.mark.spec("CLP-10-013")
@pytest.mark.spec("CLP-02-013")
@pytest.mark.spec("CLP-10-034")
def test_bootstrap_create_case_tree_has_no_commit_stage() -> None:
    """The bootstrap ``Create(VulnerabilityCase)`` is exempt like its Announce.

    Only the CASE_MANAGER sends it and only a participant receives it; the
    case's genesis entry was committed where the CASE_MANAGER created the
    case, so the participant's tree carries no commit stage.
    """
    case = make(
        as_VulnerabilityCase,
        attributed_to=CASE_OWNER_ID,
        id_=CASE_ID,
        name="4476",
    )

    tree = create_create_case_received_tree(
        case,
        CASE_ID,
        MANAGER_ID,
        sender_rule=CreateCaseReceivedUseCase.sender_entitlement,
    )

    _assert_no_commit_stage(tree)
