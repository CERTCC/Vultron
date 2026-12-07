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
"""What a case's creation writes, and in which order (CM-12-002, CM-12-004).

The CASE_MANAGER creates the case when it accepts the report receiver's
``Create(CaseProposal)`` (CM-12-001, CP-09-001), so each test runs
``CreateCaseProposalReceivedUseCase`` as the inbox does, in one act.  The
order is read from the store's own writes: :class:`_WriteOrder` notes the
first write of each participant record, of the embargo, and the queueing of
the ``Create(VulnerabilityCase)``, against CM-14-001's six steps:

1. the case; 2. the Case Owner's record at ``RM.RECEIVED``; 3. the default
embargo, the owner its signatory; 4. the ``Create`` queued; 5. the
reporter's record; 6. the ledger entries.
"""

from datetime import datetime, timedelta

import pytest

from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import SqliteDataLayer
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.config.actor import ActorConfig
from vultron.core.models._helpers import now_utc
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_proposal import CaseProposal, ProposedCaseInputs
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.models.protocols import PersistableModel
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.use_case_result import HandlerDisposition
from vultron.core.ports.datalayer import StorableRecord
from vultron.core.states.em import EM
from vultron.core.states.rm import RM
from vultron.core.use_cases.received.case_proposal import (
    CreateCaseProposalReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories.case.proposal import (
    create_case_proposal_activity,
)

_MANAGER = "https://example.org/case-actors/cm12"
_OWNER = "https://example.org/vendors/cm12-vendor"
_REPORTER = "https://example.org/actors/cm12-reporter"
_REPORT = "https://example.org/reports/cm12-report"
_PROPOSAL = "https://example.org/proposals/cm12-proposal"

#: The two durations the tests tell apart: the receiver's actor default and
#: the protocol default the CASE_MANAGER is configured with (EP-04-005).
_ACTOR_DEFAULT = timedelta(days=11)
_PROTOCOL_DEFAULT = timedelta(days=4)


class _WriteOrder(SqliteDataLayer):
    """A store that notes, in order, the writes CM-14-001 orders.

    Each participant record is noted once, by its actor, when first
    created; the embargo when first written; the ``Create`` when queued.
    """

    def __init__(self) -> None:
        super().__init__("sqlite:///:memory:", actor_id=_MANAGER)
        self.order: list[str] = []

    def _note(self, step: str) -> None:
        if step not in self.order:
            self.order.append(step)

    def _note_record(self, obj: object) -> None:
        if isinstance(obj, CaseParticipant):
            self._note(f"participant:{obj.attributed_to}")
        elif isinstance(obj, EmbargoEvent):
            self._note("embargo")

    def create(self, record: StorableRecord | PersistableModel) -> None:
        self._note_record(record)
        super().create(record)

    def save(self, obj: PersistableModel) -> None:
        self._note_record(obj)
        super().save(obj)

    def save_many(self, objs: list[PersistableModel]) -> None:
        for obj in objs:
            self._note_record(obj)
        super().save_many(objs)

    def outbox_append(self, activity_id: str) -> bool:
        activity = self.read(activity_id)
        if getattr(activity, "type_", None) == "Create":
            self._note("create-queued")
        return super().outbox_append(activity_id)


def _owner_profile(*, with_policy: bool) -> VultronOrganization:
    """The report receiver's inline profile, its actor default if any."""
    if not with_policy:
        return make(VultronOrganization, id_=_OWNER)
    return make(
        VultronOrganization,
        id_=_OWNER,
        embargo_policy=make(
            EmbargoPolicy,
            attributed_to=_OWNER,
            preferred_duration=_ACTOR_DEFAULT,
        ),
    )


def _create_case(
    *,
    with_policy: bool = False,
    exploit_public: bool = False,
    at: datetime | None = None,
) -> tuple[_WriteOrder, VulnerabilityCase]:
    """Run the CASE_MANAGER's acceptance of the receiver's proposal.

    *exploit_public* has the proposal state a public exploit, which sets
    X (and so P) at creation: the case is not embargo-eligible (EP-04-008).
    """
    dl = _WriteOrder()
    dl.save(make(VulnerabilityReport, id_=_REPORT, attributed_to=_REPORTER))
    proposal = make(
        CaseProposal,
        id_=_PROPOSAL,
        attributed_to=_OWNER,
        object_=_REPORT,
        target=_MANAGER,
        case_inputs=(
            ProposedCaseInputs(exploit_public=True) if exploit_public else None
        ),
    )
    activity = create_case_proposal_activity(
        _owner_profile(with_policy=with_policy),
        proposal,
        to=[_MANAGER],
        at=authored_at(),
    )
    event = received_event(activity, receiving_actor_id=_MANAGER)
    assert isinstance(event, CreateCaseProposalReceivedEvent)
    result = run_in_act(
        CreateCaseProposalReceivedUseCase(
            dl,
            event,
            actor_config=ActorConfig(
                protocol_default_embargo_duration=_PROTOCOL_DEFAULT
            ),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
        ),
        at=at,
    )
    assert result.disposition is HandlerDisposition.APPLIED, result.reason
    (case,) = dl.list_objects("VulnerabilityCase")
    assert isinstance(case, VulnerabilityCase)
    return dl, case


def _record(
    dl: SqliteDataLayer, case: VulnerabilityCase, actor: str
) -> CaseParticipant:
    """*actor*'s participant record in *dl*'s copy of *case*."""
    record = dl.read(case.actor_participant_index[actor])
    assert isinstance(record, CaseParticipant)
    return record


@pytest.mark.spec("CM-12-002")
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="CM-12-002: the case-proposal tree adds the reporter's record"
    " before it initializes the default embargo and queues the Create"
    " (CM-14-001 steps 3-5). Tracked by #6980.",
)
def test_creation_makes_the_owner_then_the_reporter_record_in_order() -> None:
    """The Case Owner's record is step 2, the reporter's step 5.

    The CASE_MANAGER's own record, which ADR-0041 adds when it is not the
    receiver, is not one of CM-14-001's steps; the two records the
    sequence creates are the Case Owner's and the reporter's.
    """
    dl, case = _create_case()

    owner = _record(dl, case, _OWNER)
    reporter = _record(dl, case, _REPORTER)
    assert CVDRole.CASE_OWNER in owner.case_roles
    assert [s.rm.state for s in owner.participant_statuses if s.rm] == [
        RM.RECEIVED
    ]
    assert CVDRole.REPORTER in reporter.case_roles
    assert [s.rm.state for s in reporter.participant_statuses if s.rm] == [
        RM.ACCEPTED
    ]
    sequence = [step for step in dl.order if step != f"participant:{_MANAGER}"]
    assert sequence == [
        f"participant:{_OWNER}",
        "embargo",
        "create-queued",
        f"participant:{_REPORTER}",
    ]


