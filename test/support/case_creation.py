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
"""Create a case as the CASE_MANAGER does, keeping the case its Create sends.

The CASE_MANAGER creates the case when it accepts the report receiver's
``Create(CaseProposal)`` (CM-12-001, CP-09-001).
:func:`accept_case_proposal` runs ``CreateCaseProposalReceivedUseCase`` as
the inbox does, in one act, against a :class:`CreationStore`, which keeps
the stored case and its records as they stood when the
``Create(VulnerabilityCase)`` was queued (:class:`StateAtCreate`).
CM-14-001 asks what the case holds by then, not the order it was written
in, so the tests read that state and the ``Create``'s sealed body.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from test.support.act_runner import run_in_act
from test.support.objects import authored_at, make
from test.support.received import received_event
from vultron.adapters.driven.datalayer_sqlite import (
    SqliteDataLayer,
    fresh_memory_url,
)
from vultron.adapters.driven.sync_activity_adapter import SyncActivityAdapter
from vultron.adapters.driven.trigger_activity_adapter import (
    TriggerActivityAdapter,
)
from vultron.adapters.driven.wire_render.as2 import As2WireRenderAdapter
from vultron.adapters.outbox_sealed_body import read_sealed_body_dict
from vultron.config.actor import ActorConfig
from vultron.core.behaviors.call_out.bundles.case_proposal import (
    CaseProposalCallOutBundle,
)
from vultron.core.models.actor import VultronOrganization
from vultron.core.models.case import VulnerabilityCase
from vultron.core.models.case_participant import CaseParticipant
from vultron.core.models.case_proposal import CaseProposal, ProposedCaseInputs
from vultron.core.models.embargo_event import EmbargoEvent
from vultron.core.models.embargo_policy import EmbargoPolicy
from vultron.core.models.events.case_proposal import (
    CreateCaseProposalReceivedEvent,
)
from vultron.core.models.report import VulnerabilityReport
from vultron.core.models.use_case_result import HandlerResult
from vultron.core.use_cases.received.case_proposal import (
    CreateCaseProposalReceivedUseCase,
)
from vultron.enums.roles import CVDRole
from vultron.wire.as2.factories.case.proposal import (
    create_case_proposal_activity,
)

MANAGER = "https://example.org/case-actors/creation"
OWNER = "https://example.org/vendors/creation-vendor"
REPORTER = "https://example.org/actors/creation-reporter"
REPORT = "https://example.org/reports/creation-report"
PROPOSAL = "https://example.org/proposals/creation-proposal"

#: The two durations the tests tell apart: the receiver's actor default and
#: the protocol default the CASE_MANAGER is configured with (EP-04-005).
ACTOR_DEFAULT = timedelta(days=11)
PROTOCOL_DEFAULT = timedelta(days=4)


@dataclass(frozen=True)
class StateAtCreate:
    """The stored case, and what it names, when its ``Create`` was queued."""

    #: The id of the queued ``Create(VulnerabilityCase)``.
    create_id: str
    case: VulnerabilityCase
    #: Each participant record the case names, by its actor.
    records: dict[str, CaseParticipant]
    #: The case's active embargo, if it had one.
    embargo: EmbargoEvent | None


class CreationStore(SqliteDataLayer):
    """A store that keeps the case as it stood when its ``Create`` was queued.

    The first ``Create(VulnerabilityCase)`` queued sets :attr:`at_create`
    (:class:`StateAtCreate`), read inside the act, so it is the state the
    ``Create`` was built from.  A rolled-back act leaves it set, so read it
    only after an act that committed.
    """

    def __init__(self, actor_id: str = MANAGER) -> None:
        # A fresh store each: in-memory stores for one actor share an
        # engine (DL-07-004), so two creations would meet in one.
        super().__init__(fresh_memory_url("case-creation"), actor_id=actor_id)
        self.at_create: StateAtCreate | None = None

    def _state_at(self, create_id: str, case_id: str) -> StateAtCreate:
        case = self.read(case_id)
        assert isinstance(case, VulnerabilityCase), case_id
        records: dict[str, CaseParticipant] = {}
        for actor, record_id in case.actor_participant_index.items():
            record = self.read(record_id)
            assert isinstance(record, CaseParticipant), record_id
            records[actor] = record
        embargo = (
            self.read(case.active_embargo_id)
            if case.active_embargo_id is not None
            else None
        )
        assert embargo is None or isinstance(embargo, EmbargoEvent)
        return StateAtCreate(
            create_id=create_id, case=case, records=records, embargo=embargo
        )

    def outbox_append(self, activity_id: str) -> bool:
        activity = self.read(activity_id)
        carried = getattr(activity, "object_", None)
        if (
            self.at_create is None
            and getattr(activity, "type_", None) == "Create"
            and isinstance(carried, VulnerabilityCase)
        ):
            self.at_create = self._state_at(activity_id, carried.id_)
        return super().outbox_append(activity_id)


def owner_profile(*, with_policy: bool) -> VultronOrganization:
    """The report receiver's inline profile, its actor default if any."""
    if not with_policy:
        return make(VultronOrganization, id_=OWNER)
    return make(
        VultronOrganization,
        id_=OWNER,
        embargo_policy=make(
            EmbargoPolicy,
            attributed_to=OWNER,
            preferred_duration=ACTOR_DEFAULT,
        ),
    )


