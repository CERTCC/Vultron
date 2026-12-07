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

"""Initial embargo eligibility and duration at case creation (EP-04, ADR-0096).

Drives ``InitializeDefaultEmbargoNode`` end to end, so each assertion is about
the embargo the case is actually created with, not a blackboard value.
"""

import functools
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest
from py_trees.common import Status

from test.conftest import seed_case_owner_participant
from test.core.behaviors.bt_harness import BTTestScenario
from test.support.act_clock import ACT_AT
from test.support.embargo_register import activate, propose, terminate
from test.support.future_dates import from_now
from test.support.objects import make
from vultron.config.actor import ActorConfig
from vultron.core.behaviors.bridge.result import BTExecutionResult
from vultron.core.behaviors.case.embargo_tree import (
    InitializeDefaultEmbargoNode,
)
from vultron.core.behaviors.case.nodes import embargo as embargo_nodes_module
from vultron.core.behaviors.case.nodes.embargo import (
    CreateEmbargoEventNode,
    creation_time_embargo_id,
)
from vultron.core.behaviors.case.nodes.embargo_resolution import (
    CaseEmbargoAlreadyInitializedNode,
    CaseNotEmbargoEligibleNode,
)
from vultron.core.behaviors.case.nodes.embargo_revision import (
    ResolveCreationTimeRevisionNode,
)
from vultron.core.behaviors.embargo.nodes import em_state as em_state_module
from vultron.core.models._helpers import _as_id
from vultron.core.models.actor import VultronOrganization, VultronService
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.core.models.embargo_register import RegisterChange
from vultron.core.models.embargo_termination import EmbargoTermination
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.report import VulnerabilityReport
from vultron.core.ports.datalayer import StorableRecord
from vultron.core.services.embargo_lifecycle import EmbargoLifecycle
from vultron.core.states.cs import CS_pxa
from vultron.core.states.em import EM
from vultron.core.states.embargo_register import (
    RegisterTrigger,
)
from vultron.core.states.participant_embargo_consent import (
    EmbargoConsentState,
)
from vultron.errors import (
    VultronError,
    VultronInvalidStateTransitionError,
    VultronMissingActInstantError,
    VultronValidationError,
    VultronWiringError,
)

ACTOR_ID = "https://example.org/actors/vendor"
CASE_ID = "https://example.org/cases/case-resolution"
REPORT_ID = "https://example.org/reports/report-resolution"
REPORTER_ID = "https://example.org/actors/reporter"

# Distinct from every default in play, so a pinned duration names its source.
SENDER_PROPOSAL = timedelta(days=20)
ACTOR_DEFAULT = timedelta(days=30)
PROTOCOL_DEFAULT = timedelta(hours=96)


@pytest.fixture
def case_obj(bt_scenario: BTTestScenario) -> VulnerabilityCase:
    bt_scenario.dl.create(make(VultronService, id_=ACTOR_ID, name="Vendor Co"))
    case = make(
        VulnerabilityCase, id_=CASE_ID, name="Case", attributed_to=ACTOR_ID
    )
    seed_case_owner_participant(bt_scenario.dl, case)
    bt_scenario.dl.create(case)
    # The sender's terms are the reporter's (EP-04-004, #4152).
    bt_scenario.dl.create(
        make(
            VulnerabilityReport,
            id_=REPORT_ID,
            name="Report",
            content="Report",
            attributed_to=REPORTER_ID,
        )
    )
    return case


def _profile(
    duration: timedelta | None = None, actor_id: str = ACTOR_ID
) -> VultronOrganization:
    """An inline actor profile, with a published policy of *duration*.

    The tree reads the CASE_OWNER's actor default only from the profile the
    ``Create(CaseProposal)`` carried inline, handed to it as ``owner_profile``
    (CP-01-010).
    """
    if duration is None:
        return make(VultronOrganization, id_=actor_id)
    return make(
        VultronOrganization,
        id_=actor_id,
        embargo_policy=make(
            EmbargoPolicy,
            attributed_to=actor_id,
            preferred_duration=duration,
        ),
    )


def _store_policy_record(
    bt_scenario: BTTestScenario, duration: timedelta, actor_id: str
) -> None:
    """A free-standing ``EmbargoPolicy`` record in the store — never read."""
    bt_scenario.dl.create(
        make(
            EmbargoPolicy,
            attributed_to=actor_id,
            preferred_duration=duration,
        )
    )


def _set_pxa(bt_scenario: BTTestScenario) -> None:
    case = cast(Any, bt_scenario.dl.read(CASE_ID))
    case.append_case_status(ACT_AT, pxa=CS_pxa.Pxa)
    bt_scenario.dl.save(case)


def _accepted_ids(participant: CaseParticipant) -> list[str]:
    """Ids of the embargoes *participant* holds an AGREED row for."""
    return [
        row.embargo_id
        for row in participant.embargo_consents
        if row.state == EmbargoConsentState.AGREED
    ]


def _run(
    bt_scenario: BTTestScenario, **kwargs: Any
) -> tuple[Status, datetime, datetime]:
    """Run ``InitializeDefaultEmbargoNode`` (:func:`_execute`); its status."""
    result, before, after = _execute(bt_scenario, **kwargs)
    return result.status, before, after


def _execute(
    bt_scenario: BTTestScenario,
    *,
    sender_proposal: timedelta | None = None,
    owner_policy: timedelta | None = None,
    actor_config: ActorConfig | None = None,
    with_sender_event: bool = True,
    report_id: str | None = REPORT_ID,
    **context: Any,
) -> tuple[BTExecutionResult, datetime, datetime]:
    """Run ``InitializeDefaultEmbargoNode`` on the fixture case.

    A *sender_proposal* is handed over the way the received use case hands it
    (``_sender_embargo_proposal.py``): the duration together with the
    Reporter's own ``EmbargoEvent`` about the report, so the sender branch of
    ``CreateEmbargoEventNode`` is the one exercised.  An explicit
    ``sender_proposed_embargo`` in *context* replaces that event, and
    ``with_sender_event=False`` withholds it, for tests about the
    inconsistent blackboard.
    """
    extra: dict[str, Any] = dict(context)
    extra.setdefault("owner_profile", _profile(owner_policy))
    before = datetime.now(tz=UTC)
    if sender_proposal is not None:
        extra["sender_proposed_embargo_duration"] = sender_proposal
        if with_sender_event:
            extra.setdefault(
                "sender_proposed_embargo",
                make(
                    EmbargoEvent,
                    context=REPORT_ID,
                    end_time=from_now(sender_proposal),
                ),
            )
    node = InitializeDefaultEmbargoNode(
        actor_config=actor_config
        or ActorConfig(protocol_default_embargo_duration=PROTOCOL_DEFAULT),
        report_id=report_id,
    )
    result = bt_scenario.run(node, actor_id=ACTOR_ID, case_id=CASE_ID, **extra)
    return result, before, datetime.now(tz=UTC)


