"""Tests for SvcProposeEmbargoUseCase."""

from datetime import UTC, datetime, timedelta

import pytest

from test.support.act_runner import FixedClock, run_in_act
from test.support.ledger import committed_semantic_types, ledger_entries
from test.support.trigger_results import activity_of
from vultron.adapters.driven.clock import SystemClock
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.core.behaviors.embargo.nodes import EMBARGO_INVITE_SEMANTIC_TYPE
from vultron.core.models.events import MessageSemantics
from vultron.core.states.em import EM
from vultron.core.use_cases.triggers.embargo import SvcProposeEmbargoUseCase
from vultron.core.use_cases.triggers.requests import (
    ProposeEmbargoTriggerRequest,
)
from vultron.errors import (
    VultronInvalidStateTransitionError,
    VultronValidationError,
)
from vultron.semantic_registry import find_matching_semantics
from vultron.wire.as2.parser import parse_activity
from vultron.wire.as2.vocab.base.objects.actors import as_Service

from .conftest import (
    _build_exited_case,
    _build_unbound_case_with_case_manager,
)


def test_propose_embargo_invalid_state_does_not_persist_embargo(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """Invalid embargo proposals must not leave behind persisted embargoes."""
    finder, finder_dl = finder_actor_and_dl
    case = _build_exited_case(finder_dl, finder.id_)

    before = len(list(finder_dl.list_objects("EmbargoEvent")))
    request = ProposeEmbargoTriggerRequest(
        actor_id=finder.id_,
        case_id=case.id_,
        end_time=datetime.now(tz=UTC) + timedelta(days=1),
    )

    with pytest.raises(VultronInvalidStateTransitionError):
        run_in_act(
            SvcProposeEmbargoUseCase(
                finder_dl,
                request,
                trigger_activity=TriggerActivityAdapter(finder_dl),
                sync_port=SyncActivityAdapter(finder_dl),
                wire_render_port=As2WireRenderAdapter(),
                clock=SystemClock(),
            )
        )

    after = len(list(finder_dl.list_objects("EmbargoEvent")))
    assert after == before


@pytest.mark.spec("EP-09-008")
def test_propose_embargo_updates_case_state_via_bt_path(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """ProposeEmbargo transitions EM.NONE → EM.PROPOSED and queues activity."""
    from typing import cast

    from vultron.core.models.case import VulnerabilityCase

    finder, finder_dl = finder_actor_and_dl
    case = _build_unbound_case_with_case_manager(finder_dl, finder.id_)
    request = ProposeEmbargoTriggerRequest(
        actor_id=finder.id_,
        case_id=case.id_,
        end_time=datetime.now(tz=UTC) + timedelta(days=7),
    )

    result = run_in_act(
        SvcProposeEmbargoUseCase(
            finder_dl,
            request,
            trigger_activity=TriggerActivityAdapter(finder_dl),
            sync_port=SyncActivityAdapter(finder_dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    assert result.activity is not None
    updated_case = cast(VulnerabilityCase, finder_dl.read(case.id_))
    assert updated_case.current_status.em.state == EM.PROPOSED
    assert len(updated_case.proposed_embargo_ids) == 1
    # The CASE_MANAGER's own proposal is committed (#4085); it has no other
    # participant to relay it to, so nothing is addressed to itself.
    assert EMBARGO_INVITE_SEMANTIC_TYPE in committed_semantic_types(
        finder_dl, case.id_
    )
    assert not activity_of(result).get("to")


@pytest.mark.spec("RF-08-005")
@pytest.mark.spec("CM-24-023")
@pytest.mark.spec("RF-08-006")
def test_the_case_managers_own_proposal_starts_the_thread_its_entries_follow(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The CASE_MANAGER's own proposal starts a thread; what follows names it.

    The proposal names nothing, and the consent rows and the case-status
    snapshot that follow it name it in ``inReplyTo`` (RF-08-005, ADR-0204).
    """
    finder, finder_dl = finder_actor_and_dl
    case = _build_unbound_case_with_case_manager(finder_dl, finder.id_)
    before = len(ledger_entries(finder_dl, case.id_))

    run_in_act(
        SvcProposeEmbargoUseCase(
            finder_dl,
            ProposeEmbargoTriggerRequest(
                actor_id=finder.id_,
                case_id=case.id_,
                end_time=datetime.now(tz=UTC) + timedelta(days=7),
            ),
            trigger_activity=TriggerActivityAdapter(finder_dl),
            sync_port=SyncActivityAdapter(finder_dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    new = ledger_entries(finder_dl, case.id_)[before:]
    (proposal,) = [
        e for e in new if e.semantic_type == EMBARGO_INVITE_SEMANTIC_TYPE
    ]
    caused = [e for e in new if e is not proposal]
    assert "inReplyTo" not in proposal.payload_snapshot
    assert {e.semantic_type for e in caused} >= {
        "add_case_status_to_case",
        "create_embargo_consent",
    }
    assert {e.payload_snapshot.get("inReplyTo") for e in caused} == {
        proposal.payload_snapshot["id"]
    }


@pytest.mark.spec("EP-09-010")
@pytest.mark.spec("VAM-05-005")
def test_the_case_managers_own_proposal_names_it_in_target(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
) -> None:
    """The CASE_MANAGER's ledgered proposal is an embargo Invite (ADR-0205).

    It is addressed to nobody, since the relay asks each participant, so its
    ``target`` names the CASE_MANAGER; the committed entry's payload still
    classifies as the semantic type it is ledgered under (ADR-0140).
    """
    finder, finder_dl = finder_actor_and_dl
    case = _build_unbound_case_with_case_manager(finder_dl, finder.id_)
    request = ProposeEmbargoTriggerRequest(
        actor_id=finder.id_,
        case_id=case.id_,
        end_time=datetime.now(tz=UTC) + timedelta(days=7),
    )

    result = run_in_act(
        SvcProposeEmbargoUseCase(
            finder_dl,
            request,
            trigger_activity=TriggerActivityAdapter(finder_dl),
            sync_port=SyncActivityAdapter(finder_dl),
            wire_render_port=As2WireRenderAdapter(),
            clock=SystemClock(),
        )
    )

    sent = activity_of(result)
    assert sent["target"] == finder.id_
    assert not sent.get("to")
    (entry,) = [
        e
        for e in ledger_entries(finder_dl, case.id_)
        if e.semantic_type == EMBARGO_INVITE_SEMANTIC_TYPE
    ]
    snapshot = entry.payload_snapshot
    assert snapshot["target"] == finder.id_
    assert (
        find_matching_semantics(parse_activity(snapshot))
        == MessageSemantics.INVITE_TO_EMBARGO_ON_CASE
    )


@pytest.mark.spec("CS-13-002")
@pytest.mark.parametrize(
    ("offset", "refused"),
    [
        (-timedelta(days=1), True),
        (timedelta(0), True),
        (timedelta(microseconds=1), False),
    ],
    ids=["before-the-act", "at-the-act", "just-after-the-act"],
)
def test_propose_embargo_refuses_an_end_not_after_the_act(
    finder_actor_and_dl: tuple[as_Service, SqliteDataLayer],
    offset: timedelta,
    refused: bool,
) -> None:
    """The end is judged against the act's instant, not a clock read.

    The boundary sits at the act's own instant (ADR-0176): an end one
    microsecond after it is taken, though the wall clock has moved past it
    by the time the trigger runs.  A refused proposal leaves no embargo
    behind.
    """
    finder, finder_dl = finder_actor_and_dl
    case = _build_unbound_case_with_case_manager(finder_dl, finder.id_)
    at = datetime.now(tz=UTC)
    request = ProposeEmbargoTriggerRequest(
        actor_id=finder.id_, case_id=case.id_, end_time=at + offset
    )
    use_case = SvcProposeEmbargoUseCase(
        finder_dl,
        request,
        trigger_activity=TriggerActivityAdapter(finder_dl),
        sync_port=SyncActivityAdapter(finder_dl),
        wire_render_port=As2WireRenderAdapter(),
        clock=FixedClock(at),
    )

    if refused:
        with pytest.raises(VultronValidationError, match="in the future"):
            run_in_act(use_case)
        assert list(finder_dl.list_objects("EmbargoEvent")) == []
    else:
        assert run_in_act(use_case).activity is not None