@dataclass(frozen=True)
class CaseCreation:
    """What one acceptance of the proposal left in the CASE_MANAGER's store."""

    dl: CreationStore
    result: HandlerResult

    def case(self) -> VulnerabilityCase:
        """The one case the store holds."""
        (case,) = self.dl.list_objects("VulnerabilityCase")
        assert isinstance(case, VulnerabilityCase)
        return case

    def record(self, actor: str) -> CaseParticipant:
        """*actor*'s participant record in the store's copy of the case."""
        record = self.dl.read(self.case().actor_participant_index[actor])
        assert isinstance(record, CaseParticipant)
        return record

    def at_create(self) -> StateAtCreate:
        """The case as it stood when its ``Create`` was queued."""
        assert self.dl.at_create is not None, "no Create(VulnerabilityCase)"
        return self.dl.at_create

    def carried(self) -> dict[str, Any]:
        """The case the queued ``Create``'s sealed body carries, as sent."""
        body = read_sealed_body_dict(self.dl, self.at_create().create_id)
        assert body is not None, "the queued Create must have a sealed body"
        carried = body["object"]
        assert isinstance(carried, dict), carried
        return carried

    def carried_records(self) -> dict[str, dict[str, Any]]:
        """Each participant record the ``Create`` carries inline, by actor."""
        return {
            record["attributedTo"]: record
            for record in self.carried()["caseParticipants"]
            if isinstance(record, dict)
        }


def case_proposal_event(
    *,
    with_policy: bool = False,
    exploit_public: bool = False,
    proposer_case_roles: Sequence[CVDRole] = (),
) -> CreateCaseProposalReceivedEvent:
    """The receiver's ``Create(CaseProposal)`` as the CASE_MANAGER receives it.

    *exploit_public* has the proposal state a public exploit, which sets
    X (and so P) at creation: the case is not embargo-eligible (EP-04-008).
    *proposer_case_roles* are the roles the receiver states it holds in the
    case, beside CASE_OWNER (CP-09-007); ``VENDOR`` makes it a vendor.
    """
    proposal = make(
        CaseProposal,
        id_=PROPOSAL,
        attributed_to=OWNER,
        object_=REPORT,
        target=MANAGER,
        proposer_case_roles=list(proposer_case_roles),
        case_inputs=(
            ProposedCaseInputs(exploit_public=True) if exploit_public else None
        ),
    )
    activity = create_case_proposal_activity(
        owner_profile(with_policy=with_policy),
        proposal,
        to=[MANAGER],
        at=authored_at(),
    )
    event = received_event(activity, receiving_actor_id=MANAGER)
    assert isinstance(event, CreateCaseProposalReceivedEvent)
    return event


def accept_case_proposal(
    *,
    with_policy: bool = False,
    exploit_public: bool = False,
    at: datetime | None = None,
    dl: CreationStore | None = None,
    call_out: CaseProposalCallOutBundle | None = None,
    event: CreateCaseProposalReceivedEvent | None = None,
) -> CaseCreation:
    """Run the CASE_MANAGER's acceptance of the receiver's proposal.

    *with_policy* and *exploit_public* shape the proposal
    (:func:`case_proposal_event`).  *dl* is the CASE_MANAGER's store; a
    fresh one when not given, seeded with the report either way.
    *call_out* is the CASE_MANAGER's admission policy (CP-05-002); the
    default admits the proposal.  *event* is a received proposal to deliver
    again, byte for byte; a new one is built when not given.  *event*
    already fixes the proposal's shape, so passing it with *with_policy*
    or *exploit_public* raises ``ValueError``.
    """
    if event is not None and (with_policy or exploit_public):
        raise ValueError(
            "event already fixes the proposal; build it with"
            " case_proposal_event(with_policy=..., exploit_public=...)"
        )
    dl = dl if dl is not None else CreationStore()
    if dl.read(REPORT) is None:
        dl.save(make(VulnerabilityReport, id_=REPORT, attributed_to=REPORTER))
    if event is None:
        event = case_proposal_event(
            with_policy=with_policy, exploit_public=exploit_public
        )
    result = run_in_act(
        CreateCaseProposalReceivedUseCase(
            dl,
            event,
            actor_config=ActorConfig(
                protocol_default_embargo_duration=PROTOCOL_DEFAULT
            ),
            wire_render_port=As2WireRenderAdapter(),
            trigger_activity=TriggerActivityAdapter(dl),
            sync_port=SyncActivityAdapter(dl),
            call_out=call_out,
        ),
        at=at,
    )
    return CaseCreation(dl=dl, result=result)