def _assert_refused(result: BTExecutionResult) -> None:
    """The run failed as a refusal, not as an internal error.

    A colliding embargo id is the sender's (EP-04-004): the message is
    refused once, not held for a retry that meets the same collision.
    """
    assert result.status == Status.FAILURE
    assert result.internal_error is False, result.feedback_message


def _active_embargo(bt_scenario: BTTestScenario) -> EmbargoEvent | None:
    case = cast(Any, bt_scenario.dl.read(CASE_ID))
    embargo_id = _as_id(case.active_embargo)
    if embargo_id is None:
        return None
    embargo = bt_scenario.dl.read(embargo_id)
    assert isinstance(embargo, EmbargoEvent)
    return embargo


def _assert_duration(
    embargo: EmbargoEvent | None,
    expected: timedelta,
    before: datetime,
    after: datetime,
) -> None:
    assert embargo is not None
    assert embargo.end_time is not None
    assert before + expected <= embargo.end_time <= after + expected


def _em_state(bt_scenario: BTTestScenario) -> EM:
    case = bt_scenario.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    return case.current_status.em.state


# (sender proposal, actor default, P/X/A set) → expected duration, or None
# for "no embargo, case stays EM.NONE".
_RESOLUTION_TABLE = [
    pytest.param(False, False, False, PROTOCOL_DEFAULT, id="none-none-clear"),
    pytest.param(False, True, False, ACTOR_DEFAULT, id="none-actor-clear"),
    pytest.param(True, False, False, SENDER_PROPOSAL, id="sender-none-clear"),
    pytest.param(True, True, False, SENDER_PROPOSAL, id="sender-actor-clear"),
    pytest.param(False, False, True, None, id="none-none-pxa"),
    pytest.param(False, True, True, None, id="none-actor-pxa"),
    pytest.param(True, False, True, None, id="sender-none-pxa"),
    pytest.param(True, True, True, None, id="sender-actor-pxa"),
]


