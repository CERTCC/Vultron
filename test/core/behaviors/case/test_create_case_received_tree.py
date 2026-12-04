"""Tree-level tests for the received ``Create(VulnerabilityCase)`` bootstrap.

The handler-level dispositions are covered in
``test/core/use_cases/received/case/test_create.py``; these tests pin what is
specific to the tree (#3874, CLP-10-005, CLP-10-007): the route is chosen once,
a refusal is reported with the chosen route's own reason, and intake archives
the Create whatever the verdict (CLP-10-018).
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, cast

import py_trees
import pytest
from py_trees.common import Status

from test.support.act_clock import ACT_AT
from test.support.act_runner import run_tree
from test.support.case_owner import (
    CONSTRUCTED_CASE_OWNERSHIP,
)
from test.support.embargo_register import register
from test.support.inbox_replay import (
    RecordingInboxReplay,
    held_depth,
    hold_received,
    ledger_announce_event,
)
from test.support.objects import authored_at, make
from test.support.received import MakePayload, received_event
from test.support.store_faults import OUTBOX_DOWN, break_outbox
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.core.behaviors.bridge import BTBridge, BTExecutionResult
from vultron.core.behaviors.case.create_case_received_tree import (
    create_create_case_received_tree,
)
from vultron.core.behaviors.case.nodes import (
    replica_bootstrap as _replica_bootstrap,
)
from vultron.core.behaviors.case.nodes.replica_bootstrap import (
    BootstrapRoute,
    ClassifyBootstrapRouteNode,
)
from vultron.core.behaviors.case.received_run import find_node, node_failed
from vultron.core.behaviors.sender_entitlement import (
    SenderIsExpectedCaseCreatorNode,
)
from vultron.core.behaviors.sync.nodes.chain import _to_persistable_entry
from vultron.core.models._helpers import _as_id
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_ledger import HashChainLedgerRecord
from vultron.core.models.embargo_consent import EmbargoConsent
from vultron.core.models.events.case import CreateCaseReceivedEvent
from vultron.core.models.received_activity_record import (
    ReceivedActivityRecord,
)
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.report_case_link import VultronReportCaseLink
from vultron.core.services.genesis_reject_limit import (
    last_genesis_reject_at,
    record_genesis_reject,
)
from vultron.core.use_cases.received.case.create import (
    CreateCaseReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories import create_case_activity
from vultron.wire.as2.vocab.base.objects.activities.transitive import (
    as_Create,
)
from vultron.wire.as2.vocab.objects.case_participant import (
    as_CaseParticipant,
)
from vultron.wire.as2.vocab.objects.vulnerability_case import (
    as_VulnerabilityCase,
)

_RECEIVER = "https://example.org/actors/reporter"
_CREATOR = "https://example.org/actors/creator"
_IMPOSTER = "https://example.org/actors/imposter"
_CASE_ID = "https://example.org/cases/tree-test"
_REPORT_ID = "https://example.org/reports/tree-test"


@pytest.fixture
def make_payload() -> MakePayload:
    """Extract the received event from an AS2 activity."""
    return received_event


@pytest.fixture
def dl() -> SqliteDataLayer:
    return SqliteDataLayer("sqlite:///:memory:", actor_id=_RECEIVER)


def _case(manager: str = _CREATOR) -> as_VulnerabilityCase:
    participant = make(
        as_CaseParticipant,
        case_roles=[CVDRole.CASE_MANAGER],
        id_=f"{_CASE_ID}/participants/manager",
        attributed_to=manager,
        context=_CASE_ID,
        name="manager",
    )
    return as_VulnerabilityCase.model_construct(
        **CONSTRUCTED_CASE_OWNERSHIP,
        id_=_CASE_ID,
        name="tree test",
        case_participants=[participant],
        vulnerability_reports=[_REPORT_ID],
    )


def _run(
    dl: SqliteDataLayer,
    make_payload: Callable[..., Any],
    sender: str,
    case: as_VulnerabilityCase,
) -> tuple[
    py_trees.composites.Sequence, BTExecutionResult, BootstrapRoute, as_Create
]:
    activity = create_case_activity(
        case, actor=sender, to=[_RECEIVER], at=authored_at()
    )
    event = make_payload(activity, at=dl)
    tree = create_create_case_received_tree(
        event.case,
        _CASE_ID,
        sender,
        sender_rule=CreateCaseReceivedUseCase.sender_entitlement,
    )
    result = run_tree(
        BTBridge(datalayer=dl), tree=tree, actor_id=_RECEIVER, activity=event
    )
    classify = find_node(tree, ClassifyBootstrapRouteNode)
    assert classify is not None
    return tree, result, classify.route, activity


def _link(creator: str | None = _CREATOR) -> VultronReportCaseLink:
    return VultronReportCaseLink(
        report_id=_REPORT_ID, case_id=None, case_creator_id=creator
    )


@pytest.mark.spec("PCR-02-005")
def test_pending_link_selects_the_trusted_route(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """The trusted route seeds the replica from the ``Create``'s copy."""
    link = _link()
    dl.save(link)

    _, result, route, _ = _run(dl, make_payload, _CREATOR, _case())

    assert result.status == Status.SUCCESS
    assert route.name == "trusted"
    assert route.replica_stored is True
    assert isinstance(dl.read(_CASE_ID), VulnerabilityCase)
    bound = dl.read(link.id_)
    assert isinstance(bound, VultronReportCaseLink)
    assert bound.case_id == _CASE_ID