@pytest.mark.spec("CM-12-004")
@pytest.mark.parametrize(
    ("with_policy", "expected_duration"),
    [
        pytest.param(True, _ACTOR_DEFAULT, id="actor-default"),
        pytest.param(False, _PROTOCOL_DEFAULT, id="protocol-default"),
    ],
)
def test_an_eligible_case_starts_under_the_default_embargo(
    with_policy: bool, expected_duration: timedelta
) -> None:
    """Initialized at ``RM.RECEIVED``, after the owner's record, before the
    ``Create``; from the receiver's actor default, else the protocol one."""
    at = now_utc()
    dl, case = _create_case(with_policy=with_policy, at=at)

    assert case.em_state == EM.ACTIVE
    assert case.current_status.em.state == EM.ACTIVE
    assert case.active_embargo_id is not None
    embargo = dl.read(case.active_embargo_id)
    assert isinstance(embargo, EmbargoEvent)
    assert embargo.end_time == at + expected_duration
    owner = _record(dl, case, _OWNER)
    assert [s.rm.state for s in owner.participant_statuses if s.rm] == [
        RM.RECEIVED
    ]
    assert owner.is_signatory(case.active_embargo_id)
    order = dl.order
    assert (
        order.index(f"participant:{_OWNER}")
        < order.index("embargo")
        < order.index("create-queued")
    )


@pytest.mark.spec("CM-12-004")
@pytest.mark.parametrize("with_policy", [True, False], ids=["actor", "none"])
def test_an_ineligible_case_starts_with_no_embargo(with_policy: bool) -> None:
    """X (and so P) set at creation: no default embargo, either default."""
    dl, case = _create_case(with_policy=with_policy, exploit_public=True)

    assert case.current_status.pxa.state.name.startswith("PX")
    assert case.active_embargo is None
    assert case.embargo_register == []
    assert case.em_state == EM.NONE
    assert dl.list_objects("EmbargoEvent") == []
    assert "embargo" not in dl.order