@pytest.mark.spec("EP-04-005")
@pytest.mark.spec("EP-04-006")
@pytest.mark.spec("EP-04-010")
def test_only_the_case_owners_policy_is_the_actor_default(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """A shorter policy published by another actor is not a candidate."""
    other = "https://example.org/actors/other"
    bt_scenario.dl.create(_profile(timedelta(days=5), other))
    _store_policy_record(bt_scenario, timedelta(days=5), other)

    _, before, after = _run(bt_scenario, owner_policy=ACTOR_DEFAULT)

    _assert_duration(
        _active_embargo(bt_scenario), ACTOR_DEFAULT, before, after
    )


@pytest.mark.spec("EP-04-005")
@pytest.mark.spec("CP-01-010")
def test_the_owners_profile_spelled_with_a_trailing_slash_is_read(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """The profile id is the sender's spelling and the owner is stored
    canonical, so a trailing slash still names the case owner (#4772)."""
    _, before, after = _run(
        bt_scenario,
        owner_profile=_profile(ACTOR_DEFAULT, ACTOR_ID + "/"),
    )

    _assert_duration(
        _active_embargo(bt_scenario), ACTOR_DEFAULT, before, after
    )


@pytest.mark.spec("EP-04-010")
@pytest.mark.spec("CP-01-010")
def test_a_policy_record_in_the_store_is_not_the_actor_default(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """The store-wide scan is retired (#4027): a shorter ``EmbargoPolicy``
    naming the owner, but not on the inline profile, is never a candidate."""
    _store_policy_record(bt_scenario, timedelta(days=5), ACTOR_ID)

    _, before, after = _run(bt_scenario)

    _assert_duration(
        _active_embargo(bt_scenario), PROTOCOL_DEFAULT, before, after
    )


@pytest.mark.spec("EP-04-008")
@pytest.mark.spec("VP-07-014")
@pytest.mark.parametrize(
    ("has_sender", "has_actor_default", "pxa_set", "expected"),
    _RESOLUTION_TABLE,
)
def test_initial_embargo_resolution_table(
    bt_scenario: BTTestScenario,
    case_obj: VulnerabilityCase,
    has_sender: bool,
    has_actor_default: bool,
    pxa_set: bool,
    expected: timedelta | None,
) -> None:
    if pxa_set:
        _set_pxa(bt_scenario)

    status, before, after = _run(
        bt_scenario,
        sender_proposal=SENDER_PROPOSAL if has_sender else None,
        owner_policy=ACTOR_DEFAULT if has_actor_default else None,
    )

    assert status == Status.SUCCESS
    if expected is None:
        assert _active_embargo(bt_scenario) is None
        assert _em_state(bt_scenario) == EM.NONE
    else:
        _assert_duration(_active_embargo(bt_scenario), expected, before, after)
        # Both parties proposed: the shorter is active and the longer is a
        # pending revision, so the EM state observed is REVISE (EP-04-016).
        contested = has_sender and has_actor_default
        assert _em_state(bt_scenario) == (
            EM.REVISE if contested else EM.ACTIVE
        )


@pytest.mark.spec("EP-04-005")
@pytest.mark.spec("EP-04-019")
def test_no_policy_no_proposal_uses_configured_protocol_default(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    configured = timedelta(days=5)
    status, before, after = _run(
        bt_scenario,
        actor_config=ActorConfig(protocol_default_embargo_duration=configured),
    )

    assert status == Status.SUCCESS
    _assert_duration(_active_embargo(bt_scenario), configured, before, after)


def test_unconfigured_protocol_default_is_72_hours(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    status, before, after = _run(bt_scenario, actor_config=ActorConfig())

    assert status == Status.SUCCESS
    _assert_duration(
        _active_embargo(bt_scenario), timedelta(hours=72), before, after
    )


@pytest.mark.spec("EP-04-006")
def test_protocol_default_does_not_compete_with_longer_actor_default(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """A 30-day actor default yields 30 days, not the shorter 96 h fallback."""
    _, before, after = _run(bt_scenario, owner_policy=timedelta(days=30))

    _assert_duration(
        _active_embargo(bt_scenario), timedelta(days=30), before, after
    )


@pytest.mark.spec("EP-04-007")
def test_protocol_default_is_not_a_minimum(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """A proposal shorter than the protocol default is honored as stated."""
    short = timedelta(hours=24)
    _, before, after = _run(bt_scenario, owner_policy=short)

    _assert_duration(_active_embargo(bt_scenario), short, before, after)


@pytest.mark.spec("CP-01-010")
@pytest.mark.parametrize(
    "profile",
    [None, "foreign", "not-an-actor"],
    ids=["absent", "another-actors-profile", "not-an-actor"],
)
def test_no_inline_profile_for_the_owner_fails_and_creates_nothing(
    bt_scenario: BTTestScenario,
    case_obj: VulnerabilityCase,
    profile: str | None,
) -> None:
    """Without the CASE_OWNER's own inline profile there is no actor default
    to read, and the node fetches none: it fails before creating anything."""
    value = {
        None: None,
        "foreign": _profile(
            timedelta(days=5), "https://example.org/actors/other"
        ),
        "not-an-actor": "https://example.org/actors/vendor",
    }[profile]

    status, _, _ = _run(bt_scenario, owner_profile=value)

    assert status == Status.FAILURE
    assert _active_embargo(bt_scenario) is None
    assert list(bt_scenario.dl.list_objects("EmbargoEvent")) == []


@pytest.mark.spec("EP-04-008")
def test_pxa_set_creates_no_embargo_event(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """The refusal arm runs before creation, so no orphan EmbargoEvent exists."""
    _set_pxa(bt_scenario)

    status, _, _ = _run(bt_scenario)

    assert status == Status.SUCCESS
    assert list(bt_scenario.dl.list_objects("EmbargoEvent")) == []


@pytest.mark.spec("EP-04-008")
def test_pxa_refusal_is_logged(
    bt_scenario: BTTestScenario,
    case_obj: VulnerabilityCase,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _set_pxa(bt_scenario)

    with caplog.at_level(logging.INFO):
        _run(bt_scenario)

    assert any(
        "EP-04-008" in record.getMessage() and CASE_ID in record.getMessage()
        for record in caplog.records
    )


class TestCaseNotEmbargoEligibleNode:
    def test_eligible_case_is_failure(
        self, bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
    ) -> None:
        result = bt_scenario.run(
            CaseNotEmbargoEligibleNode(), actor_id=ACTOR_ID, case_id=CASE_ID
        )
        assert result.status == Status.FAILURE

    def test_pxa_set_is_success(
        self, bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
    ) -> None:
        _set_pxa(bt_scenario)
        result = bt_scenario.run(
            CaseNotEmbargoEligibleNode(), actor_id=ACTOR_ID, case_id=CASE_ID
        )
        assert result.status == Status.SUCCESS

    def test_missing_case_raises_rather_than_admitting(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """An unanswerable guard escapes; FAILURE would run the creation arm."""
        result = bt_scenario.run(
            CaseNotEmbargoEligibleNode(),
            actor_id=ACTOR_ID,
            case_id="https://example.org/cases/absent",
        )
        assert result.status == Status.FAILURE
        # The case this delivery creates or reuses is our own (#6922).
        assert "VultronOwnRecordMissingError" in result.feedback_message

    def test_missing_datalayer_raises_rather_than_admitting(self) -> None:
        """No store to read is an unanswerable guard, not "eligible"."""
        node = CaseNotEmbargoEligibleNode()
        assert node.datalayer is None
        with pytest.raises(VultronWiringError, match="DataLayer"):
            node.update()

    def test_missing_case_fails_the_whole_subtree(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """An unreadable case is not silently treated as "no embargo"."""
        result = bt_scenario.run(
            InitializeDefaultEmbargoNode(report_id=REPORT_ID),
            actor_id=ACTOR_ID,
            case_id="https://example.org/cases/absent",
        )
        assert result.status == Status.FAILURE
        assert list(bt_scenario.dl.list_objects("EmbargoEvent")) == []

    def test_store_error_creates_no_embargo_event(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A failed eligibility read fails the tree before creation runs."""

        def _broken(self: EmbargoLifecycle, **_: Any) -> None:
            raise RuntimeError("store unavailable")

        monkeypatch.setattr(
            EmbargoLifecycle, "assert_embargo_eligible", _broken
        )

        result = bt_scenario.run(
            InitializeDefaultEmbargoNode(report_id=REPORT_ID),
            actor_id=ACTOR_ID,
            case_id=CASE_ID,
        )

        assert result.status == Status.FAILURE
        assert list(bt_scenario.dl.list_objects("EmbargoEvent")) == []
        assert _active_embargo(bt_scenario) is None


@pytest.mark.spec("EP-04-003")
@pytest.mark.parametrize(
    "proposal", [timedelta(0), timedelta(days=-1)], ids=["zero", "negative"]
)
def test_non_positive_sender_proposal_creates_no_embargo(
    bt_scenario: BTTestScenario,
    case_obj: VulnerabilityCase,
    proposal: timedelta,
) -> None:
    """A proposal that would end the embargo on arrival is refused."""
    status, _, _ = _run(bt_scenario, sender_proposal=proposal)

    assert status == Status.FAILURE
    assert _active_embargo(bt_scenario) is None


@pytest.mark.spec("EP-04-003")
def test_a_tie_between_sender_and_actor_default_registers_no_revision(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """Equal terms leave nothing contested: ACTIVE, and no pending revision."""
    status, before, after = _run(
        bt_scenario, owner_policy=ACTOR_DEFAULT, sender_proposal=ACTOR_DEFAULT
    )

    assert status == Status.SUCCESS
    _assert_duration(
        _active_embargo(bt_scenario), ACTOR_DEFAULT, before, after
    )
    assert _em_state(bt_scenario) == EM.ACTIVE
    case = bt_scenario.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    assert case.proposed_embargo_ids == []


@pytest.mark.spec("EP-04-011")
@pytest.mark.parametrize(
    ("owner_policy", "sender_proposal"),
    [(ACTOR_DEFAULT, SENDER_PROPOSAL), (SENDER_PROPOSAL, ACTOR_DEFAULT)],
    ids=["owner-lost", "reporter-lost"],
)
def test_a_contest_registers_the_revision_without_indexing_it(
    bt_scenario: BTTestScenario,
    case_obj: VulnerabilityCase,
    owner_policy: timedelta,
    sender_proposal: timedelta,
) -> None:
    """Registration writes no ``pending_embargo_proposal_index`` entry: the
    relay indexes the Invite only after sending it, because the bootstrap
    ``Create`` snapshot would otherwise tell the invitee the Invite was
    already answered.
    """
    status, _, _ = _run(
        bt_scenario, owner_policy=owner_policy, sender_proposal=sender_proposal
    )

    assert status == Status.SUCCESS
    case = bt_scenario.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    (revision_id,) = case.proposed_embargo_ids
    assert revision_id not in case.pending_embargo_proposal_index


@pytest.mark.spec("CS-13-004")
@pytest.mark.spec("EP-04-010")
def test_the_default_embargo_ends_the_duration_after_the_act_instant(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """``CreateEmbargoEventNode`` measures the end from the act's instant.

    The instant is a year past the wall clock, so an end measured from a
    clock read would miss it by that year (ADR-0176).
    """
    at = from_now(timedelta(days=365))

    status, _, _ = _run(bt_scenario, at=at)

    assert status == Status.SUCCESS
    embargo = _active_embargo(bt_scenario)
    assert embargo is not None
    assert embargo.end_time == at + PROTOCOL_DEFAULT


@pytest.mark.spec("CS-13-004")
@pytest.mark.spec("EP-04-011")
def test_the_revision_ends_the_actor_default_after_the_act_instant(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """``ResolveCreationTimeRevisionNode`` measures the losing actor default
    from the act's instant, a year past the wall clock (ADR-0176)."""
    at = from_now(timedelta(days=365))

    status, _, _ = _run(
        bt_scenario,
        owner_policy=ACTOR_DEFAULT,
        sender_proposal=SENDER_PROPOSAL,
        at=at,
    )

    assert status == Status.SUCCESS
    case = bt_scenario.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    (revision_id,) = case.proposed_embargo_ids
    revision = bt_scenario.dl.read(revision_id)
    assert isinstance(revision, EmbargoEvent)
    assert revision.end_time == at + ACTOR_DEFAULT


@pytest.mark.spec("CS-13-002")
@pytest.mark.parametrize(
    ("node_type", "owner_policy", "sender_proposal"),
    [
        pytest.param(CreateEmbargoEventNode, None, None, id="default-embargo"),
        pytest.param(
            ResolveCreationTimeRevisionNode,
            ACTOR_DEFAULT,
            SENDER_PROPOSAL,
            id="creation-time-revision",
        ),
    ],
)
def test_a_missing_act_instant_creates_no_embargo(
    bt_scenario: BTTestScenario,
    case_obj: VulnerabilityCase,
    monkeypatch: pytest.MonkeyPatch,
    node_type: type,
    owner_policy: timedelta | None,
    sender_proposal: timedelta | None,
) -> None:
    """Each node takes the end's start from the act's instant, through the
    one guard, and never from the clock: when the guard finds none, the run
    fails and writes nothing (ADR-0176, ARCH-10-001).

    On the revision path the sender's own event carries over, so
    ``CreateEmbargoEventNode`` needs no instant and
    ``ResolveCreationTimeRevisionNode`` is the node that asks for it.
    """

    def _missing(_self: object) -> datetime:
        raise VultronMissingActInstantError("no act instant")

    monkeypatch.setattr(node_type, "_require_act_instant", _missing)

    status, _, _ = _run(
        bt_scenario, owner_policy=owner_policy, sender_proposal=sender_proposal
    )

    assert status == Status.FAILURE
    assert _em_state(bt_scenario) == EM.NONE
    case = bt_scenario.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    assert case.active_embargo is None
    assert case.proposed_embargo_ids == []


@pytest.mark.spec("EP-04-003")
def test_a_crash_inside_the_registration_leaves_the_case_uninitialized(
    bt_scenario: BTTestScenario,
    case_obj: VulnerabilityCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The registration commits with the activation, so a crash inside it
    leaves the case at ``EM.NONE`` with no revision, for a redelivery to
    finish (#4142)."""

    def _crash(self: EmbargoLifecycle, **_: Any) -> None:
        raise RuntimeError("crashed while registering")

    monkeypatch.setattr(EmbargoLifecycle, "propose_embargo", _crash)

    status, _, _ = _run(
        bt_scenario,
        owner_policy=ACTOR_DEFAULT,
        sender_proposal=SENDER_PROPOSAL,
    )

    assert status == Status.FAILURE
    assert _em_state(bt_scenario) == EM.NONE
    case = bt_scenario.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    assert case.proposed_embargo_ids == []


@pytest.mark.spec("EP-04-011")
def test_a_contest_with_no_report_raises_before_registering(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """No relay could ever be sent for it, so the revision is not written;
    the fault is the manager's own (ARCH-10-001)."""
    status, _, _ = _run(
        bt_scenario,
        owner_policy=ACTOR_DEFAULT,
        sender_proposal=SENDER_PROPOSAL,
        report_id=None,
    )

    assert status == Status.FAILURE
    case = bt_scenario.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    assert case.proposed_embargo_ids == []


def _sender_event(
    end_time: datetime, *, event_id: str, context: str = "urn:report:r-1"
) -> EmbargoEvent:
    return make(EmbargoEvent, id_=event_id, context=context, end_time=end_time)


@pytest.mark.spec("EP-04-004")
def test_a_sender_id_already_held_by_another_embargo_is_refused(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """The Reporter's event arrives under the Reporter's id (#3392).  When the
    store already holds that id for a different embargo, the case must not be
    bound to it: creation fails instead of activating foreign terms while
    shortest-wins compared the terms the sender stated."""
    foreign_id = "https://example.org/embargoes/reused"
    bt_scenario.dl.create(
        make(
            EmbargoEvent,
            id_=foreign_id,
            context="https://example.org/cases/some-other-case",
            end_time=datetime(2099, 1, 1, tzinfo=UTC),
        )
    )
    stated_end = datetime.now(tz=UTC) + timedelta(days=5)

    result, _, _ = _execute(
        bt_scenario,
        sender_proposal=timedelta(days=5),
        sender_proposed_embargo=_sender_event(stated_end, event_id=foreign_id),
    )

    _assert_refused(result)
    assert _active_embargo(bt_scenario) is None
    stored = bt_scenario.dl.read(foreign_id)
    assert isinstance(stored, EmbargoEvent)
    assert stored.context == "https://example.org/cases/some-other-case"


@pytest.mark.spec("EP-04-004")
def test_a_replay_of_the_same_sender_embargo_is_idempotent(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """A stored twin that *is* this embargo — same case, same end — is the
    replay the ``VultronAlreadyExistsError`` swallow always meant."""
    event_id = "https://example.org/embargoes/replayed"
    stated_end = datetime.now(tz=UTC).replace(microsecond=0) + timedelta(
        days=5
    )
    bt_scenario.dl.create(
        make(EmbargoEvent, id_=event_id, context=CASE_ID, end_time=stated_end)
    )

    status, _, _ = _run(
        bt_scenario,
        sender_proposal=timedelta(days=5),
        sender_proposed_embargo=_sender_event(stated_end, event_id=event_id),
    )

    assert status == Status.SUCCESS
    active = _active_embargo(bt_scenario)
    assert active is not None
    assert active.id_ == event_id


@pytest.mark.spec("EP-04-003")
def test_a_longer_sender_duration_without_its_event_fails_loudly(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """When the actor default won and the sender's duration is longer, the
    revision needs the sender's event; a blackboard carrying the duration but
    not the event is inconsistent and must not report SUCCESS with the
    revision silently skipped (BT-HELPER-01)."""
    status, _, _ = _run(
        bt_scenario,
        owner_policy=ACTOR_DEFAULT,
        sender_proposal=ACTOR_DEFAULT + timedelta(days=30),
        with_sender_event=False,
    )

    assert status == Status.FAILURE
    case = bt_scenario.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    assert case.proposed_embargo_ids == []


@pytest.mark.spec("EP-04-004")
def test_a_winning_sender_duration_without_its_event_mints_the_default_id(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """A sender duration that wins with no sender event on the blackboard
    falls to the minted branch, which names the event by the case-derived
    id so a rerun reuses it (#4117)."""
    status, before, after = _run(
        bt_scenario, sender_proposal=SENDER_PROPOSAL, with_sender_event=False
    )

    assert status == Status.SUCCESS
    active = _active_embargo(bt_scenario)
    assert active is not None
    assert active.id_ == creation_time_embargo_id(CASE_ID)
    _assert_duration(active, SENDER_PROPOSAL, before, after)


@pytest.mark.spec("EP-04-011")
def test_creation_time_revision_is_registered_but_not_yet_indexed(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """The shortest-wins loser is registered as an open revision (EP-04-011).

    The sender's shorter terms win and the owner's longer default is the
    pending revision.  Registration leaves it unindexed: the relay writes
    the ``pending_embargo_proposal_index`` entry that ``find_embargo_proposal_id``
    reads (EP-08-002) once the Invite is sent, asserted by the relay's own
    tests.
    """
    status, _, _ = _run(
        bt_scenario,
        owner_policy=ACTOR_DEFAULT,
        sender_proposal=SENDER_PROPOSAL,
    )

    assert status == Status.SUCCESS
    assert _em_state(bt_scenario) == EM.REVISE
    case = bt_scenario.dl.read(CASE_ID)
    assert isinstance(case, VulnerabilityCase)
    (loser_id,) = case.proposed_embargo_ids
    assert loser_id not in case.pending_embargo_proposal_index


@pytest.mark.spec("EP-04-012")
@pytest.mark.spec("EP-04-028")
def test_a_rerun_after_the_embargo_exited_initializes_nothing(
    bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
) -> None:
    """Creation-time initialization runs once per case (EP-04-012).

    First run: the protocol default becomes active.  The owner then ends the
    embargo, which clears ``active_embargo`` and leaves EM at ``EXITED``.  A
    second run — a redelivered ``Create(CaseProposal)`` reusing the case — must
    recognise that initialization already happened: SUCCESS, the EM state
    untouched, no embargo attached, and no new ``EmbargoEvent`` stored.
    """
    status, _, _ = _run(bt_scenario)
    assert status == Status.SUCCESS
    assert _em_state(bt_scenario) == EM.ACTIVE

    _case = cast(VulnerabilityCase, bt_scenario.dl.read(CASE_ID))
    terminate(_case, EmbargoTermination.other())
    bt_scenario.dl.save(_case)
    assert _em_state(bt_scenario) == EM.EXITED
    events_before = len(list(bt_scenario.dl.list_objects("EmbargoEvent")))

    status, _, _ = _run(bt_scenario)

    assert status == Status.SUCCESS
    assert _em_state(bt_scenario) == EM.EXITED
    assert _active_embargo(bt_scenario) is None
    events_after = len(list(bt_scenario.dl.list_objects("EmbargoEvent")))
    assert events_after == events_before


def _set_em(bt_scenario: BTTestScenario, em_state: EM) -> None:
    """Drive the stored case's embargo register to derive *em_state*."""
    case = cast(VulnerabilityCase, bt_scenario.dl.read(CASE_ID))
    terms = f"{CASE_ID}/embargo_events/terms"
    revision = f"{CASE_ID}/embargo_events/revision"
    if em_state == EM.PROPOSED:
        propose(case, terms)
    elif em_state in (EM.ACTIVE, EM.REVISE, EM.EXITED):
        activate(case, terms)
    if em_state == EM.REVISE:
        propose(case, revision)
    if em_state == EM.EXITED:
        terminate(case)
    assert case.em_state == em_state
    bt_scenario.dl.save(case)


def _case_events(bt_scenario: BTTestScenario) -> list[EmbargoEvent]:
    return [
        e
        for e in bt_scenario.dl.list_objects("EmbargoEvent")
        if isinstance(e, EmbargoEvent) and e.context == CASE_ID
    ]


def _event_ids(bt_scenario: BTTestScenario) -> set[str]:
    return {e.id_ for e in bt_scenario.dl.list_objects("EmbargoEvent")}


@pytest.mark.spec("EP-04-012")
class TestCaseEmbargoAlreadyInitializedNode:
    """The once-per-case guard keys on the EM state, never the reference."""

    def _guard(self, bt_scenario: BTTestScenario) -> Status:
        return bt_scenario.run(
            CaseEmbargoAlreadyInitializedNode(),
            actor_id=ACTOR_ID,
            case_id=CASE_ID,
        ).status

    @pytest.mark.parametrize(
        "em_state", [state for state in EM if state != EM.NONE]
    )
    def test_every_state_but_none_is_already_initialized(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        em_state: EM,
    ) -> None:
        """The derived EM state decides, not an attached embargo record.

        None of the register's embargoes is stored as an ``EmbargoEvent``.
        """
        _set_em(bt_scenario, em_state)
        assert _case_events(bt_scenario) == []

        assert self._guard(bt_scenario) == Status.SUCCESS

    def test_none_is_not_initialized(
        self, bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
    ) -> None:
        assert _em_state(bt_scenario) == EM.NONE
        assert self._guard(bt_scenario) == Status.FAILURE

    def test_a_case_at_none_completes_initialization(
        self, bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
    ) -> None:
        """A case not yet initialized (``EM.NONE``, no embargo) runs the
        creation arm and is initialized (EP-04-030)."""
        assert _em_state(bt_scenario) == EM.NONE
        assert _active_embargo(bt_scenario) is None

        status, before, after = _run(bt_scenario)

        assert status == Status.SUCCESS
        assert _em_state(bt_scenario) == EM.ACTIVE
        _assert_duration(
            _active_embargo(bt_scenario), PROTOCOL_DEFAULT, before, after
        )

    def _fail_first_run(
        self,
        bt_scenario: BTTestScenario,
        monkeypatch: pytest.MonkeyPatch,
        **run_args: Any,
    ) -> None:
        """Run the creation arm until its activating commit, then stop it.

        ``InitializeCreationEmbargoNode`` fails, as a crash or a failure
        before the commit would: the case is left at ``EM.NONE`` and, because
        the event is written by that commit, with no event stored (#4182).
        """
        with monkeypatch.context() as patch:
            patch.setattr(
                embargo_nodes_module.InitializeCreationEmbargoNode,
                "update",
                lambda self: Status.FAILURE,
            )
            status, _, _ = _run(bt_scenario, **run_args)
        assert status == Status.FAILURE
        assert _em_state(bt_scenario) == EM.NONE
        assert _active_embargo(bt_scenario) is None
        assert _case_events(bt_scenario) == []

    @pytest.mark.parametrize(
        "owner_policy",
        [None, ACTOR_DEFAULT],
        ids=["protocol-default", "actor-default"],
    )
    def test_a_rerun_after_a_failed_run_stores_one_event(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
        owner_policy: timedelta | None,
    ) -> None:
        """The rerun EP-04-012 admits at ``NONE`` stores exactly one event:
        the first attempt wrote none (#4117, #4182)."""
        self._fail_first_run(
            bt_scenario, monkeypatch, owner_policy=owner_policy
        )

        status, before, after = _run(bt_scenario, owner_policy=owner_policy)

        assert status == Status.SUCCESS
        assert _em_state(bt_scenario) == EM.ACTIVE
        (only,) = _case_events(bt_scenario)
        active = _active_embargo(bt_scenario)
        assert active is not None
        assert only.id_ == active.id_ == creation_time_embargo_id(CASE_ID)
        # The terms are the ones resolved by the run that activates them.
        _assert_duration(
            active, owner_policy or PROTOCOL_DEFAULT, before, after
        )

    @pytest.mark.spec("EP-04-004")
    def test_a_rerun_after_a_failed_run_keeps_the_senders_event(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A rerun of the sender branch adopts the Reporter's own event,
        under the Reporter's id (``persist_creation_time_embargo``)."""
        sender_event = make(
            EmbargoEvent, context=REPORT_ID, end_time=from_now(SENDER_PROPOSAL)
        )
        run_args: dict[str, Any] = {
            "sender_proposal": SENDER_PROPOSAL,
            "sender_proposed_embargo": sender_event,
        }
        self._fail_first_run(bt_scenario, monkeypatch, **run_args)

        status, _, _ = _run(bt_scenario, **run_args)

        assert status == Status.SUCCESS
        (only,) = _case_events(bt_scenario)
        active = _active_embargo(bt_scenario)
        assert active is not None
        assert only.id_ == active.id_ == sender_event.id_
        assert active.end_time == sender_event.end_time

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param({}, {}, id="default-then-default"),
            pytest.param(
                {},
                {"sender_proposal": SENDER_PROPOSAL},
                id="default-then-sender",
            ),
            pytest.param(
                {"sender_proposal": SENDER_PROPOSAL},
                {},
                id="sender-then-default",
            ),
            pytest.param(
                {"sender_proposal": SENDER_PROPOSAL},
                {"sender_proposal": SENDER_PROPOSAL},
                id="sender-then-another-sender-event",
            ),
        ],
    )
    @pytest.mark.spec("CP-05-006")
    def test_a_rerun_on_any_branch_leaves_exactly_one_event(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
        first: dict[str, Any],
        second: dict[str, Any],
    ) -> None:
        """A redelivery that resolves to a different branch than the attempt
        that died before activation leaves no orphan ``EmbargoEvent``: the
        event is written in the activating commit, so the first attempt wrote
        none (#4182)."""
        with monkeypatch.context() as patch:
            patch.setattr(
                embargo_nodes_module.InitializeCreationEmbargoNode,
                "update",
                lambda self: Status.FAILURE,
            )
            status, _, _ = _run(bt_scenario, **first)
        assert status == Status.FAILURE
        assert _em_state(bt_scenario) == EM.NONE

        status, _, _ = _run(bt_scenario, **second)

        assert status == Status.SUCCESS
        assert _em_state(bt_scenario) == EM.ACTIVE
        (only,) = _case_events(bt_scenario)
        active = _active_embargo(bt_scenario)
        assert active is not None
        assert only.id_ == active.id_

    @pytest.mark.spec("EP-04-004")
    def test_a_sender_twin_with_other_terms_is_refused_not_restamped(
        self, bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
    ) -> None:
        """Re-stamping is for the event this node minted.  A stored twin of
        the Reporter's event about this case that ends at a different time is
        still refused by ``persist_creation_time_embargo``, never overwritten
        with the terms on the proposal (EP-04-004)."""
        event_id = "https://example.org/embargoes/sender-twin"
        stored_end = datetime(2099, 1, 1, tzinfo=UTC)
        bt_scenario.dl.create(
            make(
                EmbargoEvent,
                id_=event_id,
                context=CASE_ID,
                end_time=stored_end,
            )
        )

        result, _, _ = _execute(
            bt_scenario,
            sender_proposal=SENDER_PROPOSAL,
            sender_proposed_embargo=_sender_event(
                from_now(SENDER_PROPOSAL), event_id=event_id
            ),
        )

        _assert_refused(result)
        assert _em_state(bt_scenario) == EM.NONE
        assert _active_embargo(bt_scenario) is None
        stored = bt_scenario.dl.read(event_id)
        assert isinstance(stored, EmbargoEvent)
        assert stored.end_time == stored_end

    def test_a_foreign_object_at_the_creation_time_id_is_refused(
        self, bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
    ) -> None:
        """The derived id is reused only for this case's own event: an
        embargo about another case under it is never rebound to this one."""
        embargo_id = creation_time_embargo_id(CASE_ID)
        other_case = "https://example.org/cases/some-other-case"
        bt_scenario.dl.create(
            make(
                EmbargoEvent,
                id_=embargo_id,
                context=other_case,
                end_time=datetime(2099, 1, 1, tzinfo=UTC),
            )
        )

        result, _, _ = _execute(bt_scenario)

        _assert_refused(result)
        assert _em_state(bt_scenario) == EM.NONE
        assert _active_embargo(bt_scenario) is None
        stored = bt_scenario.dl.read(embargo_id)
        assert isinstance(stored, EmbargoEvent)
        assert stored.context == other_case

    @pytest.mark.parametrize(
        ("owner_policy", "sender_proposal", "expected"),
        [
            pytest.param(None, None, EM.ACTIVE, id="active"),
            pytest.param(
                ACTOR_DEFAULT, SENDER_PROPOSAL, EM.REVISE, id="revise"
            ),
        ],
    )
    def test_a_rerun_on_an_initialized_case_changes_nothing(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        owner_policy: timedelta | None,
        sender_proposal: timedelta | None,
        expected: EM,
    ) -> None:
        """A rerun with different terms neither stores an event nor registers
        a revision: the proposal's terms are not reconciled (EP-04-029)."""
        status, _, _ = _run(
            bt_scenario,
            owner_policy=owner_policy,
            sender_proposal=sender_proposal,
        )
        assert status == Status.SUCCESS
        assert _em_state(bt_scenario) == expected
        first = cast(Any, bt_scenario.dl.read(CASE_ID))
        events_before = _event_ids(bt_scenario)

        status, _, _ = _run(
            bt_scenario,
            owner_policy=ACTOR_DEFAULT + timedelta(days=7),
            sender_proposal=timedelta(days=3),
        )

        assert status == Status.SUCCESS
        again = cast(Any, bt_scenario.dl.read(CASE_ID))
        assert again.current_status.em.state == expected
        assert again.active_embargo_id == first.active_embargo_id
        assert again.proposed_embargo_ids == first.proposed_embargo_ids
        assert _event_ids(bt_scenario) == events_before

    def test_skip_is_logged_with_the_case_and_state(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        _set_em(bt_scenario, EM.EXITED)

        with caplog.at_level(logging.INFO):
            assert self._guard(bt_scenario) == Status.SUCCESS

        assert any(
            record.levelno == logging.INFO
            and CASE_ID in record.getMessage()
            and "EXITED" in record.getMessage()
            and "EP-04-012" in record.getMessage()
            for record in caplog.records
        )

    def test_missing_case_raises_rather_than_admitting(
        self, bt_scenario: BTTestScenario
    ) -> None:
        """The real ``ReadEmStateNode`` returns FAILURE for an absent case;
        the guard turns it into a raise, which ``BTBridge`` reports."""
        absent = "https://example.org/cases/absent"
        result = bt_scenario.run(
            CaseEmbargoAlreadyInitializedNode(),
            actor_id=ACTOR_ID,
            case_id=absent,
        )

        assert result.status == Status.FAILURE
        assert "VultronOwnStateError" in result.feedback_message
        assert "cannot read the EM state" in result.feedback_message
        assert absent in result.feedback_message

    def test_missing_datalayer_raises_rather_than_admitting(self) -> None:
        node = CaseEmbargoAlreadyInitializedNode()
        assert node.datalayer is None
        with pytest.raises(VultronWiringError, match="DataLayer"):
            node.update()

    def test_unreadable_em_state_raises_and_creates_nothing(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """``ReadEmStateNode`` only returns FAILURE; the guard must turn that
        into a raise, or the Selector would run the creation arm."""

        class _UnreadableEmState:
            def __init__(
                self, case_id: str, result_out: dict[str, object]
            ) -> None:
                self._result_out = result_out
                self.datalayer: object = None
                self.feedback_message = "invalid em_state value"

            def update(self) -> Status:
                self._result_out["error"] = VultronValidationError(
                    self.feedback_message
                )
                return Status.FAILURE

        monkeypatch.setattr(
            em_state_module, "ReadEmStateNode", _UnreadableEmState
        )

        result = bt_scenario.run(
            InitializeDefaultEmbargoNode(report_id=REPORT_ID),
            actor_id=ACTOR_ID,
            case_id=CASE_ID,
        )

        assert result.status == Status.FAILURE
        assert "VultronOwnStateError" in result.feedback_message
        assert "invalid em_state value" in result.feedback_message
        assert list(bt_scenario.dl.list_objects("EmbargoEvent")) == []
        assert _em_state(bt_scenario) == EM.NONE


@pytest.mark.spec("EP-04-002")
@pytest.mark.spec("EP-04-012")
class TestCreationTimeEmbargoIsOneWrite:
    """Propose and activate at case creation persist as one write (#4123)."""

    def _fail_activation(
        self, bt_scenario: BTTestScenario, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Run the creation arm with activation refused after PROPOSE.

        The ACTIVATE step is refused once the PROPOSE step has been applied —
        the point at which the two-write sequence had already saved the case
        at ``EM.PROPOSED``.
        """
        apply_step = EmbargoLifecycle._apply_register_step
        applied: list[RegisterTrigger] = []

        def refuse_activate(
            self: EmbargoLifecycle,
            case: VulnerabilityCase,
            changes: list[RegisterChange],
            **kwargs: Any,
        ) -> bool:
            triggers = [change.trigger for change in changes]
            if RegisterTrigger.ACTIVATE in triggers:
                raise VultronInvalidStateTransitionError("forced failure")
            applied.extend(triggers)
            return apply_step(self, case, changes, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(
                EmbargoLifecycle, "_apply_register_step", refuse_activate
            )
            status, _, _ = _run(bt_scenario)
        assert status == Status.FAILURE
        assert applied == [RegisterTrigger.PROPOSE]

    def test_a_failure_before_activation_leaves_the_case_at_none(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self._fail_activation(bt_scenario, monkeypatch)

        assert _em_state(bt_scenario) == EM.NONE
        assert _active_embargo(bt_scenario) is None

    def test_a_rerun_after_a_failed_activation_completes_initialization(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self._fail_activation(bt_scenario, monkeypatch)

        status, before, after = _run(bt_scenario)

        assert status == Status.SUCCESS
        assert _em_state(bt_scenario) == EM.ACTIVE
        _assert_duration(
            _active_embargo(bt_scenario), PROTOCOL_DEFAULT, before, after
        )


def _owner_participant(bt_scenario: BTTestScenario) -> CaseParticipant:
    case = cast(VulnerabilityCase, bt_scenario.dl.read(CASE_ID))
    participant = bt_scenario.dl.read(case.actor_participant_index[ACTOR_ID])
    assert isinstance(participant, CaseParticipant)
    return participant


@pytest.mark.spec("EP-04-002")
@pytest.mark.spec("EP-04-012")
class TestCreationTimeEmbargoCommitsItsEffectsWithIt:
    """Owner seed and revision commit with the activation (#4142).

    A store fault on either write used to come after the case was saved
    ``ACTIVE``: the owner was left unseeded or the revision unregistered, and
    the once-per-case guard then refused the rerun that would have finished
    them.  Now the fault leaves the case at ``EM.NONE`` and the rerun
    completes every effect.
    """

    SENDER_EVENT_ID = "https://example.org/embargoes/sender-terms"

    def _fail_writes_of(
        self,
        bt_scenario: BTTestScenario,
        monkeypatch: pytest.MonkeyPatch,
        faulty: Callable[[Any], bool],
    ) -> None:
        """Make every store write that includes a *faulty* object raise.

        ``save_many`` raises before writing anything, as its one transaction
        rolls back (CM-21-004).
        """
        dl = bt_scenario.dl
        save, save_many, create = dl.save, dl.save_many, dl.create

        def check(objs: list[Any]) -> None:
            if any(faulty(obj) for obj in objs):
                raise VultronError("forced store fault")

        def failing_save(obj: PersistableModel) -> None:
            check([obj])
            save(obj)

        def failing_save_many(objs: list[Any]) -> None:
            check(objs)
            save_many(objs)

        def failing_create(obj: StorableRecord | PersistableModel) -> None:
            check([obj])
            create(obj)

        monkeypatch.setattr(dl, "save", failing_save)
        monkeypatch.setattr(dl, "save_many", failing_save_many)
        monkeypatch.setattr(dl, "create", failing_create)

    @functools.cached_property
    def _sender_event(self) -> EmbargoEvent:
        """The sender's terms, built once so a rerun carries the same ones.

        A second ``from_now`` would give the rerun a different
        ``end_time``, which the stored twin then refuses (EP-04-004).
        """
        return make(
            EmbargoEvent,
            id_=self.SENDER_EVENT_ID,
            context=REPORT_ID,
            end_time=from_now(SENDER_PROPOSAL),
        )

    def _run_contest(self, bt_scenario: BTTestScenario) -> Status:
        """The sender's shorter terms win; the owner's default is the loser."""
        status, _, _ = _run(
            bt_scenario,
            owner_policy=ACTOR_DEFAULT,
            sender_proposal=SENDER_PROPOSAL,
            sender_proposed_embargo=self._sender_event,
        )
        return status

    @pytest.mark.spec("CM-14-003")
    def test_a_failed_owner_seed_leaves_the_case_at_none(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with monkeypatch.context() as patch:
            self._fail_writes_of(
                bt_scenario,
                patch,
                lambda obj: isinstance(obj, CaseParticipant),
            )
            status, _, _ = _run(bt_scenario)

        assert status == Status.FAILURE
        assert _em_state(bt_scenario) == EM.NONE
        assert _active_embargo(bt_scenario) is None
        assert _accepted_ids(_owner_participant(bt_scenario)) == []

    @pytest.mark.spec("CM-14-003")
    def test_a_rerun_after_a_failed_owner_seed_seeds_the_owner(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with monkeypatch.context() as patch:
            self._fail_writes_of(
                bt_scenario,
                patch,
                lambda obj: isinstance(obj, CaseParticipant),
            )
            _run(bt_scenario)

        status, _, _ = _run(bt_scenario)

        assert status == Status.SUCCESS
        active = _active_embargo(bt_scenario)
        assert active is not None
        owner = _owner_participant(bt_scenario)
        assert owner.is_signatory(active.id_)
        assert _accepted_ids(owner) == [active.id_]

    @pytest.mark.spec("EP-04-003")
    def test_a_failed_revision_write_leaves_the_case_at_none(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with monkeypatch.context() as patch:
            self._fail_writes_of(
                bt_scenario,
                patch,
                lambda obj: (
                    isinstance(obj, EmbargoEvent)
                    and obj.id_ != self.SENDER_EVENT_ID
                ),
            )
            status = self._run_contest(bt_scenario)

        assert status == Status.FAILURE
        assert _em_state(bt_scenario) == EM.NONE
        assert _active_embargo(bt_scenario) is None
        case = cast(VulnerabilityCase, bt_scenario.dl.read(CASE_ID))
        assert case.proposed_embargo_ids == []
        assert _accepted_ids(_owner_participant(bt_scenario)) == []

    @pytest.mark.spec("EP-04-003")
    def test_a_rerun_after_a_failed_revision_write_registers_it(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        with monkeypatch.context() as patch:
            self._fail_writes_of(
                bt_scenario,
                patch,
                lambda obj: (
                    isinstance(obj, EmbargoEvent)
                    and obj.id_ != self.SENDER_EVENT_ID
                ),
            )
            self._run_contest(bt_scenario)

        status = self._run_contest(bt_scenario)

        assert status == Status.SUCCESS
        assert _em_state(bt_scenario) == EM.REVISE
        case = cast(VulnerabilityCase, bt_scenario.dl.read(CASE_ID))
        assert case.active_embargo_id == self.SENDER_EVENT_ID
        (revision_id,) = case.proposed_embargo_ids
        revision = bt_scenario.dl.read(revision_id)
        assert isinstance(revision, EmbargoEvent)
        assert revision.context == CASE_ID
        # The owner ran the tree, so it is both the seeded signatory of the
        # active terms and the proposer of the revision (MSM-07-022): one
        # record carries both, through the one commit.
        owner = _owner_participant(bt_scenario)
        assert owner.is_signatory(self.SENDER_EVENT_ID)
        assert set(_accepted_ids(owner)) == {
            self.SENDER_EVENT_ID,
            revision_id,
        }

    def test_the_whole_initialization_is_one_store_write(
        self,
        bt_scenario: BTTestScenario,
        case_obj: VulnerabilityCase,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Nothing but one ``save_many`` writes — the winning and the losing
        event included (EP-04-003, #4182)."""
        dl = bt_scenario.dl
        save, save_many = dl.save, dl.save_many
        writes: list[list[str]] = []

        def recording_save(obj: PersistableModel) -> None:
            writes.append([type(obj).__name__])
            save(obj)

        def recording_save_many(objs: list[Any]) -> None:
            writes.append(sorted(type(obj).__name__ for obj in objs))
            save_many(objs)

        monkeypatch.setattr(dl, "save", recording_save)
        monkeypatch.setattr(dl, "save_many", recording_save_many)

        assert self._run_contest(bt_scenario) == Status.SUCCESS

        participant = type(_owner_participant(bt_scenario)).__name__
        assert writes == [
            sorted(
                [
                    "VulnerabilityCase",
                    participant,
                    "EmbargoEvent",
                    "EmbargoEvent",
                ]
            )
        ]


def _seed_reporter_participant(bt_scenario: BTTestScenario) -> str:
    """Add the reporter's participant to the fixture case; return its id."""
    case = cast(VulnerabilityCase, bt_scenario.dl.read(CASE_ID))
    participant = make(
        CaseParticipant, attributed_to=REPORTER_ID, context=CASE_ID
    )
    bt_scenario.dl.create(participant)
    case.case_participants.append(participant.id_)
    case.actor_participant_index[REPORTER_ID] = participant.id_
    bt_scenario.dl.save(case)
    return participant.id_


@pytest.mark.spec("MSM-07-005")
@pytest.mark.spec("EP-04-003")
class TestTheRevisionIsConsentedToByItsProposer:
    """The party whose terms lost proposed the revision (#4152).

    Proposing is consenting (MSM-07-022), so that party's record gains the
    revision — not the executing actor's, which on the CASE_MANAGER's path is
    neither party.
    """

    def test_the_reporters_lost_terms_land_on_the_reporters_record(
        self, bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
    ) -> None:
        reporter_participant_id = _seed_reporter_participant(bt_scenario)

        status, _, _ = _run(
            bt_scenario,
            owner_policy=timedelta(days=10),
            sender_proposal=SENDER_PROPOSAL,
        )

        assert status == Status.SUCCESS
        case = cast(VulnerabilityCase, bt_scenario.dl.read(CASE_ID))
        (revision_id,) = case.proposed_embargo_ids
        reporter = bt_scenario.dl.read(reporter_participant_id)
        assert isinstance(reporter, CaseParticipant)
        assert _accepted_ids(reporter) == [revision_id]
        # The owner holds only the terms it set and is signatory of.
        owner = _owner_participant(bt_scenario)
        assert _accepted_ids(owner) == [case.active_embargo_id]

    def test_a_contest_with_no_report_fails_before_the_commit(
        self, bt_scenario: BTTestScenario, case_obj: VulnerabilityCase
    ) -> None:
        """No report, no reporter: the revision has no proposer to name.

        Nothing of the initialization commit is written, the winning
        ``EmbargoEvent`` included (#4182), so the case stays at ``EM.NONE``.
        """
        result = bt_scenario.run(
            InitializeDefaultEmbargoNode(),
            actor_id=ACTOR_ID,
            case_id=CASE_ID,
            owner_profile=_profile(timedelta(days=10)),
            sender_proposed_embargo_duration=SENDER_PROPOSAL,
            sender_proposed_embargo=make(
                EmbargoEvent,
                context=REPORT_ID,
                end_time=from_now(SENDER_PROPOSAL),
            ),
        )

        assert result.status == Status.FAILURE
        assert _em_state(bt_scenario) == EM.NONE
        assert _accepted_ids(_owner_participant(bt_scenario)) == []
        case = bt_scenario.dl.read(CASE_ID)
        assert isinstance(case, VulnerabilityCase)
        assert case.proposed_embargo_ids == []
        assert case.active_embargo_id is None
        assert list(bt_scenario.dl.list_objects("EmbargoEvent")) == [], (
            "neither the winner nor the revision is stored before the commit"
        )