@pytest.mark.spec("SYNC-15-023")
def test_seeding_from_a_create_clears_the_genesis_reject_record(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """The Create seed ends the wait, so its genesis Reject record goes."""
    dl.save(_link())
    record_genesis_reject(dl, _CASE_ID, datetime(2026, 1, 1, tzinfo=UTC))

    _, result, route, _ = _run(dl, make_payload, _CREATOR, _case())

    assert result.status == Status.SUCCESS
    assert route.replica_stored is True
    assert last_genesis_reject_at(dl, _CASE_ID) is None


@pytest.mark.spec("SYNC-15-023")
def test_a_failed_record_delete_leaves_the_case_unseeded(
    dl: SqliteDataLayer,
    make_payload: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The seed and the delete commit together (ADR-0146): a failed delete
    leaves no replica, so a redelivered Create seeds it and deletes then."""
    dl.save(_link())
    record_genesis_reject(dl, _CASE_ID, datetime(2026, 1, 1, tzinfo=UTC))

    def _fail(*_args: object) -> None:
        raise RuntimeError("store fault")

    monkeypatch.setattr(_replica_bootstrap, "forget_genesis_rejects", _fail)
    try:
        _run(dl, make_payload, _CREATOR, _case())
    except RuntimeError:
        pass

    assert dl.read(_CASE_ID) is None
    assert last_genesis_reject_at(dl, _CASE_ID) is not None


@pytest.mark.spec("CBT-01-005")
def test_a_sender_id_differing_by_a_trailing_slash_is_the_anchored_creator(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """The guard and the route compare actor ids the same way, so the one
    actor written two ways takes the trusted route (#4522)."""
    dl.save(_link())

    _, result, route, _ = _run(dl, make_payload, f"{_CREATOR}/", _case())

    assert result.status == Status.SUCCESS
    assert route.name == "trusted"
    assert isinstance(dl.read(_CASE_ID), VulnerabilityCase)


def test_route_is_chosen_before_the_trusted_write_changes_the_answer(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """Binding the link makes a re-derived route read ``redelivery``."""
    dl.save(_link())

    _, _, route, _ = _run(dl, make_payload, _CREATOR, _case())

    assert route.name == "trusted"


def test_bound_link_selects_redelivery_and_writes_nothing(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    dl.save(
        VultronReportCaseLink(
            report_id=_REPORT_ID, case_id=_CASE_ID, case_creator_id=_CREATOR
        )
    )

    _, result, route, _ = _run(dl, make_payload, _CREATOR, _case())

    assert result.status == Status.SUCCESS
    assert route.name == "redelivery"
    assert route.replica_stored is False
    assert dl.read(_CASE_ID) is None


@pytest.mark.spec("CBT-01-011")
@pytest.mark.spec("CBT-01-017")
@pytest.mark.spec("HP-01-008")
def test_no_anchor_is_refused_though_the_snapshot_names_the_sender_manager(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """#4472: the sender's own roster is not an anchor, so nothing is stored.

    The composed sender guard refuses it before any route is chosen.
    """
    tree, result, route, _ = _run(dl, make_payload, _CREATOR, _case())

    assert result.status == Status.FAILURE
    assert node_failed(tree, SenderIsExpectedCaseCreatorNode)
    assert route.name is None
    assert route.replica_stored is False
    assert dl.read(_CASE_ID) is None


@pytest.mark.spec("CBT-01-011")
def test_a_link_bound_to_another_case_does_not_vouch_for_this_one(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """A creator anchored for one case is not trusted to bootstrap another."""
    dl.save(
        VultronReportCaseLink(
            report_id=_REPORT_ID,
            case_id="https://example.org/cases/another",
            case_creator_id=_CREATOR,
        )
    )

    tree, result, route, _ = _run(dl, make_payload, _CREATOR, _case())

    assert result.status == Status.FAILURE
    assert node_failed(tree, SenderIsExpectedCaseCreatorNode)
    assert route.name is None
    assert dl.read(_CASE_ID) is None


def test_refusal_carries_the_chosen_routes_reason(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """A trusted-route refusal is that route's, not a later arm's gate."""
    dl.save(_link())
    unheld = f"{_CASE_ID}/embargo_events/unheld"
    case = _case().model_copy(
        update={"embargo_register": register(active=unheld)}
    )
    # A participant carries a row for every register entry (ADR-0122).
    for participant in case.case_participants:
        assert isinstance(participant, as_CaseParticipant)
        participant.write_uninvited_rows([unheld])

    tree, result, route, _ = _run(dl, make_payload, _CREATOR, case)

    assert result.status == Status.FAILURE
    assert route.name == "trusted"
    assert "EMB-18-003" in BTBridge.get_failure_reason(tree)
    assert dl.read(_CASE_ID) is None


@pytest.mark.spec("CBT-01-011")
def test_unanchored_refusal_names_the_untrusted_sender(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    tree, result, route, _ = _run(dl, make_payload, _IMPOSTER, _case())

    assert result.status == Status.FAILURE
    assert route.name is None
    reason = BTBridge.get_failure_reason(tree)
    assert _IMPOSTER in reason
    assert "CBT-01-011" in reason
    assert dl.read(_CASE_ID) is None


def test_a_create_refused_at_a_door_records_nothing(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """A door refuses before intake, so no copy of the Create is held; the
    outcome stage leaves its receipt stub after the tree (CLP-10-018)."""
    _, result, _, activity = _run(dl, make_payload, _IMPOSTER, _case())

    assert result.status == Status.FAILURE
    assert dl.read(ReceivedActivityRecord.build_id(activity.id_)) is None


def test_bare_participant_refusal_leaves_the_link_unbound(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """CBT-01-007: a bare-URI participant is refused before anything is written."""
    link = _link()
    dl.save(link)
    case = as_VulnerabilityCase.model_construct(
        **CONSTRUCTED_CASE_OWNERSHIP,
        id_=_CASE_ID,
        name="bare",
        case_participants=["urn:x:bare-participant"],
        vulnerability_reports=[_REPORT_ID],
    )

    tree, result, route, _ = _run(dl, make_payload, _CREATOR, case)

    assert result.status == Status.FAILURE
    assert route.name == "trusted"
    assert "CBT-01-007" in BTBridge.get_failure_reason(tree)
    assert dl.read(_CASE_ID) is None
    unbound = dl.read(link.id_)
    assert isinstance(unbound, VultronReportCaseLink)
    assert unbound.case_id is None


# ---------------------------------------------------------------------------
# CBT-01-001: the report receiver introduces the CASE_MANAGER to
# the reporter with its own Create(VulnerabilityCase) (ADR-0132).
# ---------------------------------------------------------------------------

_OWNER = "https://example.org/actors/vendor"
_REPORTER = "https://example.org/actors/finder-reporter"
_FINDER = "https://example.org/actors/inert-finder"


def _participant(
    actor_id: str,
    role: CVDRole,
    consents: list[EmbargoConsent] | None = None,
    also: CVDRole | None = None,
) -> as_CaseParticipant:
    return make(
        as_CaseParticipant,
        case_roles=[role] if also is None else [role, also],
        id_=f"{_CASE_ID}/participants/{actor_id.rsplit('/', 1)[-1]}",
        attributed_to=actor_id,
        context=_CASE_ID,
        embargo_consents=consents or [],
    )


def _owned_case(
    manager: str = _CREATOR,
    *,
    embargo_id: str | None = None,
    extra: tuple[as_CaseParticipant, ...] = (),
) -> as_VulnerabilityCase:
    """A case the CASE_MANAGER *manager* made for the owner's report."""
    seats = (
        [_participant(_OWNER, CVDRole.CASE_OWNER, also=CVDRole.CASE_MANAGER)]
        if manager == _OWNER
        else [
            _participant(manager, CVDRole.CASE_MANAGER),
            _participant(_OWNER, CVDRole.CASE_OWNER),
        ]
    )
    participants: list[as_CaseParticipant] = [*seats, *extra]
    if embargo_id:
        # A participant carries a row for every register entry (ADR-0122).
        for p in participants:
            if not p.embargo_consents:
                p.write_uninvited_rows([embargo_id])
    case = make(
        as_VulnerabilityCase,
        id_=_CASE_ID,
        name="introduction test",
        attributed_to=_OWNER,
        case_participants=list[str | as_CaseParticipant](participants),
        vulnerability_reports=[_REPORT_ID],
        embargo_register=register(active=embargo_id) if embargo_id else [],
    )
    for p in participants:
        case.actor_participant_index[str(p.attributed_to)] = p.id_
    return case


def _owner_store() -> SqliteDataLayer:
    """The owner's store, holding the report the reporter sent it."""
    owner_dl = SqliteDataLayer("sqlite:///:memory:", actor_id=_OWNER)
    owner_dl.create(
        make(VulnerabilityReport, id_=_REPORT_ID, attributed_to=_REPORTER)
    )
    return owner_dl


def _run_at_owner(
    case: as_VulnerabilityCase,
    sender: str = _CREATOR,
    owner_dl: SqliteDataLayer | None = None,
    *,
    pending_link: bool = True,
    inbox_replay: RecordingInboxReplay | None = None,
) -> tuple[SqliteDataLayer, Status]:
    """Run the bootstrap tree at the owner, which expects *sender*'s Create.

    With *pending_link* the owner's link is reset to pending first, so the
    tree takes the trusted route; without it a link the first run bound
    stays bound, so the tree takes the redelivery route.
    """
    owner_dl, result = _run_at_owner_result(
        case,
        sender,
        owner_dl,
        pending_link=pending_link,
        inbox_replay=inbox_replay,
    )
    return owner_dl, result.status


def _run_at_owner_result(
    case: as_VulnerabilityCase,
    sender: str = _CREATOR,
    owner_dl: SqliteDataLayer | None = None,
    *,
    pending_link: bool = True,
    inbox_replay: RecordingInboxReplay | None = None,
    executing_actor: str = _OWNER,
) -> tuple[SqliteDataLayer, BTExecutionResult]:
    """:func:`_run_at_owner`, returning the whole bridge result.

    *executing_actor* is the owner's configured id, which may spell the
    owner differently from the case's canonical ``attributed_to``.
    """
    from vultron.adapters.driven.trigger_activity_adapter import (
        TriggerActivityAdapter,
    )

    if owner_dl is None:
        owner_dl = _owner_store()
    if pending_link:
        owner_dl.save(_link(creator=sender))
    activity = create_case_activity(
        case, actor=sender, to=[_OWNER], at=authored_at()
    )
    event = cast(CreateCaseReceivedEvent, received_event(activity))
    tree = create_create_case_received_tree(
        event.case,
        _CASE_ID,
        sender,
        sender_rule=CreateCaseReceivedUseCase.sender_entitlement,
    )
    result = run_tree(
        BTBridge(
            datalayer=owner_dl,
            trigger_activity=TriggerActivityAdapter(owner_dl),
        ),
        tree=tree,
        actor_id=executing_actor,
        activity=event,
        inbox_replay=inbox_replay,
    )
    return owner_dl, result


def _introductions(owner_dl: SqliteDataLayer) -> list[as_Create]:
    return [
        create
        for create in owner_dl.list_objects("Create")
        if isinstance(create, as_Create) and _as_id(create.actor) == _OWNER
    ]


@pytest.mark.spec("CBT-01-001")
@pytest.mark.spec("CBT-01-002")
@pytest.mark.spec("CBT-01-007")
@pytest.mark.spec("AKM-02-004")
@pytest.mark.spec("CBT-01-019")
def test_report_receiver_introduces_the_case_manager_to_the_reporter() -> None:
    """The owner sends the reporter the whole case, naming the CASE_MANAGER."""
    owner_dl, status = _run_at_owner(
        _owned_case(extra=(_participant(_REPORTER, CVDRole.REPORTER),))
    )

    assert status == Status.SUCCESS
    [intro] = _introductions(owner_dl)
    assert intro.to == [_REPORTER]
    assert intro.id_ in owner_dl.outbox_list()
    from vultron.adapters.outbox_sealed_body import read_sealed_body_dict

    sealed = read_sealed_body_dict(owner_dl, intro.id_)
    assert sealed is not None
    case = sealed["object"]
    participants = case["caseParticipants"]
    assert all(isinstance(p, dict) for p in participants)
    managers = [
        p["attributedTo"]
        for p in participants
        if CVDRole.CASE_MANAGER.value in p["caseRoles"]
    ]
    assert managers == [_CREATOR]
    # The held report is inlined too, a prototype choice (AKM-02-004): the
    # protocol lets this Create name the report the reporter offered by id.
    reports = case["vulnerabilityReports"]
    assert [r["id"] for r in reports] == [_REPORT_ID]


@pytest.mark.spec("CBT-01-001")
@pytest.mark.spec("OX-08-005")
@pytest.mark.spec("OX-08-007")
def test_each_reporter_gets_its_own_introduction() -> None:
    """Two reporters get two Creates, each addressed to one alone (ADR-0232).

    A rerun of the trusted bootstrap queues the same two again, once each.
    """
    second = "https://example.org/actors/second-reporter"
    case = _owned_case(
        extra=(
            _participant(_REPORTER, CVDRole.REPORTER),
            _participant(second, CVDRole.REPORTER),
        )
    )
    owner_dl, status = _run_at_owner(case)

    assert status == Status.SUCCESS
    intros = _introductions(owner_dl)
    assert sorted(tuple(i.to or []) for i in intros) == sorted(
        [(_REPORTER,), (second,)]
    )
    assert sorted(owner_dl.outbox_list()) == sorted(i.id_ for i in intros)

    _, status = _run_at_owner(case, owner_dl=owner_dl)

    assert status == Status.SUCCESS
    assert sorted(i.id_ for i in _introductions(owner_dl)) == sorted(
        i.id_ for i in intros
    )
    assert len(owner_dl.outbox_list()) == 2


@pytest.mark.spec("CBT-01-001")
@pytest.mark.spec("OX-08-007")
def test_a_redelivery_introduces_a_reporter_seated_since() -> None:
    """A reporter seated after the first introduction is introduced by the
    next redelivery of the case's ``Create``, and the first reporter's
    introduction is queued again under its own id, not made twice."""
    second = "https://example.org/actors/late-reporter"
    owner_dl, status = _run_at_owner(
        _owned_case(extra=(_participant(_REPORTER, CVDRole.REPORTER),))
    )
    assert status == Status.SUCCESS
    [first] = _introductions(owner_dl)

    later = _owned_case(
        extra=(
            _participant(_REPORTER, CVDRole.REPORTER),
            _participant(second, CVDRole.REPORTER),
        )
    )
    owner_dl.save(later)
    _, status = _run_at_owner(later, owner_dl=owner_dl, pending_link=False)

    assert status == Status.SUCCESS
    intros = {tuple(i.to or []): i.id_ for i in _introductions(owner_dl)}
    assert intros == {
        (_REPORTER,): first.id_,
        (second,): intros[(second,)],
    }
    assert intros[(second,)] != first.id_
    assert sorted(owner_dl.outbox_list()) == sorted(intros.values())


@pytest.mark.spec("CBT-01-001")
@pytest.mark.spec("CLP-10-021")
def test_an_owner_configured_with_a_trailing_slash_still_introduces() -> None:
    """The owner test compares the case's canonical owner with the executing
    actor's configured id, whose type does not exclude a trailing slash, so
    it compares them as one actor (#5901)."""
    owner_dl, result = _run_at_owner_result(
        _owned_case(extra=(_participant(_REPORTER, CVDRole.REPORTER),)),
        executing_actor=f"{_OWNER}/",
    )

    assert result.status == Status.SUCCESS, result.feedback_message
    [intro] = [
        create
        for create in owner_dl.list_objects("Create")
        if isinstance(create, as_Create)
        and _as_id(create.actor) == f"{_OWNER}/"
    ]
    assert intro.to == [_REPORTER]


@pytest.mark.spec("CM-10-004")
@pytest.mark.spec("CBT-01-001")
def test_bootstrap_addressees_withhold_an_inert_finder() -> None:
    """Under an active embargo only a signatory reporter is introduced.

    The introduction is case content, so its REPORTER/FINDER addressees come
    from the shared active selection (CM-10-007): a FINDER with no AGREED row
    for the embargo is left out.
    """
    from test.support.future_dates import days_from_now
    from vultron.core.models.embargo_event import EmbargoEvent
    from vultron.core.states.participant_embargo_consent import (
        EmbargoConsentState,
    )

    embargo = make(
        EmbargoEvent,
        id_=f"{_CASE_ID}/embargo",
        context=_CASE_ID,
        end_time=days_from_now(45),
    )
    agreed = [
        EmbargoConsent(
            embargo_id=embargo.id_,
            state=EmbargoConsentState.AGREED,
        )
    ]
    uninvited = [
        EmbargoConsent(
            embargo_id=embargo.id_,
            state=EmbargoConsentState.UNINVITED,
        )
    ]
    case = _owned_case(
        embargo_id=embargo.id_,
        extra=(
            _participant(_REPORTER, CVDRole.REPORTER, agreed),
            _participant(_FINDER, CVDRole.REPORTER, uninvited),
        ),
    )
    case = case.model_copy(
        update={"embargo_register": register(active=embargo)}
    )

    owner_dl, status = _run_at_owner(case)

    assert status == Status.SUCCESS
    [intro] = _introductions(owner_dl)
    assert intro.to == [_REPORTER]


@pytest.mark.spec("CBT-02-001")
def test_receiver_that_is_the_case_manager_sends_no_second_create() -> None:
    """A receiver holding CASE_MANAGER is not introducing anyone (AC-4)."""
    owner_dl, status = _run_at_owner(
        _owned_case(
            manager=_OWNER,
            extra=(_participant(_REPORTER, CVDRole.REPORTER),),
        ),
        sender=_OWNER,
    )

    assert status == Status.SUCCESS
    assert _introductions(owner_dl) == []
    assert owner_dl.outbox_list() == []


def test_reporter_receiving_the_introduction_relays_nothing(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """The reporter is not the case owner, so it introduces no one."""
    from vultron.adapters.driven.trigger_activity_adapter import (
        TriggerActivityAdapter,
    )

    dl.save(_link(creator=_OWNER))
    case = _owned_case(extra=(_participant(_RECEIVER, CVDRole.REPORTER),))
    activity = create_case_activity(
        case, actor=_OWNER, to=[_RECEIVER], at=authored_at()
    )
    event = make_payload(activity, at=dl)
    tree = create_create_case_received_tree(
        event.case,
        _CASE_ID,
        _OWNER,
        sender_rule=CreateCaseReceivedUseCase.sender_entitlement,
    )
    result = run_tree(
        BTBridge(datalayer=dl, trigger_activity=TriggerActivityAdapter(dl)),
        tree=tree,
        actor_id=_RECEIVER,
        activity=event,
    )

    assert result.status == Status.SUCCESS
    assert dl.list_objects("Create") == []
    assert dl.outbox_list() == []
    bound = dl.read(_link().id_)
    assert isinstance(bound, VultronReportCaseLink)
    assert bound.case_id == _CASE_ID
    assert bound.case_creator_id == _OWNER
    assert bound.case_manager_id == _CREATOR


def test_owner_without_an_active_reporter_sends_nothing() -> None:
    """No reporter on the roster: nothing to introduce, nothing queued."""
    owner_dl, status = _run_at_owner(_owned_case())

    assert status == Status.SUCCESS
    assert _introductions(owner_dl) == []


def test_owner_introduces_the_reporter_once() -> None:
    """A second trusted bootstrap of the same case sends no second Create."""
    case = _owned_case(extra=(_participant(_REPORTER, CVDRole.REPORTER),))
    owner_dl, status = _run_at_owner(case)
    assert status == Status.SUCCESS
    [first] = _introductions(owner_dl)

    # The link is pending again, so the bootstrap takes the trusted route.
    _, status = _run_at_owner(case, owner_dl=owner_dl)

    assert status == Status.SUCCESS
    assert [i.id_ for i in _introductions(owner_dl)] == [first.id_]
    assert owner_dl.outbox_list() == [first.id_]


@pytest.mark.spec("CBT-01-001")
@pytest.mark.spec("BTND-09-004")
def test_an_outbox_fault_queuing_the_introduction_raises_and_keeps_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A store fault queuing the introduction is the owner's own fault.

    It leaves the tree, so the bridge reports an internal error, never a
    refusal of the CASE_MANAGER's Create, and the act keeps nothing.  The
    redelivery runs the act again: the reporter still gets exactly one
    introduction (BTND-09-004, ADR-0151).
    """
    case = _owned_case(extra=(_participant(_REPORTER, CVDRole.REPORTER),))
    owner_dl = _owner_store()
    queue = owner_dl.outbox_append

    break_outbox(monkeypatch, owner_dl)
    _, result = _run_at_owner_result(case, owner_dl=owner_dl)
    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert OUTBOX_DOWN in (result.feedback_message or "")
    assert _introductions(owner_dl) == []
    assert owner_dl.outbox_list() == []

    monkeypatch.setattr(owner_dl, "outbox_append", queue)
    _, status = _run_at_owner(case, owner_dl=owner_dl)

    assert status == Status.SUCCESS
    [introduction] = _introductions(owner_dl)
    assert owner_dl.outbox_list() == [introduction.id_]


@pytest.mark.spec("CBT-01-005")
@pytest.mark.spec("CBT-05-002")
def test_bootstrap_not_naming_the_submitted_report_is_refused(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """The right sender is not enough: the case must name the report."""
    link = _link()
    dl.save(link)
    case = _case().model_copy(
        update={"vulnerability_reports": ["https://example.org/reports/other"]}
    )

    tree, result, route, _ = _run(dl, make_payload, _CREATOR, case)

    assert result.status == Status.FAILURE
    assert route.name == "trusted"
    assert "CBT-01-005" in BTBridge.get_failure_reason(tree)
    assert dl.read(_CASE_ID) is None
    unbound = dl.read(link.id_)
    assert isinstance(unbound, VultronReportCaseLink)
    assert unbound.case_id is None


@pytest.mark.spec("CBT-01-005")
@pytest.mark.spec("CBT-01-006")
def test_the_link_for_the_named_report_is_bound(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """Two reports sent to one actor: the case binds its own report's link."""
    other = VultronReportCaseLink(
        report_id="https://example.org/reports/first",
        case_id=None,
        case_creator_id=_CREATOR,
    )
    dl.save(other)
    dl.save(_link())

    _, result, route, _ = _run(dl, make_payload, _CREATOR, _case())

    assert result.status == Status.SUCCESS
    assert route.link is not None
    assert route.link.report_id == _REPORT_ID
    still_pending = dl.read(other.id_)
    assert isinstance(still_pending, VultronReportCaseLink)
    assert still_pending.case_id is None


@pytest.mark.spec("CBT-02-001")
@pytest.mark.spec("CM-02-010")
def test_reporter_trusts_a_receiver_that_is_its_own_case_manager(
    dl: SqliteDataLayer, make_payload: Callable[..., Any]
) -> None:
    """Owner and CASE_MANAGER are one actor: its Create is the only one.

    The reporter accepts it on the trusted route, records the receiver as
    the CASE_MANAGER too, and sends nothing on (AC-4 of #4511).
    """
    from vultron.adapters.driven.trigger_activity_adapter import (
        TriggerActivityAdapter,
    )

    dl.save(_link(creator=_OWNER))
    case = _owned_case(
        manager=_OWNER, extra=(_participant(_RECEIVER, CVDRole.REPORTER),)
    )
    activity = create_case_activity(
        case, actor=_OWNER, to=[_RECEIVER], at=authored_at()
    )
    event = make_payload(activity, at=dl)
    tree = create_create_case_received_tree(
        event.case,
        _CASE_ID,
        _OWNER,
        sender_rule=CreateCaseReceivedUseCase.sender_entitlement,
    )
    result = run_tree(
        BTBridge(datalayer=dl, trigger_activity=TriggerActivityAdapter(dl)),
        tree=tree,
        actor_id=_RECEIVER,
        activity=event,
    )

    assert result.status == Status.SUCCESS
    bound = dl.read(_link().id_)
    assert isinstance(bound, VultronReportCaseLink)
    assert bound.case_creator_id == _OWNER
    assert bound.case_manager_id == _OWNER
    assert dl.outbox_list() == []


def _hold_pre_genesis_entries(
    owner_dl: SqliteDataLayer, case: as_VulnerabilityCase, count: int
) -> list[str]:
    """Hold *count* of the CASE_MANAGER's entries at the owner, pre-genesis.

    They are the fan-out that reached the owner before the case's Create
    (SYNC-15-004); returns the held Adds' ids in chain order.
    """
    prev = case.genesis_hash
    announce_ids: list[str] = []
    for index in range(count):
        entry = _to_persistable_entry(
            HashChainLedgerRecord(
                case_id=_CASE_ID,
                log_index=index,
                object_id=f"https://example.org/activities/held-{index}",
                semantic_type="test_event",
                payload_snapshot={
                    "id": f"https://example.org/activities/held-{index}",
                    "index": index,
                },
                prev_log_hash=prev,
                received_at=ACT_AT,
            )
        )
        event = ledger_announce_event(entry, actor=_CREATOR, to=_OWNER)
        hold_received(owner_dl, event)
        announce_ids.append(event.activity_id)
        prev = entry.entry_hash
    return announce_ids


@pytest.mark.spec("SYNC-15-005")
@pytest.mark.spec("SYNC-14-009")
@pytest.mark.spec("CBT-01-001")
def test_report_receiver_drains_the_held_entries_and_introduces() -> None:
    """The trusted seed at the report receiver drains, then introduces.

    The CASE_MANAGER's fan-out may reach the owner before its Create.  The
    seed anchors the genesis hash, so the tree replays the held genesis
    entry's Add as a delivery of its own, then queues the
    introduction (#5521).
    """
    case = _owned_case(extra=(_participant(_REPORTER, CVDRole.REPORTER),))
    owner_dl = _owner_store()
    held = _hold_pre_genesis_entries(owner_dl, case, 2)
    replay = RecordingInboxReplay()

    _, status = _run_at_owner(case, owner_dl=owner_dl, inbox_replay=replay)

    assert status == Status.SUCCESS
    assert len(_introductions(owner_dl)) == 1
    # Only the genesis entry's Add: its own delivery replays the next.
    assert replay.replayed == [held[0]]
    assert held_depth(owner_dl, _CASE_ID) == 1


@pytest.mark.spec("SYNC-14-009")
def test_held_entries_without_a_replay_port_are_a_wiring_fault() -> None:
    """A missing port fails the tree, never applies inline; the seed stays."""
    case = _owned_case(extra=(_participant(_REPORTER, CVDRole.REPORTER),))
    owner_dl = _owner_store()
    _hold_pre_genesis_entries(owner_dl, case, 1)

    _, result = _run_at_owner_result(case, owner_dl=owner_dl)

    assert result.status == Status.FAILURE
    assert result.internal_error is True
    assert "inbox_replay" in (result.feedback_message or "")
    assert isinstance(owner_dl.read(_CASE_ID), VulnerabilityCase)
    assert held_depth(owner_dl, _CASE_ID) == 1


@pytest.mark.spec("SYNC-15-005")
@pytest.mark.spec("CBT-01-006")
def test_redelivery_drains_entries_the_first_delivery_left_held() -> None:
    """A redelivered Create drains what a failed first drain left held.

    The first delivery seeds the case and binds the link, then fails its
    drain (no replay port).  The redelivery takes the redelivery route; it
    still owes the drain, or the held entries wait for the CASE_MANAGER's
    rate-limited replay (#5521).
    """
    case = _owned_case(extra=(_participant(_REPORTER, CVDRole.REPORTER),))
    owner_dl = _owner_store()
    held = _hold_pre_genesis_entries(owner_dl, case, 1)
    _, status = _run_at_owner(case, owner_dl=owner_dl)
    assert status == Status.FAILURE
    assert isinstance(owner_dl.read(_CASE_ID), VulnerabilityCase)
    assert held_depth(owner_dl, _CASE_ID) == 1
    replay = RecordingInboxReplay()

    _, status = _run_at_owner(
        case, owner_dl=owner_dl, pending_link=False, inbox_replay=replay
    )

    assert status == Status.SUCCESS
    assert replay.replayed == held
    assert held_depth(owner_dl, _CASE_ID) == 0


@pytest.mark.spec("SYNC-15-005")
def test_a_failed_introduction_still_drains_the_held_entries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The drain does not wait on the introduction to the reporter.

    With the outbox down the introduction cannot be queued and the tree
    fails, but the held genesis entry was already replayed (#5521).
    """
    case = _owned_case(extra=(_participant(_REPORTER, CVDRole.REPORTER),))
    owner_dl = _owner_store()
    held = _hold_pre_genesis_entries(owner_dl, case, 1)
    replay = RecordingInboxReplay()

    def _outbox_down(activity_id: str) -> bool:
        raise RuntimeError("outbox unavailable")

    monkeypatch.setattr(owner_dl, "outbox_append", _outbox_down)
    _, status = _run_at_owner(case, owner_dl=owner_dl, inbox_replay=replay)

    assert status == Status.FAILURE
    assert owner_dl.outbox_list() == []
    assert replay.replayed == held
